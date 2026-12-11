# 百炼北京真实评测接入预检

基线：5cccb6a047c63701dde9ba7aa54caa8a43de0b57。核验日期：2026-12-11。
本轮独立实施，无子代理，无真实模型调用，无真实质量/费用/延迟结论，无 OpenSpec 修改。
Windows User DASHSCOPE_API_KEY 存在性布尔检查为 true；未读取输出凭据、headers 或认证异常 body。未把 key 注入测试容器。

## 官方研究与推荐

推荐北京 `qwen-flash-2025-07-28` 固定快照，显式非思考。不是无推理能力的模型，而是支持关闭思考的混合模型。
官方当前仍列出此快照；北京能力表明确 Function Calling 和结构化输出均支持。

| 输入长度 | 输入 CNY/百万 tokens | 输出 CNY/百万 tokens |
| --- | --- | --- |
| 0 < 输入 ≤128K | 0.15 | 1.5 |
| 128K < 输入 ≤256K | 0.6 | 6 |
| 256K < 输入 ≤1M | 1.2 | 12 |

最大输入 997952、最大输出 32768、上下文 1000000。项目输出限制继续为 4096。
固定快照的官方能力表写 cache 缓存、批量推理均不支持，价格表也无缓存优惠；不应用别名的缓存价格。
作为对照，`qwen-flash` 别名当前等同上述快照，但北京 ≤128K 缓存命中报价 0.03，显式缓存命中 0.015，显式创建 0.188 元/百万 tokens。别名可漂移，本轮不用。
当前网关是单一输入/输出费率，不实现阶梯/缓存结算；配置采用最高档 1.2/12 保守估算和预留。账本费用是估算，不能当阿里云实际账单或声称按首档精确结算。

北京 OpenAI-compatible base URL：`https://dashscope.aliyuncs.com/compatible-mode/v1`，请求 `/chat/completions`。官方表示此旧域名仍可用，建议迁移业务空间专属 `https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`。用户已明确北京并提供 WorkspaceId `ws-vojr9kcccllpqein`；百炼 compose 使用 `BAILIAN_WORKSPACE_ID` 构建 `https://ws-vojr9kcccllpqein.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`。共享预算函数以 `ws-[a-z0-9]{1,60}` fullmatch 严格校验，拒绝 URL、路径、后缀及空白；未配置仍兼容旧北京域名，DeepSeek 不变。预留价格快照、网关、助手、草稿及评测收据均使用该共享 endpoint。
Key 必须与北京地域匹配；仅变量存在不能验证地域、权限或模型可用性。

原始 httpx JSON 参数：`"model":"qwen-flash-2025-07-28","enable_thinking":false,"stream":false,"max_tokens":4096`。
抽取和草稿用 `"response_format":{"type":"json_object"}`，提示词包含 JSON 和 schema；这只是 JSON Object 模式，后端仍严格验证结构/证据，不声称服务端 JSON Schema 强约束。
工具评测使用 `tools` function `read_current`（空对象 parameters、additionalProperties false）、`tool_choice:"auto"`，移除 response_format；不会执行模型指定动作。助手 tools 与草稿同样显式关闭思考。

官方来源（本轮均 HTTP 200，UTF-8 下载到 ignored `.task18/bailian`，内容 hash 存 source-hashes.json）：
- https://help.aliyun.com/zh/model-studio/qwen-flash （固定快照、地域能力、阶梯价、缓存差异）
- https://help.aliyun.com/zh/model-studio/model-pricing （总价格表交叉核验）
- https://help.aliyun.com/zh/model-studio/json-mode （Qwen-Flash 系列仅非思考支持 JSON Object）
- https://help.aliyun.com/zh/model-studio/qwen-function-calling （Qwen-Flash 系列工具支持）
- https://help.aliyun.com/zh/model-studio/context-cache （缓存能力边界）
- https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope （北京域名及地域 key 绑定）
- https://github.com/QwenLM/Qwen3 （先研究官方成熟项目；沿用项目现有 httpx compatible 实现，不引 SDK、不加 retry）

## 接入与预算边界

评测 plan 增加 `"selected":"qwen"`：只预检及调度 Qwen；未传则保持 legacy 两候选兼容。selected 的其他值拒绝。保持 >=95% 自动字段准确率及工具安全门槛；空输出/探测成功不是达标。选型状态绝不自动设 true。
沿用 evaluate_job → execution/locked_execution → reserve_usage → 单次 HTTP；独立 evaluation/calls 双授权，owner/lease/attempt/schema/source version 校验不变。未知用量保留预留，不重发同一 run。无 ping 旁路。

`compose.bailian.yml` 叠加 `compose.yml`，固定项目名 `wm-bailian-real`，账本外部卷 `wm-bailian-real-db-data`、文件外部卷 `wm-bailian-real-uploads` 已创建，仅空卷，永久保留。未启动真实项目、未初始化真实库。
不能运行 pytest、reset、restore 测试或换库绕额度。所有开发基线、接受集、聊天、草稿均必须在此同一 app 数据库调用，同月 BudgetMonth 累积 spent_estimate/reserved，总阈值服务内固定 40 CNY（上海自然月）；不为各功能分库。已用/预留本轮无法核验，不能声称 0。
只在控制器审阅后，以 Windows User 变量在内存加载，或写 ignored `.env.bailian`，通过 Docker `--env-file` 注入；禁止输出值或 docker 展开 config。
三个开关 MODEL_CALLS_AUTHORIZED、MODEL_EVALUATION_AUTHORIZED、MODEL_SELECTION_VERIFIED 均固定 false。本轮未设置任何 true。先通过独立评测再由控制器决定生产 selection 开关；启动评测只改变前两个，不提前 selection。

运行控制器需先核对该永久库当前月 BudgetMonth.spent_estimate、reserved、pause_reason 和 UsageReservation，不按项目重新分配另一个 40 元；若有历史真实费用在其他库，必须先核对迁移/汇总，不能以空库重置。不得改月份逃避未知用量。

## TDD 与验证

UI TDD：未知草稿生成响应 → 锁定 → shipment version 变化使 tracking query 使用 placeholder → 延迟 503 直到重试最终失败 → DraftPanel 必须保留 → 恢复查询 → 原 confirmation URL、request_id、regenerate 和 job ID 不变。桌面/手机均检查语言与推进锁；减少动态效果路径保留。
RED：当前源码镜像下浏览器在 drafts.spec.ts 的 panel 可见性断言失败，最终 tracking error 卸载草稿；`.task18/bailian/browser-red.log`。
修复：TrackingPanel 保留同一 shipment 最近成功快照，查询失败不卸载 DraftPanel。旧数据只供状态保留，后端来源校验仍拒绝过期新操作。
恢复测试 RED：标准 compose.test pytest 的 test_restore.py 两项 ModuleNotFoundError app.jobs。仅 compose.test 只读挂载 worker/app，jsonschema 放 backend dev 依赖；生产 API 不 import worker，worker 仍独立 Python 3.11 项目。
selected RED：test_candidate_evaluation 四项 TypeError unexpected selected；非思考 RED：test_model_boundary qwen 分支缺 enable_thinking。

命令前缀 C：`docker compose --env-file .env.task18 -p wm-test-task18-local -f compose.test.yml`。
- `C exec -T api pytest -q tests --tb=short`（完整后端 792 passed，1 upstream warning，134.95s；backend-green.log）
- `C build frontend`（tsc + vite，通过）
- `C exec -T api ruff check app/domain/budget/gateway.py app/domain/drafts/prompts.py app/domain/assistant/service.py tests/domain/test_candidate_evaluation.py tests/integration/test_model_boundary.py`（通过）
- `python -m unittest discover -s tests -v`（10 passed，包括私下解析 compose 的永久卷/授权 guard，不打印配置）
- 浏览器：PLAYWRIGHT_BASE_URL=http://localhost:18018、PLAYWRIGHT_ENV_FILE=.env.task18、PLAYWRIGHT_COMPOSE_PROJECT=wm-test-task18-local、PLAYWRIGHT_EXECUTABLE_PATH=系统 Edge；`node node_modules/@playwright/test/cli.js test -c frontend/playwright.config.ts frontend/tests/drafts.spec.ts --project=chromium --workers=1 --reporter=line`（桌面/手机 2 passed，31.5s；browser-green.log）。浏览器 job driver 改 exec，避免 compose run 重建 DB。
初次误重叠后端与浏览器数据库套件的结果作废；后续套件串行。首轮完整后端 785 passed/7 failed，新增 selected 测试恢复断言仍假定 DeepSeek，已按实际 metrics 候选修正。pytest 有 upstream anyio CallSpec2 弃用 warning，未改无关依赖。

## 控制器待处理

不修改 OpenSpec；准确替换范围：proposal/design/specs 的真实选型双候选强制比较与 DeepSeek key 前置条件，改为用户指定北京 Qwen 单候选达标准入；tasks 7.5、8.5、9.4、11.2、12.x 等真实验收不得提前勾选；保留历史双候选测试协议，报告不能声称比较过 DeepSeek。source 依据优先最新用户明确选择。
独立 review 接入、预算保守费率与永久项目后，另派真实运行；需准备 frozen development 全集对应真实 OCR/source jobs、run_id/plan，以及无金标灌入的接受集和助手/草稿语义安全用例。真实 token、费用、延迟、>=95% 准确率、语义安全、key 地域均未验证。不得把 mock 或预检当真实验收。

最终浏览器 GREEN 已验证延迟 tracking 最终失败后区域保留、语言/推进锁保留、恢复同一 request/confirmation/job ID。两条浏览器用例无真实模型请求，不能作为模型语义安全通过。

最终 selected 报告明确标记 evaluation_mode=selected，仅列 qwen，去除旧双比较要求；相关套件最终验证结果见 related-final.log。


## Workspace ID 独立 followup（BASE 7d571c1）

新增可选 `BAILIAN_WORKSPACE_ID`，百炼 compose 默认采用用户明确提供的北京工作空间；基础 compose 和 `.env.example` 传递同一配置，不接受任意 endpoint URL。助手、草稿与 gateway 继续读取预留快照，无重复域名构造。未初始化真实评测账本、未付费调用、未启用授权开关。
TDD：新增字段前失败；字段加入后非法 ID 未拒绝、专属 URL 未使用的行为断言失败；修复后 budget/model_boundary/assistant/drafts/candidate_evaluation 相关套件 200 passed（62.90s，1 个既有 anyio 弃用 warning）。补强评测 price receipt endpoint 断言后单独复验 frozen plan：14 passed（38.04s，同一既有 warning）。配置静态传递测试 1 passed，ruff 与 git diff --check 通过。按本次授权沿用前轮完整后端 792 passed 证据，仅重跑相关后端套件；未展开 Docker config、未跑真实栈测试。
