// 设置 › 插件 › 微明：自动拉起、局域网端口、Python 路径。存在 Paseo 后台的插件设置里（不含任何密码）。
// 文字跟随实际界面语言（额度桥里选的中文 / 英文，否则 Paseo 的语言）。
import type { PluginSurfaceProps } from "@getpaseo/plugin/client";
import { useSettings } from "@getpaseo/plugin/client";
import { SettingsInput, SettingsSection, SettingsSwitch } from "@getpaseo/plugin/client/ui";
import { useState } from "react";
import { Text, View } from "react-native";
import { bridgeSettings, type BridgeSettings } from "../shared/contracts";
import { useBridgeState } from "./shared";

export function WeimingSettings({ theme }: PluginSurfaceProps) {
  const settings = useSettings(bridgeSettings);
  const { t } = useBridgeState();
  const [portError, setPortError] = useState<string | null>(null);
  const muted = { color: theme.colors.foregroundMuted, fontSize: theme.fontSize?.sm ?? 12 };
  if (settings.status !== "ready") {
    return (
      <View style={{ padding: 16 }}>
        <Text style={muted}>{settings.status === "loading" ? t("读取中…", "Loading…") : t(`设置读不出来：${settings.error}`, `Could not read settings: ${settings.error}`)}</Text>
      </View>
    );
  }
  const { values, revision } = settings;
  const save = (patch: Partial<BridgeSettings>) => void settings.save({ ...values, ...patch }, revision);
  return (
    <View style={{ gap: 16 }}>
      <SettingsSection title={t("额度桥", "Bridge")}>
        <SettingsSwitch
          label={t("停了自动拉起", "Restart when stopped")}
          hint={t(
            "Paseo 运行期间每 45 秒检查一次额度桥，没在跑就重新启动（你点过「停止」的除外）。",
            "While Paseo runs, checks the bridge every 45 seconds and restarts it if it is not running (unless you pressed Stop).",
          )}
          value={values.autoRestart}
          onValueChange={(autoRestart) => save({ autoRestart })}
        />
        <SettingsInput
          label={t("Python 路径", "Python path")}
          hint={t(
            "留空就自动找（py -3、python、python3）。需要 3.9 以上并装好 cryptography。",
            "Leave empty to search automatically (py -3, python, python3). Needs 3.9 or later with cryptography installed.",
          )}
          initialValue={values.pythonPath}
          placeholder={t("自动", "Automatic")}
          onChangeText={(pythonPath) => save({ pythonPath: pythonPath.trim() })}
        />
      </SettingsSection>
      <SettingsSection title={t("局域网", "LAN")}>
        <SettingsSwitch
          label={t("开启局域网配对", "LAN pairing")}
          hint={t(
            "手机和电脑在同一 Wi-Fi 时也能直接取数据；只用网盘可以关掉。",
            "Lets the phone read data directly on the same Wi-Fi. Turn off if you only use the cloud drive.",
          )}
          value={values.lanEnabled}
          onValueChange={(lanEnabled) => save({ lanEnabled })}
        />
        <SettingsInput
          label={t("端口", "Port")}
          hint={t(
            "改了之后要在微明页面点「停止」再「启动」才生效，手机也要重新扫码。",
            "After changing it, press Stop and then Start on the Foregleam page, and scan the code again on the phone.",
          )}
          error={portError}
          initialValue={String(values.lanPort)}
          onChangeText={(text) => {
            const port = Number(text.trim());
            if (!Number.isInteger(port) || port < 1024 || port > 65535) {
              setPortError(t("填 1024 到 65535 之间的数字", "Enter a number from 1024 to 65535"));
              return;
            }
            setPortError(null);
            save({ lanPort: port });
          }}
        />
      </SettingsSection>
      {settings.saveError ? <Text style={{ color: theme.colors.statusDanger }}>{settings.saveError}</Text> : null}
    </View>
  );
}
