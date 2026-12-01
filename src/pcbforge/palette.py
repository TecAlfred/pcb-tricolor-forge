"""三色契约与图像 IO。

三色是硬契约（用户指定，不可改）：
    金 RGB(199,141,70)  #C78D46  → 该面铜 ∩ 该面阻焊开窗（ENIG 沉金）
    白 RGB(255,255,255) #FFFFFF  → 普通丝印
    黑 RGB(0,0,0)       #000000  → 阻焊覆盖底色（不画任何图元）
label 索引固定：0=gold 1=white 2=black。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

GOLD = (199, 141, 70)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
PALETTE = (GOLD, WHITE, BLACK)
NAMES = ("gold", "white", "black")
IDX = {n: i for i, n in enumerate(NAMES)}
HEX = {"gold": "#C78D46", "white": "#FFFFFF", "black": "#000000"}
ROLE = {
    "gold": "铜层 ∩ 阻焊开窗（ENIG 沉金）",
    "white": "普通丝印",
    "black": "阻焊覆盖底色",
}


def load_rgb(path: str | Path, bg=(255, 255, 255)) -> np.ndarray:
    """读成 (H,W,3) uint8；透明像素压到 bg 上。"""
    img = Image.open(path)
    img.load()
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        base = Image.new("RGBA", rgba.size, tuple(bg) + (255,))
        img = Image.alpha_composite(base, rgba).convert("RGB")
    else:
        img = img.convert("RGB")
    return np.asarray(img, dtype=np.uint8).copy()


def save_rgb(arr: np.ndarray, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.asarray(arr, dtype=np.uint8), "RGB").save(path)
    return path


def render(labels: np.ndarray) -> np.ndarray:
    return np.array(PALETTE, dtype=np.uint8)[labels]


def save_palette_png(labels: np.ndarray, path: str | Path) -> Path:
    """P 模式索引图：调色板只有 3 项，文件结构上不可能出现第 4 种颜色。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.fromarray(labels.astype(np.uint8), "P")
    pal = [c for rgb in PALETTE for c in rgb]
    img.putpalette(pal + [0] * (768 - len(pal)))
    img.save(path, optimize=True)
    return path


def load_labels(path: str | Path) -> np.ndarray:
    """读严格三色图 → labels。P 模式按索引读；RGB 模式要求像素精确等于调色板。"""
    img = Image.open(path)
    if img.mode == "P":
        pal = img.getpalette()[:9]
        if [tuple(pal[i:i + 3]) for i in range(0, 9, 3)] == list(PALETTE):
            lab = np.asarray(img, dtype=np.uint8)
            if lab.max() <= 2:
                return lab.astype(np.uint8)
    rgb = load_rgb(path)
    lab = np.full(rgb.shape[:2], 255, np.uint8)
    for i, c in enumerate(PALETTE):
        lab[np.all(rgb == np.array(c, np.uint8), axis=-1)] = i
    if (lab == 255).any():
        n = int((lab == 255).sum())
        raise ValueError(f"{path} 不是严格三色图（{n} 个像素不在调色板内），先跑 quantize")
    return lab


def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    a = np.asarray(rgb, dtype=np.float64) / 255.0
    a = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124564, 0.3575761, 0.1804375],
                  [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = (a @ m.T) / np.array([0.95047, 1.0, 1.08883])
    d = 6.0 / 29.0
    f = np.where(xyz > d ** 3, np.cbrt(xyz), xyz / (3 * d * d) + 4.0 / 29.0)
    return np.stack([116 * f[..., 1] - 16,
                     500 * (f[..., 0] - f[..., 1]),
                     200 * (f[..., 1] - f[..., 2])], axis=-1)


PALETTE_LAB = srgb_to_lab(np.array(PALETTE, dtype=np.uint8))


def hex_to_rgb(s: str) -> tuple[int, int, int]:
    s = s.strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"颜色格式应为 RRGGBB：{s}")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
