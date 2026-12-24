// 微明状态页：显示后台给的状态，按钮都交给后台去调额度桥。和 Orca 插件的面板内容一致。
// 文字跟随实际界面语言：额度桥里选了中文 / 英文就用它，否则跟随 Paseo 的语言。
import type { PluginScreenProps } from "@getpaseo/plugin/client";
import { useRpc } from "@getpaseo/plugin/client";
import { HtmlFrame, ScrollView, TextInput } from "@getpaseo/plugin/client/ui";
import { useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, type ReactNode } from "react";
import { Pressable, Text, View } from "react-native";
import type { z } from "zod";
import {
  dirsRpc,
  dirTools,
  langRpc,
  pairRpc,
  startRpc,
  stopRpc,
  syncRpc,
  webdavSetupRpc,
  type ActionResult,
  type BridgeState,
  providers,
  type Provider,
} from "../shared/contracts";
import type { Lang, LangSetting } from "../shared/lang";
import { STATE_KEY, pluginName, rel, sourceText, uploadText, useBridgeState } from "./shared";

/** 按当前语言二选一：t("中文", "English") */
type T = (zh: string, en: string) => string;

type PluginTheme = PluginScreenProps["theme"];
type Styles = ReturnType<typeof makeStyles>;

function makeStyles(theme: PluginTheme, compact: boolean) {
  const c = theme.colors;
  const fs = theme.fontSize;
  return {
    screen: { flex: 1, backgroundColor: c.surface0 },
    content: { padding: compact ? 16 : 24, gap: 16, maxWidth: 760 },
    title: { color: c.foreground, fontSize: fs?.xl ?? 20 },
    text: { color: c.foreground, fontSize: fs?.base ?? 14, lineHeight: (fs?.base ?? 14) * 1.5 },
    muted: { color: c.foregroundMuted, fontSize: fs?.sm ?? 12, lineHeight: (fs?.sm ?? 12) * 1.5 },
    card: { backgroundColor: c.surface1, borderColor: c.border, borderWidth: 1, borderRadius: 10, padding: compact ? 12 : 16, gap: 10 },
    cardTitle: { color: c.foreground, fontSize: fs?.lg ?? 16 },
    row: { flexDirection: "row" as const, gap: 12, alignItems: "flex-start" as const },
    rowLabel: { color: c.foregroundMuted, fontSize: fs?.sm ?? 12, width: compact ? 96 : 168, lineHeight: (fs?.base ?? 14) * 1.5 },
    rowValue: { color: c.foreground, fontSize: fs?.base ?? 14, flex: 1, lineHeight: (fs?.base ?? 14) * 1.5 },
    actions: { flexDirection: "row" as const, flexWrap: "wrap" as const, gap: 8 },
    button: { paddingVertical: 8, paddingHorizontal: 14, borderRadius: 8, backgroundColor: c.accent },
    buttonText: { color: c.accentForeground, fontSize: fs?.base ?? 14 },
    secondary: { paddingVertical: 8, paddingHorizontal: 14, borderRadius: 8, borderWidth: 1, borderColor: c.border, backgroundColor: c.surface2 },
    secondaryText: { color: c.foreground, fontSize: fs?.base ?? 14 },
    disabled: { opacity: 0.45 },
    input: { borderWidth: 1, borderColor: c.border, borderRadius: 8, paddingVertical: 8, paddingHorizontal: 10, color: c.foreground, backgroundColor: c.surface0, fontSize: fs?.base ?? 14 },
    chip: { paddingVertical: 6, paddingHorizontal: 12, borderRadius: 999, borderWidth: 1, borderColor: c.border },
    chipActive: { backgroundColor: c.accent, borderColor: c.accent },
    ok: { color: c.statusSuccess },
    warn: { color: c.statusWarning },
    bad: { color: c.statusDanger },
    notice: { borderRadius: 8, padding: 12, borderWidth: 1, borderColor: c.statusWarning, backgroundColor: c.surface1 },
  };
}

function Button({ s, label, onPress, disabled, secondary }: { s: Styles; label: string; onPress(): void; disabled?: boolean; secondary?: boolean }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      style={[secondary ? s.secondary : s.button, disabled ? s.disabled : null]}
    >
      <Text style={secondary ? s.secondaryText : s.buttonText}>{label}</Text>
    </Pressable>
  );
}

function Card({ s, title, children }: { s: Styles; title: string; children: ReactNode }) {
  return (
    <View style={s.card}>
      <Text style={s.cardTitle}>{title}</Text>
      {children}
    </View>
  );
}

function Rows({ s, rows }: { s: Styles; rows: [string, string][] }) {
  return (
    <View style={{ gap: 6 }}>
      {rows.map(([k, v]) => (
        <View key={k} style={s.row}>
          <Text style={s.rowLabel}>{k}</Text>
          <Text style={s.rowValue} selectable>
            {v}
          </Text>
        </View>
      ))}
    </View>
  );
}

function notice(state: BridgeState, t: T): string {
  const st = state.status;
  if (state.python && !state.python.found) {
    const tried = state.python.tried.join(t("、", ", ")) || t("无", "none");
    return t(
      `没有找到 Python 3.9 以上（试过：${tried}）。请安装 Python（python.org 或 Microsoft Store），或在 设置 › 插件 › 微明 里填 Python 路径。`,
      `Python 3.9 or later was not found (tried: ${tried}). Install Python (python.org or the Microsoft Store), or set the Python path in Settings › Plugins › Foregleam.`,
    );
  }
  if (state.python && !state.python.crypto) {
    const cmd = state.python.cmd;
    return t(
      `当前 Python（${cmd}）缺少 cryptography，额度桥无法加密上传。请在终端运行：${cmd} -m pip install cryptography qrcode`,
      `This Python (${cmd}) lacks cryptography, so the bridge cannot encrypt uploads. Run in a terminal: ${cmd} -m pip install cryptography qrcode`,
    );
  }
  if (state.bridge && !state.bridge.exists) return t("插件目录里找不到额度桥（bridge/）。请重新打包插件。", "The bridge (bridge/) is missing from the plugin folder. Bundle the plugin again.");
  if (state.startError && !st?.running) return t(`启动失败：${state.startError.short}。${state.startError.message}`, `Failed to start: ${state.startError.short}. ${state.startError.message}`);
  if (st?.lan?.error) return t(`局域网服务没开：${st.lan.error}`, `LAN service is off: ${st.lan.error}`);
  return "";
}

// Koofr 排第一、也是默认：大陆也能用，开应用密码不用装客户端
function providerInfo(id: Provider, t: T): { label: string; name: string; user: string; placeholder: string; hint: string } {
  if (id === "koofr") {
    return {
      label: "Koofr",
      name: "Koofr",
      user: t("Koofr 账号", "Koofr account"),
      placeholder: t("注册邮箱", "sign-up email"),
      hint: t(
        "app.koofr.net › 右上角头像 › Preferences › Password › App passwords，填个名字（如 weiming）点 Generate，复制生成的密码（只显示一次）。",
        "app.koofr.net › avatar (top right) › Preferences › Password › App passwords: enter a name (like weiming), click Generate and copy the password (shown only once).",
      ),
    };
  }
  if (id === "jianguoyun") {
    return {
      label: t("坚果云", "Jianguoyun (Nutstore)"),
      name: t("坚果云", "Jianguoyun"),
      user: t("坚果云账号", "Jianguoyun account"),
      placeholder: t("邮箱或手机号", "email or phone number"),
      hint: t(
        "网页版坚果云 › 右上角账户信息 › 安全选项 › 第三方应用管理 › 添加应用，生成一个应用密码。",
        "Jianguoyun web app › account info (top right) › Security › Third-party apps › Add app, to create an app password.",
      ),
    };
  }
  return {
    label: t("其他 WebDAV", "Other WebDAV"),
    name: "WebDAV",
    user: t("用户名", "user name"),
    placeholder: "",
    hint: t("填 WebDAV 服务给的 https 地址、用户名和密码（最好是应用专用密码）。", "Enter the https address, user name and password from your WebDAV service (an app-specific password is best)."),
  };
}

function WebdavForm({ s, t, configured, busy, onSubmit, onCancel }: {
  s: Styles;
  t: T;
  configured: boolean;
  busy: boolean;
  onSubmit(input: { provider: Provider; base: string; user: string; password: string; path: string }): Promise<boolean>;
  onCancel(): void;
}) {
  const [provider, setProvider] = useState<Provider>("koofr");
  const [base, setBase] = useState("");
  const [user, setUser] = useState("");
  const [password, setPassword] = useState("");
  const [path, setPath] = useState("");
  const p = providerInfo(provider, t);
  const submit = async () => {
    const pw = password;
    setPassword(""); // 不留在页面里
    const ok = await onSubmit({ provider, base, user, password: pw, path });
    if (ok) {
      setUser("");
      setPath("");
      setBase("");
    }
  };
  return (
    <Card s={s} title={configured ? t("更换网盘或账号", "Change drive or account") : t("设置网盘", "Set up a cloud drive")}>
      <View style={s.actions}>
        {providers.map((id) => (
          <Pressable
            key={id}
            accessibilityRole="button"
            accessibilityState={{ selected: id === provider }}
            onPress={() => setProvider(id)}
            style={[s.chip, id === provider ? s.chipActive : null]}
          >
            <Text style={id === provider ? s.buttonText : s.secondaryText}>{providerInfo(id, t).label}</Text>
          </Pressable>
        ))}
      </View>
      <Text style={s.muted}>
        {p.hint}{" "}
        {t(
          "账号和密码只保存在这台电脑的额度桥配置里（~/.weiming-bridge.json），插件和 Paseo 都不保存。",
          "The account and password are kept only in the bridge settings on this computer (~/.weiming-bridge.json); neither the plugin nor Paseo stores them.",
        )}
      </Text>
      {provider === "custom" ? (
        <TextInput style={s.input} value={base} onChangeText={setBase} placeholder={t("WebDAV 地址 https://", "WebDAV address https://")} autoCapitalize="none" autoCorrect={false} />
      ) : null}
      <TextInput
        style={s.input}
        value={user}
        onChangeText={setUser}
        placeholder={`${p.user}${p.placeholder ? t(`（${p.placeholder}）`, ` (${p.placeholder})`) : ""}`}
        autoCapitalize="none"
        autoCorrect={false}
      />
      <TextInput style={s.input} value={password} onChangeText={setPassword} placeholder={t("应用密码", "App password")} secureTextEntry autoCapitalize="none" autoCorrect={false} />
      <TextInput
        style={s.input}
        value={path}
        onChangeText={setPath}
        placeholder={t("保存位置（默认 weiming/quota.dat）", "Save location (default weiming/quota.dat)")}
        autoCapitalize="none"
        autoCorrect={false}
      />
      <View style={s.actions}>
        <Button s={s} label={t("保存并验证", "Save and verify")} onPress={submit} disabled={busy || !user.trim() || !password} />
        {configured ? <Button s={s} label={t("取消", "Cancel")} secondary onPress={onCancel} disabled={busy} /> : null}
      </View>
    </Card>
  );
}

type DirTool = (typeof dirTools)[number];
type ExtraDir = { tool: DirTool; name: string; path: string; exists: boolean };

/** 额度桥太旧、状态里没有 dirTools 时用这份。 */
function fallbackDirTools(t: T): { id: DirTool; name: string; hint: string }[] {
  return [
    { id: "claude-code", name: "Claude Code", hint: t("Claude Code 的配置目录（CLAUDE_CONFIG_DIR），里面有 projects 文件夹", "Claude Code's config folder (CLAUDE_CONFIG_DIR), the one with a projects folder") },
    { id: "codex", name: "Codex", hint: t("Codex 的配置目录（CODEX_HOME），里面有 sessions 文件夹", "Codex's config folder (CODEX_HOME), the one with a sessions folder") },
    { id: "antigravity", name: t("Gemini（Antigravity CLI）", "Gemini (Antigravity CLI)"), hint: t("Antigravity CLI 的目录，里面有 conversations 文件夹", "the Antigravity CLI folder, the one with a conversations folder") },
    { id: "opencode", name: "OpenCode", hint: t("OpenCode 的数据目录，里面有 opencode.db", "OpenCode's data folder, the one with opencode.db") },
  ];
}

/** 手动添加的数据目录：同一个工具用多个账号、每个账号一个配置目录时，默认目录之外的那几个。 */
function DirsCard({ s, t, dirs, tools, busy, onAdd, onRemove }: {
  s: Styles;
  t: T;
  dirs: ExtraDir[];
  tools: { id: DirTool; name: string; hint: string }[];
  busy: boolean;
  onAdd(tool: DirTool, path: string): Promise<boolean>;
  onRemove(dir: ExtraDir): void;
}) {
  const [adding, setAdding] = useState(false);
  const [tool, setTool] = useState<DirTool>("claude-code");
  const [path, setPath] = useState("");
  const current = tools.find((x) => x.id === tool) ?? tools[0];
  return (
    <Card s={s} title={t("其他账号的目录", "Folders for other accounts")}>
      <Text style={s.muted}>
        {t(
          "同一个工具用多个账号、每个账号一个配置目录时（比如 CLAUDE_CONFIG_DIR=~/.claude-work），把默认目录之外的那几个添加在这里。在同一个目录里切换登录不用添加。同一次调用只算一次，不会重复计数。",
          "If you use several accounts of one tool with a config folder for each (for example CLAUDE_CONFIG_DIR=~/.claude-work), add the folders other than the default here. Switching sign-ins within one folder needs nothing. Each call is counted once, never twice.",
        )}
      </Text>
      {dirs.length ? (
        <View style={{ gap: 6 }}>
          {dirs.map((d) => (
            <View key={`${d.tool}:${d.path}`} style={[s.row, { alignItems: "center" as const }]}>
              <Text style={s.rowLabel}>{d.name}</Text>
              <Text style={[s.rowValue, d.exists ? null : s.warn]} selectable>
                {d.path}
                {d.exists ? "" : t("（目录不在了）", " (folder is gone)")}
              </Text>
              <Button s={s} label={t("移除", "Remove")} secondary disabled={busy} onPress={() => onRemove(d)} />
            </View>
          ))}
        </View>
      ) : null}
      {adding ? (
        <View style={{ gap: 10 }}>
          <View style={s.actions}>
            {tools.map((x) => (
              <Pressable
                key={x.id}
                accessibilityRole="button"
                accessibilityState={{ selected: x.id === tool }}
                onPress={() => setTool(x.id)}
                style={[s.chip, x.id === tool ? s.chipActive : null]}
              >
                <Text style={x.id === tool ? s.buttonText : s.secondaryText}>{x.name}</Text>
              </Pressable>
            ))}
          </View>
          <Text style={s.muted}>{current ? t(`填${current.hint}。`, `Enter ${current.hint}.`) : ""}</Text>
          <TextInput style={s.input} value={path} onChangeText={setPath} placeholder={t("目录的完整路径", "Full path of the folder")} autoCapitalize="none" autoCorrect={false} />
          <View style={s.actions}>
            <Button
              s={s}
              label={t("添加", "Add")}
              disabled={busy || !path.trim()}
              onPress={async () => {
                if (await onAdd(tool, path.trim())) {
                  setPath("");
                  setAdding(false);
                }
              }}
            />
            <Button s={s} label={t("取消", "Cancel")} secondary disabled={busy} onPress={() => setAdding(false)} />
          </View>
        </View>
      ) : (
        <View style={s.actions}>
          <Button s={s} label={t("添加目录", "Add folder")} secondary disabled={busy} onPress={() => setAdding(true)} />
        </View>
      )}
    </Card>
  );
}

/** 界面语言：自动（跟随 Paseo）/ 中文 / English。存在额度桥配置里，Orca、herdr 也用同一个设置。 */
function LangPicker({ s, t, setting, busy, onPick }: { s: Styles; t: T; setting: LangSetting; busy: boolean; onPick(value: LangSetting): void }) {
  const options: [LangSetting, string][] = [
    ["auto", t("自动", "Auto")],
    ["zh", "中文"],
    ["en", "English"],
  ];
  return (
    <View style={s.row}>
      <Text style={s.rowLabel}>{t("界面语言", "Language")}</Text>
      <View style={[s.actions, { flex: 1 }]}>
        {options.map(([value, label]) => (
          <Pressable
            key={value}
            accessibilityRole="button"
            accessibilityState={{ selected: value === setting, disabled: busy }}
            disabled={busy}
            onPress={() => onPick(value)}
            style={[s.chip, value === setting ? s.chipActive : null, busy ? s.disabled : null]}
          >
            <Text style={value === setting ? s.buttonText : s.secondaryText}>{label}</Text>
          </Pressable>
        ))}
      </View>
    </View>
  );
}

type Pairing = z.output<typeof pairRpc.output>;

function qrHtml(pairing: Pairing, captionColor: string, t: T): string {
  const figure = (svg: string, caption: string) =>
    `<figure><div class="qr">${svg}</div><figcaption>${caption}</figcaption></figure>`;
  const parts: string[] = [];
  const drive = pairing.webdav?.providerName ?? t("网盘", "Cloud drive");
  if (pairing.webdav?.svg) parts.push(figure(pairing.webdav.svg, t(`${drive}（推荐，手机在哪都能同步）`, `${drive} (recommended, syncs anywhere)`)));
  if (pairing.lan?.svg) parts.push(figure(pairing.lan.svg, t(`同一 Wi-Fi（端口 ${pairing.lan.port ?? "?"}）`, `Same Wi-Fi (port ${pairing.lan.port ?? "?"})`)));
  return `<style>
  body{margin:0;font:13px system-ui,sans-serif;color:${captionColor}}
  .wrap{display:flex;flex-wrap:wrap;gap:16px}
  figure{margin:0;text-align:center}
  .qr{background:#fff;padding:10px;border-radius:8px;width:220px;height:220px}
  .qr svg{width:100%;height:100%}
  figcaption{margin-top:6px}
</style><div class="wrap">${parts.join("")}</div>`;
}

export function WeimingScreen({ theme, layout }: PluginScreenProps) {
  const s = useMemo(() => makeStyles(theme, layout.compact), [theme, layout.compact]);
  const queryClient = useQueryClient();
  const { data: state, error, refetch, locale, lang, t } = useBridgeState();
  const sync = useRpc(syncRpc);
  const start = useRpc(startRpc);
  const stop = useRpc(stopRpc);
  const pair = useRpc(pairRpc);
  const webdavSetup = useRpc(webdavSetupRpc);
  const dirsCall = useRpc(dirsRpc);
  const setLang = useRpc(langRpc);
  const [busy, setBusy] = useState<string | null>(null);
  const [result, setResult] = useState<{ text: string; bad: boolean } | null>(null);
  const [pairing, setPairing] = useState<Pairing | null>(null);
  const [editing, setEditing] = useState(false);

  async function act(pending: string, fn: () => Promise<ActionResult>): Promise<ActionResult | null> {
    setBusy(pending);
    setResult({ text: pending, bad: false });
    try {
      const res = await fn();
      setResult({ text: res.message || (res.ok ? t("完成", "Done") : t("失败", "Failed")), bad: !res.ok });
      return res;
    } catch (e) {
      setResult({ text: t(`出错：${(e as Error)?.message ?? e}`, `Error: ${(e as Error)?.message ?? e}`), bad: true });
      return null;
    } finally {
      setBusy(null);
      await queryClient.invalidateQueries({ queryKey: STATE_KEY });
    }
  }

  async function showPairing() {
    const pending = t("正在生成二维码…", "Generating the code…");
    setBusy(pending);
    setResult({ text: pending, bad: false });
    try {
      const res = await pair({ locale });
      if (!res.ok) setResult({ text: res.message || t("读不到配对信息", "Could not read the pairing info"), bad: true });
      else {
        setResult(null);
        setPairing(res);
      }
    } catch (e) {
      setResult({ text: t(`出错：${(e as Error)?.message ?? e}`, `Error: ${(e as Error)?.message ?? e}`), bad: true });
    } finally {
      setBusy(null);
    }
  }

  if (!state) {
    return (
      <View style={[s.screen, { padding: 24 }]}>
        <Text style={s.text}>
          {error ? t(`读不到状态：${(error as Error).message}`, `Could not read the status: ${(error as Error).message}`) : t("正在检查额度桥…", "Checking the bridge…")}
        </Text>
      </View>
    );
  }

  const st = state.status;
  const running = !!st?.running;
  const blocked = !!busy || !!state.busy;
  const dav = st?.webdav;
  const lan = st?.lan;
  const davConfigured = !!dav?.configured;
  const msg = notice(state, t);
  const tone = state.summary.level === "ok" ? s.ok : state.summary.level === "error" ? s.bad : state.summary.level === "warn" ? s.warn : s.muted;
  const langSetting: LangSetting = st?.lang?.setting === "zh" || st?.lang?.setting === "en" ? st.lang.setting : "auto";

  const syncRows: [string, string][] = [];
  if (dav) {
    const up = dav.lastUpload;
    syncRows.push([
      dav.providerName || t("网盘", "Cloud drive"),
      davConfigured ? (up ? uploadText(up, lang) : t("已设置，等待首次上传", "Set up; waiting for the first upload")) : t("未设置", "Not set up"),
    ]);
    if (davConfigured && dav.path) syncRows.push([t("保存位置", "Save location"), dav.path]);
  }
  if (lan) {
    syncRows.push([
      t("局域网", "LAN"),
      lan.listening
        ? t(`端口 ${lan.port}`, `Port ${lan.port}`)
        : lan.error
          ? t(`没开：${lan.error}`, `Off: ${lan.error}`)
          : state.settings.lanEnabled
            ? t("未监听", "Not listening")
            : t("已关闭", "Turned off"),
    ]);
    if (lan.listening && lan.addresses?.length) syncRows.push([t("本机地址", "Addresses"), lan.addresses.join(t("、", ", "))]);
  }
  if (running) syncRows.push([t("运行时间", "Running"), t(`pid ${st?.pid}，${rel(st?.startedAt, lang)}启动`, `pid ${st?.pid}, started ${rel(st?.startedAt, lang)}`)]);
  syncRows.push([t("Paseo 关闭后", "When Paseo quits"), t("额度桥继续运行", "The bridge keeps running")]);

  const envRows: [string, string][] = [];
  if (state.python) {
    envRows.push(["Python", state.python.found ? `${state.python.cmd} (${(state.python.version ?? []).join(".")})` : t("未找到", "Not found")]);
  }
  if (state.bridge) {
    const runningBuild = st?.runningBuild;
    const same = runningBuild && st?.build && runningBuild.sha === st.build.sha;
    const version = state.bridge.version ? " " + state.bridge.version : "";
    envRows.push([
      t("额度桥", "Bridge"),
      t(
        `插件自带${version}${running ? (same ? "，正在运行这一份" : "，正在运行另一份（如 Orca 插件带的）") : ""}`,
        `Bundled${version}${running ? (same ? ", this copy is running" : ", another copy is running (such as the Orca plugin's)") : ""}`,
      ),
    ]);
  }
  if (state.checkedAt) envRows.push([t("上次检查", "Last check"), rel(state.checkedAt, lang)]);

  const brand = t("微明", "Foregleam");
  return (
    <ScrollView style={s.screen} contentContainerStyle={s.content}>
      <View style={{ gap: 4 }}>
        <Text style={s.title}>{t("微明额度桥", "Foregleam 微明 quota bridge")}</Text>
        <Text style={[s.text, tone]}>{state.busy ? `↻ ${state.busy}` : state.summary.text.replace(new RegExp(`^(${brand}|微明|Firstglow|Weiming) `), "")}</Text>
        <Text style={s.muted}>{state.summary.detail}</Text>
      </View>

      {msg ? (
        <View style={s.notice}>
          <Text style={s.text} selectable>
            {msg}
          </Text>
        </View>
      ) : null}

      <View style={s.actions}>
        <Button
          s={s}
          label={t("立即同步", "Sync now")}
          disabled={blocked || !running}
          onPress={() => act(t("正在同步（读取用量并上传）…", "Syncing (reading usage and uploading)…"), () => sync({ locale }))}
        />
        <Button s={s} label={t("启动", "Start")} secondary disabled={blocked || running || !state.python?.found} onPress={() => act(t("正在启动…", "Starting…"), () => start({ locale }))} />
        <Button s={s} label={t("停止", "Stop")} secondary disabled={blocked || !running} onPress={() => act(t("正在停止…", "Stopping…"), () => stop({ locale }))} />
        <Button
          s={s}
          label={pairing ? t("刷新二维码", "Refresh code") : t("配对二维码", "Pairing code")}
          secondary
          disabled={blocked || !state.python?.found}
          onPress={showPairing}
        />
        <Button s={s} label={t("刷新", "Refresh")} secondary disabled={blocked} onPress={() => void refetch()} />
      </View>
      {result ? <Text style={[s.text, result.bad ? s.bad : s.muted]}>{result.text}</Text> : null}

      {pairing ? (
        <Card s={s} title={t("用微明扫码配对", "Scan with Foregleam to pair")}>
          <Text style={s.muted}>
            {t(
              "微明：设置 › 扩展模块 › AI 额度 › 从电脑同步 › 扫码配对。二维码里有解密密钥（网盘的还有应用密码），不要截图发给别人。",
              "In Foregleam: Settings › Extensions › AI Quota › Sync from Computer › Scan to pair. The codes contain the decryption key (the drive code also has the app password); don't share screenshots of them.",
            )}
          </Text>
          {pairing.webdav?.svg || pairing.lan?.svg ? <HtmlFrame html={qrHtml(pairing, theme.colors.foregroundMuted, t)} autoHeight={{ min: 120, max: 600 }} /> : null}
          {[
            !pairing.webdav?.configured ? t("网盘还没设置，只能用局域网配对。", "No cloud drive set up yet; only LAN pairing is available.") : "",
            !pairing.lan?.hasQr ? t("没有找到本机的局域网地址。", "No LAN address found on this computer.") : "",
            pairing.qrcodeMissing ? t("额度桥所用的 Python 缺少 qrcode 库，画不出二维码：pip install qrcode", "The bridge's Python lacks the qrcode library, so no code can be drawn: pip install qrcode") : "",
          ]
            .filter(Boolean)
            .map((line) => (
              <Text key={line} style={s.muted}>
                {line}
              </Text>
            ))}
          <View style={s.actions}>
            <Button s={s} label={t("收起二维码", "Hide codes")} secondary onPress={() => setPairing(null)} />
          </View>
        </Card>
      ) : null}

      <Card s={s} title={t("同步", "Sync")}>
        <Rows s={s} rows={syncRows} />
        {st && davConfigured && !editing ? (
          <View style={s.actions}>
            <Button s={s} label={t("更换网盘或账号", "Change drive or account")} secondary onPress={() => setEditing(true)} />
          </View>
        ) : null}
      </Card>

      {st && (!davConfigured || editing) ? (
        <WebdavForm
          s={s}
          t={t}
          configured={davConfigured}
          busy={blocked}
          onCancel={() => setEditing(false)}
          onSubmit={async (input) => {
            const name = providerInfo(input.provider, t).name;
            const res = await act(t(`正在验证${name}…`, `Verifying ${name}…`), () => webdavSetup({ ...input, locale }));
            if (res?.ok) setEditing(false);
            return !!res?.ok;
          }}
        />
      ) : null}

      <Card s={s} title={t("数据来源", "Data sources")}>
        {(st?.plugins ?? []).length ? (
          <View style={{ gap: 6 }}>
            {(st?.plugins ?? []).map((p: any) => (
              <View key={p.id} style={s.row}>
                <Text style={s.rowLabel}>{pluginName(p.id, lang)}</Text>
                <Text style={[s.rowValue, p.ok == null ? null : p.ok ? s.ok : s.bad]}>
                  {p.ok == null ? "—" : p.ok ? t("正常", "OK") : t("失败", "Failed")}
                  <Text style={s.muted}>{`  ${sourceText(p, lang)}`}</Text>
                </Text>
                <Text style={s.muted}>{p.lastRun ? t(`${rel(p.lastRun, lang)}检查`, `checked ${rel(p.lastRun, lang)}`) : t("未运行", "Not run")}</Text>
              </View>
            ))}
          </View>
        ) : (
          <Text style={s.muted}>{st ? t("还没有运行记录", "No runs yet") : "—"}</Text>
        )}
      </Card>

      {st ? (
        <DirsCard
          s={s}
          t={t}
          dirs={(st.extraDirs ?? []) as ExtraDir[]}
          tools={((st.dirTools as { id: DirTool; name: string; hint: string }[] | undefined) ?? fallbackDirTools(t)).filter((x) =>
            (dirTools as readonly string[]).includes(x.id),
          )}
          busy={blocked}
          onAdd={async (tool, path) => !!(await act(t("正在添加目录…", "Adding the folder…"), () => dirsCall({ action: "add", tool, path, locale })))?.ok}
          onRemove={(d) => void act(t("正在移除目录…", "Removing the folder…"), () => dirsCall({ action: "remove", tool: d.tool, path: d.path, locale }))}
        />
      ) : null}

      <Card s={s} title={t("环境", "Environment")}>
        <Rows s={s} rows={envRows} />
        {st ? (
          <LangPicker
            s={s}
            t={t}
            setting={langSetting}
            busy={blocked}
            onPick={(value) => void act(t("正在保存…", "Saving…"), () => setLang({ setting: value, locale }))}
          />
        ) : null}
        <Text style={s.muted}>
          {t(
            "「自动」跟随 Paseo 的界面语言。这个设置存在额度桥里，Orca、herdr 的微明插件也会跟着用。",
            "Auto follows Paseo's language. The setting is kept in the bridge, so the Foregleam plugins for Orca and herdr use it too.",
          )}
        </Text>
      </Card>

      <Text style={s.muted}>
        {t(
          "数据只传到你自己的网盘（Koofr / 坚果云等），或同一局域网里的手机，全程加密。插件不做任何统计。",
          "Data goes only to your own cloud drive (Koofr and others) or a phone on the same LAN, encrypted end to end. The plugin collects no analytics.",
        )}
      </Text>
    </ScrollView>
  );
}
