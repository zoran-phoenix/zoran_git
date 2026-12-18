# Task17 确认预警中英文通知草稿

## 最终衔接 fixwave（2026-12-11，BASE 9c95c56）

无子代理。DraftPanel缓存键绑定任务与轨迹双版本；TrackingPanel同任务过渡保留挂载，解决重量确认后旧稿current及unknown请求被父查询空窗卸载丢失。未改已review draft/confirm/worker服务。browser先RED，再桌面/手机GREEN：4 passed/33.0s；真实确认重量后不reload旧稿历史化、tracking_version不变、shipment.version增加，未知regen原URL/body/request_id/regenerate/Job ID及锁全部保留。真实持久正文/来源与空/failed/unavailable/历史卡可核对。后端相关196 passed，4项新PG测试通过；全量777 passed/2项缺worker挂载失败，补环境恢复7 passed。正式build/typecheck/lint通过，代码c4db97c；完整证据见 reports/final-acceptance.md 首节。模型全MockTransport/会话协议替身，真实语义门槛pending；作者自审无确认残余，交控制器一次scoped rereview待执行。

## Task17fixround2（2026-12-11）

BASE `c0d7d4f`，独立执行，无子代理。完整读取本目录 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-17-rereview1-result.md` 唯一 Important 及根报告；初次根目录读取 review 路径不存在，随后按现有 SDD 路径找到，未读巨型历史。GitHub 成熟参考重新读取 `https://raw.githubusercontent.com/riverqueue/river/master/example_unique_job_test.go` 的 ByArgs 唯一作业模式，不加依赖。

最小 UI 修复仅改变 DraftPanel 生成按钮一个 disabled 条件：持有未确定请求时，精确原操作重放不依赖当前 confirmation 的 valid；无保留请求时仍要求 valid。复用原 request ref/body，保留原 confirmation ID、request ID、regenerate（包括 true），不清锁换ID或重新授权。语言/confirm/regen 仍由 locked 保护，收到已有 Job 后由原 pending 状态继续保护。backend/worker/schema/迁移/credential 逻辑均无改动；前两项 ADDR 保持。runbook 补充来源变化后刷新再重放原操作的步骤。

以下 `C` 精确展开为 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`。仅该项目/18010，DB 操作串行，不操作其他容器、卷或秘密。真实模型调用 **0**，模型仍只在浏览器专用 driver 进程使用 MockTransport。

- browser RED（frontend 目录）：`$env:PLAYWRIGHT_BASE_URL='http://127.0.0.1:18010'; $env:PLAYWRIGHT_EXECUTABLE_PATH='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'; node ../node_modules/@playwright/test/cli.js test tests/drafts.spec.ts --project=chromium --no-deps --workers=1 --reporter=line -g 桌面` → **1 failed**，新增第136行期望生成按钮 enabled，实际 disabled。完整真实链：已生成并编辑 → 显式 regen 提交真实 Job → route.fetch 后 abort 丢失响应 → 独立 API 客户端模拟另一页推进240小时送达 → 点刷新草稿刷新 tracking → 确认过期/两份持久稿历史化 → 原ID重放按钮不可用。此时仍断言语言、confirm、regen锁；不是仅静态或无来源变化的 RED。
- 正式构建 `C build frontend` → **成功**，Dockerfile 内 `bun run build`（`tsc -p tsconfig.build.json && vite build`），**2617 modules**。`C up -d --no-deps frontend` → 只更新该测试前端成功。
- 独立 typecheck（frontend 目录）：`node ../node_modules/typescript/bin/tsc -p tsconfig.build.json --noEmit` → **exit 0**。
- 修复后首轮完整 browser **2 failed**：新增恢复状态码断言误写200，路由实际固定202；核对 `backend/app/api/routes/drafts.py:27` 后只修测试预期202，没有产品补丁。与 RED 阻塞不同，没有同一阻塞连续三次失败。
- 最终 browser（frontend 目录，上述 RED 命令移除 `-g 桌面`）→ **2 passed /16.4s**。覆盖桌面及390px手机/reduced-motion；原 unknown 首次生成原body/同Job恢复保留；新增来源变化 unknown regen 恢复核对202、原URL（confirmation ID）、完整body相同、regenerate=true、原Job ID相同，成功返回后 pending 继续锁语言/本页推进，过期确认不能新生成。保留真实409及422恢复、重新确认清旧错误、原文/编辑 actual textarea/copy 参数/API持久值、送达历史及reload、44px/16px/无横向溢出检查。既有 NO_COLOR/FORCE_COLOR warning，不影响结果。
- `git diff --check` → **exit 0**。本轮仅前端行为、浏览器测试、runbook、根报告；遵照要求不重跑已通过的768 backend，不跑worker/迁移，后端行为未变。

自审：限定 BASE→本轮diff；追踪 request ref 的创建/保留/释放、valid来源变化、locked与父组件推进保护、mutation精确body、backend prior request 分支先于current判断、query刷新与Job pending。原操作为regen时，恢复按钮虽调用 mutate(false)，已有request ref仍发送原regenerate=true，浏览器已实证；无保留request时不能绕过valid。没有改Editor或credential语义。用独立API客户端模拟另一页面来源变化，未启动第二个可见浏览器tab；系统剪贴板权限、独立408/5xx、页面reload持久unknown恢复未测，不声称新增支持。Job重放返回已有pending即可恢复查询，测试不派发这个已过期regen作业；没有新增模型调用或用量。

控制器请仅对 `c0d7d4f..本轮SHA` 的 DraftPanel、drafts.spec、runbook 和本节做 scoped review；本自审不代替控制器独立review。**真实中英模型语义、选型授权、11.1–11.3仍 pending，未宣称Task17阶段验收通过。**

## Task17fixround1（2026-12-11）

本轮 BASE `af6ac03663f69cc6bdf2745f513b14ea8eb662cd`，独立执行，无子代理。只修复 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-17-review-result.md` 三项 Important。初次根目录/默认 rg 搜索未包含忽略的隐藏目录，随后显式列出该 SDD 目录找到并完整读取 review，未读巨型日志。GitHub 参考重新读取 `https://raw.githubusercontent.com/riverqueue/river/master/example_unique_job_test.go`（ByArgs 唯一作业），复用现有 SQLModel/Job，不加依赖。

修复：确认查询及唯一键包含 credential_version，新增 `f17100000017` 仅替换唯一约束，不改旧确认或 Job。改密、登录后必须明确重新确认得到新 ID，恢复首次生成和 regen；旧确认仍不能授权新派发，原来历史重放分支不变。历史卡 textarea/copy 使用持久 draft.text，最新编辑卡保留实际输入。明确4xx（408除外）释放请求锁，重新确认清除旧请求错误；网络未知/408/5xx保留 request ID，禁止切语言、换确认和 regen，允许相同操作重放。“刷新草稿”同时刷新 tracking，不依赖 reload 恢复。API schema 不变，无需生成 client。

以下 `C` 精确展开为 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`，命令从根执行（browser 除外）。共享 PG 测试串行；只有该项目测试容器及18010，不操作其他容器、卷或秘密。模型调用始终 MockTransport，真实调用 **0**。

- RED `C run --rm api uv run pytest tests/integration/test_drafts.py -k password_change_requires_new_confirmation -q --tb=short` → **2 failed,19 deselected,1 warning/1.30s**：改密重新确认仍是旧 ID，覆盖生成前/生成后两种状态。GREEN `C run --rm api uv run pytest tests/integration/test_drafts.py -q --tb=short` → **21 passed,1 warning/8.56s**。真实PG、改密API、旧token401、新token登录/确认、新确认幂等及生成/regen均验证；旧记录credential未改、原文变历史，HTTP协议调用数2/3。
- `C run --rm api uv run alembic upgrade head` → **f17000000017 → f17100000017** 成功。`C run --rm api uv run python -c 'from alembic.migration import MigrationContext; from alembic.autogenerate import compare_metadata; from app.core.db import engine; from app.models import SQLModel; c=engine.connect(); diff=compare_metadata(MigrationContext.configure(c, opts={"include_object": lambda obj,name,type_,reflected,compare_to: name == "notificationconfirmation" if type_ == "table" else True}), SQLModel.metadata); assert not diff, diff; print("Confirmation metadata: no differences"); c.close()'` → **Confirmation metadata: no differences**。没有执行有数据降级；降级遇到跨凭证重复来源由PG原子拒绝，不删除/合并历史，runbook写明。
- 相关回归 `C run --rm api uv run pytest tests/integration/test_drafts.py tests/integration/test_assistant.py tests/integration/test_budget.py tests/api/test_identity.py tests/api/test_credential_lock_order.py -q --tb=short` → **113 passed,1 warning/21.33s**。
- 本轮仅一次完整backend：`C run --rm api uv run pytest -q --tb=short` → **768 passed,1 warning/123.43s**。warning为既有anyio CallSpec2弃用；其后只修改frontend/docs及迁移import排序，无后端逻辑修改。完成后 `C run --rm api uv run python -m app.initial_data` → **Initial data created**，再串行browser。
- browser RED：在下述最终命令增加 `-g 桌面`，原文断言 **1 failed**（Expected原文、Received编辑文本）；再增加恢复断言 **1 failed**（409后语言disabled）。修复后扩展422用例，桌面/手机 **2 failed** 暴露重新确认后旧错误仍显示，补 generate.reset；没有同一阻塞连续三次失败。unknown/422部分首跑不是独立RED，不虚称所有断言逐项RED。
- 正式 `C build frontend` 两次均 **bun run build（tsc + Vite）成功，2617 modules**；第二次含重新确认清旧错误。每次 `C up -d --no-deps frontend` 只更新本测试前端。
- 最终 browser，frontend目录执行：`$env:PLAYWRIGHT_BASE_URL='http://127.0.0.1:18010'; $env:PLAYWRIGHT_EXECUTABLE_PATH='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'; node ../node_modules/@playwright/test/cli.js test tests/drafts.spec.ts --project=chromium --no-deps --workers=1 --reporter=line` → **2 passed/17.3s**。真实source advance导致409，语言解锁；刷新后旧确认失效，切语言/重新确认无需reload。422为边界替身，确认可恢复且旧错误清除。unknown由route.fetch真实提交Job后abort响应；按钮保持保护，重放body完全相同、Job ID相同。真实离线worker执行成功后保存编辑，原文/编辑版实际textarea及copy参数分别断言，API持久值分别正确；送达变历史，另保留既有reload持久历史检查。手机44px/16px/reduced-motion/无横向溢出通过。既有NO_COLOR/FORCE_COLOR warning；clipboard替身不证明系统权限。
- `C run --rm -v "${PWD}/backend:/edit" api uv run ruff check /edit/app/domain/drafts/models.py /edit/app/domain/drafts/service.py /edit/tests/integration/test_drafts.py /edit/app/alembic/versions/f17100000017_confirmation_credential.py` 首次迁移import排序1错，修正后 **All checks passed**。`git diff --check` 通过（Windows LF/CRLF提示）。

自审范围：三项review → confirm查询/唯一约束迁移 → owner锁及旧credential/Job边界 → Editor状态/版本 → 4xx/unknown请求锁 → tracking刷新 → 对应API及浏览器断言。保留原历史重放语义，未放宽执行授权；未知响应未新发request ID；未增加模型/发送能力。worker无改动，本轮未重复worker套件；本轮没有独立浏览器408/5xx用例。后续控制器须 scoped review BASE→本轮提交及上述文件。**真实中英语义/模型选型与授权、11.1–11.3验收仍 pending，原任务未勾，不宣布Task17阶段验收通过。**

BASE `03b1a8400dfaa3aa824aba355ecc3406c828e880`。独立实施，无子代理。实际真实 model calls **0**。真实模型选型、DeepSeek 授权及真实中英安全语义验收 **pending**；source tasks 11.1–11.3 原有未勾状态保持，不把协议替身当真实验收。控制器独立 review 待执行。

## 来源与实现裁定

根目录无 brief/global-context，实际读取 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/{task-17-brief,global-context}.md`，权威 shipment-monitoring/ai-assistant spec、design 通知/工具/预算章节及现有 tracking、Job、预算/provider、Task16工具接口；未读全计划巨型历史。

GitHub 成熟参考实际读取：`https://github.com/riverqueue/river/blob/master/example_unique_job_test.go` 的 ByArgs 唯一作业及重复插入复用；`https://github.com/openai/openai-python/blob/main/examples/parsing.py` 的 Pydantic 严格结构输出。最初猜测 River 两个文档路径 404，随后 GitHub tree 定位真实示例。仅借鉴模式，不安装 River、队列或第二套模型 SDK；复用 SQLModel/PG、现有 Job/worker、Task10预算和 gateway.provider_client。

确认由独立用户API/按钮创建，绑定 owner/alert/version/trackingversion/language；只有 zh/en。相同确认与版本唯一，同确认不同 requestID 也复用最新作业；请求ID绑定原操作，成功重放返回已有事实。语言首次须另确认/调用，切换本身零调用；明确 regenerate 才创建新 Job/用量，不自动重试未知付费。通用 jobs/retry 拒绝通知阶段。

模型输入仅对应包裹的当前可见模拟事件、当前预警/状态/版本，无未来预置轨迹、原始账号秘密或额外工具。严格输出schema及event来源校验，风险要求 uncertainty，prompt 含中英禁止原因/赔付/到达承诺/已联系等负例；保守字符串拦截只是一道边界，不能证明真实语义安全或语言质量。失败不写预置假稿。

锁序 owner→shipment→alert→confirmation→job，budget 后再次重查 active/credential/source/lease，预留 uncertain commit 为网络前授权线性化点；网络期间无业务锁。同租约并发由持久 `_draft_started` 认领限制一次 HTTP。前置过期409/零调用，派发中送达/源变/撤权后付费原文存历史，不视为当前建议。Job 成功、任务/预警/轨迹版本及原凭证均有效才是当前。HTTP错误先结算有效usage；无usage保留uncertain，timeout独立分类。未配置/未选型/未授权明确model_unavailable。

三个持久表及迁移 f17，编辑追加新版本保留模型原文，expected_version防覆盖。复制仅剪贴板，未增加邮件/URL/购买/支付工具。Task16 read-drafts使用真实同owner/task只读服务；调整旧未提供断言和prompt。Job契约增加draft阶段，Python3.11 worker只提交 worker_id/attempt到固定内部API；未给 worker 草稿/预算表读写权限，未增加业务库授权。

UI 白黑蓝/lucide，44px目标/16px输入，复用transform/opacity和reduced-motion；明确模拟、历史、失败及预算，不含sender。确认后用户单独点生成，pending锁语言与本页推进来源，原文/编辑历史分别可见。浏览器协议替身在测试专用Python模块注入 MockTransport，产品无testprovider开关。

## 验证记录

`C = docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`。共享DB套件均串行，只18010环境，不操作其他容器/卷或输出秘密。所有模型网络均 MockTransport；测试配置的授权值只在测试进程有效。

- RED `C run --rm api uv run pytest tests/integration/test_drafts.py -q --tb=short` → **1 failed /0.73s**，缺少 drafts 模块。最初该测试只覆盖排队后过期；另补真实独立Session网络回调期间送达测试，未将前者冒充网络期间验收。
- 初次GREEN **1 passed/0.66s**；扩展协议/PG/独立Session并发后 **12 passed/4.72s**；撤权/预算/API扩展后 **19 passed/7.14s**。包括未确认零调用、同确认不同ID去重、同租约并发只1HTTP、成功重放、显式regen2usage、首次新语言、原文编辑历史和expected_version、跨owner/admin404、网络前/期间active/credential撤销、开始前源变、未知用量保留/禁止retry、HTTP401/503真实usage结算、错误来源/语言/确定性/不安全文本拒绝。补充例有首跑GREEN，不虚称逐项RED。
- 期间两次环境/脚本错误不算RED：Windows Python默认GBK导致jobs.py编码错误，修复为UTF8；随后精确字节定位脚本首次未匹配CRLF，第二次修正。OpenAPI生成器首次从根目录使用错误相对路径，改在frontend目录运行成功。未出现同一阻塞连续三次失败。
- worker RED `C run --rm worker-tests uv run --frozen pytest tests/test_extraction.py -k draft_bridge -q -p no:cacheprovider --tb=short` → **1 failed/0.27s**，缺少桥接函数。实现后受影响 `tests/test_extraction.py tests/test_contract.py tests/test_jobs.py` → **34 passed/108.69s**，含既有真实OCR路径。增加run_one测试首次受浏览器遗留pending作业干扰，改为绑定自身真实PG租约，draft两项 → **2 passed/0.37s**；最终受影响回归结果下补。
- 相关回归 `C run --rm api uv run pytest tests/integration/test_drafts.py tests/integration/test_assistant.py tests/integration/test_jobs.py tests/integration/test_budget.py tests/integration/test_model_boundary.py tests/domain/test_tracking.py tests/api/test_credential_lock_order.py -q --tb=short` → **1 failed,198 passed/61.19s**，唯一失败Task16旧未提供草稿断言，已更新真实服务预期。
- 本轮唯一一次完整 backend `C run --rm api uv run pytest -q --tb=short` → **766 passed,1 warning/122.49s**。既有anyio CallSpec2弃用警告。之后 `C run --rm api uv run python -m app.initial_data` 成功，恢复被套件清理的管理员，再串行browser。
- `C run --rm api uv run alembic upgrade head` → f16→f17成功。MigrationContext.compare_metadata只过滤三个Task17表 → **Task17 metadata: no differences**。未做有数据表downgrade，不声称无关旧schema漂移消失。
- OpenAPI导出并在frontend目录 `node ../node_modules/@hey-api/openapi-ts/bin/run.js` 成功；生成client移除空白行尾。`node ../node_modules/typescript/bin/tsc -p tsconfig.build.json --noEmit` 成功。`C build frontend`两次正式Dockerfile内 **bun run build成功**（tsc+Vite，2617 modules）；最后一次包括pending来源锁修复。`C up -d --no-deps frontend`只更新本测试前端。
- browser RED（下述命令加 `-g 桌面`）**1 failed**：面板不存在；第一次复跑API重启未就绪502（环境错误），健康200/initadmin后第二轮编辑复制均通过但历史文本exact匹配错误。依据真实页面检查改为前缀匹配，无产品假修复。增加pending来源锁断言后 **1 failed**：推进按钮可用，修复父子pending状态联动。
- 最终browser：frontend目录 `$env:PLAYWRIGHT_BASE_URL='http://127.0.0.1:18010'; $env:PLAYWRIGHT_EXECUTABLE_PATH='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'; node ../node_modules/@playwright/test/cli.js test tests/drafts.spec.ts --project=chromium --no-deps --workers=1 --reporter=line` → **2 passed/15.3s**。真实异常→确认英文→持久Job/预算/生成服务（HTTP协议替身）→真实编辑→剪贴板替身验证复制→真实推进送达→历史过期→刷新保留原文/编辑历史，手机44px/16px/reduced-motion/无横向溢出。clipboard替身不证明系统剪贴板权限，模型替身不证明安全语义。既有NO_COLOR/FORCE_COLOR warning。
- `C run --rm -v "${PWD}/backend:/edit" api uv run ruff check /edit/app/domain/drafts /edit/app/api/routes/drafts.py /edit/app/api/routes/jobs.py /edit/app/domain/jobs /edit/app/models.py /edit/app/api/main.py /edit/app/domain/assistant/tools.py /edit/tests/integration/test_drafts.py /edit/tests/utils/task17_job.py` → **All checks passed**。新文件format/import/测试分号lint已修。git diff --check通过；作者沿用zoran。

## 自审与真实 gate

最终 worker 受影响回归：`C run --rm worker-tests uv run --frozen pytest tests/test_extraction.py tests/test_contract.py tests/test_jobs.py -q -p no:cacheprovider --tb=short` → **35 passed,8 warnings/105.47s**。警告为既有pytest cache_dir配置、SWIG/setuptools/PaddleOCR弃用，未隐藏或当作失败。包含新draft run_one桥接及真实OCR路径；未重跑无关模型质量验收。

自审API→按钮授权→owner/source锁→Job幂等→预算→HTTP派发→usage→结果历史→只读工具及UI缓存。伪造租约在边界409，不能改写作业错误；网络重入返回已有running状态。PG并发使用真实独立Session，不能以SQLite证明。风险文案拦截和来源引用只证明机械边界，不保证模型语义；真实中英样例及真实模型E2E仍pending，不能宣称阶段交付验收完成。worker失联沿用两分钟租约；跨页面/其他API仍可改变来源，返回时按版本严格历史化。本页面pending来源锁不是数据库禁止物流进展。控制器需独立review。
