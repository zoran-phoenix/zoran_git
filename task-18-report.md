# Task18 本地全链路与备份恢复实施报告

## 最终 Task13–18 衔接 fixwave（2026-12-11）

BASE 9c95c56，单实施者、无子代理，仅最终review的2 Important+1 Minor。持久草稿变更使助手旧turn/tool/history过期；双版本草稿查询及同任务保留挂载解决重量确认历史化并保留unknown原请求；真实read-drafts卡展示来源/正文与状态。提交0f1a502、876db88、c4db97c。PG有意义RED→GREEN，相关196 passed、browser4 passed/33.0s、正式build/typecheck/Ruff/diffcheck及source-gate2项通过。唯一backend全量777 passed/2 failed（Task18恢复测试缺worker挂载app.jobs）；按既有挂载加jsonschema补验恢复7 passed/0.85s，未冒称一次全绿。DB严格串行，清用户后initadmin，只有现有.env.task10隔离栈/18010，无真实模型、无其他卷/秘密操作。完整命令、RED、lint提交失误修正及作者唯一scoped自审见 reports/final-acceptance.md 首节。控制器一次scoped rereview尚待执行；真实门槛pending未勾，不代替独立审查/整体验收。

基线 `59c9d0d03686347d90e9fae4fc23bdab364b0721`，交付版本为本报告所在 Git commit。独立执行，无子代理；待控制器独立 review。完整命令、退出码、版本、63个spec场景映射与局限见 [reports/final-acceptance.md](reports/final-acceptance.md)。

本轮不访问日常项目卷，只新建 `wm-test-task18-*` 项目与 ignored env；无真实模型请求。新增 PowerShell backup/restore（pg_dump/pg_restore+uploads tar+manifest SHA-256），停自身API/worker形成一致性维护窗口，finally恢复原运行状态；拒越界/链接/非隔离项目、损坏备份、已存在恢复目标，不删除任何卷。恢复前后校验所有业务UUID/内容与25份原件hash，历史审核/修订/报价/轨迹/草稿及unknownusage保留；fresh未知paidjob恢复中断，恢复栈真实启动/restart后作业保持中断（原claim检查不构成独立worker网络观测）。恢复中出错保留隔离目标，换新项目，不覆盖。

定向RED：PowerShell安全脚本缺失、backend恢复模块缺失（5 failed），手机13px checkbox、badge颜色阴影transition、助手继承上游animation filter、旧阶段一“无草稿”断言与补录cwd问题均有失败证据。最小修复CSS/测试配置；全后端、worker真实OCR、正式build及浏览器结果详见最终报告补充。新测试snapshot内容非仅counts，脚本拒危险目标，63场景映射和真实门槛不勾由unittest检查。

实际问题修正：PowerShell函数名大小写递归冲突改用docker.exe；Compose create无--no-deps改标准create；重复合成seed预算月冲突改锁月累加。恢复proof最初误要求已有heartbeat_lost也为restore_interrupted，实际SQL证明新鲜job确为restore_interrupted，最终检查保留两种合法中断。无同一外部阻塞连续3失败。首次失败演练选到未登记孤立原件未触发错误，第二次明确选DB登记原件才是失败恢复证据。

首模型下载与CPU单文件历史计时引用task-8-report.md/原timing日志，本轮CPU真实smoke和worker全套单列，不伪造新下载计时。真实千问/DeepSeek选型、DeepSeek授权、PDF/JPG/PNG+Excel总体95%/差异全检出/正常零误报、通知真实中英语义及真实模型注入安全仍pending，模型协议替身不可替代。12.1–12.4及其他真实gate保持未勾，仅按当前PDF渲染回归更新8.3旧注释。既有报价datetime Alembic漂移未修改。

敏感备份/长日志仅 ignored `.task18/`，env不入库；根MIT/upstream固定SHA保留，锁文件未改。常见密钥模式扫描无命中，合成案例标记验证通过；模式检查并非所有隐私的数学证明。没有新增产品任意shell、发送、购买工具。

最终精确通过结果与commit后状态见报告末尾补充。

最终验证：完整backend **774 passed/142.08s，退出0**；worker完整 **43 passed/119.93s，退出0**（另真实OCR smoke8 passed/34.44s）；正式frontend build **退出0**；全Playwright串行 **38 passed/3.2m，退出0**；unittest全部 **9 passed，退出0**；OpenSpec strict、Ruff、diffcheck通过。最终脚本真实backup+restore再次退出0，恢复启动/restart后25文件hash及业务UUID/历史全表摘要一致，未知paidjob interrupted/unknownusage保留；历史claim检查仅证明领取资格。作者自审已完成，控制器须独立review；真实模型门槛保持pending，未声称整体acceptance。提交仅任务文件，无env/敏感备份/巨型日志。


Task18fixround1（BASE `807fa5e`）：仅测试与报告修复，无产品/CSS/依赖锁变更。指定 `task-18-review-result.md` 不在工作区，按用户列明唯一 Important+Minor 执行。真实PG中加载原worker `run_one`、context、内部FastAPI extract和gateway，仅内部HTTP/供应商HTTP传输替换；供应商替身记录并抛错，绝不联网。恢复正常时连续执行循环不领取、不dispatch，OCR历史和uncertain usage整行（含未知token为None）不变；pending正对照证明真实路径可达供应商，已有unknown usage则真实gateway失败且不重发。恢复误改pending的临时覆盖变异先RED 2 failed，恢复后GREEN，详见最终报告精确命令。旧utils verify移除无意义provider计数，仅声称claim eligibility；本轮是进程内协议测试，不声称观察了独立重启worker网络。

Minor扫描全部业务keyframes（含assistant-exit），仅允许transform/opacity；运行时同步截获关闭状态，在普通/减少动态下验证真实动画属性、≤400ms或关闭且卸载。assistant-exit临时注入width先RED 1 failed，随后恢复原CSS GREEN。未修改现有合规CSS。历史774/43/38全套是BASE原轮结果，本轮按授权只跑必要覆盖；source真实模型门槛仍pending，历史hash/unknown数据不改。作者自审完成后交控制器scoped review，最终本轮结果见 reports/final-acceptance.md 的fixround1节。

本轮scoped结果：backend restore/jobs/model-boundary **81 passed/32.72s**；worker jobs/extraction **34 passed/107.13s**；mobile-motion **3 passed/3.9s**；验收映射/source gate **2 passed**；Ruff与diffcheck退出0。既有警告及RED/调试失败如实记于最终报告。仅相关5文件提交，待控制器scoped review；真实source门槛pending。
