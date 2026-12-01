# 火山方舟 Seedream 图生图 API 调研（截至 2026-11-24）

## 1. 模型 ID 与能力（官方）
来源：图片生成教程 https://ark.volcengine.com/region:cn-beijing/docs/image-generation-tutorial ；API 参考 https://www.volcengine.com/docs/82379/1541523

| 模型 | Model ID | 参考图上限 | 输出尺寸 | 输出格式 | 组图 |
|---|---|---|---|---|---|
| Seedream 5.5（2026-11-09 发布） | doubao-seedream-5-5-261028 | 10 | 1K/1.5K/2K，或 W×H 总像素 921,600 到 约 4.62M | png（默认）/jpeg | ✗ |
| Seedream 5.0 pro | doubao-seedream-5-0-pro-260628 | 10 | 同上 | jpeg（默认）/png | ✗ |
| Seedream 5.0 flash | doubao-seedream-5-0-flash-260915 | 10 | 同上 | jpeg（默认）/png | ✗ |
| Seedream 5.0 lite | doubao-seedream-5-0-260128（别名 doubao-seedream-5-0-lite-260128） | 14 | 2K/3K/4K，或总像素 3.69M 到 16.78M | jpeg/png | ✓ |
| Seedream 4.5 | doubao-seedream-4-5-251128 | 14 | 2K/4K，像素范围同 5.0 lite | jpeg | ✓ |
| Seedream 4.0 | doubao-seedream-4-0-250828 | 14 | 1K/2K/4K，或总像素 0.92M 到 16.78M | jpeg | ✓ |

- 宽高比范围 [1/16, 16]。参考图要求：≤30MB，总像素不超过 6000×6000，可传 URL 或 `data:image/png;base64,...`（格式名须小写）。
- 只有 5.5、5.0 pro、5.0 flash 支持“交互编辑”（用框选或箭头标出编辑区域）和图层拆分。

**做“构图不变、只改色/扁平化”推荐：Seedream 5.5。**
- 官方说它在多轮编辑时能对非编辑区域做像素级保持，并消除色彩偏移（Seed 博客：https://seed.bytedance.com/zh/blog/more-realistic-images-more-stable-editing-across-100-rounds-introducing-seedream-5-5 ）。
- 它的单次编辑价格也比 5.0 pro 便宜。
- 以上是官方的说法，我没有做过实测。第三方 Segmind 连续编辑 12 轮后，观察到整体逐渐变暗，平均约 5.1 个色阶，是二手转述，未核实（https://help.apiyi.com/ja/seedream-5-5-api-pricing-generation-editing-layers-ja.html ）。
- 预算紧可以用 5.0 flash（0.12 元/张），但它的保真度没有官方对比数据。

## 2. 接口、字段与返回
- **接口**：`POST https://ark.cn-beijing.volces.com/api/v3/images/generations`，鉴权头 `Authorization: Bearer $ARK_API_KEY`（来源：1541523）。
- **字段**（来源：1541523）：
  - `model`（必填）：Model ID，或 Endpoint ID。
  - `prompt`：建议中文 ≤300 字、英文 ≤600 词。
  - `image`：string 或 string[]。
  - `size`、`output_format`。
  - `response_format`：`url`（默认，链接 24 小时失效）或 `b64_json`。
  - `optimize_prompt_options.mode`：`standard`/`fast`，其中 `fast` 只有 5.0 pro 和 4.0 支持。
  - `sequential_image_generation`：默认 `disabled`，设为 `auto` 开组图，只有 5.0 lite/4.5/4.0 支持；5.5、pro、flash 传了会报错。
  - `stream`、`tools`（`web_search`，仅 5.0 lite）。
  - 5.5/pro/flash 新增：`background`、`layer_decomposition`、`safety_identifier`。
- **watermark 默认是 true**：开启时右下角加“AI 生成”水印，要关掉需显式传 `false`。
- **seed / guidance_scale**：当前 API 参考里这两个字段对 4.0 到 5.5 都没有列出。⚠️ 所以**不支持固定 seed 复现**，这是根据文档里没有这项推断的，官方没有明说“不支持”。有的第三方 MCP 还在传 guidance_scale，那是 3.0 时代的参数。
- **返回结构**：
  - `created`、`model`
  - `data[]`：`url` 或 `b64_json`、`size`；5.x 另有 `output_format`、`background`；组图失败时单张带 `error`
  - `usage`：`generated_images`、`input_images`、`output_tokens`、`total_tokens`
  - 整个请求失败时返回顶层 `error{code, message}`

## 3. 价格、额度、限流与开通
- **单价**（来源：模型价格页 https://www.volcengine.com/docs/82379/1544106 ；每次请求费用 = 输入图张数×输入单价 + 各输出图对应单价）：

| 模型 | 输入图单价 | 输出图单价 |
|---|---|---|
| 5.5 | 0.05 元/张 | 单张 ≤2.61M 像素 0.13 元；2.61M 到 4.63M 像素 0.23 元 |
| 5.0 pro | 首张免费，第 2 张起 0.02 元 | 单图 ≤2.61M 像素 0.30 元，更大 0.60 元 |
| 5.0 flash | 免费 | 0.12 元 |
| 5.0 lite | 免费 | 0.22 元 |
| 4.5 | 免费 | 0.25 元 |
| 4.0 | 免费 | 0.20 元 |

- 被审核拦下、没有成功输出的图不收费。
- 例：用 5.5 对一张参考图做 2K 编辑，约 0.28 元。
- **新账号免费额度**：⚠️ 没能在官方页面核实图片模型的免费张数，价格页只写了 Managed Agents 的赠送额度。请在控制台“开通管理”或费用中心确认。
- **限流**：图片生成各模型 IPM 均为 500 张/分钟（来源：教程页能力表）；组图和图层拆分会按 `max_images` 预扣额度。
- **获取 ARK_API_KEY**（来源：快速入门 https://www.volcengine.com/docs/82379/1399008 ）：
  1. 注册并登录火山引擎，进入方舟控制台。
  2. 左下角切到目标项目，在左侧选“API Key 管理”，创建 Key（入口 https://ark.volcengine.com/region:cn-beijing/apikey ）。
  3. 把 Key 设为环境变量 `ARK_API_KEY`。
  4. 到“开通管理”页开通对应模型。
- **必须先开通模型**：快速入门把“开通模型服务”列为独立步骤，API 参考里 `model` 字段的说明也要求先开通，所以调用前需要开通。

## 4. MCP Server
- **官方**：https://github.com/volcengine/mcp-server 是火山引擎 MCP 市场仓库，有 100 多个 server，但列表里**没有专门的 Seedream/方舟生图 MCP**。veImageX MCP 是做图片处理的，不是 Seedream 生图。⚠️ 没找到字节或火山官方出的 Seedream MCP。
- **社区**（均未审计代码）：
  - https://github.com/fucheng830/volcengine-imagegen-mcp ：npm 包 `volcengine-imagegen-mcp`，用 ARK_API_KEY 直连方舟。工具有 `generate_image`、`image_to_image`（最多 14 张参考图）、`generate_image_set`、`list_models`。只支持到 4.5，水印默认关，还在传 guidance_scale。
  - PyPI `jimeng-mcp-volcengine`：面向 seedream-4.0（https://pypi.org/project/jimeng-mcp-volcengine/ ）。
  - PyPI `timeverse-seedream-mcp`（https://pypi.org/project/timeverse-seedream-mcp/ ）。
  - 走第三方中转、不用方舟 Key 的：AceDataCloud/SeedreamMCP、runapi-ai/seedream-mcp、shinpr/mcp-image（BytePlus 渠道）。
- **结论**：MCP 生态对 5.x 的支持滞后。建议自己写一个调用 `/images/generations` 的薄封装 MCP。

## 5. 豆包 App 是否用同一模型
- 有官方说法：Seed 博客称 Seedream 5.5 正陆续在即梦、豆包、豆包工作、火山方舟上线。豆包里的入口是 App 或网页版的“图像生成”，再选模型 Seedream 5.5（来源：上面的 Seed 博客）。
- 所以模型系列相同。⚠️ 但豆包 C 端用的具体版本、参数和后处理是否和 API 完全一致，没有官方说明，无法核实。

## 6. SDK 与 OpenAI 兼容
- **OpenAI SDK**：`OpenAI(base_url="https://ark.cn-beijing.volces.com/api/v3", api_key=ARK_API_KEY)`，然后调用 `client.images.generate(model=..., prompt=..., size=..., output_format=..., response_format=...)`。方舟专有字段 `image`、`watermark`、`sequential_image_generation` 要放进 `extra_body`（来源：教程页示例）。
- **官方 Python SDK（新）**：`pip install --upgrade arkruntime`，`from arkruntime import Ark`，用 `client.images.generate(model, prompt, image=..., size, output_format, response_format, watermark=False)`，可以直接传 `image`（来源：教程页；PyPI https://pypi.org/project/arkruntime/ ）。
- **旧 SDK**：`pip install 'volcengine-python-sdk[ark]'`，`from volcenginesdkarkruntime import Ark`，调用方式一样。BytePlus 有迁移指南，说新旧两个包可以并存（https://console.byteplus.com/ark/region:ap-southeast-1/docs/migrate-ark-runtime-sdk ）。
- ⚠️ PyPI 上有个叫 `volcenginesdkarkruntime` 的包，里面没有代码（https://pypi.org/project/volcenginesdkarkruntime/ ），**不要 pip install 它**。

### 最小图生图示例（5.5）
```python
from arkruntime import Ark; import os
c = Ark(base_url="https://ark.cn-beijing.volces.com/api/v3", api_key=os.getenv("ARK_API_KEY"))
r = c.images.generate(model="doubao-seedream-5-5-261028",
    prompt="保持构图、线条与元素位置完全不变，仅将配色改为扁平化低饱和色，去除阴影与渐变",
    image="data:image/png;base64,...", size="2K", output_format="png",
    response_format="b64_json", watermark=False)
```
