"""校验 EDA 里的背面内容是否符合 geometry.json 声明的约定（双面板方向自检）。

两种约定，由 geometry.json 的 `mirroring.bottom_art_storage` 声明：

  · pre_mirrored_x_of_back_view —— 背面按板轴镜像存储（`--back same`，默认）
  · same_as_front               —— 背面与正面同坐标（`--back through`）

本脚本读回 EDA 实机图元，**分别按两种假设**各算一次最近邻距离，取更吻合的那个作为
"EDA 实际状态"，再与声明比对：一致 exit 0，不一致 exit 1。

> 底层在画布/3D 里到底怎么翻，**以人在 EDA 里看到的为准**（实测嘉立创EDA专业版
> 的 3D 背面按存储内容呈现）。要背面在 3D 里正读就用 `--back through`；
> 要按 PCB 印刷惯例（从背面板子看字正）就用默认的 `--back same`。

用法：
    python tools/verify_back_mirror.py --geometry work/board/geometry.json
    python tools/verify_back_mirror.py --geometry work/board/geometry.json --port 49621

退出码：0 = 与声明一致；1 = 不一致；2 = 连不上 EDA / 数据不全。
"""
from __future__ import annotations

import argparse
import bisect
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


def _dist(centers_b, centers_a, mirror: bool, board_w: float, tol_mm: float):
    """底层各中心到『顶层（镜像 或 同坐标）』的最近 x 距离：返回 (中位 mm, 超差个数)。"""
    ref = sorted((board_w - x) if mirror else x for x in centers_a)
    out = []
    for x in centers_b:
        i = bisect.bisect_left(ref, x)
        cand = [abs(ref[j] - x) for j in (i - 1, i) if 0 <= j < len(ref)]
        out.append(min(cand) if cand else float("inf"))
    out.sort()
    return out[len(out) // 2] * MIL, sum(1 for d in out if d * MIL > tol_mm)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--geometry", required=True, help="work/board/geometry.json")
    ap.add_argument("--port", type=int, default=49620)
    ap.add_argument("--tol-mm", type=float, default=0.5)
    args = ap.parse_args(argv)

    geo = json.load(open(args.geometry, encoding="utf-8"))
    board_w = geo["board"]["size_mm"][0] / MIL
    declared = (geo.get("mirroring") or {}).get("bottom_art_storage", "unknown")
    try:
        rows = _rpc(args.port, JS)
    except Exception as e:
        print(f"连不上 EDA（端口 {args.port}）：{e}")
        return 2

    layers: dict[int, list] = {}
    for L, cx, cy in rows:
        layers.setdefault(int(L), []).append(cx)

    print(f"geometry : {args.geometry}")
    print(f"声明约定 : {declared}")
    print(f"板宽 {board_w:.1f} mil | EDA 图元 {len(rows)} 个 | 各层 "
          f"{dict(sorted((k, len(v)) for k, v in layers.items()))}\n")

    verdicts = []
    for top, bot, name in PAIRS:
        A, B = layers.get(top, []), layers.get(bot, [])
        if not A or not B:
            print(f"{name}: 数据不全（层 {top}={len(A)}, {bot}={len(B)}），跳过")
            continue
        med_m, out_m = _dist(B, A, True, board_w, args.tol_mm)
        med_s, out_s = _dist(B, A, False, board_w, args.tol_mm)
        actual = "pre_mirrored" if (out_m, med_m) <= (out_s, med_s) else "same_as_front"
        print(f"{name}（{len(A)} vs {len(B)}）")
        print(f"   假设按板轴镜像  : 中位 {med_m:.4f} mm | 超差 {out_m}")
        print(f"   假设与正面同坐标: 中位 {med_s:.4f} mm | 超差 {out_s}")
        print(f"   → EDA 实际是: {actual}")
        verdicts.append(actual)

    if not verdicts:
        print("\n无法判定")
        return 2
    actual = max(set(verdicts), key=verdicts.count)
    print(f"\nEDA 实际: {actual} | geometry 声明: {declared}")
    if declared.startswith("pre_mirrored") and actual == "pre_mirrored":
        print("结论：一致 —— 背面按板轴镜像存储（PCB 印刷惯例：从背面板子看，图案是正的）。")
        return 0
    if declared.startswith("same_as_front") and actual == "same_as_front":
        print("结论：一致 —— 背面与正面同坐标（画布里看底层正读；从背面板子看会左右反）。")
        return 0
    print("结论：不一致 —— EDA 里的背面方向与 geometry.json 声明不符"
          "（脚本被改过？有人手工镜像过？）")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
