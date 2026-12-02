# pcb-tricolor-forge

**把一张彩色插画，变成能下单的装饰 PCB（沉金 + 黑阻焊 + 白丝印）。**
AI 先用豆包/火山方舟 Seedream 把图重绘成只含三种纯色的参考稿，本工具再把它变成严格三色、制造几何、嘉立创EDA专业版脚本和 Gerber。
同一套代码，既是 **Agent Skill**，也是 **MCP 服务**，也能当**命令行**用。

> 非嘉立创 / 字节跳动官方项目。

## 成品示例（可直接下单）

三块做出来的实物效果。**需要哪个下哪个**，把 zip 直接拖进[「嘉立创下单助手」](https://www.jlc.com/)即可。

| 示例 | 成品 | 文件 | 尺寸 | 阻焊 | 表面处理 |
|---|---|---|---|---|---|
| 梁票 · Deepseek token 银行 | <img src="examples/showcase/liangpiao.png" width="220"> | [`liangpiao.zip`](examples/pcb/liangpiao.zip) | 80 × 40 mm | 蓝 | 沉金 ENIG |
| ZCODE Token Card | <img src="examples/showcase/zcode-token-card.png" width="220"> | [`zcode-token-card.zip`](examples/pcb/zcode-token-card.zip) | 100 × 49.55 mm | 蓝 | 沉金 |
| 鲸圆券 · Deepseek token 银行 | <img src="examples/showcase/jingyuanquan.png" width="220"> | [`jingyuanquan.zip`](examples/pcb/jingyuanquan.zip) | 100 × 49.37 mm | 蓝 | 沉金 ENIG |

> **⚠ 下单时记得自己选两项**：**阻焊颜色**（示例是蓝色）和**焊盘工艺/表面处理**（示例是沉金 ENIG）。
> Gerber 只描述图形，不带这两个参数，选错成品颜色就不对。
>
> 更多说明见 [examples/showcase/README.md](examples/showcase/README.md)。

```
原图 ─► AI 看图写配色方案 ─► Seedream 三色重绘（多张候选自动打分）
     ─► 本地强制三色 + 验收 ─► 板框 / NPTH 挂孔 / 双面铜 / 开窗 / 丝印 + checks.json
     ─► create_in_eda.js（手动导入 或 经 Run API Gateway 自动送入） ─► Gerber 直出 + 独立回读
```

| 颜色 | RGB | 在 PCB 上 |
|---|---|---|
| 金 | 199,141,70 | 铜 ∩ 阻焊开窗，ENIG 沉金 |
| 白 | 255,255,255 | 普通丝印 |
| 黑 | 0,0,0 | 阻焊底色（不画图元） |

只允许 100% 浓度，没有深浅。

---

## 为什么要两步：AI 重绘 + 本地量化

- **只靠本地量化不行。** 蓝头发、蓝衣服离"黑"最近，会整块变黑，人物直接消失在阻焊底色里。要把它们改成"金描边 + 黑填充"，得靠模型理解画面。
- **只靠模型也不行。** 生图模型一定会输出抗锯齿过渡色、渐变和阴影，提示词写得再严也一样。
- 所以分工是：**模型负责语义重绘，本地负责逐像素保证三色**，并且输出可验收的数字（色数、细线占比、阻焊桥、沉金比例……）。

## 安装

```bash
git clone https://github.com/YOUR_GITHUB_USERNAME/pcb-tricolor-forge.git
cd pcb-tricolor-forge
pip install -e ".[mcp]"          # 核心只依赖 numpy + Pillow；[mcp] 带上 MCP 与 EDA 桥
pcbforge --help
```

Python 3.10+，Windows / macOS / Linux。**核心运行**只依赖 numpy + Pillow（不需要 scipy / opencv）；
`[mcp]` 额外装 mcp + websockets；二级验证的 `node tools/mock_eda.mjs` 才需要 Node.js。

### 生图方式（三选一）

| 方式 | 命令 | 费用 | 风险 |
|---|---|---|---|
| **火山方舟官方 API（推荐）** | `--provider ark` | Seedream 5.5 约 0.18 元/张（2026-11 价目，以官网为准） | 无水印（`watermark=false`），合规 |
| 人工中转 | `--provider handoff` | 0 | 你自己去豆包生成后放回来；豆包下载图带"豆包AI生成"水印 |
| 浏览器实验模式 | `--provider browser --i-understand-doubao-tos-risk` | 0 | **默认关闭**。操作你自己登录的豆包网页，可能违反豆包用户协议（5.1.1 / 9.4），图带水印，页面改版就失效 |

方舟准备：实名 → 控制台「开通管理」开通 Seedream 模型 → 「API Key 管理」创建 Key →

```bash
# Windows PowerShell
setx ARK_API_KEY "你的key"
# macOS / Linux
export ARK_API_KEY=你的key
```

也可以把 `.env.example` 复制成 `.env`。**不要把 Key 提交到仓库。**

## 快速开始（命令行）

```bash
pcbforge plan --out work/plan.json                       # 1. 写配色方案（看图后填）
pcbforge gen  --in art.png --out work --plan work/plan.json --dry-run   # 2. 看提示词和预估费用
pcbforge gen  --in art.png --out work --plan work/plan.json -n 2        # 3. 生成 2 张候选并自动挑一张
pcbforge quant --in work/gen/best.png --out work/tri --width 100        # 4. 严格三色 + 验收
pcbforge board --in work/tri/tricolor.png --out work/board --width 100 --hole-d 2 --hole-x 50 --hole-y 4
# 5. 进 EDA：手动导入 work/board/create_in_eda.js，或
pcbforge eda push --script work/board/create_in_eda.bridge.js
```

一条龙：`pcbforge run --in art.png --out work --width 100 --plan work/plan.json`（没有 Key 时会写好 handoff 包后停下，拿到图后加 `--raw work/handoff/raw.png` 续跑）。

## 作为 MCP 服务

工具：`pcb_plan_template` · `pcb_prompt` · `pcb_generate`（默认 dry_run）· `pcb_intake` · `pcb_quantize` · `pcb_build_board` · `pcb_eda_status` · `pcb_eda_push` · `pcb_version`。EDA 桥在 MCP 进程里常驻，不用另开 node。

**Claude Desktop**（`claude_desktop_config.json`）/ **Cursor**（`.cursor/mcp.json`）/ **Trae**：

```json
{
  "mcpServers": {
    "pcbforge": {
      "command": "pcbforge-mcp",
      "env": { "ARK_API_KEY": "你的key" }
    }
  }
}
```

**Claude Code**：

```bash
claude mcp add pcbforge -e ARK_API_KEY=你的key -- pcbforge-mcp
```

不想全局安装可以用 uv：`"command": "uvx", "args": ["--from", "git+https://github.com/YOUR_GITHUB_USERNAME/pcb-tricolor-forge", "pcbforge-mcp"]`。

## 作为 Agent Skill

把 `skills/pcb-tricolor/` 整个文件夹复制到客户端的 skills 目录（Claude Code：`~/.claude/skills/pcb-tricolor/`），并安装本包。然后直接说：

> 用 pcb-tricolor skill 把 art.png 做成 100 mm 宽的黑金白挂件，顶部居中 2 mm 挂孔，背面同图。

Skill 会在每一步停下来让你确认：配色方案、费用、候选图、三色对照、板预览、是否送进 EDA。

## 产物

| 文件 | 说明 |
|---|---|
| `gen/run.json` | 每次生图的模型、尺寸、提示词、候选哈希、预估费用（复现依据） |
| `gen/candidates.png` / `selection.json` | 候选对照与打分（构图 F1、三色贴合度、比例、水印、金色占比） |
| `tri/tricolor.png` | 严格三色，P 模式（调色板只有 3 项，物理上不可能有第 4 色） |
| `tri/compare.png` / `verify.json` | 原图与三色左右对照、验收报告 |
| `board/geometry.json` | 制造几何（mil，y 向上），与本项目历史版本同结构 |
| `board/checks.json` | 逐项检查 + `validation_stage` 五级状态 |
| `board/preview.png` | 工艺色预览：左正面，右为翻过来看的背面 |
| `board/create_in_eda.js` | 手动导入用 |
| `board/create_in_eda.bridge.js` | 经 Run API Gateway 自动执行用（异步 + 轮询） |
| `board/gerber/` | 7 层 RS-274X + NPTH 钻孔 + 独立解析报告 |

## 检查与验证分级

`checks.json` 里的硬性项（失败即不通过）：开窗全部在铜上、开窗/丝印不出板、丝印不压露金、丝印-露金净距、挂孔壁厚、矢量化面积往返误差 = 0。
提示项（会写进 `soft_failures`）：细于嘉立创下限的线条占比、窄于 0.13 mm 的阻焊桥、沉金比例、每面图元数、图案居中。

| 级 | 证据 | 本工具 |
|---|---|---|
| 1 本地几何 | `checks.json` 硬性项全过 | ✅ 自动 |
| 2 脚本结构 | `node tools/mock_eda.mjs create_in_eda.js geometry.json` | ✅ CI 自动 |
| 3 实机 EDA | 文档 UUID + 分层图元计数 + 已保存 | `eda push` 自动回读；手动导入需你确认 |
| 4 Gerber | 导出 + 独立解析 | ✅ 几何直出（**不是** EDA 原生导出，下单前仍要从 EDA 导出一次） |
| 5 板厂 DFM | 板厂审核 | ❌ 需要你下单前做 |

**没有第 3～5 级证据，不要说"能下单"。** 沉金 20% 只是核算阈值，不代表板厂当期优惠条件。

## 嘉立创EDA 接入

- **手动**：EDA 专业版 → 新建**空白** PCB → 高级 → 运行脚本 → 导入 → 运行一次（不要连点）。不需要 Node/桥。
- **自动**（四条缺一不可，逐步照做见 [`skills/pcb-tricolor/references/eda-gateway.md`](skills/pcb-tricolor/references/eda-gateway.md)）：
  1. 下载官方 skill **<https://github.com/easyeda/easyeda-api-skill>**（`python tools/get_easyeda_skill.py`，或用 `git clone`）——它提供 `scripts/bridge-server.mjs`。本项目**只引用、不打包**。
  2. EDA 专业版 → **高级 → 扩展管理器** → 装 **Run API Gateway**（[商店](https://jlcext.com/item/oshwhub-official/run-api-gateway)）。
  3. 打开该扩展的**配置**，勾上 **「允许外部交互」** 和 **「显示在顶部菜单」**。
  4. 顶部菜单栏 → **API Gateway → 重新连接（Reconnect）**（扩展不会自动回连），并打开一个**空白 PCB 图页**。
- `pcbforge eda status` 要看到 `edaConnected: true` 才能推；连不上按上面的对照表排查。
- 脚本会先确认当前是 PCB 图页且 13 类图元全空，否则直接停止，不会覆盖已有设计。
- **画布里底层看着是反的**：这是几何预镜像的结果，但**这不代表 EDA 里就完成了**——双面板还需要下面那步人工镜像。
- **双面板必做的一步（交付时原话告诉用户）**：在嘉立创EDA 的图层页面**隐藏「顶层」与「其他」→ 全选 PCB → 选择「镜像」**，才能产出正常图案的双面 PCB。漏了这步，用户做出来的背面是反的。
- `tools/verify_back_mirror.py` 只校验几何数据是否符合声明，**不能替代**上面的人工镜像步骤和 3D 预览确认。
- **⚠ 板框类型必须手改（交付必说）**：脚本建出的板框折线在 EDA 里**类型是「线条」不是「板框」**。
  官方 API 没有设置该类型的入口（`EPCB_PrimitiveType` 16 个值无 BoardOutline，polyline 无可写类型属性），
  脚本只会把这条线**自动选中**，请在右侧属性面板把**「类型」从「线条」改成「板框」**。
  不改的话 EDA 不认它是板子外形，3D 预览和 Gerber 都退回直角矩形。
- **板边默认圆角**（`--corner-radius`，默认 3.18mm）。整片铜也会按宽度切段，否则铜层会被渲染成直角矩形。
- **挂孔默认不做**：AI 不自动设计挂绳孔位，`--hole-d` 留空。交付时提醒用户：
  「点击嘉立创EDA 上方导航菜单的『放置』→ 选择『焊盘』，放到喜欢的位置作为挂饰孔」
  （焊盘层设「多层」、取消金属化即 NPTH，孔径常见 1.5–2.5mm）。
- **单面板**：用户只给一张图时，先问「只做单面可以吗？」——单面更便宜、也没有背面错位风险。单面用 `--back none`。
- 跑完后：3D 预览翻面检查背面 → 导入更新 → 设阻焊/丝印颜色和沉金 → DRC → 保存。

## 已知限制（请先读）

- **生图结果不可逐字节复现**：方舟文档没有 seed 参数。复现靠 `run.json` 留档 + 多候选打分；量化之后每一步都是确定的。
- **以下没有在真实环境验证过**：方舟真实调用（离线用假响应测过）、浏览器实验模式、`eda push` 对真实 EDA（用假 EDA 客户端测过协议）、NPTH 挂孔的 `pcb_PrimitivePad.create(12, …, metallization=false)`。第一次使用请在 3D 和钻孔表里确认挂孔。
- 文字最容易翻车：AI 画的字不可修复，只能 `ocr` + 人工核对 + `typeset` 用真字体重排（默认不启用）。
- 细线：板厂会简化低于约 0.1～0.15 mm 的特征。工具只报告不擅自删除；`--min-feature` 是显式的、会删细节的选项。

## 目录

```
pcb-tricolor-forge/
├── skills/pcb-tricolor/        Agent Skill（SKILL.md + references/）
├── src/pcbforge/
│   ├── palette.py quantize.py  三色契约、量化、验收
│   ├── prompt.py ark.py        提示词、火山方舟 API
│   ├── select.py handoff.py    候选打分、人工中转
│   ├── browser.py              实验：豆包网页（默认关）
│   ├── imgops.py vectorize.py  纯 numpy 形态学、像素精确矢量化
│   ├── geometry.py             建板几何 + checks
│   ├── eda_script.py bridge.py EDA 脚本、Run API Gateway 兼容桥
│   ├── gerber.py gerber_verify.py  Gerber 直出、独立回读
│   ├── text/                   可选：OCR + 真字体重排
│   ├── pipeline.py cli.py mcp_server.py
├── tools/mock_eda.mjs          第 2 级：假 EDA 跑脚本
├── tools/tessdata/             OCR 语言包（Apache-2.0）
├── tests/  examples/  .github/
```

## 许可

AGPL-3.0-or-later，见 [LICENSE](LICENSE)。第三方组件见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

> 这意味着：你可以自由使用、修改、分发，但**分发时（含通过网络提供服务）必须以 AGPL 开源你的修改**。
> 如果你想把它嵌进闭源产品，需要另行取得商业授权。
使用豆包/火山方舟服务须遵守其用户协议；生成图片的版权与可商用性请自行核对原图授权与服务条款。

<!-- mcp-name: io.github.YOUR_GITHUB_USERNAME/pcb-tricolor-forge -->
