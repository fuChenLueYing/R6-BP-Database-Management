# ADR 0001：本地 SQLite，生产 PostgreSQL

## 状态

Accepted for alpha.

## 背景

当前 Windows 主机没有 Docker 或 PostgreSQL 服务。任务书默认 PostgreSQL 16。

## 决策

- 本地开发使用 SQLite，以便迁移、测试、模型训练和 API 在当前机器立即运行。
- SQLAlchemy 模型和 Alembic 迁移保持 PostgreSQL 兼容。
- Docker Compose 使用 PostgreSQL 16、Redis 7 和生产 API 配置。
- 实际运行数据库必须由 `/readyz`、迁移版本和测试报告明确说明。

## 后果

- 当前环境不能声称已完成 PostgreSQL 实例级恢复或并发压测。
- 切换生产前必须运行 PostgreSQL 迁移、备份恢复、并发和 TLS 验收。
