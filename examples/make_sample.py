"""生成示例图 examples/sample_art.png（确定性，可重复）。

为什么用脚本生成而不是提交 PNG：
  * 仓库里少一个二进制；
  * `git` 里能 diff；
  * CI 和本地拿到的是同一张图。

用法：python examples/make_sample.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent / "sample_art.png"


def main() -> Path:
    w, h = 600, 300
    im = Image.new("RGB", (w, h), (240, 188, 129))            # 纸色底纹（离金比离白近）
    d = ImageDraw.Draw(im)
    d.rectangle([20, 20, w - 20, h - 20], outline=(200, 150, 60), width=8)
    d.ellipse([200, 80, 330, 210], fill=(40, 70, 200))        # 蓝色色块（最近色会判成黑）
    d.ellipse([230, 110, 300, 180], fill=(250, 250, 250))
    d.rectangle([380, 120, 540, 170], fill=(255, 255, 255))
    for i in range(6):                                        # 一组细竖线：用来触发细线告警
        d.line([60 + 20 * i, 60, 60 + 20 * i, 240], fill=(10, 10, 10), width=4)
    im = im.filter(ImageFilter.GaussianBlur(1.2))              # 模拟抗锯齿/过渡色
    im.save(OUT)
    print(OUT)
    return OUT


if __name__ == "__main__":
    main()
