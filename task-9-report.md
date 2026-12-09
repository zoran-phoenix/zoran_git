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
