# Task5 实施报告

BASE d682305。独立实施、自审，无子代理。权威：shipping-quotes/spec.md、design 第5节及同目录 brief/global-context。复用既有 FastAPI/SQLModel/shadcn/TanStack，无新增依赖。GitHub git 连接 reset 后，固定上游 commit 的 GitHub API HTTP 200，未更换来源。

## 实现与口径

- 三渠道精确使用55/22/5、75/28/8、110/38/10及6000/6000/5000、逐包计费重/最长边/三边和限制。Decimal 局部精度100，0.5kg ROUND_CEILING、每包金额ROUND_HALF_UP到分，整票汇总。经济60+126=186。超限整票排除，时效上限过滤，总价/时效上限/稳定ID排序，无符合不兜底，unsupported线路货类422。USD货值不转换，报价CNY，不依赖审核完成。
- QuoteSnapshot保存完整服务器输入、任务版本、报价输入版本、签名、规则版本、逐包算术与整票金额。独立quote_version只随实际报价依赖改变递增；签名规范化Decimal和包裹排序。名称、商品内容/数量、贸易条款、显示编号等不无意义失效；改重再改回也不会复活历史。source3.3只完成quote部分，audit仍待后续。
- 读取沿用Task3 FOR SHARE一致性；创建/选择/修改按User→Shipment锁顺序。服务自行验证actor/owner，管理员无旁路，跨owner404、旧版本409。QuoteSelection以shipment主键保证整票唯一当前渠道；QuoteSelectionHistory追加保留选择历史。报价计算不可变，历史选择只在读取时计算是否失效，无真实交易/物流/模型。
- 新增两个顺序Alembic迁移及metadata，未修改旧迁移。API提供创建、历史明细、整票选择。客户端从真实app.openapi自动生成，仅清除生成器行尾空白。关联旧测试排除新增只读quote_version，不放宽输入extra=forbid。
- 中文shadcn卡片/表格显示逐包依据、费用、推荐和排除理由、历史过期。持续模拟/CNY/规则/输入版本；只transform/opacity，200ms入场/180ms筛选离场/150ms反馈、44px/16px、reduce降级。筛选为展示过滤，不更改服务器期望。runbook含费率及操作限制。

## 真实命令与结果

以下 C=`docker compose --env-file .env.task5 -p wm-test-task5 -f compose.test.yml`。只新建此项目，端口18005；ignored .env.task5从已有测试env复制改端口，未输出secret，未动其他项目或删卷。日志保留本目录ignored，不提交含测试fixture repr的原始失败日志。

1. `C up -d db`，`C run --rm api uv run --frozen alembic upgrade head`：新库完整迁移至e3b681aa901c；随后两次升级至f591b2d390ac、f591b2d390ad成功。
2. 算法/服务RED：`C run --rm api uv run --frozen pytest tests/domain/test_quotes.py -q` →13 failed（缺失quotes模块），日志task-5-red.log。中间1 failed/12 passed暴露ShipmentView allocation.sku不能当输入，明确转换DTO后26 passed。
3. browser RED：初始化管理员并运行下面browser命令限定frontend/tests/quotes.spec.ts →2 failed，缺少模拟报价region（task-5-browser-red.log）。第一次登录400来自pytest已清理管理员，是环境失败，不作RED证据。
4. 自审历史选择RED：同pytest →1 failed/29 passed（新选择后旧selection为None），追加选择历史表和服务后全套175 passed。精确签名RED：重命名显示编号不应失效测试 →1 failed/31 passed（task-5-signature-red.log），排除reference后通过。
5. 最终后端：`C run --rm api uv run --frozen pytest -q` →177 passed，1 AnyIO旧弃用warning，18.94s（task-5-final-backend.log）。含32项报价测试：算法/尺寸等于和超过、进位、同价/无符合/unsupported/必填/USD、持久化输入、owner/API/409、规则失效、改回不复活、无关编辑、两连接选择竞争、改重与选择竞争。新增后两项是覆盖已有行为，首次运行通过，不伪称RED。
6. `C build frontend`、`C build api`均成功。`docker run --rm --mount 'type=bind,source=D:/Users/zoran/PycharmProjects/wm-agent-implementation,target=/app' -w /app/frontend oven/bun:1 bun run build` →tsc及vite成功（task-5-final-build.log，6.98s）。生成客户端同容器执行bun run generate-client成功。
7. browser：`C run --rm api uv run --frozen python -m app.initial_data`后重启常驻API。设置PLAYWRIGHT_BASE_URL=http://127.0.0.1:18005、PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe，运行 `node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts --project chromium --no-deps --reporter line --workers 1`。报价单文件2 passed(6.6s)。完整最终结果见下补记。
8. 诚实记录中间失败：常驻API仍加载旧代码，浏览器2 failed，重启后通过；一次全套browser与追加pytest重叠导致账号清理、6 failed/8 passed，未计通过；串行再跑12 passed/2 failed，旧shipments测试将quote_version回传导致422，仅改该测试字段解构后重新跑。未降低业务断言或用mock替代API。
9. Ruff精确检查quotes域/routes/test_quotes：All checks passed；Biome检查QuotePanel/quotes.spec：无错误。git diff --check通过。已知AnyIO及initial_data旧lint只记录，不做无关修复；NO_COLOR/FORCE_COLOR及Windows换行警告不影响结果。

## 自审

按完整brief/spec逐项检查费率、逐包不合并、Decimal上限、过滤/排序、owner、User→Shipment锁顺序、规则与精确输入失效、持久化快照和历史。修复历史选择丢失和reference过度失效，均有真实RED→GREEN；关联回归只调整新增响应字段。作者自审弱于独立review，本次不声称前四任务review覆盖Task5。

裁定：expected_version是快照input_version而非所有修改都递增的shipment.version，否则收件人名称编辑会无意义拒绝有效报价；服务额外核对精确签名和规则版本。包裹UUID属于快照对应关系依赖，显示编号不属于计费依赖。历史选项展示“原整票方案已过期”也包括被其他快照方案替代，整票当前选择仍仅一个。只保留本地演示边界，真实交易/审核/物流/模型不在此任务。没有已知未解决阻塞。

最终浏览器补记：上述完整命令 → 14 passed (41.7s)，task-5-final-browser2.log；桌面/移动报价2项与原12项全部通过。最终build、相关Ruff/Biome和diff检查均通过。Task5完成，待controller独立review。
