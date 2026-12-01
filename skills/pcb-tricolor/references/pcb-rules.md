# 装饰 PCB 工程规则（可复用手册）

> 随 pcb-tricolor-forge 分发。§13 的复现入口指向原工程仓库，在本仓库中由 `pcbforge board` 统一实现。

> 来源：`L:\AIfunny\PCB` 全部工程的实测结论 —— 鲸圆券 v1→R9、DeepseekTokenBank V1→V3.3、TOKENcard V1、plan2/shell/shell_fix 的 CNC 段。
> 提炼自 `deepseekTOKEN/PCB制作经验总结.md`（690 行）与各版 README 的"局限/取舍"章节。
> 用法：新任务开工前通读一遍，比读原始 690 行快，且只保留可判定的规则。每条规则后面写的是**为什么**，不是流程叙述。

---

## 0. 适用边界

**适用**：把 2D 插画/票券/图案做成双面或单面装饰 PCB（沉金 + 阻焊 + 普通丝印，无网络、无元件、无电气功能）。

**不适用**：任何有电气功能的板子（阻抗、叠层、EMC、电源完整性一律不覆盖）。装饰板不谈信号，只谈"能不能印出来、颜色对不对、方向对不对"。

---

## 1. 材料映射：只有三种"颜色"可用

| 视觉 | 制造表达 | 必须同时满足 |
|---|---|---|
| 金色 | 该面铜层 ∩ 该面阻焊开窗 | 开窗完全落在铜内；开窗不出板框；表面处理选 ENIG |
| 白色 / 黑色 | 普通丝印（颜色由板厂油墨决定，不是图层） | 不压露铜；完整落在板内 |
| 底色（黑/白/紫…） | 有阻焊覆盖的板面 | 只是板厂选项，不需要画任何图元 |

- **金色不是油墨**，不能当彩色印刷处理；插画里的"米金/浅金/深金"全部折算成同一个露铜。
- **黑色不需要"黑油墨图元"**：黑 = 阻焊覆盖 + 没有丝印。
- **渐变不可制造**：V3 与 TOKENcard 都直接省略渐变背景，保留文字本体。
- **灰色不可制造**：TOKENcard 把灰字统一改黑丝印，并把细体加粗到可制造。

---

## 2. 四套坐标必须分开，混用必错

| 坐标 | 含义 | 陷阱 |
|---|---|---|
| EDA/制造存储 | 整板俯视坐标，底层图元也用板坐标 | 底层 `x/y` 不代表"从背面看"的左右 |
| 编辑器 2D 顶视图 | 从顶层看整板 | 底层在这里显示为镜像，**这只是投影** |
| 3D 翻面 | 把板子翻过来看 | 存储坐标在此再翻一次 |
| 实物背面 | 从另一侧观察 | 唯一验收标准 |

**单位**：几何 JSON 用 **mil**（1 mil = 0.0254 mm）。图片/分析坐标 **y 向下**，EDA 路径 **y 向上**，不能混。

**绕向**：外轮廓顺时针、孔逆时针；**镜像后必须逐环反序**，否则绕向翻转、填充错误。

**坐标原点**：不要假设板角在 (0,0)。R9 / V3.3 的板框实测从 `x≈3811.8 mil, y=0` 起、y 向下为负，IMAGE 的 `bbox_mil` 同样是绝对值。

---

## 3. 底层方向：按材料层分别决定（最贵的一课，R7→R8→R9 三轮才定）

| 层 | 存储方向 | 为什么 |
|---|---|---|
| 顶层铜 / 阻焊开窗 / 丝印 | 与正面设计一致 | 顶层直接按设计坐标制造 |
| 底层铜 | **与正面同坐标，不镜像** | 连续铜皮只承载开窗，不承载"观看者"信息 |
| 底层阻焊开窗 | **按板轴 x 预镜像** | 抵消实物翻面，使金色图案同向 |
| 底层丝印 | **按板轴 x 预镜像** | 同上，文字才不会反 |
| 所有 IMAGE 的 `horizonMirror` | **一律 false** | 路径已镜像，再开就是二次镜像 |

三条判据，下次直接套：

- **规则 A**：文字/人物/花纹等"观看方向敏感"的层 → 预镜像。
- **规则 B**：连续承载层（整片铜）→ 跟随正面坐标，不镜像。
- **规则 C**：**不要叠加两次镜像**。路径镜像了就关掉图元镜像开关。

反例（R8 的失败）：把底层三层统一改成同坐标，结果背面文字全反 → 证明"整面统一"两种做法都错。

---

## 4. IMAGE 投递契约（R5 定型，后面全部照抄）

```
每个连通 source → 1 个 IMAGE
x, y            = 该 source bbox 的左 / 上
width, height   = bbox 宽 / 高
rotation        = 0
horizonMirror   = false
primitiveLock   = false
```

- **一个 source 一次 `createComplexPolygon(source)`**。R4 的失败原因就是把整个 source 数组一次性传进去 —— 它要的是"扁平的多环结构"，不是"所有图元的二维数组"。
- 路径用**绝对坐标**（不用相对偏移），便于逐块回溯。
- 同一板的铜、开窗、丝印**共用一套缩放与套准**，只允许一个整体平移量（R9 的 `common_layer_shift_mm = -0.018`）。

---

## 5. 精度与细线

- 矢量化后序列化/舍入/平移可能产生自相交。对易失败的字形用 `set_precision(grid_size=0.00254)`（=0.0001 mil），之后**重新检查面积、有效性、bbox**。
- **不要全局 simplify**，**不要为通过检查而整体腐蚀**。鲸圆券原画最细 0.0417 mm，是画稿固有特征。
- 细线宽度的统计口径要写清楚：R9 用 48 px/mm 距离变换脊线采样，报 min/p05/p50/p95，并**注明"栅格估算，非 Gerber 实测"**。
- 板厂 DFM 可能简化 ~0.075–0.1 mm 以下的稳定特征 → 想量产就另出"可制造优先"版本（统一加粗后重检），不要拿原稿赌。

---

## 6. 本地自检清单（checks.json 必备）

| 检查 | 判定 |
|---|---|
| 板框 | 单一闭合环，`outline_valid` |
| 铜 | 单铜岛数；铜到板边距离（R9/V3 用 0.34 mm） |
| 开窗无铜 | 面积必须 0 |
| 开窗出板 | 面积必须 0 |
| 丝印压开窗 | 常规区必须 0；有 flush 策略时另报重叠面积与占比 |
| 丝印出板 | 面积必须 0 |
| 丝印-开窗净距 | ≥ 0.10 mm（工程取 0.13 mm） |
| 丝印-板边 | 报告最小值（R9 为 3.83 mm） |
| 套准 | 整体艺术中心 = 板中心 ±0.05 mm |
| decode 往返 | 编码再解码的面积差 ~1e-3 mm² 量级 |
| 沉金比例 | 按 §10 公式，含 20% 阈值标记 |

`validation_stage` 字段必须写清"本地几何 / 实机 / Gerber / DFM 各自到哪一步"，不允许只写 `passed: true`。

---

## 7. EDA 脚本骨架（照这个写，不要自己发明 API）

```js
(async () => { try {
  const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (!doc || doc.documentType !== 3) throw ...        // 必须确认是 PCB 图页
  // 13 类图元空白检查，任一非空即停
  const names = ['pcb_PrimitivePolyline','pcb_PrimitiveImage','pcb_PrimitivePad',
    'pcb_PrimitiveLine','pcb_PrimitiveArc','pcb_PrimitiveFill','pcb_PrimitiveRegion',
    'pcb_PrimitiveString','pcb_PrimitiveVia','pcb_PrimitiveComponent','pcb_PrimitivePour',
    'pcb_PrimitiveDimension','pcb_PrimitiveObject'];
  // 几何断言：版本、镜像约定、每层数量、中心、总量
  const poly = eda.pcb_MathPolygon.createPolygon(g.outline);
  await eda.pcb_PrimitivePolyline.create('', L.BOARD_OUTLINE, poly, 4, false);
  for (const [layer, key] of layers) for (const source of g[key]) {
    const bb = bboxOf([source]);
    const p  = eda.pcb_MathPolygon.createComplexPolygon(source);
    await eda.pcb_PrimitiveImage.create(bb.l, bb.t, p, layer, bb.r-bb.l, bb.t-bb.b, 0, false, false);
  }
  await eda.pcb_Document.save();
  await eda.pcb_Document.zoomToBoardOutline();
} catch (e) { /* 弹窗：已中断，可能留下部分图元，不要在同一文档盲目重跑 */ } })();
```

**图层枚举**（实测）：`TOP=1, BOTTOM=2, TOP_SILKSCREEN=3, BOTTOM_SILKSCREEN=4, TOP_SOLDER_MASK=5, BOTTOM_SOLDER_MASK=6, BOARD_OUTLINE=11`；文档类型 `PCB=3`。

**不要发明 API**。TOKENcard 初版就是因为臆造 `eda.dmt_SelectControl([...])` / `doc.createPrimitiveList()` 而在实机跑不起来，修复方式是逐条照抄 R9 的实测用法。

---

## 8. 长任务：异步 + 轮询，不要占着请求等

桥的请求超时是 30 s；3090 个图元远超。做法：

```js
globalThis.__r9Live = { state:'running', stage:'creating', progress:0 };
(async () => { ... 每 250 个写一次 progress ... })();
return { started: true };      // 立刻返回，不 await 完整 Promise
```

发起端轮询 `getAllPrimitiveId(layer).length` 判断进度。**超时 ≠ 没执行**：先查文档 UUID、现有图元数、是否已有部分新图元、是否已保存，再决定是否重跑。盲目重跑会产生重复图元。

---

## 9. 补丁：先建后删，失败回滚

改已有板子，不要整板重建（用户可能手动加过孔/图元）：

1. **匹配**：图层 + 数量 + bbox x/y + w/h + rotation + horizonMirror，已用图元不重复匹配。
2. **创建**：全部新图元先建。
3. **删除**：只有全部创建成功才批量删旧。
4. **回滚**：创建阶段失败 → 删本次新建、保留旧图元、不执行删除、弹窗说明。
5. **回读**：删完重新读层数量、bbox、rotation、horizonMirror、保存状态。

**边界**：补丁只碰明确匹配的目标层。R8/R9 的补丁不动顶层、板框、孔和非 IMAGE 图元。

**局限**：bbox 匹配不是形状哈希，证明不了"同尺寸的人工改动"。这种情况在新 PCB 重建，或按确切对象另写补丁。

---

## 10. 工艺核算

**沉金比例**（板厂双面口径）：

```
沉金比例 = (顶面露铜 + 底面露铜) / (顶面板材面积 + 底面板材面积)
```

- 完整复制背面**不会**把比例翻倍（公式已经对两面求和）。
- 被阻焊覆盖的铜**不算**沉金面积。
- 20% 只是核算阈值，不是优惠资格；下单前必须查当期规则与账户券。

**丝印避金**：常规区 ≥0.13 mm 净距；确实保不住细节时才用 **flush 策略**（允许丝印压金，但要报重叠面积与占比，V3.3 反面实测 0.4704 mm² = 0.0472%，阈值 ≤2%）。

**真实挂孔**：必须是 NPTH/PTH 钻孔对象。丝印画圆、图片留白、默认过孔都**不会**让板厂钻孔。

**CNC 免费档**（2026-11 核对的嘉立创规则，会变）：包络 80×80×8 内、无侧面特征、加工 ≤0.5 h，每月 2 件。要免费就按 79.8×55.6 这类"刻意留边"的尺寸设计，别卡 80 边界。

---

## 11. 图元预算与"千图元"现象

- 自设预算 **每面丝印 ≤950 个 IMAGE**（V3.3 实测正面 814 / 反面 758）。
- 实机出现过"背面右联图案消失"，与"该区域图元排在第 1000 个之后"高度吻合，但**这是相关性，不是官方硬上限**，任何场合都不要当规则引用。
- 降图元数的合法手段：提高**栅格孤立碎点**清理阈值（V3.3 用 0.012 mm²），**矢量文字仍按 0.004 mm² 保留**，不合并主体线稿。

---

## 12. 反模式清单（照编号引用即可）

1. 把参考工程的底层存储约定当物理规则 → 必须按层功能判断。
2. 把 2D 顶视图当成品背面 → 只认 3D 与实物。
3. 一次性处理所有底层 → 铜、开窗、丝印分开定。
4. 把图片颜色当工艺颜色 → 只有露铜/阻焊/丝印三种。
5. 只查 bbox 不查方向 → bbox 相同也能镜像。
6. 长任务超时后盲目重跑 → 先查 UUID 与图元数。
7. 忽略用户手动改动 → 用补丁，不整板重建。
8. 为通过检查而腐蚀细节 → 先问这是画稿特征还是噪声。
9. 在 2D/3D 预览图页跑创建脚本 → `documentType` 必须是 3。
10. 一次把整组 source 传给 `createComplexPolygon` → 每个 source 调一次。

---

## 13. 复现入口（脚本 → 产物）

| 工程 | 几何构建 | 出 EDA 脚本 | 校验 |
|---|---|---|---|
| 鲸圆券 R9 | `tools/deepseek_token/_work_deepseek_r{7,8,9}/deliver_r*.py` | 同左，写 `deepseekTOKEN/scripts/R9/` | `_work_deepseek_r9/sim_r9.js`、`sim_patch_r9.js` |
| TOKEN BANK V3.3 | `deepseekTOKEN2/work/build_v1.py` + `work/v3/*` | `work/v3/generate_eda_script_v3.py` | `work/run_eda_mock_v2.js` |
| TOKENcard V1 | `TOKENcard/work/build_card.py`（复用 `pcb-art-keychain/scripts/build_pcb_art.py`） | `TOKENcard/work/build_eda_script_v2.py` | `TOKENcard/work/run_eda_mock_v2.js` |
| plan2（PCB+CNC） | `deepseekTOKEN2/plan2/work/build_pcb_plan2.py` / `build_frame_plan2.py` | `work/generate_eda_plan2.py` | `work/run_eda_mock_p2.js`、`verify_cad_plan2.py` |

**注意**：`tools/deepseek_token/_work_deepseek*/` 里的脚本靠 `_paths.py` 做旧路径兼容（见该文件头部说明）。工作目录是脚本自身所在目录，不再依赖仓库根。

---

## 14. 验证分级：没证据就不许写"完成"

| 级 | 证据 | 允许的措辞 |
|---|---|---|
| 1 本地几何 | `checks.json` 全项通过 | "本地几何通过" |
| 2 脚本结构 | `node --check` + mock 端到端（图元数、分层计数、镜像违例=0） | "脚本结构验证通过" |
| 3 实机 EDA | 文档 UUID + 逐层 `getAllPrimitiveId` 计数 + bbox 比对 + `save()` 返回 | "实机生成并保存" |
| 4 Gerber | 导出 + 独立解析（层齐全、范围、光圈、最小特征） | "Gerber 解析通过" |
| 5 板厂 DFM | 最小线宽/间距、阻焊桥、细颈、小孤立铜、丝印可读性、沉金比例、板边距 | "可下单" |

**当前全项目状态**：1、2 普遍通过；3 只有 R7/R8/R9 有证据；4 已用 `tools/gerber/` 对 R9 / V3.3 / TOKENcard / plan2 四块板完成（几何直出 + 独立解析全部 PASS，见 `tools/gerber/out/SUMMARY.json`）；5 一次都没做过。所以"能不能印出来"在 5 之前仍然只是估计。
