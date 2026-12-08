# 上游来源

本项目以 [Full Stack FastAPI Template](https://github.com/fastapi/full-stack-fastapi-template) 为底座，固定来源提交 `a79cf1cd4c4b3884b24a9361844726736ae423fb`。该项目使用 MIT 许可证，原文保留在根目录 `LICENSE`。

从该提交选取 FastAPI/SQLModel/Alembic/JWT、PostgreSQL、React/TypeScript/Vite、shadcn/ui、TanStack Router/Query 及基础测试和布局。移除了公开注册、邮件找回、示例 items 和相关入口。保留上游 `uv.lock` 与 `bun.lock`，锁文件对应上游固定版本；更新依赖时必须重新生成对应锁文件并验证构建。

本地 API 容器使用 Python 3.14。后续 OCR worker 独立使用 Python 3.11 CPU 运行时，避免强行混合未验证的依赖。业务规则、账户隔离和界面功能在后续任务逐步加入；本提交只提供可运行底座。
