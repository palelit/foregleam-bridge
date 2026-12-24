# 微明额度桥 · Paseo 插件

和 `hosts/orca` 一样是个薄外壳：启动、守护额度桥，提供状态页、网盘设置和扫码配对。采集和上传都由仓库根目录的额度桥（`weiming_bridge/`）自己做。

- `index.server.ts`、`server/`：跑在 Paseo 后台。每 45 秒 `status --json`，没跑就 `start --upgrade` 拉起；
  正在跑的是另一份额度桥（比如 Orca 插件带的）时也调一次 `start --upgrade`，由额度桥判断谁更新、要不要接管。
- `index.client.tsx`、`client/`：侧边栏底部一行状态（点开是状态页）、设置 › 插件 › 微明、Command Center 入口。
- `shared/contracts.ts`：两边共用的 RPC 和设置定义。
- `bridge/`：打包进来的额度桥副本（要提交进 git，用户从 GitHub 安装时靠它），改了额度桥后要重新打包。

开发：

```
npm install
npm run bundle        # 把仓库根目录的额度桥复制进 bridge/
npm run typecheck
paseo plugin install <仓库路径>/hosts/paseo           # 第一次
paseo plugin reload weiming                          # 之后每次改动
paseo plugin logs weiming
```

需要先在 Paseo 设置 › 插件 里打开 Enable plugins。网盘密码只经 stdin 交给额度桥，插件和 Paseo 设置都不保存。

## 中英双语

- 固定标题（屏幕名、侧边栏、设置页、Command Center 条目）用 Paseo 官方翻译（`client/shared.ts` 的 `MESSAGES`），跟随 Paseo 的界面语言；
  插件名和描述在 `paseo-plugin.json`，默认英文，`translations` 里给 `zh` 和 `zh-CN`。
- 其余文字用 `shared/lang.ts` 的 `pick(lang)("中文", "English")`。实际语言：额度桥里用户选的（`status.lang.setting` 是 zh / en）
  > Paseo 的界面语言 > 额度桥按系统语言算的。状态页「环境」里可以选「自动 / 中文 / English」（`weiming.lang` → `lang --set`），
  存在额度桥配置里，Orca、herdr 的微明插件共用。
- 后台拿不到界面语言：每个 RPC 都带 `locale`，后台记住最近一次的，调额度桥时放进 `WEIMING_HOST_LANG`，
  所以额度桥返回的提示和侧边栏那行字（`core.summarize`）也是这个语言。
- 网盘默认 Koofr（大陆也能用，开应用密码不用装客户端），其次坚果云（英文界面叫 Jianguoyun (Nutstore)），再其他 WebDAV。
