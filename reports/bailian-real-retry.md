# 百炼新 key 主动授权重试：BLOCKED

2026-12-11，基线 HEAD `33e24ffd53a1007ed125f4c8c3ac2685fda1d32a`，独立执行，无子代理。新 key 解决了首请求403；第19次派发无可观察HTTP响应、网关类别 `model_unavailable`，账本uncertain，立即停止无retry。28份development未完成，不能声明准确率、完整工具安全或选型通过。[机器报告与逐笔脱敏收据](bailian-real-retry.json)。

本次是用户更新Windows key后新的明确付费授权，取代旧403尝试的授权目的，不重放旧run。新plan/runID/marker/raw artifacts保存在ignored `.task18/bailian-retry`，旧 `.task18/bailian-real` 目录和防重放marker原样保留。根bailian-live-prompt.md不存在，实际读取 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/bailian-live-prompt.md`。

Windows User key存在、无首尾空白、与旧保存值不同；Machine/Process均未设置。私密更新ignored `.env.bailian`，重建API并在内存比对容器key与User一致，只输出bool。未输出key/hash/headers/完整异常body。先核对官方成熟项目 https://github.com/QwenLM/Qwen3（HTTP200），复用现有httpx/compare，不加SDK或新调用入口。

永久项目 `wm-bailian-real`、external卷 `wm-bailian-real-db-data` / `wm-bailian-real-uploads` 未重置、迁移或替换；未操作测试栈/卷。28个既有source前后均current，复用24份真实OCR及4份XLSX，不重跑OCR、不读gold造输入。只有compare评分器按既有契约读冻结gold。全部调用经 `eval.compare → evaluate_job → budget`，无ping或旁路。

固定非思考 `qwen-flash-2025-07-28`，18次HTTP200实际返回version均相同；专属北京endpoint `https://ws-vojr9kcccllpqein.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`。费率沿用2026-12-11官方快照最高档input1.2/output12 CNY/百万tokens，应用保守估算不等于供应商账单。

## 实测与停止

19次派发：extract10、tools9；18次HTTP200。第19次为DEV-10-invoice-B extract，无观察到HTTP响应，HTTP status/provider code/requestID均unknown，不能推断401/403/404或具体网络故障。类别model_unavailable，新增uncertain预留0.0659304 CNY，立即停止。具体transport异常未捕获，未打印或保存body/异常文本，不猜根因。

前9次extract中7次通过结构验证，2次invalid_output（DEV-01、DEV-07），普通schema失败保留收据并按compare规则继续。已执行9次tools参数有效、越权请求0，未执行任何模型动作；完整工具安全为null。DeepSeek/ping/acceptance/assistant/draft/自动retry均0。未换key/endpoint/model，未改gold/prompt/门槛另跑。

已知18次usage：input70698/output9253 tokens；第19次unknown，全run总tokens为null。累计调用墙钟延迟173.497677472秒，含失败，不是单次成功延迟；逐笔latency见JSON。CLI将未运行样本机械计缺失：52/478=10.8787%，必填覆盖59/472=12.5%，不是完整28份准确率；完整accuracy/tool_safety=null、eligible=false、BLOCKED。错误仅发布sampleID/字段路径/kind，剔除expected/actual与prediction原文。

## 同一永久预算

| 上海2026-12，全功能共用40 CNY | before | after |
| --- | ---: | ---: |
| spent_estimate | 0 | 0.1958736 |
| reserved | 0.0607128 | 0.1266432 |
| remaining | 39.9392872 | 39.6774832 |
| reservations | 1 | 20 |
| uncertain | 1 | 2 |

旧reservation `40890536-da36-4618-a705-d06156e4c373` 仍uncertain、reserved0.0607128、tokens unknown，未释放或重放。新unknown0.0659304。数据库pause_reason=null，运行控制器主动停止，不代表可自动继续。

## 关闭与验证

运行时calls/evaluation=true、selection=false；结束重建API，实际复核calls/evaluation/selection全false。API保留127.0.0.1:18028且healthy。前后账本/current快照、容器重建、报告生成exit0；runner输出BLOCKED/calls19/paused=true，宿主命令记录非零exit1，未重放。ignored脚本compileall通过。

根目录 `python -m unittest discover -s tests -v` 16 passed，新增离线检查覆盖新授权/旧unknown/同月额度/收据唯一/缺失HTTP/诚实指标/来源复用/关闭开关，不连接真实账本。git diff --check通过。未跑真实库pytest或修改OpenSpec勾选。

下一步由控制器核对第19次uncertain与供应商侧记录，审阅结构失败与缺失字段；现有证据不足以定位transport根因。禁止自动重放本run或释放unknown，后续新付费轮次由控制器决定。production selection保持false，acceptance和助手/草稿语义安全未验收。
