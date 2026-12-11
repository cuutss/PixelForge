"""PixelForge：轻量级图片压缩工具。"""

from .core import (
    CompressionResult,
    compress_image,
    default_output_path,
    format_bytes,
    load_preview,
)

__version__ = "0.2.0"
__all__ = [
    "CompressionResult",
    "compress_image",
    "default_output_path",
    "format_bytes",
    "load_preview",
]
