# Changelog

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循[语义化版本](https://semver.org/lang/zh-CN/)。

## [2.1.3] — 2026-12-02

### 修复
- **板框在 EDA 里类型是「线条」而不是「板框」，导致板子外形退回直角矩形**。这是板边看起来是直角的真正原因。
  核实过官方 API：`EPCB_PrimitiveType` 的 16 个值里没有 `BoardOutline`，`PCB_PrimitivePolyline` 只有
  `getState_*`（7 个 getter）没有类型 setter，`PCB_Document` 也没有相关方法——**API 无法设置这个类型**。
  官方 `PCB_PrimitiveLine.md` 只说明「板框层须用 Polyline 绘制」。
- 脚本改为：创建板框后记录 `outlineId`，结束前用 `pcb_SelectControl.doSelectPrimitives([outlineId])`
  **自动选中板框**，并弹窗提示用户在属性面板把「类型」从『线条』改成『板框』。

### 文档
- SKILL 第 8 步与第 11 步、README 均写明这是**交付必说**的一步：
  「板框那条线已帮你选中，请在右侧属性面板把『类型』从「线条」改成「板框」，否则 EDA 不认它是板子外形。」

## [2.1.2] — 2026-12-02

### 变更
- **整片铜也按宽度切段**（`overlap_px=1` 防接缝漏光）。铜是接近整板的单一巨型多边形（实测 79.4mm 宽），
  嘉立创EDA 会把它渲染成**直角矩形**，导致板边看起来是直角——尽管板框数据本身是圆角的。
  切段后四角圆角（默认 R3.18mm）才能正确呈现。
- **挂孔默认不做**：AI 不再自动设计挂绳孔位，`--hole-d` 留空。挂孔由用户在 EDA 里自己放。

### 文档
- 交付提醒新增第三句（每次都说）：「**挂饰孔需要你自己放：点击嘉立创EDA 上方导航菜单的『放置』→
  选择『焊盘』，放到你喜欢的位置作为挂饰孔。**」（焊盘层设「多层」、取消金属化即 NPTH，孔径常见 1.5–2.5mm）
- SKILL 第 2 步明确「挂孔默认不做」；第 8 步建板命令移除 `--hole-d` 示例，改为 `--corner-radius 3.18`。
- 新增测试 `test_copper_is_split_and_rounded`、`test_no_hole_by_default`。

## [2.1.1] — 2026-12-02

### 变更
- **开源协议从 MIT 改为 AGPL-3.0-or-later**。依赖（numpy BSD-3 / Pillow MIT-CMU / websockets BSD-3 / mcp MIT / playwright Apache-2.0）均为宽松协议，无冲突。
  分发或通过网络提供服务时，须以 AGPL 开源你的修改；嵌入闭源产品需另行取得商业授权。
- `geometry.py`：**超宽 IMAGE 图元自动横向切段**（默认上限 25mm，`max_image_width_mm` 可调）。
  起因：嘉立创EDA 对横向跨度过大的 IMAGE 处理有缺陷——实测底层最宽的 4 块（66.7/62.5/56.1/47.8mm）
  会翻到负 x 并盖住整板（Gerber 里 x 跑到 -56.95mm），其余 1221 块正常。
- 新增独立检查 `image_width_limit` 与 `quadrant_fourth`（所有层必须在第四象限，镜像绕板轴不绕原点）。

### 文档
- **双面板收尾提醒（必做）**：图案在 PCB 双面时，需要在嘉立创EDA 的图层页面
  **隐藏「顶层」与「其他」→ 全选 PCB → 选择「镜像」**，才能产出正常图案的双面 PCB。
  这句话要求 AI 在交付时**原样告诉用户**，不能只写在文档里。
- **单面板询问**：用户只给一张图时，先问「只做单面图案的 PCB 可以吗？」——单面更便宜、无背面错位风险。
- 删除此前错误的"画布底层反读即正确、禁止手工镜像"表述——以实测为准。

## [2.1.0] — 2026-12-01

评审后的可信度修复：把"看起来在检查"的东西变成真的会失败的检查，并补上之前完全没有测试的文字链路。

### 变更（**会改变判定结果**）
- `checks` 现在区分 `kind: independent | construction`。6 条由构造必然成立的断言（开窗在铜内、开窗在板内、丝印在板内、丝印不压金、丝印-露铜净距）改名加 `construction:` 前缀，不再冒充独立验证；`checks.json` 新增 `checks_by_kind` 计数。
- **沉金比例从 soft 改成硬门槛**：以前 74% 全金的图也能 `passed=true`，现在直接判不通过。
- `outline_single_ring` 以前写死 `True`（等于没检查），现在从板框路径复算点数、闭合环面积与 bbox，并与板尺寸比对。
- 默认生图模型改为 `seedream-4.0`（最便宜、开通最广）；`seedream-5.5` 用 `--model` 显式指定。
- MCP `pcb_eda_push` 增加 `max_wait_s`（默认 180 秒），不再在同步调用里默认轮询 30 分钟。

### 新增
- `tests/test_text.py`（9 项）：CJK 拼行不加空格、行内大空隙拆成独立条目、坐标从原图映射到生成图、擦除余量随字号放大、加粗不许吃掉字腔、字号过小判不合格。
- `tests/test_adversarial.py`（8 项）：全金图必须硬失败、挂孔贴边必须失败、宽高比不符要报错、四色输入被拒、`verify` 抓第四色、**篡改 geometry 图元数后脚本必须拒绝执行**（真 node 跑 mock）、孔 Y 从上边缘量的回归。
- `examples/make_sample.py`：示例图改为脚本生成，仓库不再存 PNG。
- `tools/fetch_tessdata.py`：OCR 语言包按需下载（带体积校验，避免拿到 15KB 的损坏包），6.4MB 二进制不进 git。
- `ark.generate` 输出 `size_warning`：输出像素小于源图时明确警告"模型会先降采样，细线会先糊"。

### 文档
- `--hole-y` 明确为**距上边缘**（图像坐标系），并说明整板导出位于 `y ∈ [-H, 0]`。踩过按 CAD 习惯填下边缘、孔跑到另一头的坑。
- README 修正"不需要 node"：核心不需要，二级验证的 `mock_eda.mjs` 需要。

### 已知限制
- 带 `--plan` 时提示词会明显超过方舟建议的 300 字（实测 514 字，工具会告警）；方案写太长模型可能只吃前半段。
- 直接量化细节密集的插画会碎成几千个开窗（实测 4466），必须靠豆包三色重绘或 `--min-area-mm2` 清理。

## [2.0.0] — 2026-11-24

从 `doubao-tricolor-pcb` 1.3 重写为 `pcb-tricolor-forge`：一套核心，同时提供 Skill、MCP、CLI，覆盖到嘉立创EDA 与 Gerber。

### 新增
- **配色方案**（`plan` / `--plan`）：AI 先看图逐元素写"变成什么"，再拼进提示词。修复"蓝色大色块整块变黑、人物消失"。
- **火山方舟默认 Seedream 5.5**，按模型校验尺寸、默认取便宜档最大分辨率；`-n` 多候选 + 自动打分（构图 F1、三色贴合、比例、水印、金色占比）；`run.json` 完整留档。
- **人工中转** `handoff` / `intake`（新增构图与水印检查）；**浏览器实验模式**（默认关闭，需显式确认条款风险）。
- **建板几何重写**（不再依赖 pcb-art-keychain）：矩形 / 外形切割、真实 NPTH 挂孔、整片铜 + 开窗、丝印避金、背面可读预镜像；像素精确矢量化（面积往返误差 0）。
- `checks.json`：硬性项 + 细线占比、阻焊桥、沉金比例、图元预算、五级 `validation_stage`。
- EDA 脚本：手动版 + 桥接异步版；`tools/mock_eda.mjs` 第 2 级验证（含非空/非 PCB 图页反例）。
- **Run API Gateway 兼容桥**（Python，clean-room），`eda push` 自动探针 → 启动 → 轮询 → 分层回读。
- Gerber 直出 + 独立解析（第 4 级），新增 NPTH Excellon；修复"被包含的岛先画会被外层孔擦掉"的顺序问题。
- MCP 服务（9 个工具，默认 dry-run）。

### 修复（相对 1.3）
- 生图请求总带 `sequential_image_generation`，Seedream 5.5 / 5.0 pro / flash 会直接报错 → 不再发送。
- 提示词约 500 字，超过方舟建议的 300 字 → 压缩到约 220 字（含配色方案仍 ≤300）。
- OCR 文案默认 `confirmed=false`，人工核对后才排版（避免形近字直接上板）。
- 去掉所有写死的个人路径；核心不再需要 scipy。

### 已知未验证
- 方舟真实调用、浏览器模式、真实 EDA 上的 `eda push` 与 NPTH 焊盘调用，均只做了离线/模拟测试。

## [1.3.0] 及更早
见旧仓库 `skills/doubao-tricolor-pcb/CHANGELOG.md`（handoff/intake、OCR 文案、纸色语义、analyze/repair）。
