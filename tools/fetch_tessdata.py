"""下载 OCR 语言包到 tools/tessdata/（不把 6.4 MB 二进制塞进 git）。

只下 tessdata_fast（Apache-2.0）：chi_sim ≈ 2.4 MB、eng ≈ 4.1 MB。
下载源用 jsDelivr——`raw.githubusercontent.com` 在部分网络下会返回 15 KB 的损坏文件，
所以脚本会**校验大小**，不合格就报错而不是留下坏包。

用法：
    python tools/fetch_tessdata.py            # 缺什么下什么
    python tools/fetch_tessdata.py --force    # 全部重下
"""
from __future__ import annotations

import argparse
import shutil
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent / "tessdata"
MIRRORS = [
    "https://cdn.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main/{name}",
    "https://fastly.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main/{name}",
    "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/master/{name}",
]
# 最小可接受体积（字节）：低于这个数基本就是错误页/半截文件
MIN_BYTES = {"chi_sim.traineddata": 2_000_000, "eng.traineddata": 3_000_000}


def _download(name: str) -> bool:
    target = HERE / name
    need = MIN_BYTES.get(name, 1000)
    for url in MIRRORS:
        try:
            with urllib.request.urlopen(url.format(name=name), timeout=180) as r:
                data = r.read()
        except Exception as e:
            print(f"  {url.split('/')[2]}: {e}")
            continue
        if len(data) < need:
            print(f"  {url.split('/')[2]}: 只拿到 {len(data)} 字节（<{need}），判定为损坏，换源")
            continue
        target.write_bytes(data)
        print(f"  OK {name} {len(data):,} 字节")
        return True
    return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    HERE.mkdir(parents=True, exist_ok=True)

    ok = True
    for name in ("chi_sim.traineddata", "eng.traineddata"):
        p = HERE / name
        if p.exists() and not args.force:
            if p.stat().st_size >= MIN_BYTES.get(name, 1000):
                print(f"  已有 {name} {p.stat().st_size:,} 字节，跳过")
                continue
            print(f"  {name} 体积异常（{p.stat().st_size}），重下")
        print(f"下载 {name} …")
        ok = _download(name) and ok

    # configs/：tesseract 的 `tsv` 输出模板，缺了会报 "read_params_file: Can't open tsv"
    cfg = HERE / "configs"
    if not (cfg / "tsv").exists():
        tesseract = shutil.which("tesseract")
        candidates = [Path("D:/tesseract-ocr/tessdata/configs"),
                      Path(r"C:\Program Files\Tesseract-OCR\tessdata\configs")]
        if tesseract:
            candidates.insert(0, Path(tesseract).resolve().parent / "tessdata" / "configs")
        for c in candidates:
            if (c / "tsv").exists():
                shutil.copytree(c, cfg, dirs_exist_ok=True)
                print(f"  已从 {c} 复制 configs/")
                break
        else:
            print("  警告：没找到 configs/，tesseract 的 tsv 输出会失败；"
                  "可从 Tesseract 安装目录的 tessdata/configs 复制过来")

    print("完成" if ok else "有文件下载失败")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
