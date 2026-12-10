# Task18 本地全链路与备份恢复实施报告

基线 `59c9d0d03686347d90e9fae4fc23bdab364b0721`，交付版本为本报告所在 Git commit。独立执行，无子代理；待控制器独立 review。完整命令、退出码、版本、63个spec场景映射与局限见 [reports/final-acceptance.md](reports/final-acceptance.md)。

本轮不访问日常项目卷，只新建 `wm-test-task18-*` 项目与 ignored env；无真实模型请求。新增 PowerShell backup/restore（pg_dump/pg_restore+uploads tar+manifest SHA-256），停自身API/worker形成一致性维护窗口，finally恢复原运行状态；拒越界/链接/非隔离项目、损坏备份、已存在恢复目标，不删除任何卷。恢复前后校验所有业务UUID/内容与25份原件hash，历史审核/修订/报价/轨迹/草稿及unknownusage保留；fresh未知paidjob恢复中断，恢复栈真实启动/restart后0自动付费dispatch。恢复中出错保留隔离目标，换新项目，不覆盖。

定向RED：PowerShell安全脚本缺失、backend恢复模块缺失（5 failed），手机13px checkbox、badge颜色阴影transition、助手继承上游animation filter、旧阶段一“无草稿”断言与补录cwd问题均有失败证据。最小修复CSS/测试配置；全后端、worker真实OCR、正式build及浏览器结果详见最终报告补充。新测试snapshot内容非仅counts，脚本拒危险目标，63场景映射和真实门槛不勾由unittest检查。

实际问题修正：PowerShell函数名大小写递归冲突改用docker.exe；Compose create无--no-deps改标准create；重复合成seed预算月冲突改锁月累加。恢复proof最初误要求已有heartbeat_lost也为restore_interrupted，实际SQL证明新鲜job确为restore_interrupted，最终检查保留两种合法中断。无同一外部阻塞连续3失败。首次失败演练选到未登记孤立原件未触发错误，第二次明确选DB登记原件才是失败恢复证据。

首模型下载与CPU单文件历史计时引用task-8-report.md/原timing日志，本轮CPU真实smoke和worker全套单列，不伪造新下载计时。真实千问/DeepSeek选型、DeepSeek授权、PDF/JPG/PNG+Excel总体95%/差异全检出/正常零误报、通知真实中英语义及真实模型注入安全仍pending，模型协议替身不可替代。12.1–12.4及其他真实gate保持未勾，仅按当前PDF渲染回归更新8.3旧注释。既有报价datetime Alembic漂移未修改。

敏感备份/长日志仅 ignored `.task18/`，env不入库；根MIT/upstream固定SHA保留，锁文件未改。常见密钥模式扫描无命中，合成案例标记验证通过；模式检查并非所有隐私的数学证明。没有新增产品任意shell、发送、购买工具。

最终精确通过结果与commit后状态见报告末尾补充。

最终验证：完整backend **774 passed/142.08s，退出0**；worker完整 **43 passed/119.93s，退出0**（另真实OCR smoke8 passed/34.44s）；正式frontend build **退出0**；全Playwright串行 **38 passed/3.2m，退出0**；unittest全部 **9 passed，退出0**；OpenSpec strict、Ruff、diffcheck通过。最终脚本真实backup+restore再次退出0，恢复启动/restart后25文件hash及业务UUID/历史全表摘要一致，未知paidjob interrupted/unknownusage保留/0自动dispatch。作者自审已完成，控制器须独立review；真实模型门槛保持pending，未声称整体acceptance。提交仅任务文件，无env/敏感备份/巨型日志。
