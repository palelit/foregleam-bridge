"""模型名归一和缩写（PROTOCOL.md 第三部分）。"""
import unittest

from tests import env  # noqa: F401
from weiming_bridge import models as M


def entry(raw, **override):
    mid = M.clean_id(raw)
    return {"id": mid, **M.describe(mid, override or None)}


class CleanId(unittest.TestCase):
    CASES = {
        "openrouter/qwen/qwen3-coder-480b-a35b-instruct:free": "qwen3-coder-480b-a35b-instruct",
        "qwen3-coder:30b-a3b-q4_K_M": "qwen3-coder-30b-a3b",
        "claude-opus-5-5-20261101": "claude-opus-5-5",
        "claude-opus-5-5": "claude-opus-5-5",
        "deepseek-v4.1-flash-abliterated": "deepseek-v4.1-flash-abliterated",
        "gpt-6.3-astra": "gpt-6.3-astra",
        "us.anthropic.claude-opus-4-5-20251101-v1:0": "claude-opus-4-5",
        "vertex_ai/claude-opus-4-5@20251101": "claude-opus-4-5",
        "claude-sonnet-4@2026-05-14": "claude-sonnet-4",
        "claude-opus-4-6[1m]": "claude-opus-4-6",
        "gemini-2.5-pro-preview-06-05": "gemini-2.5-pro",
        "gpt-4o-mini-2024-07-18": "gpt-4o-mini",
        "gpt-3.5-turbo-0125": "gpt-3.5-turbo",
        "kimi-k2-0905-preview": "kimi-k2",
        "qwen3-235b-a22b-instruct-2507": "qwen3-235b-a22b-instruct",
        "hf.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF:Q4_K_M": "qwen3-coder-30b-a3b-instruct",
        "llama3.1:8b": "llama3.1-8b",
        "qwen2.5-coder:latest": "qwen2.5-coder",
        "gemma3:27b-it-qat": "gemma3-27b-it",
        "deepseek-r1:14b-qwen-distill-q8_0": "deepseek-r1-14b-qwen-distill",
        "mistral-7b-instruct-v0.3.Q4_K_M-gguf": "mistral-7b-instruct-v0.3",
        "gpt-5-chat-latest": "gpt-5-chat",
        "o4-mini": "o4-mini",
        "o3": "o3",
        "gpt-oss:120b": "gpt-oss-120b",
        "deepseek-chat": "deepseek-chat",
        "MiniMax-M2": "minimax-m2",
        "GLM-4.6": "glm-4.6",
    }

    def test_cases(self):
        for raw, want in self.CASES.items():
            with self.subTest(raw=raw):
                self.assertEqual(M.clean_id(raw), want)

    def test_single_token_survives(self):
        self.assertEqual(M.clean_id("latest"), "latest")
        self.assertEqual(M.clean_id(""), "")


class Names(unittest.TestCase):
    CASES = {  # 原名: (name, short, tiny)
        "openrouter/qwen/qwen3-coder-480b-a35b-instruct:free": ("Qwen3 Coder 480B", "Qwen3 Coder", "Q3C"),
        "qwen3-coder:30b-a3b-q4_K_M": ("Qwen3 Coder 30B", "Qwen3 Coder", "Q3C"),
        "claude-opus-5-5-20261101": ("Opus 5.5", "Opus 5.5", "O5.5"),
        "deepseek-v4.1-flash-abliterated": ("DeepSeek V4.1 Flash Abliterated", "DS4.1 Flash", "DS4.1F"),
        "gpt-6.3-astra": ("GPT-6.3 Astra", "GPT6.3 Astra", "G6.3A"),
        "gpt-6.2-astra": ("GPT-6.2 Astra", "GPT6.2 Astra", "G6.2A"),
        "gpt-6.2-sol": ("GPT-6.2 Sol", "GPT-6.2 Sol", "G6.2S"),
        "claude-sonnet-5-5": ("Sonnet 5.5", "Sonnet 5.5", "S5.5"),
        "claude-fable-5-2": ("Fable 5.2", "Fable 5.2", "F5.2"),
        "claude-haiku-4-5-20251001": ("Haiku 4.5", "Haiku 4.5", "H4.5"),
        "claude-3-5-sonnet-20241022": ("Sonnet 3.5", "Sonnet 3.5", "S3.5"),
        "gemini-3.8-flash": ("Gemini 3.8 Flash", "Gem3.8 Flash", "Gm3.8F"),
        "gemini-4-neon": ("Gemini 4 Neon", "Gem4 Neon", "Gm4N"),
        "kimi-k2-0905-preview": ("Kimi K2", "Kimi K2", "K2"),
        "glm-4.6": ("GLM-4.6", "GLM-4.6", "GLM4.6"),
        "minimax-m2": ("MiniMax M2", "MiniMax M2", "MM2"),
        "deepseek-r1:14b": ("DeepSeek R1 14B", "DeepSeek R1", "DSR1"),
        "llama3.1:8b": ("Llama 3.1 8B", "Llama 3.1", "L3.1"),
        "gpt-oss:120b": ("GPT-OSS 120B", "GPT-OSS 120B", "GO120"),
        "o4-mini": ("o4 Mini", "o4 Mini", "o4M"),
        "mixtral-8x7b-instruct": ("Mixtral 8x7B", "Mixtral", "Mx"),
        "qwen3.7-plus": ("Qwen3.7 Plus", "Qwen3.7 Plus", "Q3.7P"),
        "deepseek-flash": ("DeepSeek Flash", "DS Flash", "DSF"),
    }

    def test_cases(self):
        for raw, want in self.CASES.items():
            with self.subTest(raw=raw):
                n = M.names(M.clean_id(raw))
                self.assertEqual((n["name"], n["short"], n["tiny"]), want)

    def test_length_limits_hold_for_odd_names(self):
        odd = ["x" * 80, "some-vendor-ultra-mega-model-v12.5-preview-2026-01-01", "a", "123", "q4_k_m", "---",
               "accounts/fireworks/models/llama-v3p1-405b-instruct", "a-b-c-d-e-f-g-h-i-j-k-l",
               "codestral-2501", "ernie-4.5-turbo-128k", "doubao-seed-1.6-thinking", "hunyuan-t1-latest"]
        for raw in odd:
            with self.subTest(raw=raw):
                n = M.names(M.clean_id(raw) or raw)
                self.assertLessEqual(len(n["short"]), M.SHORT_MAX)
                self.assertLessEqual(len(n["tiny"]), M.TINY_MAX)
                self.assertTrue(n["name"] and n["short"] and n["tiny"])

    def test_provider_inference(self):
        cases = {"claude-opus-5-5": "anthropic", "gpt-6.2-sol": "openai", "o3": "openai", "gemini-4-neon": "google",
                 "deepseek-v4.1-flash": "deepseek", "qwen3-coder:30b": "qwen", "kimi-k2": "moonshot",
                 "glm-4.6": "zhipu", "openrouter/z-ai/some-new-model": "zhipu", "mystery-1": None}
        for raw, want in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(M.infer_provider(raw), want)


class Dedupe(unittest.TestCase):
    def run_dedupe(self, raws, **overrides):
        entries = [entry(r, **overrides.get(r, {})) for r in raws]
        M.dedupe(entries)
        return {e["id"]: (e["short"], e["tiny"]) for e in entries}

    def assert_unique(self, result):
        shorts = [s.lower() for s, _ in result.values()]
        tinies = [t.lower() for _, t in result.values()]
        self.assertEqual(len(shorts), len(set(shorts)), result)
        self.assertEqual(len(tinies), len(set(tinies)), result)
        for s, t in result.values():
            self.assertLessEqual(len(s), M.SHORT_MAX)
            self.assertLessEqual(len(t), M.TINY_MAX)

    def test_sizes_come_back_when_names_clash(self):
        r = self.run_dedupe(["qwen3-coder:30b-a3b-q4_K_M", "openrouter/qwen/qwen3-coder-480b-a35b-instruct:free"])
        self.assert_unique(r)
        self.assertEqual(r["qwen3-coder-30b-a3b"], ("Qwen3C 30B", "Q3C30"))
        self.assertEqual(r["qwen3-coder-480b-a35b-instruct"], ("Qwen3C 480B", "Q3C480"))

    def test_plain_model_keeps_its_name_and_variant_moves(self):
        r = self.run_dedupe(["deepseek-v4.1-flash", "deepseek-v4.1-flash-abliterated"])
        self.assert_unique(r)
        self.assertEqual(r["deepseek-v4.1-flash"], ("DS4.1 Flash", "DS4.1F"))
        self.assertIn("Abl", r["deepseek-v4.1-flash-abliterated"][0])

    def test_codex_family(self):
        self.assert_unique(self.run_dedupe(["gpt-5.1-codex", "gpt-5.1-codex-max", "gpt-5.1-codex-mini", "gpt-5.1"]))

    def test_real_models_from_this_machine(self):
        raws = ["gpt-6.2-sol", "claude-opus-5-5", "gpt-6.2-astra", "gemini-4-neon", "claude-sonnet-5-5", "gpt-6.3-astra",
                "claude-fable-5-2", "gemini-4-carbon", "claude-opus-4-8", "claude-haiku-5-5", "gpt-6-astra",
                "deepseek-v4.1-flash-abliterated", "gemini-4-hydrogen", "gemini-3.8-flash", "gpt-5.5", "gpt-5.6-sol"]
        self.assert_unique(self.run_dedupe(raws))

    def test_identical_names_get_numbers(self):
        r = self.run_dedupe(["foo-bar", "foo_bar:q8_0-extra", "foo-bar-extra"])
        self.assert_unique(r)

    def test_plugin_names_win_and_are_not_renamed(self):
        e = entry("qwen3-coder:30b-a3b-q4_K_M", name="Qwen3 Coder 30B", short="Qwen3 Coder", tiny="Q3C")
        self.assertFalse(e["autoShort"])
        other = entry("openrouter/qwen/qwen3-coder-480b-a35b-instruct:free")
        entries = [e, other]
        M.dedupe(entries)
        self.assertEqual((e["short"], e["tiny"]), ("Qwen3 Coder", "Q3C"))
        self.assertNotEqual(other["short"], "Qwen3 Coder")
        self.assertNotEqual(other["tiny"], "Q3C")

    def test_overlong_plugin_names_are_ignored(self):
        e = entry("gpt-6.2-sol", short="A name that is far too long", tiny="TOOLONG")
        self.assertEqual((e["short"], e["tiny"]), ("GPT-6.2 Sol", "G6.2S"))


if __name__ == "__main__":
    unittest.main()
