import { defineTranslations, useRpc, useTranslation } from "@getpaseo/plugin/client";
import { useQuery } from "@tanstack/react-query";
import { stateRpc, type BridgeState } from "../shared/contracts";
import { pick, resolveLang, type Lang } from "../shared/lang";

export const STATE_KEY = ["weiming", "state"] as const;

/**
 * 固定的标题（屏幕名、侧边栏、设置页、命令中心条目）用 Paseo 官方翻译，跟随 Paseo 的界面语言。
 * zh 和 zh-CN 都给：Paseo 先找完整标记再找基础标记。
 */
const zh = {
  screen: "微明额度桥",
  sidebar: "微明",
  settings: "微明",
  command: "微明：额度桥状态与配对",
} as const;
export const MESSAGES = defineTranslations({
  resources: {
    en: {
      screen: "Foregleam 微明 quota bridge",
      sidebar: "Foregleam",
      settings: "Foregleam 微明",
      command: "Foregleam 微明: quota bridge status & pairing",
    },
    zh,
    "zh-CN": zh,
  },
});

/** Paseo 的界面语言标记（如 zh-CN、en）。 */
export function usePaseoLocale(): string {
  return useTranslation(MESSAGES).locale;
}

/**
 * 额度桥状态（后台每 45 秒自己检查一次，这里每 15 秒取一次缓存的结果），加上实际显示的语言：
 * 额度桥里用户选了中文 / 英文就用它，否则跟随 Paseo 的语言。
 */
export function useBridgeState() {
  const locale = usePaseoLocale();
  const getState = useRpc(stateRpc);
  const query = useQuery({ queryKey: [...STATE_KEY, locale], queryFn: () => getState({ locale }), refetchInterval: 15000 });
  const lang = langOf(query.data, locale);
  return { ...query, locale, lang, t: pick(lang) };
}

export function langOf(state: BridgeState | undefined | null, locale: string): Lang {
  return resolveLang(state?.status?.lang?.setting, locale, state?.status?.lang?.effective ?? state?.lang);
}

export function rel(iso: string | null | undefined, lang: Lang): string {
  const t = Date.parse(iso || "");
  if (!Number.isFinite(t)) return "—";
  const tr = pick(lang);
  const s = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (s < 60) return tr("刚刚", "just now");
  if (s < 3600) return tr(`${Math.floor(s / 60)} 分钟前`, `${Math.floor(s / 60)} min ago`);
  if (s < 86400) return tr(`${Math.floor(s / 3600)} 小时前`, `${Math.floor(s / 3600)} h ago`);
  return tr(`${Math.floor(s / 86400)} 天前`, `${Math.floor(s / 86400)} d ago`);
}

export function clock(iso: string | null | undefined): string {
  const t = Date.parse(iso || "");
  if (!Number.isFinite(t)) return "";
  const d = new Date(t);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** 上传结果：限流（429）单独说清楚不是配置问题。 */
export function uploadText(up: any, lang: Lang): string {
  const tr = pick(lang);
  if (up.ok) return tr(`✓ 已上传，${rel(up.at, lang)}`, `✓ Uploaded ${rel(up.at, lang)}`);
  if (up.reason === "rate" || up.http === 429) {
    const t = Date.parse(up.retryAt || "");
    const later = Number.isFinite(t) && t > Date.now();
    return tr(
      `⏳ 网盘暂时限流（请求太频繁），不是配置问题${later ? `，${clock(up.retryAt)} 自动重试` : "，稍后自动重试"}`,
      `⏳ The drive is rate limiting (too many requests); your settings are fine. ${later ? `Retrying at ${clock(up.retryAt)}` : "Retrying shortly"}`,
    );
  }
  if (up.reason === "auth") {
    return tr(
      `✗ 账号或应用密码被拒绝（HTTP ${up.http}），请点「更换网盘或账号」重新填写`,
      `✗ Account or app password rejected (HTTP ${up.http}); press "Change drive or account" to enter them again`,
    );
  }
  return tr(`✗ 失败 HTTP ${up.http ?? "?"}，${rel(up.at, lang)}`, `✗ Failed HTTP ${up.http ?? "?"}, ${rel(up.at, lang)}`);
}

const PLUGIN_NAMES: Record<string, [string, string]> = {
  "claude-code": ["Claude Code", "Claude Code"],
  codex: ["Codex", "Codex"],
  antigravity: ["Gemini（Antigravity CLI）", "Gemini (Antigravity CLI)"],
  opencode: ["OpenCode", "OpenCode"],
  muse: ["Muse Code", "Muse Code"],
  "herdr-history": ["herdr 历史账本", "herdr history ledger"],
  orca: ["Orca 额度", "Orca quotas"],
  "herdr-usage": ["herdr 额度", "herdr quotas"],
  "agy-plan": ["Gemini 套餐", "Gemini plan"],
  inbox: ["inbox", "inbox"],
};

export function pluginName(id: string, lang: Lang): string {
  const names = PLUGIN_NAMES[id];
  return names ? pick(lang)(...names) : id;
}

function thousands(n: number): string {
  return String(n).replace(/\B(?=(\d{3})+$)/g, ",");
}

/** 某一天的简短说法：今天给时刻，今年给月日，更早给年月日。 */
export function dayText(iso: string | null | undefined, lang: Lang): string {
  const t = Date.parse(iso || "");
  if (!Number.isFinite(t)) return "";
  const d = new Date(t);
  const now = new Date();
  const en = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][d.getMonth()];
  const tr = pick(lang);
  if (d.toDateString() === now.toDateString()) return tr(`今天 ${clock(iso)}`, `today ${clock(iso)}`);
  if (d.getFullYear() === now.getFullYear()) return tr(`${d.getMonth() + 1}月${d.getDate()}日`, `${en} ${d.getDate()}`);
  return tr(`${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日`, `${en} ${d.getDate()}, ${d.getFullYear()}`);
}

/**
 * 数据来源那一行的说明：账本里累计多少条、最近一条是什么时候。
 * 额度桥的 message（「N 行」）是这一轮新读到的行数，增量读取时经常是 0，容易误会，只在失败时显示。
 */
export function sourceText(p: any, lang: Lang): string {
  const tr = pick(lang);
  if (p.ok === false) return p.message || "";
  if (p.quotas) return tr(`${p.quotas} 项额度`, `${p.quotas} quotas`);
  if (typeof p.records !== "number") return p.message || ""; // 旧版额度桥没有累计数
  if (!p.records) return tr("还没有记录", "no records yet");
  return tr(`累计 ${thousands(p.records)} 条 · 最近 ${dayText(p.latest, lang)}`, `${thousands(p.records)} records · latest ${dayText(p.latest, lang)}`);
}
