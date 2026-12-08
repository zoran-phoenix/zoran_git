# Task2 实施报告

BASE：6b4b850；分支：codex/logistics-agent-demo。独立实施，无子代理/reviewer，无整计划或历史大 diff。读取 task-2-brief、global-context、Task1 报告末尾、identity-access spec、design 认证部分及 runbook。GitHub 固定上游 deps.py raw 读取 HTTP 200，继续复用现有 JWT/Argon2/SQLModel/shadcn，无新依赖。

## 交付

新迁移 d2a7c9e401ab（上游 ca0f36d8b901 不变），所有现有/新账号 must_change_password=True、credential_version=0。JWT 必须包含严格整数版本与 UUID subject。每请求重新读取用户，停用、不存在、非法/旧版本均 401。BusinessUser 限制首登，管理员无首登旁路；普通账号不许调用管理接口。改密清标记并递增版本，管理员重置置标记并递增版本，停用递增版本使重新启用也不能复活旧 token。管理员 API 拒绝创建管理员、角色/owner 注入及修改管理员账号。公开注册/recovery 仍不存在。

中文登录、首次改密、账号管理和设置；改密/退出清 token 与 query cache，401 返回登录，普通 403 不误清登录。白底黑蓝；账号界面 transform/opacity 动画 200ms、按钮 150ms、reduced-motion 禁用、输入 16px/触点44px。管理界面替换原模板的角色编辑菜单，因此删除由本次替换变得无引用的四个 Admin 组件及 PendingUsers，未清理其他旧代码。

Ruling：Task3 才提供 Shipment；本次不实现 owned_shipment、不建假业务 API。通过现有受保护资料/管理接口证明首登限制，后续业务须使用 BusinessUser 并以真实 Shipment owner 查询。
Ruling：沿用 PATCH /users/{id} 的 password 字段执行重置，避免另造 API；不返回密码/散列。UserCreate 内部仍用于显式首管理员初始化，HTTP 层拒绝 is_superuser=True。

## RED → GREEN 证据

日志原件保存在 ignored .superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-2-*.log，未提交环境、秘密、登录态或截图。

1. 独立新项目 wm-test-task2，config --quiet → up -d --wait db → run --rm api uv run --frozen alembic upgrade head（均 exit0）。不操作其他测试项目，不删除卷。首次镜像解析耗时，未计为红灯。
2. `docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen pytest tests/api/test_identity.py -q --tb=short`：RED 13 failed、3 passed，缺标记/撤销/拒绝注入断言失败；task-2-red.log。三个普通管理权限用例原本已通过，不伪称先红。
3. E2E 实施前在 Task1 18000 测试前端运行 identity.spec.ts：2 failed，中文登录按钮尚不存在，task-2-e2e-red.log。后续只使用独立18001。
4. 自查创建 owner 注入：暂去掉新增 extra=forbid，真实接口 test_create_cannot_accept_owner 返回200导致失败（task-2-owner-red.log）；恢复后全回归通过。首登管理员补充检查执行即通过，不声称它单独先红。
5. 首轮 E2E 实施后失败：登录后导航竞争、停用提交未完成即请求；对照页面快照/API顺序定位，等待工作台与启用按钮出现后再发请求。未加 sleep、未 mock。

## 最终命令与结果

均在仓库根目录，除标注 frontend。TEST 凭据来自 ignored .env，从未打印展开配置。

- `docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen alembic upgrade head`：exit0，新库先上游 head 再新迁移；task-2-migration.log。
- `docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen pytest -q --tb=short`：exit0，59 passed，1 warning，7.59s；task-2-final-backend.log。覆盖18项identity场景、模板用户/散列/初始化回归。AnyIO CallSpec2 弃用警告保留。
- pytest 清用户后 `docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen python -m app.initial_data`：exit0；task-2-final-init.log。未直接改数据库绕过管理员首改。
- OpenAPI：`docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen python -c "import json; from app.main import app; print(json.dumps(app.openapi()))" > frontend/openapi.json`；frontend目录 `node ../node_modules/@hey-api/openapi-ts/bin/run.js`：exit0；生成client后仅清生成器空行尾空格。
- frontend目录 `node ../node_modules/typescript/bin/tsc -p tsconfig.build.json`：exit0。本机 Vite 因缺 @rolldown/binding-win32-x64-msvc 不能启动，未改锁/全局安装，改用以下正式容器构建。
- `$env:TEST_FRONTEND_PORT='18001'` 后 `docker compose --env-file .env -p wm-test-task2 -f compose.test.yml build frontend`：exit0，冻结依赖 + tsc + Vite build；task-2-final-build.log。
- 同项目 `up -d --wait api frontend`：exit0；`ps` API/DB healthy、前端127.0.0.1:18001、API无宿主机端口。其他项目未停止。
- 设置 PLAYWRIGHT_BASE_URL=http://127.0.0.1:18001、PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe；`node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts --project chromium --no-deps --reporter line --workers 1`：exit0，6 passed，14.3s；task-2-final-e2e.log。空storageState、真实账号/API，首管理员真实UI改密后真实API恢复测试密码；创建→首登限制→改密清态→正常登录→停用401→启用→重置撤销→新初始密码限制→退出。桌面及390×844/reduced-motion，另4项侧栏回归。trace/video/screenshot关闭；NO_COLOR/FORCE_COLOR提示保留。
- `docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen ruff check app/api/deps.py app/api/routes/login.py app/api/routes/users.py app/core/security.py app/crud.py app/models.py tests/api/test_identity.py tests/api/routes/test_users.py tests/conftest.py tests/crud/test_user.py tests/utils/user.py tests/utils/utils.py`：exit0，All checks passed。
- 两套 compose config --quiet：exit0；`python -B -m unittest discover -s tests -p test_logistics_plan.py -v`：3 passed；`openspec validate build-logistics-agent-demo --strict`：valid；git diff --check：exit0。

## Self-review

按认证链（登录→JWT→每请求DB校验→首改依赖）、所有现有用户入口、初始化、fixture、客户端及清态逐一检查。fixtures通过真实改密接口完成首改，不修改生产初始化行为。改密、重置、停用均有旧token真实接口检查；错误版本/无版本/非法UUID为401；管理员首改无旁路；角色/owner拒绝；秘密不在UserPublic。仅本次作者self-review，无独立评审，按用户要求不创建reviewer。

限制：仅Windows Edge Chromium实测，未验证Firefox/WebKit/Linux浏览器；Shipment归属/队列工具留Task3及后续实体任务。保留独立测试栈/卷供复核。未执行OCR/模型付费测试（与Task2无关）。并发密码变更未做数据库锁压力测试；当前任务验证顺序完成操作后的凭证立即撤销。

## Important 并发凭证修复（2026-12-08）

修复 BASE：0f88509a253efdee49280785e50162c3a59a1ab3。独立执行，无子代理。先读本目录 task-2-review-result.md、task-2-brief.md、task-2-report.md；只处理 Important 并发版本丢失与旧请求覆盖。GitHub SQLAlchemy session.py 已读取，采用现有 SQLModel/SQLAlchemy 的 refresh(with_for_update=True)、get(populate_existing=True, with_for_update=True)，无新依赖/迁移/通用框架。

### 改动与串行化语义

凭证写入专用认证依赖在原 JWT 验证后，锁定并刷新操作者，重新比对 active/version；管理员权限与首改限制在刷新后检查。自己的改密在此锁内验证 current_password，写密码/标记/版本并提交；旧 token 请求不能覆盖已完成的 reset/change/disable。管理员更新先锁操作者，再锁定并刷新目标账号，锁后检查目标管理员身份与邮箱冲突。CRUD update_user 同样锁后刷新，保护直接调用者。所有锁由同一个 Session 持有到 commit/rollback，不仅原子 increment。两个有效管理员 reset 按锁顺序执行，各增一次版本；后提交者替换密码并撤销前一次 token。恢复账号不倒退版本，reset 不复活已停用账号。

### 确定性 RED → GREEN 与命令

命令均在仓库根目录，环境来自 ignored .env（不是名为 ignored.env 的新文件）。所有 compose 操作限定 -p wm-test-task2 -f compose.test.yml；未删卷、未触碰其他项目。新测试用真实 PostgreSQL Session + ThreadPoolExecutor + 两个 Events：旧 session 已完成认证并缓存目标后发信号，另一个真实 API session 完成提交（及必要的 token 签发）后再释放旧请求。无 sleep、无随机压力、无 DB mock；10 秒只用于事件/任务超时保护。测试直接调用真实依赖与路由/CRUD，其他事务通过真实 HTTP API；删除锁后刷新/版本复核会破坏对应断言。

- `docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen alembic upgrade head`：exit0，先迁移既有独立测试库，无 schema 变更。
- 实施前 `... pytest tests/api/test_credential_concurrency.py -q --tb=short`：RED，pytest exit1，6 failed、1 passed。两次 reset 后第一次 token 错误返回200；reset/change/disable/disable_restore 后旧改密错误成功；reset 后旧 disable 丢失版本。restore 原本通过，不计为 RED。原始失败展开含临时测试凭证，日志已替换为脱敏失败摘要；之后统一 --tb=no，不保留凭证。PowerShell 后接读取日志的命令返回0，pytest 的实际 exit1 由失败摘要和 compose 输出确认，不冒称 RED 命令成功。
- 首轮 GREEN：11 passed、1 warning；后补 reset/disable 双向与 CRUD 入口保护，最终新增14项。后补覆盖不单独宣称先红。
- `docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen pytest -q --tb=no`：exit0，73 passed、1 warning，12.35s（含所有原有后端测试）。日志 task-2-fix-backend.log。
- `docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen ruff check app/api/deps.py app/api/routes/login.py app/api/routes/users.py app/core/security.py app/crud.py app/models.py tests/api/test_credential_concurrency.py tests/api/test_identity.py tests/api/routes/test_users.py tests/conftest.py tests/crud/test_user.py tests/utils/user.py tests/utils/utils.py`：exit0，All checks passed。
- 额外全目录 `... ruff check app tests` 曾 exit1：本次 users.py 导入排序已修正；既存 app/initial_data.py:1 I001 未修改，避免越界修复。全目录 Ruff 不宣称通过。
- `python -B -m unittest discover -s tests -p test_logistics_plan.py -v`：exit0，3 passed；`git diff --check`：exit0。

### 自审与风险

逐项检查认证依赖、路由、CRUD、调用者及测试：锁后刷新避免 identity map 旧快照；版本复核拒绝失效操作者；权限与当前密码检查不早于锁；reset/disable/restore 使用同一目标锁；SQLModel 仅更新请求字段，不从旧状态还原 active。重置 token 的断言通过真实 /users/me 请求，版本和最终散列通过 DB 验证，未打印密码/token/散列。无 UI/API schema 变化，不重跑浏览器、不生成客户端。两处报告保持一致。无独立 reviewer，只有作者自审。

剩余风险/边界：使用 PostgreSQL 默认 READ COMMITTED 事务语义；对同一操作者的凭证操作会排队，锁覆盖密码散列耗时。未做吞吐/压力测试，不把确定性回归宣称为压力验证。保留既存 AnyIO CallSpec2 弃用警告及上述无关 Ruff 问题。本修复不改登录时旧散列升级流程或其他资料写入。测试结束会按原 fixture 清理测试账号；测试栈与卷保留，无生产数据操作。没有反复阻塞，不涉及三次重试上限。


## Fix round2（2026-12-09）

BASE：81b973a0fdfca2bee5015e03fa18c2c20a3b2a98。独立执行，无子代理。先读取同目录 task-2-rereview1-result.md 与报告末尾，限定修复新 Important：管理员 A/B 交叉 PATCH 先锁自己再锁对方导致死锁。GitHub SQLAlchemy query.py 上游读取成功，核对 with_for_update 与 populate_existing 的组合，复用已有依赖，无新依赖/迁移。

### 根因与最小修改

原依赖锁操作者，路由锁目标；交叉请求形成环。凭证锁助手现在对操作者/目标 UUID 去重、升序逐行 SELECT FOR UPDATE + populate_existing；管理员 PATCH 使用带目标 ID 的依赖，自己的改密仍只锁自己。所有锁取得后重新检查 active/credential_version；随后检查首改限制、管理员权限；目标管理员禁改仍在锁后，当前密码仍在自己的行锁内验证。等待期间操作者被删除返回401。路由/CRUD 对已经持有的目标锁再次刷新不会引入新锁序。未以未锁目标的提前403掩盖并发，未添加死锁 catch/重试/假成功，未退回原子 increment。

### RED → GREEN 与真实锁证据

新增 tests/api/test_credential_lock_order.py，真实 HTTP TestClient 请求、独立 PostgreSQL session 和第三观察连接。仅覆盖 get_db 以设置测试超时/记录连接，认证依赖、路由、CRUD、SQL 均真实执行；SQLAlchemy after_cursor_execute / before_commit 仅作为 Events 同步点，不伪造数据库结果。交叉测试先暂停第一个已取得的行锁，再发第二请求：旧实现等到第二请求也取得自己行锁后同时释放；新实现以 pg_blocking_pids 确认第二请求等待第一个事务后释放。最终分别覆盖低 UUID/高 UUID 操作者先启动。无 sleep，无概率压力。Event/观测期限5秒、future10秒，PostgreSQL lock_timeout6秒、statement_timeout8秒；finally 释放 Events、移除监听及 dependency override。

所有命令在仓库根目录，仅使用 wm-test-task2，环境文件为现有 Git ignored `.env`（沿用上轮约定；没有名为 envignored.env 的文件），未输出秘密/展开配置、未操作其他项目/删除卷。pytest 使用 --tb=no 避免失败上下文泄漏随机凭证。

- RED：`docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen pytest tests/api/test_credential_lock_order.py -q -s --tb=no`，exit1，`cross PATCH: statuses=[500, 403], deadlocks=['40P01']`；`1 failed, 1 passed, 1 warning in 2.17s`。死锁由真实 PostgreSQL SQLSTATE 40P01 证明；持锁至提交测试原已通过，不声称其先红。
- 初次 GREEN：`docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen pytest tests/api/test_credential_lock_order.py tests/api/test_credential_concurrency.py -q -s --tb=no`，exit0，`16 passed, 1 warning in 5.99s`。随后补反方向与两行 NOWAIT 观察，纳入最终全回归。
- 最终（包括删除操作者检查的最终代码）：`docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen pytest -q -s --tb=no`，exit0，`76 passed, 1 warning in 13.88s`。原件 task-2-fix-round2-backend.log；保留既存 AnyIO CallSpec2 弃用警告。真实输出：

```text
cross PATCH: second blocked by first in PostgreSQL
cross PATCH: statuses=[403, 403], deadlocks=[]
cross PATCH: second blocked by first in PostgreSQL
cross PATCH: statuses=[403, 403], deadlocks=[]
commit: actor+target NOWAIT=55P03; second blocked; uncommitted version=0
commit: both PATCH=200; committed version=2
```

提交前测试在第一请求 before_commit 暂停，第二管理员重置同一目标；pg_blocking_pids 证明真实等待，额外连接对操作者和目标分别 FOR UPDATE NOWAIT 均获55P03，普通读取仍见未提交前版本0。释放后两个 PATCH 均200、版本2，证明实际锁等待及两行锁持有到提交，而非只靠代码推导或原子版本递增。

- 改动相关 Ruff：`docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen ruff check app/api/deps.py app/api/routes/users.py tests/api/test_credential_lock_order.py tests/api/test_credential_concurrency.py`，exit0，`All checks passed!`。首次检查发现新测试无用 User 导入，删除后通过。
- 全目录 Ruff：`docker compose --env-file .env -p wm-test-task2 -f compose.test.yml run --rm api uv run --frozen ruff check app tests`，exit1，仅既存 `app/initial_data.py:1:1 I001 Import block is un-sorted or un-formatted`，与上轮报告一致，遵守范围限制未修改，不宣称全目录 Ruff 通过。
- `python -B -m unittest discover -s tests -p test_logistics_plan.py -v`，exit0，`Ran 3 tests in 0.003s / OK`；`git diff --check`，exit0。

### 自审与边界

逐项核对认证依赖所有调用者、路由和直接 CRUD：管理员 HTTP PATCH 在任何凭证行锁之前就确定完整锁集合并排序；单行改密与直接 CRUD 不会构成反向多行锁环。锁后刷新与原有权限/首改/版本/当前密码检查保留，原14项凭证并发回归全部通过。新增测试能在原实现稳定捕获40P01，并在两个请求方向验证真实阻塞后得到403，不能以未锁提前拒绝来通过测试。成功提交测试观测两个真实行锁与提交可见性。生产修改仅 deps.py 和 users.py；无全局异常捕获，无相邻代码清理。两份报告全文同步。只有作者自审，无独立评审。

CONCERNS：全目录 Ruff 的上述既存 I001 和 AnyIO 警告保留。无 UI/schema 改动，未重跑浏览器；未做吞吐/压力测试，仅确定性 PostgreSQL 并发回归。无重复阻塞，未触发同阻塞三次 BLOCKED。保留测试栈及卷。
