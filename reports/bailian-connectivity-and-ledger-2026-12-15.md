# 百炼连接与十笔无回执对账 · 2026-12-15

Windows 宿主机直连 18/18 收到预期 HTTP 401。Docker 同期直连及现有代理各 9/12，直连失败发生在 TLS 握手，部分错误为 SSLEOFError。容器两条 IPv6 地址均无路由。IPv4 对照有成功批次，也在另一次故障窗口复现 TLS 失败，地址族调整不足以解释或消除全部问题。

Windows 回环转发由宿主机建立外部 TCP 连接，Docker 中的应用仍与百炼域名进行端到端 TLS 校验。正式网关配置下的无密钥 HEAD 30/30 均为 HTTP 401，最慢 0.512 秒。其他域名的 CONNECT 被拒绝。转发只绑定 127.0.0.1:47897，验证后已关闭。该路由的 HTTPX 重试为零。

后续获准运行时，从 Windows 启动以下脚本，实测容器以 `BAILIAN_WINDOWS_RELAY=true` 使用转发。工作空间 ID 应与容器配置一致。

```powershell
py -3.14 scripts/bailian_loopback_relay.py <workspace-id>
```

本地只读核对确认十笔均为 uncertain，合计预留 0.6566472 元。旧四笔只有 model_unavailable 类别，后来六笔记录为 ConnectError。当前探测只能验证连接状态，历史十笔缺少服务端请求标识，接收及计费尚需百炼侧记录。查清前保留账本、不重发、不执行原标准复测。

百炼华北 2（北京）同一业务空间、模型 `qwen-flash-2025-07-28`、同一 API Key ID 的查询窗口为 2026-12-15 12:27–12:33 和 12:39–12:43（北京时间）。本地对账材料在 `.task18/bailian-connectivity/`，包含十笔预留及前一时段 20 个已知服务端 Request ID。对账时应先剔除已知请求，只在可信证据能确定归属时结算预留。参见 [模型审计日志](https://help.aliyun.cn/zh/model-studio/model-log) 和 [账单明细](https://help.aliyun.com/zh/model-studio/bill-query-and-cost-management)。
