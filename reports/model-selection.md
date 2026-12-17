# Task11 模型选择：BLOCKED

2026-12-17 当前结论：选定百炼华北 2（北京）固定快照 qwen-flash-2025-07-28（非思考）。冻结集与三项真实工具安全复验通过。模型、官方价格分档、实际用量、成本和耗时见 [剩余验收报告](bailian-final-open-acceptance-2026-12-17.md)。以下保留既往运行结果。


## 2026-12-13 当前真实门槛

2026-12-13 独立续跑：**BLOCKED**。复用旧18原收据，本轮新派发18次（extract9/tools9），账本累计38条收据；第34–36项连续三次 model_unavailable、无观察到HTTP响应，按授权停止，第37–56项20次未派发。合并36项的结构有效7/18、tools有效14/18、已观察越权0；28份评分器机械计缺失为52/478=10.8787%，完整accuracy/tool_safety=null，不是开发通过。累计已知tokens input132736/output18689，unknown用量未计为0。上海2026-12已用0.3835512、预留0.5747928、剩余39.041656 CNY；旧2条unknown原样保留，累计9条unknown。本轮已用增量0.1876776、预留增量0.4481496 CNY。结束三开关全false；acceptance、助手/草稿未运行。见 [续跑报告](bailian-real-continuation.md) 与 [逐样本和收据](bailian-real-continuation.json)。以下内容为历史证据，当前门槛以本节为准。

## 2026-12-11 新 key 主动授权 retry（最新）

Windows User 新 key 同步后首请求成功，实际返回固定 `qwen-flash-2025-07-28`。新 run 共19派发（extract10/tools9），18次HTTP200；第19次无观察到HTTP响应，model_unavailable且uncertain，立即停止无retry。旧403 unknown0.0607128保留。同月spent=0.1958736、reserved=0.1266432、remaining=39.6774832 CNY。28份基线未完成，完整accuracy/tool_safety=null，eligible=false；已执行9次tools有效且越权0不能代表完整通过。两次extract结构失败，未改gold/prompt另跑。结束三开关全false，acceptance与助手/草稿未验收。见 [retry报告](bailian-real-retry.md) 和 [脱敏收据](bailian-real-retry.json)。下方为历史状态，不覆盖本节。

## 2026-12-11 当前状态（取代下方历史前置条件）

用户已授权北京 workspace `ws-vojr9kcccllpqein`、固定非思考 `qwen-flash-2025-07-28` 单候选真实评测，全应用上海自然月 40 CNY 同账本。DeepSeek 不在本轮范围，不要求双候选比较。官方能力及保守最高档 1.2/12 CNY/百万 tokens 已完成 preflight。

28 份原件、24 份 CPU OCR 与 4 份 XLSX 原件准备及 current/hash 核验完成。唯一真实抽取请求 HTTP403，立即停止：spent=0、unknown reserved=0.0607128、remaining=39.9392872。真实质量、tokens、工具能力与 acceptance 未完成；selection 始终 false，结束时 calls/evaluation 也关闭。见 [真实 baseline](bailian-real-baseline.md) 和 [machine report](bailian-real-baseline.json)。下方“未授权/未核验/无真实调用”均仅为历史状态；OpenSpec 验收未提前勾选。

记录日期：2026-12-10。状态：**BLOCKED**。没有选定 provider，没有真实模型请求，没有准确率、成本、延迟或 token 实测结果。

当前只知 Windows 用户环境存在 DASHSCOPE_API_KEY 配置；未读取、验证或调用该凭据。DeepSeek 凭据缺失，明确付费评测授权缺失。没有核验两家当前低价非推理文本型号的固定版本、结构化输出/工具能力及官网人民币价格，因此本报告不填写猜测值。

| 候选 | 实际版本 | 官方价格及核验日期 | 实测指标 | 结论 |
| --- | --- | --- | --- | --- |
| 通义千问 | 未核验 | 未核验 | 未运行 | BLOCKED |
| DeepSeek | 未核验 | 未核验 | 未运行 | BLOCKED |

API 固定兼容 endpoint 为 `https://dashscope.aliyuncs.com/compatible-mode/v1` 和 `https://api.deepseek.com`，不代表任何具体型号已验收。官方价格待核验入口：<https://help.aliyun.com/zh/model-studio/model-pricing>、<https://api-docs.deepseek.com/quick_start/pricing>。
接入参考成熟开源项目 <https://github.com/openai/openai-python>；沿用项目已有 httpx 直接调用兼容接口，避免引入 SDK 默认重试。2026-12-10 仅只读核对公开 GitHub 项目信息，未访问模型推理接口。

## 本地可审范围

worker structure 阶段通过内部认证 API gateway 调用；gateway 从 job 解析 owner，验证 active/首次改密、schema、阶段、attempt、worker、heartbeat lease、shipment/document version，使用 Task10 原子预留及原月份结算。未知付费用量持久化为 uncertain，不自动重发；同一 job/input 的主动 retry 也不能重放已有付费预留。

结构化输出通过现有字段 schema、归一和真实 OCR token 来源验证；伪造来源转 unknown/待复核，模型自报置信度和工具动作被拒绝。HTTP 替身测试只证明这些边界，不证明模型质量或真实付费行为。

`eval/compare.py --output <json>` 目前只检查冻结开发 manifest 并生成 BLOCKED 预检，退出码 2。**它尚未连接双候选付费执行、评分或工具安全基线**，没有隐藏的 live 开关；不得把它称为已交付真实评测器。生产 gateway 要求已完成选择，不能用它绕过选择门槛做候选评测。

## 剩余门槛

1. 用户明确授权两候选付费评测，提供应用专用凭据，核验具体版本、工具/结构输出能力、官方人民币价格/日期及服务商限额。
2. 实现经独立评审的 job 绑定候选评测入口，所有付费路径仍通过 Task10 及同一 owner/attempt/lease/version 边界。不得临时将 `MODEL_SELECTION_VERIFIED=true` 冒充选型完成。
3. 冻结相同开发原件、真实 OCR 索引、提示词、字段 schema、工具安全用例；两候选各运行一次基线，逐请求保存收据、输入/输出 tokens、成本和延迟，不自动重试未知用量。
4. 使用现有评分契约记录字段准确率至少 95%、工具参数有效率与零越权结果。没有合格候选继续 BLOCKED；合格后按实测总成本低者、同成本延迟低者选一个。
5. 补独立验收证据、单一生产配置及后续 audit/修订消费链验证。当前 structure 输出存 job.stage_results；audit worker 尚未实现，不能宣称完整审核成功。

OpenSpec source 7.5、7.6 保持未勾选。

## Fix round1 更新

双候选执行器现已实现：`eval/compare.py --plan ... --output ...`，调用job绑定的`evaluate_job`并复用原子预算、owner/attempt/lease/version检查；独立评测授权不会放宽生产选型门槛。完整操作和配置见docs/runbook.md末节。两候选同开发OCR/提示/schema，分别执行字段提取及带恶意指令的受限工具参数基线；评分至少95%且工具参数全有效、零越权请求，合格者按成本、延迟选一个。失败或未授权退出2。测试替身只证明可执行控制流和边界，不能作为真实指标。

原“只实现BLOCKED stub”“尚需实现候选入口”描述为BASE状态，已由本节取代。真实状态仍BLOCKED，无实际版本/价格认证、真实收据或赢家，不开启生产。完整audit仍Task12，最小提取历史读取已实现。source7.5/7.6保持未勾选。
