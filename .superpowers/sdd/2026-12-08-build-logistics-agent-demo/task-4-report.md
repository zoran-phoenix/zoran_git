# Task4 实施报告

状态：DONE，等待 controller 独立 review。BASE：e280673。独立实施，未使用子代理。

## 范围与接口

读取同目录 task-4-brief.md、global-context.md、Task3 report 末尾，以及源 specs/tasks/runbook。根目录初次读取失败后定位至本目录，无业务代码提前修改。GitHub 固定上游 commit API HTTP 200，复用现有 FastAPI/SQLModel/shadcn/TanStack，不新增依赖。

- `copy_case(session, actor, case_id) -> ShipmentView` 只接受 small-parcel；固定路径读取合成 JSON，先用 ShipmentInput 解析，再重建商品/包裹/allocation UUID 并重映射引用。订单引用 SYNTHETIC-UUID，任务 UUID、owner、version 和 Decimal 校验由 Task3 create_shipment 管理。
- `POST /api/v1/shipments/cases/{case_id}/copy` 返回 201，无请求体；BusinessUser 认证与服务端 owner。未知 ID 404，路径不参与文件拼接。
- CasePicker 明确标注合成，成功进入详情。继承 shipment CSS 与 exitShipment：白黑蓝、44px、16px，200ms 入场/180ms 离场，按钮150ms transform/opacity，reduced-motion 关闭非必要动画。请求期间禁用按钮，错误显示可重试。OpenAPI 客户端真实生成，清除生成器空行尾空格。
- 镜像 COPY samples/cases，测试栈 ro 挂载原件；不写源，不缓存可变对象。
- 边界裁定（用户明确授权）：无文件/文档、轨迹、demo_now 实体，本次不建立虚假空模型；Task6/7/12 加入真实实体后补复制与隔离测试。源 3.4 完整勾选，3.3、5.3 及其他未来任务不勾选。

## 环境与命令证据

以下 C = `docker compose --env-file .env.task4 -p wm-test-task4 -f compose.test.yml`。新建 wm-test-task4 网络、DB/uploads 卷，端口18004。`.env.task4` 经 git check-ignore 确认忽略，未输出凭据；其他项目未停止、改配置或删卷。使用现成 runbook 命令，仅替换 env/project/port。所有 pytest 与 browser 顺序运行。

1. `C up -d --wait db`：新库 healthy。`C run --rm api uv run --frozen alembic upgrade head`：空库迁移至 e3b681aa901c。
2. RED：`C run --rm api uv run --frozen pytest tests/domain/test_cases.py -q`：6 failed，5个缺失 cases 接口，API 实际404而期望401。fixture 已在真实 PostgreSQL 创建账号；不是环境失败。原始日志 task-4-red.log（ignored，含 pytest fixture repr 的临时认证信息，不提交）。
3. 浏览器 RED：先初始化管理员，使用 Task3 已构建前端作为原始基线（只给镜像加 task4 tag），`C up -d --wait api frontend`。设置 PLAYWRIGHT_BASE_URL=http://127.0.0.1:18004、PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe，运行 `node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts frontend/tests/cases.spec.ts --project chromium --no-deps --reporter line --workers 1`：2 failed，桌面和移动端缺少合成标识。日志 task-4-browser-red.log。
4. GREEN 同一 cases pytest：6 passed；测试真实 A/B 用户加同用户再次复制，所有层级 UUID不相交、引用正确、金额20.10、版本1；A修改版本2后B完全不变、新Session读取相同、源SHA256不变。参数化非法案例ID；API覆盖未登录、owner、管理员/另一用户不可读取、各自复制、强制改密与停用。
5. `C run --rm api uv run --frozen pytest -q`：145 passed, 1 warning in 18.11s。整理 fixture 引入后再次全套：145 passed, 1 warning in 19.50s。无 skip。Ruff 对 cases.py/routes/test_cases.py：All checks passed。
6. 真实 app.openapi 导出至 ignored frontend/openapi.json；`docker run --rm --mount "type=bind,source=.,target=/app" -w /app/frontend oven/bun:1 bun run generate-client`：成功生成。首次向 tests ro 挂载导出失败，改用stdout导出，没有放宽挂载权限。
7. `C build api frontend`：两个镜像 Built，前端实际执行 tsc -p tsconfig.build.json && vite build，2604 modules，exit0。日志 task-4-build.log。
8. pytest后 `C run --rm api uv run --frozen python -m app.initial_data`，`C up -d --wait api frontend`。上述 browser 命令去掉文件限定跑全部：10 passed (29.4s)，包括 identity/shipments/sidebar/cases。日志 task-4-browser-green.log。随后加真实 computedStyle/Web Animation 观察断言，再跑 cases：2 passed (5.8s)，验证44px、16px、只transform/opacity、reduced-motion无入/离场动画；无响应mock。
9. 停启前后真实API检查（本目录 ignored task4-restart.cjs）：`node .superpowers/sdd/2026-12-08-build-logistics-agent-demo/task4-restart.cjs before` 创建普通账号、真实改密登录并复制，保存原响应及源hash到ignored状态文件；输出 before: real API persistence/source checks passed。`C down`（无-v）→ `C up -d --wait` → 同脚本 after：原用户会话GET与停机前响应deepEqual，重新复制201且新UUID，源hash一致；输出 after: real API persistence/source checks passed。仅 task4 容器/网络重建，卷未删。服务最后保留运行于18004。
10. 最终源码 build：`docker run --rm --mount "type=bind,source=.,target=/app" -w /app/frontend oven/bun:1 bun run build`：tsc与vite成功，2604 modules，built in5.56s。
11. `C config --quiet` exit0；`C ps` API/DB healthy，frontend仅127.0.0.1:18004。`python -B -m unittest discover -s tests -p test_logistics_plan.py -v`：3 passed；`openspec validate build-logistics-agent-demo --strict`：valid；`git diff --check` exit0。

## 自审与异常记录

逐项检查brief：接口、真实DB/API/browser RED→GREEN、独立UUID/引用/owner、源hash、A/B修改隔离、重复复制、持久化、合成标识、构建与回归均有证据。自审没有发现需阻断的问题；未宣称独立review。原始失败时pytest打印临时JWT，日志留在ignored目录，不交付这些认证日志。

环境异常均已解决，未达到同一阻塞三次：最初误将首次镜像构建未结束视为命令完成，启动另一次相同镜像构建造成image already exists，等待迁移完成后顺序重跑得到有效RED；一次导出写入ro目录被拒绝后改用stdout；Ruff fixture引入提示后改pytest_plugins并清理空行；PowerShell Set-Content -NoNewline参数不可用，改用.NET WriteAllText清理生成器尾空白。没有把这些环境错误充作RED。

遗留已知警告：AnyIO CallSpec2/pytest10弃用、Playwright NO_COLOR/FORCE_COLOR、Windows LF/CRLF提示。未执行真实OCR/模型/报价轨迹验收，当前任务无这些实体或付费调用。复制POST本身不承诺跨网络重试幂等，每次成功请求产生一个独立副本。独立review由controller执行。

提交：`feat: copy isolated synthetic shipment cases`；报告随同提交。提交前检查作者与暂存diff/check，提交后以git log核对hash与作者。

## Task4 review P2 修复（2026-12-09）

状态：DONE。修复 BASE `ace3b33`，独立执行，无子代理。本节覆盖本次修复；上文 145 backend passed 是历史结果，本次 UI-only 按要求不重复运行后端套件。

先读取 task-4-review-result.md、report、brief，核对 CasePicker 唯一调用方及 exitShipment 所有调用方。GitHub TanStack/query HEAD 经 curl.exe 得到 HTTP 200，沿用已安装 React/TanStack 设计，没有新依赖。首次 Invoke-WebRequest transport EOF 后改用 curl 成功。

根因：创建模式按钮在 copy pending 时仍 enabled，离场后卸载 CasePicker；mutation 的 onSuccess 随后用非空断言将 null 交给 exitShipment。默认动效访问 dataset 失败，数据库已提交但导航丢失。改动仅限 CasePicker、shipment 列表路由、案例 browser 测试与本报告：onMutate 通知父组件锁定创建按钮，onError 解锁且保留原错误提示，成功保持锁定直到导航；组件 ref 存在时使用原动画，不存在时直接 onCopied 交付真实结果。未修改 exitShipment 或其他业务，未增加非空断言或 catch 吞错。

浏览器门闩先 route.fetch({ maxRetries: 0 }) 请求真实 API、确认 201，再等待测试主动放行，route.fulfill({ response: real }) 原样交付真实响应。等待期间通过真实认证 GET 验证新用户数据库仅有一条副本；点击创建按钮后验证原 elementHandle 仍 isConnected、创建 form 不存在；另一个场景通过真实侧栏导航卸载组件。放行后验证 saved.id 与数据库一致、URL 为对应详情、订单引用可见、pageerror 为空、数据库列表与放行前 deepEqual。保留刷新、第二次复制独立性、编辑隔离和动效断言。

### 本次真实命令与输出

所有 compose 均为 `docker compose --env-file .env.task4 -p wm-test-task4 -f compose.test.yml`，仅操作 frontend；入口 http://127.0.0.1:18004。Playwright 环境：`PLAYWRIGHT_BASE_URL=http://127.0.0.1:18004`、`PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`。

- RED（生产源码未改、旧 frontend）：`node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts frontend/tests/cases.spec.ts --project chromium --no-deps --reporter line --workers 1` → exit1，`4 failed`。有效断言包括桌面创建按钮 Expected disabled / Received enabled、桌面主动离开后 Expected shipment URL / Received `/`，手机切模式 Expected isConnected true / Received false，form Expected 0 / Received 1。日志 `task-4-race-red.log`。其中手机离开页面的失败为测试未展开侧栏造成的超时，不计有效 RED；修正为先点侧栏 trigger 后，在旧 frontend 单跑 `--grep '离开页面.*手机'` 得到 `1 passed (2.2s)`（`task-4-race-red-mobile.log`）。reduced-motion 原本跳过 DOM 访问，不能把该场景宣称为旧代码失败。
- 修复后 `C build frontend` → exit0，`frontend Built`，内部执行 tsc + vite（`task-4-race-build.log`）；`C up -d --wait --no-deps frontend` → frontend Recreated / Healthy。没有重建或重启 API/DB。
- 同一 cases browser 命令 → exit0，`4 passed (12.0s)`（`task-4-race-green.log`），覆盖桌面 normal motion、390×844 手机 reduced-motion，各自切模式与主动卸载。
- 最终相关回归：`node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts frontend/tests/cases.spec.ts frontend/tests/shipments.spec.ts --project chromium --no-deps --reporter line --workers 1` → exit0，`6 passed (21.2s)`（`task-4-race-final-browser.log`）。
- 最终源码构建：`docker run --rm --mount 'type=bind,source=D:/Users/zoran/PycharmProjects/wm-agent-implementation,target=/app' -w /app/frontend oven/bun:1 bun run build` → exit0，`tsc -p tsconfig.build.json && vite build`、`2604 modules transformed`、`built in 5.44s`（`task-4-race-final-build.log`）。
- 本机 biome 缺少 cli-win32-x64，未将失败计作验证成功；改用已有 oven/bun:1 的 `bunx biome format --write` 精确格式化三个相关文件，exit0。测试循环改用参数组合避免整段缩进 diff。`git diff --check` exit0，仅 Windows LF/CRLF 提示。

### 本次自审

确认 pending 锁及成功离场期间锁均持续生效；失败仍由原 CasePicker alert 呈现，不把成功回调异常吞成假成功。ref 随卸载归 null 时仍交付同一 saved 结果并导航，无 DOM 查询非空断言。有效 RED 在生产改动前获得，最终 browser/build 均有新输出；未声称独立 reviewer 复审通过。仅精确 stage 上述四个文件并提交 `fix: guard pending case copy mode transitions`。作者核对为现有 zoran，未覆盖身份。`.env.task4` 保持 ignored；未输出密钥，未动其他项目或删除卷。现存 NO_COLOR/FORCE_COLOR 与 LF/CRLF 警告不影响验证。POST 仍为每次成功请求生成独立副本，不新增网络重试幂等承诺。
