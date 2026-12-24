"""价格：估价规则（移植自 herdr-quota）、价格优先级、人民币表、旧记录推算。"""
import datetime as dt
import json
import time
import unittest

from tests import env  # noqa: F401
from tests.helpers import home, new_engine
from weiming_bridge import payload, pricing, protocol


def rec(**over):
    base = {"input": 1000, "output": 1000, "cache_read": 0, "cache_write": 0, "cw1h": 0, "tier": None, "speed": None,
            "ts": None}
    return {**base, **over}


def usd(model):
    return pricing.BUILTIN_USD[model]


class Rules(unittest.TestCase):
    def test_claude_rates(self):
        self.assertAlmostEqual(pricing.cost_of(rec(), usd("claude-opus-5-5")), 1000 * 4e-06 + 1000 * 2e-05)

    def test_fast_is_dearer(self):
        price = usd("claude-opus-5-5")
        self.assertAlmostEqual(pricing.cost_of(rec(speed="fast"), price), 2 * pricing.cost_of(rec(), price))

    def test_one_hour_cache_write_is_twice_input(self):
        cost = pricing.cost_of(rec(input=0, output=0, cache_write=1000, cw1h=1000), usd("claude-opus-5-5"))
        self.assertAlmostEqual(cost, 1000 * 4e-06 * 2)

    def test_unknown_service_tier_is_unpriced(self):
        self.assertIsNone(pricing.cost_of(rec(tier="unknown"), usd("gpt-6.2-sol")))

    def test_long_context_tier(self):
        price = usd("claude-haiku-5-5")
        self.assertAlmostEqual(pricing.cost_of(rec(), price), 1000 * 1e-07 + 1000 * 5e-07)
        self.assertAlmostEqual(pricing.cost_of(rec(input=100_001, output=0), price), 100_001 * 5e-07)

    def test_missing_cache_price_falls_back_to_input(self):
        price = pricing.BUILTIN_CNY["qwen3.8-max"]
        self.assertAlmostEqual(pricing.cost_of(rec(input=0, output=0, cache_read=1_000_000), price), 12)


class Cny(unittest.TestCase):
    def test_tiers_follow_request_context(self):
        price = pricing.BUILTIN_CNY["qwen3.7-flash"]
        self.assertEqual(price["currency"], "CNY")
        self.assertAlmostEqual(pricing.cost_of(rec(input=10_000, output=1_000_000), price), 0.002 + 0.8)
        self.assertAlmostEqual(pricing.cost_of(rec(input=100_000, output=0), price), 0.06)

    def test_deepseek_off_peak_is_half(self):
        price = pricing.BUILTIN_CNY["deepseek-flash"]
        cst = dt.timezone(dt.timedelta(hours=8))
        peak = int(dt.datetime(2026, 12, 16, 10, 0, tzinfo=cst).timestamp() * 1000)      # 周三 10:00
        lunch = int(dt.datetime(2026, 12, 16, 12, 30, tzinfo=cst).timestamp() * 1000)    # 周三 12:30
        weekend = int(dt.datetime(2026, 12, 19, 10, 0, tzinfo=cst).timestamp() * 1000)   # 周六
        r = dict(input=1_000_000, output=1_000_000)
        self.assertAlmostEqual(pricing.cost_of(rec(ts=peak, **r), price), 2 + 8)
        self.assertAlmostEqual(pricing.cost_of(rec(ts=lunch, **r), price), 5)
        self.assertAlmostEqual(pricing.cost_of(rec(ts=weekend, **r), price), 5)

    def test_aliases_and_every_entry_has_a_source(self):
        self.assertIs(pricing.BUILTIN_CNY["deepseek-v4-flash"], pricing.BUILTIN_CNY["deepseek-flash"])
        for model, entry in pricing.CNY["models"].items():
            self.assertIn(entry["source"], pricing.CNY["sources"], model)
            self.assertTrue(pricing.CNY["sources"][entry["source"]]["url"].startswith("https://"))


class Priority(unittest.TestCase):
    def line(self, cur, inp):
        return pricing.price_from_line({"currency": cur, "perMTok": {"input": inp, "output": inp}}, "x")

    def test_user_over_plugin_over_cny_over_usd(self):
        both = {"deepseek-flash": self.line("USD", 99)}
        book = pricing.PriceBook(user={"deepseek-flash": self.line("CNY", 1)}, plugin={"deepseek-flash": self.line("CNY", 2)},
                                 cny={"deepseek-flash": self.line("CNY", 3)}, usd=both)
        self.assertEqual(book.lookup("deepseek-flash", "deepseek-flash")["base"]["input"], 1e-6)
        book = pricing.PriceBook(plugin={"deepseek-flash": self.line("CNY", 2)}, cny={"deepseek-flash": self.line("CNY", 3)},
                                 usd=both)
        self.assertEqual(book.lookup("deepseek-flash", "deepseek-flash")["base"]["input"], 2e-6)
        book = pricing.PriceBook(cny={"deepseek-flash": self.line("CNY", 3)}, usd=both)
        self.assertEqual(book.lookup("deepseek-flash", "deepseek-flash")["currency"], "CNY")

    def test_lookup_by_raw_then_clean_id_then_tier_prefix(self):
        book = pricing.PriceBook()
        self.assertEqual(book.lookup("claude-opus-5-5-20261101", "claude-opus-5-5")["source"], "builtin-litellm")
        self.assertIsNotNone(book.lookup("gemini-4-neon-r", "gemini-4-neon-r"))
        self.assertIsNone(book.lookup("gpt-9-mystery", "gpt-9-mystery"))  # 没有价格：未定价，不当免费

    def test_gpt_6_3_astra_and_gemini_helium(self):
        """官方价格页 2026-12-24。"""
        m = 1_000_000
        astra = usd("gpt-6.3-astra")
        self.assertAlmostEqual(pricing.cost_of(rec(input=200_000, output=m), astra), 1.6 + 40)
        self.assertAlmostEqual(pricing.cost_of(rec(input=300_000, output=m), astra), 4.8 + 60)  # 超过 27.2 万按长上下文
        self.assertAlmostEqual(pricing.cost_of(rec(input=0, output=0, cache_read=m), usd("gemini-helium")), 0.075)
        book = pricing.PriceBook()
        for name in ("gemini-helium", "gemini-4-helium", "gemini-helium-tiered-high"):
            self.assertAlmostEqual(pricing.cost_of(rec(input=m, output=m), book.lookup(name, name)), 9)

    def test_user_price_file(self):
        h = home()
        h.mkdir(parents=True, exist_ok=True)
        (h / "prices.json").write_text(json.dumps({"models": {"My-Model": {"currency": "cny", "perMTok": {"input": 4}}}}))
        table = pricing.load_user_prices(h / "prices.json")
        self.assertEqual(table["my-model"]["currency"], "CNY")
        self.assertAlmostEqual(table["my-model"]["base"]["output"], 4e-6)


class InPayload(unittest.TestCase):
    """价格优先级和推算在载荷汇总里的表现。"""

    def setUp(self):
        self.ledger, self.engine = new_engine(include_builtins=False)
        self.addCleanup(self.ledger.close)
        self.now = int(time.time() * 1000)

    def add(self, rid, model, plugin="p", tool="codex", **fields):
        line = {"type": "usage", "id": rid, "ts": self.now, "tool": tool, "model": model, **fields}
        self.engine.ingest([protocol.normalize(line, internal=True)], plugin)

    def today_rows(self):
        p = payload.build(self.ledger, home(), now=self.now)
        models = [m["id"] for m in p["models"]]
        return {(models[r["m"]], r["cur"]): r for r in p["usage"]["days"][-1]["rows"]}, p

    def test_reported_cost_beats_price_table(self):
        self.add("a", "claude-opus-5-5", input=1000, output=1000, cost=0.5, currency="CNY")
        rows, _ = self.today_rows()
        self.assertEqual(rows[("claude-opus-5-5", "CNY")]["cost"], 0.5)

    def test_plugin_price_line_beats_builtin(self):
        self.engine.ingest([protocol.normalize({"type": "price", "model": "gpt-6.2-sol", "currency": "CNY",
                                                "perMTok": {"input": 1, "output": 2}})], "p")
        self.add("a", "gpt-6.2-sol", input=1_000_000, output=1_000_000)
        rows, p = self.today_rows()
        self.assertEqual(rows[("gpt-6.2-sol", "CNY")]["cost"], 3)

    def test_unpriced_is_null_not_zero(self):
        self.add("a", "gpt-9-mystery", input=10, output=5)
        rows, p = self.today_rows()
        row = rows[("gpt-9-mystery", None)]
        self.assertIsNone(row["cost"])
        self.assertFalse(p["models"][row["m"]]["priced"])

    def test_local_model_is_free(self):
        self.add("a", "qwen3-coder:30b-a3b-q4_K_M", input=10, output=5, local=True)
        rows, p = self.today_rows()
        self.assertEqual(rows[("qwen3-coder-30b-a3b", "USD")]["cost"], 0)
        self.assertTrue(p["models"][0]["local"])

    def test_total_only_uses_the_models_average_rate(self):
        self.add("exact", "gpt-6.2-astra", input=1000, output=0)
        self.add("old", "gpt-6.2-astra", total=5000)
        rows, _ = self.today_rows()
        row = rows[("gpt-6.2-astra", "USD")]
        exact = 1000 * 8e-06
        self.assertEqual(row["n"], 5000)
        self.assertAlmostEqual(row["est"], round(5000 * exact / 1000, 4))
        self.assertAlmostEqual(row["cost"], round(exact + 5000 * exact / 1000, 4))

    def test_total_only_without_exact_rows_uses_the_tool_mix(self):
        self.add("exact", "gpt-6.2-astra", input=1000, output=1)
        self.add("old", "gpt-6.2-sol", total=1001)
        rows, _ = self.today_rows()
        self.assertAlmostEqual(rows[("gpt-6.2-sol", "USD")]["est"], round(1000 * 2e-06 + 1 * 1e-05, 4))

    def test_total_only_unknown_model_stays_unpriced(self):
        self.add("old", "gpt-9-mystery", total=100)
        rows, _ = self.today_rows()
        self.assertIsNone(rows[("gpt-9-mystery", None)]["cost"])
        self.assertEqual(rows[("gpt-9-mystery", None)]["n"], 100)

    def test_imported_prior_cost_is_used_and_marked(self):
        self.add("old", "gpt-6.2-astra", plugin="herdr-history", total=5000, priorCost=0.25, priorEstimated=True)
        self.add("old2", "gpt-6-astra", plugin="herdr-history", total=5000, priorCost=0.5, priorEstimated=False)
        rows, _ = self.today_rows()
        self.assertEqual((rows[("gpt-6.2-astra", "USD")]["cost"], rows[("gpt-6.2-astra", "USD")]["est"]), (0.25, 0.25))
        self.assertEqual((rows[("gpt-6-astra", "USD")]["cost"], rows[("gpt-6-astra", "USD")]["est"]), (0.5, 0))

    def test_price_added_later_reprices(self):
        self.add("a", "brand-new-model", input=1_000_000, output=0)
        rows, _ = self.today_rows()
        self.assertIsNone(rows[("brand-new-model", None)]["cost"])
        h = home()
        (h / "prices.json").write_text(json.dumps([{"model": "brand-new-model", "currency": "USD", "perMTok": {"input": 3}}]))
        rows, _ = self.today_rows()
        self.assertEqual(rows[("brand-new-model", "USD")]["cost"], 3)


if __name__ == "__main__":
    unittest.main()
