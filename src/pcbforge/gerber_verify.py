# -*- coding: utf-8 -*-
"""独立解析 Gerber / Excellon，回读几何并出具第 4 级验证报告。

刻意不复用生成器的任何代码：从文本重新解析格式、光圈、极性、区域环，
用 shoelace 反算每层面积，再与 checks.json 的声明值比对。
这样生成的错误不会在验证里被同一份逻辑"抵消"。

检查项：
  1. 七个层文件齐全，%TF.FileFunction 与预期一致
  2. 能完整解析（无未知指令、无缺省格式声明）
  3. 各区坐标范围落在板框内（容差 0.001 mm）
  4. 板框尺寸与 checks.board.size_mm 一致（容差 0.01 mm）
  5. 每层区域数与 manifest 的 source 数一致
  6. 阻焊/丝印面积与 checks 声明值一致（相对误差 ≤0.5%）

用法：
    python -m pcbforge.gerber_verify --dir <gerber 目录> [--checks <checks.json>] [--json out.json]
退出码：0 全部通过 / 1 有失败项
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

INCH_TO_MM = 25.4
MIL2_TO_MM2 = 0.00064516

EXPECT = {
    'board_outline.gm1': 'Profile',
    'copper_top.gtl': 'Copper,L1,Top',
    'copper_bot.gbl': 'Copper,L2,Bot',
    'mask_top.gts': 'Soldermask,Top',
    'mask_bot.gbs': 'Soldermask,Bot',
    'silk_top.gto': 'Legend,Top',
    'silk_bot.gbo': 'Legend,Bot',
}

COORD_RE = re.compile(r'^(?:G0?1)?(?:X(-?\d+))?(?:Y(-?\d+))?(?:D0?([123]))?\*$')
ADD_RE = re.compile(r'^ADD(\d+)([A-Za-z_]+),(.+)$')
FS_RE = re.compile(r'^FSLAX(\d)(\d)Y(\d)(\d)$')
TF_RE = re.compile(r'^TF\.FileFunction,(.+)$')


def shoelace(pts):
    if len(pts) < 3:
        return 0.0
    area = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        area += x1 * y2 - x2 * y1
    return area / 2.0


def parse_gerber(path: Path):
    text = path.read_text(encoding='utf-8', errors='replace').splitlines()
    state = {
        'file_function': None,
        'unit': None,
        'format': None,
        'apertures': [],
        'regions': 0,
        'polarity_segments': {'D': 0, 'C': 0},
        'unknown': [],
        'd01': 0,
        'd02': 0,
        'd03': 0,
        'extent_mil': None,
        'area_mm2': 0.0,
        'area_by_polarity_mm2': {'D': 0.0, 'C': 0.0},
        'closed': False,
    }
    polarity = 'D'
    in_region = False
    ring = []
    cur = (0.0, 0.0)
    xs, ys = [], []

    def flush_ring():
        nonlocal ring
        if len(ring) >= 3:
            a = abs(shoelace(ring)) * MIL2_TO_MM2
            state['area_mm2'] += a if polarity == 'D' else -a
            state['area_by_polarity_mm2'][polarity] += a
        ring = []

    for raw in text:
        line = raw.strip()
        if not line:
            continue
        if line.startswith('G04'):
            continue
        if line.startswith('%'):
            inner = line[1:]
            if inner.endswith('%'):
                inner = inner[:-1]
            for part in filter(None, inner.split('*')):
                part = part.strip()
                if not part:
                    continue
                m = FS_RE.match(part)
                if m:
                    state['format'] = f'{m.group(1)}.{m.group(2)}'
                    continue
                if part.startswith('MO'):
                    state['unit'] = part[2:4]
                    continue
                m = TF_RE.match(part)
                if m:
                    state['file_function'] = m.group(1).strip()
                    continue
                m = ADD_RE.match(part)
                if m:
                    state['apertures'].append({'code': int(m.group(1)), 'type': m.group(2), 'params': m.group(3)})
                    continue
                if part == 'LPD':
                    polarity = 'D'
                    state['polarity_segments']['D'] += 1
                    continue
                if part == 'LPC':
                    polarity = 'C'
                    state['polarity_segments']['C'] += 1
                    continue
                if part in ('FSLAX46Y46', 'MOIN', 'MOMM') or part.startswith('TF.'):
                    continue
                state['unknown'].append(part[:40])
            continue
        if line in ('G36*',):
            in_region = True
            ring = []
            continue
        if line in ('G37*',):
            flush_ring()
            state['regions'] += 1
            in_region = False
            continue
        if line in ('G01*', 'G70*', 'G71*', 'M02*', 'M00*'):
            if line == 'M02*':
                state['closed'] = True
            continue
        if line.startswith('G54D') or (line.startswith('D') and line.endswith('*') and line[1:-1].isdigit()):
            continue
        m = COORD_RE.match(line)
        if not m:
            state['unknown'].append(line[:40])
            continue
        x, y, d = m.group(1), m.group(2), m.group(3)
        if x is not None:
            cur = (int(x) / 1000.0, cur[1])
        if y is not None:
            cur = (cur[0], int(y) / 1000.0)
        code = d or '1'
        if code == '1':
            state['d01'] += 1
            if in_region:
                ring.append(cur)
            xs.append(cur[0]); ys.append(cur[1])
        elif code == '2':
            state['d02'] += 1
            if in_region and ring:
                flush_ring()
            if in_region:
                ring = [cur]
            xs.append(cur[0]); ys.append(cur[1])
        else:
            state['d03'] += 1
            xs.append(cur[0]); ys.append(cur[1])

    if xs and ys:
        state['extent_mil'] = [min(xs), min(ys), max(xs), max(ys)]
    state['area_mm2'] = round(state['area_mm2'], 4)
    for k in state['area_by_polarity_mm2']:
        state['area_by_polarity_mm2'][k] = round(state['area_by_polarity_mm2'][k], 4)
    return state


def to_mm(extent_mil):
    if not extent_mil:
        return None
    return [round(v * INCH_TO_MM / 1000.0, 4) for v in extent_mil]


def pick(checks, *path, default=None):
    cur = checks
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def verify_dir(gdir, checks_path=None, json_path=None, quiet=False):
    """独立回读 Gerber 目录，返回 report（report['passed'] 为总判定）。"""
    class _A:
        pass
    args = _A()
    args.checks, args.json = checks_path, json_path
    gdir = Path(gdir)
    manifest = {}
    mpath = gdir / 'manifest.json'
    if mpath.exists():
        manifest = json.loads(mpath.read_text(encoding='utf-8'))

    checks = {}
    if args.checks:
        checks = json.loads(Path(args.checks).read_text(encoding='utf-8'))

    report = {'dir': str(gdir.resolve()), 'files': {}, 'checks': [], 'passed': True}

    def check(name, ok, detail):
        report['checks'].append({'name': name, 'ok': bool(ok), 'detail': detail})
        if not ok:
            report['passed'] = False

    parsed = {}
    for filename, expect_fn in EXPECT.items():
        path = gdir / filename
        if not path.exists():
            check(f'exists:{filename}', False, 'missing')
            continue
        st = parse_gerber(path)
        parsed[filename] = st
        st['extent_mm'] = to_mm(st['extent_mil'])
        report['files'][filename] = st
        check(f'format:{filename}', st['format'] == '4.6' and st['unit'] == 'IN',
              f"format={st['format']} unit={st['unit']}")
        check(f'filefunction:{filename}', (st['file_function'] or '').startswith(expect_fn),
              f"got={st['file_function']} expect={expect_fn}")
        check(f'parsed:{filename}', not st['unknown'], f"unknown={st['unknown'][:3]}")
        check(f'closed:{filename}', st['closed'], 'M02 present')

    # 板框尺寸
    outline = parsed.get('board_outline.gm1')
    board_mm = None
    if outline and outline['extent_mm']:
        x0, y0, x1, y1 = outline['extent_mm']
        board_mm = [round(x1 - x0, 3), round(y1 - y0, 3)]
        report['board_mm'] = board_mm
        declared = pick(checks, 'board', 'size_mm')
        if declared:
            dx = abs(board_mm[0] - declared[0])
            dy = abs(board_mm[1] - declared[1])
            check('board_size', dx <= 0.01 and dy <= 0.01,
                  f'gerber={board_mm} checks={declared} d=({dx:.4f},{dy:.4f})')

    # 所有层不得超出板框
    if outline and outline['extent_mm']:
        ox0, oy0, ox1, oy1 = outline['extent_mm']
        tol = 0.001
        for filename, st in report['files'].items():
            if filename == 'board_outline.gm1' or not st['extent_mm']:
                continue
            ex0, ey0, ex1, ey1 = st['extent_mm']
            inside = ex0 >= ox0 - tol and ey0 >= oy0 - tol and ex1 <= ox1 + tol and ey1 <= oy1 + tol
            check(f'inside_board:{filename}', inside,
                  f'layer=[{ex0},{ey0},{ex1},{ey1}] board=[{ox0},{oy0},{ox1},{oy1}]')

    # 区域数与 manifest 对齐
    for key, info in (manifest.get('layers') or {}).items():
        fn = info.get('filename')
        st = report['files'].get(fn)
        if not st:
            continue
        if fn == 'board_outline.gm1':
            # Profile 层按规范用零尺寸孔径描边，不应有区域
            check(f'profile_drawn:{fn}', st['regions'] == 0 and st['d01'] == info.get('draws'),
                  f"regions={st['regions']} d01={st['d01']} draws={info.get('draws')}")
            zero = [a for a in st['apertures'] if a['type'] == 'C' and float(a['params']) == 0.0]
            check(f'profile_zero_aperture:{fn}', bool(zero), f'apertures={st["apertures"]}')
            continue
        check(f'source_count:{fn}', st['regions'] == info.get('rings'),
              f"regions={st['regions']} rings={info.get('rings')} sources={info.get('sources')}")
        check(f'hole_count:{fn}', st['polarity_segments']['C'] == info.get('holes'),
              f"LPC={st['polarity_segments']['C']} holes={info.get('holes')}")
        check(f'holes_inside:{fn}', info.get('holes_outside_outer', 0) == 0,
              f"outside={info.get('holes_outside_outer', 0)}")

    # 面积比对（相对误差 ≤0.5%）
    def compare(label, filename, expected):
        st = report['files'].get(filename)
        if not st or expected in (None, 0):
            return
        got = st['area_mm2']
        rel = abs(got - expected) / expected
        check(label, rel <= 0.005, f'gerber={got} checks={expected} rel={rel:.5%}')

    front_gold = pick(checks, 'faces', 'front', 'gold_mm2')
    front_silk = pick(checks, 'faces', 'front', 'silk_area_mm2')
    back_gold = pick(checks, 'faces', 'bottom_stored', 'gold_mm2') or pick(checks, 'faces', 'back', 'gold_mm2')
    back_silk = pick(checks, 'faces', 'bottom_stored', 'silk_area_mm2') or pick(checks, 'faces', 'back', 'silk_area_mm2')
    compare('area:mask_top', 'mask_top.gts', front_gold)
    compare('area:silk_top', 'silk_top.gto', front_silk)
    single_sided = (manifest.get('layers', {}).get('back', {}).get('sources', 0) == 0)
    if single_sided:
        # 单面板：反面层本来就是空的，不要拿正面面积去比
        for fn in ('mask_bot.gbs', 'silk_bot.gbo'):
            st = report['files'].get(fn)
            if st:
                check(f'single_sided_empty:{fn}', st['regions'] == 0 and st['area_mm2'] == 0,
                      f"regions={st['regions']} area={st['area_mm2']}")
    else:
        compare('area:mask_bot', 'mask_bot.gbs', back_gold or front_gold)
        compare('area:silk_bot', 'silk_bot.gbo', back_silk or front_silk)

    report['summary'] = {
        'board_mm': report.get('board_mm'),
        'area_mm2': {fn: st['area_mm2'] for fn, st in report['files'].items()},
        'regions': {fn: st['regions'] for fn, st in report['files'].items()},
        'failed': [c['name'] for c in report['checks'] if not c['ok']],
    }

    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                   encoding='utf-8', newline='\n')

    if not quiet:
        failed = report['summary']['failed']
        print(f"board = {report.get('board_mm')} mm  checks = {len(report['checks'])}  failed = {len(failed)}")
        for name in failed:
            print('  FAIL', name)
        print('RESULT =', 'PASS' if report['passed'] else 'FAIL')
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--checks')
    ap.add_argument('--json')
    a = ap.parse_args()
    rep = verify_dir(a.dir, a.checks, a.json)
    raise SystemExit(0 if rep['passed'] else 1)


if __name__ == '__main__':
    main()
