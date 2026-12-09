# Task 9 实施报告

基线：`950693c3e09b518361c4eb9cac243af05958aec1`。独立执行，未使用子代理。已读 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/{task-9-brief,global-context}.md`、权威 design 第6节与 document-audit/spec.md；按 OpenSpec `build-logistics-agent-demo` 的7.1–7.3实施。其余模型、审核服务、XLSX解析和UI不在本次范围。

## 交付与接口

- 四类单证各自 required/optional/detail_required；装箱无金额，提单不强制逐商品单价。`ExtractionRevisionView` 保留原值/规范值、文档及修订版本、修改者与自动/人工来源。真实OCR token/page或可信sheet/cell校验；unknown注明原因，confidence只能null。缺失字段列表不会补空零，未知证据列待复核。
- `normalize_value(field: str, value: str, unit: str | None) -> str`：明确日期，NFKC及空白，有限Decimal，g/kg、mm/cm/m；件箱仅显式装箱比例转换；金额口径未知/不同或币种不同不可比，不隐式换汇。
- 原创开发/验收各28文件，共56文件；各四类两布局三格式24，加发票/装箱正常异常XLSX4。每份独立单号、SKU、数量、价格等，非重命名或同内容换格式。负例2个单放。使用reportlab/Pillow/openpyxl，未造OCR/模型输出；实际渲染检查验收四类两布局PDF，清晰表格与中文可读。原稿、独立手算展开gold、任务基准分开保存并核对。
- `score(predictions: list[dict], gold: list[dict]) -> dict` 和指定CLI。gold全部字段+行存在性为基础分母，加所有额外项；重复明细后续项全罚。总体、类型、格式、明细、required覆盖及错误明细；人工修订视为缺少自动结果。差异只认成功自动记录内明确difference，needs_review不算，正常/非预期difference计误报，负例独立。
- `eval/manifest.json` 固定各manifest与normalization.json哈希；各manifest固定文件、gold、原稿和任务基准。二进制及冻结JSON用gitattributes防换行转换。生成器拒绝覆盖冻结集；产品无任何答案读取路径。验收答案后续不得用于调优、回填。

完整消费者接口、固定Excel坐标及预测JSON见 `eval/README.md`，runbook已更新。OpenSpec仅勾选7.1–7.3，进度19/48；真实模型及自动验收门槛保持未勾选。

## 真实 RED / GREEN

以下 `C` 均为 `docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml`，没有输出环境变量或秘密。

1. 首次RED：`C run --rm --no-deps api uv run --frozen pytest tests/domain/test_evaluation.py -q --tb=short` → exit1，collection错误 `ModuleNotFoundError: app.domain.documents.normalization`。这是待实现接口缺失，非Docker/依赖环境失败。
2. 首次实现：同命令加 `-e PYTHONPATH=/app:/app/backend` → 25 passed、2 failed；冻结manifest尚未生成，负例测试误带成功字段触发新校验。纠正测试输入为空字段；制作冻结集后 → 27 passed。随后将PYTHONPATH写入test Compose，之后不需要额外参数。
3. 自审补充RED：加入保留路径字符/任务基准篡改测试，同测试命令 → 29 passed、2 failed，均 `DID NOT RAISE ValueError`。修复SKU/字段保留字符校验及原稿/基准hash核验 → 31 passed。
4. 追加格式/原稿-gold独立核对测试 → 32 passed。此补充测试首次即绿，不冒称单独RED。校验56文件真实格式、XLSX D10与无公式/外链、发票手算金额、两集内容独立；未调用产品normalize作为gold期望。
5. 边界RED：`C run --rm --no-deps api uv run --frozen pytest tests/domain/test_evaluation.py -k unknown_basis -q --tb=short` → 1 failed，unknown/unknown口径错误返回可比。修复明确贸易术语集合，并使failed记录不贡献命中；全文件 → **33 passed /1 warning /1.12s**。
6. CLI在临时手造输入实际启动子进程：完美1退出0、漏整文退出1、无效结构退出2且输出invalid_input；未制造模型准确率报告。
7. `C run --rm --no-deps api uv run --frozen ruff check app/domain/documents/schemas.py app/domain/documents/normalization.py tests/domain/test_evaluation.py /app/eval` → All checks passed。首次发现2处导入排序，已修正。
8. 初次全后端：`C run --rm --no-deps api uv run --frozen pytest -q --tb=short` → **354 passed /1 warning /57.27s**。边界修复后再次全量结果见下方最终验证。
9. `python -m unittest discover -s tests -p test_logistics_plan.py -v` → 3 passed。`openspec validate build-logistics-agent-demo --strict` → valid。`openspec instructions apply --change build-logistics-agent-demo --json` →19 complete /48 total。

warning为现有anyio引用pytest CallSpec2弃用接口，无测试跳过。主机无uv、reportlab/PyMuPDF，额外安装仅夹具制作/渲染所需reportlab4.4.5、PyMuPDF1.26.7；主机缺pypdf的人工核验命令未执行成功，不算测试RED，改由已安装pypdf的API容器执行完整格式校验通过。GitHub真实读取reportlab/Pillow仓库成功，openpyxl历史GitHub仓库读取遇EOF，未以此捏造来源检查成功。

## 自审及限制

按reviewer清单独立自审，没有独立第二评审人。已检查证据引用伪造、未知置信度、类型适用、缺失字段、日期歧义、单位不可比、贸易口径、路径碰撞、额外字段及空额外行、重复明细、人工排除、漏文分母、正常误报、负例及hash篡改。两轮自审发现均有真实失败测试与修复。

Task9不持久化修订、不执行OCR/模型或审核业务、不解析固定Excel模板；这些属于后任务。schema构造不等于来源已核实，消费者必须调用validate_sources并处理unknown/missing_required；这些边界要求已在接口说明标明。score接受已对照schema导出的简化预测，不能认证调用者origin声明，真实验收必须另附模型调用记录。未以gold生成预测冒充自动性能。

测试只使用既有本项目wm-test-task8栈；全后端期间暂停本栈worker防抢作业，之后恢复。未操作其他项目、未删卷、未输出secret。无UI修改，按要求没有运行browser。未运行真实模型，不声称95%达标或生产准确率。

最终验证：边界修复后 `C run --rm --no-deps api uv run --frozen pytest -q --tb=short` → **356 passed /1 warning /57.16s**，exit0。Task9专项33项包含在该全量结果内。交付状态：DONE（仅Task9范围）；精确提交SHA由交付回复及Git记录提供，避免提交内自引用哈希。

暂存检查发现冻结JSON保留的CRLF被Git识别为尾随空白；按路径设置cr-at-eol保留已冻结字节和hash，未改验收答案或重冻数据。runbook尾部空行已清除，最终暂存diff检查通过。

## Task9 Fixround1

基线精确为 `129cac0f6fc7f948c14a84fe212cea0afb9e5c06`；开始时工作区干净。独立完成，无子代理。已读本目录 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-9-review-result.md` 三项P2、同目录 brief、根报告及 design 第4/6节。范围仅三项修复及其消费者、测试、冻结记录。7.1/7.3 已先取消勾选，交付保持待复审，未凭旧报告重新勾选。

修复：独立 unit 字段复用 QUANTITY_UNITS，不另建单位表，不改变 quantity.unit 既有行为；件/pcs、箱/carton同义，未知单位拒绝。币种按 design 第4节首版 USD/CNY 白名单，ABC/XXX/UNK等不可比较；已知且相同币种/贸易口径才可比，无新依赖。已真实读取 GitHub CPython 3.14 的 Lib/test/test_unicodedata.py（41572 bytes）核对成熟标准库归一参考，继续复用现有 unicodedata/Decimal。

SKU 必填与适用 profile 未删除或放宽。增加 schema.to_evaluation 显式消费者映射：fields.sku → 外层sku → details/{sku}，该评分项兼行存在性和SKU，计一次且纳入required；显式内层sku必须相同，否则invalid_input。缺编码、缺必填或unknown证据导出needs_review，无成功字段，不按行号强配，不计difference命中；来源核验仍须调用边界执行。导出原值+原单位以防重量等二次归一。

冻结决定：v2更正，仅两集gold.required遗漏元数据，各22份有明细文档增加44条SKU路径。字段答案、差异答案全部不变；不重生原件，不用验收答案调优。eval/freeze-corrections-v2.json 记录BASE、逐路径旧/新SHA256、所有60份不变文件hash和新增required路径；根eval/manifest固定记录hash及依赖hash。两套manifest版本升2，negative不变，normalization版本升2明确三项口径。冻结JSON保留既有CRLF，避免无关整文件换行变化。v1可由BASE追溯。

真实命令与输出（C=`docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml`）：

1. 新测试先行：`C run --rm --no-deps api uv run --frozen pytest tests/domain/test_evaluation.py -q --tb=short` → exit1，`8 failed, 41 passed, 1 warning in 1.69s`。失败分别为件/箱独立unit未归一、未知unit未拒绝、ABC可比较、两集缺schema导出接口、缺SKU导出接口、显式sku多计为6而非5。接口缺失为产品缺口，不是运行环境失败。
2. 最小代码修复后同命令 → exit1，`2 failed, 47 passed, 1 warning in 1.69s`，两集required集合缺少SKU路径（DEV-7-S1/S2及ACC-107-S1/S2）。这轮将冻结矛盾单独暴露为真实断言失败。
3. 元数据更正及hash更新后同命令 → exit0，`49 passed, 1 warning in 1.33s`，完成RED→GREEN。
4. 再补5类CLI invalid_input、重量导出仅归一一次、冻结记录核验，首次即绿，不冒称RED。同命令 → exit0，`56 passed, 1 warning in 2.10s`。CLI测试实际启动子进程：完美0、漏文1、结构错误2；未知单位、内外SKU矛盾、无外层SKU、待复核携成功值、NaN均退出2并写invalid_input。
5. `C run --rm --no-deps api uv run --frozen ruff check app/domain/documents/schemas.py app/domain/documents/normalization.py tests/domain/test_evaluation.py /app/eval` → exit0，`All checks passed!`。
6. 最终全后端 `C run --rm --no-deps api uv run --frozen pytest -q --tb=short` → exit0，`379 passed, 1 warning in 58.37s`（包含56项全部gold/schema/score消费者及CLI测试）。warning仍为既有anyio使用pytest CallSpec2弃用接口，无跳过。
7. `python -m unittest discover -s tests -p test_logistics_plan.py -v` → `Ran 3 tests in 0.004s / OK`；`openspec validate build-logistics-agent-demo --strict` → `Change 'build-logistics-agent-demo' is valid`，均exit0。
8. `python $env:TEMP/task9-base-audit.py` 实际以git show BASE读取旧字节逐项比较 → exit0：`development: 28 unchanged answer payloads; +44 required SKU paths`；`acceptance: 28 unchanged answer payloads; +44 required SKU paths`；`BASE old/new ledger verified; all 60 immutable files byte-identical`。临时审计脚本只读仓库，逐项校验旧/新hash及去除required后完整答案相等，未读取secret。

自审：三项P2均有小输入及跨schema/gold/score验证；原必填集合保留，提单不强制SKU明细、装箱金额不适用保持；漏文/重复行/额外空行/人工排除/needs_review/invalid_input回归通过。全后端仅暂停本项目wm-test-task8 worker防抢作业，随后start恢复；ps显示api/db/frontend/worker均running。不操作其他项目、不删卷、不输出secret。UI无变，未跑browser。无阻塞重复三次情况。未运行真实OCR/模型、未制作假模型预测或声称自动性能达标。所有新增边界测试的首次绿与真实RED已明确区分。

交付：DONE（仅三项Fixround1）；对应精确commit SHA见本次交付回复及Git日志，避免提交内自引用。

## Task9 Fixround2

基线 `126f7b97d7104a94251ae22f0c22aca244361839`，开始时工作区干净。已读 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-9-rereview1-result.md` 新增 P2 和本报告末尾。独立执行，无子代理；独立 review 由 controller 执行。本轮仅修提单合法缺 SKU 明细与导出契约不一致，未修改其他业务或 UI。

根因：提单 detail_required 为空，合法空 fields 明细不触发 missing_required 或旧 review_fields，导出却直接索引 sku。最小修复复用既有 needs_review 导出分支：review_fields 对所有缺 SKU 明细列出 details/{id}/sku；提单仅新增 sku、description 两个可选明细字段，不要求逐商品明细、不强制 SKU 必填、不使用行号或空字符串补编码。有明确且非 unknown 编码才允许导出明细；空 fields、仅描述、SKU unknown 均整份导出 needs_review、fields={}、details=[]，score 不计成功字段或 difference 命中。显式 null/空串/空白 SKU 仍由 schema 拒绝；金额、数量等提单不适用明细仍拒绝。来源引用可信性仍须调用 validate_sources，不将已构造 schema 冒称完成来源核验。

新增20项参数化边界测试：合法空 fields 提单 detail、无编码但有描述、unknown/可信 SKU、无 detail、三类其他单证的缺 SKU/unknown SKU/无 detail、提单不适用字段以及 SKU null/空串/空白。首轮曾重复“仅描述/缺 SKU”输入，移除重复并将导出调用前移，以直接记录原始 KeyError；添加显式缺值用例。未先改生产代码。

真实命令输出（C=`docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml`）：

1. GitHub 成熟实现核对：`(Invoke-WebRequest -Uri https://raw.githubusercontent.com/pydantic/pydantic/v2.12.5/tests/test_validators.py).RawContentLength` → exit0，`89619`。继续复用现有 Pydantic 字段/profile 校验，无新依赖。
2. 首次 RED：`C run --rm --no-deps api uv run --frozen pytest tests/domain/test_evaluation.py -q --tb=short` → exit1，`5 failed, 69 passed, 1 warning in 4.50s`。空 fields 未标复核，其余四项在适用性校验失败。
3. 调整测试以直接执行导出、去重并补缺值用例后，同命令 → exit1，`4 failed, 72 passed, 1 warning in 4.87s`；empty 明确为 `schemas.py:131 KeyError: 'sku'`，description/unknown_sku/trusted_sku 为 `Field not applicable to document type`。这是预期产品缺口的 RED，非阻塞或环境失败。
4. 最小生产修复后同命令 → exit0，`76 passed, 1 warning in 4.76s`。既有56项及新增20项全部通过，两冻结集 schema→export→score 与 required 分母回归保持通过。
5. `C run --rm --no-deps api uv run --frozen ruff check app/domain/documents/schemas.py app/domain/documents/normalization.py tests/domain/test_evaluation.py /app/eval` → exit0，`All checks passed!`。
6. 全后端：`C run --rm --no-deps api uv run --frozen pytest -q --tb=short` → exit0，`399 passed, 1 warning in 60.59s (0:01:00)`。warning 为既有 anyio 引用 pytest CallSpec2 弃用接口，无跳过。
7. `python -m unittest discover -s tests -p test_logistics_plan.py -v` → exit0，`Ran 3 tests in 0.003s / OK`；`openspec validate build-logistics-agent-demo --strict` → exit0，`Change 'build-logistics-agent-demo' is valid`。
8. `git diff 126f7b9 --exit-code -- samples eval/manifest.json eval/normalization.json eval/freeze-corrections-v2.json` → exit0，无输出。原件、gold值、required 元数据、冻结文件均未变，无重冻；既有 normalization.json 的“缺编码导出needs_review”口径保持，README 明确可选提单明细边界。`git diff --check` → exit0；仅 Git LF→CRLF 提示，无 whitespace error。

自审：缺编码复核路径独立于业务必填，不把提单改成逐商品必填；unknown SKU 不重复列路径；无 details 提单仍可成功；其他三类型保持原缺失集合及 needs_review；成功可信 SKU 原样导出，缺码无伪造成功值，差异不误计命中。改动仅 schema 两处、测试、消费者 README 及本报告。未增加 score 分支或容错默认值，未更改 freeze 口径，无原件/gold修改。全后端期间仅 stop 本项目 wm-test-task8 worker，结束后 start 恢复，ps 为 api/db/frontend/worker running。无三次失败阻塞；无 UI/browser，无真实 OCR/模型运行或自动准确率声明。未自行声称独立复审通过。

交付：DONE（仅 Fixround2 修复及自审，等待 controller 独立 review）；精确提交 SHA 见交付回复及 Git 日志，避免提交内自引用。
