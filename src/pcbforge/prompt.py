"""豆包/Seedream 提示词：固定的三色契约 + AI 看图后写的"配色方案" + 底色语义 + 画布约束。

为什么要"配色方案"：只说"按明度合并"，模型和量化都会把蓝头发、蓝衣服判成黑，人物直接消失在阻焊底色里
（本项目 test/ 实测）。必须先由人或 AI 看图，逐个元素写清"它在 PCB 上变成什么"，再交给模型重绘。

方舟文档建议中文提示词 ≤300 字，所以契约部分写得很紧；超长时会给出警告。
"""
from __future__ import annotations

import json
from pathlib import Path

CONTRACT = (
    "重绘成PCB制版三色平涂稿：只用金RGB(199,141,70)、白RGB(255,255,255)、黑RGB(0,0,0)三种100%纯色，无深浅；"
    "禁止渐变、阴影、高光、半透明、网点、纹理、抗锯齿。构图、比例、元素位置、文字内容不变，只改配色和填充。"
    "线条清晰，细线可加粗但不粘连。扁平矢量风，无边框、水印、签名。"
)

PAPER = {
    "mask": "纸色、米色、浅色底纹改成纯黑（阻焊底色），金色只用于装饰和金属件，不要大面积铺金。",
    "silk": "纸色、米色底纹改成纯白，金色只用于装饰和金属件。",
    "gold": "底色改成金色。",
}

# 给 AI 写配色方案时的参考规则（写进 SKILL.md，也随 plan 模板输出）
PLAN_HINTS = [
    "深色、高饱和的彩色大色块（蓝/紫/绿/红的头发、衣服）不要直接变黑：改成『金色或白色描边 + 黑色填充』，必要时加少量白色高光线保留体积",
    "皮肤、脸部：白色填充 + 金色或黑色五官线；或黑色填充 + 白色轮廓，二选一，全图统一",
    "金属、装饰纹样、边框、徽章、钱币：金色",
    "文字：按原图颜色归到金或白，字形保持不变（后面可以用真字体重排）",
    "背景：按 paper 选项统一成黑或白",
]


def build_prompt(plan: list[dict] | None = None, paper: str | None = "mask",
                 canvas: tuple[int, int] | None = None, extra: str | None = None) -> dict:
    parts = [CONTRACT]
    if plan:
        lines = "；".join(f"{p['element']}→{p['to']}" for p in plan if p.get("element") and p.get("to"))
        if lines:
            parts.append("配色方案：" + lines + "。")
    if paper:
        parts.append(PAPER[paper])
    if canvas:
        w, h = canvas
        parts.append(f"画布{w}×{h}，不裁切不缩放主体。")
    if extra:
        parts.append(extra.strip())
    text = "".join(parts)
    n = len(text)
    warn = None
    if n > 300:
        warn = f"提示词 {n} 字，方舟建议中文 ≤300 字；过长时模型可能忽略后半段（配色方案写短一些）"
    return {"prompt": text, "chars": n, "warning": warn}


def plan_template(path: str | Path) -> Path:
    """写一个配色方案模板，让 AI/人看图后填写。"""
    path = Path(path)
    path.write_text(json.dumps({
        "_how": "看原图，逐个主要元素写它在 PCB 上变成什么（金/白/黑以及描边方式）。写完用 --plan 传给 gen/handoff。",
        "_hints": PLAN_HINTS,
        "paper": "mask",
        "plan": [
            {"element": "蓝色头发", "to": "金色描边加黑色填充，发丝用细金线"},
            {"element": "皮肤", "to": "白色填充，五官用黑线"},
            {"element": "边框花纹", "to": "金色"},
        ],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def load_plan(path: str | Path | None) -> tuple[list[dict] | None, str | None]:
    if not path:
        return None, None
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(d, list):
        return d, None
    return d.get("plan"), d.get("paper")
