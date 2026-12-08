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
