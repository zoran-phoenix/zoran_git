# Task16 真实 LangGraph 受限助手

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
