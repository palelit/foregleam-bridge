#!/usr/bin/env python3
"""生成 Orca 插件仓库的内容。

Orca 的插件目录只认「orca-plugin.json 在仓库根目录」的仓库，所以 Orca 插件单独一个仓库，内容全部由这里生成：
hosts/orca/ 里提交过的文件 + 打包好的额度桥 bridge/ + LICENSE。不要在那个仓库里直接改代码。

    python -I scripts/export_orca.py <目标文件夹>

目标文件夹里除了 .git 以外的旧内容会先清空，所以只接受空文件夹，或者上次导出的插件仓库。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "hosts" / "orca"


def plugin_id(folder: Path) -> str | None:
    try:
        return json.loads((folder / "orca-plugin.json").read_text(encoding="utf-8")).get("id")
    except (OSError, ValueError):
        return None


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    target = Path(sys.argv[1]).resolve()
    if target == ROOT or ROOT in target.parents:
        print("目标文件夹不能在这个仓库里面", file=sys.stderr)
        return 1
    target.mkdir(parents=True, exist_ok=True)
    old = [p for p in target.iterdir() if p.name != ".git"]
    if old and plugin_id(target) != plugin_id(SRC):
        print(f"{target} 里有别的内容，不敢清空。换一个空文件夹。", file=sys.stderr)
        return 1
    bundler = [sys.executable, "-I", str(ROOT / "scripts" / "bundle_bridge.py"), "--host", "orca"]
    if subprocess.run(bundler).returncode:
        return 1
    tracked = subprocess.run(["git", "ls-files", "-z", "."], cwd=SRC, capture_output=True, check=True).stdout
    files = [SRC / name for name in tracked.decode("utf-8").split("\0") if name]
    files += [p for p in (SRC / "bridge").rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    for p in old:
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    for src in files:
        dest = target / src.relative_to(SRC)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    for name in ("LICENSE", ".gitattributes"):
        shutil.copyfile(ROOT / name, target / name)
    print(f"已导出 {len(files) + 2} 个文件 → {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
