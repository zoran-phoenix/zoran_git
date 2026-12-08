# 本机启动与验证

当前阶段提供登录、管理员账号基础和中文工作台空页面。业务任务、报价及文档处理按后续任务加入。运行前需启动 Docker Desktop 的 Linux 引擎；Windows 本机不要求安装 Python 3.14 或 Bun。

1. 在仓库根目录复制 `.env.example` 为 `.env`，填写独立随机的 `POSTGRES_PASSWORD`、`SECRET_KEY`、`FIRST_SUPERUSER` 和 `FIRST_SUPERUSER_PASSWORD`。测试环境另填 `TEST_` 前缀变量，使用与日常库不同的密码。`.env` 已忽略，禁止提交真实密钥。
2. 运行 `docker compose --env-file .env config` 核对配置；`docker compose --env-file .env build` 构建镜像。
3. 运行 `docker compose --env-file .env up -d db` 等待数据库健康，然后执行 `docker compose --env-file .env run --rm api uv run alembic upgrade head` 和 `docker compose --env-file .env run --rm api uv run python -m app.initial_data`。初始化命令只能使用显式管理员邮箱和密码；重复运行不会创建第二个首管理员。
4. 运行 `docker compose --env-file .env up -d api frontend`，打开 `http://127.0.0.1:8000`。前端代理 `/api/` 至 API。只有前端绑定本机 `127.0.0.1`，数据库不映射宿主机端口。检查 `docker compose --env-file .env ps`；API 健康路由为 `/api/v1/utils/health-check/`。
5. 停止服务使用 `docker compose --env-file .env down`；重启使用 `docker compose --env-file .env up -d`。`down` 不删除卷；数据库和上传卷会保留。不要对已有用户卷使用 `down -v`。

测试环境固定项目名 `wm-test`，与日常数据卷隔离：`docker compose --env-file .env -p wm-test -f compose.test.yml config`，`docker compose --env-file .env -p wm-test -f compose.test.yml up -d db`，`docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen pytest -q`。前端构建用 `docker compose --env-file .env build frontend`，其中安装冻结的 Bun 依赖并执行 TypeScript/Vite 构建。规划文档检查用 `python -B -m unittest discover -s tests -p test_logistics_plan.py -v`；OpenSpec 检查用 `openspec validate build-logistics-agent-demo --strict`。

当前模板后端测试可能显示 AnyIO 与 pytest 的 `CallSpec2` 弃用警告；该警告不影响现有 37 项通过结果，升级 pytest 10 前必须处理依赖兼容性。
