"""端到端流水线：CLI 和 MCP 共用这一层。每一步都把产物和报告落盘，可以从任意一步续跑。

    原图 ──prompt(配色方案)──► 生图（ark | handoff | browser）──► 候选打分 select
        ──► quantize 严格三色 ──► verify ──► [可选 text: ocr+typeset] ──► board 几何+checks
        ──► create_in_eda.js（manual / bridge）──► mock ──► gerber 直出 + 独立回读 ──► [eda push]
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import ark, eda_script, geometry, gerber, gerber_verify, handoff, prompt as P, quantize, select


def make_prompt(src, plan_path=None, paper=None, model=ark.DEFAULT_MODEL, extra=None) -> dict:
    plan, plan_paper = P.load_plan(plan_path)
    _, spec = ark.resolve_model(model)
    w, h = handoff.canvas_of(src)
    W, H = ark.size_for(spec, w, h)
    return {**P.build_prompt(plan, paper or plan_paper or "mask", (W, H), extra), "canvas": [W, H],
            "plan_used": bool(plan)}


def generate(src, outdir, provider="ark", plan_path=None, paper=None, model=ark.DEFAULT_MODEL, n=2,
             dry_run=False, acknowledged=False) -> dict:
    outdir = Path(outdir)
    pr = make_prompt(src, plan_path, paper, model)
    if provider == "handoff" or (provider == "ark" and not dry_run and not ark.load_api_key()):
        info = handoff.write_handoff(src, outdir / "handoff", pr["prompt"], tuple(pr["canvas"]))
        return {"provider": "handoff", "reason": "no ARK_API_KEY" if provider == "ark" else "requested",
                "prompt": pr, **info, "status": "waiting_for_user"}
    if provider == "browser":
        from . import browser
        r = browser.run(src, pr["prompt"], outdir / "browser", acknowledged=acknowledged)
        sel = select.select([r["raw"]], src, outdir / "browser" / "selection.json")
        return {"provider": "browser", "prompt": pr, "best": r["raw"], "selection": sel, "status": "ok"}
    gdir = outdir / "gen"
    rec = ark.generate(src, gdir, pr["prompt"], model=model, n=n, size="x".join(map(str, pr["canvas"])),
                       dry_run=dry_run)
    if dry_run:
        return {"provider": "ark", "dry_run": True, "prompt": pr, "run": rec}
    cands = [gdir / c["file"] for c in rec["candidates"] if c.get("file")]
    if not cands:
        return {"provider": "ark", "status": "failed", "run": rec}
    sel = select.select(cands, src, gdir / "selection.json")
    select.contact_sheet(src, cands, gdir / "candidates.png")
    shutil.copyfile(sel["best"], gdir / "best.png")
    return {"provider": "ark", "prompt": pr, "run": rec, "selection": sel, "best": str(gdir / "best.png"),
            "contact_sheet": str(gdir / "candidates.png"), "status": "ok",
            **({"size_warning": rec["size_warning"]} if rec.get("size_warning") else {})}


def to_tricolor(raw, outdir, width_mm=None, mode="nearest", bg_color=None, bg_class="black",
                min_area_mm2=None, profile="jlc", bg_tol=25.0) -> dict:
    from PIL import Image
    w, _ = Image.open(raw).size
    mmpp = (width_mm / w) if width_mm else None
    q = quantize.quantize(raw, outdir, mode=mode, bg_color=bg_color, bg_class=bg_class, bg_tol=bg_tol, mm_per_px=mmpp,
                          min_area_mm2=min_area_mm2)
    v = quantize.verify(Path(outdir) / "tricolor.png", mm_per_px=mmpp, profile=profile)
    (Path(outdir) / "verify.json").write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"quantize": q, "verify": v, "tricolor": str(Path(outdir) / "tricolor.png"),
            "compare": str(Path(outdir) / "compare.png")}


def build(tricolor, outdir, width_mm, name="pcbforge", **kw) -> dict:
    r = geometry.build_board(tricolor, outdir, width_mm, name=name, **kw)
    outdir = Path(outdir)
    scripts = eda_script.write_scripts(outdir / "geometry.json", outdir)
    gm = gerber.export_gerber(outdir / "geometry.json", outdir / "gerber")
    gv = gerber_verify.verify_dir(outdir / "gerber", outdir / "checks.json", outdir / "gerber" / "report.json",
                                  quiet=True)
    checks = json.loads((outdir / "checks.json").read_text(encoding="utf-8"))
    checks["validation_stage"]["4_gerber"] = ("pass（几何直出 + 独立解析；不是 EDA 原生导出）" if gv["passed"]
                                              else f"fail: {gv['summary']['failed'][:5]}")
    (outdir / "checks.json").write_text(json.dumps(checks, ensure_ascii=False, indent=1), encoding="utf-8")
    soft_fail = [c["name"] for c in checks["checks"] if c["soft"] and not c["ok"]]
    return {"outdir": str(outdir), "passed_geometry_checks": checks["passed_geometry_checks"],
            "gerber_passed": gv["passed"], "gold_ratio": checks["gold_surface_ratio"],
            "warnings": checks["warnings"], "soft_failures": soft_fail,
            "image_counts": r["geometry"]["delivery"]["image_counts"], "scripts": scripts,
            "preview": str(outdir / "preview.png"), "validation_stage": checks["validation_stage"],
            "drill": gm["drill"]["note"]}
