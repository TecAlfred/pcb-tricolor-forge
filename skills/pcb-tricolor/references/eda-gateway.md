# 接入嘉立创EDA专业版（Run API Gateway）

> **本项目不打包官方 skill，只引用。** 下面第 0 步是必须做的准备；没有它，AI 连不上 EDA。

## 0. 先下载官方 `easyeda-api-skill`（必需）

- 仓库：**https://github.com/easyeda/easyeda-api-skill**（默认分支 `main`）
- 里面有什么：`scripts/bridge-server.mjs`（Node WebSocket 桥）、`format/`（源文件格式）、`guide/`、`references/`、`user-guide/`（EDA Pro API 的完整接口说明）
- 为什么必须装：`pcbforge` 只负责**协议**，真正把 JS 送进 EDA 渲染进程的是这个桥。

三种拿到方式，任选：

```bash
# ① 用本仓库脚本（自动选 git 或 zip，校验关键文件）
python tools/get_easyeda_skill.py

# ② 有 git
git clone https://github.com/easyeda/easyeda-api-skill.git

# ③ 只下 ZIP
#    浏览器打开 https://github.com/easyeda/easyeda-api-skill/archive/refs/heads/main.zip 解压
```

装桥的依赖（只依赖 `ws`）：

```bash
cd easyeda-api-skill && npm install
cd scripts && node bridge-server.mjs      # 端口自动在 49620-49629 里挑
```

**许可注意（2026-12-01 查 GitHub API 实测）**：该仓库 `license` 字段为 `null`，根目录**没有 LICENSE 文件**，
只有 `SKILL.md` frontmatter 里写了 `license: MIT`。所以：

- 你**自己下载**使用没问题；
- 本仓库**不复制、不打包**它的任何代码（`src/pcbforge/bridge.py` 是按扩展公开协议重写的 clean-room 实现）；
- 要再分发它的代码，请先向官方确认许可。

## 1. 装扩展 `Run API Gateway`

1. 打开**嘉立创EDA专业版**
2. 顶部菜单 **高级 → 扩展管理器**
3. 搜索 **Run API Gateway**（商店页 <https://jlcext.com/item/oshwhub-official/run-api-gateway>，Apache-2.0）
4. 点**安装**
5. 装完打开该扩展的**配置**，勾上两项：
   - ☑ **允许外部交互** —— 不勾，扩展不会连本地桥
   - ☑ **显示在顶部菜单** —— 不勾，你在顶部菜单栏找不到 `API Gateway` 入口
6. 回到编辑器，顶部菜单栏应出现 **API Gateway**

## 2. 让 AI 连上（每次都要手动点一次）

扩展**不会**自己发现桥。实测：重启 `bridge-server.mjs` 后干等 90 秒，扩展也不回连。

所以每次开始推送前：

1. 保持嘉立创EDA专业版打开，并在里面**新建或双击一个 PCB 图页**（工程开着但停在首页/原理图不算）
2. 顶部菜单栏 → **API Gateway** → **重新连接（Reconnect）**
3. 让 AI 校验：

```bash
pcbforge eda status
# 必须看到 "edaConnected": true 且 "edaWindowCount" >= 1
```

4. AI 侧还有一道探针：当前文档必须是 PCB（`documentType == 3`）且图元全空，否则脚本**直接停止，不会覆盖已有设计**。

## 3. 端口

`49620`–`49629`，握手服务名 `easyeda-bridge`。若 49620 被占会自动换端口，以 `GET /health` 返回的 `port` 为准。

## 4. 故障对照表

| 现象 | 原因 | 处理 |
|---|---|---|
| `edaConnected: false` | 扩展没装 / 没勾「允许外部交互」/ 没点重新连接 | 按第 1、2 步 |
| `edaWindowCount: 0` | 同上，或 EDA 根本没开 | 打开 EDA 专业版 |
| 探针 `hasDoc: false`，`getAll()` 报 `Cannot read properties of null` | **没有打开 PCB 图页**（最常见） | 新建/双击 PCB 页，保持前台 |
| `documentType` 不是 `3` | 当前是原理图/符号库/封装库 | 切到 PCB 图页 |
| `/execute` 返回 500 `No EDA window connected`，但 `/health` 说已连 | 页面刚重连，活动窗口 id 过期（窗口 id 会变） | 重新读 `/eda-windows` 的 `activeWindowId`，或再点一次「重新连接」 |
| 连上了但端口不对 | 49620 被别的进程占用 | 以 `/health` 的 `port` 为准 |
| 推送中途失败 | 图元已创建了一部分 | **不要**在同一图页重跑；先查已创建数量（`/execute` 读 `getAllPrimitiveId().length`） |

## 5. 不装扩展的手动兜底

EDA 专业版 → **高级 → 运行脚本** → 导入 `work/board/create_in_eda.js` → 运行一次。
这条路不需要 Node、不需要桥，但每次都要手工点，而且看不到分层回读。

## 6. 推完之后的收尾（人工）

1. **3D 预览**翻面核对背面方向（用 EDA 自带功能，不要自己拼图）
2. 「导入更新」把图元并入设计
3. 设阻焊/丝印颜色、沉金（ENIG）表面处理
4. **DRC** → 保存
5. 从 EDA **原生导出 Gerber**（比本项目直出的更权威）
6. 下单前让板厂做 DFM

> 只有走到第 5 步并核对过，才可以对别人说「这板能下单」。
