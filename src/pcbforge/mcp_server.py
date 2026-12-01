"""pcbforge MCP 服务（stdio）。给 Claude Desktop / Claude Code / Cursor / Trae 等客户端调用。

工具与 CLI 一一对应，全部落盘、返回路径与摘要（不回传大图/大 JSON，避免撑爆上下文）。
会花钱的只有 pcb_generate(provider="ark", dry_run=False)；会动 EDA 的只有 pcb_eda_push。
EDA 桥在本进程里常驻（第一次调用 eda 工具时启动），所以不需要另开 node。
"""
from __future__ import annotations

import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from . import __version__, pipeline, prompt as P
from . import handoff as H

INSTRUCTIONS = """装饰 PCB 流水线：原图 → 豆包/Seedream 三色重绘 → 严格三色 → 板几何 → 嘉立创EDA 脚本 / Gerber。
顺序：先看原图写配色方案（pcb_plan_template 的提示），pcb_prompt 预览提示词 → pcb_generate（先 dry_run=true 给用户看费用）
→ 查看 contact_sheet/best → pcb_quantize → pcb_build_board → 把 preview.png 给用户看 → 用户同意后 pcb_eda_push。
三色固定：金 #C78D46 = 铜∩开窗(ENIG)，白 #FFFFFF = 丝印，黑 #000000 = 阻焊底色。
没有第 3~5 级证据（实机 EDA / Gerber / 板厂 DFM）时，不要说"能下单"。"""

mcp = FastMCP("pcbforge", instructions=INSTRUCTIONS)
_eda = {"client": None}


def _short(d):
    return json.loads(json.dumps(d, ensure_ascii=False, default=str))


@mcp.tool()
def pcb_plan_template(out_path: str) -> dict:
    """写配色方案模板 JSON。看原图后把每个主要元素在 PCB 上变成什么（金/白/黑、描边方式）填进去。"""
    return {"written": str(P.plan_template(out_path)), "hints": P.PLAN_HINTS}


@mcp.tool()
def pcb_prompt(image: str, plan_path: str | None = None, paper: str | None = "mask",
               model: str = "seedream-5.5") -> dict:
    """只生成提示词与目标画布尺寸，不调用任何服务。paper: mask(纸色→黑) | silk(→白) | gold。"""
    return _short(pipeline.make_prompt(image, plan_path, paper, model))


@mcp.tool()
def pcb_generate(image: str, out_dir: str, provider: str = "ark", plan_path: str | None = None,
                 paper: str | None = "mask", model: str = "seedream-5.5", n: int = 2,
                 dry_run: bool = True, i_understand_doubao_tos_risk: bool = False) -> dict:
    """生成三色参考图。provider: ark（火山方舟官方 API，需 ARK_API_KEY，按张计费）| handoff（写交接包，
    用户自己去豆包生成）| browser（实验：操作用户登录的豆包网页，违反用户协议风险自负，需显式确认）。
    默认 dry_run=true：只写请求和费用预估。没有 Key 时自动退回 handoff。"""
    r = pipeline.generate(image, out_dir, provider, plan_path, paper, model, n, dry_run,
                          i_understand_doubao_tos_risk)
    if r.get("run"):
        r["run"] = {k: r["run"].get(k) for k in ("model", "size", "n", "estimated_cost_cny", "candidates",
                                                 "dry_run") if k in r["run"]}
    return _short(r)


@mcp.tool()
def pcb_intake(handoff_dir: str, file: str | None = None) -> dict:
    """验收用户从豆包手动取回的图（比例、三色贴合度、构图、水印）。"""
    return _short(H.intake(handoff_dir, file))


@mcp.tool()
def pcb_quantize(raw_image: str, out_dir: str, width_mm: float | None = None, mode: str = "nearest",
                 bg_color: str | None = None, bg_class: str = "black", min_area_mm2: float | None = None,
                 bg_tol: float = 25.0) -> dict:
    """任意图 → 严格三色（P 模式，物理上只有 3 色）+ 验收报告。bg_color 用于把纸色底纹强制归到 bg_class。"""
    r = pipeline.to_tricolor(raw_image, out_dir, width_mm, mode, bg_color, bg_class, min_area_mm2, "jlc", bg_tol)
    return _short({"tricolor": r["tricolor"], "compare": r["compare"], "classes": r["quantize"]["classes"],
                   "verify_passed": r["verify"]["passed"],
                   "checks": [c for c in r["verify"]["checks"] if not c["ok"]]})


@mcp.tool()
def pcb_build_board(tricolor: str, out_dir: str, width_mm: float, height_mm: float | None = None,
                    name: str = "pcbforge", shape: str = "rect", hole_d_mm: float | None = None,
                    hole_x_mm: float | None = None, hole_y_mm: float | None = None, back: str = "auto",
                    mask_color: str = "black", silk_color: str = "white", profile: str = "jlc",
                    min_feature_mm: float = 0.0) -> dict:
    """严格三色图 → 板框/NPTH 挂孔/双面铜/开窗/丝印几何 + checks.json + 工艺预览 + EDA 脚本 + Gerber 直出与独立回读。
    shape: rect | silhouette。back: auto | same(背面同图、可读) | through | none | <背面三色图路径>。
    min_feature_mm>0 会删掉细于该宽度的开窗/丝印（删细节，需用户同意）。"""
    hole = None
    if hole_d_mm:
        hole = {"d": hole_d_mm, "pos": "auto"} if hole_x_mm is None or hole_y_mm is None else \
            {"d": hole_d_mm, "x": hole_x_mm, "y": hole_y_mm}
    return _short(pipeline.build(tricolor, out_dir, width_mm, height_mm=height_mm, name=name, shape=shape,
                                 hole=hole, back=back, mask_color=mask_color, silk_color=silk_color,
                                 profile=profile, min_feature=min_feature_mm))


def _client(wait_s: float):
    from .bridge import EdaClient
    if _eda["client"] is None:
        _eda["client"] = EdaClient()
        return _eda["client"].connect(wait_s)
    return _eda["client"].health()


@mcp.tool()
def pcb_eda_status(wait_s: float = 20) -> dict:
    """检查嘉立创EDA 是否已通过 Run API Gateway 连上（必要时在本进程起兼容桥并等待）。"""
    return _short(_client(wait_s))


@mcp.tool()
def pcb_eda_push(bridge_script: str, wait_s: float = 60, max_wait_s: float = 180) -> dict:
    """把 create_in_eda.bridge.js 送进当前打开的空白 PCB 图页并轮询到完成。会在用户的 EDA 里创建图元——先征得同意。
    max_wait_s 默认 180 秒：MCP 工具是同步调用，等太久会让客户端以为卡死；长任务请用 pcb_eda_status 继续查。"""
    from .bridge import push_board
    _client(wait_s)
    return _short(push_board(bridge_script, client=_eda["client"], log=lambda *_: None,
                             max_wait_s=max_wait_s))


@mcp.tool()
def pcb_version() -> dict:
    """版本与三色契约。"""
    from .palette import HEX, ROLE
    return {"version": __version__, "palette": HEX, "roles": ROLE}


def main():
    mcp.run()


if __name__ == "__main__":
    main()
