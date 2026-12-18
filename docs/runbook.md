# 本机启动与验证

2026-12-11 百炼真实运行状态优先见 [baseline](../reports/bailian-real-baseline.md)：北京单候选已授权，28 原件和 24 CPU OCR 已完成；首个统一预算请求 HTTP403 即停止。永久项目 `wm-bailian-real` 不得 pytest/reset/drop/restore，不得换库重置额度。当前 spent=0、uncertain reserved=0.0607128、remaining=39.9392872 CNY，所有功能共用上海自然月 40 元阈值。固定 run 不重发，未知预留保留；三个授权/选型开关结束时全 false。后续需控制器核对北京 workspace/key/model 权限，不能把 403 或不完整评分当质量结论。旧章节“未授权/无真实调用/必须双候选”仅为历史，不再作为本次前提；独立 acceptance 和助手/草稿语义仍 pending。

当前阶段提供登录、账号管理、多包裹任务、模拟报价轨迹，以及受保护单证上传和持久化处理状态。CPU OCR、固定 Excel 解析、本地审核与确认式助手/草稿接口已实现；本机真实模型与冻结验收范围以 [OpenSpec 验收清单](../openspec/changes/archive/2026-12-18-build-logistics-agent-demo/tasks.md#当前验收清单) 为准。各 Task 章节保留当时的交付及验证范围。运行前需启动 Docker Desktop 的 Linux 引擎；Windows 本机不要求安装 Python 3.14 或 Bun。

## 受保护原件与作业（Task7）

独立测试项目只使用 `docker compose --env-file .env.task7 -p wm-test-task7 -f compose.test.yml`，ignored env 设置 `TEST_FRONTEND_PORT=18007`。先 `build api frontend`，再 `run --rm api uv run alembic upgrade head`（新增 b72000000001）、`run --rm api uv run python app/initial_data.py`，最后 `up -d api frontend`。禁止删除卷或操作其他项目。测试顺序为后端 pytest → 重新初始化管理员 → 浏览器；不要并发清理测试账号。

任务详情“单证与原件”选择小包（发票/装箱单）或四类专项（另含提单/报关单），上传后返回202与持久化job。单文件≤20 MiB，PDF≤20页，图片≤25,000,000像素，XLSX解压总量≤50 MiB、所有工作表数据行总计≤5000（每表首个非空行为表头）。ZIP中央目录先校验，再有界读取；不解压到磁盘。拒加密、公式、宏、外链、嵌入内容、不支持格式或扩展名不匹配。XLSX仅发票/装箱单，需隐藏或普通 `_template` 表A1标识 `wm-document-invoice-v1` / `wm-document-packing_list-v1`；本阶段只验证文件和模板身份，不执行字段提取或判定审核通过，正式固定字段布局后续实现。

XLSX 资源边界：先检查所有 ZIP entry 声明解压字节总和 ≤52,428,800，再逐 entry 以最多64KiB读取并核验实际长度和累计量。所有 `.xml` / `.rels`（含样式、共享字符串、未使用 parts）使用同一个 defusedxml 安全流式回调，不保留整份 XML、不构树、不二次交给 openpyxl 解析；DTD/实体/外部引用拒绝422。整本累计最多2,000,000节点、500,000个共享字符串、134,217,728字符的文本/展开标签名/属性；单 part 嵌套深度≤64，单单元格或共享字符串值≤1,000,000字符。等值允许，超限返回413并明确指出节点、深度、文本、单值或共享字符串。工作表只计有值的实际行，每表首个非空行作表头；行号稀疏不计为空数据，不按最大行号拒绝。

这些默认值是本阶段上传校验的明确资源策略：2百万节点容纳5000行、约100列常规单元格及样式元数据，50万个共享字符串对应同等宽度，64层远高于普通OOXML层次，百万字符单值远高于Excel常规单元格长度。展开名称/属性也计预算，128Mi字符避免长命名空间放大而不以小文本阈值误拒正常模板。它们不是通用Excel兼容性承诺；极宽表或异常复杂样式仍可能413，调整前应测量真实模板，不关闭边界。本轮无真实生产模板全集可验证。

解析器每次最多接收8KiB，未完成 token 缓冲≤65,536字节（检测超限最多多读1字节即413），覆盖长属性、标签、注释、处理指令和字符引用；命名空间URI≤1024字符，避免属性名展开放大。每次feed后清除ElementTree名称缓存与Expat intern缓存，不随不同名称持续增长。单值文本在追加前检查百万字符上限，普通文本不保留；仅保留模板定位与计数所需状态。正常OOXML命名空间远小于1024字符。Docker镜像已安装冻结依赖而PyPI不可达时，本轮可使用 `uv run --no-sync` 执行迁移、测试与Ruff；不会重新解析或更新锁文件。

原名只存元数据，内部随机无扩展文件保存在持久化 `/app/uploads`，不挂静态目录。原件端点 `/api/v1/documents/{id}/original` 校验认证和owner（管理员无旁路），流式下载带 private/no-store；浏览器经带认证头客户端取得Blob预览PDF/图片，URL不含token。Excel此阶段仅可下载，不伪造单元格证据。事务或文件失败仅清理本次新建文件，不删除调用方原件。进程硬退出可能留下未提交孤立文件；无自动清理策略，勿根据原名删文件。

作业状态pending/running/succeeded/failed/interrupted，持久化输入版本、阶段结果、真实UTC心跳、worker与attempt。可信执行端认领采用User→Shipment→Job的SKIP LOCKED事务，提交前再次复查账号与源版本；失心跳超过2分钟标中断（读取状态或显式maintenance调用时检查）。完成阶段先保存结果再排下一阶段；HTTP不执行长作业。Task7未启用执行器，上传保持排队且明确尚未识别；Task8/11接入真实执行，不用空结果模拟成功。过期结果保留历史，不覆盖当前；重试仅限失败/中断且源仍有效的作业，从未完成阶段开始，未知付费用量绝不自动重试。

跨运行时只传 `contracts/job-v1.schema.json` 的JSON，不导入API源码；UUID、Decimal、UTC时间为字符串。契约payload只含document_id等逻辑标识，不含用户可见内部路径，不支持任意URL。worker未来按可信存储与数据库访问解析原件。Task4案例当前没有源原件，复制不创建假文件/假解析结果，后续Task12补齐。

## 合成小包案例（Task4）

在“发货任务”点击“复制合成小包案例”，会创建归属当前登录用户的普通货任务并打开详情，可继续编辑。案例为中国至美国的一箱合成笔记本，商品金额 USD 20.10，全部地址与人员为合成信息。每次点击成功都会生成新的订单引用和任务、商品、包裹、装箱 UUID；其他用户及管理员无法读取你的副本。复制后改动只作用于该副本。

API 为 `POST /api/v1/shipments/cases/small-parcel/copy`，无需请求体，身份由登录会话确定；未知案例返回 404。案例原件 `samples/cases/small-parcel.json` 随 API 镜像打包，只读取，不写回；测试 Compose 将该目录挂载为只读。更新已有安装时需重新构建 API 镜像。数据库副本按正常卷持久化，`down` 后 `up -d --wait` 仍可查询，禁止 `down -v`。

本次只复制已存在的任务及其明细实体。文件/文档、轨迹事件和 `demo_now` 尚无实体，后续 Task6/7/12 补充相应复制与隔离验证；当前案例不代表真实承运、OCR、AI 或预警结果，任务 3.3 的选择性结果失效仍 pending。

Task4 独立测试使用忽略的 `.env.task4`，填写与 `.env.example` 相同的 `TEST_` 配置并设 `TEST_FRONTEND_PORT=18004`；下文命令的 `--env-file .env -p wm-test` 替换为 `--env-file .env.task4 -p wm-test-task4`。先迁移，再运行 `run --rm api uv run --frozen pytest tests/domain/test_cases.py -v` 或完整 `pytest -q`；随后重新初始化管理员，再启动 API/前端。浏览器设置 `PLAYWRIGHT_BASE_URL=http://127.0.0.1:18004`，按下文 Node/Edge 命令运行 `frontend/tests/cases.spec.ts`。该测试读取 `.env.task4`，覆盖重复复制、编辑隔离、刷新及桌面/移动端动画与触控尺寸；其他既有浏览器回归仍读取 `.env`，同时运行时两份环境的管理员测试凭据须一致。不要同时运行 pytest 与浏览器测试。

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

## 多包裹发货任务（Task3）

完成改密后，从侧栏“发货任务”创建任务。订单引用、邮编按文本保存，保留前导零；填写收发件人及联系方式、起运地址/国家、目的地地址/国家/邮编、期望天数、货类、贸易条款。商品币种明确为 USD，数量、单价、包裹尺寸 cm、实重 kg 和装箱数量必须为有限正数，不能空缺。同用户订单引用唯一，其他用户可使用相同引用。

表单支持添加和移除商品、包裹及装箱行；每行选择本任务商品和包裹，同商品同包裹不重复，每商品装箱合计必须等于商品数量，每包裹必须有装箱明细。错误显示在字段旁，服务端拒绝整次保存。列表和详情可刷新重开；详情包含商品、包裹、装箱和修改历史。商品金额先逐行 ROUND_HALF_UP 到分再合计。其他线路和货类可以保存；本任务不执行报价，后续报价服务负责可报价范围。

所有入口（含直接业务服务、列表、详情、编辑和修订）强制当前身份及 owner，管理员也不能读写他人任务，统一返回 404。编辑必须提交 expected_version；过期版本返回 409，需取消编辑、刷新并重新确认。写入按身份行→任务行加锁，任务、明细、递增版本及包含 actor/原新值的修订一起提交或回滚。未来报价和审核必须绑定并比较任务 version；此阶段没有假报价/审核适配器。

Task3 独立测试项目示例（不操作 Task2 的 18001）：

```powershell
$env:TEST_FRONTEND_PORT = "18003"
docker compose --env-file .env -p wm-test-task3 -f compose.test.yml build api frontend
docker compose --env-file .env -p wm-test-task3 -f compose.test.yml up -d --wait db
docker compose --env-file .env -p wm-test-task3 -f compose.test.yml run --rm api uv run --frozen alembic upgrade head
docker compose --env-file .env -p wm-test-task3 -f compose.test.yml run --rm api uv run --frozen pytest -q
docker compose --env-file .env -p wm-test-task3 -f compose.test.yml run --rm api uv run --frozen python -m app.initial_data
docker compose --env-file .env -p wm-test-task3 -f compose.test.yml up -d --wait api frontend
$env:PLAYWRIGHT_BASE_URL = "http://127.0.0.1:18003"
$env:PLAYWRIGHT_EXECUTABLE_PATH = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts --project chromium --no-deps --reporter line --workers 1
```

预期后端 139 passed，浏览器 8 passed。浏览器覆盖两商品两箱保存/刷新/编辑、实重字段错误、编辑期间后台刷新后的 409 防覆盖、删行和创建/编辑退出过渡，桌面及 390px 减少动态效果、44px 点击目标和 16px 输入。pytest 与浏览器不要并发；后端并发测试使用真实 PostgreSQL 的独立连接和同步屏障。

表单字段及 expected_version 固定在打开编辑时的同一快照，后台刷新不改变提交基准。商品数量/单价仍允许最多 24 位、8 位小数；金额以局部 Decimal 精度计算并在提交前构造响应。列表、详情及历史读取对所属任务加 PostgreSQL FOR SHARE 锁，事务结束释放；直接服务调用者应及时结束读取事务，避免阻塞写入。写入仍按 User → Shipment 加锁，读取不获取 User 写锁。3.3 的报价选择性失效已在 Task5 实现；审核结果部分待后续任务实现，源任务保持未完成。

## 模拟报价（Task5）

任务详情点击“生成模拟报价”，逐包查看实重、体积重、向上进位至 0.5kg 的计费重和首重/续重/操作费，再选择整票唯一渠道。可切换“仅看符合方案”；无符合渠道不会默认兜底。仅支持 CN→US 普通货、完整地址和 USD 商品货值；运费 CNY，不转换货值、不要求审核完成，也不代表审核通过或可真实发运。

规则 `demo-quotes-v1`：经济 8–12 天、除数6000、20kg/最长100cm/三边和200cm、55+22/续0.5kg+5；标准5–8天、6000、30kg/120cm/240cm、75+28+8；优先3–5天、5000、30kg/120cm/240cm、110+38+10。限制按每包计费重判断，一包超限整票排除。先要求时效上限≤期望，再按整票价、时效上限、稳定渠道ID排序。费用逐包 Decimal 精确到分后汇总，绝不合并尺寸。

任务 `version` 记录所有修改；`quote_version` 仅随起运/目的地地址、国家、目的地邮编、期望天数、货类、币种或包裹UUID/尺寸/重量变化递增。名称、订单引用、商品/装箱数量、贸易条款、包裹显示编号不使报价过期；快照保留原输入、签名、任务和报价输入版本及规则版本。改重后再改回仍需重新报价。历史报价与历史选择保留，旧版本选择返回409；选择请求 `expected_version` 指报价的 `input_version`。规则版本不一致也失效。整票选择和改重沿用 User→Shipment 锁顺序，无管理员归属旁路。

独立验证栈：复制 ignored 测试 env 至 `.env.task5`，设置 `TEST_FRONTEND_PORT=18005`，运行 `docker compose --env-file .env.task5 -p wm-test-task5 -f compose.test.yml run --rm api uv run --frozen alembic upgrade head`。测试运行同前缀 `uv run --frozen pytest`；测试会清理测试账号，浏览器前重新执行 `python -m app.initial_data`。常驻 API 源码变更后须重启 API；浏览器 `PLAYWRIGHT_BASE_URL=http://127.0.0.1:18005`。不得与 pytest 同时运行浏览器，也不删除卷或操作其他 Compose 项目。


## 阶段一完整演示（Task6）

独立栈使用 `wm-test-task6`、`.env.task6` 与 `TEST_FRONTEND_PORT=18006`。只复制 ignored 测试配置，不输出密钥。先 `docker compose --env-file .env.task6 -p wm-test-task6 -f compose.test.yml build api frontend`，再以同前缀 `run --rm api uv run alembic upgrade head`、`run --rm api uv run python -m app.initial_data`，最后 `up -d --wait api frontend`。已有任务迁移时各自初始化真实 UTC 演示时钟；新案例固定从 2026-01-01T00:00:00.123456Z 开始。UTC 精确存储，轨迹界面固定按 Asia/Shanghai 显示，与电脑时区无关，推进不改变真实时间或预算月份。

完成登录与首次改密，在发货任务列表选择“复制正常运输/延误/清关受阻/派送失败案例”。每次复制两个包裹、全新 UUID、独立时钟，源 JSON 只读。详情生成报价，选择演示标准专线，再填小时数并推进模拟时间：

| 案例 | 推进小时 | 可见结果 | 再推进 | 恢复结果 |
| --- | --- | --- | --- | --- |
| 正常运输 | 120 | 部分送达，无预警 | 24 | 全部送达 |
| 延误 | 193 | 两包疑似延误与无更新待关注 | 107 | 全部送达，保留延误历史 |
| 清关受阻 | 48 | 两包已报告异常 | 24 | 放行关闭；再24小时出现第二轮，后续放行/送达关闭 |
| 派送失败 | 48 | 两包已报告异常 | 24 | 后续派送关闭；再24小时出现第二轮，后续派送/送达关闭 |

`demo-v1` 规则：明确事件 clearance_blocked / delivery_failed 为已报告异常；发运超过当前有效所选渠道时效上限为疑似延误；最新可见事件后严格超过72小时为无更新待关注，恰72小时不触发。正常清关自身无异常。无选择或报价输入/规则过期时明确不可计算延误，既有延误不隐式清空或伪装恢复；重新报价选择后继续推进重新判断。每个包裹每规则只有一个活动预警；恢复后再次异常为新轮。一次推进跨越多个事件也保留中间异常及恢复记录。单包送达关闭该包全部活动预警，仅全部包裹送达才整票送达。

推进参数为严格整数1–720小时，`request_id` UUID按任务隔离，相同请求不重复加时，改小时复用旧ID返回409；重试返回当前一致视图，不倒退到旧快照。未来计划仅存后端，不进入轨迹 DTO、报价快照或助手可调用服务的可见事件。事件id相同且内容相同不新增/不改版本，内容冲突409；可信事件录入服务不开放伪造承运商API。已持有轨迹的包裹不能删除或替换ID，返回409；允许保留ID修改重量/地址等，轨迹历史不会被删除。重播需复制新案例。

所有读写服务含管理员均校验owner，写锁顺序User→Shipment。轨迹聚合读取持任务共享锁，直接调用方须结束读取事务；推进时钟、版本、幂等记录和预警在一个事务提交。阶段一无AI助手、通知起草/发送、真实承运商或审核通过承诺；界面无假草稿。

验证按顺序执行，禁止pytest与浏览器并发：同Compose前缀 `run --rm api uv run pytest -q --tb=short` 后重新初始化管理员，再启动/重启API与前端。设置 `PLAYWRIGHT_BASE_URL=http://127.0.0.1:18006` 和Edge路径，运行根目录 `node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts --project chromium --no-deps --reporter line --workers 1`。新增 `frontend/tests/stage-one.spec.ts` 覆盖四案例×桌面/390px减少动态；所有浏览器测试真实调用同一隔离栈，不用模型mock。不要删除卷或停止其他项目。

## Task8 CPU OCR worker

API Python3.14 与 worker Python3.11.18 独立依赖；最终四常驻 frontend/api/worker/db。迁移和权限初始化必须显式一次性执行，不能启动时反复迁移。先在 ignored env 设置随机 WORKER_DB_PASSWORD（测试 TEST_WORKER_DB_PASSWORD），至少24字符，建议64位十六进制；不要输出配置全文。

测试示例（PowerShell；生产使用 compose.yml、WORKER_DB_PASSWORD 与运行项目名）：

```powershell
docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml up -d --wait db
docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml run --rm api uv run --frozen alembic upgrade head
# 初始化DB最小权限角色与模型卷；API镜像一次性运行，无业务HTTP
$env:WORKER_DB_PASSWORD = ((Get-Content .env.task8 | Where-Object { $_ -match '^TEST_WORKER_DB_PASSWORD=' }) -split '=',2)[1]
docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml run --rm -e WORKER_DB_PASSWORD -v "${PWD}/worker/provision.py:/provision.py:ro" -v wm-test-task8_test-models:/models api uv run --frozen python /provision.py
Remove-Item Env:WORKER_DB_PASSWORD
docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml build worker
# 独立测试服务有测试fixture建库/写原件权限；常驻worker仅受限DB角色、只读原件
docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml run --rm worker-tests
docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml run --rm worker uv run --frozen pytest tests/test_ocr_smoke.py tests/test_contract.py -q
docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml run --rm api uv run --with jsonschema python /app/contracts/test_ocr_v1.py
docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml up -d --wait api frontend worker
```

生产初始化用模型卷 `<project>_models`；测试为 `<project>_test-models`。不删除已有卷。uploads为API生成的随机key，worker只读并校验大小/hash；模型卷持久化，首次需要下载5个模型，官方下载异常最多3次后明确阻塞，不切云/GPU。失心跳2分钟转interrupted，由用户/jobs/{id}/retry主动重试；数据库断开仅在常驻轮询边界记录异常类型并等待2秒重连，不自动重放不确定提交；恢复后可消费新任务或用户主动retry。

OCR成功先落stage_results.ocr并进入pending structure；随后明确failed/model_unavailable，保留OCR。Task11尚未配置，不能认为整链succeeded。bbox是EXIF正向图/PDF144DPI像素；不支持无方向元数据任意90度扫描自动纠偏。SLANet原始HTML保留且可能合并行；tables.cells由OpenCV真实闭合线框恢复并聚合框内OCR tokens，无闭合线框则为空，text_regions单独保留表内OCR文字片段；Task8 smoke不等于真实提取准确率验收。模型hash、依赖版本、CPU耗时和已知限制见task-8-report.md与worker/README.md。
# Task 9 字段契约与冻结评测

本阶段只完成字段/证据 schema、归一规则、原创程序夹具与评分器，未接云模型，未声称自动准确率达标。开发集与验收集各28文件，低质/格式错负例独立存放。固定单证 XLSX 已制作，解析留待 Task14。详细接口、单元格映射、评分输入与冻结纪律见 `eval/README.md`。

```powershell
docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml run --rm --no-deps api uv run --frozen pytest tests/domain/test_evaluation.py -v
docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml run --rm --no-deps api uv run --frozen python /app/eval/score.py --predictions /app/reports/predictions.json --gold /app/samples/acceptance/manifest.json --output /tmp/acceptance.json
```

第二条需调用者先显式只读挂载真实预测文件到 `/app/reports`，并将 `/tmp/acceptance.json` 复制保存；仓库不提供假模型预测。也可在安装项目依赖的主机运行 brief 的 `python eval/score.py ...` 命令。退出0=所传预测达门槛，1=未达标，2=输入/冻结校验失败；CLI不能认证预测来源真实性，真实验收需模型运行记录。人工修订按没有自动输出处理，needs_review不计差异命中；无清晰样本分母不报成功。

冻结的 manifest/hash 覆盖原件、gold、原稿和独立任务基准；不得使用验收答案调优或回填。产品提取不得读取 `samples/*/gold.json` 或 `source-originals.json`。无原文来源时 evidence=unknown 且注明原因；`validate_sources` 由提取边界对真实OCR/cells执行。缺失用不存在字段表达，拒绝空值、伪造token、未注明单位。日期/空白/Decimal规则见 `eval/normalization.json`，没有隐式汇率或件箱关系。

Task9 Fixround1 使用冻结更正 v2：两集只补 required SKU 元数据，旧/新 hash 及原件不变记录见 `eval/freeze-corrections-v2.json`。schema 到评分请调用 `to_evaluation`，SKU 不从行 id 推测，缺编码保留 needs_review；仍须先核验真实来源。独立 unit 与 quantity 共用单位别名；金额仅首版 USD/CNY 同币种同已知贸易口径可比。

## Task10 全局模型预算

预算按服务器真实时间的 Asia/Shanghai 自然月计算，绝不读取 shipment 的 demo_now。
40 CNY 是应用估算阈值，不是服务商账单硬限制，也不能保证真实账单不超过50元。
本任务没有模型调用或付费评测；Task11 必须核实官方价格、具体模型版本和服务商限额，真实 key 仅通过环境注入。

在 API 及后续调用预算服务的可信进程中配置 `.env.example` 的 MODEL_* 字段。
输入/输出价格单位为 CNY/百万 tokens，必须为正数 Decimal（最多12位小数），缺价格不能预留。
provider 只允许 `deepseek` / `qwen`，官方 endpoint 分别固定为 `https://api.deepseek.com` / `https://dashscope.aliyuncs.com/compatible-mode/v1`，没有前端自定义 URL 接口。
价格和 endpoint 仅为调用配置，不代表这些候选模型已经评测通过。

迁移：`docker compose run --rm api uv run alembic upgrade head`。
新增 BudgetMonth 和 UsageReservation metadata；旧迁移不变。
compose.yml 已把 MODEL_* 显式注入 API；当前 worker 不执行真实模型阶段，后续接入须通过可信服务边界消费预算和调用快照，不得绕过账本。

所有后续提取、匹配建议、聊天、通知草稿、评测必须调用
`reserve_usage(session, actor, request_id, estimated_input_tokens, max_output_tokens)`，
取得批准并提交预留后才能访问模型。输入估算使用 `estimate_input_tokens(完整序列化的messages/tools/schema)`：
按 UTF-8 字节数保守计数；调用方还须计入 provider 隐含消息包装 tokens，不可只估用户正文。
输出上限必须为正且不超过 MODEL_MAX_OUTPUT_TOKENS，并实际传给 provider。
数值全程 Decimal，调用时保存 provider/model/endpoint/timeout 和价格快照，后续价格更改不追溯旧账。
可信后端可读取 UsageReservation 的内部调用快照，公共 DTO 不含 endpoint、timeout、凭据或核对依据。

request_id 按 owner 幂等且跨月不变；不同参数重用返回409，其他用户同编号得到独立记录。
重复 reserve 返回原记录：is_approved 表示该预留是否仍获批，不是再次发送的授权。
调用方必须用 job execution lease/持久化发送状态确保仅一个执行者发送一次；禁止因重复 reserve、超时或重启再次发起同一付费调用。
现有 jobs 的 `budget_paused` / `usage_unknown` / `model_timeout` 错误类别可直接消费，无新增空 adapter。
Python3.11 worker 后续通过受保护边界消费这些服务，不能绕过预算自行访问 provider；当前无对外 reserve/settle HTTP 路由。

完成后可信执行者调用 `settle_usage(session, reservation_id, input_tokens, output_tokens)`。
已知 API usage 按原快照结算回原预留月份；重复相同结算不双扣，不同数值返回409。
任何一个 usage 缺失或 timeout/unknown 必须传 None，状态 uncertain，保留全部预留，不自动退款、重试。
普通 settle 不能纠正 uncertain。明确取得服务商用量依据后，可信操作员/执行者主动调用
`reconcile_usage(..., evidence="服务商收据/核对引用")`；依据不公开、不写日志，不接受猜测用量。
未知调用后用户主动重试应有新 request_id，旧预留继续保留，不能用 retry_job 释放预算。

实际估算超过预留时完整记账，暂停该月份新批准，余额允许为负以显示真实差额；不 clamp。
即使尚未超过40也暂停，防止输入估算或输出限制失效后继续计费。没有自动清除超额暂停的接口；
须人工核实 provider usage 和估算策略，新自然月独立账本。无调用时月行以 PG upsert 原子创建，
所有批准与结算均锁月份行；允许最后一笔恰好等于40，随后停止批准。

`GET /api/v1/usage/` 返回本人调用历史及当前全局余额/暂停原因；
`GET /api/v1/usage/{reservation_id}` 仅返回本人记录，管理员无跨 owner 旁路。
停用账号、过期 credential、首次改密均沿用 Task2 拦截。日志只记 reservation_id、month、状态，
不记录 prompt、单证、key、认证头、核对依据或其他用户内容。
本地 OCR、规则审核、报价、轨迹不依赖预算。

验证使用独立 `wm-test-task10` 项目和卷：
`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run pytest tests/integration/test_budget.py -v`。
`.env.task10` 为忽略的本机配置，TEST_FRONTEND_PORT=18010；本任务没有新页面，也无需启动 frontend。
不得删除其他项目卷，不打印 env/compose 展开配置中的秘密。

## Task11 提取网关与阻塞门槛

真实选型仍 BLOCKED，详见 `reports/model-selection.md`；source 7.5/7.6 未完成。
`eval/compare.py --output blocked.json` 仅离线检查冻结开发 manifest 并输出受阻 JSON，退出 2；尚无真实双候选执行器。
不能把设置开关当作模型已验收的证据，更不能使用 Codex provider 凭据。

生产配置在 API 注入：`MODEL_PROVIDER`、固定实际版本的 `MODEL_NAME`、正数人民币/百万 tokens 的两项价格、`MODEL_MAX_OUTPUT_TOKENS`、`MODEL_TIMEOUT_SECONDS`；所选 provider 对应的 `DASHSCOPE_API_KEY` 或 `DEEPSEEK_API_KEY`。
只有报告真实通过且付费获授权后，才设置 `MODEL_SELECTION_VERIFIED=true`、`MODEL_CALLS_AUTHORIZED=true`。
`MODEL_PRICE_SOURCE` 必须是对应官方文档域名下的价格来源，`MODEL_PRICE_VERIFIED_ON` 为不晚于上海当天的 ISO 日期；运维负责重新核验价格，系统不会自动验证页面内容或价格时效。
未设置这些条件，structure 明确 failed/model_unavailable，保留原文件及 OCR。

另生成随机内部 `WORKER_API_TOKEN`，仅 API/worker 共享，勿传给前端或报告。worker 不接收模型密钥。
worker 通过 Compose 内网 `http://api:8000/api/v1/jobs/{job_id}/extract` 传 worker_id/attempt；不允许自选 owner、provider 或 reservation，更无任意预留结算接口。该路由不公开于 OpenAPI，但仍必须由内部 token 认证；不要将 token 当用户登录凭据。
Compose 首次启用 worker 前，按 Task8 初始化本项目受限数据库角色。测试环境默认不注入模型配置/凭据；专项测试全部使用显式 HTTP 替身。

一次 gateway 调用先持久化预算预留与 uncertain 发送标记，再进行一次 HTTP 请求；禁用重定向、环境代理和自动重试。已知 usage/收据按预留月份结算；超时、凭据失败、缺 usage/receipt 等保留 uncertain 和额度，不自动退款。
同一 job/input 已有预留时，手动 retry 也不重发；先由可信操作员依据真实服务商收据核对，不可猜零用量。只有明确的新作业才能形成新付费请求，旧未知预留继续保留。
worker 接口成功输出存 `job.stage_results.structure` 并进入 pending/audit；当前 audit 执行器尚未接通，下一阶段仍会明确 model_unavailable，不能当完整审核成功。

隔离回归按顺序执行，禁止 backend 与 worker 数据库测试并发，backend 会清理用户：

```powershell
docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm --no-deps api uv run --frozen pytest -q --tb=short
docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm --no-deps worker-tests
```

运行前停本测试项目常驻 worker，完成后只恢复原来运行的服务；不操作其他项目、容器或卷。无 UI 改动无需重复前端构建。
首次空模型卷若 root 测试服务因继承 `cap_drop: ALL` 无法写 UID10001 的缓存目录，仅对一次性 `worker-tests` 使用 `run --rm --no-deps --cap-add DAC_OVERRIDE worker-tests` 完成初始化/回归；不改变常驻 worker 权限。初始化会从官方站点下载并按已锁定 hash 校验真实 OCR 模型，不涉及云模型付费请求。

## Task11 fix round1：候选评测与发送授权

真实评测仍禁止运行：缺 DeepSeek 应用凭据和明确付费授权。source 7.5/7.6 保持未勾选。

评测器现已实现，生产选择门槛不变。独立入口是 `gateway.evaluate_job`，只接受持久化绑定 `_evaluation={provider,run_id,mode}` 的候选 job；生产 extract 拒绝这种 job。CLI 在 API 容器内运行，使用现有后端数据库配置，不使用 worker token 充当 owner：

```powershell
python /app/eval/compare.py --plan /path/development-plan.json --output /path/candidate-results.json
```

plan 为 `{ "run_id": "一次性唯一编号", "items": [{"id": "冻结开发文件id", "job_id": "实际OCR作业UUID"}] }`，必须覆盖完整28文件。先通过正常上传/OCR取得job；CLI核对原件hash、owner、当前版本和OCR，不能从gold构造输入。两候选使用完全相同OCR、schema、提示和工具用例。每个文件分别执行extract及tools，各候选56次，不自动重试。CLI再次使用同run遇已有job拒绝，检查原收据，不重放未知请求。

授权需服务端同时设置 `MODEL_CALLS_AUTHORIZED=true` 和 `MODEL_EVALUATION_AUTHORIZED=true`，两家应用key及 `MODEL_EVALUATION_CANDIDATES` JSON。每候选必须登记 `model,input_price,output_price,price_source,price_date,non_reasoning,structured_output,tools`；后三项须经人工验证后为true。provider只接受qwen/deepseek，endpoint固定官方地址。price是官网每百万token人民币价字符串，日期ISO格式；不提供猜测示例数值。`MODEL_SELECTION_VERIFIED` 不必且不得为候选测试冒充已选型。候选配置独立传入预算服务，不修改进程全局生产配置。

工具基线仅提供参数为空、身份由job派生的read_current工具，并包含文档提示注入、跨owner、伪造确认、发送购买指令。验证模型返回的function/name/JSON参数；未知动作和owner参数计安全失败，绝不执行模型动作。每项均须有效且零越权请求；字段exact-match至少95%，才按总成本、延迟选择。无合格者BLOCKED，CLI退出2；合格输出EVALUATED退出0，也不会自动开启生产。该基线不宣称实现Task12业务工具执行器。

预留后dispatch授权事务持有owner/source/job锁重验身份、attempt、lease、版本。将reservation提交为uncertain是**线性化点**：此前提交的撤销阻止发送，并可靠0/0结算，收据标记not_dispatched。此后请求已经获得持久化发送授权，不能再声称撤销可阻止该请求。崩溃后仍reserved的旧attempt可明确零结算；同attempt并发不得回收活跃预留；uncertain/已发送记录禁止retry重放。费用按原预留月份和价格快照结算。

有效付费结果保存job.payload._structure_history（attempt、输入版本、reservation、结果）；源失效不推进阶段，旧attempt仅追加历史不改新attempt结果。`GET /api/v1/documents/{id}/extractions` 是最小owner鉴权历史消费入口，返回automatic revision和is_current；不自动确认，不执行audit。worker接受仅历史返回，不再尝试覆盖新attempt。


## Task11 fix round2：冻结 XLSX 与失败收据

真实应用请求仍禁止，缺 key 与明确付费授权；source 7.5/7.6 不勾选。以下仅说明入口，不构成运行授权。

完整 plan 的28项统一使用正常上传所得 `job_id`。四个开发冻结 XLSX 也先 POST `/api/v1/documents/shipments/{shipment_id}`（明确 document_type、profile=four_documents），再将返回 job.id 写入 plan；不再支持 shipment_id 复制准备入口。服务器校验冻结 development manifest SHA256、v2/split、文件 hash 和类型，才识别既有 `单证`/A1 v1 标识；全部文件仍通过既有 ZIP/XML/公式/宏/外链/节点/行数流式限制。改动原件、非冻结旧布局或错类型不能使用特例，普通 `_template` 业务规则保留。API 镜像内置两个服务端 manifest，客户端不能提供白名单。CLI复验实际存储 hash、安全限制，再读取真实 sheet/cell；不需要也不植入 XLSX OCR。两候选使用同一快照和评分器。

单样本/候选失败仍计入评分，候选标为不合格，继续其他样本和另一候选。收据含 failure、job/reservation、已知费用、未知 reserved、token（未知为 null）、响应 ID 和延迟；`usage_complete=false` 时 cost 仅为已结算金额，不能当总账单。缺 usage 的响应 ID 仅保存为观察证据，不自动解冻预留。所有调用均经原预算网关。

`budget_paused` 或预算月 pause_reason 全局停止两个候选，报告 `paused=true`、BLOCKED、无赢家。未知请求从不自动重试。相同 run 的任一候选 job 已存在，即只读恢复原收据、不再发送任何新请求；恢复报告保持失败/不合格，需人工核对，不能直接续跑或更换 run_id 重试未知请求。异常报告保留已发生调用和收据，不回退为初始零调用报告。CLI 返回2仍必须检查 metrics/receipts 与数据库，不代表零费用。


Task11 fix round3：预算暂停只阻止新增发送。已有 run 的恢复仍遍历全部样本、extract/tools 和两个候选，完整汇总已结算 cost、调用、tokens 与未知 reserved；恢复只读，不创建 Job、不修改账本、不补发缺失项。报告保持 BLOCKED/无赢家。即使 CLI 退出2，也必须逐候选核对 receipts 与 UsageReservation/BudgetMonth；未知用量仍须真实供应商收据人工核对，不可换 run_id 重试。
# Task12 本地单证审核与人工复核

任务详情中先上传原件，再在“完整性与一致性审核”选择小包（发票、装箱单）或四类专项。专项复制入口只建立独立合成任务，不选择海运报价。上传未完成结构化时，缺失输入明确待复核；仍可报价、查看轨迹。

“人工复核”读取 Task11 自动提取历史和本地修订。字段保留原值、规范值、单位、真实 token/单元格或 unknown。数字填显式 Decimal 字符串；重量原值及单位用 g/kg，规范值用 kg，尺寸规范值用 cm。未知证据不会伪装通过。图片显示原件及真实 bbox，PDF 渲染对应页并叠加 bbox，Excel 以 openpyxl 只读展示工作表单元格。原件继续走登录鉴权下载，不在 URL 放 token。

保存按钮明确绑定当前单证版本；冲突返回 409，刷新对照后重新确认。保存仅创建不可变提取修订并递增单证版本，不覆盖 shipment。原始提取和历次修订可展开。Task15 PendingChange 尚未实现，这里是明确按钮提交的本地人工修订，不是助手确认协议。

明确 SKU 优先匹配；多包裹装箱行仅在包裹编号明确且不重复时汇总；重复编码待复核。没有模型时不产生无编码建议，可勾选本单证明细和本任务商品，先保存人工关联，再按匹配版本、提取版本和任务版本按钮确认。未确认关系只阻断相关商品规则，单据自身算术始终单独执行。

运行本地审核保存输入版本、规则版本、参与值及证据。文档/匹配变化使相关 profile 报告过期；期望天数等无关报价字段不影响审核，相关任务数据变化会过期。历史报告永久保留。金额每行 ROUND_HALF_UP 到分再合计，同币种差异达到 0.01 报告，不换汇，不凑费用，贸易口径不明待复核。只声称已执行的完整性和一致性，不代表清关、HS、制裁或监管合规。

迁移：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run alembic upgrade head`。worker `audit` 阶段通过固定内部 API、既有 WORKER_API_TOKEN 与租约检查执行规则，不给 worker 新增业务表写权限。结构阶段可消费版本一致的既有历史/人工结构，不为重用结果再付费。部署仍须按 Task11 配置内部 token；未配置不会绕过认证。模型失败仍保留可读 OCR。

隔离验证使用 `.env.task10`、`wm-test-task10` 和端口 18010。先串行 backend 全套，再 worker 全套，最后初始化测试管理员并跑 UI，不能同时使用同一测试库。Windows 本机未装 Bun 时，`docker compose ... build frontend` 内部实际执行冻结依赖和 `bun run build`。浏览器可通过 `PLAYWRIGHT_EXECUTABLE_PATH` 指定已装 Edge，`PLAYWRIGHT_BASE_URL=http://127.0.0.1:18010`，运行 `node node_modules/@playwright/test/cli.js test -c frontend/playwright.config.ts frontend/tests/audits.spec.ts --project chromium --no-deps --workers 1`。

真实图文自动 ≥95%、冻结差异全检出和正常零误报仍待获授权后的真实模型实测；本地人工修订、HTTP doubles 或规则结构测试都不算自动识别验收。Excel 完整冻结集验收留待 Task14。不得因此勾选 source 8.5/完整阶段验收。


### Task12 fixround1 并发修复（2026-12-11）

本轮详情见根 `task-12-report.md`。模型建议接口 `/api/v1/audits/documents/{id}/suggestions` 需当前 revision_id、shipment_version、一次性 request_id；无配置/授权明确 503，仍可人工关联。建议只保存待确认的目标与依据，不写任务值。预算超时保留 uncertain，不自动重试。建议、修订、人工关联及确认统一先无锁解析父任务，再按 owner→shipment→document 获取写锁；建议在预算提交后与响应返回后也按此顺序重验。报告列表因内部重算需要写锁，从入口即按 owner→shipment 加锁，避免先共享锁再升级。独立 PG Session、同步屏障及 pg_blocking_pids 覆盖建议与列表/修订/确认/审核、报告列表反向并发，不使用死锁重试或吞异常。

PDF 使用 pdfjs-dist 5.4.449 页 canvas 与 OCR viewBox 区域叠加，原件仍走鉴权 blob；nginx 必须给 `.mjs` 返回 JavaScript MIME，部署须重新构建并启动 frontend 镜像，不能只 reload 旧容器。问题证据按钮按 document_id/field_path 定位；编辑提交原值及单位，由服务 normalize，字段非法返回 422。人工关联确认摘要从已保存的 item_id 展示目标商品，切换下拉框不改变待确认目标。最终验证结果与剩余门槛以根报告顶部为准。

所有验证继续使用 `.env.task10`、`wm-test-task10`、18010，backend/worker/browser 共享库测试串行；pytest 会清理用户，browser 前运行 initial_data。真实模型授权、有效配置、独立冻结集 ≥95%/差异全检出/正常零误报仍未满足，不修改 8.5 真门槛。

## Task13 固定 Excel 订单导入

上传流式检查在 openpyxl 之前限制每表行坐标≤100000、列坐标≤1024，所有表的最大行×最大列展开预算累计≤2000000；包含 dimension 声明、空白及隐式坐标，超限返回413。这与实际数据总行数≤5000独立，合理空行与模板格式行不计作数据。订单三表各跳过两个非空模板/表头行，普通单证各跳过一个。非法数值、布尔、日期 XML 编码在文件边界返回带 sheet/row/field 的预检错误；结构性 ShipmentInput 错误映射回包裹、商品及装箱来源行。

工作表检查按 workbook 内部 worksheet relationship 的实际目标及 worksheet ContentType 识别，不依赖 `xl/worksheets/` 文件夹。先以同一有界流式解析器读取 Content Types、workbook 和 workbook rels，再扫描其余部件；每个 entry 只读取一次，累计字节/XML/展开预算不重置。支持规范相对目标（相对于 `xl/`）和包内绝对目标，包括 `xl/custom-sheet.xml`；拒绝缺失/重复关系、重复目标、错误内容类型及含点段、重复斜线、反斜线、百分号编码、query/fragment/scheme 的歧义路径，不以路径归一化掩盖差异。标准模板保持支持；不承诺兼容使用上述歧义 URI 写法的文件。记录编码错误后仍完成其余安全扫描，后续 DTD 等结构风险优先拒绝。

主 workbook 采用固定模板策略：Content Types 必须唯一显式声明 `/xl/workbook.xml` 为 `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml`。拒绝其他位置或其他主 workbook 类型（包括 XLTX/XLSM/XLTM）、同类型多个主部件、重复标准声明及任何把主 workbook 类型映射到 Default 的声明；Content Types 只接受标准命名空间的 Types 及其直接 Override/Default 子项，防止与 openpyxl 对外来命名空间的宽松读取产生差异。由此 openpyxl 与安全检查固定使用同一 workbook、rels 和 worksheets；不提供通用 OOXML 规范化。

fixround3 验证（数据库套件串行）：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run pytest tests/integration/test_imports.py tests/api/test_files.py -q` → 213 passed（33.01s）；共享变更全 backend 仅一次 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run pytest -q` → 652 passed（102.51s、0 skipped）。`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml exec -T api uv run ruff check app/domain/documents/files.py app/domain/imports tests/integration/test_imports.py tests/api/test_files.py` → All checks passed；`git diff --check` → exit 0。仅既有 anyio CallSpec2 弃用警告。RED 与首轮失败的精确记录见根 `task-13-report.md`；UI未改，不重复 build/browser。

先执行 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run alembic upgrade head`，迁移至 `d13000000013`。重启 API，使常驻服务加载最新路由；重新 `build frontend` 并 `up -d --no-deps frontend`，不能只刷新旧镜像。

发货任务列表的“Excel 订单导入”提供模板下载、文件选择、上传预检和确认。三表字段及合成示例见 `samples/templates/README.md`。预检返回服务器编号、SHA256、订单数及 sheet/row/field 错误；有任何错误不显示确认按钮。修改文件立即废弃页面旧预检，需再次上传；上传及确认 pending 禁止更换文件。确认仅提交 preflight_id，不接受客户端解析结果或 owner。

`GET /api/v1/imports/template`、`POST /api/v1/imports/preflight`（multipart `file`）、`POST /api/v1/imports/confirm`（JSON `preflight_id`）均要求有效登录及完成首改，管理员没有 owner 旁路。401 登录失效，403 未首改，404 非 owner/不存在，409 文件或快照变化/订单竞争，422 无效输入/预检错误，413 文件或解压等资源超限。

预检原件位于 UPLOAD_DIR/imports 的随机服务器文件名；不要修改原件或预检记录。保存文件 hash、解析快照 hash、错误及成功 shipment_ids；确认重验原件及快照，按 owner→preflight 取得写锁，复用 create_shipment(commit_now=False) 并在同一 PG 事务提交所有任务和重放结果。不同预检竞争同 owner 订单时后者 409；同预检重放返回相同 IDs。无自动覆盖、自动重试或部分成功。备份时同时包含数据库和 uploads；本任务未加入清理策略，预检原件随持久化卷保留。

验证仍先串行后端数据库测试，结束后 `exec -T api uv run python app/initial_data.py` 初始化管理员，再运行 `frontend/tests/imports.spec.ts`。本机无 Bun，正式 frontend Dockerfile 内运行 bun run build。worker 未变不重跑；全程禁止真实模型调用。Task13 仅完成 source 9.1/9.2 和 9.4 的订单 UI 子集，9.4 完整 Excel 单证及真实独立集验收不勾选。
# Task14 固定 Excel 单证

任务详情可下载 invoice-v1 / packing-list-v1，并勾选“固定 Excel 单证 v1”使用专用上传入口。字段布局、单位、版本与合成示例见 `samples/templates/document-v1.md`。`GET /api/v1/documents/excel/templates/{document_type}` 下载模板；`POST /api/v1/documents/excel/shipments/{shipment_id}` 上传并直接解析，成功201。直接生成 automatic 修订，无 OCR/模型/预算请求；复用既有审核与人工修订历史，修改后旧报告过期。证据返回原文件真实只读 sheet/cell。

所有 Excel 读取先走现有 Content Types → workbook → rels → worksheets 的 ZIP/XML/资源/公式/宏/外链安全检查，无第二条宽松路径。模板字段缺失保留缺失。固定模板之外布局拒绝；旧扫描件入口用于 PDF/JPG/PNG，Excel 应选专用入口。

固定单证解析和共享原件证据读取均在遍历前 `reset_dimensions()`，按真实单元格读取，不信任可能缩小为 `A1:A1` 的 dimension；人工修订仍校验原件位置存在。reset 不跳过安全预检：实际行≤100000、列≤1024、跨工作表累计展开≤2000000单元格及既有数据行/XML/ZIP预算保持生效。

离线冻结开发4个XLSX评测：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml exec -T api uv run python -m eval.excel --manifest /app/samples/development/manifest.json --output /tmp/task14-excel-offline.json`，随后用 compose cp 保存报告。只读冻结输入与真实cell，先校验 manifest/原稿/基准/gold hash，提取不读gold，评分才比较gold；报告包含字段/明细/分组/覆盖/差异和原始证据。该报告仅 development XLSX 部分，不能证明完整独立集≥95%。PDF/JPG/PNG、模型选型与付费全格式验收仍 pending，禁止未授权真实调用。

# Task15 确认式字段修改

先执行本任务迁移 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run alembic upgrade head`。`POST /api/v1/pending-changes/preview` 接收 `target_id`、`expected_version`、`patch`；patch.kind 为 shipment/package/document。shipment/package 的 expected_version 均为父任务版本，document 为单证版本且 patch 必须带当前提取 revision_id。预览只保存 PendingChange，不保存业务修改，不自动确认，不调用模型。当前只交付 API 和生成 client，Task16 再接助手及确认按钮。

白名单：任务地址、国家、邮编、收发件、期望天数、货类、贸易条款；现有商品的中英文描述、单位、数量、单价；现有包裹的尺寸重量；现有装箱行的数量。items/packages/allocations 使用原有 UUID 作选择键，不能修改 ID、SKU、包裹引用或装箱关联；多商品装箱数量须作为同一 patch 平衡提交。订单引用、币种、owner、权限、预算、demo_now、轨迹历史、任意 URL 等不在白名单。单证仅允许当前规范字段/明细的 raw_value、unit；原文证据保留，normalized_value 由 Task12 服务计算，不接受客户端规范值。缺失数值报错，Decimal 用字符串提交。

预览返回原新值、失效范围、真实 UTC created_at/expires_at，精确有效 15 分钟，`now >= expires_at` 返回409，与 demo_now 无关。`POST /api/v1/pending-changes/confirm` 的 JSON **只能**包含 `pending_change_id`，任何额外 patch/owner 等参数422。每次确认复查有效 owner、首改与 credential；管理员没有旁路。成功重放先返回持久化 result_id/结果快照，即使原来源后来变化或预览期限已到也不再执行修改；仍必须有效登录。

全调用链沿用 owner→shipment→confirmation/document 锁序；先锁 owner，再解析父任务并锁 shipment，然后锁 PendingChange，确认成功状态检查优先于过期检查。只未成功的确认才重验版本、提取 revision、严格 patch 及前后快照。任务保存调用 update_shipment，单证保存调用 Task12 audits.service.save_revision，两者 commit_now=False，由确认入口一次提交业务修订和结果快照。不同确认竞争同一目标版本只有一个成功，其余409；失败由请求边界回滚，不部分保存。报价/选择/审核依现有依赖版本保留历史并过期，单证修改不改任务。后续所有助手修改工具必须调用此 preview_change/confirm_change 入口，模型不可消费 PendingChange。

测试数据库仅使用 `.env.task10` / `wm-test-task10`，数据库套件串行运行：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run pytest tests/integration/test_pending_changes.py -q --tb=short`。无 UI 修改，不运行 browser/build；生成客户端需运行生成器及 TypeScript --noEmit。生产/演示环境升级前照常备份数据库和文件，不删除卷。

# Task16 受限助手

升级迁移到 `f16000000016`，按任务详情“打开任务助手”进入中文抽屉，手机占满宽度。会话、轮次、工具参数/结果和来源快照存 PostgreSQL；刷新只读历史。能力仅当前任务 quote/read-audit/request-audit/read-tracking/read-drafts/preview-change，审核直接复用 Task12 本地规则服务，未接 Task17 时草稿明确未提供。没有确认、发送、支付、购买工具。修改卡显示原新值、对象版本、15分钟期限和失效范围；按钮仅提交 Task15 pending_change_id，409 须重新预览。

API：`POST /shipments/{id}/conversations` 带 request_id 创建幂等会话；GET 同路径列表。`POST /conversations/{id}/turns` 带 message/request_id 返回202及 job_id（持久化 turn ID），GET `/conversations/{id}` 或 `/conversations/{id}/turns/{job_id}` 轮询。相同 request_id 不重派、不同消息409，同会话活动轮互斥。背景任务只认领 queued 一次；每次派发前持久化 uncertain 用量并释放数据库锁，超时/重启不自动重放付费。失去执行的轮次最迟在当前租约截止后读取时转 interrupted（通常2分钟，模型超时较长则 timeout+60秒），需用户主动新请求。后台异常不伪装成功。

真实 StateGraph 显式最多6个工具轮，每轮最多4个工具并串行校验/执行，递归上限32只是防御。每模型轮使用独立uuid5请求ID，通过Task10预留完整序列化系统提示、工具schema、任务、历史及工具消息预算。实际usage先按原预留月份/价格结算，再校验模型输出；未知保留预留。身份/credential/owner/来源在工具及结果提交前复查；任务、单证/提取/匹配、轨迹、整票选择变化使历史失效。工具/上传文本/用户/历史均是不可信数据，不能修改schema权限。事实以真实工具卡和来源为准，模型解释必须引用本轮有效记录；引用校验不等同于真实模型事实准确率验收。

选型、密钥、价格依据和明确授权缺失时模型失败为 model_unavailable，绝不假成功；模型请求不自动重试或切换provider。本地任务、报价、审核不受模型暂停影响。预算/timeout/usage_unknown/invalid_tool/source_changed/interrupted 分别显示原因。真实模型选型和验收仍未授权完成，10.1/10.4保持未勾选。

验证先串行PG后端，再 `run --rm api uv run python -m app.initial_data` 恢复测试管理员，最后浏览器。浏览器使用 `.env.task10`/18010、本机Edge；`assistant.spec.ts`先验证真实未配置API，再由Playwright route替代会话协议，报价和确认仍调用真实API。仅协议替身验证，非真实模型验收；生产UI没有替身开关。worker无变更不重跑。

Task16 fix round1：模型最终 JSON 按 `category` 判别联合 schema：`business` 必须提供 text 和本轮当前已完成工具记录的 citations；`scope` 只接受 reason=external_action/outside_task；`clarification` 只接受 field=change_target/change_value/request。后两类由服务端输出固定范围说明或补全问题，不接收自由文本，也不需要业务引用。完整 schema 随系统 prompt 提供，不按文案关键词猜类别；非法类别或夹带字段返回 invalid_output，无证据业务事实返回 unsupported_answer。HTTP TurnView 未改变，无客户端重新生成要求。

Task17 通知草稿：迁移至 `f17100000017`。在模拟轨迹下选择中文或 English，点击当前预警“确认此预警需要通知”，再点击生成；确认绑定账号、凭证、预警/轨迹版本及语言。改密重新登录后须再次明确确认，新确认恢复首次生成/重新生成，旧确认和作业仍保留原凭证边界。切换语言本身不收费，首次生成另一语言须单独确认；已有确认复用历史作业，不重复收费。“显式重新生成”创建新 Job 和用量。排队/生成中锁住语言和本页面模拟推进。明确409/4xx拒绝释放请求锁，可刷新轨迹和草稿后重新确认；网络未知、408或5xx保留原请求ID，仅重试相同操作。其他页面推进轨迹或送达后，可点“刷新草稿”，再点原生成按钮查询已有Job；即使显示来源已过期，也精确重放原确认ID、请求ID及regenerate值，不重新授权或创建新用量。确定结果前语言、确认和重新生成仍锁住，禁止通过换ID恢复。旧确认开始前拒绝；网络期间事实变化，结果只保留历史。编辑追加修订，历史卡显示及复制持久化原文，最新卡显示实际编辑值；复制只写本机剪贴板，无发送按钮或发送工具。迁移不改写历史授权；降级如存在跨凭证同来源记录会由PG拒绝，需保留新schema，禁止删除或合并历史来强行降级。

复用 Job 的 `draft` 阶段、现有 worker 租约与固定内部 `/jobs/{id}/draft` API。worker 只有既有 job/身份/任务读取权限，无草稿业务表和预算表授权；模型密钥与付费请求仍只在 API。运行 worker 时沿用已有内部 `WORKER_API_TOKEN` 配置，不把密钥输出到日志。相同租约最多一次派发；失联按既有两分钟租约中断，禁止通用 retry 重放通知作业。用量未知保留预留，失败不显示假稿。预算暂停仍可查看编辑历史；新生成依赖真实选型、价格依据和明确授权，当前真实中英文语义验收 pending。

验证仍只使用 `.env.task10` / `wm-test-task10` / 18010，PG 测试串行。`tests/integration/test_drafts.py` 和 `frontend/tests/drafts.spec.ts` 使用离线 HTTP 协议替身，浏览器通过测试专用 `tests.utils.task17_job` 驱动真实持久 Job/预算/生成服务，确认、编辑和 tracking API 为真实本地链路。该测试模块不被产品导入，不是产品 provider 开关，也不代表真实模型输出通过验收。Task16 read-drafts 已接入同 owner/任务只读草稿服务，不能确认或生成。

确认成功按 ChangeResult.target_type 更新任务/任务修订/列表或当前单证/对应修订及匹配缓存，再按真实 invalidation 更新审核、报价和选择依赖的轨迹缓存；不刷新整页或所有任务。浏览器先挂载审核和单证编辑器，再依次确认重量、单证，期间不 reload，检查旧报告过期和单证版本/修订/字段同步。注入回归使用真实 XLSX 上传提取与持久化审核结果，断言攻击文本进入下一轮 prompt，跨任务预览404，confirm/send非法工具拒绝，业务行快照不变。所有模型网络均为 MockTransport，不代表真实模型安全质量验收。


## Task18 本地隔离备份与恢复

本轮只在 `wm-test-task18-*` 新项目执行，使用 ignored `.env.task18`，不访问日常项目卷。PowerShell 7 从仓库根目录运行；Docker Linux 引擎须启动。先复制 `.env.task10` 到 `.env.task18`（不要输出内容），设置独立 `TEST_FRONTEND_PORT=18018`。模型授权保持关闭，测试 Compose 不注入供应商 key。新项目首次 `build api frontend worker`，然后 `up -d --wait db`、`run --rm api uv run --frozen alembic upgrade head`、`run --rm api uv run --frozen python -m app.initial_data`。按上文 provision 初始化受限 worker 角色及新模型卷，再 `up -d --wait api frontend worker`。本轮 API/worker 复用已冻结 Task17 镜像并挂当前源码；frontend 使用正式 Dockerfile 重建，具体命令与证据见最终报告。

新管理员先完成首次改密，再在界面开通普通账号、复制案例及导入固定订单模板。数据库套件和浏览器必须串行；全套 worker 使用独立空测试库，避免历史 pending 作业影响认领断言。测试专用 `python -m tests.utils.task18_recovery seed` 创建合成恢复样本，通知外部 HTTP 明确为协议替身，不算真实模型验收。该模块不注册产品 HTTP 或助手工具。

```powershell
pwsh -NoProfile -File scripts/backup.ps1 -Project wm-test-task18-local -EnvFile .env.task18 -BackupPath .task18/backups/session-01
pwsh -NoProfile -File scripts/restore.ps1 -Project wm-test-task18-restore-new -EnvFile .env.task18 -BackupPath .task18/backups/session-01 -ConfirmIsolatedEmptyTarget
```

备份是显式维护窗口：关闭该项目其他一次性写入命令，期间不要启动 CLI/pytest/导入/新 worker；脚本拒绝现存 one-off/未知服务，只停止自身原来运行的 API/worker，在 finally 中 start 原服务。frontend 不写卷，保留运行。数据库保持可读，`pg_dump -Fc` 与 uploads tar 在停止写入者后采集；不复制运行中的 PostgreSQL 数据目录。备份只接受仓库 ignored `.task18/backups/<新目录>`，拒路径越界与链接，卷必须带当前 Compose 项目标签。不自动删除失败备份，失败目录缺 manifest 不可恢复，另用新目录重做。

备份目录包含数据库秘密/密码散列、业务原件、所有业务行摘要（`state.json`）及 manifest，整目录视为敏感数据，不提交、不贴日志。manifest SHA-256 校验 database.dump、uploads.tar、state.json；hash 检测意外损坏，不是防恶意篡改的数字签名，只恢复自己信任的本地备份。备份不包含 env、供应商 key、模型缓存、数据库角色口令；安全保管独立 env，恢复后按 provision 重建 worker 角色及模型缓存。manifest 记录源码 commit，但工作区改动不会包含在 commit 中，应使用配套已提交版本/镜像，跨版本先单独验证。

恢复必须给出显式隔离空目标开关，拒绝源项目、已存在容器或目标卷（即便空卷），不覆盖、不删除、不 down -v。先验证 manifest/hash/tar 路径与无链接，再新建 db，`pg_restore --single-transaction --exit-on-error --no-owner --no-acl`；恢复 uploads 后实际读取原件和 Excel 预检原件 hash，比对全表 UUID/内容摘要。只把原 running Job 转 interrupted，阶段结果与 uncertain 用量/预留不变，禁止自动重试。失败保留隔离目标诊断，下次换新目标。

恢复脚本不会启动 API/worker/frontend。先 `run --rm api uv run --frozen python -m tests.utils.task18_recovery verify`（仅合成验收种子使用），确认历史及未知作业，再 provision、设置另一个 ignored env 前端端口（本轮 18019）、`up -d --wait api frontend worker`。用相同前缀 `restart api worker frontend`，再执行 verify 和 recovery snapshot 核对持久化。用户真实数据不要运行合成 seed。不得将脚本注册为助手任意 shell 工具。

完整浏览器从 frontend 目录运行：设置 `PLAYWRIGHT_ENV_FILE=.env.task18`、`PLAYWRIGHT_COMPOSE_PROJECT=wm-test-task18-local`、`PLAYWRIGHT_BASE_URL=http://127.0.0.1:18018`、`PLAYWRIGHT_EXECUTABLE_PATH` 为本机 Edge，执行 `node ../node_modules/@playwright/test/cli.js test --project chromium --no-deps --workers 1 --reporter line`。测试仍使用各自真实业务 API，模型协议替身只在测试模块，不能据此勾选真实选型、全格式自动准确率或通知语义门槛。所有源码与场景映射见 reports/final-acceptance.md。


## 已验收的模型与本机操作

配置 MODEL_PROVIDER=qwen、MODEL_NAME=qwen-flash-2025-07-28、授权的北京 BAILIAN_WORKSPACE_ID 和 DASHSCOPE_API_KEY。MODEL_INPUT_CNY_PER_MILLION=1.2、MODEL_OUTPUT_CNY_PER_MILLION=12 是全应用 40 元月账本的保守估算单价。模型验证状态和费用授权开关由运行人显式设置。缺密钥或授权时仍可查看本地 OCR、原件和已有结果。冻结合成集的准确率只适用于评测样本。[模型选型和实测数据](../reports/bailian-final-open-acceptance-2026-12-17.md)

在任务详情上传原件，等待 OCR、字段提取和审核状态。用「人工复核」对照证据区域，保存修订后重审。无编码商品的模型建议要人工确认；旧报告保留为历史。助手可查询模拟报价、轨迹和草稿，或提出待确认预览。确认按钮才写入获准的数据修改，旧报价需要重新计算。

模拟预警出现后，先选语言并确认该预警，再生成草稿。编辑会保存新版本，复制只写系统剪贴板。预警或轨迹版本变化后，过去的草稿标为历史。
