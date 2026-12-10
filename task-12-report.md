# Fixround1 当前结论：BLOCKED，尚未完成交付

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
