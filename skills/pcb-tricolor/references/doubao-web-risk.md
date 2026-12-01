# 豆包（doubao.com）生图自动化：可行性与风险调研（2026-11）

> 标注【未核实】的内容，表示没有找到一手来源，或者只来自第三方/社区。

## 1. 现有开源项目

| 项目 | 方式 | 状态/更新 | Stars | 许可 |
|---|---|---|---|---|
| [Xian-debu/DoubaoCLI](https://github.com/Xian-debu/DoubaoCLI) | Playwright 通过 CDP 连接用户已登录的 Chrome/Edge（`--remote-debugging-port=9222`），直接操作 DOM，带 `draw` 生图命令和隐藏 `<input type=file>` 上传 | README 称：直接调 REST API 会被字节的 shark_admin 风控限流（错误码 710022002），走 UI 则不受限 | 【未核实】 | 【未核实】 |
| [Rabornkraken/browser2api](https://github.com/Rabornkraken/browser2api) | Playwright + 真实 Chrome CDP，自动化**即梦**（以及 Google Flow）：首次有头登录，会话保存在 `~/.browser2api/browser_data/`，拦截网络响应后下载 | 支持 Seedream 5.0、2K/4K（4K 需会员） | 【未核实】 | 【未核实】 |
| [iptag/jimeng-api](https://github.com/iptag/jimeng-api) | 逆向即梦/Dreamina 接口，`Authorization: Bearer <sessionid>`，兼容 OpenAI 格式；支持 ratio（1:1…21:9）和 1k/2k/4k，图生图可用 | Topic 页显示 2026-03-02 更新，约 1k star（[来源](https://github.com/topics/jimeng)）；README 警告滥用可能导致封号或被追究法律责任 | ~1k | 有 LICENSE 文件，类型【未核实】 |
| [zhizinan1997/jimeng-free-api-all](https://github.com/zhizinan1997/jimeng-free-api-all/issues/12) | 逆向即梦 sessionid | 2026-01 仍有 issue 活动 | 【未核实】 | 【未核实】 |
| LLM-Red-Team/doubao-free-api | 逆向豆包网页接口转 OpenAI API（[gitee 列表](https://gitee.com/llm-red-team/metaso-free-api)） | GitHub 页面抓取为空，**可能已删除或归档**；组织主页称"回归安全初心"（[来源](https://github.com/LLM-Red-Team)）。【未核实是否仍可用，倾向于已失效】 | — | — |
| 即梦 MCP：[ttkkasd/jimeng-mcp](https://github.com/ttkkasd/jimeng-mcp)、[jimeng-mcp-volcengine](https://pypi.org/project/jimeng-mcp-volcengine/)（官方 seedream API）；[c-rick/jimeng-mcp](https://mcpservers.org/es/servers/c-rick/jimeng-mcp)（逆向） | MCP 封装 | 大多封装的是**火山引擎官方 API**，c-rick 版是逆向 | — | — |
| 去水印类：[Qalxry/doubao-no-watermark](https://github.com/Qalxry/doubao-no-watermark)（GPL-3.0，油猴）、[LauZzL/doubao-downloader](https://github.com/LauZzL/doubao-downloader)、[idonweb/doubao-web-uwd](https://github.com/idonweb/doubao-web-uwd)（v1.1.3，2026-09） | 拦截 XHR `/im/chain/single` 和 fetch `/chat/completion`，读取 `image_ori_raw` 等原图字段；也会用两张水印位置不同的图互相覆盖拼合 | Qalxry 标注"2026.6.17 测试有效，随时可能失效"；LauZzL 提到部分账号拿不到无水印图 | — | GPL-3.0 / 其余【未核实】 |

结论：社区里**没有专门做"豆包网页生图"并且稳定维护的项目**。DoubaoCLI 最接近需求。即梦的生态更成熟，但即梦和豆包是两个产品。

## 2. 水印
- **明水印**：豆包网页下载的图带"豆包AI生成"文字水印。下载图的水印在**右下角**，网页上显示的图水印在**左上角**（[Qalxry README](https://github.com/Qalxry/doubao-no-watermark)、[aiwatermarkremover](https://aiwatermarkremover.dev/)）。
- **隐式标识**：用户协议 6.4 条写明，平台会加用户可感知的显式标识，同时在**文件元数据里加隐式标识**；用户不得删除、篡改这些标识（[用户协议](https://www.doubao.com/legal/terms)）。这一条依据的是 2025-09-01 起施行的《人工智能生成合成内容标识办法》（[Lexology](https://www.lexology.com/library/detail.aspx?g=b427f897-efdd-481d-90ca-a8fabf57ba87)）。图像里是否还有像素级隐形水印：【未核实】。
- **官方无水印下载**：消费端**没有找到官方途径**。去水印插件依赖原图字段，这个字段"某些版本"才有（Qalxry），而且违反协议 6.2/6.4。
- **对 PCB 三色量化的影响**：右下角那块半透明文字会被量化成实心色块或噪点，变成丝印/铜皮上的伪影。元数据经过量化、重新编码后基本会丢失，但主动去除标识本身就违反协议 6.4。可行做法：让用户自己裁掉水印区域，或者改走 Ark API 并设 `watermark:false`。

## 3. 分辨率/格式/比例/额度
- 豆包网页：原图分辨率、格式（jpeg/webp/png）、比例选择 UI、每日免费次数，**都没有找到一手来源【未核实】**。doubao-web-uwd 提到原图字段 `image_ori_raw`，分辨率存在子对象里。需要实测。
- 对照官方 Ark API（[火山方舟教程](https://ark.volcengine.com/region:cn-beijing/docs/image-generation-tutorial)，2026-11-19）：
  - Seedream 5.5 支持 1K/1.5K/2K 或自定义宽高（1280x720～约 2048²）；4.5 支持 2K/4K；
  - 输出 png/jpeg，有 `watermark` 布尔参数；
  - 最多 10～14 张参考图；
  - 限流 500 张/分钟。
- Seedream 5.0 pro 单价约 0.3 元/张（[aiteller 引官方价目](https://aiteller.jp/blog/doubao-shoyo-riyou)，二手来源）。

## 4. 登录、反爬与条款
- 登录：协议 3.1 条"建议"登录后使用（[协议](https://www.doubao.com/legal/terms)）。实际使用中生图需要登录，会话 cookie 包括 `sessionid` 等【cookie 名称在豆包上未核实；即梦用 sessionid 已确认，见 iptag】。
- 反爬：已知有 shark_admin 风控，带 cookie 直接调接口会被限流（DoubaoCLI）。验证码触发条件【未核实】。
- 选择器变动：Qalxry PR#1 是为"适配新版页面结构"而改的（[PR#1](https://github.com/Qalxry/doubao-no-watermark/pull/1)），并且依赖 React fiber 内部 props。DOM 方案可以预期**每隔几个月就要修一次**。
- **用户协议**（2026-09-17 生效，[原文](https://www.doubao.com/legal/terms)）中的相关条款：
  - 2.2：输出内容不得用于商业用途；
  - 2.11：仅授予个人、非商业的使用许可；
  - 2.9：禁止未经授权的访问、镜像等；
  - 5.1.1：禁止使用未经授权的插件、外挂或第三方工具干扰服务；
  - 5.1.2(9)：禁止反向工程；
  - 6.2：禁止以非法抓取、模拟下载等方式获取内容，也禁止删除平台标识；
  - 6.4：不得删除或篡改 AI 标识；
  - 9.4：禁止爬虫。
  - 另外 2.5 条提到豆包自己的"浏览器自动化操作"功能，但这是官方功能，**不等于允许第三方自动化**。

## 5. 推荐排序（面向 GitHub 开源、可复现的工具）
1. **(a) 官方 Ark API（首选）**
   - 优点：合规（有 API 协议）、稳定、参数可控（尺寸、png、`watermark:false`）、支持图生图、有限流说明，适合 CI 和复现。
   - 缺点：要实名开通火山账号并付费（几毛钱一张）；商用条款需要另查火山协议【未核实】。
2. **(d) 手动复制粘贴交接（零风险兜底）**
   - 工具只负责生成 prompt，用户在豆包里手动生成并下载，然后把文件交给工具量化。
   - 优点：不违反任何条款，维护成本为零。
   - 缺点：不是自动化；水印需要用户自己裁掉。
3. **(b) 用户自己的持久化浏览器 profile + 用户在场（user-in-the-loop）**
   - 做法参照 DoubaoCLI / browser2api：CDP 连接真实浏览器、人工登录、低频操作。
   - 优点：免费，不碰接口签名。
   - 缺点：DOM 改版会失效；技术上仍可能落入 5.1.1 条的"第三方工具"；输出带水印；不建议作为默认功能，最多作为实验性 opt-in，并写明风险。
4. **(c) 逆向 API + sessionid（不推荐发布）**
   - 直接违反 5.1.2(9) 反向工程和 9.4 爬虫条款；会被 shark_admin 限流；sessionid 泄露等于账号泄露；参照的 LLM-Red-Team 项目疑似已下架。对一个公开仓库来说，封号和法律风险最高。

**建议**：默认后端用 Ark API，备选为手动导入图片。如果要做浏览器后端，放在独立插件里，默认关闭，并在 README 中写明它违反豆包协议的风险。
