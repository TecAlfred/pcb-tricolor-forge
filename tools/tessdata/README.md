# tools/tessdata — 随仓库打包的 OCR 语言包

让 `textspec.py` **开箱即用**，不用另外去装中文语言包。

| 文件 | 来源 | 许可 | 大小 |
|---|---|---|---|
| `chi_sim.traineddata` | [tesseract-ocr/tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) | Apache-2.0 | ~2.4 MB |
| `eng.traineddata` | 同上 | Apache-2.0 | ~4.1 MB |
| `configs/` | Tesseract 官方配置（含 `tsv`） | Apache-2.0 | ~10 KB |

Tesseract 本身（引擎）**不在这里**，需要系统安装：

- Windows: <https://github.com/UB-Mannheim/tesseract/wiki>
- macOS: `brew install tesseract`
- Linux: `apt install tesseract-ocr`

`textspec.py` 会自动把 `TESSDATA_PREFIX` 指向本目录；要覆盖就传 `--tessdata`。

## 为什么用 tessdata_fast 而不是 best

`best` 版中文包约 40 MB，准确率略高但对"已经排好版的印刷字"差别不大；
本项目场景是**粗定位 + 人工核对**，坐标比字准更重要，所以选体积小的 fast。

## 想要更高准确率

| 方案 | 体积 | 中文准确率 | 代价 |
|---|---|---|---|
| `tessdata_fast`（当前） | 2.4 MB | 中 | 无 |
| `tessdata_best` | ~40 MB | 较高 | 仓库变大 |
| PaddleOCR | ~230 MB + Paddle 运行时 | 高 | 依赖重，不适合随仓库打包 |
| EasyOCR | ~1.2 GB（含 PyTorch） | 较高 | 更重 |
| 豆包视觉模型（Ark） | 0（复用已有 Key） | 高（正文） / 中（坐标） | 需联网、按调用计费 |

换 `best` 包：

```bash
curl -L -o tools/tessdata/chi_sim.traineddata \
  https://cdn.jsdelivr.net/gh/tesseract-ocr/tessdata_best@main/chi_sim.traineddata
```

> 实测提醒：`raw.githubusercontent.com` 在这台机器上曾返回 15 KB 的损坏文件，
> 用 **jsDelivr**（`cdn.jsdelivr.net/gh/...`）稳定拿到正确的 2.4 MB。下载后务必核对大小。

## 许可与署名

语言包与配置来自 Tesseract OCR 项目，Apache License 2.0。
本仓库只做原样分发，未修改。Tesseract 引擎本身的许可见其官方仓库。
