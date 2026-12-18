# Task 6 实施报告

状态：DONE（提交SHA见Git历史及交付消息）。基线 `8ffad47`。独立实施，无子代理；仅 Task6 测试项目 `wm-test-task6` / `127.0.0.1:18006`，未操作其他项目或删除卷。读取交接、权威 shipment-monitoring/spec.md 和 design §7；复核 GitHub 固定上游 a79cf1cd4c4b3884b24a9361844726736ae423fb 原始API文件 HTTP200，沿用现有SQLModel/FastAPI/React模式，无新增依赖。

## 交付

- 新迁移 a617de890001，metadata/API注册，精确 timestamptz UTC时钟/事件/预警/请求；已有任务补独立时钟。上海显示不依赖浏览器时区。
- `advance_demo`、`get_tracking` 与可信 `record_events` 同owner校验，admin无旁路；User→Shipment一致锁序，读持FOR SHARE，推进与预警/请求原子提交。
- 正整数1–720小时；同任务request_id不重复加时，不同小时复用409；重试返回当前视图，不能回到旧快照。事件UUID去重、冲突拒绝改写、限制本任务包裹，仅可见时间进入公共DTO。
- demo-v1明确受阻/失败、当前有效渠道上限严格超时、严格>72小时无更新；正常清关无直接异常；预警有级别、原因、依据、触发/更新时间、规则/版本。每包每规则部分唯一索引，恢复关单、二次异常新轮、送达关闭全部并保留历史；大步推进不遗漏中间已报告异常。
- 无选择/报价输入或规则过期明确不可计算延误，保留既有预警及报价选择历史；不默认渠道。
- 四份两包裹真实合成事件时间表，每次复制全新UUID/独立demo_now；源只读hash验证。Task3改为稳定Package原位更新，禁止删除/替换已有轨迹包裹409；修改/推进交错不丢事件。
- 案例选择→报价→选渠道→推进→预警→恢复→二次异常→全部送达；UI模拟标识、上海时间、依据/级别/规则、44px/16px、transform/opacity退出与reduced-motion；OpenAPI实际生成client。
- runbook补阶段一说明。源5.1–5.3已勾选；3.3审核失效仍pending。本任务不调用模型，不提供假AI通知或草稿。

## 真实 RED → GREEN

测试前已在独立PostgreSQL完成旧迁移，不以环境错误充当RED。

1. `docker compose --env-file .env.task6 -p wm-test-task6 -f compose.test.yml run --rm api uv run pytest tests/domain/test_tracking.py -q`
   RED：`15 failed, 1 warning in 4.20s`，主要 `ModuleNotFoundError: No module named 'app.domain.tracking'`，以及新case尚未支持。
2. 初实现：`2 failed, 13 passed`。两失败为测试错误地把“两包各两轮”合计写成2；改为每包断言两轮，未放松业务要求。
3. 补事件去重用例RED：`1 failed, 16 passed`，`replay.tracking_version == added.tracking_version` 实际3 != 2；修复重复事件不增加版本。
4. Task3–6相关：`127 passed, 1 warning in 8.36s`。
5. 新增读锁、推进/编辑交错、提交失败回滚：Task6 `20 passed, 1 warning in 6.56s`。这些补充验证已有实现，未声称其单独RED。
6. 最终完整后端 `uv run pytest -q --tb=short`：`212 passed, 1 warning in 25.06s`。警告为既有AnyIO/pytest CallSpec2弃用。
7. 浏览器RED：真实Edge/真实API，正常案例测试等待 `复制正常运输案例` 超时（按钮尚不存在）。实现后八场景 `8 passed (19.8s)`。
8. 完整真实浏览器：`node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts --project chromium --no-deps --reporter line --workers 1`，基址18006：`22 passed (1.0m)`。覆盖Task2–6及侧栏；四案例各桌面/390px reduced-motion。
9. 再补UI第一轮恢复→第二轮异常断言：`8 passed (21.7s)`。Node NO_COLOR/FORCE_COLOR警告无失败。

## 构建、静态检查与持久化

- Compose build frontend：冻结依赖，`tsc -p tsconfig.build.json && vite build` 成功（2609 modules），无类型错误。
- Compose build api成功；首次构建PyPI hatchling TLS失败，先复用本机Task5依赖镜像完成RED，随后真实重建成功，无修改Dockerfile/锁。
- 变更Python文件ruff通过；新增前端文件使用容器内既有Biome格式化，本机缺Windows二进制不改依赖。生成client仅去空白行尾空格。
- `config --quiet`通过；规划unittest `Ran 3 tests ... OK`；`openspec validate build-logistics-agent-demo --strict` valid。
- 可复现持久化工具 `python -m tests.utils.tracking_persistence prepare/verify`：prepare独立账号与两包延误、4条活动预警、报价选择及幂等请求，随后实际 `restart db api frontend`。输出：
  `PREPARED: 2 packages, 4 active alerts, quote selection and idempotent request`
  `VERIFIED: identical tracking/shipment/quotes after DB/API/frontend restart; request replay unchanged`
- DB/API健康，前端18006可访问；ignored `.env.task6`不提交、不打印secret。

## 自审与边界

作者独立自审，无外部reviewer，自审弱于独立评审。检查了owner/admin、跨用户UUID、稳定包裹、quote stale、可见时间、唯一active、72小时精确边界、部分送达、恢复与第二轮、重复/并发推进、读一致性和提交失败回滚，未发现待修复的重要问题。

一次完整浏览器误与补充pytest重叠，后者清理账号导致前者4项失败并被中止；该轮未当作产品成功，重新初始化后顺序运行完整22项通过。未删除或重置任何用户卷。

范围裁定：重试幂等返回当前聚合而非历史响应；带轨迹包裹删除明确拒绝；失效渠道不隐式关闭历史延误。助手尚未实现，其未来调用必须复用当前可见TrackingView；未声称已验证不存在的AI。通知/审核/真实承运商均属后续阶段，3.3审核保持pending。无已知未修复minor。

## Task6 两项 P2 修复（2026-12-09）

基线 `06adf39`，独立实施，无子代理。已阅读本报告及 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-6-review-result.md` 两项 P2、同目录 `task-6-brief.md`。根目录无同名 review，实际读取上述文件。复核既有开源基础 FastAPI full-stack-template 固定提交 `a79cf1cd4c4b3884b24a9361844726736ae423fb` 的 `backend/app/api/routes/items.py`，`Invoke-WebRequest -Method Head` 返回 HTTP200；本次复用本项目规则和 SQLModel，不增加依赖。

### 修复与验证目标

- `record_events` 只对新增且已可见事件涉及的包裹，重放事件时间、事件前一微秒、严格72小时和发运时效边界；复用原 `conditions`。事件顺序仍为 event_time/id，不引入通用事件引擎。
- 内存计算轮次，按 source 或覆盖原触发时刻匹配既有告警，原位保留 ID；先关闭应恢复的活动项并 flush，再补轮次，遵守 PostgreSQL 活动部分唯一索引。不删除历史，也不更新任何已记录 TrackingEvent。
- 清关受阻按放行/后续派送/送达恢复，派送失败按后续派送/送达恢复；无更新取后续首个更新，延误取送达。`closed_at` 使用恢复事件时间，`recovery_event_id` 不再使用最后一条扫描。推进路径也复用该定位。
- 重复补录提前返回，版本及轮次不变；仅未来事件入库不改变当前告警。沿用当前有效渠道判断，失效渠道不作为解除旧延误的证据，补录送达仍可关闭旧延误。

### 真实命令与结果

所有数据库测试均使用真实 PostgreSQL 18，限定 `--env-file .env.task6 -p wm-test-task6 -f compose.test.yml`；下列命令前缀统一为 `docker compose --env-file .env.task6 -p wm-test-task6 -f compose.test.yml run --rm api`。

1. 先增加9个回归，生产代码未改：`uv run pytest tests/domain/test_tracking.py -q -k 'late_events_replay or late_recovery_uses' --tb=short` → **9 failed, 20 deselected, 1 warning in 3.24s**。失败证据包含 `0 == 1`（丢失历史）、`1 == 2`（未拆轮）、第六天关闭而非第四天，以及恢复 UUID 指向第五天扫描。四组合覆盖第六天补第三天受阻/第四天放行，已有受阻补放行/第二次受阻，batch（逆序）与 incremental；并覆盖重复补录、未来放行过滤及后续推进。
2. 最小实现后 `uv run pytest tests/domain/test_tracking.py -q --tb=short` → **29 passed, 1 warning in 9.07s**。
3. 追加延误补送达与纯未来录入回归：`uv run pytest tests/domain/test_tracking.py -q -k late_delivery_closes --tb=short` → **1 failed, 29 deselected, 1 warning in 0.74s**。新发现纯未来输入会增加既有告警版本；修复为只有可见新增事件才触发重放。
4. 再跑 Task6 → **30 passed, 1 warning in 9.14s**。另在已有失效报价用例追加真实补扫描保留延误ID、补送达关闭对应延误的断言；该补充在下面两轮回归通过，未单独声称 RED。
5. `uv run pytest tests/domain/test_tracking.py tests/domain/test_quotes.py tests/domain/test_shipments.py tests/api/test_ownership.py -q --tb=short` → **140 passed, 1 warning in 12.66s**。
6. 仅对这两个 Python 文件运行 ruff format（容器额外挂本项目 backend 到 `/format` 可写），输出 **2 files reformatted**。格式化后 `uv run pytest -q --tb=short` → **222 passed, 1 warning in 28.77s**，无跳过、无失败。
7. 格式化后 `uv run ruff check app/domain/tracking/service.py tests/domain/test_tracking.py` → **All checks passed!**；`git diff --check` 通过。唯一警告为基线既有 AnyIO 导入 pytest CallSpec2 的弃用警告。

### 独立自审

已检查 record_events/advance_demo 的调用及条件规则；保持 owner 锁、事务提交、事件冲突409与不可改写、未来 DTO 过滤和活动唯一索引。新增测试检查真实历史数量、第一轮稳定ID、来源/触发时间、第二轮活动唯一、恢复事件ID及关闭时间，而非仅检查“不减少”；原有去重拒绝改写、大步推进、并发/回滚用例均在全量中通过。补录失效报价不误关延误的实际测试亦通过。

只改 service、相关测试和本报告；无迁移、依赖、前端或样例变更。未操作其他 Compose 项目，未删卷；`.env.task6` 经 `git check-ignore .env.task6` 确认 ignored，未 stage 或打印秘密。UI 无变，按要求未重复22项浏览器测试或 build。作者自审不等同独立外部评审；本次未验证尚未实现的助手或真实承运商接入。无已知未修复的本次两项 P2。

## Fixround2（2026-12-09）

基线 `c2c984633b82814f77e88d7ad5ed9f85f9241e94`，独立完成，无子代理。只读取第二轮发现、上节报告和 shipment-monitoring spec 及直接相关代码，未重复整历史。根目录无 `task-6-rereview1-result.md`，实际文件为 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-6-rereview1-result.md`。复核固定 GitHub 上游 FastAPI full-stack-template `a79cf1cd4c4b3884b24a9361844726736ae423fb/backend/app/api/routes/items.py` HEAD HTTP200，继续复用 SQLModel/FastAPI，无新依赖。

### 决定与修复

- 身份在包裹内精确绑定 `(rule, source_event_id, triggered_at)`。不再用时间覆盖关系抢用旧行，不再重写来源/触发。第五天 A 暂因第三天补录不再是独立轮时，保留 A 并标更正；第四天放行补齐后重新形成第五天轮，原位恢复 A，而第三至四天轮使用自己的 ID。
- spec 未定义被晚到事实推翻的旧推测如何表达。本次采用最小状态字段 `corrected_at`（演示时间）：非空表示原判断已被补录事实更正，不代表物流恢复；原 ID、来源、触发和既有恢复证据不删除。精确原轮重新成立时清除此当前更正标记并递增 version。它是当前更正状态，不是新增不可变审计事件流水；事件事实仍完整不可改写。没有扩展通用事件引擎。
- active 明确定义为 `closed_at IS NULL AND corrected_at IS NULL`；DTO、UI 和 PostgreSQL 部分唯一索引一致。no_update 的第一天扫描推翻第三天推测时，原项保留为已更正、无伪关闭时间，真实第四天轮独立。UI 灰色历史明确说明“已更正…不代表已恢复”，不计入活动项、不显示为已恢复。
- 新迁移 `a617de890002` 只加可空字段和更新索引，历史迁移未改，已有数据默认不更正；更正在下一次相关包裹重放时计算。若存在更正历史，降级明确报错，禁止静默丢更正后把历史重新激活。未声称能自动恢复旧版本已经改写丢失的身份信息。
- 沿用失效报价未知口径：无有效阈值不据此撤销延误；送达仍按真实事件关闭。保留重复补录提前返回、未来不可见过滤、锁与事务。

### 真实验证输出

以下 Compose 命令全部限定 `docker compose --env-file .env.task6 -p wm-test-task6 -f compose.test.yml`，无其他项目操作，无删卷。API 测试使用真实 PostgreSQL 18。

1. 新测试夹具复制遗漏唯一 ID，先后出现订单引用、item ID、allocation ID 唯一冲突；修正全部 ID 后才开始统计业务 RED。没有把这三次夹具错误冒充产品红灯。
2. 生产逻辑未改：`run --rm api uv run pytest tests/domain/test_tracking.py -q -k fixround2 --tb=short` → **2 failed, 30 deselected, 1 warning in 1.01s**。early_scan 失败于 `closed_at >= triggered_at`；blocked_identity 失败于 A 的 `source_event_id` 与原来源不等。两项均为实际 DB 断言失败。
3. `run --rm api uv run alembic upgrade head` → **Running upgrade a617de890001 -> a617de890002**。一次本机编辑脚本因默认 GBK 解码失败，未写入文件；改显式 UTF-8 后应用修复。
4. 首次修复运行关键断言通过，但新测试误要求纯未来入库整份 DTO 不变；既有约定是 tracking_version 可增加。改为严格断言 alerts/events 不变、未来 UUID 不暴露、重复返回相同当前视图；没有更改生产未来事件逻辑。Task6 → **32 passed, 1 warning in 10.34s**。
5. 最终相关测试（补强 batch 也从已有 A 开始、逐项字面断言来源和日期后）：`run --rm api uv run pytest tests/domain/test_tracking.py tests/domain/test_quotes.py tests/domain/test_shipments.py tests/api/test_ownership.py -q --tb=short` → **142 passed, 1 warning in 13.74s**。覆盖两种补录方式真实轮次相同、A 暂更正后原位恢复、重复/future/普通恢复/失效报价旧回归。
6. 最终全后端：`run --rm api uv run pytest -q --tb=short` → **224 passed, 1 warning in 30.33s**，无失败、无跳过。唯一警告仍为既有 AnyIO CallSpec2 弃用。
7. 从实际 `http://127.0.0.1:18006/api/v1/openapi.json` 下载 OpenAPI，运行 `node ../node_modules/@hey-api/openapi-ts/bin/run.js` → **Done (4 files)**。第一次下载路径误写为 frontend/frontend，已改正后重新下载并生成；未把旧 schema 生成当作最终结果。仅 types.gen.ts 有实质更改，生成器空行尾空格已清理。
8. `build frontend` → **tsc -p tsconfig.build.json && vite build** 成功，**2609 modules transformed**。`up -d frontend` 重建本项目服务，健康。后端测试完成后顺序运行浏览器，避免账号清理交错。
9. 初始化 `run --rm api uv run python app/initial_data.py` 后，设置 `PLAYWRIGHT_BASE_URL=http://127.0.0.1:18006`、`PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`，执行 `node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts --project chromium --no-deps --reporter line --workers 1 --grep '阶段一 delayed'` → **2 passed (13.9s)**。桌面及390px reduced-motion，真实 API 登录/案例/推进；通过测试专用可信服务工具补第一天 scan（未增加公共注入路由），重载后断言更正项可见、active=false、不冒充恢复，后续全部送达仍通过。Node 有既有 NO_COLOR/FORCE_COLOR 提示。
10. 变更 Python 文件 `ruff check` → **All checks passed!**；`ruff format --check` → **6 files already formatted**；`git diff --check` 通过。初次 ruff 的循环闭包与 print 检查已修正。`.env.task6` ignored、未打印秘密、未暂存。未改依赖或锁文件。

### 自审与边界

作者独立自审，未使用独立 reviewer。核对精确匹配避免身份迁移、更正先 flush 后开轮遵守活动唯一索引、恢复定位不变、推进忽略已更正项、DTO/UI 对更正状态一致。新测试逐项检查第三至四天关闭轮、第四天无更新轮、第五天 A 来源/触发/ID，最终事实比较排除明确更正历史而不删除历史。分批可能多保留中间判断的更正记录，这是可追溯历史差异，真实有效轮次相同。

未重复完整22项浏览器（本次最小2项含新状态，且前端完整构建通过），未验证未来通知/助手。迁移未批量回写既有告警，也无法从已损坏行猜回原身份；本次修复保证从指定 BASE 的合法初始事实开始，后续补录不再产生这两项问题。无已知未修复的本轮两项 P2。提交 SHA 见交付消息及 Git 历史。
