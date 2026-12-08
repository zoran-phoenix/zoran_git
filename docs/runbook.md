# 本机启动与验证

当前阶段提供登录、管理员账号基础和中文工作台空页面。业务任务、报价及文档处理按后续任务加入。运行前需启动 Docker Desktop 的 Linux 引擎；Windows 本机不要求安装 Python 3.14 或 Bun。

1. 在仓库根目录复制 `.env.example` 为 `.env`，填写独立随机的 `POSTGRES_PASSWORD`、`SECRET_KEY`、`FIRST_SUPERUSER` 和 `FIRST_SUPERUSER_PASSWORD`。测试环境另填 `TEST_` 前缀变量，使用与日常库不同的密码。`.env` 已忽略，禁止提交真实密钥。
2. 运行 `docker compose --env-file .env config` 核对配置；`docker compose --env-file .env build` 构建镜像。
3. 运行 `docker compose --env-file .env up -d db` 等待数据库健康，然后执行 `docker compose --env-file .env run --rm api uv run alembic upgrade head` 和 `docker compose --env-file .env run --rm api uv run python -m app.initial_data`。初始化命令只能使用显式管理员邮箱和密码；重复运行不会创建第二个首管理员。
4. 运行 `docker compose --env-file .env up -d api frontend`，打开 `http://127.0.0.1:8000`。前端代理 `/api/` 至 API。只有前端绑定本机 `127.0.0.1`，数据库不映射宿主机端口。检查 `docker compose --env-file .env ps`；API 健康路由为 `/api/v1/utils/health-check/`。
5. 停止服务使用 `docker compose --env-file .env down`；重启使用 `docker compose --env-file .env up -d`。`down` 不删除卷；数据库和上传卷会保留。不要对已有用户卷使用 `down -v`。

测试环境固定项目名 `wm-test`，与日常数据卷隔离。首次空库和后续运行均按顺序执行：

```powershell
docker compose --env-file .env -p wm-test -f compose.test.yml config --quiet
docker compose --env-file .env -p wm-test -f compose.test.yml up -d db
docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen alembic upgrade head
docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen pytest -q
```

测试 fixture 只初始化账号，不创建表，因此不能省略迁移。验证全新空库时，将以上命令的 `wm-test` 全部换为一个从未使用过的独特项目名（例如 `wm-test-fix1-20261208-01`），由 Compose 创建独立卷；绝不删除现有用户卷。验证后可用相同项目参数执行 `down`，保留卷，不使用 `down -v`。

前端构建用 `docker compose --env-file .env build frontend`，其中安装冻结的 Bun 依赖并执行 TypeScript/Vite 构建。侧栏浏览器回归位于 `frontend/tests/sidebar.spec.ts`，使用真实测试 API 及 `TEST_` 管理员账号；从 `frontend` 目录设置 `PLAYWRIGHT_BASE_URL` 为测试前端地址后运行 `node ../node_modules/@playwright/test/cli.js test tests/sidebar.spec.ts --project chromium --no-deps --reporter line --workers 1`。可用 `PLAYWRIGHT_EXECUTABLE_PATH` 指定现有 Chromium 浏览器。测试前先迁移并执行 `python -m app.initial_data`，不要与会清空账号的后端 pytest 同时运行。构建上下文中的 `frontend/.env` 若设置 `VITE_API_URL`，需确保它指向此测试前端的 `/api` 代理地址。规划文档检查用 `python -B -m unittest discover -s tests -p test_logistics_plan.py -v`；OpenSpec 检查用 `openspec validate build-logistics-agent-demo --strict`。

当前模板后端测试可能显示 AnyIO 与 pytest 的 `CallSpec2` 弃用警告；该警告不影响现有 37 项通过结果，升级 pytest 10 前必须处理依赖兼容性。
