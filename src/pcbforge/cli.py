"""pcbforge 命令行。`pcbforge <子命令> -h` 看参数。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .ark import DEFAULT_MODEL as _DEFAULT_MODEL


def _hole(a):
    if not a.hole_d:
        return None
    if a.hole_x is None or a.hole_y is None:
        return {"d": a.hole_d, "pos": "auto"}
    return {"d": a.hole_d, "x": a.hole_x, "y": a.hole_y}


def _p(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=1, default=str))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="pcbforge", description="彩图 → 豆包/Seedream 三色参考 → 装饰 PCB（嘉立创EDA）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("plan", help="写一份配色方案模板（看图后填写）")
    s.add_argument("--out", default="plan.json")

    s = sub.add_parser("prompt", help="只生成提示词（不调用任何服务）")
    s.add_argument("--in", dest="src", required=True)
    s.add_argument("--plan")
    s.add_argument("--paper", choices=["mask", "silk", "gold"])
    s.add_argument("--model", default=_DEFAULT_MODEL)

    s = sub.add_parser("gen", help="生成三色参考图：ark（默认）| handoff | browser（实验）")
    s.add_argument("--in", dest="src", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--provider", choices=["ark", "handoff", "browser"], default="ark")
    s.add_argument("--plan")
    s.add_argument("--paper", choices=["mask", "silk", "gold"])
    s.add_argument("--model", default=_DEFAULT_MODEL, help="seedream-4.0 | seedream-5.5 | ... 或完整模型 ID")
    s.add_argument("-n", type=int, default=2, help="候选张数（每张单独计费）")
    s.add_argument("--dry-run", action="store_true", help="只写请求和提示词，不联网不花钱")
    s.add_argument("--i-understand-doubao-tos-risk", dest="ack", action="store_true")

    s = sub.add_parser("intake", help="验收从豆包手动取回的 raw.png")
    s.add_argument("--dir", required=True)
    s.add_argument("--file")

    s = sub.add_parser("select", help="给多张候选打分")
    s.add_argument("--orig", required=True)
    s.add_argument("cands", nargs="+")

    s = sub.add_parser("quant", help="任意图 → 严格三色 + 验收")
    s.add_argument("--in", dest="src", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--width", type=float, help="成品宽度 mm（用来换算 mm/px）")
    s.add_argument("--mode", choices=["nearest", "rules"], default="nearest")
    s.add_argument("--bg-color", help="把接近该色（RRGGBB）的底纹强制归类，如纸色 F0BC81")
    s.add_argument("--bg-class", choices=["black", "white", "gold"], default="black")
    s.add_argument("--bg-tol", type=float, default=25.0, help="Lab ΔE 容差（默认 25；太大会把金边/白色也吞掉）")
    s.add_argument("--min-area-mm2", type=float, help="删除小于该面积的孤立碎点（会删设计碎点，慎用）")
    s.add_argument("--profile", choices=["jlc", "jlc-highprec", "generic"], default="jlc")

    s = sub.add_parser("verify", help="验收严格三色图")
    s.add_argument("--in", dest="src", required=True)
    s.add_argument("--width", type=float)
    s.add_argument("--profile", choices=["jlc", "jlc-highprec", "generic"], default="jlc")

    s = sub.add_parser("board", help="三色图 → 几何/checks/预览/EDA 脚本/Gerber")
    s.add_argument("--in", dest="src", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--width", type=float, required=True, help="成品宽 mm（矩形板=板宽；异形=画布宽）")
    s.add_argument("--height", type=float)
    s.add_argument("--name", default="pcbforge")
    s.add_argument("--shape", choices=["rect", "silhouette"], default="rect")
    s.add_argument("--corner-radius", type=float)
    s.add_argument("--outline-margin", type=float)
    s.add_argument("--hole-d", type=float, help="挂孔直径 mm（NPTH）")
    s.add_argument("--hole-x", type=float)
    s.add_argument("--hole-y", type=float, help="孔心到**上**边缘的距离 mm（图像坐标系，不是 CAD 的下边缘！）")
    s.add_argument("--back", default="auto", help="auto | same | through | none | <背面三色图路径>")
    s.add_argument("--mask-color", default="black")
    s.add_argument("--silk-color", default="white")
    s.add_argument("--ppm", type=float, help="工作栅格 px/mm（默认 20）")
    s.add_argument("--silk-clearance", type=float)
    s.add_argument("--min-feature", type=float, help="删掉细于该宽度(mm)的开窗/丝印（会删细节，默认不删）")
    s.add_argument("--profile", choices=["jlc", "jlc-highprec", "generic"], default="jlc")

    s = sub.add_parser("eda", help="经 Run API Gateway 把脚本送进嘉立创EDA")
    s.add_argument("action", choices=["status", "push"])
    s.add_argument("--script", help="create_in_eda.bridge.js")
    s.add_argument("--wait", type=float, default=90)

    s = sub.add_parser("run", help="一条龙：gen → select → quant → board")
    s.add_argument("--in", dest="src", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--width", type=float, required=True)
    s.add_argument("--raw", help="已有生成图（如 handoff/raw.png）时跳过生图")
    s.add_argument("--provider", choices=["ark", "handoff", "browser"], default="ark")
    s.add_argument("--plan")
    s.add_argument("--paper", choices=["mask", "silk", "gold"])
    s.add_argument("--model", default=_DEFAULT_MODEL)
    s.add_argument("-n", type=int, default=2)
    s.add_argument("--shape", choices=["rect", "silhouette"], default="rect")
    s.add_argument("--hole-d", type=float)
    s.add_argument("--hole-x", type=float)
    s.add_argument("--hole-y", type=float, help="孔心到**上**边缘的距离 mm（图像坐标系，不是 CAD 的下边缘！）")
    s.add_argument("--back", default="auto")
    s.add_argument("--name", default="pcbforge")
    s.add_argument("--i-understand-doubao-tos-risk", dest="ack", action="store_true")

    sub.add_parser("ocr", help="（可选）OCR 原图 → 文案表；参数见 pcbforge ocr -h", add_help=False)
    sub.add_parser("typeset", help="（可选）真字体重排文字；参数见 pcbforge typeset -h", add_help=False)
    sub.add_parser("mcp", help="启动 MCP 服务（stdio）")

    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("ocr", "typeset"):
        from .text import textspec, typeset
        return (textspec.main if argv[0] == "ocr" else typeset.main)(argv[1:])
    a = ap.parse_args(argv)
    from . import handoff, pipeline, prompt, quantize, select

    if a.cmd == "plan":
        _p({"written": str(prompt.plan_template(a.out))})
    elif a.cmd == "prompt":
        _p(pipeline.make_prompt(a.src, a.plan, a.paper, a.model))
    elif a.cmd == "gen":
        _p(pipeline.generate(a.src, a.out, a.provider, a.plan, a.paper, a.model, a.n, a.dry_run, a.ack))
    elif a.cmd == "intake":
        r = handoff.intake(a.dir, a.file)
        _p(r)
        return 0 if r["passed"] else 1
    elif a.cmd == "select":
        _p(select.select(a.cands, a.orig))
    elif a.cmd == "quant":
        r = pipeline.to_tricolor(a.src, a.out, a.width, a.mode, a.bg_color, a.bg_class, a.min_area_mm2, a.profile, a.bg_tol)
        _p({"classes": r["quantize"]["classes"], "verify_passed": r["verify"]["passed"],
            "checks": r["verify"]["checks"], "tricolor": r["tricolor"], "compare": r["compare"]})
        return 0 if r["verify"]["passed"] else 1
    elif a.cmd == "verify":
        from PIL import Image
        mmpp = a.width / Image.open(a.src).size[0] if a.width else None
        r = quantize.verify(a.src, mmpp, profile=a.profile)
        _p(r)
        return 0 if r["passed"] else 1
    elif a.cmd == "board":
        kw = dict(shape=a.shape, corner_radius=a.corner_radius, outline_margin=a.outline_margin, hole=_hole(a),
                  back=a.back, mask_color=a.mask_color, silk_color=a.silk_color, ppm=a.ppm,
                  silk_clearance=a.silk_clearance, min_feature=a.min_feature, profile=a.profile)
        r = pipeline.build(a.src, a.out, a.width, height_mm=a.height, name=a.name, **kw)
        _p(r)
        return 0 if r["passed_geometry_checks"] and r["gerber_passed"] else 1
    elif a.cmd == "eda":
        from . import bridge
        if a.action == "status":
            c = bridge.EdaClient()
            _p(c.connect(a.wait))
            c.close()
        else:
            if not a.script:
                ap.error("eda push 需要 --script create_in_eda.bridge.js")
            r = bridge.push_board(a.script, wait_connect_s=a.wait)
            _p(r)
            return 0 if r["ok"] else 1
    elif a.cmd == "run":
        out = Path(a.out)
        raw = a.raw
        if not raw:
            g = pipeline.generate(a.src, out, a.provider, a.plan, a.paper, a.model, a.n, False, a.ack)
            if g.get("status") != "ok":
                _p(g)
                print("\n生图尚未完成：按上面的说明拿到图后，用 --raw <图片> 重新运行 run。", file=sys.stderr)
                return 3
            raw = g["best"]
        t = pipeline.to_tricolor(raw, out / "tricolor", a.width)
        b = pipeline.build(t["tricolor"], out / "board", a.width, name=a.name, shape=a.shape, hole=_hole(a),
                           back=a.back)
        _p({"raw": raw, "tricolor": t["tricolor"], "verify_passed": t["verify"]["passed"], **b})
        return 0 if b["passed_geometry_checks"] else 1
    elif a.cmd == "mcp":
        from .mcp_server import main as mcp_main
        mcp_main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
