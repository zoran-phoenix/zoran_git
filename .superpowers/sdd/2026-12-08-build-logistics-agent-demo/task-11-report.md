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
