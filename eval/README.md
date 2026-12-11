# Task 9 合成夹具与评测

开发、验收各 28 个文件，独立单号、SKU、数量、价格、描述、日期及港口数据。每套四类×两布局×PDF/JPG/PNG=24，发票/装箱单各正常异常 XLSX=4。不是同一输入重命名或换格式。另有空白低质图片、伪装 JPEG 两个负例。全为原创合成组织/货物，不含真实个人资料。

`source-originals.json` 是渲染输入，`gold.json` 是另外构建并独立手算展开的答案；`task-baselines.json` 是独立任务比对基准。生成器只读取原稿，不读 gold；产品模块没有读取样本或答案的代码。PDF 用 reportlab 包装高分辨率 Pillow 页面，XLSX 用 openpyxl 固定格写入。依赖来源：https://github.com/MrBitBucket/reportlab-mirror 、https://github.com/python-pillow/Pillow 、https://github.com/ericgazoni/openpyxl 。生成依赖与产品依赖隔离，当前生成环境 reportlab 4.4.5、Pillow 10.3.0、openpyxl 3.1.2，字体 Microsoft YaHei。

`eval/manifest.json` 固定三套 manifest 与归一规则 SHA256；每套 manifest 固定文件、原稿、任务基准及答案 SHA256。Git 保留冻结锚点；提交后不得改动验收文件、答案或用验收答案调优/回填，新增版本须另立集合。生成器遇到已有 manifest 直接拒绝。

XLSX 工作表 `单证`，A1=`WM-DOCUMENT:invoice:v1` 或 `WM-DOCUMENT:packing_list:v1`。A2标题，头字段自第3行起按 A/B 和 D/E 两组顺序排列（顺序见原稿）；第9行为表头，第10行起明细。A=SKU、B=描述、C=单位、D=数量；发票 E=单价 F=行金额，装箱 E=箱号 F=装箱数。全部最终字符串数值，无公式、宏、外链；Task11现通过普通API上传四个开发冻结XLSX取得job_id，CLI在服务器manifest/hash/类型/版本和安全校验后用openpyxl读取真实sheet/cell证据（不再支持shipment_id复制准备）；通用业务解析仍归Task14。异常发票总额比明细合计多1 USD，异常装箱第一项装箱数比商品数多1件；gold 保存原单真实值，不修正异常。

评测输入是 JSON list，每份记录必须有 `id, origin, status, fields, details, findings`，未知键拒绝。origin=`automatic|manual`，status=`succeeded|failed|needs_review`。fields 是 `{字段名: {value: 非空字符串, unit?: 单位或null}}`；details 是 `[{sku: 明确编码, fields: 同结构}]`；findings 是 `[{rule: 规则标识, status: difference|needs_review|passed|not_applicable|not_executed}]`。失败或待复核记录不得附带成功字段。没有输出可以省略整份记录，gold 分母保留。SKU/字段名禁止评分路径保留字符 `/`、`#`。

明细按明确 SKU 匹配；每行存在性计一项，再计该行字段；重复 SKU 仅首项可匹配，其后全部作为额外项。分母=gold全部字段及行存在性+所有额外预测项，禁止额外头字段逃罚。缺失/错误不减少分母。required coverage 是必填项实际出现覆盖率，与正确率分开；错误值仍计“覆盖”，但准确率计错。无清晰样本分母时 accuracy=null，不能通过门槛。人工修订被列出并排除，对应自动值记缺失。低质负例完全独立计数，仅明确 failed/needs_review 算正确处理。

规则命中只接受同 rule 的 difference；needs_review、不执行或缺预测均不算命中；正常样本和非预期规则的 difference 计误报。输出总体、类型、格式、明细、必填覆盖、逐项错误、差异命中/误报及负例计数。

运行（Python须有项目依赖；推荐本项目测试容器）：

```powershell
python eval/score.py --predictions reports/predictions.json --gold samples/acceptance/manifest.json --output reports/acceptance.json
```

退出码0仅表示传入预测达到>=95%、差异全命中、零误报及负例全部明确处理；1表示未达门槛；2表示无效JSON、结构/单位/数值、未知或重复文档、hash异常。CLI不能证明调用者声称的 automatic 来自真实模型，真实验收还必须保留模型版本、调用与版本化来源记录。Task9没有真实模型输出，也没有准确率达标报告。手造 predictions 仅验证评分器。

`ExtractionRevisionView` 位于 `backend/app/domain/documents/schemas.py`，包含 UUID id/document_id、document_type、document_version、version、modified_by、origin、fields、details。字段包含 raw_value、normalized_value、unit、evidence、confidence=null。证据是 page/token_ids、sheet/cell 或带 reason 的 unknown；坐标只从真实OCR token查取，不允许另填。调用边界必须执行 `validate_sources(ocr, cells)`，cells 为可信工作簿读取的 `sheet!cell -> 原始文本`；无法解析引用或原值不相符直接拒绝。`review_fields()` 列unknown，`missing_required()` 列缺失；schema允许缺失以表达失败，不补空零，也不代表审核通过。数值归一验证，按类型拒绝不适用字段。人工修订需要modified_by，历史持久化留待后续任务。

Fixround1 冻结更正 v2（BASE `129cac0`）：只修两集 `gold.required` 漏列 SKU 的元数据，各22文档/44条路径；所有字段答案与 differences 均未改变。原件、原稿、任务基准不重生；旧/新 SHA256 与逐路径不变 hash 记录于 `freeze-corrections-v2.json`，由根 manifest 固定。原始 v1 字节可从 BASE 追溯。这是已审查的契约矛盾更正，不是验收答案调优。

schema 明细的 `id` 是追踪标识，`fields.sku` 才是编码。`ExtractionRevisionView.to_evaluation(id, findings)` 将编码移至评分外层 `sku`，其余字段保留原值与原单位供评分归一一次；缺必填或 unknown 证据导出无成功值的 needs_review，不从行号猜编码。来源核验仍必须由调用边界先执行。评分兼容显式内层 sku，但须与外层一致，只计一次 `details/{sku}`，该路径同时代表行存在性和必填 SKU。两集 required 均计入该路径；无编码成功行仍是无效输入。重复 SKU 惩罚不变。

提单无需逐商品明细；若提供明细，仅 SKU、描述适用且均可选。空 fields 或仅描述的明细保持合法，缺 SKU 由 `review_fields()` 列出 `details/{id}/sku`，与 SKU 证据 unknown 一样使整份导出 needs_review（fields={}、details=[]），不参与成功字段及差异命中评分。`missing_required()` 不将提单可选 SKU 变为必填；其他类型的明细及 SKU 必填要求保持。SKU 字段若显式提供 null、空串或空白值，schema 直接拒绝。

独立 `unit.value` 复用 quantity 的同义表，件/pcs、箱/carton分别归一，未知单位拒绝，件箱不暗转。`comparable_amounts` 按 design 第4节首版仅接受 USD/CNY，币种和已知贸易口径均相同才可比；包括 ABC 的其他币种均返回不可比较，无新增依赖。


Bailian Beijing preparation (2026-12-11): a plan with `"selected": "qwen"`
runs only Qwen through the existing job/owner/lease/version and shared monthly
budget boundary. Omitting `selected` retains the legacy two-candidate protocol.
This does not set `MODEL_SELECTION_VERIFIED`, and transport success alone cannot
meet the 95% field accuracy and tool safety gates.

Official references: https://github.com/QwenLM/Qwen3 and
https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope .
Reuse the existing httpx OpenAI-compatible boundary with one HTTP attempt and no
retry. Qwen requests explicitly set `enable_thinking: false`; JSON extraction
uses `response_format: {"type":"json_object"}`, tool evaluation uses `tools`.
See root `bailian-preflight-report.md` for snapshot pricing and ledger boundaries.
`compose.bailian.yml` overlays `compose.yml` for the permanent real ledger; all
paid-call flags remain false pending independent review. Never run pytest there.
