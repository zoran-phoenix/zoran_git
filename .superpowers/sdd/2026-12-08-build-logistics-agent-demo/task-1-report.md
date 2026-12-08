# Task 1 实施验证记录（进行中）

2026-12-08 恢复后尚无实施commit，保留已有模板改动。

## 控制器实际验证

- `docker compose --env-file .env -p wm-test -f compose.test.yml up -d db`：exit0，测试数据库恢复。
- `docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen pytest tests/integration/test_bootstrap.py -v`：exit0，Python3.14.10，pytest9.2.0，3 passed in 0.16s。
- 警告：anyio pytest_plugin 使用 CallSpec2 的 PytestRemovedIn10Warning；未隐藏，需检查兼容依赖。

## 尚需实施者完成

后端保留功能全回归；前端build；干净隔离环境初始化、迁移、重启健康；中文runbook/upstream；相关导入清理与规划期测试修正；差异自查和commit；完整报告与独立评审。

完整后端验证：`docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen pytest -q`，exit0，37 passed, 1 warning in 3.00s；同AnyIO警告。

前端镜像：`docker compose --env-file .env build frontend` exit0。冻结Bun安装与tsc/Vite步骤命中当前输入缓存，镜像构建成功。

干净卷验证项目wm-bootstrap-verify：新建独立DB/upload卷；旧配置admin@local.test被EmailStr拒绝，创建ignored .env.verify使用bootstrap-admin@example.com（不输出secret）。`docker compose --env-file .env.verify -p wm-bootstrap-verify run --rm api uv run --frozen alembic upgrade head` exit0，升级至ca0f36d8b901；同项目`run --rm api uv run --frozen python -m app.initial_data` exit0，管理员初始化完成。仍需新正式镜像健康/重启。

启动与重启：`docker compose --env-file .env.verify -p wm-bootstrap-verify up -d api frontend` exit0，API/DB healthy；GET http://127.0.0.1:8000/ 与 /api/v1/utils/health-check/ 均200。`restart api frontend` exit0后两路径仍200；前端127.0.0.1:8000，DB无主机端口。使用已有镜像，仍需实施者确认当前源码镜像一致。

实施者补齐docs/runbook.md、docs/upstream.md、初始化导入清理、规划测试允许合法进度、生成客户端/路由。Controller机械清理git diff check指出的6文件空白。规划3测试与OpenSpec严格验证通过。原RED日志未保存，不能声称完整TDD证据。37测试有AnyIO兼容警告。正式镜像健康验证使用已有镜像，当前源码构建一致性待review审查。

提交：f71b0b6 chore: bootstrap pinned FastAPI template；155 files。git diff --cached --check通过，规划3测试通过，工作区干净。独立评审待完成。

当前提交镜像复核：首次 API 构建因 PyPI 下载 hatchling 时 TLS handshake eof 失败；重试 `docker compose --env-file .env.verify -p wm-bootstrap-verify build api` exit0。单独 `build frontend` exit0，实际运行 TypeScript 和 Vite。用两份新镜像 `up -d --force-recreate api frontend` exit0，前端 `/` 与 `/api/v1/utils/health-check/` 均返回 200；`restart api frontend` 后两路径再次 200。两套 Compose `config --quiet` 均 exit0。该复核使用既有隔离验证卷，干净卷迁移与管理员初始化已在上文记录。

提交后当前源码验证：API首次build因PyPI TLS EOF失败，重试`docker compose --env-file .env build api` exit0；`build frontend` exit0（当前输入匹配缓存）。将两镜像tag到wm-bootstrap-verify后up -d api frontend，API/DB healthy，当前镜像GET /与/api/v1/utils/health-check/均200。

## Fix round1

2026-12-08，分支 `codex/logistics-agent-demo`。仅处理 cli-review-result-v2 四项发现，未读取整份历史 diff 或整计划，未创建子代理或评审者。参考 GitHub shadcn-ui/ui 当前 sidebar 实现确认上游也仍使用布局属性过渡，复用现有组件做局部修复。

### 修复及 RED 证据

- 空库流程：`docker compose --env-file .env -p wm-test-fix1-20261208-01 -f compose.test.yml run --rm api uv run --frozen pytest tests/integration/test_bootstrap.py -q`，exit1，3 个 setup error，根因为 `psycopg.errors.UndefinedTable: relation "user" does not exist`。Compose 输出确认此次创建独立 network/test-db-data/test-uploads，未复用或删除已有用户卷。这是本轮真实复现，不是原始实施 RED 的补造。
- runbook 明确测试顺序为 config --quiet → up db → alembic upgrade head → pytest，首次和后续运行一致；新空库须换未用过的项目名，禁止 down -v。
- 管理员负例改为参数化子进程真实运行 `python -m app.initial_data`，覆盖缺邮箱、缺密码、均缺、密码 changethis；另验证显式配置初始化两次仅有一个管理员。新增测试首次执行已通过：既有 Settings 校验和 init 无需修改，不能声称这些负例先 RED。
- 前端 `frontend/tests/sidebar.spec.ts` 使用真实登录、API、生产镜像和 Edge Chromium，无接口 mock。修复前运行 4 failed：桌面两例拒绝 left/right/width 过渡，移动两例实际按钮宽度 28px < 44px。更早登录前置失败来自本机 ignored frontend/.env 将 API 固定为 localhost:8000，而临时前端起在 18000；移到测试项目 127.0.0.1:8000 后得到上述有效 RED。
- 侧栏间隙/宽度改为即时布局，offcanvas 使用 translate，文字使用 opacity，菜单和开关反馈使用 transform；移除 width/height/padding/margin/left/right 过渡。开关移动端 44px、桌面 28px。移动 Sheet 动画 300ms、遮罩 200ms；reduced-motion 关闭 transition/animation，使用同级 data-state 选择器避免动画优先级覆盖。
- 浏览器测试校正：Tailwind transition-transform 实际包含 transform/translate/scale/rotate，均为变换；transition-none 保留 duration 计算值，因此以 transition-property=none 判定关闭。无动画的默认 all/0s 不算布局动画。移动通过真实工作台链接验证关闭抽屉。

### GREEN 命令及结果

- `docker compose --env-file .env -p wm-test-fix1-20261208-01 -f compose.test.yml run --rm api uv run --frozen alembic upgrade head`：exit0，从首迁移升级至 ca0f36d8b901。
- 同新项目 `run --rm api uv run --frozen pytest tests/integration/test_bootstrap.py -q`：exit0，7 passed，1 warning，1.73s。验证后同项目 `down`，不带 -v，保留卷。
- `docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen alembic upgrade head`：exit0。
- `docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen pytest -q`：exit0，41 passed，1 warning，4.50s。警告仍是 AnyIO CallSpec2 / pytest 10 兼容性，未隐藏。
- `docker compose --env-file .env build frontend`：修复后两次 exit0，实际执行冻结依赖后的 TypeScript/Vite build；无 network transient 失败。
- 两套 `docker compose --env-file .env config --quiet` / `docker compose --env-file .env -p wm-test -f compose.test.yml config --quiet`：exit0，不输出展开配置或秘密。
- 浏览器准备：`docker compose --env-file .env -p wm-test -f compose.test.yml up -d api`，`docker compose --env-file .env -p wm-test -f compose.test.yml run --rm api uv run --frozen python -m app.initial_data` 均 exit0；后端全回归清理用户后再执行一次初始化成功。
- 临时 `$env:TEMP/wm-fix1-browser.yml` 仅添加 frontend，image 为 `wm-agent-implementation-frontend:latest`，端口 `127.0.0.1:8000:80`；`docker compose --env-file .env -p wm-test -f compose.test.yml -f "$env:TEMP/wm-fix1-browser.yml" up -d frontend` exit0。只操作 wm-test 及本轮新项目，未关闭其他项目容器，未改全局配置或安装系统工具。
- 设置 `PLAYWRIGHT_BASE_URL=http://localhost:8000`、`PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe` 后，从根目录执行 `node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts frontend/tests/sidebar.spec.ts --project chromium --no-deps --reporter line --workers 1`：exit0，4 passed，3.9s。覆盖桌面展开/折叠宽度和文字 opacity、禁止布局过渡、390×844 移动按钮宽高≥44、抽屉开关、普通/减少动态效果两种模式。Playwright 显示 NO_COLOR/FORCE_COLOR 环境提示，不影响结果。
- `python -B -m unittest discover -s tests -p test_logistics_plan.py -v`：exit0，3 passed；`openspec validate build-logistics-agent-demo --strict`：exit0。

范围限制：本轮只验证 Chromium 桌面与手机视口；独立复审由控制器负责。原始 Task1 RED 日志仍无法验证，本轮不补造。未提交任何环境配置或浏览器失败快照。


## Fix round2

2026-12-08；BASE `29b12a70f0fac938fd1a3e7f1c3b34e1c6f96328`。只处理 rereview-1 新增 Important：提交完整可复现的浏览器测试栈。未创建子代理，未改计划/spec/业务组件或全局配置。

### 修改与复现

- 修复前执行 `docker compose --env-file .env -p wm-test-fix2-20261208-01 -f compose.test.yml build frontend`：exit1，`no such service: frontend`。
- `docker ps` 标签确认 8000 的 `wm-test-frontend-1` 属于本仓库 wm-test，config_files 包含 TEMP 的 wm-fix1-browser.yml；未停止/重建它或其他项目。本轮全新项目使用独立 18000。
- compose.test.yml 提交 frontend，复用正式 frontend/Dockerfile 与 nginx.conf；API 增加真实 HTTP healthcheck，frontend 等待 API healthy。默认绑定 `127.0.0.1:${TEST_FRONTEND_PORT:-18000}:80`，API/DB 不发布宿主机端口。
- .dockerignore 排除 frontend/.env 与 frontend/.env.*，避免本机 VITE_API_URL 污染构建，固定由现有同源代理连接同项目测试 API。未改正式 Dockerfile/nginx 或依赖锁。
- sidebar.spec.ts 保留每例空 storageState 与 TEST_ 账号真实登录；新增断言登录响应 200、与当前测试前端同源。沿用环境变量 PLAYWRIGHT_EXECUTABLE_PATH，路径没有硬编码到配置。
- runbook 补齐根目录完整命令：新项目/空卷、冻结构建、迁移、pytest、重新初始化、启动前端/API、Bun 冻结安装、Playwright Chromium 下载或系统浏览器、Windows/Linux 运行命令、端口冲突处理。不读取临时 yml 或未提交 auth 文件。
- 按要求先查找 GitHub 上游参考：模板 master 与固定提交的 frontend/Dockerfile raw URL 均 404；未因此新增依赖或另造实现，使用仓库已提交的正式 Dockerfile/nginx 与 Playwright 环境变量配置。

### 实际验证命令与输出

以下 Compose 命令均在仓库根目录执行，仅使用已存在的 ignored `.env`，未输出展开环境或秘密。项目 `wm-test-fix2-20261208-01` 在运行前没有卷。

```text
docker compose --env-file .env -p wm-test-fix2-20261208-01 -f compose.test.yml config --quiet
exit0，无输出。

docker compose --env-file .env -p wm-test-fix2-20261208-01 -f compose.test.yml build api frontend
exit0：api Built；frontend Built。
前端 RUN bun install --frozen-lockfile 输入命中缓存；实际执行 tsc -p tsconfig.build.json && vite build；2696 modules transformed，built in 441ms。

docker compose --env-file .env -p wm-test-fix2-20261208-01 -f compose.test.yml up -d --wait db
exit0：Created network wm-test-fix2-20261208-01_default；Created volume wm-test-fix2-20261208-01_test-db-data；db Healthy。

docker compose --env-file .env -p wm-test-fix2-20261208-01 -f compose.test.yml run --rm api uv run --frozen alembic upgrade head
exit0：新建 test-uploads 卷；从首迁移升级到 ca0f36d8b901。

docker compose --env-file .env -p wm-test-fix2-20261208-01 -f compose.test.yml run --rm api uv run --frozen pytest -q
exit0：41 passed, 1 warning in 4.47s。
警告：AnyIO pytest_plugin 的 PytestRemovedIn10Warning / CallSpec2，未隐藏。

docker compose --env-file .env -p wm-test-fix2-20261208-01 -f compose.test.yml run --rm api uv run --frozen python -m app.initial_data
exit0：Creating initial data；Initial data created。

docker compose --env-file .env -p wm-test-fix2-20261208-01 -f compose.test.yml up -d --wait api frontend
docker compose --env-file .env -p wm-test-fix2-20261208-01 -f compose.test.yml ps
均 exit0；API/DB healthy；frontend 127.0.0.1:18000->80/tcp，API 无宿主机端口。

docker run --rm --mount "type=bind,source=.,target=/app" -w /app oven/bun:1 bun install --frozen-lockfile
exit0：bun v1.4.5；Checked 337 installs across 551 packages (no changes)。提示锁中 emails workspace 不在磁盘，未改锁。

$env:PLAYWRIGHT_BASE_URL = 'http://127.0.0.1:18000'
$env:PLAYWRIGHT_EXECUTABLE_PATH = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts frontend/tests/sidebar.spec.ts --project chromium --no-deps --reporter line --workers 1
exit0：Running 4 tests using 1 worker；4 passed (4.6s)。
覆盖桌面/移动、普通/减少动态效果；每例真实登录且新增同源/200断言通过。NO_COLOR/FORCE_COLOR 提示仍存在。

(Invoke-WebRequest http://127.0.0.1:18000/api/v1/utils/health-check/ -UseBasicParsing).StatusCode
输出 200。

docker inspect wm-test-fix2-20261208-01-frontend-1 --format '{{index .Config.Labels "com.docker.compose.project.config_files"}} {{json .NetworkSettings.Networks}}'
exit0：config_files 仅本仓库 compose.test.yml；网络仅 wm-test-fix2-20261208-01_default；前端 IP 172.22.0.4。

docker compose --env-file .env -p wm-test-fix2-20261208-01 -f compose.test.yml logs --no-color api | Select-String 'POST /api/v1/login/access-token|GET /api/v1/users/me'
exit0：本轮测试 API 收到来自 172.22.0.4 的四次 POST /api/v1/login/access-token，全部 200 OK；GET /api/v1/users/me 均 200 OK。
这与浏览器同源断言、测试网络隔离共同证明 TEST_ 账号连接本轮测试 API，而非 8000 的既有栈。

docker compose --env-file .env config --quiet
exit0；正式配置仍可解析。

git diff --check
exit0；仅 Git 工作区 LF/CRLF 提示，无空白错误。
```

限制：浏览器实际验证平台为 Windows Edge Chromium，Linux 命令已提供但本轮未执行 Linux 浏览器或 Chromium 下载；未声称跨平台实机验证。保留本轮隔离测试栈供复核，不删除数据卷。无 secret、auth 状态、TEMP yml 或失败快照进入提交。
