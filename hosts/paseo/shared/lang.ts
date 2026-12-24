// 界面语言：中文或英文。和额度桥同一套规则：zh 开头（zh-CN、zh-Hans、zh-TW…）算中文，其余英文。
// 顺序：用户在额度桥里选的（status.lang.setting 是 zh / en）> Paseo 的界面语言 > 额度桥按系统语言给的。

export type Lang = "zh" | "en";
export const LANG_SETTINGS = ["auto", "zh", "en"] as const;
export type LangSetting = (typeof LANG_SETTINGS)[number];

export function normalizeLang(tag: unknown): Lang | null {
  if (typeof tag !== "string" || !tag.trim()) return null;
  const t = tag.trim().toLowerCase().replace(/_/g, "-");
  if (t === "auto" || t === "c" || t === "posix") return null;
  return t.startsWith("zh") ? "zh" : "en";
}

/** 实际显示的语言。setting：额度桥里用户选的；hostLocale：Paseo 的语言；fallback：额度桥算出来的。 */
export function resolveLang(setting: unknown, hostLocale: unknown, fallback: unknown): Lang {
  if (setting === "zh" || setting === "en") return setting;
  return normalizeLang(hostLocale) ?? normalizeLang(fallback) ?? "en";
}

/** 按语言二选一：const t = pick(lang); t("中文", "English") */
export function pick(lang: Lang): (zh: string, en: string) => string {
  return (zh, en) => (lang === "zh" ? zh : en);
}
