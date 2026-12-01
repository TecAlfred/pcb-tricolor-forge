# 贡献指南

1. 先跑离线测试：`python tests/test_core.py`（或 `pytest`），不需要 Key / EDA / 网络。
2. 改了 `eda_script.py` 或几何，请再跑：
   `pcbforge quant --in examples/sample_art.png --out /tmp/t --width 60 --bg-color F0BC81 --bg-class black`
   `pcbforge board --in /tmp/t/tricolor.png --out /tmp/b --width 60 --hole-d 2 --hole-x 30 --hole-y 4`
   `node tools/mock_eda.mjs /tmp/b/create_in_eda.js /tmp/b/geometry.json`
3. **三色契约不可改**（金 199,141,70 / 白 / 黑）。
4. **核心只依赖 numpy + Pillow**。新依赖请放进 optional-dependencies。
5. **不要引入 GPL/AGPL 代码**（gerbolyze、potrace、svg2shenzhen 等），保持 MIT。
6. 涉及嘉立创工艺数字、方舟价格/参数的改动，请在 PR 里附官方链接与核对日期。
7. EDA 侧改动请写明验证到第几级（1 本地 / 2 mock / 3 实机 / 4 Gerber / 5 DFM），没实机验证就别写"已验证"。
8. 不要提交 `.env`、API Key、个人图片或 `work/` 产物。
