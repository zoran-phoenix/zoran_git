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
