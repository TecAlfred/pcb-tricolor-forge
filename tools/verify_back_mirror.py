"""验证 EDA 板子里的背面是不是"正面的板轴镜像"（双面板方向自检）。

背景：双面装饰板要求"从背面看图案是正的"。实现上必须是**存储坐标已镜像**
（x → 板宽 − x），这样 EDA 从背面看时再翻一次，正好正读。
如果没镜像，背面图案会左右反（可从顶视图看底层时发现字是正的 → 那就是错的）。

本脚本同时读 geometry.json 和 EDA 实机图元，逐层比较：
  · 底层图元中心 到 顶层图元镜像中心 的距离
  · 距离全 0 → 背面已正确镜像
  · 距离明显（>0.5mm 占比高）→ 背面没镜像，需要在 EDA 里手工修（见下面 --hint）

用法：
    python tools/verify_back_mirror.py --geometry work/board/geometry.json
    python tools/verify_back_mirror.py --geometry work/board/geometry.json --port 49621

EDA 手工修法（脚本判不过时）：
    图层页隐藏「顶层」与「其他」→ 全选 → 右键/变换 → **镜像** → 保存
    （先隐藏顶层，否则会把正面一起镜像掉）

退出码：0 = 背面已正确镜像；1 = 未镜像/数据不全；2 = 连不上 EDA。
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request

MIL = 0.0254
PAIRS = ((5, 6, "阻焊开窗"), (3, 4, "丝印"))


def _rpc(port: int, code: str, timeout: float = 120.0):
    wins = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/eda-windows", timeout=10).read())
    wid = wins.get("activeWindowId")
    if not wid:
        raise RuntimeError("没有活动的 EDA 窗口")
    req = urllib.request.Request(f"http://127.0.0.1:{port}/execute",
                                 data=json.dumps({"code": code, "windowId": wid}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode()).get("result")


JS = r"""
const all = await eda.pcb_PrimitiveImage.getAll();
const o = [];
for (const im of all) o.push([im.layer, im.x + im.width / 2, im.y + im.height / 2]);
return o;
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--geometry", required=True, help="work/board/geometry.json")
    ap.add_argument("--port", type=int, default=49620)
    ap.add_argument("--tol-mm", type=float, default=0.5)
    ap.add_argument("--hint", action="store_true", help="判不过时打印 EDA 手工修法")
    args = ap.parse_args(argv)

    geo = json.load(open(args.geometry, encoding="utf-8"))
    board_w = geo["board"]["size_mm"][0] / MIL
    try:
        rows = _rpc(args.port, JS)
    except Exception as e:
        print(f"连不上 EDA（端口 {args.port}）：{e}")
        return 2

    layers: dict[int, list] = {}
    for L, cx, cy in rows:
        layers.setdefault(int(L), []).append(cx)

    print(f"geometry: {args.geometry}")
    print(f"板宽 {board_w:.1f} mil | EDA 图元 {len(rows)} 个 | 各层 {dict(sorted((k, len(v)) for k, v in layers.items()))}\n")

    bad = 0
    for top, bot, name in PAIRS:
        A, B = layers.get(top, []), layers.get(bot, [])
        if not A or not B:
            print(f"{name}: 数据不全（层 {top}={len(A)}, {bot}={len(B)}），跳过")
            bad += 1
            continue
        mirrored = sorted(board_w - x for x in A)
        # 双指针最近邻
        import bisect
        diffs = []
        for x in B:
            i = bisect.bisect_left(mirrored, x)
            cand = [abs(mirrored[j] - x) for j in (i - 1, i) if 0 <= j < len(mirrored)]
            diffs.append(min(cand) if cand else float("inf"))
        diffs.sort()
        med = diffs[len(diffs) // 2] * MIL
        p90 = diffs[int(len(diffs) * 0.9)] * MIL
        outliers = sum(1 for d in diffs if d * MIL > args.tol_mm)
        ok = outliers == 0
        print(f"{name}（{len(A)} vs {len(B)}）: 中位 {med:.4f} mm | p90 {p90:.4f} mm | "
              f">{args.tol_mm}mm 的 {outliers} 个 → {'✓ 已正确镜像' if ok else '✗ 不是镜像'}")
        if not ok:
            bad += 1

    print()
    if bad:
        print("结论：背面方向不对。")
        if args.hint:
            print("EDA 里修：图层页隐藏「顶层」与「其他」→ 全选 → 变换/右键 → 镜像 → 保存")
            print("（先隐藏顶层，否则会把正面一起镜像）")
        return 1
    print("结论：背面已按板轴镜像，从背面看图案是正的，不需要再手工全选镜像。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
