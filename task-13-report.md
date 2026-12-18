# Task13 report

## Task13 fixround3（BASE 24bbc0b）

独立实施，无子代理、无模型调用。基线 `24bbc0bac1d108448f938c3101b56684476dd1f0`，初始工作树干净。根目录无 `task-13-rereview2-result.md`，已全文读取实际 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-13-rereview2-result.md` 和本根报告，未读巨型历史。共同遗漏是 openpyxl 按 Content Types 选择主 workbook，而安全检查固定读取 `xl/workbook.xml`。先查 GitHub 成熟 reader https://github.com/ericgazoni/openpyxl/blob/master/openpyxl/reader/excel.py ，再用本隔离 API 已安装版本的 `inspect.getsource` 核实 `_find_workbook_part`、`Manifest.find/findall`：按 XLTM/XLTX/XLSM/XLSX 优先级查 Override，同类型取第一项，无 Override 时可能使用 Default 主类型。

最小修复只在共享 `files.py` 增加22行：唯一标准 `/xl/workbook.xml` XLSX 主类型声明为必需；拒绝其他位置、其他受 reader 识别的主类型及主类型 Default。重复标准声明沿用原有重复 PartName 校验。Content Types 只接受标准 Types 根及标准直接 Override/Default 子项，拒绝 reader 会宽松读取的外来命名空间歧义；结构错误待有界元数据扫描后拒绝，保留既有资源预算优先级。没有通用 OOXML 规范器、没有新增 try/catch、没有改 parser/service、imports、事务或来源映射。内容类型→标准 workbook→标准 rels→真实 worksheets 的选择与实际 reader 对齐。

以下均为精确执行命令，DB 套件严格串行，统一仅操作 `.env.task10` 隔离项目；未读取该 env 内容或其他秘密，未操作其他容器/卷。

- TDD RED：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run pytest tests/integration/test_imports.py -q -k alternate_workbook` → **2 failed、77 deselected，0.68s**。真实 XLSX 保留标准三表，前置 alternate 主 workbook、独立 rels 指向 evil；先真实 load_workbook(read_only=True) 确认包裹 `_worksheet_path == xl/evil.xml` 并关闭，不迭代；far 十亿行/numeric oops 均触发预检 reader 入口失败哨兵，证明旧安全层漏检，没有危险遍历。
- 边界 RED：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run pytest tests/api/test_files.py -q -k ambiguous_main_workbook` → **4 failed、8 passed、110 deselected，0.61s**。失败为额外 XLSX/XLTX 主声明和 XLSX/XLTX Default，原有宏/缺主声明已拒绝。
- 首轮定向：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run pytest tests/integration/test_imports.py tests/api/test_files.py -q` → **200 passed、5 failed，33.80s**。失败全部是 `test_xml_resource_limits` 的 Content Types 参数：节点、深度、文本、单值、共享字符串超限因立即结构拒绝从413变422。改为记录结构错误，完成有界元数据检查再拒绝；没有放宽歧义文件策略。
- 最终定向同命令 → **213 passed，33.01s**。新增26项：两项真实 alternate+evil 预检拒绝及禁止确认/零订单；四种 reader 主类型×六种映射（额外、重复标准、替代、Default 新扩展、重复 xml Default、外来命名空间）。既有正常模板、冻结上传、关系边界和资源安全 tests 均通过。
- 共享变更后全 backend 仅一次：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml run --rm api uv run pytest -q` → **652 passed，102.51s，0 skipped**。仅既有 anyio `CallSpec2` 弃用警告；定向套件同一警告。
- 最终静态：`docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml exec -T api uv run ruff check app/domain/documents/files.py app/domain/imports tests/integration/test_imports.py tests/api/test_files.py` → **All checks passed**；`git diff --check` → **exit 0**。

UI/worker 未改，未重跑 build/browser 或 worker tests。真实模型及完整独立集、9.3/9.4 保持 pending。仅提交本轮共享 files、两份测试、runbook 和本报告；控制器负责独立 scoped review，本轮自查不冒充独立复审。若控制器仍发现相同遗漏，按用户三次规则停止并讨论根本方案，不停放缺陷或进入第四轮。兼容边界是固定 XLSX 模板，明确拒绝歧义/替代主 workbook，不承诺通用 Excel 兼容性。

## Task13 fixround2（BASE 5557cad）

本轮已修复，待控制器独立复审。独立实施，无子代理，无模型调用。根目录没有 `task-13-rereview1-result.md`，全文读取实际 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-13-rereview1-result.md` 及本报告；前两项共同遗漏为按文件夹前缀识别 worksheet，与 openpyxl 实际 relationship 目标不一致。第三项来源定位已独立通过，本轮未改 parser/service 或其映射。先查 GitHub 成熟 reader： https://github.com/ericgazoni/openpyxl/blob/master/openpyxl/reader/workbook.py ，沿用现有依赖与有界流式检查。

共享 files 修复：ZIP 声明结构检查后，先流式读取 Content Types、workbook、workbook rels，验证内部 worksheet relationship、唯一 ID/目标、真实 entry 和 worksheet 内容类型，再扫描其余部件。坐标、实际行数、numeric XML 检查按已验证目标执行，支持 `xl/custom-sheet.xml` 及规范相对/绝对目标，不以文件夹名为安全依据。拒绝点段、重复斜线、反斜线、百分号编码、scheme/query/fragment、ZIP 路径别名及缺失/重复/错类型元数据。全部 entry 仅读取一次，共享实际解压/XML/展开预算不重置；先记录数值编码错误并继续安全扫描，未增加大 try/catch。元数据不允许自引用为工作表。runbook 已记录兼容范围与拒绝策略。

所有数据库测试严格串行，统一命令前缀 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`，仅操作本隔离项目，未读取秘密或操作其他项目/卷。

- 真实 XLSX RED：移动 sheet2 到 `xl/custom-sheet.xml`，同步 rels/contenttypes。`run --rm api uv run pytest tests/integration/test_imports.py -q -k 'moved_sheet_far or moved_sheet_numeric'` → **2 failed**。十亿行触发 load_workbook 入口失败哨兵，未执行危险迭代；numeric `oops` 实际抛未捕获 ValueError。
- 初步 GREEN：`run --rm api uv run pytest tests/integration/test_imports.py -q -k moved_sheet` → **6 passed**，含绝对/相对目标、正反 ZIP 顺序及有效文件真实确认。
- 扩展回归首轮 **184 passed、3 failed**；三项为新测试夹具写死 XML `/>`，实际序列化有空格 ` />`，修正匹配后重跑。没有以该失败为由放宽产品校验。
- 定向最终：`run --rm api uv run pytest tests/integration/test_imports.py tests/api/test_files.py -q` → **187 passed，32.85s**。覆盖关系/内容类型/路径边界、移动部件后续 DTD、跨表共享展开预算及既有5000/5001边界、PG并发/原子性。其后将关系解析触发点移到第三份元数据读取结束处，确保仅含元数据的无效包也完成关系验证；最终全套覆盖该状态。
- backend 全套仅一次：`run --rm api uv run pytest -q` → **626 passed，101.56s，0 skipped**。仅既有 anyio CallSpec2 弃用警告。
- 最终静态：`exec -T api uv run ruff check app/domain/documents/files.py app/domain/imports tests/integration/test_imports.py tests/api/test_files.py` → All checks passed；`git diff --check` → 通过。

UI 未改，未重复 build/browser；worker 未改。source 未改，真实模型/完整独立集门槛及9.3/9.4不假勾。未运行真实模型、未遍历十亿行危险文件。只提交本轮共享 files、相关两份测试、runbook 和根报告；独立复审留给控制器，本轮自审不冒充独立 review。兼容边界：歧义 URI 明确422，不承诺通用 Excel 文件兼容性；标准模板和冻结既有调用方由本轮全套回归验证。

结果：DONE_WITH_CONCERNS。基线 `0844b71`，独立实施，无子代理，无真实模型请求。Task12 真实付费验收门槛不阻断本任务本地工作。source 仅勾选 9.1/9.2，9.3/9.4 未勾。

## 实现

固定 v1 三工作表、空模板与有效/无效合成示例，文本编号保前导零；字段必填、严格 Decimal、同 SKU 属性一致、重复关联与装箱汇总校验。复用 ShipmentInput、现有 create_shipment(commit_now=False) 与 ZIP/XML 流式防护；未改 shipment 事务边界或其调用方。公式在安全流式检查后由订单解析器定位至 sheet/row/field，始终不执行。原单证路径仍在流式阶段拒绝公式。

持久化 preflight 原件 hash、解析快照 hash、错误和重放结果。确认只收服务器 ID、禁止额外字段，按 owner→preflight 顺序写锁、再校验 active/首改/凭证/owner、原件及快照 hash、订单唯一性。所有任务及幂等结果同一 PG 事务；无部分提交。首改/active 检查先于结果重放；admin 无 owner 旁路。

UI 复用现有组件、白黑蓝及 lucide；有错误无确认按钮，换文件废弃旧预检，pending 禁止换文件，提交变量捕获当前服务器 ID。沿用 44px/16px、transform/opacity 150–200ms 与 reduced-motion。OpenAPI 从最新常驻 API 导出，运行已安装 @hey-api/openapi-ts 生成；只对生成器产生的空白行执行机械尾空格清理，无手写客户端逻辑。

## 查源与验证记录

先读取 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-13-brief.md`、global-context，再读取权威 design §4、tasks 9.1/9.2 和 shipment-management spec；未读全计划或巨型历史。GitHub API 查询成熟 openpyxl reader： https://github.com/ericgazoni/openpyxl/blob/master/openpyxl/reader/excel.py 。采用已安装 openpyxl read_only=True/data_only=False/keep_links=False 和现有安全检查，不引入通用导入器或依赖。

下列 compose 命令统一前缀 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`，仅操作本隔离项目。

- RED：`run --rm api uv run pytest tests/integration/test_imports.py -x -q`，1 failed，缺少 app.domain.imports（指定未实现接口；DB 正常）。
- 实现初跑定位 openpyxl 拒绝无扩展名服务器路径；改为随机 .xlsx 后 GREEN：27 passed；补 API/布局/故障中断等后 35 passed。
- 迁移：`run --rm api uv run alembic upgrade head`，成功 c12000000012→d13000000013。
- 后端全量仅一次：`run --rm api uv run pytest -q`，577 passed，101.56s，0 skip；1 个既有 anyio 对 pytest CallSpec2 的弃用警告。未运行真实模型。
- 最终任务测试：`run --rm api uv run pytest tests/integration/test_imports.py -q`，36 passed，3.04s。同预检并发、不同预检竞争使用真实 PG 两独立 Session、ThreadPoolExecutor 和 Barrier；均有 timeout，验证同批 IDs 或一个成功另 409、总行数不多建。覆盖普通/admin 跨 owner 404、重放、原件替换、snapshot 篡改、后续行冲突及中途异常零提交。
- 静态：`exec -T api uv run ruff check app/domain/imports app/api/routes/imports.py tests/integration/test_imports.py`，All checks passed。
- UI RED：新 imports.spec.ts 在旧正式前端手机用例登录成功后，缺少导入面板/下载按钮而失败；桌面首次登录因测试清库后管理员初始化时序失败，未把该环境失败记作功能 RED。
- 生成：下载 `/api/v1/openapi.json` 至 ignored frontend/openapi.json；在 frontend 执行 `node ../node_modules/@hey-api/openapi-ts/bin/run.js` 成功。
- 正式构建：`build frontend`，Dockerfile 内 `bun run build`（tsc + Vite）成功，新正式镜像已 `up -d --no-deps frontend`。
- 后端结束清用户后先 `exec -T api uv run python app/initial_data.py`，浏览器 `PLAYWRIGHT_BASE_URL=http://127.0.0.1:18010`、`PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`，`node node_modules/@playwright/test/cli.js test -c frontend/playwright.config.ts frontend/tests/imports.spec.ts --project chromium --no-deps --workers 1`。最终桌面/390px 手机 reduced-motion：2 passed，5.8s。覆盖下载、无效行、0 订单、换文件清错误、预检/确认 pending 禁止换文件、两订单各两箱、刷新及任务详情、无横向溢出、44px/16px。

## 自审与边界

检查所有新增路由注册、metadata、迁移链、服务调用方、owner 唯一约束与锁顺序。确认不先持有 shipment FOR SHARE 再升级 owner；已有 create_shipment 内部 flush 不 commit，批事务不需要重构。错误向调用边界冒泡，文件 finally 只清理未持久化原件，不返回假成功。

已通过的全量后仅整理导入顺序并增加任务/浏览器断言，相关测试重新通过，无产品语义修改。worker 无变更，不重跑其全套。未触碰其他容器、卷或秘密；API 已 restart 使用当前挂载代码，DB/API healthy，frontend 新镜像常驻 http://127.0.0.1:18010 。

保留关注：真实模型/完整 Excel 独立集未授权未执行，9.4 不能宣称完成；预检文件保留于 uploads，无本任务之外的自动清理。既有第三方 pytest 弃用警告尚存。控制器按用户要求另派独立 review，本实施没有自派 reviewer。没有已知停放的功能缺陷。

## Task13 fixround1（BASE 7f87d72）

独立实施，无子代理。全文读取本目录 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-13-review-result.md` 三项 Important、同目录 brief 和根报告；未读巨型历史或全计划。根目录不存在用户连写的 `task-13-review-result.md3Important`，已定位实际评审文件。先查 GitHub openpyxl 成熟 reader（https://github.com/ericgazoni/openpyxl/blob/master/openpyxl/reader/worksheet.py），再检查已安装 openpyxl WorkSheetParser.parse_cell，沿用现有安全流式检查和依赖，没有引入新库。

修复范围：
- 共享 WorkbookXML 对显式/隐式 row、cell、dimension 限制行坐标100000、列坐标1024及跨表累计最大行×最大列2000000预算，feed 阶段即拒绝，空行也检查。实际数据5000限制独立保留；订单每表两行模板/表头、普通单证一行。合理6000空行和10000行格式空白通过。
- 流式单元格结束处仅捕获数值/布尔/共享字符串整数/日期解码的 ValueError、OverflowError，保存首个编码错误位置；继续完成所有安全检查后通过 workbook relationships 解析真实表名，再由订单文件边界返回定位错误。没有包围业务代码的宽泛异常处理；RuntimeError 注入测试证明编程错误冒泡。
- 保存包裹、唯一商品、每条 allocation 的来源行，按 ShipmentInput issue.loc 的集合、索引和字段映射具体 sheet/row/中文字段。无装箱包裹实际第7行定位为包裹/7/包裹号；最终真实校验器的 package/item/allocation 数量与引用错误均覆盖。

下列命令统一前缀 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`，真实PG测试严格串行，未调用真实模型，未操作其他项目容器/卷或读取秘密。

- TDD RED：`run --rm api uv run pytest tests/integration/test_imports.py -q -k 'sparse_far or malformed_cell or unpacked_package or reasonable_blank or programming_error'` → 9 failed、2 passed。4种恶意坐标/展开测试在 load_workbook 入口用失败哨兵拦截，证明旧代码提前拒绝缺失，未执行耗尽遍历；4种 n/b/d 畸形值抛解码异常；未装箱包裹错误定位订单行。
- GREEN 初轮：`run --rm api uv run pytest tests/integration/test_imports.py tests/api/test_files.py -q` → 148 passed，32.04s。
- 补5000/5001精确边界时对旧宽限逻辑做回退验证：`run --rm api uv run pytest tests/api/test_files.py -q -k shipment_actual` → 1 failed、1 passed（5001未拒绝），随后恢复严格5000实现。新增共享 feed/累计预算/隐式列检查 → 8 passed。静态检查初跑发现导入排序及3个测试未用参数，已修正，无产品逻辑失败。
- 最终定向：`run --rm api uv run pytest tests/integration/test_imports.py tests/api/test_files.py -q` → **161 passed**，32.64s，覆盖既有上传安全全部测试及PG并发/原子性。
- 最终静态：`exec -T api uv run ruff check app/domain/documents/files.py app/domain/imports/parser.py app/domain/imports/service.py tests/integration/test_imports.py tests/api/test_files.py` → All checks passed；`git diff --check` → 通过。
- 共享函数变动后 backend 全套仅一次：`run --rm api uv run pytest -q` → **600 passed**，102.20s，0 skipped，覆盖 audits 及冻结Excel既有调用方。仅1个既有 anyio CallSpec2 弃用警告。

自审：核对 validate_file/check_xlsx 所有调用方、ZIP顺序无关的关系映射、跨表预算不会在 part 重置、空/隐式坐标参与预算、实际非空行不与坐标混算、错误预检禁止确认及无订单写入。只暂存本轮三个生产文件、两个测试文件、runbook和本报告。UI未改，按要求未重复build/browser；worker未改不重跑。没有真实模型或完整独立集验收结论。资源策略是明确支持边界，异常宽/远表会413，不能当通用Excel兼容性承诺；已写入runbook。独立 scoped review 由控制器另行执行，本轮不自派reviewer、不将自审冒充独立review。
