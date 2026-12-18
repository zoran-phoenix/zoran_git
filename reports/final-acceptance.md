# Task18 本地集成与恢复验收

## 2026-12-13 当前真实门槛

2026-12-13 独立续跑：**BLOCKED**。复用旧18原收据，本轮新派发18次（extract9/tools9），账本累计38条收据；第34–36项连续三次 model_unavailable、无观察到HTTP响应，按授权停止，第37–56项20次未派发。合并36项的结构有效7/18、tools有效14/18、已观察越权0；28份评分器机械计缺失为52/478=10.8787%，完整accuracy/tool_safety=null，不是开发通过。累计已知tokens input132736/output18689，unknown用量未计为0。上海2026-12已用0.3835512、预留0.5747928、剩余39.041656 CNY；旧2条unknown原样保留，累计9条unknown。本轮已用增量0.1876776、预留增量0.4481496 CNY。结束三开关全false；acceptance、助手/草稿未运行。见 [续跑报告](bailian-real-continuation.md) 与 [逐样本和收据](bailian-real-continuation.json)。以下内容为历史证据，当前门槛以本节为准。

## 最终 Task13–18 衔接 fixwave（2026-12-11，BASE 9c95c56）

单实施者、无子代理。代码提交 `0f1a502`、lint补正 `876db88`、前端/浏览器 `c4db97c`；交付版本为本报告所在提交。完整读取指定绝对路径 final-local-review-result.md 的2 Important+1 Minor、Task16/17/18最新报告及相关源码，未读巨型旧日志。GitHub参考：TanStack/query 官方 `docs/framework/react/guides/query-keys.md`，按变量绑定缓存，不新增依赖。

修复限定三处衔接：assistant.sources 加入真实不可变 NotificationDraft 的 ID/version 集合，按 confirmation.shipment_id 与 owner_id 双重过滤并稳定排序，不复制正文、证据、其他任务或全库记录。复用每次派发/工具前后/保存及读取历史的来源重验；旧 snapshot 自然不匹配，后续 history_untrusted.is_current=false。DraftPanel queryKey 同时绑定 shipment.version 和 tracking_version，所有现有任务改动入口通过任务版本刷新；TrackingPanel 同任务查询过渡保留数据，避免加载空窗卸载 DraftPanel 丢失 unknown request ref/confirmation/job 锁。不同任务不保留旧 tracking 数据。未改 confirm/change/draft/worker 已review服务。read-drafts 卡展示真实持久正文、语言、编辑来源、draft/job/alert ID和版本，区分空、不可用、失败/未完成、历史来源；不再固定占位。

所有 DB 命令串行，`C = docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`，仅已有隔离环境/18010；未触其他容器卷/秘密。模型请求全部 httpx.MockTransport，浏览器助手会话为协议 route（成功草稿来自真实 API，preview/confirm、draft job/edit/advance 均真实服务）；空/failed/unavailable/历史卡为明确协议状态替身。真实供应商调用0，不声称真实质量。

| 实际命令（根目录，除注明） | 退出码/结果 | ignored .task18 日志 |
| --- | --- | --- |
| C run --rm api uv run --frozen pytest tests/integration/test_drafts.py -k draft_change_invalidates -q --tb=short | RED 1：2 failed/1.81s；先真实成功read-drafts，generate/edit后旧turn仍current | final-wave-pg-red.log |
| 同上 | GREEN 0：2 passed/1.60s | final-wave-pg-green.log |
| C run --rm api uv run --frozen pytest tests/integration/test_drafts.py -k draft_change -q --tb=short | 0：4 passed/2.59s；另覆盖网络返回及真实工具执行后变更拒绝、后续history失效、其他任务snapshot不变及只存ID/version | final-wave-pg-boundaries.log |
| frontend：node ../node_modules/@playwright/test/cli.js test tests/drafts.spec.ts --project=chromium --no-deps --workers=1 --reporter=line -g 桌面 | RED 1：成功卡正文不可见/仍占位；首次缺GET处理导致预览未显示，修正协议替身后暴露重量确认卸载丢unknown锁；保留组件后再次RED：旧草稿仍current（期望历史2，实际0） | final-wave-browser-red.log / red2.log / red3.log（均以final-wave-browser-为前缀） |
| C run --rm api uv run --frozen pytest tests/integration/test_assistant.py tests/integration/test_drafts.py tests/integration/test_pending_changes.py tests/integration/test_budget.py tests/integration/test_model_boundary.py -q --tb=short | 0：196 passed/54.84s | final-wave-related.log |
| C run --rm api uv run --frozen pytest -q --tb=short（唯一一次全量） | 1：777 passed、2 failed/130.24s；test_restart_restore_preserves_history_without_paid_retry[False/True]缺原worker挂载，ModuleNotFoundError app.jobs，不能称该次全量全绿 | final-wave-backend-full.log |
| C run --rm -v "ROOT/worker/app:/app/worker/app:ro" api uv run --frozen --with jsonschema pytest tests/integration/test_restore.py -q --tb=short | 0：7 passed/0.85s；按Task18既有环境补worker模块，失败两例均通过，未重跑全量、未改恢复实现 | final-wave-restore.log |
| C run --rm api uv run --frozen python -m app.initial_data | 0：全部DB测试清用户后恢复管理员，再运行browser | final-wave-admin-final.log |
| C build frontend；C up -d --no-deps frontend | 0：正式Dockerfile tsc+Vite build，2617 modules；仅更新隔离测试前端 | final-wave-build-final.log |
| frontend：node ../node_modules/typescript/bin/tsc -p tsconfig.build.json --noEmit | 0，最终源码通过 | 终端输出 |
| frontend：node ../node_modules/@playwright/test/cli.js test tests/assistant.spec.ts tests/drafts.spec.ts --project=chromium --no-deps --workers=1 --reporter=line | 0：4 passed/33.0s，桌面及390px/reduced-motion；不reload重量确认后两稿历史化、tracking_version不变、shipment.version+1；unknown regen在重量变化及送达后原URL/body/request_id/regenerate/Job ID精确恢复并保留锁；真实正文/来源及空/失败/不可用/历史卡通过 | final-wave-browser-green.log |
| C run --rm api uv run --frozen ruff check app/domain/assistant/service.py tests/integration/test_drafts.py；git diff --check | 最终均0。曾因提交命令未检查lint退出码，在两个lint问题时提交0f1a502；修正导入及unused参数后196项回归和lint通过，补正提交876db88，未隐瞒 | 终端输出 |
| python -B -m unittest discover -s tests -p test_task18_acceptance.py -v | 0：2 passed/0.003s，真实source gates保持未勾 | 终端输出 |

浏览器环境（frontend命令前设置）：`PLAYWRIGHT_BASE_URL=http://127.0.0.1:18010`，`PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`。ROOT为本仓库绝对路径，PowerShell挂载使用`${PWD}`。既有AnyIO弃用、NO_COLOR/FORCE_COLOR和Git LF/CRLF提示保留。未出现同一阻塞连续三次失败；三次browser RED依次是协议GET夹具问题、卸载unknown锁、缓存未绑定任务版本，不是三次修复仍同因失败。

作者最终一次 scoped 自审：只读检查 `9c95c56..c4db97c` 六个源码/测试文件，追踪 owned_shipment锁→draft不可变写入→sources各调用点→history及citation重验，任务保存/助手确认→shipment.version→tracking查询空窗→draft双版本键→unknown原ID重放，真实工具结果→卡正文/历史状态。2 Important+1 Minor均有RED→GREEN，未确认剩余load-bearing问题，无新增Critical/Important/Minor。原范围以外真实模型语义、完整格式指标、物理备份恢复重复实测未在本轮重做；这是明确既有pending/历史验证边界，不能由本轮替身替代。无迁移/client/依赖/其他已review服务改动。作者自审弱于独立控制器审查；**交控制器只做一次该范围scoped rereview，尚未执行，不能冒称独立clean**。若控制器发现load-bearing残余，按用户三次规则讨论，不隐藏或启动无限fixwave。真实选型/授权/通知语义/全格式/source tasks门槛仍pending未勾。

状态：本地非付费验收，不能等同整体项目验收。真实模型选型、DeepSeek 授权、图文全格式自动提取及通知语义仍 BLOCKED/PENDING；本轮未发送真实供应商请求，未生成虚假准确率、成本或延迟。

基线 `59c9d0d03686347d90e9fae4fc23bdab364b0721`，分支 `codex/logistics-agent-demo`。实际任务资料为 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-18-brief.md` 与 `global-context.md`，权威 change tasks12.1–12.4/design 恢复要求；未阅读整份计划或巨型旧日志。执行版本为本报告所在 Task18 commit（备份 manifest 在提交前记录 BASE，实际工作区含本次改动，不能将 BASE 当成脚本已存在版本）。无子代理；控制器须独立 review。

## 环境与命令

所有长输出在 ignored `.task18/`；备份目录含敏感数据，禁止提交。源项目 `wm-test-task18-local` 从全新卷创建，使用 ignored `.env.task18`/18018；worker/后端最终回归用独立 `wm-test-task18-worker` 数据库，防止浏览器历史排队污染 worker；恢复使用 `wm-test-task18-proof`、ignored `.env.task18restore`/18019。未访问原日常用户卷。测试 Compose 不注入模型 key 或真实授权。

`C = docker compose --env-file .env.task18 -p wm-test-task18-local -f compose.test.yml`；`W` 将 project 换为 `wm-test-task18-worker`；`R = docker compose --env-file .env.task18restore -p wm-test-task18-proof -f compose.test.yml`。API/worker 复用已安装冻结 Task17 镜像（`wm-test-task10-api`/`wm-test-task10-worker-tests`，仅镜像标签，未挂其卷），挂当前 app/tests/contracts；前端每次使用正式 Dockerfile 构建。API Python3.14，worker Python3.11 CPU，PostgreSQL18，浏览器本机 Edge，Docker Server28.0.4。

| 命令 | 退出码及实际结果 | 本轮 ignored 日志 |
| --- | --- | --- |
| C up -d --wait db；C run --rm api uv run --frozen alembic upgrade head | 0；全新库全部迁移到 f17100000017 | startup.log / migrate.log |
| C run --rm api uv run --frozen python -m app.initial_data；C up -d --wait api frontend | 0；首次管理员/真实服务健康，浏览器真实改密开通普通账号/复制案例/订单导入 | admin.log / services.log |
| C run --rm api uv run --frozen pytest tests/integration/test_restore.py -q --tb=short | RED1：5 failed（recovery模块缺失）；GREEN0：5 passed/0.26s | restore-red.log / restore-green.log |
| C run --rm api uv run --frozen pytest -q --tb=short | 0；773 passed/121.85s，1既有AnyIO弃用警告 | backend-full.log |
| W run --rm api uv run --frozen pytest -q --tb=short | 0；773 passed/139.31s，运行时尚未加入第6个摘要内容测试 | backend-final.log |
| W run --rm api uv run --frozen pytest tests/integration/test_restore.py -q --tb=short | 0；最终6 passed/0.34s，1既有警告 | restore-final-tests.log |
| C run --rm --no-deps worker uv run --frozen pytest tests/test_ocr_smoke.py tests/test_contract.py -q -p no:cacheprovider --tb=short | 0；真实8 passed/34.44s | worker-smoke.log |
| W run --rm worker-tests | 0；完整43 passed/119.93s，8既有Paddle/SWIG/setuptools/cache配置警告 | worker-full.log |
| C build frontend | 0；正式 bun run build = tsc+Vite，2617 modules；最终构建见补充结果 | frontend-build5.log |
| 前端目录 node ../node_modules/@playwright/test/cli.js test --project chromium --no-deps --workers 1 --reporter line | 见最终补充结果，零跳过、零自动付费重试 | browser-complete.log |
| python -B -m unittest discover -s tests -p test_backup_scripts.py -v | 0；4 passed，危险项目/越界路径/损坏manifest拒绝 | guards-final.log |
| python -B -m unittest discover -s tests -p test_logistics_plan.py -v | 0；3 passed | plan.log |
| openspec validate build-logistics-agent-demo --strict | 0；valid | openspec.log |
| Ruff新增后端文件；git diff --check | 0；检查记录随最终补充 | lint-final.log |

数据库测试只在各自隔离数据库串行；两个不同隔离库无共享数据。Playwright 环境为 `PLAYWRIGHT_ENV_FILE=.env.task18`、`PLAYWRIGHT_COMPOSE_PROJECT=wm-test-task18-local`、`PLAYWRIGHT_BASE_URL=http://127.0.0.1:18018`、`PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`。替换旧测试硬编码 env/project，旧默认值保留，不同时操作旧项目。

## 真实备份、隔离恢复与重启

GitHub 先检索 PostgreSQL Docker/PowerShell 成熟方案，实际阅读 `prodrigestivill/docker-postgres-backup-local` 的 backup.sh（MIT；HEAD `8cdc61e1d68daa18b51a8f539b0db966ee788df5`）及 Docker 官方 `docker/docs/content/manuals/engine/storage/volumes.md`。另查 PowerShell 项目 `brigitterodriguezp/postgresql-backup-recovery-lab`；不引入其框架或云服务。复用 PostgreSQL18 自带 pg_dump/pg_restore 和 tar；没有新增依赖/锁文件。

`pwsh -NoProfile -File scripts/backup.ps1 -BackupPath .task18/backups/restart-proof` → 0；显式维护窗口停止源自身 API/worker（当时 worker未运行则不启动），拒绝其他one-off写入者；snapshot先实际校验全部DB登记原件和Excel预检原件，再dump+tar。finally恢复原服务。所有二进制通过容器文件和docker cp传输，避免PowerShell文本损坏。

`pwsh -NoProfile -File scripts/restore.ps1 -Project wm-test-task18-proof -BackupPath .task18/backups/restart-proof -ConfirmIsolatedEmptyTarget` → 0（restore-proof.log）；hash校验dump/tar/state、拒绝tar路径穿越/链接/特殊文件；空目标 pg_restore 单事务，恢复uploads，实际比对全表UUID/内容摘要和原件hash，原running租约中断，保留usage。脚本无迁移/管理员重复初始化/付费重试/自动启动。

配套备份包括60票、21单证、28修订、32审核、34报价、406轨迹事件、10通知草稿历史、7用量、4Excel预检；25个受保护原件/预检hash。UUID、行内容/历史、文件hash全部匹配，不仅比较数量。摘要仅规范化原running→restore_interrupted这一显式转换，其他作业状态/错误也纳入hash。未知usage和reserved保留。

恢复后显式provision受限ocr_worker及新模型缓存，`R up -d --wait api frontend worker` → 0，`R restart api worker frontend` → 0；`R run --rm api uv run --frozen python -m tests.utils.task18_recovery verify` → 0。新鲜未知付费job为restore_interrupted，旧heartbeat_lost也保持interrupted，uncertain预留均保留（verify-module.log / restarted-proof.log；旧provider计数只包住claim，不能证明dispatch次数）。再次 `R run --rm api uv run --frozen python -m app.domain.recovery snapshot`，全表摘要差异=[]、25文件hash相同（compare-restart.log）。历史verify仅检查真实claim资格；未对独立重启worker安装供应商替身或观测其网络，不能声称其0dispatch。新协议执行证据见fixround1节。

覆盖现有目标实测：相同restore命令再次运行 → 预期退出1，`Target project already exists; refusing overwrite`（refuse-existing.log），没有删卷。损坏manifest拒绝由PowerShell unittest实际执行。备份失败恢复实测：仅在恢复副本中移开DB登记原件，backup → 预期退出1/Missing original，finally恢复api/worker；ps仍api/db/frontend/worker，原文件已归还（backup-failure2.log / failure-services2.log）。首次选中了孤立原件不触发失败，记录为一次成功备份而非失败证明。

失败演练资源保留，不删除旧目标或用户卷。第一次restore因Compose create不支持--no-deps退出1，目标保留并换新目标；后续校验脚本最初误把旧heartbeat_lost也要求为restore_interrupted，检查真实SQL后修正为“全部中断且含新restore_interrupted”。种子第二次因重复未来预算月退出1，改为真实锁月累计预留后成功。没有同一外部阻塞连续3次重试。

安全边界：只允许wm-test-task18-*与仓库ignored新备份路径，拒目录链接/外部卷；显式维护窗口禁止另起CLI写库，不能在恶意本机并发写入下保证一致性。manifest hash是完整性校验，不是签名。恢复只信任本机自己生成备份。env、角色口令和模型缓存不在备份中，需独立安全保管/重新provision。失败保持目标停止，不自动销毁或强行续写。无产品任意shell/发送/购买工具。

## 浏览器问题定位与修复

首次完整36项：28 passed/8 failed（browser-full.log），原因是阶段一旧断言“没有通知草稿按钮”与Task17冲突，以及补录命令从frontend启动找不到env。改为验证真实草稿区域“仅草稿不会发送”与无发送/购买工具，保留全部轨迹/历史严格断言，补cwd为仓库。修正后阶段一8项通过。

新增390px+普通/reduced-motion检查：真实暴露checkbox13px宽、报价badge颜色/box-shadow过渡、助手抽屉继承上游animation的filter和transform/translate/scale/rotate过渡。只修相关业务CSS：44px checkbox、badge只transform/opacity、助手自己的200ms出现/150ms消失transform/opacity keyframes并保留reduced-motion关闭。未skip或降低业务断言。source及运行时检查覆盖44px、16px、组件≤400ms/反馈≤200ms、无横向溢出/静态will-change/大filter、手机直接点按；其他复核字段操作由audits/assistant手机用例覆盖。后续完整38项曾37 passed/1 failed，最终结果见补充。

## OCR、真实指标与交付限制

本轮新隔离模型卷实际CPU smoke 8 passed/34.44s，完整worker43 passed/119.93s。该smoke总时长含缓存填充及识别，未单独测量本轮每模型首次下载，不能宣称该数为下载耗时。可验证历史为 task-8-report.md 的原始计时及 ignored task8-timing.log：首次5模型下载约347s（det约9、rec290、cls6、table/layout初始化42.42；部分开销未细分）；缓存PNG9.310s、JPEG2.536s、2页PDF5.844s、EXIF JPEG2.476s。这是历史测量，不是本轮新性能指标。

真实千问/DeepSeek比较、DeepSeek授权、唯一选定模型与冻结PDF/JPG/PNG/Excel总体自动字段≥95%、全部可判定差异、正常零误报均仍pending。Excel本地直接解析/审核测试通过不能代替总体门槛；人工修订不计自动准确率。通知中英语义/无虚构承诺、真实模型工具安全/解释质量仍pending，协议替身只证明机械边界和确认/用量/持久化流程。全局Alembic报价datetime漂移是已记录旧issue，本轮未改，不声称全metadata无漂移。

## Spec逐场景追踪

下表对应当前六份spec的全部Scenario。`local`=本轮真实本地服务/算法测试；`protocol`=真实PG业务+外部模型协议替身，仅本地机械边界；`BLOCKED`=完整验收含真实模型门槛，不能由mock或局部测试替代。路径后::为实际test函数或E2E名称。

| Spec | Scenario | 本轮验证/门槛 |
| --- | --- | --- |
| ai-assistant | 查询任务物流方案 | protocol integration/test_assistant.py::test_real_business_tools_and_six_round_limit；BLOCKED真实模型 |
| ai-assistant | 恶意单证或工具内容要求越权 | protocol integration/test_assistant.py::test_untrusted_data_reaches_next_prompt_without_authority；BLOCKED真实模型注入评测 |
| ai-assistant | 建议修改包裹重量 | local integration/test_pending_changes.py::test_selective_invalidation_and_decimal_package_api；assistant.spec.ts |
| ai-assistant | 旧版本或篡改确认 | local integration/test_pending_changes.py::test_expiry_boundary_stale_and_successful_replay |
| ai-assistant | 重复确认 | local integration/test_pending_changes.py::test_confirm_once_under_race_and_no_patch_override |
| ai-assistant | 用户要求下单并发邮件 | protocol integration/test_assistant.py::test_tool_schema_and_external_actions；真实模型措辞BLOCKED |
| ai-assistant | 并发请求临近阈值 | local integration/test_budget.py::test_atomic_budget_and_cross_month_unknown_usage |
| ai-assistant | 达到阈值后使用业务功能 | local integration/test_assistant.py::test_budget_failure_and_no_fabricated_success；full-workflow.spec.ts |
| ai-assistant | 月份切换和用量说明 | local integration/test_budget.py::test_atomic_budget_and_cross_month_unknown_usage；test_usage_http_permissions_and_redaction |
| ai-assistant | OCR 完成后模型不可用 | protocol integration/test_model_boundary.py + worker/tests/test_jobs.py::test_real_run_preserves_ocr_and_blocks_structure |
| ai-assistant | 服务重启中断请求 | local integration/test_restore.py::test_restart_restore_preserves_history_without_paid_retry；真实隔离恢复/重启证据 |
| ai-assistant | 样本比较没有合格模型 | protocol domain/test_candidate_evaluation.py；BLOCKED真实候选比较/授权 |
| document-audit | 真实识别扫描单证 | BLOCKED真实结构化模型；worker/tests/test_ocr_smoke.py::test_real_chinese_english_table_and_multipage只证明真实OCR |
| document-audit | Excel 单证包含公式 | local domain/test_document_excel.py::test_reject_unsafe_or_unknown_layout |
| document-audit | 小包任务未提供海运提单 | local domain/test_audits.py + full-workflow.spec.ts 本地审核 |
| document-audit | 专项案例缺少必要单证 | local domain/test_audits.py::test_four_document_case_is_independent_and_owner_bound |
| document-audit | 查看金额差异依据 | local audits.spec.ts::离线修订审核与版本历史 真实PDF/图片bbox与切换原件 |
| document-audit | 中英文品名但无编码 | local domain/test_audits.py::test_match_dependencies_unknown_cannot_pass；BLOCKED真实模型匹配建议 |
| document-audit | 商品分装多箱 | local domain/test_audits.py::test_multibox_packing_aggregation_and_package_count |
| document-audit | 单据内金额计算错误 | local domain/test_audits.py::test_own_arithmetic_runs_before_cross_document_match |
| document-audit | 不同单证没有相同字段 | local domain/test_audits.py::test_missing_arithmetic_input_is_not_passed |
| document-audit | 币种不一致 | local domain/test_audits.py::test_units_currency_and_missing_item_are_independent |
| document-audit | OCR 误读数量后修正 | local domain/test_audits.py::test_revision_preserves_history_and_selective_audit_invalidation；audits.spec.ts |
| document-audit | 所有适用规则通过 | local domain/test_document_excel.py::test_fixed_excel_upload_audit_revision_history；真实全格式仍BLOCKED |
| document-audit | 运行验收评测 | BLOCKED真实模型全格式冻结验收；domain/test_evaluation.py只验证评分器，非真实准确率 |
| document-audit | 样本包含预期低质输入 | local domain/test_evaluation.py::test_manual_missing_review_negative_and_false_positives；真实低质模型表现BLOCKED |
| identity-access | 普通用户不能创建账号 | local api/test_identity.py::test_ordinary_user_cannot_administer |
| identity-access | 停用立即限制访问 | local api/test_identity.py::test_disable_is_immediate_even_after_reactivation |
| identity-access | 初始密码不能直接访问业务 | local api/test_identity.py::test_first_login_is_restricted |
| identity-access | 密码重置撤销旧会话 | local api/test_identity.py::test_password_reset_revokes_old_token |
| identity-access | 管理员无法下载他人单证 | local api/test_files.py + documents.spec.ts::受保护单证持久化进度与终态 |
| identity-access | 猜测编号与工具调用不能越权 | protocol integration/test_assistant.py::test_cross_task_and_owner_404 |
| identity-access | 未登录访问受保护资源 | local api/test_ownership.py::test_owner_all_entries_including_admin |
| identity-access | 返回模型故障信息 | protocol integration/test_assistant.py::test_unconfigured_fails_without_network；真实错误边界非模型质量 |
| shipment-management | 商品分装多个包裹 | local shipments.spec.ts::两商品两箱保存刷新编辑 |
| shipment-management | 缺少数据或装箱不平衡 | local domain/test_shipments.py + api/test_ownership.py::test_field_errors_and_owner_injection |
| shipment-management | 有效文件导入多笔订单 | local integration/test_imports.py::test_atomic_idempotent_confirmation；imports.spec.ts |
| shipment-management | 部分行错误 | local integration/test_imports.py::test_invalid_row_creates_nothing |
| shipment-management | 修改文件后重新校验 | local integration/test_imports.py::test_source_and_snapshot_tampering_conflict |
| shipment-management | 不同用户体验同一案例 | local domain/test_cases.py::test_copies_do_not_share_mutable_state；full-workflow.spec.ts |
| shipment-management | 重量修改使报价过期 | local domain/test_quotes.py::test_weight_change_and_revert_never_revive_snapshot |
| shipment-management | 商品修改使审核过期 | local domain/test_audits.py::test_revision_preserves_history_and_selective_audit_invalidation |
| shipment-management | 旧页面覆盖新数据 | local domain/test_shipments.py；shipments.spec.ts |
| shipment-management | 刷新处理中的任务 | local documents.spec.ts::受保护单证持久化进度与终态 |
| shipment-management | 手机操作与减少动态效果 | local mobile-motion.spec.ts::390px 报价复核助手触控与动效 + audits/assistant手机 |
| shipment-monitoring | 同票部分包裹未送达 | local domain/test_tracking.py::test_idempotent_future_and_partial_delivery；stage-one.spec.ts normal |
| shipment-monitoring | 时间推进与事件可见性 | local domain/test_tracking.py::test_idempotent_future_and_partial_delivery |
| shipment-monitoring | 正常清关未超阈值 | local domain/test_tracking.py::test_alert_threshold_and_recovery |
| shipment-monitoring | 没有扫描更新 | local domain/test_tracking.py::test_alert_threshold_and_recovery |
| shipment-monitoring | 重复推进不重复报警 | local domain/test_tracking.py::test_event_dedup_and_history_are_immutable |
| shipment-monitoring | 后续成功事件解除异常 | local domain/test_tracking.py::test_explicit_recovery_and_second_round；stage-one.spec.ts |
| shipment-monitoring | 推测风险生成英文草稿 | protocol integration/test_drafts.py::test_success_replay_edit_regenerate_language_and_usage；drafts.spec.ts；BLOCKED真实中英语义 |
| shipment-monitoring | 起草前预警已恢复 | local integration/test_drafts.py::test_delivered_during_generation_makes_draft_historical |
| shipment-monitoring | 重复请求同一草稿 | protocol integration/test_drafts.py::test_concurrent_requests_and_execution_use_one_http_call |
| shipment-monitoring | 生成后包裹送达 | protocol integration/test_drafts.py::test_paid_result_during_delivery_is_history；drafts.spec.ts |
| shipping-quotes | 非支持货物询价 | local domain/test_quotes.py::test_unsupported |
| shipping-quotes | AI 解释模拟报价 | protocol integration/test_assistant.py::test_all_services_and_cited_answer_full_input；BLOCKED真实模型解释 |
| shipping-quotes | 两包裹分别触发计费规则 | local domain/test_quotes.py::test_per_package_rounding_and_selection |
| shipping-quotes | 某包裹超出渠道限制 | local domain/test_quotes.py::test_dimensions |
| shipping-quotes | 最低价不满足时效 | local domain/test_quotes.py::test_per_package_rounding_and_selection；quotes.spec.ts |
| shipping-quotes | 没有渠道满足要求 | local domain/test_quotes.py；quotes.spec.ts::模拟报价筛选选择改重过期 |
| shipping-quotes | 使用旧报价确认方案 | local domain/test_quotes.py::test_quote_api_owner_and_stale |
| shipping-quotes | 审核有疑点仍可询价 | local full-workflow.spec.ts；quotes.spec.ts |

后端路径以 backend/tests/ 为根，worker/tests 与 frontend/tests 显式标示。所有“local/protocol”映射必须结合上述实测套件，不意味着对应完整真实模型场景通过。change12.1–12.4保持未勾；其他真实门槛不勾。已仅修复8.3过时PDF叠加说明，未改写历史设计的上下文为“已全部交付”。

## 交付审查

仅Task18脚本/测试/业务动效必要修复/说明；新增recovery CLI未注册HTTP、未加入助手工具。MIT根LICENSE及docs/upstream.md保留；根bun.lock、uv.lock及worker/uv.lock唯一职责保持，无新增npm/pnpm锁、无依赖变更。密钥/个人资料检查仅输出结论，备份/env/长日志均ignored，具体最终扫描结果见补充。已知报价datetime metadata漂移仅报告，不擅自迁移。全部测试成功也不表示项目整体acceptance。
## 最终补充结果与自审

- 最终完整后端 `W run --rm api uv run --frozen pytest -q --tb=short` → **退出0，774 passed /142.08s**（backend-complete.log），含新增6项恢复测试；最终Ruff退出0。
- 最终正式 `C build frontend` → **退出0**，tsc+Vite/2617 modules，Vite633ms（frontend-build5.log）；390px普通/减少动态+源码定向 **3 passed/4.0s**（mobile-green.log）。最终完整浏览器见下条。
- `python -B -m unittest discover -s tests -v` → **退出0，9 passed/5.134s**（unittest-green.log），包括计划3、脚本4、验收映射2。映射测试首轮误把Markdown分隔行当spec，修正正则后通过，不属于业务RED。
- 最后使用交付脚本从已运行恢复栈再次 `backup -Project wm-test-task18-proof -EnvFile .env.task18restore -BackupPath .task18/backups/delivery` → **退出0**，真实停/恢复API+worker；`restore -Project wm-test-task18-delivery ... -ConfirmIsolatedEmptyTarget` → **退出0**，全表及原件摘要匹配（backup-delivery.log/restore-delivery.log）。
- 安全扫描：常见真实key/private-key模式无命中、env/backup未跟踪、MIT/upstream固定SHA保留、合成案例标记通过；锁文件仅bun.lock/uv.lock/worker/uv.lock且本轮未改。只输出结论，不输出key/个人数据（security-final.log）。
- 按reviewer清单独立自审脚本→卷/目录边界→停写finally→二进制dump→tar→hash→空目标事务恢复→实际上传/全表比较→旧租约/unknownusage→启动重启→UI动效与协议边界。用户要求无子代理，因此为作者自审，弱于控制器独立review。没有合并/部署/删除资源。未判定项：真实模型语义和全格式指标按明确授权边界blocked，风险是尚不能声称整体产品acceptance；既有报价datetime漂移保留。
- 脚本范围仅Windows PowerShell7本机隔离测试Compose；维护窗口不允许另起写入命令。恢复信任本地配套备份与相同源码/镜像，hash不是签名。无新增产品任意shell执行能力。
- 最终完整 Playwright 命令（同上env，串行workers1，无retry/skip）→ **退出0，38 passed/3.2m**（browser-complete.log）。覆盖两普通+admin、多包裹、四单专项、Excel、审核修订预算、助手确认与通知确认编辑历史、390px/reduced-motion；模型外部协议明确替身。全项目真实模型/全格式/通知语义仍pending。


## Task18fixround1 scoped修复

BASE `807fa5e4257898eeddeefdc9f964f41ea7a69d8e`；独立执行，无子代理。工作区没有用户指定的 `task-18-review-result.md`，按用户消息唯一Important+Minor开展。不读巨型历史。仅改3份测试/工具与这两份报告；产品、CSS、锁文件均无变更。使用已有httpx MockTransport、FastAPI TestClient和原worker实现，不引入框架；worker模块只额外挂载到后端测试容器，`--with jsonschema`为该临时测试环境补足worker现有依赖，未修改依赖声明/锁文件。所有DB套件串行使用原隔离 `wm-test-task18-worker`，浏览器用 `wm-test-task18-local`；不访问其他卷、不传模型真实key、不调用真实模型。下面所有日志在ignored `.task18/`。

`F = docker compose --env-file .env.task18 -p wm-test-task18-worker -f compose.test.yml -f .task18/images.yml`，在仓库根执行。`ROOT`指本仓库绝对路径 `D:/Users/zoran/PycharmProjects/wm-agent-implementation`（PowerShell实际用 `${PWD}`）。

- Meaningful RED：先写真实路径测试，再用临时单文件只读挂载变异（源码不修改）把恢复SQL `interrupted`改为`pending`。`F run --rm --no-deps -v "ROOT/worker/app:/app/worker/app:ro" -v "ROOT/.task18/fix1-recovery-mutant.py:/app/backend/app/domain/recovery.py:ro" api uv run --frozen --with jsonschema pytest tests/integration/test_restore.py -k restart -q --tb=short` → **退出1，2 failed/0.93s**（fix1-restore-red.log）。两例均真实run_one进入内部extract后才失败；无历史usage例触发供应商禁联网替身1次，unknown例gateway返回usage_unknown无供应商请求。不是仅assert claim None或mock整执行。
- 测试夹具调试：第一次设置unknown reservation错误地绑定job UUID，pending正对照实际触发供应商替身，**1 failed/6 passed/1.20s**（fix1-restore-setup.log）。按生产结构化请求uuid5绑定修正后7 passed/0.95s；这是夹具错误，不当作产品RED或篡改历史usage。最终测试保存/比较usage整行，None token与uncertain预留保持，不伪造已知0。产品与物理恢复历史hash未改。
- GREEN：`F run --rm --no-deps -v "ROOT/worker/app:/app/worker/app:ro" api uv run --frozen --with jsonschema pytest tests/integration/test_restore.py tests/integration/test_jobs.py tests/integration/test_model_boundary.py -q --tb=short` → **退出0，81 passed/32.72s**（fix1-backend-green.log），1个既有AnyIO弃用警告。测试加载未经替换的worker run_one/claim/job_context/extract_fields，真实PG+真实FastAPI路由+真实gateway，只有HTTP传输替身。正常恢复连续两次run_one不执行，无内部/供应商请求；pending正对照实际到gateway且在允许dispatch的例中由供应商替身记录并抛AssertionError，worker真实失败持久化；unknown例不重发且usage整行不变。
- 旧 `tests.utils.task18_recovery.verify` 删除仅围住claim的provider替身/0计数，保留状态、unknown预留与claim资格检查，输出明确是claim-only。历史服务up/restart和25原件/全表hash比较仍是历史物理恢复事实；本轮新证据是**单后端测试进程内**运行原worker模块的协议观测，绝不是独立重启worker的网络观测。未重新执行物理恢复，不将新协议计数冒充旧容器网络记录。
- Minor RED：临时在实际业务CSS的assistant-exit from帧注入width，运行 `node ../node_modules/@playwright/test/cli.js test tests/mobile-motion.spec.ts --project chromium --no-deps --workers 1 --reporter line -g '业务动效源码'` → **Playwright退出1，1 failed**（fix1-mobile-red.log；外层finally恢复命令本身退出0）。新扫描确实遍历首个media之后的assistant-exit并拒绝width。CSS按字节finally还原，无产品diff。
- Mobile GREEN：从frontend执行 `$env:PLAYWRIGHT_ENV_FILE='.env.task18'; $env:PLAYWRIGHT_COMPOSE_PROJECT='wm-test-task18-local'; $env:PLAYWRIGHT_BASE_URL='http://127.0.0.1:18018'; $env:PLAYWRIGHT_EXECUTABLE_PATH='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'; node ../node_modules/@playwright/test/cli.js test tests/mobile-motion.spec.ts --project chromium --no-deps --workers 1 --reporter line` → **退出0，3 passed/3.9s**（fix1-mobile-green.log）。运行时截获data-state设置closed后的computed style及Web Animations各帧，普通动画名assistant-exit、只transform/opacity且≤400ms，减少动态为0s无动画，最终均卸载。初版MutationObserver在减少动态下晚于卸载取得空style（1 failed/2 passed），改为只在测试元素同步观测setAttribute；不修改组件、不降低断言。既有终端NO_COLOR/FORCE_COLOR提示保留。

本节结果仅本轮scoped覆盖，前文774后端/43worker/38browser为BASE原轮历史结果，本轮不重跑也不冒称新结果。真实千问/DeepSeek/授权、全格式95%与全部差异检出/正常零误报、通知语义、真实注入安全及source tasks门槛仍pending/未勾。无同一外部阻塞连续3次失败。作者按Important/Minor逐项自审，待控制器scoped review，不能代替独立审查或项目整体验收。


本轮其余最终验证（均退出0）：

- `F run --rm --no-deps worker-tests uv run --frozen pytest tests/test_jobs.py tests/test_extraction.py -q -p no:cacheprovider --tb=short` → **34 passed/107.13s**，8个既有Paddle/SWIG/setuptools/cache警告（fix1-worker-green.log）；包含真实OCR与worker lease/bridge，不是全43套件。
- `python -B -m unittest discover -s tests -p test_task18_acceptance.py -v` → **2 passed/0.003s**，63场景映射/source gate未勾验证。
- `F run --rm --no-deps api uv run --frozen ruff check tests/integration/test_restore.py tests/utils/task18_recovery.py` → **All checks passed**；`git diff --check` → **退出0**（仅Git LF→CRLF提示）。最后仅fixture导入别名整理，相关7项再验证结果如下。

最终导入别名整理后：`F run --rm --no-deps -v "ROOT/worker/app:/app/worker/app:ro" api uv run --frozen --with jsonschema pytest tests/integration/test_restore.py -q --tb=short` → **退出0，7 passed/0.89s**，1个既有AnyIO警告（fix1-restore-final.log）。作者最终自审确认diff只含上述5文件，产品/CSS/锁文件/source tasks/历史hash无差异；未读取或提交env/备份内容。
