# 百炼真实续跑：BLOCKED

2026-12-13，基线 `2ddad50`，独立执行，无子代理。2026-12-12指令此前被中断、未执行；本轮使用明确新授权，只对旧第19次及后续未派发项创建新run/job。旧18为18次HTTP200的原结果，其中2次invalid_output，不将其硬造为抽取成功。旧两个run、marker、raw artifact与20条既有账本记录均经核验未变。

[机器报告、逐样本状态与字段错误路径](bailian-real-continuation.json) 提供28个样本、36项合并收据、38条累计账本及真实UUID。原prediction仅用于ignored runner合并评分，不发布原文；前18保留actual_origin_run_id并设本轮dispatched=false，均已核对DB settlement、usage及response UUID，无重复派发。旧unknown第19次仍保留，新的第19项是本次明确授权的一次新尝试。

## 实测结果与停止

本轮18次新派发（extract9/tools9），11次HTTP200、7次无观察到HTTP响应。第19项新尝试invalid_output，并未unknown；第23、28、32项unknown后均继续独立项。第34、35、36项连续三次model_unavailable、unknown，达到同类阻塞停止条件。HTTP status/provider code/request ID未知，不能猜测具体网络或供应商根因，未捕获具体transport异常。没有自动重发任何unknown，未将单个unknown作为整批停止条件；账本pause_reason=null，停止来自runner策略。第37–56项20次未派发（DEV-19至DEV-28）。

合并旧18与新18，共extract18/tools18。抽取结构有效7/18，invalid_output共8次，另3次抽取unknown；tools有效14/18，另4次unknown，已观察越权请求0，未执行任何模型动作。完整28份工具安全=null、accuracy=null、eligible=false，development不合格/未完成。冻结28份评分器机械将失败与未完成项计缺失：52/478=10.878661%，明细6/264=2.272727%，必填覆盖59/472=12.5%；这不是完整28份实测准确率。逐样本/字段错误路径仅发布id/field/kind，expected/actual及prediction原文不发布。

固定北京workspace `ws-vojr9kcccllpqein`，专属endpoint，`qwen-flash-2025-07-28`、enable_thinking=false。本轮11个HTTP200返回version均与请求固定版一致。累计已知input132736/output18689 tokens，本轮已知input62038/output9436；unknown token及完整累计token为未知。合并延迟380.406636秒，逐笔latency及本轮总延迟见JSON；这不是单请求延迟或包含旧两个unknown的全历史延迟。费用为保守应用估算，非供应商账单。

## 同一永久账本

| 上海2026-12，全应用40 CNY | before | after | 本轮增量 |
| --- | ---: | ---: | ---: |
| spent_estimate | 0.1958736 | 0.3835512 | 0.1876776 |
| reserved | 0.1266432 | 0.5747928 | 0.4481496 |
| remaining | 39.6774832 | 39.041656 | -0.6358272 |
| 收据数 | 20 | 38 | 18 |
| unknown数 | 2 | 9 | 7 |

旧unknown预留0.0607128及0.0659304均原样保留。永久项目wm-bailian-real及external卷未reset/替换，原月结算、每个新job只执行一次，所有请求经compare→evaluate_job→原子budget reserve/usage结算。无ping、DeepSeek、acceptance、assistant、draft或sender调用，没有生产安全逻辑修改或预算旁路。

## 预检、关闭与验证

起始HEAD准确、工作区干净；宿主未发现live评测Python，wm-bailian-real API/DB原为Exited，启动后仅服务进程，账本20条无新增；本轮初次key比较脚本截取下标错误，派发前被拦截并finally关开关，无费用变化。修正后Windows User最新key仅内存/ignored .env.bailian与容器比较一致，未打印key/hash/headers/body/docker展开配置。每个key/授权预检失败均未生成dispatch marker。GitHub QwenLM/Qwen3只读参考访问因TLS EOF/连接失败未成功，复用既有成熟httpx/compare入口，不另建供应商请求路径。

新ignored `.task18/bailian-continuation` 与独立overlay保留日志，旧目录只读复用且全文件摘要核验未变（摘要未发布）。compare仍完整校验28 source、manifest、schema及XLSX原件；24份真实OCR/4份XLSX复用、28 current前后不变，无新OCR，不读gold造输入；gold仅由现有评分器读取。prompt/model/schema/gold冻结，不降低95%门槛。

运行calls/evaluation=true、selection=false；控制器finally重建API，DB实际复核三开关全false、28 current。正常runner退出0仅表示编排完成，报告仍BLOCKED，不能解释为模型通过。本轮离线报告一致性测试与diff检查结果在根进度报告记录，不在真实库跑pytest。acceptance及助手/草稿语义安全未运行、不勾选。后续付费尝试不自动启动，不释放任何unknown。
