---
name: pcb-tricolor
description: 把一张彩色插画/票券/图案做成装饰 PCB 挂件或卡片（沉金+黑阻焊+白丝印）。流程：AI 看图写配色方案 → 豆包/火山方舟 Seedream 重绘成只含金RGB(199,141,70)/白/黑三种 100% 纯色的参考图 → 本地强制三色量化与验收 → 生成板框、真实 NPTH 挂孔、双面铜/阻焊开窗/丝印几何与 checks.json → 嘉立创EDA专业版脚本（手动导入或经 Run API Gateway 自动送入）→ Gerber 直出与独立回读。用户提到"PCB 挂件/钥匙扣/装饰板/金色PCB/把图做成PCB/三色图/豆包生图做PCB"时使用。
license: MIT
compatibility: 需要 Python 3.10+ 与 `pip install pcb-tricolor-forge`（命令 pcbforge）；生图走火山方舟需 ARK_API_KEY；自动送 EDA 需嘉立创EDA专业版 + Run API Gateway 扩展 + 官方 easyeda-api-skill（https://github.com/easyeda/easyeda-api-skill，本项目只引用不打包，详见 references/eda-gateway.md）。
metadata:
  version: "2.1.0"
  workflow: "plan → generate → select → quantize → board → eda"
---

# 彩图 → 三色参考 → 装饰 PCB

三色是硬契约，不能改：

| 颜色 | RGB | PCB 上是什么 |
|---|---|---|
| 金 | 199,141,70 `#C78D46` | 该面铜 ∩ 该面阻焊开窗，表面处理 ENIG 沉金 |
| 白 | 255,255,255 | 普通丝印 |
| 黑 | 0,0,0 | 阻焊覆盖的底色，不画任何图元 |

**分工**：豆包/Seedream 负责"按语义重绘"（蓝头发 → 金描边+黑填充），本地 `quant` 负责"每个像素只能是三色之一"。只做其中一步都不行：模型一定有过渡色；只做本地量化，深色彩色区域会整块变黑、人物消失。

## 工作流（每个 ⏸ 都要停下来给用户看）

0. **环境**：`pcbforge --help` 能跑；没有就 `pip install "pcb-tricolor-forge[mcp]"`（或仓库里 `pip install -e ".[mcp]"`）。如果有 MCP 工具 `pcb_*`，优先用工具，参数与下面的命令一一对应。
1. **问清物理参数**（已给出的不重复问）：成品宽度 mm、矩形卡片还是按外形切（`--shape rect|silhouette`）、要不要挂孔及孔径、背面（同图/空白/另一张图）、阻焊颜色（默认黑）。
2. **看图写配色方案**：`pcbforge plan --out work/plan.json`，打开原图，把每个主要元素写成 `{"element": "...", "to": "..."}`。规则：
   - 深色高饱和大色块（蓝/紫/绿头发、衣服）→ "金色描边加黑色填充"，不要直接写"黑"；
   - 皮肤/脸 → 白填充+黑五官线，或黑填充+白轮廓，全图统一；
   - 金属、纹样、边框、钱币 → 金；文字按原色归金或白；
   - 纸色/米色底纹用 `paper`：`mask`=变黑（默认，沉金比例低），`silk`=变白。
   ⏸ 把方案给用户确认。
3. **预览提示词与费用**：`pcbforge gen --in art.png --out work --plan work/plan.json --dry-run`。提示词应 ≤300 字（方舟建议）。⏸ 告诉用户：模型、张数、预估费用（`estimated_cost_cny`）。
4. **生图**（三选一）：
   - `--provider ark`（默认）：需 `ARK_API_KEY`，模型要先在方舟「开通管理」开通。`-n 2` 出两张候选并自动打分，`work/gen/best.png` 是选中的。没有 Key 会自动退到 handoff。
   - `--provider handoff`：写 `work/handoff/`（art.png + prompt.txt + 说明），用户自己去豆包生成，存为 `raw.png` 后 `pcbforge intake --dir work/handoff`。
   - `--provider browser --i-understand-doubao-tos-risk`：实验功能，操作用户自己登录的豆包网页。**必须先把风险原话告诉用户**：违反豆包用户协议（5.1.1/9.4）的风险由用户承担、图带水印、页面改版就失效。用户没明确同意就不要用。
   ⏸ 给用户看 `work/gen/candidates.png`，`selection.json` 里有 `flags`（构图被改、比例偏、像水印、金色过多）。不满意就改方案重出，不要硬往下走。
5. **量化 + 验收**：`pcbforge quant --in work/gen/best.png --out work/tri --width <mm>`。必须 `exactly_three_palette_colors` 通过。看 `thin_features:*`：>2% 说明有成片细线低于嘉立创下限（丝印 0.15 mm、铜 0.10 mm），优先回到第 4 步让模型加粗或把板做大。⏸ 给用户看 `work/tri/compare.png`。
6. **（可选）文字**：AI 画出来的字常有笔画粘连、字腔填平，这是不可逆的。需要时：`pcbforge ocr --orig art.png --gen work/tri/tricolor.png --out work/text.json --mm-per-px <mm/px>` → **逐条人工核对**（形近字、字体），把 `confirmed` 改为 `true` → `pcbforge typeset --base work/tri/tricolor.png --spec work/text.json --out work/ts --mm-per-px <mm/px>`。字体尽量用原图同类字体（衬线就别用黑体）。默认不做。
7. **建板**：`pcbforge board --in work/tri/tricolor.png --out work/board --width <mm> [--shape silhouette] [--hole-d 2 --hole-x X --hole-y Y] [--back auto|same|none|<背面图>]`（`--hole-y` 是**距上边缘**的距离，别按 CAD 习惯填下边缘）。产物：`geometry.json`、`checks.json`、`preview.png`（左正面，右为翻过来看的背面）、`create_in_eda.js`、`create_in_eda.bridge.js`、`gerber/`。
   - `passed_geometry_checks` 必须为 true；`soft_failures` 逐条告诉用户含义，不要隐瞒。
   - 孔位默认（`--hole-d` 不给 x/y）在顶部居中，可能压到图案，给用户看预览确认。
   ⏸ 给用户看 `preview.png`。
8. **进 EDA**（先征得同意）。**前置条件缺一不可，先把这份文档甩给用户**：`skills/pcb-tricolor/references/eda-gateway.md`
   - **① 下载官方 skill**（必需）：<https://github.com/easyeda/easyeda-api-skill> —— `python tools/get_easyeda_skill.py` 或 `git clone`。它提供 `scripts/bridge-server.mjs`（Node 桥）与 EDA Pro API 全套参考。本项目**不打包、不改**它。
   - **② 装扩展**：嘉立创EDA专业版 → **高级 → 扩展管理器** → 搜 **Run API Gateway** → 安装 → 打开其**配置**勾上 **「允许外部交互」** 与 **「显示在顶部菜单」**（后者不勾，顶部菜单栏不会出现 `API Gateway`）。
   - **③ 每次连接都要手动点**：扩展不会自动回连。顶部菜单栏 → **API Gateway → 重新连接（Reconnect）**。
   - **④ 打开一个空白 PCB 图页**（工程开着但停在首页/原理图不算；探针要求 `documentType == 3` 且图元全空）。
   - 然后：`pcbforge eda push --script work/board/create_in_eda.bridge.js`（或 MCP `pcb_eda_push`）。
   - 手动兜底：**高级 → 运行脚本** → 导入 `create_in_eda.js` → 运行一次（不需要 Node/桥）。
    - **画布里底层看着是反的 = 正确**。PCB 惯例是顶层正着画、底层按板轴镜像画，成品两面看过去才是正字。
     依据：官方 `easyeda-api-skill/format/pcb/attr.md`「mirror — whether mirrored. **Generally, when text appears on the bottom layer, this should also be adjusted to `1`**」；
     `format/pcb/shape.md`「mirror: whether the original image is horizontally mirrored, **around the center of the original image's BBox**」。
   - **双面方向自检**：`python tools/verify_back_mirror.py --geometry work/board/geometry.json`。
     应报 `EDA 实际: pre_mirrored | 声明: pre_mirrored_x_of_back_view`（默认 `--back same` 生成的板子就是这样）。
   - **判断对错的唯一口径是 3D 预览的「底面」视图**：那里字正 = 对；那里字反 = 错。
     **不要凭 2D 画布判断**，更**不要在画布里手工全选镜像**——那会把本来正确的板子改坏。
   - **坐标必须落在第四象限**（x ≥ 0，y ≤ 0，因为导出时 y 取负）。背面镜像只能**绕板轴**（x→板宽−x），
     **绕原点镜像会让底层跑到二/三象限、并与正面错位**。`checks.json → quadrant_fourth` 会逐层核这条。
   - 完成后让用户：3D 预览翻面看背面方向 → 「导入更新」→ 阻焊/丝印颜色、沉金设好 → DRC → 保存 → 从 EDA 导出原生 Gerber。
9. **汇报验证等级**（`checks.json → validation_stage`），措辞按级别：1 本地几何 / 2 脚本模拟（`node tools/mock_eda.mjs <js> <geometry.json>`）/ 3 实机 EDA 生成并保存 / 4 Gerber 解析 / 5 板厂 DFM。**没有 3~5 级证据不许说"能下单"**；沉金 20% 只是核算口径，不代表板厂当期优惠。

## 不要做

- 不要改三色数值，也不要为了通过检查去全局腐蚀/删细节（`--min-feature`、`--min-area-mm2` 要用户同意）。
- 不要把 `tricolor.png` 当成 Gerber；不要在已有图元的 PCB 上跑脚本；脚本报错后不要在同一文档盲目重跑（先看已创建了多少图元）。
- 不要去除豆包水印或 AI 标识；不要把 API Key 写进文件提交。
- 底层方向规则别自己发明：底层铜与正面同坐标，底层开窗/丝印按板轴 x 预镜像，所有 IMAGE `horizonMirror=false`（工具已处理）。

## 参考（按需读）

- [references/pcb-rules.md](references/pcb-rules.md)：装饰 PCB 工程规则（坐标、底层方向、IMAGE 契约、验证分级），来自 9 轮实机迭代
- [references/prompt-guide.md](references/prompt-guide.md)：配色方案写法与常见失败
- [references/ark-api.md](references/ark-api.md)：方舟模型、价格、参数（2026-11 核对）
- [references/doubao-web-risk.md](references/doubao-web-risk.md)：豆包网页自动化的条款与水印调研
- [references/eda-gateway.md](references/eda-gateway.md)：**接 EDA 前必读**。下载官方 [easyeda-api-skill](https://github.com/easyeda/easyeda-api-skill)、装 Run API Gateway 并勾「允许外部交互」「显示在顶部菜单」、每次点「重新连接」，以及探针/端口/故障对照表
- [references/prior-art.md](references/prior-art.md)：同类项目、许可证、嘉立创工艺规则
