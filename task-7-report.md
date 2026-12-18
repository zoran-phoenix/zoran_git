# Task7 受保护上传与持久化作业

基线 `72f1592bae437f7171a9fc93dc98cd9d98c34390`，独立实施，无子代理。根目录不存在 brief/global-context，实际读取 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/{task-7-brief,global-context}.md`，以及权威 design 的上传、PostgreSQL作业、运行时契约、API/UI段和 identity-access、document-audit、ai-assistant specs。已核验现目录为 linked worktree、分支 codex/logistics-agent-demo、Git作者为既有配置，未改身份。

## 交付范围与决定

- 新增 Document/Job 表及迁移 `b72000000001`，注册 metadata/API，真实 OpenAPI 生成客户端。只保存原件、输入版本和状态；没有启动OCR、模型、审核执行器，没有预设成功。测试结果中的 tokens/fields 均为测试直接调用状态机的显式 fixture，不进入产品执行路径。
- GitHub API实际核验 pypdf、Pillow、openpyxl、defusedxml 仓库存在且未归档；使用锁定 pypdf6.21.4、Pillow12.3.0、openpyxl3.1.5、defusedxml0.7.1。已有依赖无这些解析库，新增仅文件边界所需。来源：https://github.com/py-pdf/pypdf 、https://github.com/python-pillow/Pillow 、https://github.com/ericgazoni/openpyxl 、https://github.com/tiran/defusedxml 。未重写解析器。
- 扩展与真实格式一致，单文件20MiB/PDF20页/图片25,000,000像素/Excel解压50MiB和总5000数据行，边界均允许等值。ZIP先核验central directory、条目数量、重复/路径/加密/压缩算法和累计大小，然后逐member有界读取并校验实际长度；不向磁盘解压。拒宏、公式、外链、嵌入对象、XML实体及加密文件。不抓任意URL。
- Excel数据行口径为每表第一非空行为表头，之后累加所有表的数据行；模板身份为 `_template!A1=wm-document-invoice-v1` 或 `wm-document-packing_list-v1`。当前只做容器/模板身份安全校验，固定字段布局与内容提取后续实现，不声称内容审核完成。
- 原名只作metadata，公开document UUID与内部随机storage key独立；下载只允许认证owner，含admin跨owner404。流式64KiB，private/no-store、nosniff，不挂静态目录。预览先带Authorization下载Blob再用blob URL，不将token放URL。PDF/图片原件对照可用，Excel仅原件下载，没有伪造字段、bbox或单元格证据。
- 文件解析期间不持账号/任务锁；提交前重验账号、凭证版本与owner。`finally`仅回滚并删本次确已创建的新文件；数据库失败不删用户源文件。硬退出可能留下未提交孤立文件，本次不实现自动清理。Nginx请求体上限21MiB容纳multipart，后端仍精确限制单文件20MiB。
- 作业pending/running/succeeded/failed/interrupted，保存owner、输入版本、阶段结果、真实UTC心跳、worker/attempt。锁顺序User→Shipment→Job；claim所有参与行使用SKIP LOCKED，状态谓词复查并同事务提交。maintenance只锁job且不反向锁owner。HTTP不执行长作业。心跳超过2分钟在状态读取或maintenance调用时转interrupted；本阶段没有后台定时执行器。
- 阶段完成持久化后再排下一阶段，worker必须匹配当前attempt，旧执行器不可回写；提交复查active/owner/源版本。旧结果存历史但is_current=false且不覆盖当前。主动retry仅失败/中断、源仍有效、跳过已完成阶段；usage_unknown不自动重试。worker尚未启动时上传保持pending，UI明确说明。
- `contracts/job-v1.schema.json`是跨Python3.14/3.11协议，不共享应用源码，UUID/Decimal/UTC字符串。Task4没有源原件，因此未给案例复制假文件/假识别，待Task12补齐。
- 中文UI覆盖两profile及类型、刷新持久进度、失败/中断/主动重试、终态停止轮询。只transform/opacity、≤200ms反馈、原文退出动画复用已有函数；44px/16px、reduced-motion验证。原有任务/报价/轨迹业务代码未改。

## 真实验证记录

命令统一限定 `docker compose --env-file .env.task7 -p wm-test-task7 -f compose.test.yml`，入口127.0.0.1:18007；`.env.task7`经git check-ignore确认ignored，随机测试凭证未输出、未stage。没有删卷，没有操作其他Compose项目。最初PowerShell数组连接优先级导致env缺项，改正后才成功启动新测试栈；不把环境失败当RED。

1. `run --rm api uv run alembic upgrade head`：从空PostgreSQL18库依次迁移到基线，再升级 `a617de890002 -> b72000000001`；最终 `exec -T api uv run alembic current` → `b72000000001 (head)`。
2. 实现前 `run --rm api uv run pytest tests/integration/test_jobs.py -q --tb=short` → **2 failed**：缺少jobs模块和job-v1 schema。上传负例同命令tests/api/test_files.py → **5 failed**，其中4个真实断言404 !=422；PIL未装的一项为依赖错误，不算业务RED。
3. 首次联合测试 → **2 failed,25 passed**：SQLModel提交后expired对象model_dump缺字段；随机无扩展名被openpyxl拒绝。定位后显式refresh、以二进制流解析。再跑 → **27 passed,1 warning in8.62s**。
4. 执行权、未知用量无自动重跑、主动重试、完整阶段状态机（仅测试fixture）、停用提交、源改、锁定owner跳过、文档版本过期与JSON roundtrip，最终 `tests/integration/test_jobs.py` → **6 passed,1 warning in0.61s**。并发认领使用ThreadPoolExecutor/Barrier、两个独立真实PG连接，同job仅一次；锁住owner时其他claim即时跳过。
5. 上传覆盖PDF20/21页、20MiB与+1字节、25MP与+一列、Excel5000/5001行/跨表总行、精确50MiB与+1、PDF加密、空/伪装/截断、JPEG/PNG、宏/公式/外链/模板缺失或未知、zipbomb、路径穿越、XML实体、原件owner/另一用户/admin/匿名、DB失败清理/用户源文件不变、解析期间凭证重置。`tests/api/test_files.py`补强后 → **28 passed,1 warning in9.40s**。
6. 首轮全量 → **3 failed,250 passed**，原因上传测试待处理队列污染全局claim测试；增加测试专用独立队列fixture，产品认领逻辑未因测试改变。之后全量先253，再补强后258通过。
7. 自审发现storage key可从公开document UUID推导。先补断言 `stored.storage_key != UUID(doc.id).hex` → **1 failed in0.87s**，再改两独立随机值。修复后 `run --rm api uv run pytest -q --tb=short` → **258 passed,1 warning in39.59s**。无失败、无skip；唯一警告是基线AnyIO CallSpec2弃用。补强项部分为GREEN回归，未把全部补充测试宣称RED。
8. 独立契约：`docker run --rm --mount type=bind,source=<本项目>/contracts,target=/contracts,readonly python:3.11-slim sh -c 'pip install --quiet jsonschema && python /contracts/test_job_v1.py'`；Python3.14：Compose `run --rm api uv run --with jsonschema python /app/contracts/test_job_v1.py`。两者均输出 **job-v1 JSON Schema: valid wire and 5 invalid cases verified; no application imports**。不安装OCR/worker应用、不使用SQLite证明锁。
9. 从运行API `exec -T api uv run python -c ...app.openapi()`导出frontend/openapi.json，frontend目录 `node ../node_modules/@hey-api/openapi-ts/bin/run.js` → **Done (4 files)**；仅清理生成器行尾空白。第一次错误路径frontend/frontend未导出，不算成功；随后正确重新导出生成。
10. 本机无uv/bun；锁文件用既有API容器uv生成，解析新增5个包、既有包版本未升级，uv0.9.26将lock revision5写为3。裸uv镜像无shell/libc探测失败后改用API容器。`node ...typescript/bin/tsc -p frontend/tsconfig.build.json`成功；本机Vite缺既有rolldown binding，未删node_modules或改Bun锁。Compose `build frontend` 内真实 **bun run build → tsc && vite build → 2610 modules transformed**，生产构建成功；Nginx21MiB与动画变更后再次build成功。
11. 最终相关ruff check → **All checks passed!**，format check → **11 files already formatted**，TypeScript成功，`git diff --check`成功，Compose `config --quiet`成功。曾有fixture import重名/排序问题，已修正；未顺手格式化既有业务文件。

## 浏览器与自审

使用Edge，`PLAYWRIGHT_BASE_URL=http://127.0.0.1:18007`，`PLAYWRIGHT_EXECUTABLE_PATH=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`，根目录运行 `node node_modules/@playwright/test/cli.js test --config frontend/playwright.config.ts --project chromium --no-deps --reporter line --workers 1` 并指定用例文件。

新增documents.spec.ts真实调用API，2项桌面/390px reduced-motion均通过（25.4s）：坏格式、2/4类型选择、上传与重载、原件认证头/Blob、admin404、失败/中断与刷新、主动retry、终态3.5秒无poll请求、移动44px/16px/无动画。后来加大为超过2MiB合法PNG以验证Nginx链路。状态变更工具仅在backend/tests/utils，未注册公开测试接口、未执行假OCR。

既有22项浏览器使用临时 `task7-regression-*.spec.ts` 副本，仅改env/project至Task7，并将延误用例辅助compose run改exec；原测试及原env未改，临时文件交付前删除。首轮测试断言没有等待页面，改为toHaveCount等待。一次全量与后端验证误重叠导致账号清理，已中止，不算通过；另一轮API重启未就绪造成首项502，延误辅助run触发依赖配置重建和认证失败，该轮 **21 passed,3 failed**，随后健康检查并修正临时辅助调用再重跑。不删卷、不换已有库密码。

最终健康栈执行上述Playwright命令并过滤 `'task7-regression|documents.spec'` → **24 passed (1.5m)**，包括本次2项及既有22项，无skip。超过2MiB合法图片经真实Nginx→API上传通过；desktop/mobile延误补录真实数据库验证也通过。API/DB最终healthy。临时副本验证后仅删除本次创建的6个精确文件，不修改原测试/env，不触碰其他项目。

作者独立自审，无独立reviewer；审查范围包含owner/admin404、秘密/路径不公开、结构验证顺序、有界ZIP、事务失败清理、锁顺序、claim竞态与attempt fencing、停用/源变/过期历史、未知付费不自动重跑、客户端生成与移动状态。未声称真实OCR、模型或Task12案例原件已完成。自审发现的内部key推导问题已RED→GREEN修正；无已知未修复本次阻断项。

交付限制：没有真实OCR/模型/正式Excel字段提取，符合本任务边界；pending等待后续执行器。文件系统和PostgreSQL无法跨硬退出做同一原子事务，普通异常回滚已验证，孤立文件恢复/清理需后续明确策略。作者自审不能替代独立外部review。未做部署/merge/push。

## Fixround1（2026-12-09，恢复实施）

基线 `bbca8e26dba76c40700917c91c1173905bc025f4`。接手时 files.py、test_files.py、runbook.md 已有未提交修改，完整保留并复查后续修；没有重做Task1–6、没有子代理。实际权威报告在根目录，本轮目录中无第二份 task-7-report.md，因此只更新本文件。读取 fix1-prompt、review-result、brief 和原报告。

修复范围：去除XML全树与openpyxl二次解析，所有XML/rels共用安全回调与整本累计预算；实际非空数据行计数，允许header row1及唯一data row6000；真实PNG 5000×5000=25,000,000允许、4901×5101=25,000,001拒绝；完整XLSX的所有entry精确补齐总解压量52,428,800允许、52,428,801拒绝。原有5000/5001实际数据行、跨表累计、owner/事务等回归保留。

恢复后自审补强：Expat在start回调前可能缓存巨型未闭合token，ElementTree也缓存不同展开名。新增BoundedXMLParser每次最多8KiB、未完成token≤64KiB，最多多输入1字节即413；每次feed清除_names及Expat intern缓存。命名空间URI限制1024字符，在展开属性之前拒绝，避免单token内长URI×多属性放大。上述使用既有defusedxml/标准库Expat，无新依赖；GitHub来源沿用原报告已实际核验的成熟库。单值追加前累计检查，整本节点/文本/共享字符串累计，深度每part检查；不保留普通文本，不构树，不二次解析。保留的模板定位字典、标记索引受节点/文本/共享字符串预算约束。

默认资源限：2,000,000节点、64层、128Mi累计字符（含展开标签/属性/命名空间）、500,000共享字符串、1,000,000字符单值、65,536字节未完成token、1024字符namespace。正常OOXML namespace远小于1024，普通模板不需巨大属性/标签；极宽或异常复杂模板可明确413。这是资源策略，不声称兼容所有生产模板；未做生产模板全集或进程RSS压测。单个完成token可能在最后一次至多8KiB feed内触发回调，但不会先累积到50MiB；namespace限制进一步约束展开倍增。ZIP每次最多64KiB，声明总量先验、实际长度累计校验，所有XML part一律受限。

真实命令与结果（均仓库根目录；完整Compose前缀如下，不输出env内容）：

```text
C = docker compose --env-file .env.task7 -p wm-test-task7 -f compose.test.yml
C run --rm api uv run --frozen alembic upgrade head
  exit 1: Failed to fetch https://pypi.org/simple/hatchling/; tls handshake eof
C run --rm api uv run --frozen pytest tests/api/test_files.py -q --tb=short
  exit 1: 同一hatchling TLS错误（环境失败，不算RED）
C run --rm api uv run --no-sync alembic upgrade head
  exit 0: Context impl PostgresqlImpl; Will assume transactional DDL
C run --rm api uv run --no-sync alembic current
  exit 0: b72000000001 (head)
C run --rm api uv run --no-sync pytest tests/api/test_files.py -q --tb=short
  恢复后首次运行：54 passed, 1 warning in 14.39s
C run --rm api uv run --no-sync pytest tests/api/test_files.py -q --tb=short -k large_tokens
  新回归RED：9 failed, 54 deselected, 1 warning in 2.93s
  真实长属性/标签/注释在extra.xml、extra.rels、xl/styles.xml均202 != 413
C run --rm api uv run --no-sync pytest tests/api/test_files.py -q --tb=short
  token修复后：63 passed, 1 warning in 16.36s
C run --rm api uv run --no-sync pytest tests/api/test_files.py -q --tb=short -k 'unfinished_token or namespace_expansion'
  1 failed, 1 passed, 63 deselected, 1 warning in 0.77s
  未完成属性在零节点回调前已拒绝；namespace回归RED为202 != 413，随后修复
C run --rm api uv run --no-sync pytest tests/api/test_files.py tests/integration/test_jobs.py -q --tb=short
  71 passed, 1 warning in 17.67s
C run --rm api uv run --no-sync pytest -q --tb=short
  首次全后端：295 passed, 1 warning in 46.89s
C run --rm api uv run --no-sync ruff check app tests
  exit 1: 3 existing I001 at app/api/main.py:1, app/initial_data.py:1, app/models.py:84
  git diff --exit-code HEAD -- backend/app/api/main.py backend/app/initial_data.py backend/app/models.py
  exit 0（这些文件本轮无修改；遵守不修改无关代码的要求，未修旧排序）
C run --rm api uv run --no-sync ruff check app/domain/documents/files.py tests/api/test_files.py
  exit 0: All checks passed!
C run --rm api uv run --no-sync ruff format --check app/domain/documents/files.py tests/api/test_files.py
  exit 0: 2 files already formatted
```

Ruff初次误用--fix遇到只读挂载E902，未改动挂载配置；随后按诊断精确手改测试导入与格式，常规check通过。使用镜像已安装环境的--no-sync避免无必要联网构建，不更改依赖或锁文件。没有无限重试同一阻塞。

原始RED证据未重建、未覆盖：`.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-7-fix1-run.log:2812` 为 **18 failed,30 passed**，包含稀疏行及XML资源攻击；`:3297`、`:3487`各为历史 **1 failed,53 passed**，最后一次实际为跨part节点计数fixture误设预算。本轮先验证当前状态54通过，未把旧日志后续修改视为已验证；新token/namespace RED均为本轮真实运行。精确+1边界及后补单值跨part测试为GREEN回归，不伪称每项都有独立RED。

自审逐项：无fromstring/TreeBuilder/openpyxl产品解析路径；同一目标累计所有XML/rels预算且每part重置局部状态；中央目录先检查再打开member；稀疏行号不参与上限；共享字符串模板与ZIP顺序反转仍通过；属性/token/namespace在小有界输入内限制，文本不累积整份；失败仍由既有边界统一捕获，HTTPException向上冒泡。只改文件解析、对应测试、runbook及本报告。不改UI，不重复24项浏览器/build；不操作其他项目，不删卷，不输出密钥，不部署/merge/push。独立复审留给controller。

最终补强后全量命令 `docker compose --env-file .env.task7 -p wm-test-task7 -f compose.test.yml run --rm api uv run --no-sync pytest -q --tb=short` → **299 passed, 1 warning in 47.38s**，exit 0，无skip、无失败；新增4项覆盖单值文本在extra.xml/styles/worksheet/extra.rels的实际解析拒绝。图片用例同时断言尺寸乘积精确等于25,000,000/25,000,001。唯一warning仍为基线AnyIO CallSpec2弃用。最终相关Ruff及格式检查如上均通过；全仓Ruff仍有上述3处基线I001，未宣称全仓lint通过。相关验证命令完整通过，功能修复已完成；全仓lint清零受本轮禁止修改无关代码的范围限制。

提交前验证命令：`git diff --check`、精确 `git add backend/app/domain/documents/files.py backend/tests/api/test_files.py docs/runbook.md task-7-report.md`、`git diff --cached --check`、`git diff --cached --stat` 与完整暂存diff审阅。提交命令 `git commit -m "fix: bound workbook XML parsing and verify exact upload limits"`；实际SHA以交付消息及Git记录为准，不把尚未执行的commit写成已成功。

## Task7 Fixround2（2026-12-10，本地时间）

基线 `fbbe453e1000686c8b4fd68cbcabea918a5300ea`，接手工作区干净，独立实施、无子代理。已读 `.superpowers/sdd/2026-12-08-build-logistics-agent-demo/task-7-review-attempt1-result.md` 新增 P2、fix2-prompt 及本报告末尾。仅恢复删除二次解析后遗漏的 workbook content type 校验，不重做原三项、不扩大任意 Excel 支持。

沿用既有 defusedxml 有界回调；仅在 `[Content_Types].xml` 正确 package content-types namespace 的 Types 根节点下，接受直接 Override 子节点的 `/xl/workbook.xml` 与精确普通 XLSX workbook MIME。错误 workbook 类型立即422，缺有效声明在所有 ZIP member 读取完成后422。只增加两个布尔状态，无树、无 openpyxl 产品二次解析、无额外读取或缓存；节点/深度/累计文本/单值/共享字符串/token/namespace 检查路径不变。有效声明不提前结束 XML 或 ZIP 解析。

真实 XLSX 由 openpyxl 保存后仅替换声明 entry。11个负例覆盖空 Types（有/无namespace）、Default冒充、错误根/子namespace、错误类型/路径（含缺少前导斜线）、宏类型、嵌套Override、错误根元素。每个负例断言422、SQLAlchemy init事件未构造Document/Job、数据库ID集合未新增、独立临时目录无文件残留。正例保留完整正常声明，改为namespace前缀，invoice/packing_list各测试ZIP正反排序；原有正常模板回归继续保留。将声明entry加入既有5类XML预算、3类大token及namespace攻击测试。

真实命令输出（根目录；C表示 `docker compose --env-file .env.task7 -p wm-test-task7 -f compose.test.yml`）：

```text
git rev-parse HEAD
  fbbe453e1000686c8b4fd68cbcabea918a5300ea
docker info --format '{{.ServerVersion}}'
  28.0.4
C run --rm api uv run --no-sync alembic current
  b72000000001 (head), exit 0
C run --rm api uv run --no-sync pytest tests/api/test_files.py -q --tb=short -k invalid_workbook_content_types
  最终有效RED: 9 failed, 1 passed, 77 deselected, 1 warning in 3.21s
  九例均202 !=422；宏类型原本422。此时尚未改产品代码。
C run --rm api uv run --no-sync pytest tests/api/test_files.py -q --tb=short
  首次GREEN: 87 passed, 1 warning in 22.87s
  补强后: 93 passed, 1 warning in 24.18s
C run --rm api uv run --no-sync pytest tests/api/test_files.py -q --tb=short -k content_types_with_namespace_prefix
  完整声明fixture补正后: 4 passed, 89 deselected, 1 warning in 1.39s
C run --rm api uv run --no-sync pytest -q --tb=short
  323 passed, 1 warning in 53.57s
C run --rm api uv run --no-sync ruff check app/domain/documents/files.py tests/api/test_files.py
  All checks passed!, exit 0
C run --rm api uv run --no-sync ruff format --check app/domain/documents/files.py tests/api/test_files.py
  2 files already formatted, exit 0
C run --rm api uv run --no-sync ruff check app tests
  Found 3 errors: 既有I001 app/api/main.py:1, app/initial_data.py:1, app/models.py:84
git diff --exit-code fbbe453 -- backend/app/api/main.py backend/app/initial_data.py backend/app/models.py
  exit 0（上述文件未改，不顺手修无关导入）
```

过程问题如实记录：最初使用pytest.fail阻断构造导致TestClient portal失效，第二次替换模型为函数影响SQLAlchemy inspect；这两次不是有效HTTP RED。改为init事件监听后取得上述真实九项202断言RED。后补错误根元素和正例/资源预算为GREEN回归，不伪称全部独立RED。Ruff最初提示两项未用事件参数和格式差异，精确修正后check/format均通过。首次全后端末段与额外4项fixture回归短暂重叠，虽然均通过，为消除共享库清理影响另串行重跑全后端，结果见下文。唯一warning为原有AnyIO CallSpec2弃用。

GitHub参考源先尝试既有openpyxl reader源码，PowerShell报TLS EOF；随后defusedxml GitHub API请求DNS解析失败。未据此声称本轮联网核验成功，沿用上轮已核验的成熟依赖与现有实现，无新依赖。Docker已运行，未启动Desktop；仅使用wm-test-task7，不输出env/secret、不删卷、不操作其他项目。

作者独立自审：校验发生在原有资源检查之后，声明状态跨ZIP条目保留，局部根状态每part重置；namespace按展开名比较，前缀不影响；错误类型不能用后续正确声明覆盖；所有条目仍受整本预算约束；拒绝发生在创建作业/单证之前，已有finally清理临时原件。产品改动20行，范围仅files.py、test_files.py和本报告。未改UI，按指令不重跑24项browser/build；无生产模板全集/RSS压测，不声称任意Excel兼容；全仓Ruff三处基线I001保留。无部署/merge/push。

最终串行复验：`C run --rm api uv run --no-sync pytest -q --tb=short` → **323 passed, 1 warning in 52.96s**，exit 0，无skip、无失败。`git diff --check` exit 0；精确暂存上述三个文件，执行暂存diff检查与审阅后提交 `fix: validate streamed XLSX workbook content type`，实际SHA以Git记录和交付消息为准。Task7 Fixround2功能修复DONE，相关Ruff通过；全仓lint保留明确的三个基线问题。
