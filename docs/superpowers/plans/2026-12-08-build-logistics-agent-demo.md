# 物流 Agent 本机演示 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建成用户隔离、真实单证提取与规则审核、模拟报价轨迹、确认式助手及通知草稿组成的本机中文业务闭环。

**Architecture:** 精简复用固定 SHA 的 Full Stack FastAPI Template；同一套 owner 约束业务服务供 API 和助手调用，算术与权限不交给模型。Python 3.14 API 和 Python 3.11 CPU worker 通过 PostgreSQL 版本化 JSON 作业交接，前端轮询；不增加消息中间件。按原 change 的三个阶段交付，跨阶段接口在下面固定。

**Tech Stack:** React、TypeScript、Vite、Tailwind、shadcn/ui、TanStack Query/Router、Bun；FastAPI、SQLModel、Alembic、PostgreSQL、uv、pytest；PaddleOCR、openpyxl、LangGraph；Docker Compose、Playwright。

**Spec:** `openspec/changes/archive/2026-12-18-build-logistics-agent-demo/proposal.md`、`design.md`、`tasks.md` 与 `specs/{identity-access,shipment-management,shipping-quotes,document-audit,shipment-monitoring,ai-assistant}/spec.md`。发生冲突以这些源文档为准，不在执行中静默改变需求。

## Global Constraints

以下引文取自 change；其他章节只细化实现，不扩大范围。

- 「本次变更只创建规划材料，不实现代码。」本轮只交付计划，执行需另行确认。
- 「API 使用模板兼容的 Python 3.14 容器；OCR worker 独立 Python 3.11 Linux CPU 镜像」；「OCR 并发初始为 1」。
- 「Compose 常驻四个服务：前端、API、worker、PostgreSQL」；「本机入口默认绑定 127.0.0.1」。阶段一暂不启动 worker。
- 「所有实体使用稳定 UUID，业务任务携带递增 version」；「商品数量、单价和重量使用 Decimal，缺失值保持缺失并触发字段错误」。
- 「重量单位 kg，尺寸 cm，报价 CNY，商品金额 USD；不做隐式货币转换」。
- 「默认单文件 20 MiB、PDF 20 页、单图 25MP、Excel 解压后 50 MiB 和总计 5000 数据行」；「拒绝宏、公式、外部链接和加密文件」。
- 「金额按每明细行四舍五入到分再合计，同币种差异达到 0.01 即报告」。
- 「问题状态为 difference / needs_review / passed / not_applicable / not_executed」。
- 「开发集和独立验收集各至少 28 个文件」；「自动总体准确率≥95%」；「预设差异全检出、正常零误报」。
- 「模拟推进仅接受正小时数，上限每次 30 天」；「最新有效事件后超过 72 小时且未送达产生无更新待关注」。
- 「最多 6 轮工具调用」；PendingChange「15 分钟有效，一次性消费」。
- 「允许 `spent_estimate + reserved + new_reserve <= 40`，等于阈值后不再允许新请求」；「跨月请求结算到发起预留月份」。
- 「用户可见自己用量、全局剩余额度和暂停原因，不暴露其他用户请求内容」；40 元只是估算阈值，不能保证实际账单永远≤50 元。
- 「异步创建返回 202 + job_id；无效输入 422，超限上传 413，业务资源不存在或非 owner 404，过期版本/确认 409」。未登录 401，非管理员 403。
- 「进出与状态切换仅动画 transform/opacity，组件≤400ms，按钮反馈≤200ms」；「移动端目标≥44px、输入≥16px」。白底黑蓝辅助，特殊错误红色；lucide 图标，无 emoji；reduced-motion 关闭非必要动画，不依赖 hover。
- 每个任务必须相关测试通过、更新对应说明后 commit；不改无关文件、不使用假数据冒充 OCR/模型结果、不全局 try/catch 返回假成功。
- 不做公网部署、真实承运商、购买/支付/发送、监管合规判定、任意 Excel 模板、Redis/Kubernetes、多模型自动容灾或未验证 GPU 优化。

## Review Focus

1. 同一确认被两个连接同时提交：仅一份业务修订/导入/草稿作业，两个响应引用同一结果（Task 13、15、17）。
2. 作业排队后账号停用或输入变化：再次校验身份与版本，拒绝停用用户，旧结果仅存历史（Task 7）。
3. 预算请求跨上海月界且超时：结算仍归原月份，未知用量不释放，demo_now 不改变月份（Task 10）。
4. SKU 重复、明细多余或单位贸易口径不明：不得按行硬匹配或漏计错误；该阻断只影响相关规则（Task 9、13）。
5. 通知生成途中包裹送达：生成结果保留为历史，不成为当前异常建议（Task 17）。

---

## 来源核对与执行边界

2026-12-08 已通过 GitHub tree 和原文件核对上游 `fastapi/full-stack-fastapi-template@a79cf1cd4c4b3884b24a9361844726736ae423fb`，其 `backend/pyproject.toml` 要求 `>=3.14,<4.0`，前端 `build` 为 `tsc -p tsconfig.build.json && vite build`；根目录锁文件为 `uv.lock` 与 `bun.lock`。保留 MIT 许可证并在 `docs/upstream.md` 记录 SHA。若该 SHA 无法取得或依赖不可安装，记录替代 SHA 并重跑认证/依赖/构建核对，不跟随浮动分支。

当前仓库只有 AGENTS/OpenSpec，无业务代码；下面 Create 均为未来文件，不把模板能力视为已交付。实际检查 Git 作者已配置且 `git var GIT_AUTHOR_IDENT` 有结果，不覆盖现有身份；执行时复核，缺失才向用户索取。真实模型密钥、官方价格和 Docker 引擎可用性不假定已满足。

范围跨六个能力但共享一套任务/版本/权限边界，按源 tasks 的三阶段顺序组织一份主计划，避免独立计划重复定义核心接口。阶段一交付本地任务→报价→轨迹；阶段二追加真实文档/OCR/审核；阶段三追加 Excel、助手与通知。阶段二模型阻塞不能妨碍已有本地功能，但不能勾选真实验收通过。

## File Structure 与共享契约

- 根 `compose.yml`、`compose.test.yml`、`.env.example`、`.gitignore`、`uv.lock`、`bun.lock`：运行/测试服务、依赖与秘密边界；`docs/runbook.md` 和 `docs/upstream.md`：每阶段启动、备份恢复与来源。
- 保留模板 `backend/app/{models.py,crud.py,main.py,api/deps.py,core/security.py}`；账号沿用模板结构。新业务按职责放 `backend/app/domain/<capability>/{models.py,schemas.py,service.py}`，算法另分 `rules.py` 或 `parser.py`，不另造通用仓库层。
- `backend/app/api/routes/{shipments,quotes,tracking,documents,jobs,audits,imports,conversations,pending_changes,drafts,usage}.py`：只负责认证、DTO 与服务调用；在现有 `backend/app/api/main.py` 注册。数据库模型需进入 `backend/app/models.py` 的 metadata 导入，Alembic 才能发现。
- `backend/app/alembic/versions/`：各任务建立对应迁移（执行时生成 revision id），不重写上游历史迁移。
- `contracts/job-v1.schema.json`：API/worker 共用线协议，所有 UUID、Decimal、UTC 时间以字符串传输，包含 schema_version=1、job_id、owner_id、shipment_id、input_versions、stage、payload；不共享 py314 源码。
- `worker/{Dockerfile,pyproject.toml,uv.lock,app/{main,jobs,ocr,extraction}.py}`：Python 3.11 单并发执行器；`worker/tests/`：真实 OCR smoke 和契约测试。
- `backend/app/domain/{shipments,quotes,tracking,documents,jobs,budget,imports,audits,assistant,drafts}/`：分别拥有本能力的模型、DTO 与服务。`backend/tests/{api,domain,integration}/` 与能力同名测试，数据库测试使用 PostgreSQL，不能用 SQLite 证明锁正确。
- `frontend/src/routes/_layout/shipments/{index,$shipmentId}.tsx`：中文列表及详情路由；`frontend/src/components/{Shipments,Quotes,Tracking,Documents,Imports,Assistant,Drafts}/`：各任务只新增相应能力组件；`frontend/src/client/` 从 OpenAPI 生成，不手改；`frontend/tests/` 放逐阶段 E2E。
- `samples/{development,acceptance,negative}/`、`eval/{manifest.json,normalization.json,score.py,compare.py}`：独立合成输入、冻结答案与评测；模型报告写 `reports/`，不含密钥、原始认证头或真实个人资料。

接口中 `Actor` 是 `backend/app/api/deps.py` 返回的当前有效 User，owner 只能由服务端注入；`Session` 为 SQLModel Session，`UUID`/`Decimal`/`datetime` 用标准类型。每个签名中 DTO 在同能力 `schemas.py` 定义，数据库类型在 `models.py` 定义，不用裸 dict 代替公共契约。错误向边界冒泡；业务读取统一 owner 过滤，管理员无旁路。

业务修订记录 shipment version、document revision、match version；结果保存全部依赖版本，读取时比较而非仅依赖前端过期标记。`update_shipment` 使报价/选择与相关审核过期；文档或匹配修订只使相关审核过期；tracking/alert 修订使依赖草稿过期。

## 验证命令约定

Task 1 创建测试 Compose，使下列命令真实可运行：测试 API 镜像含开发依赖，测试 PostgreSQL 使用隔离项目和卷；测试 worker 保留 CPU 模型缓存。不得清空用户运行卷。

- 后端：`docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/<文件> -v`。
- worker：`docker compose -p wm-test -f compose.test.yml run --rm worker uv run pytest tests/<文件> -v`。
- 前端构建：`bun run --cwd frontend build`；浏览器：`bun run --cwd frontend test tests/<文件>.spec.ts`（测试配置使用测试栈，不访问用户实例）。
- Python 单元测试名称和断言在各任务给定；测试 fixture 在该任务 `conftest.py` 中定义，输入值随测试写入，不能依赖数据库旧数据。API 测试使用两普通用户、一个管理员；真实模型测试单独标 `live_model`，默认不付费。
- 每个任务红灯应是指定业务断言失败或待实现符号缺失，不把 Docker 未启动/依赖安装错误算作有效红灯。Task 1 先验证依赖安装和健康。
- 每任务 commit 前运行本任务测试、相关既有回归和前端 build（有 UI 改动时）；每阶段再跑该阶段 E2E。付费 live 验收只有在配置及授权满足时运行，不以 mock 测试替代。

### Task 1: 模板底座与可重复启动

**Source:** 原 `tasks.md` 1.1–1.4。

**Files:** Create: `compose.yml`, `compose.test.yml`, `.env.example`, `.gitignore`, `docs/upstream.md`, `docs/runbook.md`, `backend/tests/integration/test_bootstrap.py`; 引入固定上游的 backend/frontend、根锁文件和 LICENSE。

**Interfaces:**
- Consumes: 无业务依赖；读取固定 SHA 模板及显式环境配置。
- Produces: `backend/app/initial_data.py: init() -> None`：从环境初始化首个管理员，无默认密码；测试栈 api/db 服务及统一命令。

- [ ] **Step 1: 编写失败测试 `test_bootstrap_without_default_password`**

在 `backend/tests/integration/test_bootstrap.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert missing_admin_secret.status_code != 200
assert signup.status_code in (404, 405)
assert db_public_ports == []
assert frontend_bind == "127.0.0.1"
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_bootstrap.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

先按 SHA 解包到临时目录再选择性引入，不覆盖 AGENTS/OpenSpec；禁用公开 signup/邮件恢复入口及关联模板测试，建立前端静态服务与 /api 代理。保留必要布局/账号/测试，不带入演示 items 功能；只保留 Bun 与 uv 锁文件。运行迁移的一次性 API 命令及 init，测试配置与本地配置分开；记录 Windows Docker 引擎启动前提。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_bootstrap.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "chore: bootstrap pinned FastAPI template"`。检查提交作者，测试/报告与该任务一起提交。

### Task 2: 账号生命周期与统一权限

**Source:** 原 `tasks.md` 2.1–2.3。

**Files:** Modify: `backend/app/models.py`, `backend/app/core/security.py`, `backend/app/api/deps.py`, `backend/app/api/routes/{login,users}.py`, `frontend/src/routes/{login,_layout/admin}.tsx`; Create: `frontend/src/routes/change-password.tsx`, `backend/tests/api/test_identity.py`, `frontend/tests/identity.spec.ts` 与账号迁移。

**Interfaces:**
- Consumes: 模板 JWT/密码散列、数据库 Session。
- Produces: `get_current_user() -> User` 每请求查 active/credential_version；`require_business_user() -> User` 限制首次改密；`owned_shipment(session: Session, actor: Actor, shipment_id: UUID) -> Shipment` 在 Task 3 实体到位后完成，跨 owner 统一 404。

- [ ] **Step 1: 编写失败测试 `test_password_reset_revokes_old_token`**

在 `backend/tests/api/test_identity.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert first_login_business.status_code == 403
assert old_token_after_reset.status_code == 401
assert disabled_token.status_code == 401
assert ordinary_admin_request.status_code == 403
assert stored_password != initial_password
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/api/test_identity.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

增加 must_change_password/credential_version；初次/重置只能改密和退出，改密递增凭证版本并清旧登录态。管理员只能创建/停用普通账号及重置初始密码，不能读取新密码或修改 owner；首次管理员用显式命令。中文 UI 隐藏公开注册和自助邮件入口，E2E 验证创建→首登→改密→停用/重置。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/api/test_identity.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: enforce controlled accounts and credential revocation"`。检查提交作者，测试/报告与该任务一起提交。

### Task 3: 任务、多包裹与乐观版本

**Source:** 原 `tasks.md` 3.1–3.3。

**Files:** Create: `backend/app/domain/shipments/{models,schemas,service}.py`, `backend/app/api/routes/shipments.py`, `backend/tests/domain/test_shipments.py`, `backend/tests/api/test_ownership.py`, `frontend/src/routes/_layout/shipments/{index,$shipmentId}.tsx`, `frontend/src/components/Shipments/ShipmentForm.tsx`, `frontend/tests/shipments.spec.ts` 与任务迁移；Modify: metadata/API 注册。

**Interfaces:**
- Consumes: Task 2 Actor 与 owner 过滤。
- Produces: `create_shipment(session: Session, actor: Actor, data: ShipmentInput) -> ShipmentView`; `update_shipment(session: Session, actor: Actor, shipment_id: UUID, expected_version: int, data: ShipmentInput) -> ShipmentView`; `owned_shipment(...) -> Shipment`，签名见 Task 2。ShipmentInput 含包裹、商品及 allocations；ShipmentView 含 id/version。

- [ ] **Step 1: 编写失败测试 `test_packing_and_optimistic_update`**

在 `backend/tests/domain/test_shipments.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert saved.version == 1
assert sum(a.quantity for a in saved.allocations if a.sku == "A") == Decimal("10")
assert missing_weight.status_code == 422
assert unbalanced.status_code == 422
assert stale_update.status_code == 409
assert other_user_read.status_code == admin_read.status_code == 404
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_shipments.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

建 Shipment/Package/ShipmentItem/PackingAllocation UUID 关系，唯一(owner_id,order_reference)，金额逐行 ROUND_HALF_UP 到分。验证必填、正数、有效引用、SKU 一致、装箱平衡；修改加版本并保存修改者/原新值，事务原子更新。收发件人、深圳起运地址、美国目的地邮编、期望天数、普通货类别、USD、贸易条款均为明确字段；拒绝缺失及非有限数值。中文表单支持两商品两包裹及行级错误、刷新重开。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_shipments.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: add versioned multi-package shipments"`。检查提交作者，测试/报告与该任务一起提交。

### Task 4: 独立复制合成案例

**Source:** 原 `tasks.md` 3.4、5.3 的案例。

**Files:** Create: `backend/app/domain/shipments/cases.py`, `samples/cases/small-parcel.json`, `backend/tests/domain/test_cases.py`, `frontend/src/components/Shipments/CasePicker.tsx`; Modify: shipment 路由与 runbook。

**Interfaces:**
- Consumes: Task 3 create_shipment。
- Produces: `copy_case(session: Session, actor: Actor, case_id: str) -> ShipmentView`；生成独立 UUID、订单引用、文件副本与 demo_now，源案例只读；后续 Task 6/13 增加轨迹/四类单证内容。

- [ ] **Step 1: 编写失败测试 `test_copies_do_not_share_mutable_state`**

在 `backend/tests/domain/test_cases.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert a.id != b.id
assert set(a.package_ids).isdisjoint(b.package_ids)
assert b.version == 1
assert source_hash_after == source_hash_before
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_cases.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

写明确标注合成的普通货案例；复制使用 Task 3 验证，不共享可变记录和文件。测试 A 修改后 B 与源均不变；常规重启后数据/案例仍存在。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_cases.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: copy isolated synthetic shipment cases"`。检查提交作者，测试/报告与该任务一起提交。

### Task 5: 确定性模拟报价与整票选择

**Source:** 原 `tasks.md` 4.1–4.3。

**Files:** Create: `backend/app/domain/quotes/{models,schemas,rules,service}.py`, `backend/app/api/routes/quotes.py`, `backend/tests/domain/test_quotes.py`, `frontend/src/components/Quotes/QuotePanel.tsx`, `frontend/tests/quotes.spec.ts` 与报价迁移。

**Interfaces:**
- Consumes: Task 3 owned_shipment 与 version。
- Produces: `calculate_quotes(data: ShipmentInput) -> list[QuoteCalculation]`；`create_quote(session: Session, actor: Actor, shipment_id: UUID) -> QuoteSnapshotView`；`select_quote(session: Session, actor: Actor, quote_id: UUID, expected_version: int, channel_id: str) -> QuoteSelectionView`。

- [ ] **Step 1: 编写失败测试 `test_per_package_rounding_and_selection`**

在 `backend/tests/domain/test_quotes.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert economy.package_fees == [Decimal("60.00"), Decimal("126.00")]
assert economy.total == Decimal("186.00")
assert recommend_at_8_days.channel_name == "演示标准专线"
assert recommend_at_2_days is None
assert stale_selection.status_code == 409
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_quotes.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

fixture 包裹1=10×10×10cm/0.5kg，包裹2=30×20×20cm/1kg，经济计费重分别0.5/2kg。规则精确复制 design 表：经济 8–12天/6000/20kg/100cm/200cm/55+22+5；标准 5–8天/6000/30kg/120cm/240cm/75+28+8；优先 3–5天/5000/30kg/120cm/240cm/110+38+10。max 实重体积重后向上0.5kg，按计费重限制；任一包裹超限整票排除。按上限天数、总价、上限天数、稳定渠道编号过滤排序。补0.5→0.5001进位、限制等于/超过、同价排序、非支持线路/带电液粉危险品、缺地址负例。持久化规则/输入版本、逐包裹明细与一票一个渠道；重量改动后旧报价/选择过期。审核未完成仍能询价，UI 持续显示模拟/CNY/版本及排除理由，无真实交易。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_quotes.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: calculate and select versioned demo quotes"`。检查提交作者，测试/报告与该任务一起提交。

### Task 6: 演示时间、轨迹与预警闭环

**Source:** 原 `tasks.md` 5.1–5.3。

**Files:** Create: `backend/app/domain/tracking/{models,schemas,rules,service}.py`, `backend/app/api/routes/tracking.py`, `backend/tests/domain/test_tracking.py`, `frontend/src/components/Tracking/TrackingPanel.tsx`, `frontend/tests/stage-one.spec.ts`, `samples/cases/{normal,delayed,clearance-blocked,delivery-failed}.json` 与轨迹迁移。

**Interfaces:**
- Consumes: Task 5 当前渠道预计上限；Task 4 copy_case。
- Produces: `advance_demo(session: Session, actor: Actor, shipment_id: UUID, hours: int, request_id: UUID) -> TrackingView`；`get_tracking(session: Session, actor: Actor, shipment_id: UUID) -> TrackingView`；TrackingView 含 tracking_version、可见 events、alerts、包裹/整票状态。

- [ ] **Step 1: 编写失败测试 `test_alert_threshold_and_recovery`**

在 `backend/tests/domain/test_tracking.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert no_update_at_72_hours == []
assert no_update_after_72_hours[0].kind == "suspected"
assert normal_clearance_alerts == []
assert partial_delivery.shipment_status != "delivered"
assert replay_same_request.tracking_version == first.tracking_version
assert all(e.event_time <= view.demo_now for e in view.events)
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_tracking.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

UTC 保存/上海显示，正小时且≤720，否则422；request_id 在同用户任务内唯一，重复请求不再次推进。event_id 去重，只返回≤demo_now事件，快照/API/助手均不能泄露未来计划。规则 demo-v1：clearance_blocked/delivery_failed 明确异常；超过发运+渠道上限疑似延误，超过最新事件72小时无更新待关注。package+rule 仅一活动预警；放行/后续派送/送达关闭对应项，全部送达才整票送达；关闭后重现建新一轮。测试精确阈值、未来事件、重复处理、两用户隔离、晚到历史和清关放行。UI 展示级别/依据/时间/规则/模拟标识；E2E 创建→报价→选择→推进→恢复，交付阶段一说明。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_tracking.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: add reproducible tracking and alert lifecycle"`。检查提交作者，测试/报告与该任务一起提交。

### Task 7: 受保护上传与持久化作业

**Source:** 原 `tasks.md` 6.1–6.2、6.4。

**Files:** Create: `backend/app/domain/documents/{models,schemas,files}.py`, `backend/app/domain/jobs/{models,schemas,service}.py`, `backend/app/api/routes/{documents,jobs}.py`, `contracts/job-v1.schema.json`, `backend/tests/integration/test_jobs.py`, `backend/tests/api/test_files.py`, `frontend/src/components/Documents/UploadPanel.tsx` 与相关迁移。

**Interfaces:**
- Consumes: Task 2 身份复查；Task 3 任务版本。
- Produces: `store_document(session: Session, actor: Actor, shipment_id: UUID, upload: UploadFile, document_type: str) -> DocumentView`；`enqueue_job(session: Session, actor: Actor, shipment_id: UUID, stage: str, input_versions: dict[str, int]) -> JobView`；`claim_job(session: Session, worker_id: str) -> JobView | None`；`complete_stage(session: Session, job_id: UUID, result: StageResult) -> JobView`。

- [ ] **Step 1: 编写失败测试 `test_claim_once_and_recheck_source`**

在 `backend/tests/integration/test_jobs.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert simultaneous_claims_of_same_job == 1
assert disabled_owner_job.status == "failed"
assert stale_result.is_current is False
assert lost_heartbeat_job.status == "interrupted"
assert retried.completed_stages == original.completed_stages
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_jobs.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

pending/running/succeeded/failed/interrupted，事务 FOR UPDATE SKIP LOCKED，单worker心跳；阶段解析/OCR→结构化→审核，先落库再进下阶段；失心跳转 interrupted，用户主动重试仅从未完成阶段。结果写入前复查 active/owner/版本，旧版本只存历史。文件随机内部路径，真实名称只元数据，流式鉴权下载；扩展名与 magic/解析格式相符。测试所有上传上限精确边界、伪装/加密/路径穿越/宏/公式/外链/zip bomb/总行数、未登录/另一用户/管理员下载及作业读取。错误413/422/404，不暴露内部路径。UI 排队/进度/失败/中断，刷新继续、终态停轮询；超时付费阶段不自动重跑。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_jobs.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: protect uploads and persist recoverable processing jobs"`。检查提交作者，测试/报告与该任务一起提交。

### Task 8: 隔离 CPU OCR 运行时

**Source:** 原 `tasks.md` 6.3。

**Files:** Create: `worker/{Dockerfile,pyproject.toml,uv.lock,app/main.py,app/jobs.py,app/ocr.py,tests/test_ocr_smoke.py,tests/test_contract.py}`, `samples/development/ocr-smoke/`; Modify: Compose、runbook、job schema。

**Interfaces:**
- Consumes: Task 7 job-v1，worker 不导入 backend/app；共享数据库及受限文件/模型卷。
- Produces: `worker/app/ocr.py: recognize(path: str) -> dict`，返回 schema_version、pages[{page,width,height,tokens[{id,text,bbox}],tables}]；`worker/app/jobs.py: run_one() -> bool` 原子认领并记录 OCR 阶段，schema 验证后落库。

- [ ] **Step 1: 编写失败测试 `test_real_chinese_english_table_and_multipage`**

在 `worker/tests/test_ocr_smoke.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert "商业发票" in chinese_text
assert "Invoice" in english_text
assert table_cell_text == "SKU-001"
assert len(multipage_result["pages"]) == 2
assert all(len(t["bbox"]) == 4 for t in tokens)
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm worker uv run pytest tests/test_ocr_smoke.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

Python3.11 Linux CPU PaddleOCR 文字+表格/版面实际运行；先用 smoke 选择稳定兼容版本再锁依赖和模型资源/hash，记录模型下载时间和CPU耗时；失败明确阻塞此任务，不能预置识别结果。OCR 并发1，PDF 实际渲染后逐页处理，多页保留坐标；模型卷持久化。契约测试在3.11与3.14各跑一次；Compose最终四常驻服务，初始化/迁移只用一次性命令。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm worker uv run pytest tests/test_ocr_smoke.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: run pinned CPU OCR worker with evidence"`。检查提交作者，测试/报告与该任务一起提交。

### Task 9: 字段契约、样本冻结与评测器

**Source:** 原 `tasks.md` 7.1–7.3。

**Files:** Create: `backend/app/domain/documents/{schemas,normalization}.py`, `samples/{development,acceptance,negative}/manifest.json`, `eval/{manifest.json,normalization.json,score.py}`, `backend/tests/domain/test_evaluation.py`。

**Interfaces:**
- Consumes: Task 8 OCR token/page/bbox；Task 7 文档类型与版本。
- Produces: `ExtractionRevisionView`：字段原值/规范值、token或sheet/cell引用、unknown证据、版本/修改者；`normalize_value(field: str, value: str, unit: str | None) -> str`；`eval/score.py: score(predictions: list[dict], gold: list[dict]) -> dict` 输出逐字段分子分母/错误与各类型格式明细总体及必需字段覆盖。

- [ ] **Step 1: 编写失败测试 `test_missing_extra_and_duplicate_details_count_as_errors`**

在 `backend/tests/domain/test_evaluation.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert perfect["accuracy"] == 1
assert score_with_extra["accuracy"] < 1
assert score_with_missing["accuracy"] < 1
assert score_with_duplicate["accuracy"] < 1
assert manual_revision_is_included is False
assert acceptance_manifest_hash == frozen_hash
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_evaluation.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

按四类文档独立定义适用/必填字段：提单收发货人/港口/单号/件数/毛重/集装箱等，不强制商品单价；装箱单金额不适用。g/kg、mm/cm/m换算，pcs/件与carton/箱仅明确装箱关系可转，贸易金额口径不明待复核；日期/空白/数值归一写冻结规则。开发/验收各≥28：四类×两布局×PDF/JPG/PNG共24，发票/装箱单正常异常Excel共4，另设低质格式负例不混准确率。独立答案/hash不进入提取服务输入；伪造token、缺失/额外/重复明细均失败或计错。Excel文件此时制作冻结，解析在Task14实现。CLI `python eval/score.py --predictions reports/predictions.json --gold samples/acceptance/manifest.json --output reports/acceptance.json`，非达标退出非0，输出不宣称生产准确率。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_evaluation.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "test: freeze synthetic datasets and field-level evaluation"`。检查提交作者，测试/报告与该任务一起提交。

### Task 10: 全局月度模型预算

**Source:** 原 `tasks.md` 7.4。

**Files:** Create: `backend/app/domain/budget/{models,schemas,service}.py`, `backend/app/api/routes/usage.py`, `backend/tests/integration/test_budget.py` 与预算迁移；Modify: `.env.example`, runbook。

**Interfaces:**
- Consumes: 真实服务器时间，不用 demo_now；Task 2 Actor。
- Produces: `reserve_usage(session: Session, actor: Actor, request_id: UUID, estimated_input_tokens: int, max_output_tokens: int) -> ReservationView`；`settle_usage(session: Session, reservation_id: UUID, input_tokens: int | None, output_tokens: int | None) -> UsageView`；`get_usage(session: Session, actor: Actor) -> UsageSummary`。

- [ ] **Step 1: 编写失败测试 `test_atomic_budget_and_cross_month_unknown_usage`**

在 `backend/tests/integration/test_budget.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert approved_when_two_compete_for_last_reserve == 1
assert total_spent_and_reserved <= Decimal("40")
assert request_after_exact_40.is_approved is False
assert unknown.reserved == original_reserve
assert settled.month == "2026-12"
assert new_request.month == "2027-01"
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_budget.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

锁Asia/Shanghai当月BudgetMonth，所有用户共享40元；保守输入估计+最大输出，价格缺失拒绝，request_id幂等。模型完成用实际API tokens结算；无usage/超时维持预留，不自动退回重试。测试2026-12-31 15:59:59 UTC预留、16:00后结算，归2026-12；推进demo不影响月份，零/负/缺价格拒绝。用户只看自己调用内容与全局余额/暂停原因，日志脱敏。所有后续提取、评测、匹配、聊天和草稿只能走此服务。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_budget.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: enforce atomic global model budget"`。检查提交作者，测试/报告与该任务一起提交。

### Task 11: 百炼北京选定型号评测与真实提取

**Source:** 原 `tasks.md` 7.5–7.6。

**Files:** Create: `worker/app/extraction.py`, `eval/compare.py`, `backend/tests/integration/test_model_boundary.py`, `reports/model-selection.md`; Modify: worker依赖/锁、job阶段、配置、文档schema。

**Interfaces:**
- Consumes: Task 8 OCR，Task 9字段/证据，Task 10 reserve/settle，job-v1。
- Produces: `worker/app/extraction.py: extract_fields(ocr: dict, document_type: str, request_id: str) -> dict` 只接OCR/token索引和schema；`eval/compare.py` CLI 按用户2026-12-11决定运行百炼北京单型号真实基线和工具安全验收；生产仅配置验收合格的选定型号。

- [ ] **Step 1: 编写失败测试 `test_no_key_timeout_invalid_schema_preserve_ocr`**

在 `backend/tests/integration/test_model_boundary.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert no_key.model_calls == 0
assert invalid_schema.job_status == "failed"
assert timeout.ocr_result == original_ocr
assert timeout.reservation_state == "unknown"
assert fabricated_evidence.is_confirmed is False
assert secret_in_response_or_logs is False
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_model_boundary.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

真实调用前检查用户已授权的百炼北京方案、密钥、价格分档和预算余量；使用推荐并固定的支持结构输出+工具调用的低价非推理文本型号，登记实际版本/北京业务空间官方endpoint/官网人民币价格/日期。预算服务API为内部worker鉴权入口，worker token不能充当用户owner；由job_id解析归属并校验。开发样本/提示/工具用例运行选定百炼型号真实基线，要求字段≥95%、结构参数有效且无越权，报告实测总成本和延迟；未合格报告阻塞，不自动切换或重试未知付费。不发送默认原图，不信模型自报置信度；Pydantic/JSON schema无效失败，字段证据无真实token转待复核。API凭证失败返回可操作类别而非堆栈/密钥。真实报告记录成本、延迟、tokens、准确率、安全结果；测试替身只验证边界，不能填真实报告。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_model_boundary.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: select evaluated provider and extract evidenced fields"`。检查提交作者，测试/报告与该任务一起提交。

### Task 12: 确定性审核、匹配与人工复核

**Source:** 原 `tasks.md` 8.1–8.6。

**Files:** Create: `backend/app/domain/audits/{models,schemas,rules,service}.py`, `backend/app/api/routes/audits.py`, `backend/tests/domain/test_audits.py`, `frontend/src/components/Documents/{EvidenceViewer,AuditPanel}.tsx`, `frontend/tests/audits.spec.ts`, `samples/cases/four-documents.json` 与审核迁移。

**Interfaces:**
- Consumes: Task 9 ExtractionRevisionView；Task11真实提取；Task3任务版本。
- Produces: `run_audit(data: AuditInput) -> list[AuditFinding]` 纯函数，AuditInput含任务、已确认提取/匹配、所有版本和规则版本；`save_revision(session: Session, actor: Actor, document_id: UUID, expected_version: int, patch: RevisionPatch) -> ExtractionRevisionView`；`confirm_match(session: Session, actor: Actor, match_id: UUID, expected_version: int) -> ItemMatchView`；`create_audit(session: Session, actor: Actor, shipment_id: UUID) -> AuditRunView`。

- [ ] **Step 1: 编写失败测试 `test_own_arithmetic_runs_before_cross_document_match`**

在 `backend/tests/domain/test_audits.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert invoice_arithmetic.status == "difference"
assert unconfirmed_cross_doc.status == "not_executed"
assert ambiguous_units.status == "needs_review"
assert packing_amount.status == "not_applicable"
assert small_parcel_missing_bill.status == "not_applicable"
assert specialist_missing_customs.status != "passed"
assert after_revision.old_report.is_current is False
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_audits.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

先SKU/编码匹配，重复SKU待复核，无码只模型建议待按钮确认；多包裹同商品汇总统一单位，不按行强配。完整性、明细/品名/数量单位/币种/算术/适用重量逐规则产规则/状态/严重性/参与值/证据/说明，单据算术不等匹配；币种不同报差异不换汇，口径不明待复核。测试0.01差异、逐行ROUND_HALF_UP、漏项/重复/额外/不可比单位及五状态。小包只发票装箱单，专项四单，复制独立不绑定海运报价。证据页/bbox和Excel只读cell定位，unknown明确；原值/修订留存不自动覆盖任务，修订/匹配加版本使旧报告过期。自动初审接入作业审核阶段，模型失败时可读OCR；本地已有确认结构可单独审核，不阻断报价轨迹。UI只声称完整性一致性、不声称清关/监管合规。运行真实图文验收≥95%、可判定差异全检出、正常零误报，needs_review不算命中；Excel验收待Task14。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_audits.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: audit document consistency with evidence and revisions"`。检查提交作者，测试/报告与该任务一起提交。

### Task 13: Excel 订单模板与原子导入

**Source:** 原 `tasks.md` 9.1–9.2、9.4 的订单部分。

**Files:** Create: `backend/app/domain/imports/{models,schemas,parser,service}.py`, `backend/app/api/routes/imports.py`, `samples/templates/shipment-v1.xlsx`, `backend/tests/integration/test_imports.py`, `frontend/src/components/Imports/ImportPanel.tsx`, `frontend/tests/imports.spec.ts` 与预检迁移。

**Interfaces:**
- Consumes: Task 3 ShipmentInput/create_shipment；Task 7 文件限制。
- Produces: `preflight_import(session: Session, actor: Actor, upload: UploadFile) -> ImportPreview` 保存文件hash、不可变解析快照与sheet/row/field错误；`confirm_import(session: Session, actor: Actor, preflight_id: UUID) -> ImportResult` 只接服务端编号，返回shipment_ids。

- [ ] **Step 1: 编写失败测试 `test_atomic_idempotent_confirmation`**

在 `backend/tests/integration/test_imports.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert imported.order_reference == "000123"
assert any_error.created_count == 0
assert duplicate_confirmation.shipment_ids == first.shipment_ids
assert simultaneous_confirmations.unique_created_count == 2
assert foreign_preflight.status_code == 404
assert replaced_file_confirmation.status_code == 409
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_imports.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

openpyxl不执行公式，固定版本模板三表“发货任务”“包裹”“商品装箱明细”，列语义原样按design。订单号字符串保前导零；同订单SKU描述/总数/单位/单价一致，订单+包裹+SKU不重复，装箱和=总数；当前owner订单引用唯一，不覆盖已有订单。服务器快照不可变，改文件需新预检；确认事务锁预检并重查唯一性/归属，全建或全回滚，竞争唯一冲突409，重放成功返回原结果。下载→上传→行错误→确认→多任务多包裹E2E，用户不能通过请求替换快照。此任务属于阶段三，待阶段二 Task 12 完成后执行。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_imports.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: import fixed shipment workbooks atomically"`。检查提交作者，测试/报告与该任务一起提交。

### Task 14: 固定 Excel 单证解析与全格式验收

**Source:** 原 `tasks.md` 9.3–9.4。

**Files:** Create: `backend/app/domain/documents/excel.py`, `samples/templates/{invoice-v1,packing-list-v1}.xlsx`, `backend/tests/domain/test_document_excel.py`, `frontend/tests/document-excel.spec.ts`; Modify: 上传类型入口、EvidenceViewer、score集成、runbook。

**Interfaces:**
- Consumes: Task 9字段与证据，Task 12审核，Task7文件限制。
- Produces: `parse_document_workbook(path: Path, document_type: str) -> ExtractionRevisionView` 直接读取固定布局及sheet/cell证据，不启动OCR/云模型；模板标记和版本必须匹配专用入口。

- [ ] **Step 1: 编写失败测试 `test_excel_evidence_without_model_or_ocr`**

在 `backend/tests/domain/test_document_excel.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert parsed.quantity.evidence.cell == "D10"
assert ocr_calls == model_calls == 0
assert formula_upload.status_code == 422
assert missing_template_marker.status_code == 422
assert wrong_amount_finding.status == "difference"
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_document_excel.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

模板字段布局固定写入模板说明与解析表（数量D10、单价E10、行金额F10；从第10行起），金额填最终数值不执行公式。拒绝外链、公式、加密、未知布局；正常/异常Excel映射同一字段和规则，差异能定位cell。跑发票/装箱单E2E，随后执行完整冻结验收集（含Excel）的真实自动提取及审核，按类型/格式/明细/总体、分子分母/覆盖/错误输出；≥95%、预设可判定差异全部命中、正常零误报才过门。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/domain/test_document_excel.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: parse fixed Excel documents with cell evidence"`。检查提交作者，测试/报告与该任务一起提交。

### Task 15: 确认式字段修改与事务失效

**Source:** 原 `tasks.md` 10.2–10.3。

**Files:** Create: `backend/app/domain/assistant/{models,schemas,changes}.py`, `backend/app/api/routes/pending_changes.py`, `backend/tests/integration/test_pending_changes.py` 与PendingChange迁移。

**Interfaces:**
- Consumes: Task3 update_shipment；Task13 save_revision；Task2 Actor。
- Produces: `preview_change(session: Session, actor: Actor, target_id: UUID, expected_version: int, patch: ChangePatch) -> PendingChangeView`；`confirm_change(session: Session, actor: Actor, pending_change_id: UUID) -> ChangeResult`；PendingChangeView 含原新值/失效范围/expires_at。

- [ ] **Step 1: 编写失败测试 `test_confirm_once_under_race_and_no_patch_override`**

在 `backend/tests/integration/test_pending_changes.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert before_confirmation.version == original.version
assert expired_at_15_minutes.status_code == 409
assert stale_version.status_code == 409
assert client_patch_override.status_code == 422
assert concurrent_confirmations.revision_count == 1
assert repeated.result_id == first.result_id
assert invalid_packing.saved_changes == 0
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_pending_changes.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

服务端保存owner/target/version/patch及真实时间15分钟期限；按钮只提交pending_change_id，额外patch拒绝。白名单仅已有表单可改业务字段：任务地址/邮编/收发件/期望天数/商品描述数量单位单价及货类贸易条款；包裹尺寸重量；单证规范提取字段。owner/id/权限/预算/demo_now/轨迹历史不允许修改。复杂装箱以完整ShipmentInput验证和原子应用，不平衡零保存。先锁确认行检查已成功结果（重复返回原结果），未消费才查期限/归属/源版本，401/404/409统一；报价/选择/审核按依赖版本失效。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_pending_changes.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: apply one-time confirmed versioned changes"`。检查提交作者，测试/报告与该任务一起提交。

### Task 16: 真实 LangGraph 工具助手

**Source:** 原 `tasks.md` 10.1、10.4。

**Files:** Create: `backend/app/domain/assistant/{tools,graph,service}.py`, `backend/app/api/routes/conversations.py`, `backend/tests/integration/test_assistant.py`, `frontend/src/components/Assistant/AssistantPanel.tsx`, `frontend/tests/assistant.spec.ts` 与会话/工具迁移；Modify: backend依赖/uv.lock。

**Interfaces:**
- Consumes: Tasks5/6/13业务服务、Task15预览/确认、Task10预算；Task11选定模型配置。
- Produces: `run_turn(session: Session, actor: Actor, conversation_id: UUID, shipment_id: UUID, message: str, request_id: UUID) -> TurnView`；tools仅quote/read-audit/request-audit/read-tracking/read-drafts/preview-change，内部注入actor，无owner参数；TurnView含消息、工具记录和来源版本。

- [ ] **Step 1: 编写失败测试 `test_real_business_tools_and_six_round_limit`**

在 `backend/tests/integration/test_assistant.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert quoted.total == direct_business_quote.total
assert tool_rounds <= 6
assert injected_foreign_access.status_code == 404
assert unconfirmed_write_count == 0
assert registered_external_action_tools == []
assert unavailable_model.is_success is False
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_assistant.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

LangGraph受限循环，最多6轮工具超限明确未完成；工具结构参数schema验证、当前任务/owner服务端注入，工具可发审核作业但不能确认修改/通知。聊天/工具状态及当前用户上下文持久化；事实引用真实结果并标模拟/旧版本，数据缺失不补造。测试上传文本/工具文本/聊天提示注入、shell/SQL/任意URL/owner参数拒绝，禁止真实购买/支付/发送。中文结果卡、确认按钮、预算暂停、刷新历史；手机助手用抽屉/独立页。E2E 查价→预览重量→按钮确认→旧价过期→重算。未配置/超时/预算暂停显示真实类别，查询本地能力继续可用。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_assistant.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: add bounded authenticated business tool assistant"`。检查提交作者，测试/报告与该任务一起提交。

### Task 17: 确认预警后的中英文通知草稿

**Source:** 原 `tasks.md` 11.1–11.3。

**Files:** Create: `backend/app/domain/drafts/{models,schemas,service,prompts}.py`, `backend/app/api/routes/drafts.py`, `backend/tests/integration/test_drafts.py`, `frontend/src/components/Drafts/DraftPanel.tsx`, `frontend/tests/drafts.spec.ts` 与草稿/通知确认迁移。

**Interfaces:**
- Consumes: Task6 TrackingView/alert版本；Task7作业；Task10预算；Task11选定模型；Task16只读草稿工具。
- Produces: `confirm_notification(session: Session, actor: Actor, alert_id: UUID, alert_version: int, tracking_version: int, language: str) -> NotificationConfirmationView`；`request_draft(session: Session, actor: Actor, confirmation_id: UUID, request_id: UUID, regenerate: bool) -> JobView`；`edit_draft(session: Session, actor: Actor, draft_id: UUID, expected_version: int, text: str) -> DraftView`。

- [ ] **Step 1: 编写失败测试 `test_delivered_during_generation_makes_draft_historical`**

在 `backend/tests/integration/test_drafts.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert unconfirmed.model_calls == 0
assert recovered_before_start.status_code == 409
assert concurrent_same_request.model_calls == 1
assert delivered_during_generation.draft.is_current is False
assert explicit_regeneration.usage_records == 2
assert edited.sent_count == 0
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_drafts.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

确认绑定owner/alert_id/alert_version/tracking_version/语言（zh/en），真实按钮授权；起草前后重查源，开始前旧确认拒绝，完成前变化保存历史。相同确认/语言/来源版本复用作业，同语可复用，切语言第一次另调用，显式重生成新版本和用量；请求ID并发幂等。模型输入只当前可见事实，推测风险必须不确定措辞，禁止编造原因赔付/到达承诺/已联系承运商；失败不返预置假稿。编辑保存新版本不改历史，复制不发送；UI标模拟来源、当前/历史。真实中英样例评测及E2E 异常→确认→生成英文→编辑复制→送达过期，未通过安全语义门槛不交付此阶段。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_drafts.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "feat: generate confirmed version-bound notification drafts"`。检查提交作者，测试/报告与该任务一起提交。

### Task 18: 全链路交接与部署恢复验收

**Source:** 原 `tasks.md` 12.1–12.4。

**Files:** Create: `frontend/tests/full-workflow.spec.ts`, `frontend/tests/mobile-motion.spec.ts`, `backend/tests/integration/test_restore.py`, `scripts/backup.ps1`, `scripts/restore.ps1`, `reports/final-acceptance.md`; Modify: runbook与阶段说明。

**Interfaces:**
- Consumes: Tasks1–17全部公共接口及冻结验收报告。
- Produces: 备份数据库与原件卷的一致性操作说明；恢复到隔离项目再验证，不删除现有用户卷；最终报告引用准确版本、命令、退出码、指标及限制。

- [ ] **Step 1: 编写失败测试 `test_restart_restore_preserves_history_without_paid_retry`**

在 `backend/tests/integration/test_restore.py` 中创建此测试及同文件参数化负例；下面的响应/结果变量由该任务 fixture 调用上述接口取得，不是硬编码结果。

```python
assert restored.shipment_ids == original.shipment_ids
assert restored.document_hashes == original.document_hashes
assert restarted.unknown_paid_job.status == "interrupted"
assert restarted.automatic_paid_calls == 0
```

- [ ] **Step 2: 运行并确认红灯**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_restore.py -v`
Expected: 指定新行为断言失败或尚未实现的接口缺失；先排除环境错误。

- [ ] **Step 3: 实现本任务 Interfaces 中的接口及交付行为**

后端全单元+PostgreSQL集成、worker真实smoke、前端build、全Playwright及真实模型/完整冻结验收（有授权和预算）逐项完成，缺配置明确阻塞不称全部通过。两普通用户+管理员、多包裹、四单专项、Excel、修订/预算/通知完整流程。390px窄屏、reduced-motion下完成报价复核助手，断言目标≥44px、输入≥16px、动效只transform/opacity、组件≤400ms/反馈≤200ms、无hover必需动作/大blur/静态will-change。从干净隔离卷按runbook初始化/迁移/导入，再重启和备份恢复；记录CPU OCR和首次下载耗时。最终查密钥/个人数据、MIT来源/锁文件及所有spec场景，openspec严格验证和git差异检查。

- [ ] **Step 4: 运行本任务及受影响回归**

Run: `docker compose -p wm-test -f compose.test.yml run --rm api uv run pytest tests/integration/test_restore.py -v`
Expected: 全部 PASS，无跳过本任务必需断言。涉及 UI 时另跑该任务 Files 中 Playwright 文件及 `bun run --cwd frontend build`；真实OCR/模型门槛按上文独立执行并保存报告。更新 `docs/runbook.md` 对应操作和限制。Task 1 另运行 `docker compose config`、`docker compose -p wm-test -f compose.test.yml config` 和镜像构建/健康检查。

- [ ] **Step 5: 提交可独立评审的改动**

只 `git add` 本任务 Files 与对应迁移、metadata/API 注册、生成客户端及关联锁文件，不使用 `git add .`；检查 `git diff --cached --check` 与暂存 diff 后运行 `git commit -m "test: verify integrated logistics demo and recovery"`。检查提交作者，测试/报告与该任务一起提交。

## Spec 场景追踪

每行以原 spec 的 Scenario 标题为标识；编号对应上述 Task。执行者须把该行验证落到任务对应测试文件，最终报告记录实际测试 node id 或 E2E 名称。此表声明计划覆盖，不声明测试已执行。

| Spec | Scenario | Task |
| --- | --- | --- |
| identity-access | 普通用户不能创建账号 | Task 2 |
| identity-access | 停用立即限制访问 | Task 2 |
| identity-access | 初始密码不能直接访问业务 | Task 2 |
| identity-access | 密码重置撤销旧会话 | Task 2 |
| identity-access | 管理员无法下载他人单证 | Task 7 |
| identity-access | 猜测编号与工具调用不能越权 | Task 16 |
| identity-access | 未登录访问受保护资源 | Task 2 |
| identity-access | 返回模型故障信息 | Task 11 |
| shipment-management | 商品分装多个包裹 | Task 3 |
| shipment-management | 缺少数据或装箱不平衡 | Task 3 |
| shipment-management | 有效文件导入多笔订单 | Task 13 |
| shipment-management | 部分行错误 | Task 13 |
| shipment-management | 修改文件后重新校验 | Task 13 |
| shipment-management | 不同用户体验同一案例 | Task 4 |
| shipment-management | 重量修改使报价过期 | Task 5 |
| shipment-management | 商品修改使审核过期 | Task 12 |
| shipment-management | 旧页面覆盖新数据 | Task 3 |
| shipment-management | 刷新处理中的任务 | Task 7 |
| shipment-management | 手机操作与减少动态效果 | Task 18 |
| shipping-quotes | 非支持货物询价 | Task 5 |
| shipping-quotes | AI 解释模拟报价 | Task 16 |
| shipping-quotes | 两包裹分别触发计费规则 | Task 5 |
| shipping-quotes | 某包裹超出渠道限制 | Task 5 |
| shipping-quotes | 最低价不满足时效 | Task 5 |
| shipping-quotes | 没有渠道满足要求 | Task 5 |
| shipping-quotes | 使用旧报价确认方案 | Task 5 |
| shipping-quotes | 审核有疑点仍可询价 | Task 5 |
| document-audit | 真实识别扫描单证 | Task 8 |
| document-audit | Excel 单证包含公式 | Task 14 |
| document-audit | 小包任务未提供海运提单 | Task 12 |
| document-audit | 专项案例缺少必要单证 | Task 12 |
| document-audit | 查看金额差异依据 | Task 12 |
| document-audit | 中英文品名但无编码 | Task 12 |
| document-audit | 商品分装多箱 | Task 12 |
| document-audit | 单据内金额计算错误 | Task 12 |
| document-audit | 不同单证没有相同字段 | Task 12 |
| document-audit | 币种不一致 | Task 12 |
| document-audit | OCR 误读数量后修正 | Task 12 |
| document-audit | 所有适用规则通过 | Task 12 |
| document-audit | 运行验收评测 | Task 18 |
| document-audit | 样本包含预期低质输入 | Task 9 |
| shipment-monitoring | 同票部分包裹未送达 | Task 6 |
| shipment-monitoring | 时间推进与事件可见性 | Task 6 |
| shipment-monitoring | 正常清关未超阈值 | Task 6 |
| shipment-monitoring | 没有扫描更新 | Task 6 |
| shipment-monitoring | 重复推进不重复报警 | Task 6 |
| shipment-monitoring | 后续成功事件解除异常 | Task 6 |
| shipment-monitoring | 推测风险生成英文草稿 | Task 17 |
| shipment-monitoring | 起草前预警已恢复 | Task 17 |
| shipment-monitoring | 重复请求同一草稿 | Task 17 |
| shipment-monitoring | 生成后包裹送达 | Task 17 |
| ai-assistant | 查询任务物流方案 | Task 16 |
| ai-assistant | 恶意单证或工具内容要求越权 | Task 16 |
| ai-assistant | 建议修改包裹重量 | Task 15 |
| ai-assistant | 旧版本或篡改确认 | Task 15 |
| ai-assistant | 重复确认 | Task 15 |
| ai-assistant | 用户要求下单并发邮件 | Task 16 |
| ai-assistant | 并发请求临近阈值 | Task 10 |
| ai-assistant | 达到阈值后使用业务功能 | Task 10 |
| ai-assistant | 月份切换和用量说明 | Task 10 |
| ai-assistant | OCR 完成后模型不可用 | Task 11 |
| ai-assistant | 服务重启中断请求 | Task 7 |
| ai-assistant | 样本比较没有合格模型 | Task 11 |

## 自审记录与交接

- 已按 proposal/design/tasks 与六份 spec 逐场景核对，映射见上表；没有通过增加真实外部动作扩大范围。
- Task 1–6 对应阶段一，Task 7–12 对应阶段二，Task 13–17 对应阶段三，Task 18 最终验收；预算先于真实模型调用，字段契约先于提取，所有工具复用业务服务。
- 参数/结果类型只由其所属任务定义，后续引用 Interfaces；版本化 JSON 隔离3.14与3.11，不把 API 源码引入 worker。数据库锁、并发确认和跨月预留有独立验证项。
- Review Focus 五项均落入对应任务；准确率仅统计自动提取，不把人工修正、低质负例或 needs_review 计入成功。
- 本轮只新增计划及其结构/追踪测试，不引入业务代码，不勾选原 change 的实现任务。运行 `python -m unittest discover -s tests -p test_logistics_plan.py -v`、`openspec validate build-logistics-agent-demo --strict`、`git diff --check` 后提交文档 commit。
- 待用户审阅计划并选择执行方式后才实施。推荐 Subagent-driven：18个任务涵盖认证、并发预算、付费作业和确认边界，逐任务独立评审可尽早发现接口/权限问题。Native 也可由当前会话顺序执行、最后整体验证评审。
