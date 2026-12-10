# Task17 确认预警中英文通知草稿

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
