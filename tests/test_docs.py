"""文档和代码对得上：命令都写了、例子里的行能被接受、仓库内的链接有效。"""
import json
import re
import unittest
from pathlib import Path

from tests import env
from weiming_bridge import protocol

ROOT = Path(env.TOOLS)
DOCS = ["README.md", "README.zh-CN.md", "PROTOCOL.md", "PROTOCOL.zh-CN.md", "docs/integration.md", "docs/integration.zh-CN.md"]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def slug(title):
    return re.sub(r"[^\w\- ]", "", title.strip().lower()).replace(" ", "-")


class Docs(unittest.TestCase):
    def test_every_command_is_documented(self):
        names = re.search(r"COMMANDS = \((.*?)\)", read("quota_bridge.py"), re.S).group(1)
        for command in re.findall(r'"([\w-]+)"', names):
            for doc in ("PROTOCOL.md", "PROTOCOL.zh-CN.md"):
                with self.subTest(command=command, doc=doc):
                    self.assertIn(f"`{command}", read(doc))

    def test_example_lines_are_accepted(self):
        for doc in ("PROTOCOL.md", "PROTOCOL.zh-CN.md"):
            text = read(doc)
            found = []
            for start in re.finditer(r'^\{"type":', text, re.M):
                line, _ = json.JSONDecoder().raw_decode(text[start.start():])
                self.assertIsNotNone(protocol.normalize(line), line)
                found.append(line["type"])
            self.assertEqual(sorted(found), ["model", "price", "quota", "quota", "quota", "usage"], doc)

    def test_links_inside_the_repository_work(self):
        for doc in DOCS:
            for target in re.findall(r"\]\(([^)]+)\)", read(doc)):
                target = target.replace("https://github.com/palelit/foregleam-bridge/blob/main/", "/")
                if target.startswith("http"):
                    continue
                name, _, anchor = target.partition("#")
                base = ROOT if name.startswith("/") else (ROOT / doc).parent
                path = (base / name.lstrip("/")).resolve() if name else ROOT / doc
                with self.subTest(doc=doc, target=target):
                    self.assertTrue(path.exists())
                    if anchor:
                        titles = re.findall(r"^#+ (.+)$", path.read_text(encoding="utf-8"), re.M)
                        self.assertIn(anchor, [slug(t) for t in titles])


if __name__ == "__main__":
    unittest.main()
