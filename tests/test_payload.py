"""载荷 v2：结构、加解密往返、隐私白名单、样例文件。"""
import base64
import datetime as dt
import json
import os
import secrets
import time
import unittest
import zlib

from tests import env  # noqa: F401
from tests.helpers import assistant, claude_path, home, new_engine, run_builtin, write
from weiming_bridge import VERSION, payload, protocol

SAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples", "payload-v2.sample.json")


def iso_utc(ms):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ms / 1000))


class Build(unittest.TestCase):
    def setUp(self):
        self.ledger, self.engine = new_engine()
        self.addCleanup(self.ledger.close)
        self.now = int(time.time() * 1000)

    def add(self, rid, ts, tool="opencode", model="deepseek-v4.1-flash", **fields):
        line = {"type": "usage", "id": rid, "ts": ts, "tool": tool, "model": model, "input": 10, "output": 5, **fields}
        self.engine.ingest([protocol.normalize(line)], "test")

    def test_structure_days_and_hours(self):
        write(claude_path(), [assistant("today", 5, iso_utc(self.now)), assistant("old", 5, iso_utc(self.now - 3 * 86400_000)),
                              assistant("gone", 5, iso_utc(self.now - 40 * 86400_000))])
        run_builtin(self.engine, "claude-code")
        self.add("o1", self.now)
        p = payload.build(self.ledger, home(), self.engine.tools(), now=self.now)
        self.assertEqual((p["v"], p["bridge"]["version"]), (2, VERSION))
        self.assertEqual(len(p["usage"]["days"]), 35)
        self.assertEqual(p["usage"]["days"][-1]["d"], dt.date.today().isoformat())
        self.assertEqual([t["id"] for t in p["tools"]], ["claude-code", "opencode"])
        self.assertEqual(p["tools"][0], {"id": "claude-code", "name": "Claude Code", "short": "Claude", "color": "#E07A4F"})
        today = p["usage"]["days"][-1]["rows"]
        self.assertEqual(sum(r["in"] + r["out"] + r["cr"] + r["cw"] + r["n"] for r in today), 115 + 15)
        all_rows = [r for d in p["usage"]["days"] for r in d["rows"]]
        self.assertEqual(sum(r["in"] + r["out"] + r["cr"] + r["cw"] + r["n"] for r in all_rows), 230 + 15)  # 40 天前的不算
        claude_row = next(r for r in today if r["t"] == 0)
        self.assertEqual(p["models"][claude_row["m"]]["name"], "Opus 5.5")
        self.assertEqual(claude_row["cur"], "USD")
        self.assertGreater(claude_row["cost"], 0)
        hours = p["usage"]["today"]["hours"]
        self.assertEqual(sum(h["tok"] for h in hours), 130)
        self.assertEqual({p["providers"][i]["id"] for i in range(len(p["providers"]))}, {"anthropic", "deepseek"})
        self.assertIn("claude-code", [s["plugin"] for s in p["usage"]["sources"]])

    def test_model_raw_names_are_grouped(self):
        self.add("a", self.now, model="claude-opus-5-5-20261101")
        self.add("b", self.now, model="claude-opus-5-5")
        p = payload.build(self.ledger, home(), now=self.now)
        self.assertEqual(len(p["models"]), 1)
        self.assertEqual(p["models"][0]["raw"], ["claude-opus-5-5", "claude-opus-5-5-20261101"])
        self.assertEqual(p["models"][0]["provider"], "anthropic")

    def test_plugin_model_line_is_used(self):
        self.add("a", self.now, model="qwen3-coder:30b-a3b-q4_K_M", local=True)
        self.engine.ingest([protocol.normalize({"type": "model", "model": "qwen3-coder:30b-a3b-q4_K_M",
                                                "name": "我的 Qwen", "short": "Qwen 本地", "tiny": "QL"})], "test")
        m = payload.build(self.ledger, home(), now=self.now)["models"][0]
        self.assertEqual((m["name"], m["short"], m["tiny"], m["local"]), ("我的 Qwen", "Qwen 本地", "QL", True))
        self.assertNotIn("autoShort", m)


class Privacy(unittest.TestCase):
    def test_nothing_private_leaves(self):
        ledger, engine = new_engine()
        self.addCleanup(ledger.close)
        now = int(time.time() * 1000)
        write(claude_path(), [assistant("m1", 5, iso_utc(now))])
        run_builtin(engine, "claude-code")
        lines = [{"type": "usage", "id": "x:C:\\Users\\someone\\a.jsonl:1", "ts": now, "tool": "t", "input": 1,
                  "model": "C:\\Users\\someone\\models\\my-model.gguf", "email": "me@example.com", "prompt": "a private prompt"},
                 {"type": "usage", "id": "x:2", "ts": now, "tool": "t", "input": 1, "model": "/home/someone/llm/x.bin"},
                 {"type": "quota", "id": "t.x", "tool": "t", "label": "本周", "kind": "window", "usedPercent": 1,
                  "readAt": now, "account": "me@example.com", "token": "sk-secret"}]
        engine.ingest([protocol.normalize(x) for x in lines], "test")
        text = json.dumps(payload.build(ledger, home(), engine.tools()), ensure_ascii=False)
        for secret in ("someone", "Users", "me@example.com", "private prompt", "sk-secret", "secret-project", "/home"):
            self.assertNotIn(secret, text)


class Crypto(unittest.TestCase):
    def test_round_trip_and_format(self):
        key = secrets.token_bytes(32)
        body = {"v": 2, "generatedAt": "2026-12-17T13:06:00+08:00", "usage": {"days": []}, "名": "中文"}
        blob = payload.encode(body, key)
        self.assertNotIn(b"WM2", blob)
        plain = payload.decrypt(blob, key)
        self.assertEqual(plain[:3], b"WM2")
        self.assertEqual(json.loads(zlib.decompress(plain[3:], -15)), body)  # 原始 deflate，不带 zlib 头
        self.assertEqual(payload.decode(blob, key), body)
        with self.assertRaises(Exception):
            payload.decode(blob, secrets.token_bytes(32))

    def test_v1_still_decodes(self):
        key = secrets.token_bytes(32)
        self.assertEqual(payload.decode(payload.encrypt(b'{"version": 1}', key), key), {"version": 1})

    def test_key_format_matches_pairing_qr(self):
        raw = secrets.token_bytes(32)
        self.assertEqual(payload.key_bytes(base64.urlsafe_b64encode(raw).decode().rstrip("=")), raw)

    def test_digest_ignores_generated_at(self):
        a = {"v": 2, "generatedAt": "x", "usage": {}}
        self.assertEqual(payload.digest(a), payload.digest({**a, "generatedAt": "y"}))


class Sample(unittest.TestCase):
    def test_sample_file_is_well_formed_and_private(self):
        with open(SAMPLE, encoding="utf-8") as fh:
            text = fh.read()
        p = json.loads(text)
        self.assertEqual(p["v"], 2)
        self.assertEqual(len(p["usage"]["days"]), 35)
        n_tools, n_models = len(p["tools"]), len(p["models"])
        for day in p["usage"]["days"]:
            for row in day["rows"]:
                self.assertLess(row["t"], n_tools)
                self.assertLess(row["m"], n_models)
                self.assertEqual(row["cost"] is None, row["cur"] is None)
        for m in p["models"]:
            self.assertLessEqual(len(m["short"]), 12)
            self.assertLessEqual(len(m["tiny"]), 6)
        for secret in ("\\", "Users", "@", "C:/", "/home/"):
            self.assertNotIn(secret, text)
        compressed = payload.raw_deflate(payload.plaintext(p))
        self.assertLess(len(compressed), 8 * 1024)


if __name__ == "__main__":
    unittest.main()
