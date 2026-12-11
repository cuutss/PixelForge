"""压缩核心的单元测试：python -m unittest discover -s tests"""

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from pixelforge import compress_image, default_output_path, format_bytes


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _make_image(self, name="sample.jpg", size=(800, 600)):
        path = self.dir / name
        img = Image.new("RGB", size)
        # 造纹理，使压缩有可观察的体积变化
        for x in range(0, size[0], 8):
            for y in range(0, size[1], 8):
                img.putpixel((x, y), ((x * 3) % 256, (y * 5) % 256, (x + y) % 256))
        img.save(path, quality=95)
        return path

    def test_jpeg_compression_reduces_size_and_keeps_dimensions(self):
        src = self._make_image()
        dst = self.dir / "out.jpg"
        result = compress_image(src, dst, quality=60)
        self.assertTrue(dst.exists())
        self.assertLess(result.output_size, result.source_size)
        self.assertEqual(result.source_dimensions, (800, 600))
        self.assertEqual(result.output_dimensions, (800, 600))
        self.assertEqual(result.output_format, "JPEG")
        self.assertEqual(result.quality, 60)
        with Image.open(dst) as img:
            self.assertEqual(img.size, (800, 600))

    def test_png_output(self):
        src = self.dir / "sample.png"
        Image.new("RGB", (100, 100), (200, 100, 50)).save(src)
        dst = self.dir / "out.png"
        result = compress_image(src, dst, quality=50)
        self.assertEqual(result.output_format, "PNG")
        self.assertTrue(dst.exists())

    def test_webp_output(self):
        src = self.dir / "sample.webp"
        Image.new("RGB", (100, 100), (10, 20, 30)).save(src, "WEBP", quality=90)
        dst = self.dir / "out.webp"
        result = compress_image(src, dst, quality=40)
        self.assertEqual(result.output_format, "WEBP")
        self.assertTrue(dst.exists())

    def test_target_size_jpeg(self):
        """目标体积：JPEG 应自动搜索质量，输出不超过目标且贴近目标。"""
        src = self._make_image()
        target = 40 * 1024  # 40 KB
        dst = self.dir / "target.jpg"
        result = compress_image(src, dst, target_bytes=target)
        self.assertTrue(result.within_target)
        self.assertLessEqual(result.output_size, target)
        # 二分应找到贴近目标的最大质量，而不是压到最低
        self.assertGreater(result.output_size, target * 0.85)
        self.assertIsNotNone(result.quality)
        self.assertEqual(result.target_bytes, target)

    def test_target_size_webp(self):
        src = self.dir / "sample.webp"
        img = Image.new("RGB", (600, 400))
        for x in range(0, 600, 10):
            for y in range(0, 400, 10):
                img.putpixel((x, y), ((x * 7) % 256, (y * 3) % 256, (x * y) % 256))
        img.save(src, "WEBP", quality=95)
        target = 30 * 1024
        dst = self.dir / "target.webp"
        result = compress_image(src, dst, target_bytes=target)
        self.assertLessEqual(result.output_size, target)

    def test_target_too_small_reports_not_within(self):
        """目标小到质量 1 也达不到时，应如实标记未达标。"""
        src = self._make_image()
        dst = self.dir / "tiny.jpg"
        result = compress_image(src, dst, target_bytes=1)
        self.assertFalse(result.within_target)
        self.assertEqual(result.quality, 1)

    def test_target_larger_than_source_skips_reencoding(self):
        """目标比原图还大时，应原样复制，不重编码（不损失画质、不变大）。"""
        src = self._make_image()
        dst = self.dir / "big_target.jpg"
        result = compress_image(src, dst, target_bytes=100 * 1024 * 1024)
        self.assertTrue(result.skipped)
        self.assertTrue(result.within_target)
        self.assertEqual(result.output_size, result.source_size)
        self.assertEqual(dst.read_bytes(), src.read_bytes())

    def test_invalid_quality(self):
        src = self._make_image()
        with self.assertRaises(ValueError):
            compress_image(src, self.dir / "out.jpg", quality=0)

    def test_invalid_target(self):
        src = self._make_image()
        with self.assertRaises(ValueError):
            compress_image(src, self.dir / "out.jpg", target_bytes=0)

    def test_default_output_path(self):
        result = default_output_path("C:/photos/vacation.JPG")
        self.assertTrue(result.endswith("vacation_compressed.JPG"))
        self.assertIn("photos", result)

    def test_format_bytes(self):
        self.assertEqual(format_bytes(512), "512 B")
        self.assertTrue(format_bytes(2048).endswith("KB"))
        self.assertTrue(format_bytes(3 * 1024 * 1024).endswith("MB"))


if __name__ == "__main__":
    unittest.main()
