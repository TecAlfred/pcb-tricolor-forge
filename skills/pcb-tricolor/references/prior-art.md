# 彩图 → 装饰 PCB（沉金/白丝印/黑油）开源项目：先例与发布规范调研（截至 2026-11）

## 1. 图像→PCB 艺术工具：可借鉴点
| 项目 | 许可证 | 值得借鉴 |
|---|---|---|
| gerbolyze (jaseg) https://github.com/jaseg/gerbolyze | **AGPL**（README 明确默认 AGPL，作者可邮件授予例外） | SVG 无损矢量化直出 Gerber；按 Inkscape 图层名映射板层；栅格图支持 contour 描边 或 半色调（poisson-disc / hex-grid / square-grid / binary-contours）；`--trace-space`、`--dilate` 处理最小线距/与焊盘避让；"subtraction" 自动从叠加层里挖掉焊盘与已有丝印；建议半色调网点大于厂家最小细节 |
| Gingerbread (Winterbloom) https://github.com/wntrblm/Gingerbread | MIT（https://github.com/wntrblm/Gingerbread/blob/main/LICENSE.md） | 浏览器端 SVG→KiCad；用"按颜色/图层约定"的 SVG 作为中间格式 |
| svg2shenzhen https://github.com/badgeek/svg2shenzhen | **GPL-3.0**（LICENSE 文件） | Inkscape 扩展，图层命名即板层 |
| PCBmodE https://github.com/boldport/pcbmode | MIT | 全 SVG/JSON 描述的 PCB，适合"几何即源码"思路 |
| duckythescientist pcb_art_helper https://gist.github.com/duckythescientist/6c5d4cc1743226c24146741b832563cb | **未声明许可证**（默认保留版权，勿直接复制代码） | Lab 色彩空间 KMeans 色彩量化；"亮度序号→层"映射表（mask/silk/copper 组合），伪彩预览配色；注明 mask 层是"开窗"取反 |
| Siornya img2pcb.py（2026-10） https://gist.github.com/Siornya/2ec228784c060a1ce5e84344bb4d70f9 | 未见许可证（⚠） | **直接生成嘉立创EDA专业版 .epro2**；ENIG 层要求纯 0/255 单通道图，黑色→铜+阻焊开窗；JSON manifest 管理正反面多图层；像素→矩形拼接 |
| potrace https://potrace.sourceforge.net/ | **GPL**（另售商业版） | 业界标准描边；若想保持宽松许可，改用 OpenCV `findContours`+简化 |
| KiCad bitmap2component | GPL（随 KiCad，⚠未逐条核实） | 阈值+描边→footprint 的最简流程 |
| 2025-26 AI 类 | — | 未找到成熟的"AI 重绘→PCB"开源工具（⚠检索未覆盖完全）；Siornya 的 Nasti PCB Designer 是最接近的桌面应用 |

**技术要点可抄**：① 先量化到严格 3 色（Lab 空间 KMeans/最近调色板）；② 形态学开/闭 + 按最小特征尺寸腐蚀膨胀（gerbolyze 的 dilate 思路）；③ ENIG = 铜 ∩ 开窗，开窗比铜略内缩或等大（JLC 支持 1:1 开窗）；④ 丝印禁止落在开窗金面上（字符到露铜 ≥0.15mm，否则被厂家挖空）；⑤ 可选半色调表现渐变。

## 2. 嘉立创EDA专业版自动化
- **easyeda-api-skill**（官方）https://github.com/easyeda/easyeda-api-skill：Agent Skills 标准包（SKILL.md + references + format 源文件格式说明 + Node WebSocket bridge）。bridge 在 49620-49629 端口自动选端口，提供 `GET /health`、`POST /execute`（发 JS 到 EDA 客户端执行），握手 service 名 `easyeda-bridge`。package.json 中 server 脚本为 `scripts/bridge-server.mjs`（README 目录树写 `server/index.mjs`，不一致），依赖仅 `ws`。
  - **许可证**：SKILL.md frontmatter 写 `license: MIT`（https://github.com/easyeda/easyeda-api-skill/blob/main/SKILL.md），但仓库根目录**未见 LICENSE 文件**，package.json 也无 license 字段（https://github.com/easyeda/easyeda-api-skill/blob/main/package.json）。⚠ 修改后再分发 bridge-server.mjs 在 MIT 下允许（保留版权声明），但建议提 issue 请官方补 LICENSE，或**不打包、运行时引导用户安装官方 skill**，或自写协议兼容的最小 bridge（clean-room）。
- **Run API Gateway 扩展** https://github.com/easyeda/eext-run-api-gateway：**Apache-2.0**；EDA 内扫描端口、握手、心跳与 3s→30s 指数退避重连；需在扩展管理器勾选"允许外部交互"。商店：https://jlcext.com/item/oshwhub-official/run-api-gateway
- 官方另有 extension-dev-mcp-tools（扩展开发调试 MCP）https://github.com/easyeda/extension-dev-mcp-tools/blob/main/README.en.md
- 第三方：
  - daishuge/pcb-skill — MIT，Claude Code/Codex 经 MCP 驱动 EasyEDA Pro https://github.com/daishuge/pcb-skill
  - SPREsxm/claude-pcb-designer — MIT，渐进式披露 SKILL.md、确定性计算脚本、CI 测试、中英文档 https://github.com/SPREsxm/claude-pcb-designer
  - InkRoad/jlc-mcp — 基于 Run API Gateway 的 MCP，带 SECURITY.md、"非官方"免责声明（许可证正文未读到 ⚠）https://github.com/InkRoad/jlc-mcp
  - oaslananka/easyeda-mcp-pro — **AGPL-3.0-only**（勿复制代码）https://github.com/oaslananka/easyeda-mcp-pro
  - 其他：VLab-Software/easyeda_mcp、Dogmeat88/EasyEDA-MCP、TaoHuang99/jlc-eda-mcp、Spectoda/easyeda-mcp、biosshot/easyeda-copilot、keiller9/AI-EDA（许可证均未核实 ⚠）

## 3. 嘉立创工艺规则（装饰板相关）
来源：中文工艺参数 https://www.jlc.com/portal/vtechnology.html ；英文 https://jlcpcb.com/capabilities/pcb-capabilities
- **最小线宽/线距（1oz，单双面）**：0.10/0.10mm（4/4mil）。
- **阻焊桥**（1oz）：绿/红/黄/蓝/紫 ≥0.10mm；**黑、白油 ≥0.13mm**；2oz 一律 ≥0.20mm。开窗可 1:1（2025-06 LDI 升级），开窗距相邻走线 ≥0.09mm。
- **丝印**：中文页 字符高度 ≥1mm、粗细 ≥0.1mm、字符到露铜焊盘 ≥0.15mm；英文页写最小线宽 ≥0.15mm、高度 ≥1.0mm；JLC 博客：标准字体 ≥0.15mm/≥1mm，高精度字符 0.1mm/0.8mm（https://jlcpcb.com/blog/character-design-specifications）。**建议默认按 0.15mm 设计、0.10mm 作为极限**。
- 板边铜距 ≥0.2mm；未盖油铜线 0.25/0.25mm 建议（线圈类）。
- **免费沉金条件 / 沉金面积比例**：⚠**未能在官方页面核实**。仅确认中文页某些工厂支持沉金 2/4 层；JLCPCB 2026-07 新闻称 ENIG 较 OSP 有每平方米约 $20 溢价（https://jlcpcb.com/news/jlcpcb-pcb-osp-finish）。请在下单页/客服确认后再写入 README，切勿臆写比例阈值。

## 4. 发布规范
**Agent Skills（agentskills.io）** https://agentskills.io/specification
- 目录：`skill-name/SKILL.md` + 可选 `scripts/`、`references/`、`assets/`。
- frontmatter：`name`（必填，小写字母/数字/连字符，≤64，与目录同名）、`description`（必填，≤1024）、可选 `license`、`compatibility`（≤500）、`metadata`（字符串映射）、`allowed-tools`（实验性）。
- 渐进披露：元数据约 100 tokens 启动加载；正文建议 <5000 tokens、<500 行；资源按需加载；引用用相对路径。
- Claude Code 额外字段：`disable-model-invocation`、`argument-hint` 等，个人目录 `~/.claude/skills/`，description+触发词合计 1,536 字符上限（https://code.claude.com/docs/en/skills）。

**MCP Python 打包**
- 官方 SDK https://github.com/modelcontextprotocol/python-sdk （MIT；`mcp.server.fastmcp.FastMCP`，stdio 传输——⚠此细节来自常识，README 未完整抓取）。
- pyproject `[project.scripts] pcb-art-mcp = "pkg.server:main"` → 用户 `uvx pcb-art-mcp` 一行运行。
- 官方 Registry：`server.json`（`$schema` 2025-12-11、`name: io.github.<user>/<repo>`、`packages[].registryType: pypi`、`transport.type: stdio`），用 `mcp-publisher` + GitHub 登录发布；PyPI 所有权验证需在 README 中放 `mcp-name: io.github.<user>/<repo>`（可放 HTML 注释）。Registry 仍为 preview。https://modelcontextprotocol.io/registry/quickstart ， https://modelcontextprotocol.io/registry/package-types
- Smithery：⚠文档未能抓取，未核实。
- README 惯例（参照 eext-run-api-gateway、jlc-mcp、claude-pcb-designer）：中英双 README、一行"让 AI 帮我安装"提示词、各客户端配置片段（Claude Desktop `claude_desktop_config.json` 的 `mcpServers`、Claude Code `claude mcp add`、Cursor `.cursor/mcp.json`、Trae）、架构图、FAQ/故障排查、非官方免责声明、Security 提示（不要把本地端口暴露到隧道）。

**推荐仓库文件**：README.md / README.zh-CN.md、LICENSE、CHANGELOG.md、CONTRIBUTING.md、SECURITY.md、CODE_OF_CONDUCT.md、THIRD_PARTY_NOTICES.md、.env.example（AI 重绘 API Key）、examples/（输入图→3 色参考→掩膜→Gerber 全链路样例 + 实物照片）、tests/ + GitHub Actions CI、.github/ISSUE_TEMPLATE、server.json、skills/<name>/SKILL.md。

## 5. 许可证建议与风险
- **推荐 MIT 或 Apache-2.0**（与官方 Run API Gateway Apache-2.0、easyeda-api-skill 声明的 MIT、MCP SDK MIT、Gingerbread MIT 兼容）。
- **风险**：链接/打包 gerbolyze（AGPL）、potrace/pypotrace（GPL）、svg2shenzhen（GPL）、easyeda-mcp-pro（AGPL）会使整体须按 (A)GPL 发布——只作"可选外部命令"调用或改用 OpenCV/shapely 自研。两个 gist 无许可证，仅参考思路。官方 skill 缺 LICENSE 文件，复用 bridge 时保留版权声明并在 THIRD_PARTY_NOTICES 注明出处。
- AI 重绘：用户上传图片的版权、所用图像模型服务条款需在 README 说明（⚠未专门调研）。
