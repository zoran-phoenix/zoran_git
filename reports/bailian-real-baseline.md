# 百炼北京真实 development baseline：BLOCKED

2026-12-11，独立执行，无子代理。基线 HEAD `da1e7cc4086ca536c878008b0a31a9c0f0feeceb`。首个统一预算内真实抽取请求返回 **HTTP 403 / model_credentials**，立即停止，无重试。没有成功输出，真实准确率、工具安全、tokens 和供应商账单均 unknown。acceptance、assistant、draft 未开展。

## 真实来源与执行

固定项目 `wm-bailian-real`，external 永久卷 `wm-bailian-real-db-data`、`wm-bailian-real-uploads` 运行前只读检查为空，public 表数 0，无历史应用调用。迁移 `f17100000017`，创建 active、非首改、非管理员专用评测 owner。未运行 pytest/reset/drop/restore，未更换数据库。

28 份冻结原件均由现有上传服务保存，hash 与 manifest 一致；每份独立 shipment，全部 source/current/version 核验通过。24 份 PDF/JPG/PNG 用 **Python 3.11.18、PaddleOCR 2.9.1、PaddlePaddle 2.6.2 CPU** 实际识别，24 页、872 tokens、31 tables，保留完整 token/table 与逐份 OCR SHA256。4 份 XLSX 原件已准备，既有 compare 真实 cell 读取路径可用，但本轮未运行到其付费抽取。准备与 OCR 不读 gold；评分器才读取 gold。未发送原图。

现有模型缓存只读复制至独立 `wm-bailian-real_models`，未改删原缓存。最新 API/worker 构建 exit 0；API 18028 健康，无自动推进付费结构化的常驻 worker。详见 [machine report](bailian-real-baseline.json) 的 source UUID/hash/version、镜像 hash 和逐阶段命令 exit。

## 唯一真实调用

- run_id：`bailian-beijing-dev28-20261211-d7dc7309-d570-4039-9d29-edc2062d8d24`
- 样本 `DEV-01-bill_of_lading-A`，extract；source job `d7506658-9407-4689-baad-44acae12570d`
- evaluation job `969e00e5-8614-5a25-984c-a7940b858ff2`
- reservation `40890536-da36-4618-a705-d06156e4c373`；预算 request_id `625018cb-4ee7-5dfc-addb-690a89730882`
- 请求 `qwen-flash-2025-07-28`、非思考、JSON Object；返回模型 version、供应商 request/response ID、usage 均不可用
- endpoint `https://ws-vojr9kcccllpqein.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`；既有 gateway 单次 POST `/chat/completions`，禁止重定向及环境代理
- 失败调用墙钟延迟 **6.73721318 s**，不能代表成功模型延迟
- 总派发 **1**；tools、ping、DeepSeek、acceptance、assistant、draft、retry 均 **0**

| 上海自然月 2026-12 | before CNY | after CNY |
| --- | ---: | ---: |
| spent_estimate | 0 | 0 |
| reserved | 0 | 0.0607128 |
| remaining（40 − spent − reserved） | 40 | 39.9392872 |

唯一记录为 **uncertain**，实际输入/输出 tokens unknown；估计输入上界 9634、输出上限 4096。不因 403 假定免费或清零预留。价格快照为官方最高档 **input 1.2 / output 12 CNY/百万 tokens**，核验日 2026-12-11；应用保守估算不等于阿里云账单。数据库 pause_reason 为空，运行控制器即时停止；所有功能仍共用此同一 40 元账本。

CLI 不完整样本机械计缺失为 **0/478**、必填覆盖 **0/472**，不是有效模型准确率实测；工具未执行，eligible=false。JSON 将实际准确率/tokens/安全设 null，保留不完整评分及脱敏逐项缺失路径，剔除 expected/actual 原文。

## 配置核对与验证

容器 key 与 Windows User 原值私密 hash 比对一致，存在性 true、无首尾空白；未输出凭据或 hash。workspace/北京域名/模型正确。没有读取保存 headers/error body，无法进一步区分 key 地域、workspace 权限或模型权限；未换域名、地域、模型或另发 ping。

运行时 calls/evaluation=true、selection=false；结束时重建 API，核验 **三个开关全 false**。ignored `.env.bailian`/overlay 保留，固定 run 不重放，未知预留不释放。下一步由控制器核对授权配置，不能直接启生产或静默另跑。

命令：`docker compose --env-file .env.bailian -p wm-bailian-real -f compose.yml -f compose.bailian.yml -f .env.bailian.overlay.yml`。build/db/migrate/initial_data/OCR/attach/API/关闭付费均 exit 0，`docker exec wm-bailian-real-api-1 python /runtime/run.py` exit **2**。

准备命令成功保存 28 原件及 plan 后，最后摘要访问 detached User 导致 exit 1；核验 28 documents/28 shipments/0 reservations，保留 ID 未重跑。首次 OCR 缺 PYTHONPATH 在识别前 exit 1，补 `/app/worker` 后 24/24 exit 0。缓存首次降权复制 exit 1，后用无网络复制容器 exit 0。只读 SQL JSON 运算符、本机 GBK 查看及 wildcard 编译检查曾失败，改用 JSONB、UTF-8、compileall；无数据回滚或付费重试。

采用 verification-before-completion 技能：根目录含新增报告一致性检查共 13 项离线测试通过，git diff --check 通过，最终只读账本核验一致；所有测试均不连接真实账本。未宣称 acceptance 或模型选型通过，未改 gold/prompt/模型/标准或 OpenSpec 验收勾选。
