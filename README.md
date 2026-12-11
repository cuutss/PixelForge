# PixelForge

一个以「目标体积」为核心的轻量级桌面图片压缩工具，用 Python + Tkinter + Pillow 从零实现。

## 核心理念

压缩图片的本质目的通常是**减小文件体积**（比如压到 2 MB 以内方便上传），而不是纠结某个质量参数。所以 PixelForge 不让你调无意义的滑块——**你只管说要压到多大，剩下的交给算法**。

## 功能（v0.2）

- 输入目标大小（如 `1.5 MB` / `800 KB`），自动压缩到不超过该体积
- **二分搜索**质量参数：在 JPEG / WebP 上以最少的试压次数找到「刚好达标且画质最高」的质量值
- 显示的体积是**真实编码后的字节数**，不是估算值，所以和实际结果完全一致
- 原图 / 压缩结果并排即时预览
- 统计：目标大小、实际大小、是否达标、减少百分比、采用质量、尺寸、格式
- 压缩在后台线程执行，界面不卡顿

## 为什么目标大小可以做到准确？

- **估算（如 quality 80 → 原图的 X%）不可靠**：不同图片内容差异巨大，误差常有 20%–50%。
- **真实试压才准**：算法在内存里实际编码图片并读取字节数，不做任何猜测。JPEG / WebP 的质量与体积近似单调，二分搜索通常 6–7 次试压就能锁定目标，误差可控制在 1% 以内。
- **极端情况如实反馈**：如果压到最低质量仍超过目标（图片内容太复杂），界面会明确提示「未达标」，而不是骗你。

## 运行

需要 Python 3.9+ 与 Pillow：

```bash
pip install -r requirements.txt
python run.py
```

也可以：`python -m pixelforge`

## 项目结构

```
PixelForge/
├── run.py                 # 启动入口
├── app.py                 # Tkinter GUI
├── pixelforge/
│   ├── __init__.py
│   ├── __main__.py        # python -m pixelforge
│   └── core.py            # 压缩核心 + 二分搜索
├── tests/
│   └── test_core.py       # 单元测试
├── requirements.txt
└── README.md
```

## 测试

```bash
python -m unittest discover -s tests
```

## 设计说明

- **二分搜索**：对 JPEG / WebP，在质量 1–100 上二分，每次在内存中编码并测量字节数，找到不超过目标的最大质量。
- **格式差异**：PNG 无损、GIF 调色板，质量对体积控制不连续，这类格式用压缩级别尽力而为；JPEG / WebP 才能精确达标。
- **EXIF 方向**：压缩前用 `ImageOps.exif_transpose` 校正方向，避免重编码后图片旋转。
- **线程模型**：GUI 线程只负责渲染，压缩在 `threading.Thread` 中执行，完成后用 `root.after` 回到主线程更新界面。

## 后续可扩展

批量处理、格式转换、拖放多文件、对比预览滑块。

## 许可证

MIT License — 详见 [LICENSE](LICENSE)。
