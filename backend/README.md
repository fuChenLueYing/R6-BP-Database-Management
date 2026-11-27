# R6-MAPBP 后端

后端使用 FastAPI、SQLAlchemy 2、Alembic 和 scikit-learn。默认本地数据库为
`backend/data/mapbp.db`，生产配置预留 PostgreSQL 16。

## Liquipedia

当前版本明确处于 `manual_only`：

- 不包含 Liquipedia 请求客户端。
- 不读取网页 HTML。
- `MAPBP_LIQUIPEDIA_API_URL` 与 `MAPBP_LIQUIPEDIA_API_KEY` 默认为空。
- 分析师通过赛事、队伍和参赛名单手工录入 API 补齐数据。

## 启动

从 `E:\zsglxt` 运行：

```powershell
.\setup-backend.ps1
.\start-backend.ps1
```

接口文档：`http://127.0.0.1:8002/docs`

完整验证：

```powershell
cd E:\zsglxt
.\verify-backend.ps1
```

## 默认本地账号

仅用于本地 alpha 夹具：

- 分析师：`analyst` / `Analyst!2026`
- 第二分析师：`zhouning` / `Analyst2!2026`
- 游客：`guest` / `Guest!2026`

生产环境必须通过环境配置替换账号、密钥与密码。

## 手工导入路径

`POST /api/v1/imports/competition-teams` 接受 JSON 行数组。`commit=false` 只返回校验预览并创建
一次性校验任务；`commit=true` 才写入 teams、competition_teams 和来源快照。

也支持 `POST /api/v1/imports/competition-teams/file` 上传 UTF-8 CSV 或 XLSX。任务状态可通过
`GET /api/v1/ingest/jobs` 和 SSE `/api/v1/ingest/jobs/{id}/events` 查看。

战术记录支持 `POST /api/v1/tactics/import/file` 的 CSV/XLSX dry-run 与提交，并可分别通过
`POST /api/v1/tactics/{id}/evidence` 和 `POST /api/v1/tactics/{id}/review` 补充证据及完成双人复核。

## 模型状态

合成数据训练的模型始终为 `candidate`，预测会在 envelope 中标记 `fallback` 和
`synthetic_fixture_probability_not_for_live_decision`。正式发布闸门不会因测试指标而放行。

全新环境首次启动时先运行 `python -m app.seed` 和 `python -m app.ml.cli`，再启动 API。
浏览器 E2E 会在独立 `.e2e-data` 数据库中自动执行相同的迁移、种子和基线训练步骤。
