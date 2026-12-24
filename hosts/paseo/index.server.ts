import type { PluginServerContext } from "@getpaseo/plugin/server";
import { readdirSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { BridgeHost } from "./server/host";
import {
  bridgeSettings,
  dirsRpc,
  langRpc,
  pairRpc,
  startRpc,
  stateRpc,
  stopRpc,
  syncRpc,
  webdavSetupRpc,
} from "./shared/contracts";

/**
 * 插件目录：Paseo 不告诉插件自己装在哪（代码从 Paseo 安装目录里的 plugin-process.js 跑）。
 * 本地目录安装记在 $PASEO_HOME/config.json 的 plugins.<id>.path；npm / git 安装在 $PASEO_HOME/plugins/ 下。
 */
function searchStarts(): string[] {
  const starts: string[] = [];
  const paseoHome = process.env.PASEO_HOME || join(homedir(), ".paseo");
  try {
    const config = JSON.parse(readFileSync(join(paseoHome, "config.json"), "utf8"));
    for (const entry of Object.values<any>(config?.plugins ?? {})) {
      if (typeof entry?.path === "string") starts.push(entry.path);
    }
  } catch {}
  try {
    for (const name of readdirSync(join(paseoHome, "plugins"))) starts.push(join(paseoHome, "plugins", name));
  } catch {}
  try {
    const url = (import.meta as { url?: string }).url;
    if (url) starts.push(dirname(fileURLToPath(url)));
  } catch {}
  try {
    if (typeof __dirname === "string") starts.push(__dirname);
  } catch {}
  if (process.argv[1]) starts.push(dirname(process.argv[1]));
  starts.push(process.cwd());
  return starts;
}

export default function contribute(server: PluginServerContext) {
  const host = new BridgeHost(searchStarts(), (message) => console.log(`[weiming] ${message}`));
  const settings = server.registerSettings(bridgeSettings);
  let started = false;
  const apply = (state: Awaited<ReturnType<typeof settings.read>>) => {
    host.setSettings(state.status === "ready" ? state.values : null);
  };
  const stopSettings = settings.subscribe((state) => {
    apply(state);
    if (started) void host.poll();
  });
  void settings
    .read()
    .then(apply)
    .catch(() => host.setSettings(null))
    .finally(() => {
      started = true;
      host.begin();
    });

  // 每个调用先记下界面的语言（Paseo 的 locale），额度桥的提示和侧边栏那行字跟着它
  server.handle(stateRpc, ({ refresh, locale }) => {
    host.setLocale(locale);
    return host.state(!!refresh);
  });
  server.handle(syncRpc, ({ locale }) => (host.setLocale(locale), host.sync()));
  server.handle(startRpc, ({ locale }) => (host.setLocale(locale), host.startByUser()));
  server.handle(stopRpc, ({ locale }) => (host.setLocale(locale), host.stopByUser()));
  server.handle(pairRpc, ({ locale }) => (host.setLocale(locale), host.pair()));
  server.handle(webdavSetupRpc, ({ locale, ...input }) => (host.setLocale(locale), host.webdavSetup(input)));
  server.handle(dirsRpc, ({ locale, ...input }) => (host.setLocale(locale), host.dirs(input)));
  server.handle(langRpc, ({ locale, setting }) => (host.setLocale(locale), host.setLang(setting)));

  return () => {
    stopSettings();
    host.dispose();
  };
}
