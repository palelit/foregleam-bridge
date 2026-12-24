#!/usr/bin/env python3
"""把额度桥打包进各家插件：复制根目录的 quota_bridge.py、weiming_bridge/、PROTOCOL*.md、LICENSE
到各外壳的 bridge/（Herdr 桌面 App 的 mod 是 weiming/.bridge/，隐藏文件夹不触发热加载），
并写 BUNDLE.json（版本、文件数、内容摘要、打包时间）。内容没变就不动，免得每次打包都产生改动。

    python -I scripts/bundle_bridge.py                 # 重新打包所有外壳（orca、paseo、herdr、herdr-app）
    python -I scripts/bundle_bridge.py --host paseo    # 只打包一个
    python -I scripts/bundle_bridge.py --check         # 逐个文件核对副本是不是最新的（不是就退出码 1）

改了额度桥之后要重新打包，插件才会用上新代码。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
# 外壳 → (目标文件夹, 额外带上的文件)。App mod 用 herdr 外壳同一份 weiming_herdr.py（状态栏一行字、看住额度桥）
TARGETS = {
    "orca": ("hosts/orca/bridge", []),
    "paseo": ("hosts/paseo/bridge", []),
    "herdr": ("hosts/herdr/bridge", []),
    "herdr-app": ("hosts/herdr-app/weiming/.bridge", ["hosts/herdr/weiming_herdr.py"]),
}
HOSTS = tuple(TARGETS)
SKIP_DIRS = {"__pycache__"}
SKIP_SUFFIX = {".pyc", ".pyo"}


def source_files() -> list[tuple[Path, str]]:
    files = [(TOOLS / "quota_bridge.py", "quota_bridge.py"), (TOOLS / "PROTOCOL.md", "PROTOCOL.md"),
             (TOOLS / "PROTOCOL.zh-CN.md", "PROTOCOL.zh-CN.md"),
             (TOOLS / "LICENSE", "LICENSE")]
    root = TOOLS / "weiming_bridge"
    for path in sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix()):
        if path.is_dir() or SKIP_DIRS & set(path.relative_to(root).parts) or path.suffix in SKIP_SUFFIX:
            continue
        files.append((path, "weiming_bridge/" + path.relative_to(root).as_posix()))
    return files


def digest(files) -> str:
    h = hashlib.sha256()
    for src, rel in files:
        h.update(rel.encode() + b"\0" + src.read_bytes() + b"\0")
    return h.hexdigest()


def bridge_version() -> str:
    text = (TOOLS / "weiming_bridge" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'VERSION\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else "unknown"


def up_to_date(target: Path, files, sha: str) -> bool:
    """副本和源文件逐个一致、没有多出来的文件，BUNDLE.json 里的摘要也对得上。"""
    try:
        info = json.loads((target / "BUNDLE.json").read_text(encoding="utf-8"))
        have = {p.relative_to(target).as_posix() for p in target.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts}
        return (info.get("sha256") == sha and have == {rel for _, rel in files} | {"BUNDLE.json"}
                and all((target / rel).read_bytes() == src.read_bytes() for src, rel in files))
    except (OSError, ValueError):
        return False


def bundle(target: Path, files, sha: str) -> dict:
    # 只清空内容、保留目录本身：运行中的额度桥把它当工作目录，Windows 上删不掉目录
    target.mkdir(parents=True, exist_ok=True)
    for child in target.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    for src, rel in files:
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    info = {"version": bridge_version(), "bundledAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "files": len(files),
            "sha256": sha, "source": "quota_bridge.py + weiming_bridge/"}
    (target / "BUNDLE.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8",
                                        newline="\n")
    return info


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--host", choices=HOSTS, action="append", help="只处理这个外壳（可重复）；默认全部")
    args = ap.parse_args()
    files = source_files()
    code = 0
    for host in args.host or HOSTS:
        sub, extra = TARGETS[host]
        target = TOOLS / sub
        if not target.parent.is_dir():
            continue
        host_files = files + [(TOOLS / rel, Path(rel).name) for rel in extra]
        sha = digest(host_files)
        if args.check:
            ok = up_to_date(target, host_files, sha)
            print(f"{host}：插件里的额度桥是最新的" if ok else f"{host}：插件里的额度桥过期了，运行 scripts/bundle_bridge.py 重新打包")
            code = code or (0 if ok else 1)
            continue
        if up_to_date(target, host_files, sha):
            print(f"{host}：已经是最新的")
            continue
        info = bundle(target, host_files, sha)
        print(f"已打包额度桥 {info['version']}：{len(host_files)} 个文件 → {target}")
    return code


if __name__ == "__main__":
    sys.exit(main())
