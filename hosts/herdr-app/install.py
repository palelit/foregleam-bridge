#!/usr/bin/env python3
"""把微明 mod 装进 Herdr 桌面 App：复制 weiming/（含 .bridge/）到 ~/.config/herdr-app/mods/weiming/。

    python -I install.py            # 安装或更新（App 开着会立刻热加载）
    python -I install.py --remove   # 卸载（删掉 mods/weiming/）

改过额度桥后先运行 scripts/bundle_bridge.py，把最新的打包进 weiming/.bridge/。
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent / "weiming"
SKIP = {"__pycache__"}


def app_home() -> Path:
    if os.environ.get("HERDR_APP_HOME"):
        return Path(os.environ["HERDR_APP_HOME"])
    return Path.home() / ".config" / "herdr-app"


def sync(src: Path, dst: Path) -> int:
    """dst 变成 src 的样子；内容没变的文件不重写（App 每次保存都会热加载）。"""
    dst.mkdir(parents=True, exist_ok=True)
    changed = 0
    names = {p.name for p in src.iterdir() if p.name not in SKIP}
    for old in dst.iterdir():
        if old.name not in names and old.name not in SKIP:
            shutil.rmtree(old) if old.is_dir() else old.unlink()
            changed += 1
    # 先放 .bridge 和别的文件，main.js / mod.json 最后写，热加载时额度桥已经就位
    for path in sorted(src.iterdir(), key=lambda p: (p.name in ("main.js", "mod.json"), p.name)):
        if path.name in SKIP:
            continue
        target = dst / path.name
        if path.is_dir():
            changed += sync(path, target)
        elif not target.exists() or target.read_bytes() != path.read_bytes():
            shutil.copyfile(path, target)
            changed += 1
    return changed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--remove", action="store_true")
    args = ap.parse_args()
    home = app_home()
    if not home.is_dir():
        print(f"没找到 Herdr 桌面 App 的文件夹：{home}", file=sys.stderr)
        return 1
    dst = home / "mods" / "weiming"
    if args.remove:
        shutil.rmtree(dst, ignore_errors=True)
        print(f"已删除 {dst}")
        return 0
    if not (SRC / ".bridge" / "quota_bridge.py").exists():
        print("weiming/.bridge/ 里没有额度桥，先运行 scripts/bundle_bridge.py", file=sys.stderr)
        return 1
    n = sync(SRC, dst)
    print(f"已安装到 {dst}（{n} 个文件有变化）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
