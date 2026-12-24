import type { PluginClientContext } from "@getpaseo/plugin/client";
import { WeimingScreen } from "./client/screen";
import { WeimingSettings } from "./client/settings";
import { MESSAGES } from "./client/shared";
import { WeimingSidebarItem } from "./client/sidebar";

export default function contribute(client: PluginClientContext) {
  // 标题用 Paseo 官方翻译，跟随 Paseo 的界面语言（中文 / 英文）
  const removers = [
    client.addScreen({ id: "main", title: MESSAGES.message("screen"), Component: WeimingScreen }),
    client.addSidebarFooterItem({ id: "status", title: MESSAGES.message("sidebar"), Component: WeimingSidebarItem }),
    client.addSettingsScreen({ id: "settings", title: MESSAGES.message("settings"), icon: "Cloud", Component: WeimingSettings }),
    client.addCommandCenterItem({
      id: "open",
      title: MESSAGES.message("command"),
      icon: "Cloud",
      context: "global",
      onSelect: ({ openScreen }) => openScreen({ screenId: "main" }),
    }),
  ];
  return () => {
    for (const remove of removers) remove();
  };
}
