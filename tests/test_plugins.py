"""插件协议：行解析和白名单、清单校验、外部插件子进程、inbox 增量读取、内置额度插件。"""
import json
import os
import sys
import textwrap
import time
import unittest

from tests import env
from tests.helpers import home, new_engine
from weiming_bridge import plugins, protocol
from weiming_bridge.builtin import herdr_usage, orca


class Lines(unittest.TestCase):
    def test_usage_whitelist_drops_everything_else(self):
        kind, rec = protocol.normalize({
            "type": "usage", "id": "x:1", "ts": "2026-12-17T13:04:00+08:00", "tool": "Crush", "model": "deepseek-v4.1-flash",
            "input": 1200, "output": 340, "cacheRead": 56000, "prompt": "secret prompt", "path": "C:\\Users\\me",
            "email": "me@example.com", "cacheWrite1h": 99, "priorCost": 3})
        self.assertEqual(kind, "usage")
        self.assertEqual(rec["tool"], "crush")
        self.assertEqual(rec["total"], 1200 + 340 + 56000)
        self.assertNotIn("secret", json.dumps(rec))
        self.assertNotIn("me@", json.dumps(rec))
        self.assertEqual(rec["cw1h"], 0)          # 内部字段：外部插件给了也不认
        self.assertNotIn("prior_cost", rec)

    def test_usage_validation(self):
        good = {"type": "usage", "id": "a", "ts": 1797500000, "tool": "t", "model": "m", "input": 1}
        self.assertIsNotNone(protocol.normalize(good))
        for broken in ({"id": None}, {"ts": "yesterday"}, {"tool": "bad tool!"}, {"model": ""}, {"input": -5}):
            with self.subTest(broken=broken):
                self.assertIsNone(protocol.normalize({**good, **broken}))
        self.assertEqual(protocol.normalize({**good, "ts": 1797500000123})[1]["ts"], 1797500000123)  # 毫秒也认
        self.assertEqual(protocol.normalize({**good, "input": True, "total": 50})[1]["n"], 50)
        cost = protocol.normalize({**good, "cost": 0.01, "currency": "usd"})[1]
        self.assertEqual((cost["cost"], cost["currency"]), (0.01, "USD"))
        self.assertIsNone(protocol.normalize({**good, "cost": 0.01})[1]["cost"])  # 没货币：不认费用

    def test_total_only(self):
        rec = protocol.normalize({"type": "usage", "id": "a", "ts": 1797500000, "tool": "t", "model": "m", "total": 9})[1]
        self.assertEqual((rec["n"], rec["total"], rec["input"]), (9, 9, 0))

    def test_quota_kinds(self):
        base = {"type": "quota", "id": "x.5h", "tool": "x", "label": "5 小时", "readAt": "2026-12-17T13:04:00+08:00"}
        w = protocol.normalize({**base, "kind": "window", "usedPercent": 140, "resetAt": 1797500000, "account": "a@b.c"})[1]
        self.assertEqual(w["usedPercent"], 100)
        self.assertNotIn("a@b.c", json.dumps(w))  # 账号只留摘要
        b = protocol.normalize({**base, "kind": "balance", "balance": {"amount": 23.5, "currency": "CNY", "total": 50}})[1]
        self.assertEqual(b["balance"], {"amount": 23.5, "currency": "CNY", "total": 50})
        c = protocol.normalize({**base, "kind": "count", "count": {"used": 30, "limit": 100}, "estimated": True})[1]
        self.assertEqual((c["count"], c["estimated"]), ({"used": 30, "limit": 100}, True))
        self.assertIsNone(protocol.normalize({**base, "kind": "count", "count": {"used": 30}}))  # App 读不了没有 limit 的
        self.assertIsNone(protocol.normalize({**base, "kind": "window"}))
        self.assertIsNone(protocol.normalize({**base, "kind": "other", "usedPercent": 1}))
        self.assertIsNone(protocol.normalize({**base, "kind": "window", "usedPercent": 1, "readAt": None}))

    def test_model_and_price_lines(self):
        m = protocol.normalize({"type": "model", "model": "q:30b", "name": "Qwen", "short": "x" * 13, "tiny": "Q", "local": True})[1]
        self.assertEqual(m, {"model": "q:30b", "name": "Qwen", "tiny": "Q", "local": True})
        p = protocol.normalize({"type": "price", "model": "d", "currency": "cny", "perMTok": {"input": 1, "output": "x"}})[1]
        self.assertEqual(p, {"model": "d", "currency": "CNY", "perMTok": {"input": 1.0}})

    def test_jsonl_skips_bad_and_unknown_lines(self):
        data = (b'{"type":"usage","id":"a","ts":1797500000,"tool":"t","model":"m","input":1}\n'
                b'not json\n{"type":"future-thing","x":1}\n[1,2]\n'
                b'{"type":"usage","id":"b"}\n\n' + b'{"type":"usage","pad":"' + b"x" * 70000 + b'"}\n')
        items, bad = protocol.parse_jsonl(data)
        self.assertEqual([v["id"] for _, v in items], ["a"])
        self.assertEqual(bad, 4)  # 坏 JSON、数组、缺字段、超长；未知 type 不算坏

    def test_manifest(self):
        good = {"protocol": 1, "id": "crush", "command": ["python", "main.py"], "provides": ["usage"],
                "interval": 5, "tools": [{"id": "crush", "name": "crush", "short": "crush", "color": "#6c72d9"},
                                         {"id": "Bad Id"}]}
        m, err = protocol.validate_manifest(good, "crush")
        self.assertIsNone(err)
        self.assertEqual((m["interval"], m["tools"][0]["color"], len(m["tools"])), (30, "#6C72D9", 1))
        for broken in ({"protocol": 2}, {"id": "Open Code"}, {"command": "python main.py"}, {"provides": ["cost"]},
                       {"command": []}):
            with self.subTest(broken=broken):
                self.assertIsNotNone(protocol.validate_manifest({**good, **broken}, "crush")[1])
        self.assertIsNotNone(protocol.validate_manifest(good, "other-dir")[1])


PLUGIN = textwrap.dedent('''
    import json, os, sys, time
    mode = open("mode.txt").read().strip() if os.path.exists("mode.txt") else "ok"
    env = {k: os.environ.get(k) for k in ("WEIMING_PROTOCOL", "WEIMING_STATE_DIR", "WEIMING_SINCE")}
    open(os.path.join(os.environ["WEIMING_STATE_DIR"], "env.json"), "w").write(json.dumps(env))
    print(json.dumps({"type": "usage", "id": "ext:1", "ts": time.time(), "tool": "crush", "model": "deepseek-v4.1-flash",
                      "input": 100, "output": 10, "prompt": "do not keep"}), flush=True)
    print(json.dumps({"type": "quota", "id": "crush.balance", "tool": "crush", "label": "余额", "kind": "balance",
                      "balance": {"amount": 23.5, "currency": "CNY"}, "readAt": time.time()}), flush=True)
    print("garbage", flush=True)
    print("log line", file=sys.stderr)
    if mode == "fail":
        sys.exit(3)
    if mode == "hang":
        sys.stdout.write('{"type":"usage","id":"half"')
        sys.stdout.flush()
        time.sleep(30)
''')


class External(unittest.TestCase):
    def setUp(self):
        self.ledger, self.engine = new_engine(include_builtins=False)
        self.addCleanup(self.ledger.close)
        self.dir = home() / "plugins" / "crush"
        self.dir.mkdir(parents=True)
        (self.dir / "main.py").write_text(PLUGIN, encoding="utf-8")
        manifest = {"protocol": 1, "id": "crush", "name": "crush", "version": "0.1.0",
                    "command": ["python", "main.py"], "interval": 60, "provides": ["usage", "quota"],
                    "tools": [{"id": "crush", "name": "crush", "short": "crush", "color": "#6C72D9"}]}
        (self.dir / "weiming-plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.plugin = next(p for p in self.engine.refresh_plugins() if p.id == "crush")

    def test_run_collects_lines_and_drops_extra_fields(self):
        self.assertTrue(self.engine.run_plugin(self.plugin))
        rec = self.ledger.db.execute("SELECT id, tool, model, input, output, plugin FROM records").fetchone()
        self.assertEqual(rec, ("ext:1", "crush", "deepseek-v4.1-flash", 100, 10, "crush"))
        self.assertNotIn("do not keep", json.dumps(self.ledger.db.execute("SELECT * FROM records").fetchall()))
        self.assertEqual([q[0] for q in self.ledger.quotas()], ["crush.balance"])
        run = self.ledger.plugin_runs()["crush"]
        self.assertTrue(run["ok"])
        self.assertIn("1 行无效", run["message"])
        env_seen = json.loads((home() / "state" / "crush" / "env.json").read_text())
        self.assertEqual(env_seen["WEIMING_PROTOCOL"], "1")
        since = time.time() - time.mktime(time.strptime(env_seen["WEIMING_SINCE"][:19], "%Y-%m-%dT%H:%M:%S"))
        self.assertAlmostEqual(since / 86400, 35, delta=0.1)  # 首次运行：35 天前
        self.assertEqual(self.engine.tools()["crush"]["color"], "#6C72D9")

    def test_second_run_moves_since_forward(self):
        self.engine.run_plugin(self.plugin)
        self.engine.run_plugin(self.plugin)
        env_seen = json.loads((home() / "state" / "crush" / "env.json").read_text())
        since = time.time() - time.mktime(time.strptime(env_seen["WEIMING_SINCE"][:19], "%Y-%m-%dT%H:%M:%S"))
        self.assertLess(since, 15 * 60)

    def test_nonzero_exit_fails_but_keeps_lines(self):
        (self.dir / "mode.txt").write_text("fail")
        self.assertFalse(self.engine.run_plugin(self.plugin))
        self.assertEqual(self.ledger.db.execute("SELECT count(*) FROM records").fetchone()[0], 1)
        self.assertIn("退出码 3", self.ledger.plugin_runs()["crush"]["message"])

    def test_timeout_keeps_complete_lines(self):
        (self.dir / "mode.txt").write_text("hang")
        old = plugins.TIMEOUT
        plugins.TIMEOUT = 3
        self.addCleanup(setattr, plugins, "TIMEOUT", old)
        started = time.time()
        self.assertFalse(self.engine.run_plugin(self.plugin))
        self.assertLess(time.time() - started, 20)
        self.assertEqual(self.ledger.db.execute("SELECT id FROM records").fetchall(), [("ext:1",)])
        self.assertIn("超时", self.ledger.plugin_runs()["crush"]["message"])

    def test_builtin_ids_cannot_be_taken(self):
        other = home() / "plugins" / "codex"
        other.mkdir()
        (other / "weiming-plugin.json").write_text(json.dumps({"protocol": 1, "id": "codex", "command": ["x"],
                                                               "provides": ["usage"]}))
        self.assertNotIn("codex", [p.id for p in self.engine.refresh_plugins() if p.kind == "external"])

    def test_command_cannot_escape_the_plugin_dir(self):
        self.plugin.command = ["../../evil.exe"]
        self.assertFalse(self.engine.run_plugin(self.plugin))
        self.assertIn("插件目录之外", self.ledger.plugin_runs()["crush"]["message"])


class Inbox(unittest.TestCase):
    def setUp(self):
        self.ledger, self.engine = new_engine(include_builtins=False)
        self.addCleanup(self.ledger.close)
        (home() / "inbox").mkdir(parents=True)
        self.path = home() / "inbox" / "mytool.jsonl"

    def line(self, rid, output=1):
        return json.dumps({"type": "usage", "id": rid, "ts": time.time(), "tool": "mytool", "model": "m", "output": output})

    def ids(self):
        return [r[0] for r in self.ledger.db.execute("SELECT id FROM records ORDER BY id")]

    def test_reads_only_new_complete_lines(self):
        with open(self.path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(self.line("a") + "\n" + self.line("b")[:20])
        self.assertEqual(self.engine.read_inbox(), 1)
        with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(self.line("b")[20:] + "\n")
        self.assertEqual(self.engine.read_inbox(), 1)
        self.assertEqual(self.engine.read_inbox(), 0)
        self.assertEqual(self.ids(), ["a", "b"])
        self.assertTrue(self.ledger.plugin_runs()["inbox"]["ok"])

    def test_truncated_file_is_read_from_the_start(self):
        self.path.write_text(self.line("a") + "\n" + self.line("b") + "\n", encoding="utf-8")
        self.engine.read_inbox()
        self.path.write_text(self.line("c") + "\n", encoding="utf-8")
        self.engine.read_inbox()
        self.assertEqual(self.ids(), ["a", "b", "c"])


class QuotaBuiltins(unittest.TestCase):
    def setUp(self):
        env.reset()

    def test_orca_lines(self):
        data = {"series": {"local|claude|default|session": {"points": [[1797487096, 6, 1797501600], [1797489563, 9, 1797501600]]},
                           "local|antigravity|default|3p-5h": {"points": [[1797348027, 0, None]]},
                           "local|unknown|default|x": {"points": [[1, 2, 3]]}}}
        lines = orca.lines_from(data)
        self.assertEqual(len(lines), 1)
        q = protocol.normalize(lines[0])[1]
        self.assertEqual((q["id"], q["usedPercent"], q["readAt"], q["windowSeconds"]), ("claude-code.5h", 9, 1797489563000, 18000))

    def test_herdr_usage_drops_account_and_error_text(self):
        data = {"codex": {"account_id": "secret-id", "plan": "pro", "error": None, "fetched_at": 1797500000,
                          "gauges": [{"key": "wk", "label": "wk", "pct": 5.0, "resets_at": 1797900000}]},
                "claude": {"account_id": "x", "error": "C:\\Users\\me failed", "fetched_at": 1, "gauges": [
                    {"key": "5h", "pct": 50, "resets_at": 9}]},
                "agy": {"fetched_at": 1797500000, "error": None, "plan": "Google AI Ultra", "gauges": [
                    {"key": "5h", "label": "Gemini 5h", "pct": 0.0, "resets_at": None},
                    {"key": "scoped:cgwk", "label": "C/G wk", "pct": 0.0, "resets_at": None}]}}
        lines = herdr_usage.lines_from(data)
        text = json.dumps(lines)
        self.assertNotIn("secret-id", text)
        self.assertNotIn("Users", text)
        self.assertEqual([x["id"] for x in lines], ["codex.week", "antigravity.5h"])  # 出错的整组不要；没用过的附加窗口不要
        self.assertEqual([x["plan"] for x in lines], ["Pro", "Ultra"])

    def test_newest_reading_wins_across_sources(self):
        from weiming_bridge import payload
        ledger, engine = new_engine(include_builtins=False)
        self.addCleanup(ledger.close)
        now = int(time.time())
        q = {"type": "quota", "id": "claude-code.5h", "tool": "claude-code", "label": "5 小时", "kind": "window"}
        engine.ingest([protocol.normalize({**q, "usedPercent": 10, "readAt": now - 600, "plan": "Max"})], "orca")
        engine.ingest([protocol.normalize({**q, "usedPercent": 20, "readAt": now - 60})], "herdr-usage")
        engine.ingest([protocol.normalize({**q, "id": "old.5h", "usedPercent": 1, "readAt": now - 30 * 86400})], "orca")
        p = payload.build(ledger, home())
        self.assertEqual([(x["id"], x["usedPercent"], x["source"], x.get("plan")) for x in p["quotas"]],
                         [("claude-code.5h", 20, "herdr-usage", "Max")])


if __name__ == "__main__":
    unittest.main()
