# Task14 report

## Task14fixround1（BASE 977236d）

独立实施、无子代理。当前工作区及父目录未找到 `task-14-review-result.md`，因此未声称已读该文件；按用户明确给出的唯一 Important 修复。交由控制器独立 scoped review，作者验证不代替独立评审。真实全格式/模型验收仍 pending，原报告 CONCERNS 不改为 PASS。

根因是固定单证解析器已经 reset worksheet dimensions，但 `audits.service.evidence` 信任原件 dimension，导致同一真实 XLSX 上传解析 D10/F10 成功、原件证据只剩 A1，保留 cell 的人工修订被422拒绝。最小产品修改仅在共享 evidence 遍历前对每张工作表 `reset_dimensions()`，保留其 `validate_file` 前置调用与关闭 workbook 的 finally。明确连接点为 evidence API → service.evidence、save_revision → service.evidence → 原件 cell 存在性检查；固定解析器的主表/标识表及 Task14 `eval.excel.parse_frozen` 已 reset，无需改动。检查了其他 load_workbook：订单解析已有 reset；既有付费候选 `eval.compare` 不属本轮 Task14 路径，未扩改。先读取 GitHub openpyxl optimized reader 成熟文档，复用现有依赖，不新增读取抽象或依赖。

TDD 使用真实 ZIP 修改所有 worksheet 的 dimension 为 `A1:A1`，并参数化保留未修改文件对照。RED：`tests/domain/test_document_excel.py -k fixed_excel_upload` → **1 failed、1 passed**；上传201及自动 D10/F10证据已成立，原件 evidence 缺 D10（KeyError），非环境错误。修复后覆盖原件 D10=10、F10=10.06、标识表 A1、审核 F10差异、保留真实 F10证据而改值的人工 revision成功、document_version=2、旧报告过期、automatic历史及原件F10仍为10.06；模型入口哨兵禁止真实调用。

新增 dimension 缩小但实际行超限、列超限、展开预算超限负例，哨兵证明在 openpyxl reader 前拒绝。第一次相关套件 **254 passed、1 failed，62.91s**：新增测试错误将 ALM 当成第1025列，实际是1001列；纠正夹具为 AMK（1025），未修改安全算法。随后完整 document_excel **20 passed，1.78s**。相关套件含 document_excel / excel_evaluation / audits / audit_concurrency / files / integration model_boundary，数据库均以 `.env.task10`、`wm-test-task10` 串行执行；只使用该隔离项目，不读配置秘密、不碰其他容器卷。

最终共享读取回归：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run pytest -q --tb=short` → **673 passed，103.69s，0 skipped**（全 backend 一次，包含上述相关套件最终夹具）。`ruff check app/domain/audits/service.py tests/domain/test_document_excel.py` 与 `git diff --check` 已通过；仅既有 anyio/pytest CallSpec2 弃用警告。UI没有改动，按授权不重跑 build/browser；无真实模型调用、未改冻结样本/gold/manifest。runbook补充 reset 与实际行列/累计展开预算关系。

结果：CONCERNS（本地功能已交付，真实全格式独立验收 pending）。BASE `fc0af7cfbab26e28245055351ebe812a2db4e4f0`，工作区初始干净，独立实施、无子代理、无真实模型请求。任务 brief/global-context 实际位于 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/`，读取对应两文件、权威 design §4/§6、document-audit spec、source9.3–9.4；未读全计划或巨型历史。先查 GitHub openpyxl 成熟 reader https://github.com/ericgazoni/openpyxl/blob/master/openpyxl/reader/excel.py ，复用已安装 openpyxl 及本项目安全、normalize、evidence、修订和审核服务，未加依赖。

## 交付

`parse_document_workbook(path, document_type) -> ExtractionRevisionView` 实际读取固定 v1，保留 raw/normalized、真实 sheet/cell；缺失不补零。invoice-v1 / packing-list-v1 的双工作表、版本与固定字段名严格检查。发票第10行起 D数量/E单价/F行金额；装箱单 D数量/E箱号/F装箱数，G/H/I为可选厘米尺寸。空模板、正常发票/装箱单、F10金额差异示例及完整布局说明已发布。

认证下载和专用 `/documents/excel/shipments/{shipment_id}` 上传，返回201，直接保存 automatic structure history；Job succeeded，不进入 worker/OCR/模型队列。未冒称已经完成规则审核；用户运行既有本地审核。实际持久化复用原 store_document 事务，解析前释放读取锁，创建时 owner→shipment 写锁，复核 active/首改/credential/version。没有 schema/迁移、没有修改 Task13 安全算法及相邻业务。所有读取仍先走同一 Content Types→workbook→rels→worksheets 的 ZIP/XML/资源/公式宏外链校验。旧通用上传 API 兼容行为未改；UI 明确扫描件与固定Excel入口。

Task12 直接识别 automatic revision，金额差异携带 F10；人工修订保留原始文件/automatic history、递增文档版本、旧报告过期，证据读取显示真实原始F10。普通用户和管理员跨owner404。UI新增模板版号、专用上传、真实只读cell高亮；修正本任务金额证据按钮在手机的长UUID单行溢出。沿用现有 transform/opacity、reduced-motion、44px/16px样式，无新动画属性。

## 验证命令与结果

以下 compose 命令统一前缀 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`；数据库套件全部串行，只操作该隔离项目，未读env秘密、未碰其他容器/卷。

- RED：`run --rm api uv run pytest tests/domain/test_document_excel.py -q` → **9 failed**，缺目标接口，非环境错误。实现后 **9 passed**。
- API RED：同文件 `-k upload` → **1 failed**，专用路由404。实现后首轮因测试误选invoice.amount期待F10而失败；核实真实规则后改断言invoice.arithmetic（后者含quantity/unit_price/line_amount），最终 **10 passed**。真实API/PG含automatic、未完成OCR、跨owner/admin404、差异cell、修订/旧报告过期/原件证据不变。
- eval RED：`run --rm api uv run pytest tests/domain/test_excel_evaluation.py -q` → **1 failed**，缺eval.excel。实现时 reset_dimensions 后 max_row=None，改按实际已读cell坐标遍历；之后评分差异1/2，核实为规则契约名invoice_arithmetic，修正映射后通过。未修改冻结样本/gold。
- 相关回归：`run --rm api uv run pytest tests/domain/test_document_excel.py tests/domain/test_excel_evaluation.py tests/api/test_files.py tests/domain/test_audits.py tests/domain/test_audit_concurrency.py tests/domain/test_evaluation.py tests/domain/test_candidate_evaluation.py -q` → **257 passed，36.62s**。
- 加安全负例后 backend全量一次：`run --rm api uv run pytest -q` → **668 passed，104.25s，0 skipped**，仅既有anyio/pytest CallSpec2弃用警告。覆盖共享files和全部既有调用方；worker未变不重跑其全套。
- 全量后自审补标识表额外内容：`run --rm api uv run pytest tests/domain/test_document_excel.py -q -k marker_extra` → **1 failed**（未拒绝_template!B1），再精确检查标识表仅A1。最终 `run --rm api uv run pytest tests/domain/test_document_excel.py tests/domain/test_excel_evaluation.py -q` → **17 passed，1.93s**。未重复全backend；全量结论对应修补前，最终额外修改由定向覆盖。安全负例含公式、未知标记/字段/布局、NaN、宏、外链、ZIP路径、DTD、十亿行坐标；哨兵证明危险文件不进入openpyxl读取。
- 静态：`exec -T api uv run ruff check app/domain/documents/excel.py app/domain/documents/files.py app/api/routes/documents.py tests/domain/test_document_excel.py tests/domain/test_excel_evaluation.py /app/eval/excel.py` → **All checks passed**；`git diff --check`通过（生成SDK仅机械清理空白行尾空格）。
- OpenAPI从当前app.openapi导出到ignored frontend/openapi.json，frontend执行 `node ../node_modules/@hey-api/openapi-ts/bin/run.js` 成功，客户端自动生成。首次从根目录执行生成器相对路径错误，改在frontend运行；无手写客户端逻辑。
- `build frontend` Dockerfile内执行 `bun run build`（tsc+Vite）两次成功；第二次包含手机证据按钮修补。`up -d --no-deps frontend` 启动正式镜像，API restart加载当前代码。
- 后端清用户结束后 `exec -T api uv run python app/initial_data.py` 再browser。环境 `PLAYWRIGHT_BASE_URL=http://127.0.0.1:18010`、`PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`。首次Task14 E2E桌面通过、手机横向溢出RED；实际DOM定位长UUID证据按钮。诊断断言编辑曾有语法错误，修正后定位同一原因，不算产品RED。
- 最终 `node node_modules/@playwright/test/cli.js test -c frontend/playwright.config.ts frontend/tests/document-excel.spec.ts frontend/tests/imports.spec.ts frontend/tests/audits.spec.ts --project chromium --no-deps --workers 1 --reporter line` → **6 passed，43.2s**。两类模板真实下载、正常发票+装箱单上传审核零差异、金额异常F10定位/高亮、人工修订/历史过期/重审、390px reduced-motion无横向溢出；既有订单原子导入和审核UI回归通过。

## 离线真实证据及边界

`exec -T api uv run python -m eval.excel --manifest /app/samples/development/manifest.json --output /tmp/task14-excel-offline.json`，随后 `cp api:/tmp/task14-excel-offline.json reports/task14-excel-offline.json`。真实4个冻结development XLSX，先统一安全校验+hash白名单、实际cell确定性读取，评分对比冻结gold；旧布局只在eval模块，不作为业务模板。报告保留每文件hash、cells、自动修订、预测、分组和错误。

离线字段 **76/76**、明细 **48/48**、必填覆盖 **76/76**；invoice **38/38**、packing_list **38/38**、xlsx **76/76**；预设差异 **2/2**、误报 **0**、正常对照 **2份零误报**。金额调用Task12 arithmetic；冻结packing_balance用独立任务基准比较实际读取packing_quantity，报告仅该子集，不冒充全套Task12持久化端到端验收。业务E2E则真实使用Task12审核。OCR/model调用均0。

source只勾9.3；9.4保持未勾。PDF/JPG/PNG、真实付费模型选型/授权、完整独立集（含acceptance Excel）与≥95%总体验收均pending；没有用上述开发4份分数宣称全格式通过。未改原冻结样本、gold或manifest。

## 自审与裁定

自审按code-reviewer清单单独检查接口/调用方、安全读取顺序、事务锁顺序、错误向上冒泡、原始证据与人工历史、版本失效及手机证据定位。发现并修复标识表额外内容与证据按钮溢出。无子代理，作者自审不等于独立评审，提交交控制器独立review。

裁定：按明确授权只实现Task14，不扩到Task15–18；既有通用上传API不改邻近行为，新业务UI必须使用专用Excel入口。冻结旧布局只作当前4个development离线证据，不扩充白名单到acceptance；代价是完整独立验收继续pending。全量后单点布局修补只跑定向测试，遵守全backend一次的要求。没有停放已知功能缺陷，保留既有第三方警告及真实验收pending。
