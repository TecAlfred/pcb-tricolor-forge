# 第三方组件与参考

## 随仓库分发

| 组件 | 位置 | 许可 | 来源 |
|---|---|---|---|
| Tesseract 语言包 `chi_sim` / `eng`（tessdata_fast）与 `configs/` | `tools/tessdata/` | Apache-2.0 | https://github.com/tesseract-ocr/tessdata_fast |

## 运行时依赖（不随仓库分发，pip 安装）

numpy（BSD-3）· Pillow（MIT-CMU）· websockets（BSD-3，可选）· mcp Python SDK（MIT，可选）· playwright（Apache-2.0，可选）

## 只引用、不打包的外部 Skill

| 组件 | 链接 | 许可 | 本项目如何使用 |
|---|---|---|---|
| **easyeda-api-skill**（官方） | https://github.com/easyeda/easyeda-api-skill | 仓库根目录**无 LICENSE 文件**（GitHub API 2026-12-01 返回 `license: null`），仅 `SKILL.md` frontmatter 写 `license: MIT` | **不复制任何代码**。由用户自行下载（`tools/get_easyeda_skill.py`），提供 `scripts/bridge-server.mjs` Node 桥与 EDA Pro API 参考。详见 `skills/pcb-tricolor/references/eda-gateway.md` |
| **Run API Gateway 扩展**（官方） | https://github.com/easyeda/eext-run-api-gateway | Apache-2.0 | 用户在 EDA 内安装；本项目按公开协议独立实现 `src/pcbforge/bridge.py`，未复制其代码 |

## 协议兼容，但未复制代码

- **Run API Gateway 扩展**（easyeda/eext-run-api-gateway，Apache-2.0）：`src/pcbforge/bridge.py` 按其公开的 WebSocket 消息格式
  （handshake / register / ping / execute / result）独立实现服务端，未复制官方 `bridge-server.mjs`
  （官方 easyeda-api-skill 仓库在 2026-11 未提供 LICENSE 文件）。
- **嘉立创EDA 专业版 API**：脚本只调用公开文档中的 `pcb_PrimitiveImage.create` 等接口。

## 只参考思路、未复制代码

- gerbolyze（AGPL-3.0）、svg2shenzhen（GPL-3.0）、potrace（GPL）：本项目**不链接、不打包**它们，矢量化为自写的像素裂缝边追踪。
  （本项目自身采用 AGPL-3.0-or-later，与这些协议兼容；不打包是为了让安装体积与依赖更干净，不是为了规避协议。）
- pcb-art-keychain skill（xxhhwtxx/pcb-art-keychain-skill，未声明许可证）：本项目早期版本曾依赖其 `build_pcb_art.py`；2.0 起几何构建完全重写，不包含其任何代码。
- duckythescientist/pcb_art_helper gist（未声明许可证）：Lab 空间分色思路。

## 商标

"嘉立创""EasyEDA""豆包""火山方舟""Seedream"等为各自权利人所有。本项目为非官方工具。
