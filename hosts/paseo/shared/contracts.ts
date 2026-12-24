// 微明额度桥 Paseo 插件：界面和后台之间的接口。后台负责启动、守护额度桥，界面只显示状态和发指令。
import { defineRpc } from "@getpaseo/plugin";
import { defineSettings } from "@getpaseo/plugin";
import { z } from "zod";
import { LANG_SETTINGS } from "./lang";

export const bridgeSettings = defineSettings({
  id: "bridge",
  scope: "host",
  version: 1,
  schema: z.object({
    autoRestart: z.boolean().default(true),
    lanEnabled: z.boolean().default(true),
    lanPort: z.number().int().min(1024).max(65535).default(4188),
    pythonPath: z.string().max(400).default(""),
  }),
});

export type BridgeSettings = z.output<typeof bridgeSettings.schema>;

const summary = z.object({
  level: z.enum(["ok", "warn", "error", "off"]),
  text: z.string(),
  detail: z.string(),
});

export const bridgeState = z.object({
  python: z
    .object({
      found: z.boolean(),
      ok: z.boolean(),
      cmd: z.string().nullable(),
      version: z.array(z.number()).nullable(),
      crypto: z.boolean(),
      qrcode: z.boolean(),
      tried: z.array(z.string()),
    })
    .nullable(),
  bridge: z.object({ exists: z.boolean(), version: z.string().nullable() }).nullable(),
  // 额度桥 status --json 的原样输出（不含密码、密钥和配对码）
  status: z.record(z.string(), z.any()).nullable(),
  summary,
  startError: z.object({ short: z.string(), message: z.string() }).nullable(),
  userStopped: z.boolean(),
  settings: z.object({ autoRestart: z.boolean(), lanEnabled: z.boolean(), lanPort: z.number() }),
  checkedAt: z.string().nullable(),
  busy: z.string().nullable(),
  // 后台这次用的界面语言（summary、额度桥的提示都是这个语言）
  lang: z.enum(["zh", "en"]),
});

export type BridgeState = z.output<typeof bridgeState>;

const result = z.object({ ok: z.boolean(), error: z.string().nullable(), message: z.string() });
export type ActionResult = z.output<typeof result>;

// 每个调用都带上界面的语言（Paseo 的 locale）：后台拿不到界面语言，靠它决定额度桥的提示用中文还是英文
const locale = z.string().max(40).optional();

export const stateRpc = defineRpc({ name: "weiming.state", input: z.object({ refresh: z.boolean().optional(), locale }), output: bridgeState });
export const syncRpc = defineRpc({ name: "weiming.sync", input: z.object({ locale }), output: result });
export const startRpc = defineRpc({ name: "weiming.start", input: z.object({ locale }), output: result });
export const stopRpc = defineRpc({ name: "weiming.stop", input: z.object({ locale }), output: result });
/** 界面语言：auto 跟随 Paseo / 系统；存在额度桥配置里，Orca、herdr 也用同一个设置。 */
export const langRpc = defineRpc({ name: "weiming.lang", input: z.object({ setting: z.enum(LANG_SETTINGS), locale }), output: result });

// Koofr 排第一、也是默认：大陆也能用，开应用密码不用装客户端（坚果云要先装它的客户端才能开第三方应用）
export const providers = ["koofr", "jianguoyun", "custom"] as const;
export type Provider = (typeof providers)[number];

export const webdavSetupRpc = defineRpc({
  name: "weiming.webdav-setup",
  input: z.object({
    provider: z.enum(providers),
    base: z.string().max(300),
    user: z.string().max(200),
    password: z.string().max(200),
    path: z.string().max(200),
    locale,
  }),
  output: result,
});

// 手动添加的数据目录（同一个工具一个账号一个配置目录时，默认目录之外的那几个）
export const dirTools = ["claude-code", "codex", "antigravity", "opencode"] as const;
export const dirsRpc = defineRpc({
  name: "weiming.dirs",
  input: z.object({ action: z.enum(["add", "remove"]), tool: z.enum(dirTools), path: z.string().max(1000), locale }),
  output: result,
});

const qr = z.object({ svg: z.string().nullable(), hasQr: z.boolean() });

export const pairRpc = defineRpc({
  name: "weiming.pair",
  input: z.object({ locale }),
  output: z.object({
    ok: z.boolean(),
    message: z.string(),
    webdav: qr.extend({ configured: z.boolean(), providerName: z.string().nullable() }).nullable(),
    lan: qr.extend({ port: z.number().nullable(), addresses: z.array(z.string()) }).nullable(),
    qrcodeMissing: z.boolean(),
  }),
});
