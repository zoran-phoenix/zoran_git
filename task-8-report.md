# Task8 实施报告

状态：CONCERNS。BASE `892bd24`。独立实施与作者自审，无子代理。OCR/数据库/运行时实现已运行；表格网格准确率未达可靠单元格恢复，不能宣称Task11或真实业务提取验收通过。

## 输入与范围

先读 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/{task-8-brief.md,global-context.md}`（根目录无这两个文件），Task7 jobs service/models/schemas、Document存储/上传逻辑、job-v1契约、design的运行时/任务/真实提取段。HEAD核对892bd24，工作区起始干净。只修改worker、契约、Compose/env示例、合成输入和操作说明；没有业务HTTP、云调用、UI、Task11模型或假OCR。

## 来源、版本与兼容性

GitHub官方 PaddlePaddle/PaddleOCR v2.9.1 ref：`07603421c20a96bb94bb87d0c4211032527ae706`。GitHub API ref及contents读取ppstructure/predict_system.py，核对PPStructure真实layout/table/OCR复用与返回值。raw.githubusercontent连接两次EOF，contents API成功，未改用非官方模型。

最终Python **3.11.18**，Linux x86_64 / glibc2.41 / Docker Desktop WSL2 kernel6.18.58.1，Intel Core Ultra7 255HX（20核，推理线程限2）。API保持Python3.14。基础镜像python:3.11-slim固定digest `7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34`。uv0.9.26；Paddle2.6.2、PaddleOCR2.9.1、numpy1.26.4、PyMuPDF1.24.14、Pillow13.0.0、OpenCV4.11.0.86、jsonschema4.26.0、psycopg3.3.10、pytest9.2.0、setuptools79.0.1。完整实测依赖固定worker/pyproject.toml与独立uv.lock，Linux x86_64环境；不在根workspace添加worker。

两个真实底层问题及定位：

- Paddle先于OpenCV导入会在inflateReset2 SIGSEGV；分别重现两种导入顺序，cv2先导入成功。
- 识别predictor在self_attention_fuse_pass SIGILL；独立det predictor成功，rec删除该pass后成功。上游强制switch_ir_optim(True)，ir_optim=False无效。仅构造predictor期间删除该pass，然后还原工厂。不切GPU/ONNX/云，也不吞掉原生失败。

5模型：PP-OCRv4 det/rec、mobile v2 angle classifier、Chinese SLANet、CDLA picodet layout。**15文件SHA-256完整列于worker/model-hashes.json**，初始化执行逐文件校验。PPStructure即使关闭formula也下载公式模型，禁用公式并令未使用的formula路径指向已安装rec文件，未加载公式predictor，避免范围外下载。

## 首次下载与CPU耗时

第一次镜像构建apt HTTP502（exit100，不算TDD红灯）；第二次官方HTTPS成功，apt阶段190.8秒。探测pip依赖安装271.1秒，其中下载约221秒。正式冻结镜像uv sync再次实装成功（模型不打入镜像）。

模型缓存首次真实填充：det约9秒，rec290秒（进度条10720KiB），cls约6秒；后续table+layout及构造42.42秒。总首次模型下载约347秒，加端点握手/初始化开销，未精确单列table/layout各自时间。没有模型下载失败或超过3次重试；沿用官方最多3次下载限制。

缓存模型单进程真实识别计时（含逐模型hash校验及首次加载）：PNG9.310秒（20tokens），JPEG2.536秒（20tokens），2页PDF5.844秒（21+21tokens），EXIF旋转JPEG2.476秒（20tokens）。实测输入1400×1800，PDF144DPI真实逐页渲染。样本原创无隐私，用Pillow/WenQuanYi/PyMuPDF生成，源代码及PNG/JPG/EXIF/2页PDF均提交；没有预置OCR输出。

## TDD与验证命令结果

下文C前缀：`docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml`；ignored env复制Task7另设18008及随机worker密码，不输出秘密。探测docker run均只挂本仓库、独立测试卷/network；详细临时日志位于ignored任务工作区task8-*.log。没有全局安装配置，没有删除卷或操作其他项目。

1. API旧镜像直接跑新测试最初缺jsonschema：环境错误，不计红灯。`C run --rm --no-deps -v <repo>/worker:/task8:ro api uv run --with jsonschema pytest /task8/tests/test_contract.py /task8/tests/test_ocr_smoke.py -q -p no:cacheprovider --tb=short` → **5 failed**，缺app.contract/app.ocr，明确接口红灯。
2. Python3.11探测镜像同测试 → **4 failed / 1 passed**（契约已绿、OCR待实现）；DB接口测试先缺app.jobs红灯。
3. 真实PostgreSQL初始化：`C up -d --wait db`；`C run --rm --no-deps api uv run --frozen alembic upgrade head` →全部迁移成功。独立受限角色provision一次性成功。DB集成首次 **5 failed / 8 passed**，失败为OCR接口缺失；真实实现后 **14 passed**。
4. 实际Paddle文字/版面/表格探测成功：商业发票、Invoice、SKU-001真实识别；text0.844秒、structure1.961秒。最初smoke **4 passed**；加强HTML单元格精确断言后 **1 failed / 3 passed**，真实暴露SLANet合并行。调整table尺寸768/1024及合成行高均未解决，未修改模型结果伪装通过。
5. 契约明确tables.cells为真实table-crop OCR文本片段（不保证网格），HTML原样保留，断言真实片段text==SKU-001；**4 passed**。这满足真实表内文字证据，但不满足“可靠HTML网格单元格”的更强解释，见CONCERNS。
6. 含hash、全部集成及负例的探测完整suite：**21 passed / 7 warnings /27.64秒**。
7. `C build worker` →冻结镜像构建成功；`C run --rm --no-deps worker-tests` → **21 passed /8 warnings /27.94秒**，真实Paddle/真实PG，无skip。测试fixture用单独TEST_ADMIN_DATABASE_URL建/清自己UUID数据；生产调用使用受限DATABASE_URL。
8. `C run --rm --no-deps worker uv run --frozen pytest tests/test_ocr_smoke.py tests/test_contract.py -q --tb=short` → **5 passed /7 warnings /19.18秒**，非root10001、只读root/uploads、模型卷可持久化。`worker id` → uid10001 gid10001。
9. Python3.11：`C run --rm --no-deps worker python /app/contracts/test_job_v1.py`与test_ocr_v1.py均通过；Python3.14 API镜像`uv run --with jsonschema python /app/contracts/test_job_v1.py`及test_ocr_v1.py均通过；3.14直接运行worker纯契约测试也 **1 passed**，未导入OCR或backend app。
10. `C run --rm --no-deps api uv run --frozen pytest -q --tb=short`：基线 **323 passed /55.88秒**；最终 **323 passed /56.97秒**。既有AnyIO CallSpec2弃用警告1项。
11. `ruff check --select F` worker/app、tests、provision →全部通过；git diff --check通过。production/test Compose config --quiet通过（production配置核对显式临时占位值，无实际连接）；默认config --services仅db/api/frontend/worker，worker-tests仅tests profile。
12. `C up -d --wait --no-build api frontend worker`成功，frontend复用未改Task7镜像；四服务运行，API/db健康，前端HTTP页面成功。测试期间停止本任务常驻worker避免抢队列，suite结束恢复worker。未改前端，不跑browser或重新构建前端。

warnings：PaddleOCR/setuptools/pkg_resources、PyMuPDF SWIG弃用；测试关闭cacheprovider时cache_dir配置警告1项，无测试跳过。探测先创建模型卷，Compose提示该卷无Compose创建标签；保留卷，未为消除警告重建。

## 安全与阶段行为自审

作者按完整需求及code-reviewer清单自审，强度弱于独立评审（用户明确不使用子代理）。

- owner→shipment→job事务锁顺序与Task7一致，竞争claim用SKIP LOCKED；heartbeat线程15秒、2分钟失效；所有完成/失败/心跳校验worker_id+attempt+stage，旧attempt无法覆盖新attempt。真实独立连接竞争/跳过锁/失效/显式retry均测。
- 停用/强制改密/发货及Document版本在claim复查；完成再查owner/source，stale结果留history同时failed。心跳停用立即失败；跨尝试旧结果拒绝。
- JSON schema验证后写OCR；pending structure，下一次明确failed/model_unavailable，保留OCR；绝不全链succeeded，不自动调用云。错误边界记录类别和异常类型，不记录全文/secret。
- worker DB角色无superuser/建库/建角色；仅User身份列、Shipment版本列读取（行锁所需id列UPDATE），Document读取及Job必要状态列更新。测试证明不能读password hash、改shipment版本、删job、改document。
- 原件只从可信Document映射、内部32hex key解析，禁止symlink/越目录，核对文件size和SHA-256。worker只读uploads、非root、cap_drop ALL/no-new-privileges/read_only root；模型独立持久卷。测试服务才有fixture写原件/admin DB权限。
- 停止信号停止接新任务并等待当前任务；硬杀/native崩溃/数据库连接错误不假成功，lease到期转interrupted后用户主动retry。已实测子进程worker认领后SIGKILL，确认无结果、过期interrupted、不自动重试，主动retry后真实OCR成功（22 passed/29.27秒）。另用pg_terminate_backend真实断开worker连接，后续锁定提交抛OperationalError，结果为空、租约最终interrupted（单项1 passed）；不是整Docker网络断网。

## CONCERNS / 未完成门槛

1. SLANet真实HTML有相邻行合并，tables.cells是实际OCR片段，不是可靠网格cell。未达到更强的精确结构恢复验收；无业务单据准确率承诺。后续需改进/选择兼容表格模型并以独立验收集验证，不能靠把片段改名宣布网格通过。
2. 无方向元数据的任意90度扫描未自动纠偏；EXIF方向和180度文本分类已真实执行。bbox是正向渲染图坐标，消费者需使用同一画布。
3. Task11无key/未实现，结构化明确model_unavailable，真实全链验收阻塞。
4. 已执行SIGKILL与PostgreSQL真实连接断开注入；没有整Docker网络断网、没有浏览器回归（明确要求且UI未改）。本次不标DONE。


最终故障注入后全量验证：`C run --rm --no-deps worker-tests uv run --frozen pytest -q --tb=short` → **23 passed /7 warnings /29.57秒**，含SIGKILL、真实PG连接断开、真实OCR与数据库。新增故障测试为既有中断行为刻画测试（首次即绿），不冒称它们经历RED→GREEN；产品接口与表格证据的RED记录见上。最终ruff F检查与diff检查通过，四服务已恢复运行。


## Fixround1（2026-12-10，BASE 698f30a）

独立修复，未使用子代理。已阅读本任务目录task-8-review-result.md、task-8-brief.md和本报告。仅处理三个finding与附带的predictor前hash顺序；未改样本图片、依赖版本、模型、UI或业务答案。

### 根因、实现与attempt计数

1. 表格：原cells确实是boxes/rec_res文字框。独立尝试#1（上轮尺寸768/1024调整）失败，#2（上轮合成行高调整）失败；原task8-cell-red.log、task8-cell-compact.log等保持原样。此次#3采用GitHub OpenCV 4.11.0官方morph_lines_detection.py方向形态学管线（GitHub contents API真实读取成功），以横纵线mask的RETR_CCOMP子轮廓获取闭合单元格，再按坐标聚合真实页OCR tokens。没有硬编码SKU、表格坐标、行列数；不再调整图片。SLANet html原样保留，片段改名text_regions；cells现在是真实闭合线框，可含空格，未检测闭合线框则为空。精确SKU-001断言同时要求网格bbox明显包围文字bbox，防止文字片段冒充。真实PNG/JPEG/EXIF JPEG/两页PDF全部通过。累计三次尝试、前两次失败、第三次成功，因此未触发三次失败BLOCKED。独立双尺度四格测试检查边框、同格多token聚合、空格和无边框时不造格（测试为实现后补充，不冒称先红）。
2. pulse：账号停用先使job failed，随后lost与running校验拒绝历史。修复仅允许finish在owner_inactive/ocr失败状态下继续校验同worker+attempt+stage及2分钟租约并保存历史；始终保持failed/ocr，即使账号恢复也不推进。真实15秒pulse同步等待后才进行真实OCR，覆盖停用、重新启用、replacement attempt、过期四种时序；旧attempt和过期结果不写入。修复尝试#1成功。
3. DB：真实常驻python -m app.main在finish锁定连接被pg_terminate_backend后exit1。仅在main轮询边界捕获psycopg.Error，记录异常类型、等待2秒后以新连接继续轮询；不重放run_one，不改pending/failed/interrupted语义。进程测试用PGAPPNAME定位真实锁等待连接并终止，证明进程存活、不确定作业无结果且attempt仍1、过期interrupted、显式retry后同进程保存真实OCR。首次测试需清除pg_stat_activity事务快照才看到新连接，该测试问题日志保留；不计产品修复失败。修复尝试#1成功。
4. hash：沿用已有predictor工厂兼容补丁，在上游下载完成后、调用真实native create_predictor之前验证该模型目录清单内全部文件；未列清单直接拒绝。没有改变首次下载路径。损坏模型测试确认真实predictor从未进入。修复尝试#1成功。

### 真实命令与输出

以下C为完整前缀：`docker compose --env-file .env.task8 -p wm-test-task8 -f compose.test.yml`。原日志与本轮日志均保留在ignored `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/`，没有覆盖原失败证据或输出secret。

- RED：`C run --rm --no-deps worker-tests uv run --frozen pytest tests/test_ocr_smoke.py tests/test_jobs.py -k 'real_chinese or real_pulse or resident_process' -q --tb=short` → `4 failed, 2 passed, 21 deselected, 7 warnings in 120.64s`。原始输出：`assert 121.0 < (120.0 - 10)`；pulse disabled/reactivated均`KeyError: 'ocr'`；进程测试首次统计快照超时。日志task8-fixround1-red.log。
- DB明确RED：`C run --rm --no-deps worker-tests uv run --frozen pytest tests/test_jobs.py -k resident_process -q --tb=short` → `1 failed, 22 deselected in 11.23s`；`resident worker exited after DB disconnect`，`poll() == 1`，`psycopg.errors.AdminShutdown: terminating connection due to administrator command`，栈为main→run_one→finish→locked_execution。日志task8-fixround1-db-red.log。
- hash RED：`C run --rm --no-deps worker-tests uv run --frozen pytest tests/test_ocr_smoke.py -k model_integrity -q --tb=short` → `1 failed, 4 deselected, 7 warnings in 4.42s`；`Failed: predictor loaded before model integrity check`。日志task8-fixround1-hash-red.log。
- GREEN：`C run --rm --no-deps worker-tests uv run --frozen pytest tests/test_ocr_smoke.py tests/test_jobs.py -k 'real_chinese or real_pulse or resident_process or model_integrity' -q --tb=short` → `7 passed, 21 deselected, 7 warnings in 102.10s`。日志task8-fixround1-green.log。
- 完整worker suite：`C run --rm --no-deps worker-tests uv run --frozen pytest -q --tb=short` → `31 passed, 7 warnings in 114.42s`。含真实OCR、DB、pulse、SIGKILL、断连及显式retry恢复，无skip。日志task8-fixround1-suite.log。
- `C build worker` → `worker Built`，冻结依赖缓存复用，基础镜像registry元数据等待约90秒后成功。日志task8-fixround1-build.log。
- 非root：`C run --rm --no-deps worker uv run --frozen pytest tests/test_ocr_smoke.py tests/test_contract.py -q --tb=short` → `8 passed, 7 warnings in 18.64s`。日志task8-fixround1-nonroot.log。
- `C run --rm --no-deps worker python /app/contracts/test_ocr_v1.py`和test_job_v1.py → `OCR v1 contract valid and malformed coordinates rejected`、`job-v1 JSON Schema: valid wire and 5 invalid cases verified; no application imports`。Python3.14 api以`uv run --with jsonschema python /app/contracts/<同文件>`均输出相同通过结果。
- 宿主uvx不可用（环境失败，不计TDD红灯）；改为`C run --rm --no-deps -v <repo>/worker:/task8:ro api uv run --with ruff ruff check --select F /task8/app /task8/tests /task8/provision.py` → `All checks passed!`。`git diff --check`与`C config --quiet`通过。
- `C up -d --wait --no-build worker` → worker重新创建并启动；`C ps`四服务运行、api/db健康；`C exec -T worker id` → `uid=10001 gid=10001 groups=10001`。不删卷、不操作其他项目。

### 作者自审

使用requesting-code-review检查项自行审阅完整diff及调用链，遵照用户不使用子代理；不能冒称独立第三方评审。没有在业务函数吞DB错误，只有常驻主循环边界重连。failed历史通道仍有worker/attempt/stage/heartbeat fencing；retry竞争在相同锁序内拒绝旧结果。闭合线框恢复只承诺此任务的有线网格门槛，原始SLANet HTML仍可能合并行；无框/断线/倾斜业务表格准确率未验证。text_regions是新明确命名，已有历史JSON不改写，未来消费者必须区分上轮旧cells语义。本轮没有任何消费者读取tables.cells；backend contracts回归另列最终结果。

未验证：空模型卷重下载、整Docker网络断网、其他CPU、真实业务95%准确率和Task11；均未扩展为本次修复要求。UI未改，按要求不重跑browser。保留既有Paddle/pkg_resources/PyMuPDF弃用警告及既有模型卷标签warning。

最终backend：`C run --rm --no-deps api uv run --frozen pytest -q --tb=short` → `323 passed, 1 warning in 56.44s`，既有AnyIO CallSpec2弃用警告；日志task8-fixround1-backend.log。本轮三个finding修复状态DONE（限Task8本次修复验收，不代表Task11/真实业务整链DONE）。
