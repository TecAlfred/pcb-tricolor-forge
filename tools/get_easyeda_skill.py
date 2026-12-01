"""下载官方 easyeda-api-skill（给 AI 用：一条命令把 EDA 桥准备好）。

仓库：https://github.com/easyeda/easyeda-api-skill （默认分支 main）

本仓库**不打包**它的代码（该仓库根目录没有 LICENSE 文件，只有 SKILL.md 里写了 MIT），
所以这里只负责"帮你下到本地并校验关键文件存在"。

用法：
    python tools/get_easyeda_skill.py                 # 下到当前目录的 easyeda-api-skill/
    python tools/get_easyeda_skill.py --dest D:/tools/easyeda-api-skill
    python tools/get_easyeda_skill.py --with-deps     # 顺便 npm install（只装 ws）
    python tools/get_easyeda_skill.py --force         # 已存在也重下

下完要做的事（脚本会打印）：
    1. 嘉立创EDA专业版 → 高级 → 扩展管理器 → 装 Run API Gateway
    2. 该扩展配置里勾「允许外部交互」+「显示在顶部菜单」
    3. 顶部菜单栏 API Gateway → 重新连接
    4. 打开一个空白 PCB 图页
    5. pcbforge eda status    # 应看到 edaConnected: true
"""
from __future__ import annotations

import argparse
import io
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

REPO = "easyeda/easyeda-api-skill"
BRANCH = "main"
ZIP_URL = f"https://codeload.github.com/{REPO}/zip/refs/heads/{BRANCH}"
GIT_URL = f"https://github.com/{REPO}.git"
MUST_HAVE = ["SKILL.md", "scripts/bridge-server.mjs", "package.json"]


def _say(msg: str) -> None:
    print(msg, flush=True)


def _check(dest: Path) -> bool:
    missing = [f for f in MUST_HAVE if not (dest / f).exists()]
    if missing:
        _say(f"  ✗ 缺少关键文件：{missing}")
        return False
    _say(f"  ✓ 关键文件齐全（{dest}）")
    return True


def via_git(dest: Path) -> bool:
    if not shutil.which("git"):
        return False
    _say(f"用 git clone {GIT_URL} …")
    r = subprocess.run(["git", "clone", "--depth", "1", "-b", BRANCH, GIT_URL, str(dest)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        _say(f"  git 失败：{(r.stderr or r.stdout).strip()[:300]}")
        return False
    return True


def via_zip(dest: Path) -> bool:
    _say(f"用 ZIP 下载 {ZIP_URL} …")
    try:
        with urllib.request.urlopen(ZIP_URL, timeout=180) as r:
            data = r.read()
    except Exception as e:
        _say(f"  下载失败：{e}")
        return False
    if len(data) < 10_000:
        _say(f"  只拿到 {len(data)} 字节，判定为错误页")
        return False
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root = {n.split("/")[0] for n in z.namelist() if n}
        z.extractall(dest.parent)
        inner = dest.parent / next(iter(root))
    if inner.resolve() != dest.resolve():
        if dest.exists():
            shutil.rmtree(dest)
        inner.rename(dest)
    _say(f"  解压完成 {len(data):,} 字节")
    return True


def npm_install(dest: Path) -> None:
    if not shutil.which("npm"):
        _say("  跳过 npm（本机没有 npm）——桥运行需要 Node.js 18+，请自行安装后跑 npm install")
        return
    _say("npm install（只依赖 ws）…")
    r = subprocess.run(["npm", "install", "--no-audit", "--no-fund"], cwd=dest,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       shell=(sys.platform == "win32"))
    tail = (r.stdout or r.stderr or "").strip().splitlines()[-3:]
    _say("  " + " | ".join(tail) if tail else "  (无输出)")
    if r.returncode != 0:
        _say("  ⚠ npm install 失败，手动执行：cd easyeda-api-skill && npm install")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default="easyeda-api-skill")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--with-deps", action="store_true")
    args = ap.parse_args(argv)

    dest = Path(args.dest).expanduser().resolve()
    if dest.exists():
        if not args.force and _check(dest):
            _say("已存在且完整，跳过下载（--force 可强制重下）")
        else:
            shutil.rmtree(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)

    ok = dest.exists() or via_git(dest) or via_zip(dest)
    if not ok:
        _say("下载失败。手动办法：浏览器打开")
        _say(f"  https://github.com/{REPO}/archive/refs/heads/{BRANCH}.zip")
        return 1
    if not _check(dest):
        return 2
    if args.with_deps:
        npm_install(dest)

    bridge = dest / "scripts" / "bridge-server.mjs"
    _say("")
    _say("下一步：")
    _say(f"  1) cd \"{bridge.parent}\" && node bridge-server.mjs")
    _say("  2) 嘉立创EDA专业版 → 高级 → 扩展管理器 → 装 Run API Gateway")
    _say("  3) 该扩展配置里勾「允许外部交互」+「显示在顶部菜单」")
    _say("  4) 顶部菜单栏 → API Gateway → 重新连接")
    _say("  5) 打开一个空白 PCB 图页，然后：pcbforge eda status")
    _say("")
    _say("详细步骤与故障对照：skills/pcb-tricolor/references/eda-gateway.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
