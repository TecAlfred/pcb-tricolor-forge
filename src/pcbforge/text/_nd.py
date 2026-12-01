"""scipy.ndimage 的极小子集（纯 numpy），只为让旧的 typeset 逻辑不依赖 scipy。"""
from __future__ import annotations

import numpy as np

from .. import imgops


def binary_fill_holes(mask):
    return imgops.fill_holes(mask)


def label(mask, structure=None):
    conn = 8 if structure is not None and np.asarray(structure).sum() == 9 else 4
    return imgops.label(mask, conn)


def sum(input, labels, index):  # noqa: A001 - 与 scipy 同名
    w = np.bincount(np.asarray(labels).ravel(), weights=np.asarray(input, float).ravel())
    return [float(w[i]) if i < len(w) else 0.0 for i in index]


def distance_transform_edt(mask):
    """近似：chessboard 剥皮深度（笔画 p05 统计足够；不是精确欧氏距离）。"""
    return imgops.chessboard_depth(mask).astype(float)


def maximum_filter(a, size=3):
    r = size // 2
    p = np.pad(a, r, mode="edge")
    out = a.copy()
    H, W = a.shape
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out = np.maximum(out, p[r + dy:r + dy + H, r + dx:r + dx + W])
    return out
