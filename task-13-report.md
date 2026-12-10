# Task13 report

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
