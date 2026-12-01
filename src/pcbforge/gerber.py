# -*- coding: utf-8 -*-
"""geometry.json → RS-274X Gerber（几何直出，用于第 4 级验证）。

这不是 EDA 原生导出。它把工程自己的 geometry.json 转成标准 Gerber，
用来回答一个问题：**我们声称的几何，按 Gerber 语义解释出来还是不是同一个形状？**

产物（每层一个文件）：
    board_outline.gm1   Profile,NP
    copper_top.gtl      Copper,L1,Top
    copper_bot.gbl      Copper,L2,Bot
    mask_top.gts        Soldermask,Top        ← 阻焊开窗（正片）
    mask_bot.gbs        Soldermask,Bot
    silk_top.gto        Legend,Top
    silk_bot.gbo        Legend,Bot
    drill.drl           Excellon（当前工程无孔时只写头，另行标注）
    manifest.json       每层的 source 数、环数、坐标范围、换算参数

坐标：geometry 用 mil；Gerber 用 %MOIN + %FSLAX46Y46 → 值 = mil × 1000（整数，1e-6 inch）。
极性：每个 source 的外环 LPD，孔环 LPC（孔一定画在它自己的外环之后）。
注意：LPC 会清除已绘内容，因此要求同一层的 source 互不重叠——本工程的连通块分割满足这一点。

用法：
    python -m pcbforge.gerber --geo <geometry.json> --out <dir> [--name 前缀]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

# 几何键 → (文件名, X2 FileFunction)
LAYERS = [
    ('outline', 'board_outline.gm1', 'Profile,NP'),
    ('copperFront', 'copper_top.gtl', 'Copper,L1,Top'),
    ('copperBack', 'copper_bot.gbl', 'Copper,L2,Bot'),
    ('front', 'mask_top.gts', 'Soldermask,Top'),
    ('back', 'mask_bot.gbs', 'Soldermask,Bot'),
    ('silkFront', 'silk_top.gto', 'Legend,Top'),
    ('silkBack', 'silk_bot.gbo', 'Legend,Bot'),
]

SCALE = 1000  # mil → 1e-6 inch


def split_rings(source):
    """source 可以是单环 [x,y,'L',...] 或环的列表 [[...],[...]]；统一成环列表。"""
    if not source:
        return []
    if isinstance(source[0], (int, float, str)):
        return [source]
    return list(source)


def ring_points(ring):
    """[x0,y0,'L',x1,y1,...] → [(x0,y0),(x1,y1),...]；跳过 'L' 等标记。"""
    pts = []
    i = 0
    while i < len(ring):
        token = ring[i]
        if isinstance(token, str):
            i += 1
            continue
        pts.append((float(ring[i]), float(ring[i + 1])))
        i += 2
    return pts


def fmt(value):
    return str(int(round(value * SCALE)))


def emit_ring(lines, pts):
    if len(pts) < 3:
        return 0
    x0, y0 = pts[0]
    lines.append(f'X{fmt(x0)}Y{fmt(y0)}D02*')
    for x, y in pts[1:]:
        lines.append(f'X{fmt(x)}Y{fmt(y)}D01*')
    lines.append(f'X{fmt(x0)}Y{fmt(y0)}D01*')
    return 1


def point_in_ring(pt, ring):
    """射线法；用于确认孔环落在自己的外环内（否则 LPC 会误伤邻居）。"""
    x, y = pt
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def build_profile(sources, file_function):
    """Profile,NP 按规范用零尺寸圆孔径描边（draw），不做 G36 区域填充。

    规范原文：profile 层 "defines the outline or profile by drawing it with a
    zero size aperture"，且 "A circle aperture with diameter zero can be used
    for creating a draw ... e.g., an outline"。
    """
    lines = []
    xs, ys = [], []
    draws = 0
    for source in sources:
        for ring in split_rings(source):
            pts = ring_points(ring)
            if len(pts) < 3:
                continue
            x0, y0 = pts[0]
            lines.append(f'X{fmt(x0)}Y{fmt(y0)}D02*')
            for x, y in pts[1:]:
                lines.append(f'X{fmt(x)}Y{fmt(y)}D01*')
                draws += 1
            lines.append(f'X{fmt(x0)}Y{fmt(y0)}D01*')
            draws += 1
            xs.extend(p[0] for p in pts)
            ys.extend(p[1] for p in pts)

    header = [
        '%TF.GenerationSoftware,pcbforge,gerber_from_geometry,1.0*%',
        f'%TF.FileFunction,{file_function}*%',
        '%FSLAX46Y46*%',
        '%MOIN*%',
        '%LPD*%',
        '%ADD10C,0.000000*%',
        'D10*',
        'G01*',
    ]
    text = '\n'.join(header + lines + ['M02*']) + '\n'
    extent = [min(xs), min(ys), max(xs), max(ys)] if xs and ys else None
    return text, {
        'file_function': file_function,
        'sources': len(sources),
        'rings': 0,
        'draws': draws,
        'holes': 0,
        'extent_mil': extent,
        'note': 'profile drawn with zero-size aperture per spec',
    }


def build_layer_file(geometry, key, file_function):
    sources = geometry.get(key)
    if not sources:
        # 有些版本把图层放在 layers 子对象里（TOKENcard V1）
        sources = (geometry.get('layers') or {}).get(key)
    sources = sources or []
    # outline 是单条环路径（[x,y,'L',...]），不是"源列表"，需要包一层
    if sources and isinstance(sources[0], (int, float, str)):
        sources = [sources]

    if key == 'outline':
        return build_profile(sources, file_function)

    body = []
    ring_count = 0
    holes = 0
    holes_outside = 0
    xs, ys = [], []

    def _bbox_area(src):
        r = split_rings(src)
        pts = ring_points(r[0]) if r else []
        if not pts:
            return 0.0
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (max(xs) - min(xs)) * (max(ys) - min(ys))

    # 容器先画、被包含的岛后画：否则容器的 LPC 孔会把先画的岛一起擦掉
    for source in sorted(sources, key=_bbox_area, reverse=True):
        rings = split_rings(source)
        if not rings:
            continue
        outer = ring_points(rings[0])
        if len(outer) < 3:
            continue
        body.append('%LPD*%')
        body.append('G36*')
        ring_count += emit_ring(body, outer)
        body.append('G37*')
        for hole in rings[1:]:
            pts = ring_points(hole)
            if len(pts) < 3:
                continue
            if not point_in_ring(pts[0], outer):
                holes_outside += 1
            body.append('%LPC*%')
            body.append('G36*')
            ring_count += emit_ring(body, pts)
            body.append('G37*')
            holes += 1
        body.append('%LPD*%')
        xs.extend(p[0] for p in outer)
        ys.extend(p[1] for p in outer)

    header = [
        '%TF.GenerationSoftware,pcbforge,gerber,2.0*%',
        f'%TF.FileFunction,{file_function}*%',
        '%FSLAX46Y46*%',
        '%MOIN*%',
        '%LPD*%',
        '%ADD10C,0.010000*%',
        'D10*',
        'G01*',
    ]
    text = '\n'.join(header + body + ['M02*']) + '\n'
    extent = None
    if xs and ys:
        extent = [min(xs), min(ys), max(xs), max(ys)]  # mil
    return text, {
        'file_function': file_function,
        'sources': len(sources),
        'rings': ring_count,
        'holes': holes,
        'holes_outside_outer': holes_outside,
        'extent_mil': extent,
    }


def build_drill(geometry):
    """NPTH 挂孔 → Excellon（METRIC）。坐标与 Gerber 同原点：mil × 0.0254 = mm。"""
    hole = geometry.get('hole')
    if not hole:
        return None, 'geometry has hole=null: no drill file emitted (an empty Excellon is not a valid deliverable)'
    d = float(hole['d_mm'])
    x = float(hole['x_mil']) * 0.0254
    y = float(hole['y_mil']) * 0.0254
    lines = ['M48', '; pcbforge NPTH drill (direct from geometry, not an EDA export)',
             ';#@! TF.FileFunction,NonPlated,1,2,NPTH', 'METRIC,TZ', f'T1C{d:.3f}', '%', 'G90', 'G05', 'T1',
             f'X{x:.4f}Y{y:.4f}', 'T0', 'M30']
    return '\n'.join(lines) + '\n', f'1 NPTH hole d={d}mm'


def export_gerber(geo_path, out_dir):
    """geometry.json → 7 层 RS-274X + 可选 drill.drl + manifest.json。返回 manifest。"""
    geo = json.loads(Path(geo_path).read_text(encoding='utf-8'))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        'source_geometry': str(Path(geo_path).resolve()),
        'geometry_version': geo.get('version'),
        'units': 'mil in geometry, 1e-6 inch in gerber',
        'format': '%FSLAX46Y46*% / %MOIN*%',
        'note': 'direct-from-geometry Gerber for verification; NOT an EDA native export',
        'layers': {},
    }
    for key, filename, fn in LAYERS:
        text, info = build_layer_file(geo, key, fn)
        (out / filename).write_text(text, encoding='utf-8', newline='\n')
        info['filename'] = filename
        manifest['layers'][key] = info
    drill_text, note = build_drill(geo)
    if drill_text:
        (out / 'drill.drl').write_text(drill_text, encoding='utf-8', newline='\n')
    manifest['drill'] = {'filename': 'drill.drl' if drill_text else None, 'note': note}
    (out / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                                       encoding='utf-8', newline='\n')
    return manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--geo', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    m = export_gerber(args.geo, args.out)
    print(json.dumps({'out': args.out, 'drill': m['drill']['note'],
                      'sources_total': sum(v['sources'] for v in m['layers'].values())}, ensure_ascii=False))


if __name__ == '__main__':
    main()
