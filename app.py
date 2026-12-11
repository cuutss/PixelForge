"""PixelForge GUI：基于 Tkinter 的「目标体积」图片压缩器。

核心交互：
- 用户填写目标大小（如 1.5 MB / 800 KB），点击压缩。
- 后台自动搜索最合适的质量参数，使输出体积尽量贴近目标。
- 界面不暴露无意义的 quality 滑块，只关心最终体积。
"""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from pixelforge import __version__, compress_image, default_output_path, load_preview
from pixelforge.core import SUPPORTED_INPUT, format_bytes


class PixelForgeApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"PixelForge 图片压缩器 v{__version__}")
        self.root.geometry("860x600")
        self.root.minsize(760, 540)

        self.source_path: str | None = None
        self.source_size: int = 0
        self.source_dimensions: tuple[int, int] | None = None
        self.result_preview: ImageTk.PhotoImage | None = None
        self.source_preview: ImageTk.PhotoImage | None = None
        self._busy = False

        self._build_ui()

    # ---------- UI 构建 ----------
    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=16)
        main.pack(fill=tk.BOTH, expand=True)

        header = ttk.Frame(main)
        header.pack(fill=tk.X, pady=(0, 12))
        ttk.Label(header, text="PixelForge", font=("Segoe UI", 20, "bold")).pack(side=tk.LEFT)
        ttk.Label(header, text="  指定目标体积，自动压到刚刚好", foreground="#666").pack(side=tk.LEFT, pady=(8, 0))

        # 文件选择区
        file_frame = ttk.LabelFrame(main, text="1. 选择图片", padding=10)
        file_frame.pack(fill=tk.X, pady=(0, 10))
        self.path_var = tk.StringVar(value="尚未选择图片")
        ttk.Label(file_frame, textvariable=self.path_var, foreground="#444").pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.source_info_var = tk.StringVar(value="原图：—")
        ttk.Label(file_frame, textvariable=self.source_info_var, foreground="#0a6", font=("Segoe UI", 9, "bold")).pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Button(file_frame, text="浏览...", command=self._choose_file, width=10).pack(side=tk.RIGHT, padx=(8, 0))

        middle = ttk.Frame(main)
        middle.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        preview_frame = ttk.LabelFrame(middle, text="预览", padding=8)
        preview_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        preview_frame.columnconfigure(0, weight=1)
        preview_frame.columnconfigure(1, weight=1)
        ttk.Label(preview_frame, text="原图", anchor=tk.CENTER).grid(row=0, column=0, sticky="ew")
        ttk.Label(preview_frame, text="压缩结果", anchor=tk.CENTER).grid(row=0, column=1, sticky="ew")
        self.original_label = ttk.Label(preview_frame, background="#f0f0f0", anchor=tk.CENTER)
        self.original_label.grid(row=1, column=0, sticky="nsew", padx=(0, 4), pady=4)
        self.result_label = ttk.Label(preview_frame, background="#f0f0f0", anchor=tk.CENTER)
        self.result_label.grid(row=1, column=1, sticky="nsew", padx=(4, 0), pady=4)
        preview_frame.rowconfigure(1, weight=1)

        control_frame = ttk.LabelFrame(middle, text="2. 压缩设置", padding=12)
        control_frame.pack(side=tk.RIGHT, fill=tk.Y, padx=(10, 0))

        ttk.Label(control_frame, text="输出格式：保持原格式", foreground="#444").pack(anchor=tk.W)
        ttk.Label(control_frame, text="尺寸：与原图一致", foreground="#444").pack(anchor=tk.W, pady=(2, 14))

        ttk.Label(control_frame, text="目标大小", font=("Segoe UI", 10, "bold")).pack(anchor=tk.W)
        target_row = ttk.Frame(control_frame)
        target_row.pack(fill=tk.X, pady=(4, 2))
        self.target_var = tk.StringVar(value="1")
        self.unit_var = tk.StringVar(value="MB")
        ttk.Entry(target_row, textvariable=self.target_var, width=10).pack(side=tk.LEFT)
        unit_combo = ttk.Combobox(
            target_row, textvariable=self.unit_var, values=["MB", "KB"], state="readonly", width=6
        )
        unit_combo.current(0)
        unit_combo.pack(side=tk.LEFT, padx=(4, 0))
        self.target_hint_var = tk.StringVar(value="例如 1.5 MB 或 800 KB")
        ttk.Label(control_frame, textvariable=self.target_hint_var, foreground="#666", wraplength=240).pack(anchor=tk.W, pady=(2, 14))
        # 两个 trace 必须在 hint 变量创建之后再绑定
        self.target_var.trace_add("write", lambda *_: self._on_target_change())
        self.unit_var.trace_add("write", lambda *_: self._on_target_change())

        ttk.Label(control_frame, text="输出文件：").pack(anchor=tk.W)
        self.output_var = tk.StringVar(value="")
        ttk.Entry(control_frame, textvariable=self.output_var, width=28, state="readonly").pack(fill=tk.X, pady=2)
        ttk.Button(control_frame, text="修改另存路径", command=self._choose_output).pack(anchor=tk.W, pady=(2, 10))

        self.compress_btn = ttk.Button(control_frame, text="开始压缩", command=self._start_compress, width=24)
        self.compress_btn.pack(pady=4)
        self.status_var = tk.StringVar(value="就绪")
        ttk.Label(control_frame, textvariable=self.status_var, foreground="#0a6", wraplength=240).pack(pady=(8, 0))

        stats_frame = ttk.LabelFrame(main, text="压缩统计", padding=10)
        stats_frame.pack(fill=tk.X)
        self.stats_var = tk.StringVar(value="选择图片并设置目标大小后，点击开始压缩。")
        ttk.Label(stats_frame, textvariable=self.stats_var, foreground="#333").pack(anchor=tk.W)

    def _choose_file(self) -> None:
        path = filedialog.askopenfilename(
            title="选择图片",
            filetypes=[("图片文件", "*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff *.gif"), ("所有文件", "*.*")],
        )
        if path:
            self._set_source(path)

    def _set_source(self, path: str) -> None:
        suffix = Path(path).suffix.lower()
        if suffix not in SUPPORTED_INPUT:
            messagebox.showerror("不支持的格式", f"暂不支持：{suffix or '无扩展名'}")
            return
        self.source_path = path
        self.path_var.set(path)
        self.output_var.set(default_output_path(path))

        # 读取原图真实字节数与像素尺寸
        self.source_size = Path(path).stat().st_size
        try:
            with Image.open(path) as img:
                self.source_dimensions = img.size
        except Exception:
            self.source_dimensions = None
        dims = f" {self.source_dimensions[0]}×{self.source_dimensions[1]}" if self.source_dimensions else ""
        self.source_info_var.set(f"原图：{format_bytes(self.source_size)}{dims}")

        # 目标默认设为原图的一半，给用户一个直观起点
        self.target_var.set(f"{self.source_size / 2 / (1024 * 1024):.2f}")
        self.unit_var.set("MB")
        self.status_var.set("已选择图片，已填入建议目标（原图的一半）")
        self.stats_var.set("原图信息已显示在上方；调整目标大小后点击开始压缩。")

        preview = load_preview(path)
        if preview is not None:
            self.source_preview = ImageTk.PhotoImage(preview)
            self.original_label.config(image=self.source_preview, text="")
        else:
            self.original_label.config(image="", text="预览失败")
        self.result_label.config(image="", text="等待压缩")
        self.result_preview = None
        self._on_target_change()

    def _choose_output(self) -> None:
        if not self.source_path:
            messagebox.showinfo("提示", "请先选择一张图片")
            return
        current = self.output_var.get() or default_output_path(self.source_path)
        path = filedialog.asksaveasfilename(
            title="另存为", initialfile=Path(current).name,
            defaultextension=Path(current).suffix,
            filetypes=[("图片文件", "*.jpg *.jpeg *.png *.webp *.gif"), ("所有文件", "*.*")],
        )
        if path:
            self.output_var.set(path)

    def _on_target_change(self) -> None:
        """目标值变化时，实时显示它相当于原图的百分比。"""
        target = self._parse_target_bytes()
        if self.source_size and target:
            pct = target / self.source_size * 100
            self.target_hint_var.set(f"目标约为原图的 {pct:.0f}%（原图 {format_bytes(self.source_size)}）")
        else:
            self.target_hint_var.set("例如 1.5 MB 或 800 KB；选图后会显示相对原图的比例")

    def _parse_target_bytes(self) -> int | None:
        raw = self.target_var.get().strip()
        if not raw:
            return None
        try:
            value = float(raw)
        except ValueError:
            return None
        if value <= 0:
            return None
        factor = 1024 * 1024 if self.unit_var.get() == "MB" else 1024
        return int(value * factor)

    def _start_compress(self) -> None:
        if not self.source_path or self._busy:
            messagebox.showinfo("提示", "请先选择一张图片") if not self.source_path else None
            return
        target = self._parse_target_bytes()
        if target is None:
            messagebox.showerror("输入错误", "请输入有效的目标大小（正数）")
            return
        if Path(self.output_var.get()).suffix.lower() not in SUPPORTED_INPUT:
            messagebox.showerror("错误", "输出文件扩展名必须是支持的图片格式")
            return
        self._busy = True
        self.compress_btn.config(state=tk.DISABLED)
        self.status_var.set("压缩中（正在自动搜索最佳质量）...")
        threading.Thread(target=self._compress_worker, args=(target,), daemon=True).start()

    def _compress_worker(self, target: int) -> None:
        try:
            result = compress_image(
                self.source_path,
                self.output_var.get(),
                target_bytes=target,
            )
            preview = load_preview(result.output_path)
            self.root.after(0, self._on_success, result, preview)
        except Exception as exc:  # noqa: BLE001 - GUI 中统一展示错误
            self.root.after(0, self._on_error, str(exc))

    def _on_success(self, result, preview) -> None:
        self._busy = False
        self.compress_btn.config(state=tk.NORMAL)
        if result.skipped:
            self.status_var.set(f"原图已小于目标，已原样保存：{result.output_path}")
            self.stats_var.set(
                f"原图 {format_bytes(result.source_size)} 已小于目标 {format_bytes(result.target_bytes)}，"
                f"无需压缩，已原样复制（画质无损）。\n"
                f"尺寸 {result.output_dimensions[0]}×{result.output_dimensions[1]} ｜ 格式 {result.output_format}"
            )
        else:
            status = "完成" if result.within_target else "完成（已压到最低质量，仍高于目标）"
            self.status_var.set(f"{status}：{result.output_path}")
            flag = "✓ 达标" if result.within_target else "✗ 未达标（图片内容太复杂）"
            self.stats_var.set(
                f"目标：{format_bytes(result.target_bytes)} ｜ 实际：{format_bytes(result.output_size)} {flag}\n"
                f"原始：{format_bytes(result.source_size)} → 压缩后：{format_bytes(result.output_size)} ｜ "
                f"减少 {result.saved_ratio * 100:.1f}% ｜ 采用质量 {result.quality} ｜ "
                f"尺寸 {result.output_dimensions[0]}×{result.output_dimensions[1]} ｜ 格式 {result.output_format}"
            )
        if preview is not None:
            self.result_preview = ImageTk.PhotoImage(preview)
            self.result_label.config(image=self.result_preview, text="")

    def _on_error(self, message: str) -> None:
        self._busy = False
        self.compress_btn.config(state=tk.NORMAL)
        self.status_var.set("压缩失败")
        messagebox.showerror("压缩失败", message)


def main() -> None:
    root = tk.Tk()
    style = ttk.Style()
    if "clam" in style.theme_names():
        style.theme_use("clam")
    PixelForgeApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
