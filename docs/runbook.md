# 本机启动与验证

当前阶段提供登录、管理员账号基础和中文工作台空页面。业务任务、报价及文档处理按后续任务加入。运行前需启动 Docker Desktop 的 Linux 引擎；Windows 本机不要求安装 Python 3.14 或 Bun。

1. 在仓库根目录复制 `.env.example` 为 `.env`，填写独立随机的 `POSTGRES_PASSWORD`、`SECRET_KEY`、`FIRST_SUPERUSER` 和 `FIRST_SUPERUSER_PASSWORD`。测试环境另填 `TEST_` 前缀变量，使用与日常库不同的密码。`.env` 已忽略，禁止提交真实密钥。
2. 运行 `docker compose --env-file .env config` 核对配置；`docker compose --env-file .env build` 构建镜像。
3. 运行 `docker compose --env-file .env up -d db` 等待数据库健康，然后执行 `docker compose --env-file .env run --rm api uv run alembic upgrade head` 和 `docker compose --env-file .env run --rm api uv run python -m app.initial_data`。初始化命令只能使用显式管理员邮箱和密码；重复运行不会创建第二个首管理员。
4. 运行 `docker compose --env-file .env up -d api frontend`，打开 `http://127.0.0.1:8000`。前端代理 `/api/` 至 API。只有前端绑定本机 `127.0.0.1`，数据库不映射宿主机端口。检查 `docker compose --env-file .env ps`；API 健康路由为 `/api/v1/utils/health-check/`。
5. 停止服务使用 `docker compose --env-file .env down`；重启使用 `docker compose --env-file .env up -d`。`down` 不删除卷；数据库和上传卷会保留。不要对已有用户卷使用 `down -v`。

测试栈只使用 `.env` 中的 `TEST_` 配置，API/DB 不发布宿主机端口。前端默认独立绑定 `127.0.0.1:18000`，基地址为 `http://127.0.0.1:18000`；正式前端仍使用 8000。测试前端复用正式 Dockerfile/nginx，通过容器网络代理到**同一测试项目**的 `api:8000`。Docker 构建排除 `frontend/.env*`，使用同源 `/api/`，不读取本机 Vite 地址。

从仓库根目录执行以下命令（PowerShell 与 Linux shell 均可逐行执行）。验证全新空库时，将所有 `wm-test` 换为同一个从未使用过的项目名，例如 `wm-test-fix2-20261208-01`；Compose 自动创建独立网络和卷，不删除已有卷。

```
docker compose --env-file .env -p wm-test -f compose.test.yml config --quiet
docker compose --env-file .env -p wm-test -f compose.test.yml build api frontend
docker compose --env-file .env -p wm-test -f compose.test.yml up -d --wait db
docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen alembic upgrade head
docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen pytest -q
docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen python -m app.initial_data
docker compose --env-file .env -p wm-test -f compose.test.yml up -d --wait api frontend
docker compose --env-file .env -p wm-test -f compose.test.yml ps
```

测试 fixture 只初始化账号，不创建表，不能省略迁移。后端 pytest 会清理账号，所以浏览器测试前必须重新初始化，不可同时执行两者。`ps` 应显示 API/DB healthy；访问 `http://127.0.0.1:18000/api/v1/utils/health-check/` 应返回 200。

浏览器回归需要本机 Node.js；依赖继续使用根目录 `bun.lock`。如本机有 Bun，在根目录执行 `bun install --frozen-lockfile`；没有 Bun 时，可通过 Docker 安装同一份冻结依赖（下面的绑定路径语法兼容 PowerShell/Linux，无需全局安装 Bun）：

```
docker run --rm --mount "type=bind,source=.,target=/app" -w /app oven/bun:1 bun install --frozen-lockfile
node node_modules/@playwright/test/cli.js install chromium
```

如使用已安装的 Chromium/Edge，可跳过下载，并通过当前终端的 `PLAYWRIGHT_EXECUTABLE_PATH` 指定绝对路径。Windows PowerShell：

```powershell
$env:PLAYWRIGHT_BASE_URL = "http://127.0.0.1:18000"
# 可选，使用系统浏览器时才设置
$env:PLAYWRIGHT_EXECUTABLE_PATH = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts frontend/tests/sidebar.spec.ts --project chromium --no-deps --reporter line --workers 1
```

Linux（使用 Playwright 下载的 Chromium；系统缺库时按 Playwright 提示安装系统依赖）：

```sh
export PLAYWRIGHT_BASE_URL=http://127.0.0.1:18000
# 可选：export PLAYWRIGHT_EXECUTABLE_PATH=/usr/bin/chromium
node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts frontend/tests/sidebar.spec.ts --project chromium --no-deps --reporter line --workers 1
```

仅侧栏回归预期 `4 passed`。`sidebar.spec.ts` 每次使用空浏览器状态和 `.env` 中 `TEST_FIRST_SUPERUSER` / `TEST_FIRST_SUPERUSER_PASSWORD` 真实登录，并断言登录响应为 200 且与测试前端同源；`--no-deps` 跳过模板 setup，不依赖 `playwright/.auth/user.json` 或临时 Compose 文件。

端口冲突时先用 `docker ps` 核对 Compose 项目标签，不停止其他项目；只在本项目 `.env` 中设置未占用的 `TEST_FRONTEND_PORT`（例如 18001），再 `up -d --wait api frontend`，并将上述基地址和健康检查 URL 同步改为该端口。结束后使用同一项目参数执行 `docker compose --env-file .env -p wm-test -f compose.test.yml down`，保留卷，不使用 `down -v`。

规划文档检查用 `python -B -m unittest discover -s tests -p test_logistics_plan.py -v`；OpenSpec 检查用 `openspec validate build-logistics-agent-demo --strict`。

当前模板后端测试可能显示 AnyIO 与 pytest 的 `CallSpec2` 弃用警告；该警告不影响现有 37 项通过结果，升级 pytest 10 前必须处理依赖兼容性。


## 账号生命周期（Task2）

首管理员也必须首次改密。显式 `python -m app.initial_data` 仅在账号不存在时创建；重复初始化不恢复环境密码、不清除改密标记。已有库先运行 `alembic upgrade head`，新迁移将已有账号标为需改密并拒绝不含 credential_version 的旧 JWT。

使用环境中显式初始凭据登录后，只能查看自身身份、修改密码和退出；直接访问工作台、设置、账号管理会转到中文改密页。输入当前密码、至少 8 位且不同的新密码，成功后旧 token 失效、前端清理登录态，使用新密码重新登录。密码上限 128 位。

管理员完成改密后，在“账号管理”开通普通账号，输入邮箱、姓名和初始密码。账号默认启用且必须首次改密；不能创建管理员、修改管理员账号或授予业务权限。停用提交成功后，后续请求立即返回 401；重新启用不会恢复旧会话。重置密码后旧会话立即撤销，新初始密码仍需修改。接口不返回密码或密码散列。临时初始密码应通过受控方式交付用户，勿写入日志或截图。

后续业务路由统一使用 `BusinessUser` / `require_business_user`，每请求查询 active、credential_version 并拒绝未改密账号，无 superuser 旁路。Task2 尚无 Shipment 实体，未提供假任务列表；`owned_shipment` 在 Task3 随真实实体实现。

完整浏览器回归（先 pytest、再初始化、再启动同一测试栈，勿并发）：

```powershell
$env:PLAYWRIGHT_BASE_URL = "http://127.0.0.1:18000"
$env:PLAYWRIGHT_EXECUTABLE_PATH = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts --project chromium --no-deps --reporter line --workers 1
```

预期 `6 passed`。identity.spec.ts 使用真实管理员 UI 开通账号、普通用户 UI 首登改密、API 验证停用、UI 重置与再次改密限制；覆盖桌面和 390px 移动端减少动态效果。初始化后的首管理员会通过真实 UI 改密，再通过真实 API 恢复 TEST 环境密码以便侧栏回归使用；不直接更新数据库标记。只对隔离测试库运行。测试不保存 trace/video/screenshot，避免密码进入附件。

测试后端：`docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen pytest -q`。会清理测试账号，之后须重新初始化。多个测试项目已存在时使用自己的项目名与未占用端口，例如 `wm-test-task2` 与终端 `TEST_FRONTEND_PORT=18001`，不停止其他项目。

重新生成前端 client：在根目录执行 `docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen python -c "import json; from app.main import app; print(json.dumps(app.openapi()))" > frontend/openapi.json`，然后在 frontend 目录运行 `node ../node_modules/@hey-api/openapi-ts/bin/run.js`；生成文件按项目格式清除空行末尾空格。使用 `docker compose --env-file .env -p wm-test -f compose.test.yml build frontend` 执行冻结依赖、TypeScript 和 Vite 构建。本机 node_modules 若缺 Windows rolldown 原生绑定，使用此容器构建，无须改锁或安装全局工具。
