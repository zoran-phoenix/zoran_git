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


## Fixround1

2026-12-09，独立执行，无子代理。BASE/验证时源码 HEAD：`eeeba323bf0f5d2487e4ad85b32ff23ed1f2d5fa`；开始时 `git status --short` 为空。验证运行时 dirty 仅 ` M backend/tests/domain/test_quotes.py`，之后才追加本报告。生产代码无最终 diff；不改 DTO 范围、规则或 UI。GitHub 复核既有成熟上游 fastapi/full-stack-fastapi-template 固定 commit `a79cf1cd4c4b3884b24a9361844726736ae423fb`（GitHub API HEAD HTTP 200），沿用现有 pytest/SQLModel 实体与 fixture，无新增依赖。

### 两项 P2 的有效覆盖

1. 拆开 `test_obsolete_rule_remains_stale` 与 `test_weight_change_and_revert_never_revive_snapshot`。后者创建当前 RULE_VERSION 快照，初始有效且可选择；改重、还原后分别核对 quote_version=2/3、当前规则未变、旧快照及历史选择 stale、选择 HTTPException 409。选择传当前版本 2/3，避免 expected_version 不匹配掩盖 stale 检查；还原输入签名等于原快照，只有单调版本能阻止复活。
2. 新增 14 个 DTO 合法报价参数例：Positive 的 gt=0、24 位数字/8 位小数对应最小 `0.00000001`、最大 `9999999999999999.99999999`；先 `ShipmentInput.model_validate` 再真实 `calculate_quotes`。覆盖三渠道最小重量、0.5 与其上一个最小刻度、20/30kg 等于及超一最小刻度、三个最大尺寸相乘。独立字面量断言计费重/包费用；极值预期使用 Python Fraction 整数有理数另行核算，未调用生产计算 helper。检验无 Decimal overflow/非有限数、最大乘积的精确 0.5kg 向上进位、单包三项超限导致整票不可用/无推荐，另一包仍有效且费用仍纳入逐包总和。大数求和断言局部精度100，避免测试自身默认28位截断。新增极值首次绿，未声称原实现存在 bug。

### 真实命令、输出与恢复

C=`docker compose --env-file .env.task5 -p wm-test-task5 -f compose.test.yml`，仅此项目，现有 frontend 映射 `127.0.0.1:18005->80/tcp`。未读取/输出 secret，未操作其他项目或卷。

- 首次 `C run --rm api uv run --frozen pytest tests/domain/test_quotes.py -q`：`47 passed, 1 warning in 0.91s`，exit 0。新测试先行，无生产修补。
- 版本 mutation：仅临时删除 snapshot_view 中 `snapshot.input_version != shipment.quote_version` 的 OR 条件；运行 `C run --rm api uv run --frozen pytest tests/domain/test_quotes.py::test_weight_change_and_revert_never_revive_snapshot -q --tb=short`。真实输出：`assert historical.stale` / `AssertionError: assert False`，`1 failed, 1 warning in 0.48s`，exit 1。故还原后断言确实能抓住版本失效判断缺失，不受 obsolete 条件遮蔽。
- 选择 mutation：恢复后，另将 `if current.stale or expected_version != shipment.quote_version:` 临时改为仅检查 expected_version；同一命令真实输出 `Failed: DID NOT RAISE HTTPException`，`1 failed, 1 warning in 0.42s`，exit 1。
- 两次均在 finally 恢复原始 bytes，恢复 SHA256 均为 `ec1f8bf49c761cde3259a067f465432b14b12d719b51760d300cf356763b5b9c`；随后 `git diff -- backend/app/domain/quotes/service.py` 为空。
- 最终必要回归 `C run --rm api uv run --frozen pytest tests/domain/test_quotes.py tests/domain/test_shipments.py tests/api/test_ownership.py -q`：

```text
........................................................................ [ 65%]
......................................                                   [100%]
110 passed, 1 warning in 3.62s
EXIT: 0
```

其中报价47项，受影响货件/ownership回归63项；不可计作110项报价覆盖。唯一 warning 是已有 AnyIO pytest plugin 使用 CallSpec2 的 PytestRemovedIn10Warning。

- `C run --rm api uv run --frozen ruff check tests/domain/test_quotes.py`：`All checks passed!`，exit 0。
- `git diff --check`：exit 0，只有 Windows LF→CRLF 提示。按用户范围未重复 browser14/build，也未运行无关全套后端。

最终回归和 lint 的原始日志均包含运行时 HEAD、dirty 状态及受检文件 SHA256。以下日志保留于本目录；mutation 的 fixture repr 原始失败日志仅本地留存，不作为需提交的源文件。摘要和内容散列随本报告提交，可核验日志与受检源码，报告不预填无法自引用的最终 commit SHA。

受检文件 SHA256：

```text
backend/tests/domain/test_quotes.py d8d7b24a248e799cab5aea761712b3b5be885fab09efd893e5ece5785cfffdf0
backend/app/domain/quotes/service.py ec1f8bf49c761cde3259a067f465432b14b12d719b51760d300cf356763b5b9c
backend/app/domain/quotes/rules.py 052ddb82496642bbc22cff22ada21fb69e0e2014a772cbedc00e3a7d963b15f0
backend/app/domain/shipments/schemas.py bf9f891f94bf317aa8697524bdc80185c005e27e7a91a86a337b02c808c0098f
```

日志 SHA256：

```text
task-5-fixround1-first-green.log bb275b29d0f2586f124bc425c5f0db7db9ce172b5780ad9b581dbf67b11fcdf4
task-5-fixround1-mutation-version.log f9355b5b4c18a3f5d25b4ba6e13949bb56fed8960143fa2591b9a60009c2c8a1
task-5-fixround1-mutation-selection.log 509a6f3522a2edb45f65e84b05b25553920d7b3f14f617b4ae87a4156a04f8d5
task-5-fixround1-regression.log b182b82cd44c6452ce12b4b245b22347f23c81c0eb80e5c13374ad11845dbeb5
task-5-fixround1-lint.log 92bc793018df77419368f340fafd239e57eb1ef84daf73de682bf37ba1dca739
```

两项 P2 已补有效测试；生产逻辑保持原样。无未解决阻塞。最终精确暂存本测试和本报告，提交后检查 HEAD 与工作区状态。
