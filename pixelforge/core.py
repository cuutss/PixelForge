"""PixelForge 压缩核心：基于 Pillow 实现图片压缩。

设计目标：
- 以「目标体积」为第一优先级：给定目标字节数，自动搜索质量参数，使输出尽量贴近目标大小。
- 与原图保持相同尺寸与格式（BMP/TIFF 等会转成 PNG 保证通用性）。
- 返回结构化的压缩结果，便于 GUI 显示统计信息。
"""

from __future__ import annotations

import io
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

SUPPORTED_INPUT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
# 输出格式映射：JPEG/JPG 用 JPEG，其余尽量保持原格式；BMP/TIFF/GIF 统一转 PNG。
_OUTPUT_FORMAT = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
    ".bmp": "PNG",
    ".tif": "PNG",
    ".tiff": "PNG",
    ".gif": "GIF",
}
# 只有这些格式的质量参数对体积有连续可控的影响，才适合做二分搜索。
_SEARCHABLE_FORMATS = {"JPEG", "WEBP"}


@dataclass
class CompressionResult:
    """一次压缩的结果。"""

    source_path: str
    output_path: str
    source_size: int
    output_size: int
    source_dimensions: tuple[int, int]
    output_dimensions: tuple[int, int]
    output_format: str
    quality: int | None = None
    target_bytes: int | None = None
    skipped: bool = False  # 原图已达标，直接复制未重编码

    @property
    def saved_bytes(self) -> int:
        return self.source_size - self.output_size

    @property
    def saved_ratio(self) -> float:
        """压缩率，0.0 表示没变小，1.0 表示缩小到 0。"""
        if self.source_size == 0:
            return 0.0
        return max(0.0, self.saved_bytes / self.source_size)

    @property
    def within_target(self) -> bool:
        """是否达标（输出不超过目标体积）。未设置目标时视为达标。"""
        if self.target_bytes is None:
            return True
        return self.output_size <= self.target_bytes


def _prepare_image(src: Path) -> tuple[Image.Image, str, tuple[int, int]]:
    """打开图片，校正方向，返回 (image, 输出格式, 原尺寸)。调用方负责 close。"""
    with Image.open(src) as raw:
        image = ImageOps.exif_transpose(raw)
        image.load()
        dimensions = image.size
        fmt = _OUTPUT_FORMAT.get(src.suffix.lower(), "PNG")
        if fmt == "JPEG":
            if image.mode not in ("RGB", "L"):
                rgba = image.convert("RGBA")
                background = Image.new("RGB", image.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.getchannel("A"))
                image = background
            elif image.mode == "L":
                image = image.convert("RGB")
        return image, fmt, dimensions


def _encode_size(image: Image.Image, fmt: str, quality: int, optimize: bool = True) -> int:
    """在内存中编码图片，返回编码后的字节数（不落盘）。"""
    kwargs: dict = {"optimize": optimize}
    if fmt in ("JPEG", "WEBP"):
        kwargs["quality"] = quality
    elif fmt == "PNG":
        kwargs["compress_level"] = max(0, min(9, (100 - quality) // 11))
    buf = io.BytesIO()
    image.save(buf, format=fmt, **kwargs)
    return buf.tell()


def _write_image(image: Image.Image, dst: Path, fmt: str, quality: int, optimize: bool = True) -> None:
    """把图片按给定质量写入目标路径。"""
    kwargs: dict = {"optimize": optimize}
    if fmt in ("JPEG", "WEBP"):
        kwargs["quality"] = quality
        if fmt == "JPEG":
            kwargs["progressive"] = True
    elif fmt == "PNG":
        kwargs["compress_level"] = max(0, min(9, (100 - quality) // 11))
    image.save(dst, format=fmt, **kwargs)


def _find_best_quality(
    image: Image.Image,
    fmt: str,
    target_bytes: int,
    optimize: bool = True,
) -> tuple[int, int]:
    """二分搜索使输出体积不超过 target_bytes 的最大质量。

    返回 (quality, 该质量下的真实字节数)。
    JPEG/WEBP：质量与体积近似单调，二分通常 6-7 次试压即可。
    """
    lo, hi = 1, 100
    best_q, best_size = lo, _encode_size(image, fmt, lo, optimize)
    if best_size > target_bytes:
        # 质量 1 仍超过目标：已到极限，返回最小值。
        return best_q, best_size

    high_size = _encode_size(image, fmt, hi, optimize)
    if high_size <= target_bytes:
        # 质量 100 已满足目标：用最高质量。
        return hi, high_size

    while lo < hi:
        mid = (lo + hi + 1) // 2
        size = _encode_size(image, fmt, mid, optimize)
        if size <= target_bytes:
            lo = mid
            best_q, best_size = mid, size
        else:
            hi = mid - 1
    return best_q, best_size


def compress_image(
    source: str | os.PathLike,
    destination: str | os.PathLike,
    quality: int = 80,
    optimize: bool = True,
    target_bytes: int | None = None,
) -> CompressionResult:
    """压缩单张图片，输出到 destination。

    参数：
        source: 输入图片路径。
        destination: 输出图片路径（目录不存在会自动创建）。
        quality: 1-100 的质量，越大越清晰。ignored when target_bytes is set。
        optimize: 是否启用编码器的无损优化步骤。
        target_bytes: 目标体积（字节）。设置后自动搜索质量，尽量压到该大小以内。
    """
    if not 1 <= quality <= 100:
        raise ValueError("quality 必须在 1-100 之间")
    if target_bytes is not None and target_bytes <= 0:
        raise ValueError("目标体积必须大于 0")

    src = Path(source)
    dst = Path(destination)
    if not src.is_file():
        raise FileNotFoundError(f"找不到输入图片：{src}")
    if src.suffix.lower() not in SUPPORTED_INPUT:
        raise ValueError(f"不支持的图片格式：{src.suffix}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    source_size = src.stat().st_size

    # 原图已经不超过目标：直接复制，不重编码（避免画质损失和越压越大）。
    if target_bytes is not None and source_size <= target_bytes:
        _, fmt, dimensions = _prepare_image(src)
        shutil.copy2(src, dst)
        return CompressionResult(
            source_path=str(src),
            output_path=str(dst),
            source_size=source_size,
            output_size=dst.stat().st_size,
            source_dimensions=dimensions,
            output_dimensions=dimensions,
            output_format=fmt,
            target_bytes=target_bytes,
            skipped=True,
        )

    image, fmt, dimensions = _prepare_image(src)
    try:
        used_quality = quality
        if target_bytes is not None:
            if fmt in _SEARCHABLE_FORMATS:
                used_quality, _ = _find_best_quality(image, fmt, target_bytes, optimize)
            else:
                # PNG/GIF 无法靠质量精确控制体积，用质量映射的压缩级别尽力而为。
                used_quality = max(1, min(100, (100 - quality) // 11 * 11 + 11))

        _write_image(image, dst, fmt, used_quality, optimize)
    finally:
        image.close()

    return CompressionResult(
        source_path=str(src),
        output_path=str(dst),
        source_size=src.stat().st_size,
        output_size=dst.stat().st_size,
        source_dimensions=dimensions,
        output_dimensions=dimensions,
        output_format=fmt,
        quality=used_quality,
        target_bytes=target_bytes,
    )


def load_preview(path: str | os.PathLike, max_size: tuple[int, int] = (360, 260)) -> Image.Image | None:
    """加载用于界面预览的缩略图（不写回磁盘）。"""
    try:
        with Image.open(path) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail(max_size, Image.Resampling.LANCZOS)
            return img.convert("RGB")
    except Exception:
        return None


def default_output_path(source: str | os.PathLike) -> str:
    """生成默认输出文件名：<原名>_compressed<扩展名>。"""
    src = Path(source)
    return str(src.with_name(f"{src.stem}_compressed{src.suffix}"))


def format_bytes(num_bytes: int) -> str:
    """把字节数格式化成人类可读的字符串。"""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"
