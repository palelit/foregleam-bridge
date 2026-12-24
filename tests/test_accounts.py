"""同一工具多个账号的额度：编号、改名、隐私、Orca 的账号位、命令行，以及 examples/ 里的示例插件。"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

from tests import env
from tests.helpers import home, new_engine
from weiming_bridge import accounts, legacy_v1, payload, protocol
from weiming_bridge.builtin import agy_plan, orca
from weiming_bridge.ledger import Ledger
from weiming_bridge.plugins import BuiltinContext

ROOT = Path(env.TOOLS)


class Base(unittest.TestCase):
    def setUp(self):
        self.ledger, self.engine = new_engine(include_builtins=False)
        self.addCleanup(self.ledger.close)
        self.now = int(time.time())

    def send(self, account=None, used=10, qid="claude-code.5h", tool="claude-code", label="5 小时", plugin="test", **extra):
        line = {"type": "quota", "id": qid, "tool": tool, "label": label, "kind": "window", "usedPercent": used,
                "readAt": self.now, **extra}
        if account is not None:
            line["account"] = account
        item = protocol.normalize(line)
        self.engine.ingest([item], plugin)
        return item

    def quotas(self):
        return payload.build(self.ledger, home(), self.engine.tools())["quotas"]

    def shown(self):
        return [(q["id"], q["label"], q["usedPercent"]) for q in self.quotas()]


class Accounts(Base):
    def test_two_accounts_stay_apart(self):
        self.send(used=10)
        self.send("work-id", used=80)
        self.send("third", used=5, accountName="个人")
        self.send("work-id", used=81)
        self.assertEqual(self.shown(), [("claude-code.5h", "5 小时", 10),
                                        ("claude-code.2.5h", "Claude 账号2 5 小时", 81),
                                        ("claude-code.3.5h", "Claude 个人 5 小时", 5)])
        self.assertEqual([q.get("account") for q in self.quotas()], [None, {"n": 2}, {"n": 3, "name": "个人"}])

    def test_single_account_output_is_unchanged(self):
        self.send("default", label="5 小时")
        q = self.quotas()[0]
        self.assertEqual((q["id"], q["label"]), ("claude-code.5h", "5 小时"))
        self.assertNotIn("account", q)

    def test_numbers_are_per_tool_and_survive_restart(self):
        self.send("a")
        self.send("a", qid="codex.week", tool="codex", label="本周")
        self.send("b")
        self.ledger.close()
        self.ledger = Ledger(home() / "ledger.sqlite")
        self.addCleanup(self.ledger.close)
        self.engine.ledger = self.ledger
        self.send("b", used=33)
        self.assertEqual([x[0] for x in self.shown()], ["claude-code.2.5h", "claude-code.3.5h", "codex.2.week"])

    def test_two_sources_of_one_account_merge(self):
        self.send("x", used=10, plugin="one", plan="Max", readAt=self.now - 60)
        self.send("x", used=20, plugin="two")
        self.assertEqual([(q["usedPercent"], q["plan"]) for q in self.quotas()], [(20, "Max")])

    def test_emails_are_neither_stored_nor_sent(self):
        item = self.send("me@example.com", accountName="me@example.com")
        self.assertNotIn("accountName", item[1])
        dump = "\n".join(self.ledger.db.iterdump())
        self.assertNotIn("example.com", dump + json.dumps(self.quotas()))
        self.assertEqual(self.shown()[0][1], "Claude 账号2 5 小时")

    def test_rename_and_forget(self):
        self.send()
        self.send("w", accountName="公司")
        self.assertEqual(accounts.rename(self.ledger, "claude-code", 2, "a@b.c")["error"], "bad-name")
        self.assertEqual(accounts.rename(self.ledger, "claude-code", 9, "x")["error"], "not-found")
        self.assertTrue(accounts.rename(self.ledger, "claude-code", 2, "工作")["ok"])
        self.assertTrue(accounts.rename(self.ledger, "claude-code", 1, "个人")["ok"])
        self.send("w", accountName="公司")  # 插件再给名字也不会盖掉用户起的
        self.assertEqual([x[1] for x in self.shown()], ["Claude 个人 5 小时", "Claude 工作 5 小时"])
        accounts.rename(self.ledger, "claude-code", 2, "")
        accounts.rename(self.ledger, "claude-code", 1, "")
        self.assertEqual([x[1] for x in self.shown()], ["5 小时", "Claude 公司 5 小时"])
        self.assertTrue(accounts.forget(self.ledger, "claude-code", 2)["ok"])
        self.assertEqual([x[0] for x in self.shown()], ["claude-code.5h"])
        self.assertEqual([a["account"] for a in accounts.listing(self.ledger)], [1])

    def test_labels(self):
        for base, name, want in (("5 小时", "工作", "Claude 工作 5 小时"), ("Fable 本周", "工作", "Fable 工作 本周"),
                                 ("week", "Work", "Claude Work week"), ("Gemini 5h", "Work", "Gemini Work 5h"),
                                 ("5 小时", "公司2", "Claude 公司2 5 小时"), ("余额", "工作", "Claude 工作 余额"),
                                 ("Weekend pass", "工作", "Weekend pass 工作"), ("5 小时", None, "Claude 账号2 5 小时")):
            with self.subTest(base=base):
                self.assertEqual(accounts.label(base, "Claude", 2, name), want)

    def test_runaway_accounts_are_capped(self):
        for i in range(40):
            self.send(f"random-{i}")
        self.assertEqual(len(self.quotas()), accounts.MAX_PER_TOOL)

    def test_parallel_first_sight_gives_distinct_numbers(self):
        other = Ledger(home() / "ledger.sqlite")  # 相当于命令行进程同时在写
        self.addCleanup(other.close)
        got = {}

        def work(ledger, key):
            got.setdefault(key, set()).add(ledger.place_account("codex", key, None, 20))
        threads = [threading.Thread(target=work, args=(db, f"k{i}")) for i in range(8) for db in (self.ledger, other)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertTrue(all(len(v) == 1 for v in got.values()), got)
        self.assertEqual(sorted(n for v in got.values() for n in v), list(range(2, 10)))

    def test_gemini_plan_is_only_lent_to_the_main_account(self):
        self.send(qid="antigravity.5h", tool="antigravity")
        self.send("other", qid="antigravity.5h", tool="antigravity", plan="Pro")
        env_bin = os.environ["WEIMING_AGY_BIN"]
        Path(env_bin).write_text("")
        self.addCleanup(os.remove, env_bin)
        agy_plan.run(BuiltinContext(self.engine, "agy-plan"), ask=lambda cmd: "Google AI Ultra")
        self.assertEqual([q.get("plan") for q in self.quotas()], ["Ultra", "Pro"])


class Orca(Base):
    def series(self, *rows):
        return {"series": {f"local|{agent}|{acct}|session": {"points": [[at, used, self.now + 3600]]}
                           for agent, acct, at, used in rows}}

    def run_orca(self, data):
        path = Path(os.environ["WEIMING_ORCA_FILE"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        orca.run(BuiltinContext(self.engine, "orca"))

    def test_accounts_in_the_series_key(self):
        self.run_orca(self.series(("claude", "uuid-b", self.now - 5, 70), ("claude", "default", self.now - 900, 10)))
        self.assertEqual([(x[0], x[2]) for x in self.shown()], [("claude-code.5h", 10), ("claude-code.2.5h", 70)])

    def test_without_default_the_first_one_stays_main(self):
        self.run_orca(self.series(("codex", "uuid-a", self.now - 5, 40)))
        self.assertEqual([x[0] for x in self.shown()], ["codex.5h"])  # 只有一个账号：和以前一样
        self.run_orca(self.series(("codex", "uuid-a", self.now - 4, 41), ("codex", "uuid-b", self.now, 9)))
        self.assertEqual([(x[0], x[2]) for x in self.shown()], [("codex.5h", 41), ("codex.2.5h", 9)])

    def test_v1_has_one_row_per_window(self):
        self.run_orca(self.series(("claude", "uuid-b", self.now, 70), ("claude", "default", self.now, 10)))
        self.assertEqual([(i["id"], i["usedPercent"]) for i in legacy_v1.read_quota()["items"]], [("claude.session", 10.0)])


class CommandAndExample(Base):
    def cli(self, *args):
        done = subprocess.run([sys.executable, "-I", str(ROOT / "quota_bridge.py"), *args, "--json"],
                              stdout=subprocess.PIPE, timeout=60)
        return done.returncode, json.loads(done.stdout.decode("utf-8"))

    def test_example_plugin_and_the_accounts_command(self):
        shutil.copytree(ROOT / "examples" / "my-tool", home() / "plugins" / "my-tool")
        plugin = next(p for p in self.engine.refresh_plugins() if p.id == "my-tool")
        self.assertTrue(self.engine.run_plugin(plugin), self.ledger.plugin_runs())
        self.assertNotIn("无效", self.ledger.plugin_runs()["my-tool"]["message"])
        p = payload.build(self.ledger, home(), self.engine.tools())
        self.assertEqual([q["label"] for q in p["quotas"]], ["week", "My Tool Work week"])
        self.assertEqual([t["short"] for t in p["tools"]], ["My Tool"])
        self.assertEqual(len(self.ledger.all_records()), 1)

        code, out = self.cli("accounts")
        self.assertEqual((code, [(a["tool"], a["account"], a["shownName"]) for a in out["accounts"]]),
                         (0, [("my-tool", 1, "主账号"), ("my-tool", 2, "Work")]))
        self.assertEqual(self.cli("accounts", "--tool", "my-tool", "--account", "2", "--name", "公司")[0], 0)
        self.assertEqual(self.cli("accounts", "--tool", "my-tool", "--account", "7", "--name", "x")[0], 1)
        self.assertEqual(self.cli("status")[1]["accounts"][1]["name"], "公司")


if __name__ == "__main__":
    unittest.main()
