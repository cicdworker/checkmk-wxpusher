# Checkmk 主机与服务提醒 · WxPusher SPT

收到一条简短提醒，再回到 Checkmk 查看具体故障。适合单人管理的 Linux 监控站点。由 WxPusher 团队独立维护，AI 辅助开发和测试。使用 Checkmk 的自定义通知机制，需自行安装。

[WxPusher 官网](https://wxpusher.zjiecode.com/) · [Checkmk 通知脚本说明](https://docs.checkmk.com/latest/en/notifications.html) · [English](#english)

[手动通知没响，故障和恢复提醒会失效吗？](event_route.md) 用 11 组合成事件离线核对脚本的判断，看看哪些通知会被跳过。

## 收件效果

给一条服务规则设置可选编号 `R01` 后，手机上可能依次出现下面两条消息。

| Checkmk 事件 | 消息示例 |
| --- | --- |
| 服务出现问题 | `Checkmk service problem [R01]. Check the dashboard.` |
| 服务恢复 | `Checkmk service recovered [R01]. Check the dashboard.` |

只发送 `HOST` 或 `SERVICE` 的 `PROBLEM`、`RECOVERY` 事件。确认、维护时段、手动 `CUSTOM` 等事件跳过。主机名、状态原文、检查输出、联系人和链接均不进入消息。可从收件时间、事件类型和编号推断部分监控活动，请先确认适合你的环境。

**一个站点只发给一个固定收件人。** 每次符合条件的脚本调用都会尝试向该站点同一个 SPT 发送，脚本不会根据联系人路由，也不合并消息。请在可信的单人测试站点使用，仅匹配一个授权联系人。多个联系人、重叠规则、重试或周期性提醒均可能造成重复收件。不支持批量通知。

## 安装

需要 Linux、可执行的 `/usr/bin/python3`（3.9 或更高版本）、系统 CA 和直连 WxPusher 的 HTTPS 权限。仅使用 Python 标准库。脚本每次最多请求一次，套接字超时为 8 秒，整次调用可能耗时更长。

1. 下载并审阅 `wxpusher_spt`。若从发布页下载，连同 `SHA256SUMS` 放进空目录并运行 `sha256sum -c SHA256SUMS`。源码目录可运行 `python3 -B -m unittest -v test_wxpusher_spt`。测试使用临时文件和模拟 HTTPS，完全离线。
2. 以 Checkmk 站点用户安装在实际执行通知的站点。先确认 `OMD_ROOT` 是自己的站点目录，且目标位置无同名脚本。以下命令从下载目录执行，遇到已有文件会停止。

```sh
(
  set -eu
  : "${OMD_ROOT:?use the Checkmk site shell}"
  dest="$OMD_ROOT/local/share/check_mk/notifications"
  mkdir -p "$dest"
  test ! -e "$dest/wxpusher_spt" && test ! -L "$dest/wxpusher_spt" || exit 1
  install -m 700 wxpusher_spt "$dest/wxpusher_spt"
)
```

3. 从 [WxPusher 获取接收端](https://wxpusher.zjiecode.com/?utm_source=github&utm_medium=integration&utm_campaign=checkmk-event-202612&utm_content=home)，在 App 的「我的 → SPT」查看[个人令牌](https://wxpusher.zjiecode.com/docs/spt.html)。持有令牌即可向该账号发送消息。请用私密方式将它保存至 `$OMD_ROOT/.wxpusher-spt`，先以站点用户设置 `umask 077`，在可信目录中使用仅本人可读写的文件。请事先确认站点备份、快照和共享策略允许存放此令牌。
4. 文件仅写单个完整的 `SPT_` 令牌，后缀限英文字母、数字、下划线和连字符，末尾可有一个换行。文件最多 512 字节，由站点用户持有，权限只接受 `0400` 或 `0600`，不接受软链接或多重硬链接。令牌不可写进命令行、规则参数、日志、截图或仓库。

## 验证与复用

先在自己的隔离测试站点验证。以下命令直接调用本地脚本，不会改变监控状态。第一条跳过，**第二条和第三条分别尝试发送一条真实通知**，请仅在确认收件人后执行。

```sh
hook="${OMD_ROOT:?}/local/share/check_mk/notifications/wxpusher_spt"
NOTIFY_NOTIFICATIONTYPE=CUSTOM "$hook"
NOTIFY_WHAT=SERVICE NOTIFY_NOTIFICATIONTYPE=PROBLEM NOTIFY_PARAMETER_1=R01 "$hook"
NOTIFY_WHAT=SERVICE NOTIFY_NOTIFICATIONTYPE=RECOVERY NOTIFY_PARAMETER_1=R01 "$hook"
```

核对客户端消息列表中的时间、编号和事件。直接调用只能验证脚本及收件链路。接着在 Checkmk 新建一条范围仅含测试对象和单个联系人的通知规则，使用 **WxPusher SPT (single recipient)**，关闭批量通知，选择问题与恢复事件，按站点流程激活更改。

参数可留空或只填 `R00` 到 `R99` 中的一个编号，对应 `NOTIFY_PARAMETER_1`。把编号与告警范围的对照表留在本地。按 [Checkmk 手册第 8 章](https://docs.checkmk.com/latest/en/notifications.html) 用隔离对象验证问题与恢复都能触发，再按需要扩大匹配范围。保留原有通知渠道。停用时先移除或禁用该规则并激活更改，确认没有规则依赖这些文件后再清理。

## 脚本退出码

| 退出码 | 含义与处理 |
| --- | --- |
| 0 | 跳过非目标事件，或 HTTP 200 且响应顶层和唯一目标的整数 `code` 都为 `1000`，若有 `success` 也须为真。受理与设备收件是两个步骤。 |
| 1 | 连接异常、超时、HTTP 408、429 或 5xx。若站点支持并配置可追踪通知，Checkmk 可能重试。超时也可能已受理，重放前先核对客户端。 |
| 2 | 配置错误、证书验证失败、重定向、其他非 200 响应、接口拒绝、响应异常等。按最终失败处理，先排查再决定是否重放。 |

脚本只输出固定状态提示，不打印令牌或接口响应。请求使用 [极简推送 JSON 接口](https://wxpusher.zjiecode.com/docs/#/?id=spt)，不跟随重定向。实际重试和历史记录取决于 Checkmk 版本、监控核心和站点设置。当前验证限于合成事件和模拟传输，未在运行中的 Checkmk 站点或真实设备上测试。

## English

This independent Checkmk notification method is maintained by the WxPusher team with AI assistance. It sends a short fixed host or service message only for `PROBLEM` and `RECOVERY`. Check output, host names and contact details stay out of the payload. Timing, event class and the optional rule number still reveal monitoring activity.

1. Use a trusted, single-user Linux test site with Python 3.9+ at `/usr/bin/python3`, system CA certificates and direct HTTPS access. Review the script and run `python3 -B -m unittest -v test_wxpusher_spt` from a writable source checkout. Tests use synthetic fixtures and mocked HTTPS only.
2. As the site user, follow the first shell block to install the executable under `$OMD_ROOT/local/share/check_mk/notifications/`. Use the site that executes notifications.
3. Get a [personal SPT](https://wxpusher.zjiecode.com/docs/spt.html) from your WxPusher app. Store a single token in `$OMD_ROOT/.wxpusher-spt`, owned by the site user with mode 0400 or 0600. Use a private regular file of at most 512 bytes, with no links or extra lines. Keep it out of shell history, rule parameters, logs and repositories. Review backup access first.
4. The second shell block skips `CUSTOM` and attempts **two real sends** for the test problem and recovery. Confirm both in your client. Then make a narrow test rule with one contact, both events, **WxPusher SPT (single recipient)** and no bulking. Leave the parameters blank or use a single anonymous label from `R00` to `R99`. Activate changes and verify with an isolated test object before wider use.
5. All matching calls use the same recipient regardless of contact. Additional contacts, overlapping rules and retries can duplicate alerts. Exit 0 means skipped or accepted, 1 signals a transient failure, 2 a final failure. Check receipt before replaying. Keep another alert channel active. Disable the rule before removing the files.

No live Checkmk instance or device delivery was tested. See the [Checkmk manual](https://docs.checkmk.com/latest/en/notifications.html) for notification script parameters and traceable delivery.
