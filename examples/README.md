# 示例

- `sample_art.png`：合成的测试图（纸色底纹 + 蓝色块 + 线条），用来演示"纸色被误判成金"和 `--bg-color` 修正，CI 也用它。
- `plan.example.json`：配色方案示例。
- `mcp/`：各客户端 MCP 配置片段。

完整走一遍（不花钱）：

```bash
pcbforge gen   --in examples/sample_art.png --out work --plan examples/plan.example.json --dry-run
pcbforge quant --in examples/sample_art.png --out work/tri --width 60 --bg-color F0BC81 --bg-class black
pcbforge board --in work/tri/tricolor.png --out work/board --width 60 --hole-d 2 --hole-x 30 --hole-y 4
node tools/mock_eda.mjs work/board/create_in_eda.js work/board/geometry.json
```

请不要把有版权的原图提交到仓库；放自己的作品或授权图片。
