import type { PluginSidebarItemProps } from "@getpaseo/plugin/client";
import { SidebarRow } from "@getpaseo/plugin/client/ui";
import { useBridgeState } from "./shared";

// 不认识的 Lucide 名字会让 SidebarRow 报错，只用常见的几个
const ICONS = { ok: "Cloud", warn: "TriangleAlert", error: "CloudOff", off: "Pause" } as const;

/** 侧边栏底部一行：「微明 ✓ 刚刚同步」/「Foregleam ✓ synced just now」，点开状态页。 */
export function WeimingSidebarItem({ currentScreen, openScreen }: PluginSidebarItemProps) {
  const { data, t } = useBridgeState();
  const summary = data?.summary;
  return (
    <SidebarRow
      icon={summary ? ICONS[summary.level] : "Cloud"}
      label={summary?.text ?? t("微明 …", "Foregleam …")}
      active={currentScreen?.screenId === "main"}
      onPress={() => openScreen({ screenId: "main" })}
    />
  );
}
