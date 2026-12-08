# Task 6 实施报告

状态：DONE（提交SHA见Git历史及交付消息）。基线 `8ffad47`。独立实施，无子代理；仅 Task6 测试项目 `wm-test-task6` / `127.0.0.1:18006`，未操作其他项目或删除卷。读取交接、权威 shipment-monitoring/spec.md 和 design §7；复核 GitHub 固定上游 a79cf1cd4c4b3884b24a9361844726736ae423fb 原始API文件 HTTP200，沿用现有SQLModel/FastAPI/React模式，无新增依赖。

## 交付

- 新迁移 a617de890001，metadata/API注册，精确 timestamptz UTC时钟/事件/预警/请求；已有任务补独立时钟。上海显示不依赖浏览器时区。
- `advance_demo`、`get_tracking` 与可信 `record_events` 同owner校验，admin无旁路；User→Shipment一致锁序，读持FOR SHARE，推进与预警/请求原子提交。
- 正整数1–720小时；同任务request_id不重复加时，不同小时复用409；重试返回当前视图，不能回到旧快照。事件UUID去重、冲突拒绝改写、限制本任务包裹，仅可见时间进入公共DTO。
- demo-v1明确受阻/失败、当前有效渠道上限严格超时、严格>72小时无更新；正常清关无直接异常；预警有级别、原因、依据、触发/更新时间、规则/版本。每包每规则部分唯一索引，恢复关单、二次异常新轮、送达关闭全部并保留历史；大步推进不遗漏中间已报告异常。
- 无选择/报价输入或规则过期明确不可计算延误，保留既有预警及报价选择历史；不默认渠道。
- 四份两包裹真实合成事件时间表，每次复制全新UUID/独立demo_now；源只读hash验证。Task3改为稳定Package原位更新，禁止删除/替换已有轨迹包裹409；修改/推进交错不丢事件。
- 案例选择→报价→选渠道→推进→预警→恢复→二次异常→全部送达；UI模拟标识、上海时间、依据/级别/规则、44px/16px、transform/opacity退出与reduced-motion；OpenAPI实际生成client。
- runbook补阶段一说明。源5.1–5.3已勾选；3.3审核失效仍pending。本任务不调用模型，不提供假AI通知或草稿。

## 真实 RED → GREEN

测试前已在独立PostgreSQL完成旧迁移，不以环境错误充当RED。

1. `docker compose --env-file .env.task6 -p wm-test-task6 -f compose.test.yml run --rm api uv run pytest tests/domain/test_tracking.py -q`
   RED：`15 failed, 1 warning in 4.20s`，主要 `ModuleNotFoundError: No module named 'app.domain.tracking'`，以及新case尚未支持。
2. 初实现：`2 failed, 13 passed`。两失败为测试错误地把“两包各两轮”合计写成2；改为每包断言两轮，未放松业务要求。
3. 补事件去重用例RED：`1 failed, 16 passed`，`replay.tracking_version == added.tracking_version` 实际3 != 2；修复重复事件不增加版本。
4. Task3–6相关：`127 passed, 1 warning in 8.36s`。
5. 新增读锁、推进/编辑交错、提交失败回滚：Task6 `20 passed, 1 warning in 6.56s`。这些补充验证已有实现，未声称其单独RED。
6. 最终完整后端 `uv run pytest -q --tb=short`：`212 passed, 1 warning in 25.06s`。警告为既有AnyIO/pytest CallSpec2弃用。
7. 浏览器RED：真实Edge/真实API，正常案例测试等待 `复制正常运输案例` 超时（按钮尚不存在）。实现后八场景 `8 passed (19.8s)`。
8. 完整真实浏览器：`node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts --project chromium --no-deps --reporter line --workers 1`，基址18006：`22 passed (1.0m)`。覆盖Task2–6及侧栏；四案例各桌面/390px reduced-motion。
9. 再补UI第一轮恢复→第二轮异常断言：`8 passed (21.7s)`。Node NO_COLOR/FORCE_COLOR警告无失败。

## 构建、静态检查与持久化

- Compose build frontend：冻结依赖，`tsc -p tsconfig.build.json && vite build` 成功（2609 modules），无类型错误。
- Compose build api成功；首次构建PyPI hatchling TLS失败，先复用本机Task5依赖镜像完成RED，随后真实重建成功，无修改Dockerfile/锁。
- 变更Python文件ruff通过；新增前端文件使用容器内既有Biome格式化，本机缺Windows二进制不改依赖。生成client仅去空白行尾空格。
- `config --quiet`通过；规划unittest `Ran 3 tests ... OK`；`openspec validate build-logistics-agent-demo --strict` valid。
- 可复现持久化工具 `python -m tests.utils.tracking_persistence prepare/verify`：prepare独立账号与两包延误、4条活动预警、报价选择及幂等请求，随后实际 `restart db api frontend`。输出：
  `PREPARED: 2 packages, 4 active alerts, quote selection and idempotent request`
  `VERIFIED: identical tracking/shipment/quotes after DB/API/frontend restart; request replay unchanged`
- DB/API健康，前端18006可访问；ignored `.env.task6`不提交、不打印secret。

## 自审与边界

作者独立自审，无外部reviewer，自审弱于独立评审。检查了owner/admin、跨用户UUID、稳定包裹、quote stale、可见时间、唯一active、72小时精确边界、部分送达、恢复与第二轮、重复/并发推进、读一致性和提交失败回滚，未发现待修复的重要问题。

一次完整浏览器误与补充pytest重叠，后者清理账号导致前者4项失败并被中止；该轮未当作产品成功，重新初始化后顺序运行完整22项通过。未删除或重置任何用户卷。

范围裁定：重试幂等返回当前聚合而非历史响应；带轨迹包裹删除明确拒绝；失效渠道不隐式关闭历史延误。助手尚未实现，其未来调用必须复用当前可见TrackingView；未声称已验证不存在的AI。通知/审核/真实承运商均属后续阶段，3.3审核保持pending。无已知未修复minor。
