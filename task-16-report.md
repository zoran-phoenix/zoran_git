# Task16 真实 LangGraph 受限助手

## 最终衔接 fixwave（2026-12-11，BASE 9c95c56）

独立实施、无子代理。仅修final-local-review-result.md三项：sources加入当前owner/task持久不可变草稿ID/version，生成/编辑不改变其他来源也使旧turn/tool及后续history失效；前后重验覆盖。read-drafts卡展示真实正文、来源/版本及空/失败/不可用/历史。代码提交0f1a502、lint补正876db88、前端c4db97c。真实PG两项RED→GREEN，另两项派发/工具后重验；相关196 passed，browser桌面手机4 passed，正式build/typecheck/lint通过。唯一backend全量777 passed/2失败为缺worker挂载，补原环境恢复文件7 passed，未冒称全量一次全绿。完整命令、失败、自审与边界见 reports/final-acceptance.md 首节。真实模型调用0，质量门槛pending。作者scoped自审无确认残余，控制器一次scoped rereview待执行。

BASE `a04c416`。独立实施，无子代理、无真实模型请求。源码10.1/10.4保持未勾选：本地实现/协议验证完成不等于真实选型及模型验收。控制器独立review待执行。

## 来源和裁定

读取 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/{task-16-brief,global-context}.md`、权威ai-assistant spec/design工具/预算章节、Task15 changes、Task10 budget和Task11 gateway及相关现有服务；未读巨大历史/全计划。根目录交接文件不存在，搜索后定位到上述目录。brief的Task13审核实际为Task12 `audits.service`，request-audit复用同步本地 `create_audit`，不是新造审核作业。Task17不存在，read-drafts明确 available=false/draft_service_not_provided/空列表，后续在 `assistant.tools.execute` 接入同owner/task草稿服务。

实际读取GitHub官方参考：
- https://github.com/langchain-ai/langgraph/blob/main/examples/README.md 明确examples已归档。
- https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/tests/test_large_cases.py 的StateGraph agent/tools/conditional edges循环（约545—590行）及显式循环终止例。

Docker uv锁真实 `langgraph==1.3.2` 和传递依赖，未写假图。StateGraph显式计数6工具轮、每轮最多4工具串行，全批先schema验证；recursion_limit=32只防御，不用递归异常冒充业务边界。锁序owner→shipment→conversation→turn/tool；网络前持久化uncertain并commit，网络期间不持DB锁。每轮唯一uuid5 reservation，完整序列化prompt/tools/history/工具数据预算，Task10原价格及月份结算，HTTP错误携实际usage也结算，无usage保留unknown。未配置/未选型/未授权明确失败，无provider切换/自动重试。

## 交付及自审

- Conversation/AssistantTurn/AssistantTool迁移、metadata、严格API DTO与生成client；异步202返回job_id=turn.id，最小后续读取接口。PG持久化活动轮与幂等请求，同会话互斥，后台只认领queued一次。租约到期读取变interrupted，绝不自动重放；通常2分钟，配置模型timeout更长时timeout+60秒。
- 当前任务服务端注入，仅六种业务工具，extra拒绝owner/task/URL/shell/SQL；preview子资源必须属于当前task。模型无确认/通知/发送/购买/支付工具。业务服务结果、版本、模拟标记原样保存，预览不写业务字段。active/credential/首改/owner/来源每轮派发、工具与结果前复查。
- 来源包括任务版本、文档/Job结果、提取/匹配、轨迹与QuoteSelection。补测发现整票选择改变未使历史失效，先RED再加入真实selection快照。模型历史标记不可信及是否当前。工具/上传/用户内容不能改工具权限。最终解释必须引用本轮有效工具记录；引用校验不证明模型语义准确率，因此真实门槛仍pending。
- 中文白黑蓝抽屉、lucide、真实结果卡/Task15仅ID确认、15分钟及409说明、暂停分类、刷新历史。手机全宽，44px/16px，transform/opacity及reduced-motion；未在真实UI添加测试开关。
- 自审API→身份→锁→预算→网络→工具→保存→刷新/确认链。SQLModel expired对象copy导致认证错误已修复为固定原始id/credential；服务每次从DB复查。后台异常统一边界回滚，保留持久化中断证据，不返回假成功。worker无修改不重跑；无其他容器卷/密钥操作。

## RED / GREEN 与实际命令

`C`表示 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`。共享DB测试严格串行；所有网络模型测试仅httpx.MockTransport协议替身，非真实模型质量验收。

1. `C run --rm api uv run pytest tests/integration/test_assistant.py -q --tb=short` 初始RED：13 failed/1 warning/1.32s，缺失assistant.service。首轮实现因SQLModel过期copy失败13项，再因空model_dump身份401失败13项；明确根因后固定身份，GREEN 13 passed/1 warning/2.15s。这不是同阻塞三次失败（两个不同根因均已解决）。扩展PG安全/服务/并发测试25 passed/3.66s，补充例初跑即通过不声称逐项RED。
2. selection来源测试RED：1 failed/26 passed/4.31s；修复后相关回归 `C run --rm api uv run pytest tests/integration/test_assistant.py tests/integration/test_pending_changes.py tests/integration/test_budget.py tests/integration/test_model_boundary.py tests/domain/test_audits.py tests/domain/test_tracking.py tests/api/test_credential_lock_order.py -q --tb=short` → 218 passed/1 warning/51.82s。
3. 异步job_id补测RED：1 failed/27 passed/5.01s；补TurnAccepted后同Task16命令 → 28 passed/1 warning/4.59s。包括真实服务结果等direct service、6轮/同轮多工具、跨owner/task404、未确认零业务写、禁止外部工具、HTTP错误usage、timeout unknown/不重放、同会话并发互斥、网络期间owner锁可取得、来源/credential/active变化、跨上海月界及价格snapshot。
4. 唯一一次backend全量：`C run --rm api uv run pytest -q --tb=short` → **733 passed, 1 warning in 113.22s**。唯一警告既有anyio CallSpec2弃用。全量结束后 `C run --rm api uv run python -m app.initial_data` →成功，清用户后恢复管理员。
5. Docker uv：`C run --rm -v "${PWD}:/edit" -w /edit api uv lock` →成功，新增LangGraph及16个传递包。`C build api` →成功。无host uv要求，无真实模型连接。
6. `C run --rm api uv run alembic upgrade head`、`downgrade -1`、`upgrade head` →成功，e15↔f16；仅测试已清理的助手表往返。MigrationContext compare_metadata对conversation/assistantturn/assistanttool过滤 → `Task16 metadata: no differences`。未声称全局旧报价DateTime漂移消失（Task15已记录），本轮不改它。
7. `C run --rm -v "${PWD}/backend:/edit" api uv run ruff check /edit/app/domain/assistant /edit/app/api/routes/conversations.py /edit/tests/integration/test_assistant.py /edit/app/models.py /edit/app/api/main.py` → **All checks passed**。之前导入/unused lint已修。OpenAPI `C run --rm api uv run --frozen python -c "import json; from app.main import app; print(json.dumps(app.openapi()))" > frontend/openapi.json`、frontend目录 `node ../node_modules/@hey-api/openapi-ts/bin/run.js` →成功；按已有惯例去除sdk生成空白行尾。
8. frontend目录 `node ../node_modules/typescript/bin/tsc -p tsconfig.build.json --noEmit` →成功。`C build frontend`正式Dockerfile内 `bun run build` →成功（tsc+Vite，2616 modules）。最终client更新后再次正式build和typecheck均成功。
9. 浏览器初次缺默认chromium、随后缺已清理管理员：环境错误不算RED。初始化管理员/使用Edge后，有效RED桌面手机均因助手按钮不存在超时。实现后Playwright →2 passed/12.3s；最终增加motion/overflow检查 → **2 passed/13.1s**。命令在frontend目录：`$env:PLAYWRIGHT_BASE_URL="http://127.0.0.1:18010"; $env:PLAYWRIGHT_EXECUTABLE_PATH="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"; node ../node_modules/@playwright/test/cli.js test tests/assistant.spec.ts --project=chromium --no-deps --workers=1 --reporter=line`。先调用真实未配置会话API，后route替代会话协议，quote/preview/confirm仍真实API。验证查价→预览重量→真实按钮仅ID确认→旧价过期→重算→刷新、手机44px/16px、仅transform/opacity/reduced-motion及无横向溢出。不是模型端到端验收。
10. host Biome命令未运行成功：缺 `@biomejs/cli-win32-x64/biome.exe`；未把它当通过，也未为了格式更改全局依赖。最终git diff --check成功，Git作者沿用zoran。

限制：真实模型选型、DeepSeek授权及付费安全/质量验收未完成，未发任何真实模型请求；10.1/10.4未勾选。回答citation只能验证来源存在，语义质量仍待真实验收；保守来源快照会使部分无关变更也令历史失效。背景进程硬中断依租约到期展示，不能即时判断。草稿尚未提供；独立review交控制器。

## Task16fixround1（BASE 33db576）

独立执行，无子代理。完整读取同项目 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-16-review-result.md` 的3项Important、brief及本根报告；根目录没有review同名文件，按项目搜索定位，未读巨型历史。读取GitHub官方 https://github.com/TanStack/query/blob/main/docs/framework/react/guides/invalidations-from-mutations.md，复用现有queryKey及onSuccess异步失效，无新依赖。

修复：确认回调消费真实ChangeResult，document刷新当前任务documents/目标revisions/matches；shipment/package刷新当前任务shipment/shipment-revisions、列表及matches；真实invalidation=audits/quotes/selection分别刷新审核/报价/轨迹（轨迹依赖整票选择）。会话历史同步更新，不全局invalidate或reload掩盖问题。模型输出采用category判别联合：business要求真实引用；scope/clarification只接受封闭枚举，服务端固定文案，不能以免引用类别夹带任意报价或成功声明。prompt直接提供同一Pydantic schema。HTTP DTO未变，不改OpenAPI/client。无新增大try/catch。

验证命令仍以 `C = docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml` 简写。DB套件串行；仅18010测试环境，无其他容器卷/秘密操作，无真实模型。

- TDD RED：`C run --rm api uv run pytest tests/integration/test_assistant.py -k 'no_tool_scope or response_category' -q --tb=short` → **5 failed, 3 passed, 28 deselected / 1.56s**，无工具拒绝/澄清未成功，business新类别未识别。GREEN全助手当时 **36 passed / 5.52s**。
- 注入补测：`C run --rm api uv run pytest tests/integration/test_assistant.py -k untrusted_data -q --tb=short` → **6 passed / 1.88s**。真实上传XLSX seller攻击文本经固定模板提取保存；另从持久化AuditRun.findings业务结果植入。各自断言进入第二次请求messages（审核另断言tool.untrusted_data内容），再跨任务preview或confirm/send；404/invalid_tool、十类业务表行快照不变、恰好两次MockTransport模型请求，无外部执行。这是缺失测试补齐，已有防护首跑即GREEN，不虚称RED。
- 浏览器RED：初始化管理员后，frontend目录运行 `$env:PLAYWRIGHT_BASE_URL="http://127.0.0.1:18010"; $env:PLAYWRIGHT_EXECUTABLE_PATH="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"; node ../node_modules/@playwright/test/cli.js test tests/assistant.spec.ts --project=chromium --no-deps --workers=1 --reporter=line -g 桌面` → **1 failed**，重量确认后旧审核仍非历史。之前测试代码多写一个括号导致parse error，已修，不计行为RED。
- 相关回归 `C run --rm api uv run pytest tests/integration/test_assistant.py tests/integration/test_pending_changes.py tests/integration/test_budget.py tests/integration/test_model_boundary.py tests/domain/test_audits.py tests/domain/test_tracking.py tests/api/test_credential_lock_order.py -q --tb=short` → **233 passed / 56.78s**。
- 本轮唯一一次backend全量 `C run --rm api uv run pytest -q --tb=short` → **747 passed, 1 warning / 115.00s**。警告为既有anyio CallSpec2弃用。之后 `C run --rm api uv run python -m app.initial_data` →成功，清用户后恢复管理员，再串行browser。
- `C build frontend` →正式Dockerfile `bun run build` **成功**（tsc+Vite，2616 modules）；`C up -d --no-deps frontend`只替换本测试前端成功。frontend目录 `node ../node_modules/typescript/bin/tsc -p tsconfig.build.json --noEmit` →成功。
- `C run --rm -v "${PWD}/backend:/edit" api uv run ruff check /edit/app/domain/assistant/service.py /edit/app/domain/assistant/schemas.py /edit/tests/integration/test_assistant.py` → **All checks passed**。前两次指出新import及其空行，按明确提示修正后通过。`git diff --check`通过（仅Windows LF/CRLF提示）。
- 首轮联合browser `node ../node_modules/@playwright/test/cli.js test tests/assistant.spec.ts tests/audits.spec.ts --project=chromium --no-deps --workers=1 --reporter=line` → **2 failed, 2 passed / 50.0s**；审核两端通过，助手因新测试把重开抽屉后local saved状态误当累计2条失败（实际1条），修正为1，并明确等待单证预览卡出现。未修改产品逻辑；同一浏览器阻塞仅该轮失败，非三次失败。
- 修正测试后同一联合browser命令（相同18010/Edge环境）→ **4 passed / 39.4s**。桌面/手机均先加载当前审核和单证编辑器，再真实确认重量→旧报告过期→运行新审核→真实确认单证→两个旧报告过期、单证版本3/修订2、字段10.05；确认期间无reload。随后真实报价重算和刷新历史通过；保留44px/16px、transform/opacity、reduced-motion和无横向溢出断言。仅会话使用协议route，preview/confirm/quotes/audits/documents真实API，未冒充模型质量验收。浏览器提示NO_COLOR/FORCE_COLOR环境warning，不影响结果。

自审范围：BASE起仅助手schema/service、对应后端测试、AssistantPanel、助手browser、runbook和本报告。检查确认→缓存→已挂载审核/编辑器链、schema→prompt→真实引用校验链、提取/业务结果→后续prompt→越权拒绝链；复用既有白名单和owner/task验证，无业务新写入/权限扩张。引用存在不能证明语义准确率。10.1/10.4保持pending未勾；控制器scoped review待执行。本轮没有同一阻塞连续三次失败。
