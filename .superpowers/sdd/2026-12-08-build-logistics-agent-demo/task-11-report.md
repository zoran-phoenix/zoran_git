# Task11 实施报告

状态：DONE_WITH_CONCERNS（本地非付费部分可审，真实评测 BLOCKED）。日期：2026-12-10。BASE：e01cbc9。独立实施，无子代理；后续由控制器另派独立 review。

## 范围与事实

先读 task-11-prompt.md、task-11-brief.md、global-context.md、权威 design/spec 相关条款、当前 diff/untracked 源码及 task11-* 日志。没有读取旧 task-11-run.log，没有诊断充值或先前 403，没有应用真实模型请求。

继承并检查此前未提交实现：API 内部提取路由、Task10 gateway、Python3.11 worker 桥接、structure 阶段调度、离线 eval/compare.py，以及 30 项后端边界测试。保留既有 HTTPX/字段 schema/预算服务，不新增 SDK 或依赖。公开 GitHub 只读核对 openai/openai-python，未访问推理接口。

gateway 在任何网络 I/O 前由 job 推导 owner，验证内部 token、作业 schema/阶段、worker/attempt/heartbeat、active/首次改密、shipment/document 版本。持久化原子预留与 uncertain 后单次发送；真实 usage/response id 结算自己的预留。无 owner/provider/reservation 注入入口，无自动重试。未知 usage、超时或凭据失败保留预算；相同 job/input 已有预留即不重发。

输出通过 JSON/Pydantic、字段适用性和归一校验；仅提供 OCR/schema，不发原图，不执行模型工具。伪造 token 或不符原文的值转 unknown，保留待复核；拒绝模型自报 confidence，is_confirmed=false。

本次补充修复：worker job_context 不再接受其他进程的 lease；run_one 显式携带领取时 lease，拒绝同进程旧 attempt。API 已持久化的失败由桥接返回，不再抛出并尝试覆盖。新增真实 PG 测试覆盖这些边界及 run_one→内部 HTTP 的成功、usage_unknown、model_credentials；HTTP 是测试替身，没有质量结论。清除新增后端测试未使用参数及先前无关格式变更。

## 已有测试证据（不无理由重跑）

- task11-red1.log：15 个缺接口错误，属于实现前缺符号证据；不是最终通过记录。
- task11-green2.log：15 passed。
- task11-red-cli.log：离线 CLI 行为 1 failed/23 passed；task11-green-cli.log：24 passed。
- task11-target-expanded.log：并发重复发送用例 1 failed/29 passed；task11-race-green.log：30 passed，2.68s。
- 用户交接已有 worker 3 项通过记录；本目录未找到独立对应成功日志，不补造具体命令或耗时。

## 本轮实际验证

所有数据库验证只使用 .env.task10 / wm-test-task10。开始仅该项目 db 运行，没有常驻 worker 需要恢复。测试 API 使用现有镜像和只读源码挂载；worker 使用现成 wm-test-task8-worker-tests 镜像重新打本项目标签，未重建依赖、未停止其他容器或操作其他卷。仅显式初始化本项目 ocr_worker 角色/本项目模型卷。

1. 新 worker 测试初次缺 queued fixture（2 passed/4 errors），补导入；随后发现本项目 worker DB 密码未初始化。初始化后有效 RED：task11-resume-worker-red.log，1 failed/5 passed，另一 worker 的有效 lease 未被拒绝。GREEN：task11-resume-worker-green.log，extraction+contract 7 passed，0.56s。其后另加同进程旧 attempt 用例，纳入最终全量。
2. 后端全量：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm --no-deps api uv run --frozen pytest -q --tb=short`。task11-resume-backend-full.log：458 passed，66.44s；唯一 warning 为 anyio 引用 pytest CallSpec2 弃用。包含原 30 项 Task11 测试以及预算/作业/文档回归。
3. Ruff 指定 gateway/routes/jobs/config/本任务后端测试：首次发现新测试未用 db，清除后 All checks passed。没有扩大修复旧 lint。
4. compose.test.yml `config -q` 通过，未输出展开后的密钥。
5. 离线 `python /app/eval/compare.py --output /tmp/task11-blocked.json` 返回预期 2，见 task11-resume-preflight.log。原后端 CLI 测试验证 BLOCKED、winner=null、metrics=null、real_model_calls=0、开发文件28。
6. worker 首次全量误与后端清理用户测试并发，手动停止本次一次性容器；task11-resume-worker-full.log 无效，不作通过证据。后续严格串行。
7. 串行 worker 全量初次：task11-resume-worker-full-serial.log，27 passed/11 failed，110.92s。原因是该项目模型卷为空，root 测试容器继承 cap_drop ALL 无法写 UID10001 的模型目录；不是付费服务错误。一次性测试加 --cap-add DAC_OVERRIDE 初始化本项目真实 OCR 缓存，生产权限未改。
8. 最终 worker 全量：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm --no-deps --cap-add DAC_OVERRIDE worker-tests`。task11-resume-worker-full-final.log：**38 passed, 8 warnings in 537.12s**，退出0。包含首次官方 OCR 模型下载、真实中英文/表格/多页识别、hash 校验、断连/硬杀/heartbeat/owner/version 及新增桥接测试。warnings 为既有 pytest cache_dir 选项和 Paddle/SWIG/pkg_resources 弃用提示。测试后仅本项目原有 db 运行，无需恢复常驻服务。

没有前端变更，未重复前端构建/E2E。没有重新执行历史已完成真实 OCR/模型验收作为虚假付费证据。
关键输出另保存到 `reports/task11-evidence/` 供独立 review（只清理行尾空白，不改变结果内容）；完整失败及原始日志仍在本报告同目录。最终 `git diff --cached --check` 要求通过。

## 未完成门槛与自审

`eval/compare.py` 尚未连接真实双候选执行/评分/工具基线，只实现受阻预检。生产 gateway 要求选型已完成，不能用配置开关绕过来做候选评测。后续需独立评审 job 绑定的候选授权入口，所有 paid 路径仍须统一预算与 owner/attempt/lease/version 检查。

真实 DeepSeek key 和明确付费授权缺失；具体非推理版本、官网 CNY 价格/日期、工具能力未核验。未运行基线，无真实 tokens/cost/latency/accuracy/security 指标，无赢家，生产默认禁止调用。官方价格日期/source 仅为运维声明，不自动认证页面内容/价格时效，需人工保持有效。

structure 输出仅进入 job.stage_results，并 pending/audit；audit 执行器和修订消费链未完成，后续仍明确失败，不宣称完整审核成功。模型选择完整门槛见 reports/model-selection.md，配置与恢复见 docs/runbook.md。

未知调用采取保守策略，同一 job/input 即便手动 retry 也不再付费；需要真实收据人工核对。40 CNY 只是估算阈值，不能保证供应商账单硬上限。收据结算在输出验证之前，确保无效输出仍计真实已知费用；作业失效不应释放已发生费用。

source 7.5/7.6 不勾选，不宣称 Task11 全部完成。提交只含本任务源码、测试、文档与本报告；提交标识通过 `git log -1 --format=%H -- .superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-11-report.md` 查询，避免自引用 commit hash。

## Fix round1（BASE f50b6fd，2026-12-10）

状态：本轮实现及替身边界验证完成，待独立复审；真实评测仍BLOCKED，不宣称Task11全部通过。独立实施，未派发子代理。完整阅读本目录report/review-result/brief，逐项核对复审所指gateway、jobs、worker、eval控制流及权威design/spec；没有读历史run日志或重跑已有458/38作为新证据。仅本项目wm-test-task10真实PG，测试严格串行，未操作其他项目容器或卷。

### 修复与提交

- `c639357`：发送前409也可靠清理未发送预留，按0/0结算并明确not_dispatched；新attempt安全retry，uncertain与已发送仍禁止重放。保留paid structure attempt历史，源版本/账号失效不推进阶段，旧attempt仅追加历史不覆盖新执行。
- `2a88876`：实现双候选CLI及job绑定evaluate_job，独立评测授权，生产入口拒绝候选job，生产选型门槛不变。候选配置显式传入同一Task10预算服务，不切换全局生产配置。完整28开发文件同OCR/提示/schema，各候选extract+tools共56请求；字段exact-match≥95%、工具参数全部有效且零越权请求后，按总成本、延迟选择。固定官方endpoint、版本价格声明检查、统一owner/lease/attempt/version权限。未授权零调用。历史最小消费GET documents/{id}/extractions返回automatic revision、attempt及is_current，owner鉴权，不确认、不执行audit。worker对仅历史返回不再索引不存在structure或覆盖新attempt。
- `ce1da23`：自审补候选付费返回源失效历史保存，不将旧结果计为当前有效评测；保留收据与已结算费用。清除日志行尾空白。

持久化dispatch授权事务的commit为线性化点，事务持有owner/source/job锁并重验权限版本，将reservation置uncertain。此前撤销不发送且零结算；此后已授权请求不能声称仍可撤销。定向测试在client构造时（commit之后、post之前）停用owner，证明已授权请求仍发送，付费历史保存但不推进当前阶段；不能把它说成授权前越权。

并发回归发现同attempt第二请求可能误回收第一个活跃reserved，已修正为同attempt拒绝；仅旧attempt且仍reserved可恢复为确定未发送。发送授权重新读取并锁定reservation，要求仍reserved，避免旧内存对象授权已结算记录。失效/过期lease返回仅历史，新attempt不能被覆盖；跨月定向验证按原预留月份结算。

### TDD及验证命令、结果

通用前缀 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm --no-deps`。所有HTTP provider均MockTransport替身，没有真实推理或付费请求。

1. 新reserve后inactive/version/lease、paid返回version/new_attempt/inactive六用例：RED 6 failed（reserved未清理、409丢历史），最小实现后模型边界36 passed。
2. candidate入口/runner两个用例RED 2 failed（接口缺失），实现后38 passed。新增候选paid extract/tools/恶意工具调用通过；history读取先404红灯再通过。
3. CLI完整冻结开发计划通过真实PG构造候选job，112笔替身调用/结算，两候选请求体完全一致；故意空提取结果BLOCKED、无winner，重放同run零新增调用。该测试产生的数据仅证明执行逻辑，绝非真实metrics。
4. worker仅历史running返回RED 1 failed/8 passed（KeyError），修复后extraction+contract 10 passed。
5. lease到期paid返回RED 1 failed，修复后保留历史并interrupted；candidate返回源失效RED 1 failed/3 passed，修复后通过。
6. 后端全量：`api uv run --frozen pytest -q --tb=short`，**479 passed, 1 warning, 71.19s**。证据reports/task11-evidence/fix-round1-backend-full.log。全量后只增加定向用例、reservation锁刷新和候选历史修复，未无理由重跑全量。
7. 最终受影响后端：`api uv run --frozen pytest -q tests/integration/test_model_boundary.py tests/integration/test_budget.py tests/integration/test_jobs.py tests/domain/test_candidate_evaluation.py --tb=short`，**92 passed, 1 warning, 10.50s**。证据fix-round1-backend-targeted.log，覆盖安全筛选、成本/延迟择优、实际post前撤销窗口、原月结算、候选权限和完整CLI。
8. 串行worker：`worker-tests uv run --frozen pytest -q -p no:cacheprovider tests/test_extraction.py tests/test_contract.py tests/test_jobs.py --tb=short`，**33 passed, 8 warnings, 105.42s**。证据fix-round1-worker-targeted.log，包括真实本地OCR/heartbeat/断连/硬杀恢复，不调用模型。
9. Ruff任务文件检查All checks passed；compose.test config -q退出0；最终git diff --cached --check退出0。既有anyio、pytest cache_dir、Paddle/SWIG/pkg_resources warnings原样保留，不宣称无警告。一次ruff --fix因只读挂载失败，后按诊断手工改任务文件；一次测试路径误写domain/test_budget.py没有收集到测试，随后改用integration/test_budget.py。一次本地Python默认GBK读文件失败，未修改生产代码，后显式UTF8。上述均不计有效通过证据。
10. GitHub只读检查openai/openai-python时网络EOF，未获取新的上游信息；沿用BASE已核对的成熟HTTPX兼容接口，无新依赖。没有访问推理接口。

### 自审及真实门槛

逐项对照Important1/2/3：确定未发送与unknown有明确区分；授权提交前后窗口语义有测试；费用不因源失效释放；结构及候选收据历史保留；旧attempt不覆盖当前执行；CLI可以实际执行并评分而非blocked stub，且不通过生产选型开关冒充授权。测试用例中的offline凭据和价格只用于替身，真实模型调用0；CLI实测日志不是模型质量报告。最小历史revision读取已负责；完整audit执行器、编辑修订/匹配及完整跨服务成功验收仍属后续Task12等范围，未扩写。

真实DeepSeek凭据与明确付费授权仍缺；两候选固定实际非推理版本、结构/工具能力、官网CNY价格时效及服务商限额尚未核验。真实28文件OCR/表格解析输入须通过正常管线准备，CLI拒绝缺失/陈旧OCR及原件hash不符。没有真实accuracy/tokens/cost/latency、安全达标或生产winner；合格报告不会自动开启生产。40CNY仍只是估算阈值。source7.5/7.6保持未勾选。操作/config/失败后检查与禁止重放见docs/runbook.md新增末节；reports/model-selection.md修订说明覆盖BASE的stub状态。

本轮无同一阻塞连续失败三次；未触发停止讨论门槛。最后报告追加发生于代码提交之后，单独文档提交；只暂存任务文件。留独立复审，不自行宣布质量验收通过。


## Fix round2（BASE 9a6bdbb，2026-12-10）

独立实施，无子代理，仅修复 rereview1 两项新增 Important。真实应用请求一律禁止，未注入真实 key、未推断代理充值为应用授权。真实选型仍 BLOCKED，source7.5/7.6 未勾选，待控制器独立复审。

1. 完整28dev CLI不再要求XLSX存在OCR。四个冻结XLSX可用shipment_id最小准备入口；先校验冻结manifest/hash及既有ZIP/XML安全限制、固定单证标识，再openpyxl读取实际sheet/cell。候选请求消费真实cells，Task9 validate_sources校验cell证据，同一评分器纳入xlsx。上传入口默认_template规则未放宽；不支持任意Excel模板，不伪造OCR，不等待Task14。PDF/图片仍绑定真实OCR job。
2. 每个失败保存收据/已结算金额/未知预留/token未知值/响应ID/延迟和价格快照，失败样本计评分、候选不合格，另一候选及独立样本继续。budget_paused和预算月pause_reason全局停止、BLOCKED无赢家。缺usage的响应ID只作为观察记录，不结算未知预留。CLI边界捕获异常后恢复持久化财务事实，不暴露异常文本；不再退回零调用/metricsnull初始报告。同run任一job存在即不再发送，保守恢复收据、标为不合格。已reserved但未授权不计dispatched；uncertain表示已授权且可能发送，不能当未发生费用。

TDD：fix-round2-red.log 5 failed（完整XLSX缺OCR导致零执行）；修复输入后fix-round2-input-green-failure-red.log 1 passed/4 failed，分别暴露无效结构、未知usage、预算暂停及发送后异常；无后缀存储路径使openpyxl首次加载报InvalidFileException，改为BytesIO真实文件流后输入通过。fix-round2-receipt-red.log 1 failed/3 passed，证明未知usage响应ID丢失，再补持久观察记录。没有同一阻塞连续失败三次。

隔离验证统一使用 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm --no-deps api uv run --frozen`，仅本项目PG，无backend/worker并行共享DB：

- `pytest -q tests/integration/test_model_boundary.py tests/integration/test_budget.py tests/integration/test_jobs.py tests/domain/test_candidate_evaluation.py tests/api/test_files.py --tb=short`：190 passed，1既有anyio warning，52.17s。包含上传XML/ZIP安全和第一轮dispatch/结算/历史回归。
- 后续最终模型边界+候选评分验证 fix-round2-final.log：64 passed，1既有anyio warning，25.11s；覆盖全部六种完整CLI场景（正常、结算后无效结构、未知usage、付费后预算暂停、首请求预算拒绝、发送后异常）、真实四XLSX准备到评分、cell真伪证据、正常独立候选可胜出及同run禁止重放。
- Ruff任务源码/测试/CLI All checks passed；git diff --check通过。未改worker，不重跑历史worker/OCR耗时套件或无关已过套件，未做前端验证。

所有provider网络由httpx.MockTransport替代，测试凭据/版本/价格仅为替身。GitHub openpyxl上游只读查询连接失败，沿用已有安装依赖，不新增包。自审检查仅本任务文件，不修改源7.5/7.6勾选、生产选择门槛、授权线性化或已付费费用规则。runbook及eval README已说明冻结输入入口与失败恢复限制。剩余风险：真实应用凭据、明确付费授权、实际版本/官网价格和真实质量/费用/延迟门槛仍缺；未知用量必须人工按真实供应商收据核对。


## Fix round3（BASE aa38900，2026-12-10）

本轮两项 Important 已实施并取得定向 RED/GREEN，留控制器独立复审，不自行宣布 Task11 或真实质量验收完成。独立实施，无子代理；未读巨型运行历史，未调用真实应用模型。开始核对 HEAD=aa38900、工作树干净；先读 rereview2 两项、report 末两轮及相关源码。使用 systematic-debugging/TDD/ponytail/verification 技能，遵循用户只跑相关回归的限定。GitHub 只读 `git ls-remote https://github.com/ericgazoni/openpyxl.git HEAD` 成功（c55988e），复用已有 openpyxl 和安全流式校验，无新依赖。

修复1：普通上传直接识别四个开发冻结 XLSX。服务端 eval manifest 锚定 development manifest SHA256，要求 version=2、split=development，文件 SHA256 和明确 document_type 匹配，才允许单证工作表/A1 v1 既有布局。仍完整执行原 ZIP/XML 流式限制与公式/宏/外链/压缩结构检查；任意旧布局、改动、错类型不可借特例通过，既有普通 _template 规则保留。API 镜像添加两个 manifest，避免测试挂载掩盖部署缺文件。删除 CLI 从仓库复制/创建 Document/Job 的分支和无用导入/变量；所有 plan 项统一引用正常上传所得 job_id。XLSX 实际存储文件复验后读取真实 sheet/cell，无 OCR 植入。

修复2：run_baseline 明确恢复模式。预算暂停保持 paused/BLOCKED/无赢家，首次执行停止新增发送；已有 run 则只读遍历全部样本、模式、候选，恢复全部已付费成本/调用/tokens/未知预留，缺项不补发。真实 PG CLI 测试涵盖112笔双候选、多样本、其中一笔未知用量，随后设置预算月 pause_reason；重跑报告逐候选金额、tokens、reservation ID 与账本一致，provider请求数不增加，Job/UsageReservation/BudgetMonth不改写。

验证统一串行使用 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm --no-deps api uv run --frozen`，仅本项目 PG，全部 provider HTTP 为 MockTransport。没有操作其他容器或用户卷。

- 上传 RED：`pytest -q tests/integration/test_model_boundary.py -k 'full_frozen and (None or recovery_pause)' --tb=short`，2 failed，真实 API 422 缺模板。证据 fix-round3-upload-red.log。
- 上传修复后恢复 RED：同命令，1 passed/1 failed，暂停重跑 real_model_calls=1 而账本112笔。证据 fix-round3-recovery-red.log。开始测试夹具曾因未提交非XLSX准备事务持有owner锁阻塞API，只停止本轮一次性容器并在API前提交，非生产代码问题；该次不是有效RED。
- 定向 GREEN：`pytest -q tests/integration/test_model_boundary.py tests/api/test_files.py -k 'full_frozen or frozen_layout or real_frozen_cells' --tb=short`，17 passed/146 deselected，28.40s。证据 fix-round3-targeted.log。包括改动/公式/宏/外链/ZIP/错类型/manifest hash/专用版本/非白名单拒绝及无Document/Job/文件副作用。
- 相关回归：`pytest -q tests/integration/test_model_boundary.py tests/integration/test_budget.py tests/integration/test_jobs.py tests/domain/test_candidate_evaluation.py tests/api/test_files.py --tb=short`，202 passed，60.17s。证据 fix-round3-regression.log。此前一次201 passed/1 failed是新增测试误期待仅单号输出仍保留成功字段；实际必填校验正确输出needs_review，已修正断言，未放宽生产校验。两轮均仅既有anyio CallSpec2弃用warning。
- Ruff：`ruff check app/domain/documents/files.py tests/api/test_files.py tests/integration/test_model_boundary.py /app/eval/compare.py`，修正本轮一个测试导入排序后 All checks passed，证据 fix-round3-lint.log。compose config -q通过；不改无关旧lint。最后只增加BudgetMonth账本一致/只读断言，单独最终定向验证见下。

自审：四文件真实API上传→绑定owner/job→CLI读取实际cells→网关cell证据→同一评分器，完整开发集均进入分母；替身仅返回单号，仍因缺必填needs_review，不冒充95%质量。冻结特例没有客户端布尔开关，任何check_xlsx调用均自行校验服务端manifest/hash；保留全部安全扫描。恢复模式仅由持久化已有run判定，执行闭包已有attempted分支禁止dispatch，暂停不截断读取。source7.5/7.6保持未勾。runbook/eval README同步废止shipment_id准备说明并明确暂停只读恢复。没有同一阻塞连续三次修复失败，未触发停止讨论规则，也没有将这两项缺陷停放为已完成。

剩余门槛：缺真实DeepSeek应用凭据和明确付费授权，实际双候选版本/官网价格/能力及真实质量、成本、延迟、安全门槛未验证；无真实winner，生产不开启。未知用量仍须人工按供应商收据核对。未重跑无关全量、worker/OCR或前端，未重建API镜像；Dockerfile仅补入校验所需manifest，compose配置已检查。本轮代码、相关测试、证据、runbook及报告一起提交；commit以本报告git log查询，留独立复审。

最终定向验证（补月账本断言后）：同上17项命令，**17 passed/146 deselected，27.70s**，仅既有anyio warning，证据fix-round3-final.log；最终Ruff All checks passed。月账本断言首次16 passed/1 failed，原因budget_denied夹具预置40元而不是本run调用产生，修正为初始支出+本run费用，生产实现未改。最后git diff --check及暂存检查通过。
