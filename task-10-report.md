# Task10 implementation report

状态：DONE（仅 Task10 交付与作者自审；无子代理，无真实模型或付费评测）。基线 `7ee1c87`，开始时工作区干净；精确交付 SHA 由最终回复及 Git 日志给出，避免提交内容自引用。

范围：全局上海自然月预算、环境价格配置、reserve/settle/get_usage 固定服务签名、主动 reconcile、本人 usage HTTP 查询、迁移/metadata、生成客户端、runbook、测试。未新增页面、provider 网络调用、key、空 worker adapter。所有后续提取/匹配/聊天/草稿/评测必须消费同一账本。

依据：读 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/{task-10-brief,global-context}.md`（根目录没有这两个文件）、权威 design 模型预算段及 ai-assistant/spec.md。GitHub 查阅 SQLAlchemy PostgreSQL dml.py 的 on_conflict_do_nothing，复用现有 SQLModel/Actor/固定上游模板，不加依赖。Task9 rereview2 确认 Spec/Quality 通过，按本轮授权勾选7.1/7.3；7.4 本轮完整实施，7.5/7.6保持未完成。

实现：PG upsert 月份行再 FOR UPDATE，owner锁串行同用户request_id，跨用户同编号互不读写；同月锁协调 reserve/settle。Decimal价格快照，正数输入/输出上限，缺/零/负价格拒绝；支持价格12位小数且计算/累计60位上下文。允许最后一笔精确等40，之后新调用暂停。上海月份用真实UTC→ZoneInfo转换，不读demo_now；跨月settle锁原月。未知usage/部分usage保全预留并标uncertain；普通settle不能释放uncertain，主动reconcile需非空明确服务商依据。相同settle幂等，不同已结算值409。实际估算超预留完整记账且暂停该月，即使余额仍正数；余额可负。官方endpoint只由provider固定映射；公共DTO不含内部调用快照字段/核对依据/凭据。API仅GET本人数据，无公开reserve/settle写口，管理员无跨owner特权。活跃/首改/credential使用Task2 check_actor。日志仅reservation_id/月/状态。

边界裁决：brief的settle签名无actor，是可信后端执行接口；HTTP不允许客户端伪造结算。主动纠正unknown另设reconcile_usage并保存依据，不把猜测当usage。reserve重复返回原记录，is_approved表示原预留状态，不是第二次发送授权；futureworker须持有job lease/持久化发送状态，不自动重发。本任务只交付必要服务接口，后续Python3.11 worker需可信边界接入，不能直接导入Python3.14包或绕预算付费。API compose显式注入MODEL_*；真实key留Task11。

测试项目：`wm-test-task10`，独立网络和 `wm-test-task10_test-db-data/test-uploads`；ignored `.env.task10`，TEST_FRONTEND_PORT=18010，未启动UI/worker，不停止其他项目，不删任何卷，不输出配置秘密。

命令约定：以下 `C` 为 `docker compose --env-file .env.task10 -p wm-test-task10 -f compose.test.yml`，工作目录仓库根目录。原始日志在 ignored `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task10-*.log`。

真实 RED/GREEN：

1. `C up -d db`、`C build api` 成功；`C run --rm api uv run alembic upgrade head` 完成既有迁移，排除环境错误。
2. 编写新测试后 `C run --rm api uv run pytest tests/integration/test_budget.py -q --tb=short` → exit1，1 failed/22 errors，明确 `ModuleNotFoundError: app.domain.budget`（brief允许待实现接口缺失红灯），日志task10-red.log。
3. 实现后首次 →21 passed/2 failed；两处测试错误为主线程Actor过期属性被线程触发主Session并发加载、demo函数名错误。先提取owner UUID、使用现有advance_demo修正，非业务失败不冒称RED。
4. 下一次专项 →25 passed；随后增加重放/低于40超额暂停用例及新月份额度仅够一笔竞争用例；这些首次即绿，明确为补充覆盖，不冒称逐项先红。
5. 自审新增Decimal大actual用例，首次手算期望错误不计有效RED；改为高精度独立公式后 `C run --rm api uv run pytest tests/integration/test_budget.py -q --tb=short` →1 failed/28 passed，单条实际费用正确但月累计末位为760，期望765（task10-precision-red2.log）。用60位total累计修复。
6. 负余额断言移出测试高精度上下文后 `C run --rm api uv run pytest tests/integration/test_budget.py -k extreme -q --tb=short` →1 failed，remaining末位760/765（task10-negative-red.log）；根因一元负号在调用total之前已按默认精度舍入，用copy_negate保持全部位数。
7. 最终专项同完整命令 → **29 passed /1 warning /1.82s**（task10-final-target.log）；没有skip。覆盖独立PG连接新月份race/最后额度/同request幂等reserve/并发settle、多owner/管理员、disabled/首改、unknown/主动依据、边界2026-12-31 15:59:59→16:00 UTC、价格快照/缺价格/demo无关、非法/正数限制、超额暂停/负余额、HTTP及日志脱敏。

验证：

- 全后端初次426 passed，精度补充后428 passed；最终生产修复后完整回归结果见下方最终验证行。pytest有1条既有anyio对pytest10弃用警告。
- `C run --rm api uv run ruff check app tests`：本次注册import已修正，剩 `app/initial_data.py:1 I001`。`git show 7ee1c87:backend/app/initial_data.py`确认是基线问题，遵用户精准修改纪律不改无关文件。`C run --rm api uv run ruff check app tests --extend-exclude app/initial_data.py` → All checks passed；不是宣称完整裸Ruff绿。
- `C run --rm api uv run ruff format --check app/domain/budget app/api/routes/usage.py tests/integration/test_budget.py` →5 files already formatted。
- 新迁移显式检查 `C run --rm api uv run ruff check --exclude '' app/alembic/versions/b10000000010_model_budget.py` →All checks passed（仓库默认排除Alembic；初次错误使用不存在的--no-exclude已改正）。
- 新隔离数据库实际迁移到b10000000010成功，未重写历史。尚未验证downgrade，未执行破坏性迁移。
- OpenAPI由真实app导出到ignored frontend/openapi.json，`node ../node_modules/@hey-api/openapi-ts/bin/run.js`（frontend目录）→成功，生成3个有语义改动客户端文件，SDK仅去尾随空白。无手写DTO客户端。
- 本机无Bun；Node TypeScript检查通过，本机Vite缺rolldown Windows native binding失败；改用 `C build frontend` →exit0，Docker内正式 `bun run build`（tsc+vite）成功，无依赖/锁文件更改，无新页面故不跑浏览器。
- `docker compose config --quiet` 初次因本机日常.env缺WORKER_DB_PASSWORD失败；仅为配置静态验证临时提供非秘密占位变量，随后命令exit0并清掉变量。`C config --quiet` →exit0，不输出秘密。
- `git diff --check` →通过（SDK生成尾随空白及说明尾部空行已清理）；提交前核对作者现有zoran身份，未覆盖。

作者自审：按code-reviewer清单核对权威spec、锁顺序owner→month与month→reservation、月行创建race、owner幂等、不泄其他owner、原月结算、unknown无自动退款、actual不clamp、价格快照、配置无key/任意endpoint、Decimal极端精度、metadata迁移和公共DTO。发现精度问题已有真实RED→GREEN；未声称独立review通过。没有同一阻塞连续三次。

限制：40元只是应用估算阈值；真实模型、官方当前价格验证、付费评测、Python3.11 worker可信桥接与服务商账单硬限额均留后续任务。输入估算须传完整序列化请求并包含provider包装开销；不宣称token估算等于账单。旧账号删除按现有CASCADE删除本人调用明细，月份累计不退款。未对无关旧代码重构。

最终验证：生产修复后 C run --rm api uv run pytest -q --tb=short → exit0，428 passed /1 warning /61.41s；专项29项包含在全量内。DONE，精确SHA见交付回复和Git记录。
