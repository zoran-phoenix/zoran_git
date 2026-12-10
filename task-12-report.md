# Task12 并发修复续接（2026-12-11）

BASE `52071e1`。独立实施，无子代理，无真实模型请求。本节为最新状态，下文为保留的历史记录。真实模型授权/配置及独立冻结集验收仍 **BLOCKED**，source 真验收不勾选；独立复审由控制器另派。

当前结论：**本地修复及最终回归已通过，可交独立复审；不是完整 Task12 真实验收通过。** 原 finding 1–8、Minor10 的本地修复已具备回归证据，finding9 保持 blocked。前次未提交 DTO/PDF/UI 内容与本次锁修复一并保留提交；未改 source 验收复选框。

## 锁修复与 RED/GREEN

复用当前 SQLModel/SQLAlchemy 行锁，不增加库、不做死锁重试、不吞异常。`locked_document` 先无锁解析父任务，随后 owner→shipment→document 写锁，覆盖修订、人工关联、确认和建议入口；预算提交后及响应返回后的重验也调用此入口。报告列表原先 shipment FOR SHARE→内部 audit_data 的 owner FOR UPDATE，同样存在升级锁环，现从列表入口就按 owner→shipment 获取写锁。锁限于对应 owner/任务，不引入全站串行器。

测试使用真实 PostgreSQL 独立 Session、两个线程、Event 屏障、`pg_blocking_pids` 确认实际阻塞后放行，并设 statement/lock/future 超时。建议走明确未授权分支，验证 503 与竞争请求正确完成，不调用模型。覆盖建议与单证列表、修订、匹配确认、创建审核，以及报告列表先取锁时的反向竞争。

所有下列 `C` 为 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`；数据库套件串行，不碰其他项目容器/卷。

- 前一进程 RED：`C run --rm api uv run pytest tests/domain/test_audit_concurrency.py -q --tb=short` → **4 failed, 1 warning, 5.39s**，四项均 PostgreSQL DeadlockDetected（交接已有证据，本次没有重写原四项测试）。本次原四项与审核/model_boundary 联合先通过 **99 passed, 1 warning, 32.21s**。
- 本次新增报告列表反向 RED：`C run --rm api uv run pytest tests/domain/test_audit_concurrency.py -k reports -q --tb=short` → **1 failed, 4 deselected, 1 warning, 1.66s**；PG 报两个事务互等 ShareLock，竞争建议停在 shipment FOR UPDATE。此前一次 hatchling 获取 TLS 中断未运行测试，不计 RED；直接重跑后取得上述实际 RED，没有诊断旧网络。
- 修复后 GREEN：`C run --rm api uv run pytest tests/domain/test_audit_concurrency.py tests/domain/test_audits.py tests/integration/test_model_boundary.py -q --tb=short` → **100 passed, 1 warning, 32.85s**。包含既有预算暂停/uncertain、版本变化、owner、active/凭证边界；不以未配置分支证明真实建议质量。
- 最终 backend：`C run --rm api uv run pytest -q --tb=short` → **541 passed, 1 warning, 97.25s**，覆盖当前 DTO 和锁修复。警告为既有 anyio 对 pytest CallSpec2 的弃用提示。
- 定向 Ruff：`C run --rm api uv run ruff check app/domain/audits app/api/routes/audits.py tests/domain/test_audits.py tests/domain/test_audit_concurrency.py` → **All checks passed**。首次新测试有 fixture 重名及未用回调参数，按现有 fixture 别名模式和下划线参数修正后通过。

## 保留并完成的 DTO/PDF/UI 改动

保留上一进程未提交内容：RevisionField/RevisionDetail 接收编辑中的空 normalized_value，由服务从 raw/unit 归一化；定向测试明确提交空规范值。PDF.js 5.4.449 渲染页 canvas、OCR viewBox/bbox 叠加、问题按 document_id/field_path 定位、已保存 item_id 目标摘要和建议入口均保留；不改写既有完成测试。

`C build frontend` → **成功**，冻结安装、tsc、Vite，2614 modules。随后 `C up -d --no-deps --force-recreate frontend`，运行容器与正式新镜像 ID 都为 `sha256:489ba5d7c4ddb468d48afce210ffa8279a8075eeb2aed8e702498a257f0c8936`，含 nginx `.mjs` application/javascript 配置，非仅 reload 旧容器。

- 最终 worker：`C run --rm worker-tests uv run --frozen pytest -q -p no:cacheprovider --tb=short` → **41 passed, 8 warnings, 117.18s**，包括真实 OCR、本地作业和受影响审核入口。警告为既有 cache_dir 配置及 OCR 依赖弃用提示。
- browser 前 `C run --rm api uv run python -m app.initial_data` 成功，`C restart api` 后 `C up -d --wait api frontend` 健康，确保常驻 API 实际加载本次锁修复。
- 最终 browser：设置 `PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`、`PLAYWRIGHT_BASE_URL=http://127.0.0.1:18010`，执行 `node node_modules/@playwright/test/cli.js test -c frontend/playwright.config.ts frontend/tests/audits.spec.ts --project chromium --no-deps --workers 1 --reporter line --timeout 30000` → **2 passed, 12.8s**，桌面/手机同一整套均通过，无重试。覆盖未配置建议 503 在 UI 明确提示、原值修订、版本确认、保存目标不随下拉改变、审核历史及跨 owner 拒绝；真实两页 PDF 第2页 canvas width=700、OCR viewBox=100×200、bbox x=10/width=50、canvas 与 overlay 实际尺寸相等、画布有非空像素，手机按钮≥44px/输入16px。OCR 坐标为确定性 fixture，不代表真实识别准确率。
- `git diff --check` 通过；提交前只暂存本任务相关文件，作者核对为仓库现有 `zoran <zoran_phoenix@163.com>`。提交 SHA 由最终返回及 `git log -1` 定位，报告不嵌入自身 commit hash。

未解决门槛：没有真实模型调用，没有真实授权/有效配置/独立冻结集指标，不能把本地规则、HTTP 替身和 PDF 坐标 fixture 当作自动≥95%、差异全检出或正常零误报证据。独立复审尚未执行，由控制器另派。相邻 PNG CRC 旧问题未改动。

---

# 历史：Fixround1 当时结论 BLOCKED，尚未完成交付

BASE `190d4e6c763fcbd60a652669499c551fa730ae3f`。本轮独立实施，无子代理，无付费模型请求。第 9 项真实授权/配置/冻结集验收仍为独立门槛，不勾选 source 真验收。

已提交 `5308f8b`（证据依赖、版本一致性、完整历史、独立 extra、归一换算及服务 normalize）和 `82c2630`（模型待确认建议预算/owner/version 边界）。后续 UI/PDF/原值请求 DTO 修改保留在工作区，尚未达到全部验证通过的提交条件。控制器须继续处理下述阻塞及独立 review。

## 本轮最终验证与停止原因

- backend 完整命令：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run pytest -q --tb=short` → **536 passed, 1 warning, 101.06s**。此结果早于后续 RevisionField/RevisionDetail 请求 DTO 调整，不能声称覆盖最终工作区；DTO 调整后定向审核 **27 passed, 1 warning, 1.78s**，完整 backend 需再跑。
- worker：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm worker-tests uv run --frozen pytest -q -p no:cacheprovider` → **41 passed, 8 warnings, 116.47s**。DB 套件全部串行。
- build：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml build frontend` → frozen install、tsc、Vite 成功；保留原锁记录，仅追加 pdfjs-dist 所需条目。最新 SDK 后 `docker run --rm -v "${PWD}:/app" -w /app/frontend oven/bun:1 bun run build` → **成功，2614 modules，5.88s**。最后 nginx MIME 改动已在 18010 实例 reload，尚未重新封装镜像。
- GitHub 成熟方案已实际查询 `https://api.github.com/repos/mozilla/pdf.js` 和 `https://api.github.com/repos/wojtekmaj/react-pdf`；选择直接使用 **pdfjs-dist 5.4.449**，复用现有 SVG，避免增加 React 包装层。真实 PDF 页 canvas + OCR 坐标 viewBox + bbox 叠加；问题按钮携带 document_id/field_path。nginx 必须以 application/javascript 提供 .mjs，否则模块 worker 被拒绝。
- 浏览器命令：先 `... run --rm api uv run python -m app.initial_data`，设置 `PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`、`PLAYWRIGHT_BASE_URL=http://127.0.0.1:18010`，运行 `node node_modules/@playwright/test/cli.js test -c frontend/playwright.config.ts frontend/tests/audits.spec.ts --project chromium --no-deps --workers 1 --reporter line --timeout 30000`。
- 浏览器 RED：目标摘要不存在；实现后继续发现新增字段 normalized_value 空串被 DTO 拒绝，补充 backend RED 并修复；PDF canvas 宽度仍为默认 300，查明 .mjs MIME 错误并修复。折叠 details 的隐藏按钮定位也已修正。
- **最终浏览器连续三次为 1 passed / 1 failed**，失败均为建议入口显示通用保存失败。桌面/手机各有一次完整通过，包含真实两页 PDF 第 2 页宽 700、bbox x=10/width=50、viewBox、canvas/overlay 实际尺寸相等和画布非空像素。它们是 UI 链路 fixture 验证，非真实 OCR/模型准确率。整份套件未全绿。
- 最后一次 `docker compose ... logs --tail 55 api` 定位 **psycopg.errors.DeadlockDetected**，双方等待 user 行事务锁，SQL `SELECT user ... FOR UPDATE`。建议入口先 owned_document 读取，再 owned_shipment(lock=True)，与页面并发读/审核取锁有升级竞争；需按统一 owner→shipment→document 顺序核实并补并发 RED。**相同阻塞三次，遵从用户指令停止；本轮没有进行第四次修复或绕过。**
- 定向 ruff（audits、audits route、相关两个测试文件）通过；最终完整验证和提交尚未完成，不能报告总体通过。没有修改相邻 PNG CRC 旧问题。

## Finding 状态与自审

1–6 的主要修复已实现并有触发 RED/GREEN，服务层规范值由原值生成；最终原值 DTO 补丁尚在工作树。7 的文档/字段身份已提交，PDF 页渲染、问题点击、image/cell 共用定位入口及 nginx MIME 未提交。8 建议协议和预算边界已提交，替身测试覆盖无配置人工路径、预算、超时 uncertain、非法建议、源变化和停用；真实并发 HTTP 暴露死锁，仍未解决。Minor10 目标摘要读取已保存 item_id，切换下拉不改变目标，UI 测试覆盖，尚未提交。9 完整真实验收持续 blocked。

已保存旧报告/原始实施证据如下。其“PDF 未实现、模型建议未实现”等描述属于 BASE 历史状态，当前状态以上文为准；不能把历史 521/2 passed 当最终工作区证据。

---

# Task12 实施报告

状态：DONE_WITH_CONCERNS（本地实现可评审；不是完整 Task12 验收通过）。BASE `b75f94541b7ca405cdcdf801271f8686859d49ce`。独立实施，未派发子代理，独立 review 由控制器另行安排。

需求只读取 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-12-brief.md` 和 global-context，再核对 change design、document-audit spec、source 3.3/8.1–8.6；未读取巨型历史运行文件。根目录没有 brief/context，实际交接路径已核实。

## 实现与边界

- 新增 audit-v1 纯规则、五状态、Decimal 行金额 HALF_UP 到分及 0.01 阈值、币种/贸易口径、必填/证据、商品/数量/品名、毛重/件箱数。单据算术不等待跨单证关系；unknown、缺输入不声称 passed。
- 小包只要求 invoice/packing_list，four_documents 独立场景和复制入口，不选择海运报价。明确 SKU 优先；重复发票 SKU 待复核，装箱同 SKU 在不同明确包裹可聚合。无码不产生虚假模型建议，可人工选本单证明细与本任务商品，保存待确认后按版本按钮确认。
- 新增不可变 ExtractionRevision、ItemMatch、AuditRun 及迁移 c12000000012。保留 Task11 原始 `_structure_history`、初次值、人工修订、旧报告。修订只递增 document，不覆盖 shipment；报告比较场景文档/修订/匹配和任务业务签名，期望天数等无关修改不失效。
- API 服务校验 owner、active、credential version，管理员无旁路。owner→shipment→document/match 的锁顺序；修订 PG 并发单胜者，旧版本 409。worker audit stage 使用固定内部 API 与 token/租约校验，不扩大数据库权限。结构入口复用同版本既有结构历史，不触发模型调用。
- UI 接入生成 OpenAPI client，白黑蓝/lucide、移动 44px/16px、已有 transform/opacity 进出和 reduced-motion。人工保存显示 document version；匹配确认显示 match/revision/shipment version，不预造 Task15 PendingChange。
- 图片可叠加真实 bbox；PDF 页定位并显示 token bbox；Excel 通过 openpyxl 只读列出 sheet/cell。unknown 与置信度未知明确显示。原件走鉴权 blob，保留原值/修订历史。报告只声明完整性一致性。

GitHub 首先核对 `https://github.com/fastapi/full-stack-fastapi-template` 和 `https://github.com/ericgazoni/openpyxl`。实现复用本仓库 FastAPI/SQLModel/React/shadcn、标准 Decimal 和已安装 openpyxl，没有引入通用审核引擎或新依赖。

## 真实 RED → GREEN 证据

所有数据库命令使用 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`，共享 DB 的测试串行执行，没有操作其他项目/用户卷。没有打印 env 文件，没有真实模型请求。

1. 新规则首批 5 failed（`app.domain.audits` 缺失）→ 5 passed；包括 own arithmetic、0.01、HALF_UP、缺输入、小包不适用与专项缺单据。
2. 持久化 3 failed（service 缺失）→ 8 passed；真实 PG 修订并发 `[1,409]`、管理员跨 owner 404、旧版 409、保留历史和选择性失效。
3. API 路由 404 RED→11 passed；audit_job 缺失 RED→12 passed；worker audit_fields 缺失 RED→1 passed。
4. 额外 SKU `not_executed != difference` RED→15 passed；unknown 算术误 passed/重复 SKU 未复核两 RED→17 passed；多箱汇总通过但缺 package_count 规则 RED→18 passed。
5. 结构复用用例监视 configured_key，先明确失败“existing structure must not call model”→19 passed。
6. 浏览器有效 RED 为桌面/手机等待缺失审核面板超时。实现后桌面/手机 2 passed；追加手工匹配保存、版本按钮确认、重审，最终再次 2 passed。没有 mock API，真实 HTTP/PG/浏览器。

环境排错不计 RED：本机无 Bun、Playwright 缓存；使用已有 Edge 和容器 Bun build。pytest 清理用户后重新运行 initial_data；一次 API restart 后立即启动浏览器导致 502，服务恢复后重跑。初始 PNG 测试字节 CRC 无效改用已有真实 OCR 样本；未顺手修改上传错误处理。TypeScript `.at()` 超出现有 target 已改索引。生成 SDK 空白行末尾空格已按 runbook 清理。

## 验证命令与结果

- `... run --rm api uv run alembic upgrade head`：成功迁移 b10000000010→c12000000012。
- `... run --rm api uv run pytest tests/domain/test_audits.py -q`：最终 19 passed，1 个既有 anyio/pytest 弃用警告。
- `... run --rm api uv run pytest -q --tb=short`：最终 521 passed，1 warning，94.01s。此前完整回归 516/519 passed 后按新增修复再次运行。
- `... run --rm worker-tests uv run --frozen pytest -q -p no:cacheprovider`：41 passed，8 warnings，116.44s，包含真实中文/英文/表格/多页/EXIF OCR，使用已初始化 cache，无模型重新下载。
- `... build frontend`：成功，容器实际执行 `bun install --frozen-lockfile`、`bun run build`（tsc + Vite）。没有改锁文件。
- `PLAYWRIGHT_EXECUTABLE_PATH='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'`、`PLAYWRIGHT_BASE_URL=http://127.0.0.1:18010`；`node node_modules/@playwright/test/cli.js test -c frontend/playwright.config.ts frontend/tests/audits.spec.ts --project chromium --no-deps --workers 1 --reporter line --timeout 30000`：桌面/手机 2 passed。覆盖登录、上传、unknown、修订、旧报告、人工匹配版本确认、重审、admin 404、44px/16px。
- 定向 `ruff check app/domain/audits app/api/routes/audits.py tests/domain/test_audits.py` 及 `git diff --check`：清理导入/格式/生成空格后通过。

## 自审、保留风险与验收限制

- 未调用真实模型，未绕过密钥/授权。Task11 真实付费选择基线 blocked；自动 ≥95%、独立冻结图文可判定差异全检出和正常零误报仍未实测，needs_review 不算命中。Excel 冻结集完整验收待 Task14。
- PDF 目前页定位和 bbox 坐标文本，不具备 PDF 页图形 bbox 叠加；source 8.3 保持未勾。无编码模型建议没有实现真实模型调用，8.1 保持未勾。8.2/8.5/8.6 保留未勾，不将本地规则测试解释为全阶段验收。
- 不兼容件/箱在无显式可验证换算关系时 needs_review；尚无专用 pieces-per-carton 人工映射编辑。当前 UI 字段名使用 schema 名称，复杂修订的交互仍较基础。
- 审核按场景输出每单证对任务基准，独立算术始终执行；没有监管合规结论。跨单据缺失/不可比不会返回伪通过。
- 历史匹配确认版本在当前 ItemMatch 保留；AuditRun 已绑定版本，历史审核不删除。当前没有通用 PendingChange、撤销人工匹配或删除历史入口；修订提取后可重新关联。
- 既有 PNG CRC 异常可从上传验证边界冒泡为 500，是本次测试发现的相邻旧问题，本任务未改动。
- 只 source 3.3 与 8.4 勾为已交付。独立 review 尚未进行，由控制器按请求另派。此报告与任务代码同提交，提交 SHA 见最终返回及 git log。


## Fixround1 工作记录（BASE 190d4e6）

独立实施，不派子代理；原 finding 全文取自 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-12-review-result.md`。根目录不存在同名 review/brief，已读取实际交接目录及权威 document-audit spec。

第一批：1–6、7 的证据身份基础。真实 Task11 完整结构历史、unknown SKU/unit/package、重复且额外 SKU、expected_days 与真实商品修改、件/pcs、明确单箱 allocation 换算、raw 重归一化和字段 422：首次 9 failed / 18 passed，修复后 27 passed。旧测试 EXTRA 原先 unknown，不足以声称可判定，调整为有证据的 EXTRA；新增单位测试按 SKU 找目标，避免 UUID 排序选择错商品。复用既有 normalize_value/convert_quantity，不猜箱比。报告与匹配共用业务签名，旧确认保留，失效后可替代。证据记录 document_id/field_path/raw/normalized/unit。

验证：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run pytest tests/domain/test_audits.py tests/integration/test_model_boundary.py -q --tb=short` → 88 passed, 1 existing warning, 31.52s。后续建议调用/PDF/UI及完整回归尚在实施，不据此宣称全部完成。共享 DB 套件串行，无真实付费请求。


第二批：模型建议 POST `/audits/documents/{id}/suggestions`，复用既有 Task10 预算和 Task11 固定 provider HTTP 边界。七项新测试缺失接口 RED → 7 passed；连同原审核及模型边界 95 passed, 1 warning, 31.79s。建议保存 `method=model/confirmed=false/rationale`，不改任务值，不自动确认。无配置/授权 503，预算暂停 503，旧输入/重复派发 409；超时用量 uncertain 不释放。权限、凭证和业务输入在预算提交后及网络返回后复查。均为替身协议验证，不声称真实建议质量。

## 新增 Important：跨单证原件身份最小修复（2026-12-11）

BASE `94e7c5c4a68fd0c2b33635927a9d5115abeb68fd`。独立实施，无子代理。先读报告头部及实际位于 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-12-deadlock-review-result.md` 的新增 Important 原文（根目录无同名评审文件）。本节仅更新该 UI 身份问题的本地修复证据，不覆盖头部历史结论；真实授权/配置/独立冻结集验收仍 **BLOCKED**，独立 scoped review 由控制器另派。

范围：仅 `AuditPanel.tsx` 问题证据定位入口为 `EvidenceViewer` 增加 `key={findingEvidence.documentId}`。跨 documentId 时卸载旧 viewer 和 PDF canvas，执行既有下载清理与 URL revoke，再创建空 URL 状态的新 viewer；B 原件未返回前不渲染任何旧原件或 bbox。编辑入口的 viewer 已处于按 document.id 区分的父树，不需要修改。未改锁、后端、原 finding 1–6/8/Minor10、依赖或通用抽象。先查询 GitHub `https://api.github.com/repos/facebook/react`（返回 react/react），复用已安装 React 的身份机制，无新增依赖。

浏览器回归追加至现有 `frontend/tests/audits.spec.ts`，桌面和手机均执行：真实上传两个不同 documentId 的 A/B，图片分别为现有 1400px 原件和浏览器生成的 80px PNG；PDF B 从真实双页 PDF 以等字节长度修改 MediaBox 为 600px，A 保持 700px，两者均定位第 2 页。仅向对应测试 job 写入确定性 OCR fixture，经真实修订/审核 API 和实际 finding 按钮操作。先显示 B 缓存证据，再显示 A，拦截并挂起下一次 B 原件下载；确认 B metadata 已显示，断言等待期 img/canvas 和 bbox overlay 均不存在，释放后核对 B 图片 naturalWidth/PDF canvas width、bbox x=30、PDF 非空像素。断言用户可见行为，不读取 key；同一用例保留原 audits 修订、匹配、历史、owner 及移动尺寸检查。

命令及实际输出（所有 Docker 命令限 `wm-test-task10`，未清 DB、未初始化管理员、未碰其他项目/卷、无真实模型请求）：

- RED（生产代码未修改）：设置 `PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`、`PLAYWRIGHT_BASE_URL=http://127.0.0.1:18010`；`node node_modules/@playwright/test/cli.js test -c frontend/playwright.config.ts frontend/tests/audits.spec.ts --project chromium --no-deps --workers 1 --reporter line --timeout 60000 -g 桌面` → **1 failed**，四项 soft assertion 明确失败：image/pdf 各自的 A 原件残留、B bbox 叠加，均 expected count 0 / received 1。PDF 同页码旧 canvas 实际残留。非环境失败。
- 正式 build：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml build frontend` → **成功，exit 0**，frozen install 缓存命中、`tsc -p tsconfig.build.json && vite build`，**2614 modules transformed，built in 811ms**。
- `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml up -d --no-deps --force-recreate frontend` → 成功。`docker inspect wm-test-task10-frontend-1 --format '{{.Image}}'` 与 `docker image inspect wm-test-task10-frontend --format '{{.Id}}'` 均为 `sha256:efe39651851f23e87dc8a629d3b66dba420e98d37b9db9e135bd7fd098eb1e4c`。
- GREEN：同上浏览器环境，`node node_modules/@playwright/test/cli.js test -c frontend/playwright.config.ts frontend/tests/audits.spec.ts --project chromium --no-deps --workers 1 --reporter line --timeout 60000` → **2 passed (26.0s)**，桌面/手机整套及新增图片/PDF 回归均通过，无重试。仅 Node 既有 NO_COLOR/FORCE_COLOR 提示。
- `git diff --check` → 通过。后端未修改，按本轮范围未重复 backend 541 或 worker 套件；既有结果仅保留为历史证据。

自审：生产 diff 仅一处文档身份 key，测试四个等待期断言在 RED 全部失败、GREEN 全部通过；确认原件 B 的实际尺寸和 PDF 像素，避免只验证组件属性。跨文档 remount 同时清除旧 URL 和同页码 PDF canvas，不将 URL revoke 当作隐藏旧画面的保证。未顺手处理相邻问题。只提交相关 UI、tests 和本报告，不修改原评审结论/source 验收；独立复审仍待控制器执行，fixture 不证明真实 OCR/模型准确率。
