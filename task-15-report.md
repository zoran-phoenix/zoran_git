# Task15 确认式字段修改与原子失效

BASE `8d77f03`。独立实施，无子代理、无真实模型调用。Task15 API/生成客户端完成，source 10.2/10.3 已在测试通过后勾选；未实施或声明 Task16。独立 review 由控制器执行。

## 输入与裁定

已读 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/{task-15-brief,global-context}.md`（不在根目录）、权威 change design 第8节、ai-assistant/shipment-management/document-audit specs。未读全计划或巨大历史 ledger。Ruling：brief 的 Task13 save_revision 应为 Task12 `audits.service.save_revision`，以用户已裁定接口为准。Task14 真实门槛 pending 不阻塞本任务。

GitHub 实际读取参考：SQLAlchemy `examples/versioned_rows/versioned_update_old_row.py`（https://github.com/sqlalchemy/sqlalchemy/blob/main/examples/versioned_rows/versioned_update_old_row.py），Saleor `saleor/order/actions.py`（https://github.com/saleor/saleor/blob/main/saleor/order/actions.py）。另两个推测 Saleor 文件地址404，未据此编造参考。复用本库 SQLModel 行锁、Task13 owner→preflight 的一次事务结果保存思路、现有 Task3/12 业务服务，不添加依赖或通用 patch 引擎。

Ruling：先锁确认行的含义是成功状态判断先于过期/版本判断；实际锁序 owner→shipment→confirmation→document（后续服务重入已持有的 owner/shipment 锁），无先 confirmation 后争用 owner 的路径。preview 只写 PendingChange。不同确认在 owner/shipment 锁下串行检查源版本；成功重放仍复核 active、首改及 credential，然后返回持久化原结果。

## 实现与自审

- PendingChange 保存 owner、父任务、目标ID/类型/版本、提取 revision ID、严格 patch、完整前后业务快照、依赖失效范围、真实UTC创建及15分钟期限、稳定result_id及结果快照。
- `/pending-changes/preview` 与 `/pending-changes/confirm` 使用认证身份。confirm JSON仅 pending_change_id，额外patch/owner等422；无模型、聊天、UI或自动消费入口。未来所有助手修改工具必须复用这两个业务入口。
- 仅修改已有行的白名单业务字段。UUID键仅选择既有行，不能替换身份、SKU、装箱关联；数量与所有装箱数量在同一patch平衡更新。完整 ShipmentInput 验证后调用 update_shipment，Decimal字符串精确；显式null/缺值不补零。无变化422。
- document 绑定当前提取revision，只改规范字段原值/单位，保留原文证据，复用从 save_revision 抽出的 prepare_revision 做无写入归一和来源校验。confirm仍调用 save_revision；不直接写Document、不更新Shipment。
- Task3 update_shipment 与 Task12 save_revision 只新增 commit_now=False 参与外层事务的能力，默认行为保留；业务修订与确认result一次commit。失败向请求边界冒泡并回滚。报价/方案选择与审核继续使用现有依赖签名失效，不删历史。
- 自审检查了API→schema→ownership→锁→现有服务→commit→重放链；额外确认单证服务已有入口与PendingChange相互调用时没有反序。PG实际阻塞测试覆盖确认并发修订、报告读取、任务更新；相同确认只一个修订，同源不同确认只有一个成功。
- 本任务未遇到同一阻塞连续三次。迁移检查发现相邻报价时间类型既有漂移，仅报告，未改无关代码。作者为仓库既有 zoran <zoran_phoenix@163.com>。

## RED / GREEN 精确命令和结果

以下 `C` 严格表示 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`，无其他数据库项目或卷操作，DB套件串行。

1. RED：`C run --rm api uv run pytest tests/integration/test_pending_changes.py -q --tb=short` → `12 failed, 1 warning in 0.63s`，全部为 `ModuleNotFoundError: No module named 'app.domain.assistant'`，环境和PG正常，接口缺失为预期红灯。
2. 首轮GREEN同命令 → `12 passed, 3 warnings in 0.45s`。两个新增警告来自失效预览候选错误地用dict替换嵌套DTO，后续修复移除。
3. 扩展失效/身份测试RED同命令 → `2 failed, 17 passed, 9 warnings in 1.50s`。失效范围误报审核（真实实现错误）和credential用例未保持旧身份（Session rollback过期fixture导致自动重读，测试设置错误）。修正DTO及将旧actor detach后，同命令 → `19 passed, 1 warning in 1.28s`。
4. 扩展边界同命令 → `29 passed, 1 warning in 1.71s`。覆盖原子回滚、多商品平衡数量、demo时间独立、嵌套extra/未知行/缺值/原值非法和revision绑定。此批补充用例首次运行即通过，不宣称它们逐项取得过独立RED。
5. 受影响回归：`C run --rm api uv run pytest tests/integration/test_pending_changes.py tests/domain/test_shipments.py tests/domain/test_quotes.py tests/domain/test_audits.py tests/domain/test_audit_concurrency.py tests/api/test_credential_concurrency.py tests/api/test_credential_lock_order.py tests/integration/test_imports.py tests/integration/test_model_boundary.py -q --tb=short` → `329 passed, 1 warning in 47.83s`。
6. 增补真实PG锁顺序测试后Task15最终同第1命令 → `32 passed, 1 warning in 2.02s`。独立Session/线程/屏障，statement/lock/future超时；pg_blocking_pids确认竞争请求实际等待owner锁，放行后完成。
7. backend全量（只运行一次）：`C run --rm api uv run pytest -q --tb=short` → `705 passed, 1 warning in 105.24s (0:01:45)`。包含上述32项、身份、审核、报价、导入和模型边界回归。唯一最终警告为既有 anyio pytest CallSpec2弃用。
8. Ruff：`C run --rm -v "${PWD}/backend:/edit" api uv run ruff check /edit/app/domain/assistant /edit/app/api/routes/pending_changes.py /edit/tests/integration/test_pending_changes.py /edit/app/domain/audits/service.py /edit/app/domain/shipments/service.py /edit/app/api/main.py /edit/app/models.py` → `All checks passed!`。先前lint发现导入排序、fixture命名及lambda捕获，均已修正；排序涉及两个注册文件的既有相邻imports/jobs，仅为lint所需。
9. 迁移：`C run --rm api uv run alembic upgrade head` → `Running upgrade d13000000013 -> e15000000015`；全量后 `C run --rm api uv run alembic downgrade -1` → `Running downgrade e15000000015 -> d13000000013`，再upgrade head成功。只删除已由测试清理的本任务PendingChange表做往返，没有删除卷或其他表。
10. 全局 `C run --rm api uv run alembic check` → exit1，仅列既有 `quoteselection.selected_at`、`quoteselectionhistory.selected_at`、`quotesnapshot.created_at` 的 `TIMESTAMP() -> UTCDateTime()` 比较差异。不能宣称全局迁移检查通过。Task15范围独立校验：`C run --rm api uv run python -c "from alembic.migration import MigrationContext; from alembic.autogenerate import compare_metadata; from app.core.db import engine; from app.models import SQLModel; c=engine.connect(); diffs=compare_metadata(MigrationContext.configure(c, opts={'include_object': lambda obj,name,kind,reflected,compare_to: name == 'pendingchange' if kind == 'table' else True}), SQLModel.metadata); assert not diffs, diffs; print('PendingChange migration metadata: no differences'); c.close()"` → `PendingChange migration metadata: no differences`。
11. OpenAPI：`C run --rm api uv run --frozen python -c "import json; from app.main import app; print(json.dumps(app.openapi()))" > frontend/openapi.json` → exit0。frontend目录 `node ../node_modules/@hey-api/openapi-ts/bin/run.js` → `Done!`，生成4个文件。按现有项目惯例去除生成文件行末空白，实际diff仅index/sdk/types三文件。
12. frontend目录 `node ../node_modules/typescript/bin/tsc -p tsconfig.build.json --noEmit` → exit0、无输出。`git diff --check` → exit0（仅Windows换行提示）。无UI，按指令不跑browser/build；worker无改动不运行OCR套件。

限制：未接模型/UI，未做真实模型验收；Task14/Task16及其他真实门槛状态不变。全局alembic check仍有上述报价旧漂移。控制器独立review待执行，本报告自审不替代独立review。
