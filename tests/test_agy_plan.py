"""Gemini 套餐：用假的 agy 走完整流程（看不见的终端、状态栏脚本、收尾），以及什么时候该问、结果怎么合并。"""
import json
import os
import sys
import tempfile
import time
import unittest

from tests import env
from tests.helpers import home, new_engine
from weiming_bridge import payload, plugins, protocol
from weiming_bridge.builtin import agy_plan
from weiming_bridge.builtin.common import plan_name

# 假 agy：要求真的有终端，按 --settings 里的状态栏命令把 JSON 交过去，然后像交互会话一样一直开着
FAKE = r'''
import json, os, subprocess, sys, time
here = os.path.dirname(os.path.abspath(__file__))
mode = open(os.path.join(here, "mode")).read()
a = sys.argv
settings = json.loads(a[a.index("--settings") + 1])
info = {"tty": sys.stdin.isatty(), "pid": os.getpid(), "host": [k for k in os.environ if k.startswith(("ORCA_", "HERDR_", "PASEO_"))],
        "work": os.path.dirname(a[a.index("--log-file") + 1])}
json.dump(info, open(os.path.join(here, "info.json"), "w"))
if mode == "old":
    sys.exit(2)
doc = {"email": "me@example.com", "cwd": "/secret", "plan_tier": "" if mode == "none" else "Google AI Ultra"}
print("screen " * 20000)
subprocess.run(settings["statusLine"]["command"], shell=True, input=json.dumps(doc).encode())
time.sleep(60)
'''


def alive(pid):
    if sys.platform == "win32":
        import subprocess
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class Probe(unittest.TestCase):
    def fake(self, mode):
        tmp = tempfile.TemporaryDirectory(prefix="fake agy ")  # 路径里带空格
        self.addCleanup(tmp.cleanup)
        for name, text in (("agy.py", FAKE), ("mode", mode)):
            with open(os.path.join(tmp.name, name), "w", encoding="utf-8") as fh:
                fh.write(text)
        return tmp.name, [sys.executable, os.path.join(tmp.name, "agy.py")]

    def info(self, folder):
        with open(os.path.join(folder, "info.json")) as fh:
            return json.load(fh)

    def test_reads_plan_and_cleans_up(self):
        folder, agy = self.fake("ok")
        os.environ["ORCA_TEST_PANE"] = os.environ["HERDR_TEST_PANE"] = "1"
        self.addCleanup(os.environ.pop, "ORCA_TEST_PANE")
        self.addCleanup(os.environ.pop, "HERDR_TEST_PANE")
        self.assertEqual(agy_plan.ask(agy), "Google AI Ultra")
        info = self.info(folder)
        self.assertTrue(info["tty"])
        self.assertEqual(info["host"], [])            # 外壳的面板变量不带进去
        self.assertFalse(alive(info["pid"]))          # 临时会话关掉了
        self.assertFalse(os.path.exists(info["work"]))

    def test_old_agy_without_the_option_gives_up_quickly(self):
        folder, agy = self.fake("old")
        start = time.time()
        self.assertEqual(agy_plan.ask(agy), "")
        self.assertLess(time.time() - start, 10)

    def test_account_without_plan_times_out_and_is_closed(self):
        from weiming_bridge.builtin import agy_plan_probe
        folder, agy = self.fake("none")
        self.assertEqual(agy_plan_probe.probe(agy, deadline=4), "")
        self.assertFalse(alive(self.info(folder)["pid"]))


class Merge(unittest.TestCase):
    def setUp(self):
        env.reset()
        self.ledger, self.engine = new_engine(include_builtins=False)
        self.addCleanup(self.ledger.close)
        self.asked = []
        os.environ["WEIMING_AGY_BIN"] = sys.executable  # 只要是存在的文件；下面的 ask 都是假的
        self.addCleanup(os.environ.__setitem__, "WEIMING_AGY_BIN", env.PATHS["WEIMING_AGY_BIN"])

    def quota(self, plugin="orca", age=60, qid="antigravity.5h", tool="antigravity", **extra):
        line = {"type": "quota", "id": qid, "tool": tool, "label": "5 小时", "kind": "window", "usedPercent": 20,
                "resetAt": int(time.time()) + 3600, "windowSeconds": 18000, "readAt": int(time.time()) - age, **extra}
        self.engine.ingest([protocol.normalize(line)], plugin)

    def run_plan(self, answer="Google AI Ultra", later=0):
        ctx = plugins.BuiltinContext(self.engine, agy_plan.ID)
        ctx.now_ms += later
        agy_plan.run(ctx, ask=lambda agy: self.asked.append(agy) or answer)

    def quotas(self):
        return {q["id"]: q for q in payload.build(self.ledger, home())["quotas"]}

    def test_plan_is_added_to_quotas_from_any_source(self):
        self.quota()
        self.quota(qid="codex.week", tool="codex")
        self.run_plan()
        q = self.quotas()
        self.assertEqual((q["antigravity.5h"]["plan"], q["antigravity.5h"]["usedPercent"]), ("Ultra", 20))
        self.assertNotIn("plan", q["codex.week"])
        self.quota(age=1, usedPercent=33)                       # 新读数没有套餐：借已知的
        q = self.quotas()["antigravity.5h"]
        self.assertEqual((q["plan"], q["usedPercent"], q["source"]), ("Ultra", 33, "orca"))

    def test_asks_once_a_day_and_keeps_known_plan_on_failure(self):
        self.quota()
        self.run_plan()
        self.run_plan(later=600_000)
        self.assertEqual(len(self.asked), 1)
        day = 86_400_000
        self.run_plan("", later=day + 1000)
        self.run_plan("", later=day + 600_000)                  # 刚失败过：不马上重试
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(self.quotas()["antigravity.5h"]["plan"], "Ultra")
        self.quota(age=1)
        self.run_plan("Google AI Pro", later=day + 7 * 3600_000)
        self.assertEqual(len(self.asked), 3)
        self.assertEqual(self.quotas()["antigravity.5h"]["plan"], "Pro")

    def test_never_starts_agy_when_not_needed(self):
        self.run_plan()                                         # 没有 Gemini 额度
        self.quota(qid="codex.week", tool="codex")
        self.run_plan()
        self.quota(plugin="herdr-usage", plan="Pro")            # 别的来源已经给了套餐
        self.quota(age=1)
        self.run_plan()
        self.assertEqual(self.asked, [])
        self.assertEqual(self.quotas()["antigravity.5h"]["plan"], "Pro")

    def test_available_only_with_agy(self):
        self.assertTrue(agy_plan.available())
        os.environ["WEIMING_AGY_BIN"] = env.PATHS["WEIMING_AGY_BIN"]
        self.assertFalse(agy_plan.available())

    def test_plan_name(self):
        self.assertEqual([plan_name(x) for x in ("Google AI Ultra", "Google AI Pro", "pro", "Free")], ["Ultra", "Pro", "Pro", "Free"])


if __name__ == "__main__":
    unittest.main()
