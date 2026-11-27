# R6-MAPBP v1.2 全栈 Alpha

本目录是依据 `R6-MAPBP v1.2 自动化构建任务书 A1.1` 制作的本地赛前战术分析与 BP 决策应用。

当前版本包含 React 前端、FastAPI 后端、SQLAlchemy/Alembic 数据库、规则状态机、
机器学习基线、本地原生服务和自动化测试。当前验收范围仅限本机；域名、公网证书、
外部告警与正式上线签字不纳入本轮范围。

## 已实现范围

- 赛前工作台：不再要求分析师选择或绑定快照；先选择已记录赛事，再在“当前对阵”中加载该赛事确认队伍的全部可能对阵组合，也可从全局队伍库新建任意对阵；支持攻防/行动方切换、情景、真实地图卡、veto、系列赛模拟、区间与证据闸门。
- BP 决策台：分析师可切换 BO1/BO3/BO5 三套规则，规则约束选图、禁图、选边与决胜图，真实地图模型概率驱动系列赛 EV/P10、主备诱饵、不可变预测和签署确认。
- BP 编辑：从第 1 步开始，不预填动作；点击历史步骤可回退并重新选择。
- 赛事地图池：默认 9 图，可自定义为 7 或 9 图并版本化修改；单场选择对应规则版本。
- 赛事队伍库：全局手动队伍、任意赛事参赛关系筛选、赛事名单导入、档案/别名维护、现役 5 人及教练/分析师赛训组更新、删除和独立战术入口。
- 数据与快照：来源、截止时间、可计算质量报告、哈希、SSE 任务、发布阻断、任务日志与 JSON 导出。
- 审核队列：原值/建议值逐字段差异、理由、乐观并发、接受/拒绝和 superseded 撤销。
- 战术知识库：队伍、地图、禁选干员组合和复核状态可组合筛选；支持手动样本量与胜负次数、五人唯一干员、默认玩家映射、CSV/XLSX dry-run、证据检索、VOD、双人复核与标签表。
- 战术主标签：分析师可新增、改名、删除未使用标签或停用已被引用的标签。
- 赛后闭环：不可改写预测关联、原值/纠错、预测-实际 diff、分类审核、候选 JSON 导出和训练闸门。
- 模型治理：真实模型卡追溯、候选训练、拒绝、阶段推进、按类型唯一 production 指针、受约束回滚、漂移与发布历史。
- 身份与审计：管理员/分析师/游客三层权限、全模块权限矩阵、root 首次密码绑定、分析师账号生命周期、403 记录与追加写操作日志。
- API 联调：登录真实 FastAPI、读取队伍/快照/审核/模型数据，完成名单/比赛/回合导入、战术证据复核、地图/veto/系列赛预测、反馈、训练和 BP 签署。
- 后端 API：认证、赛事/队伍读取、手工参赛队/比赛/回合导入、每队模型范围、战术、预测、决策签名、反馈、审计、模型训练与发布。
- 数据库：29 类核心业务表，另有 `users` 和 `audit_events` 支撑三层角色与追加写审计。
- 机器学习：Beta-Binomial 地图基线、scikit-learn veto 动作模型、TF-IDF 战术检索、
  离线 RL 安全门槛与 OPE 工具，以及按数据门槛启用的可选 PyTorch Set Transformer。

## 技术与环境

- React 19 + TypeScript
- Vite 7
- ECharts 5（按需注册折线、条形和雷达图）
- Lucide 图标
- pnpm 11
- Python 3.12 + FastAPI + SQLAlchemy 2 + Alembic
- scikit-learn + NumPy + SciPy
- 本地 SQLite 开发数据库；PostgreSQL 16 + Redis 7 部署配置

当前依赖已安装在本目录，pnpm 存储与缓存也位于项目内，避免向 C 盘写入额外的开发缓存。

## 启动

当前本地日常使用推荐直接双击：

```text
E:\zsglxt\Start-R6-MAPBP.cmd
```

该启动器会按需启动本地服务、构建最新前端，并以 Edge 应用窗口打开：

```text
http://127.0.0.1:4176
```

GUI 模式只监听回环地址，不需要域名、可信证书或处理 HTTPS 证书警告；前端仍通过同源
`/api` 路径调用本地 FastAPI。现有 `https://127.0.0.1:8443` 保留为 B17 验收入口。

首次安装后端：

```powershell
cd E:\zsglxt
.\setup-backend.ps1
```

同时启动前后端：

```powershell
cd E:\zsglxt
.\start-all.ps1
```

- 前端：`http://127.0.0.1:4175/`
- 后端文档：`http://127.0.0.1:8002/docs`
- 健康检查：`http://127.0.0.1:8002/healthz`

生产构建：

```powershell
.\build.ps1
.\preview.ps1
```

构建输出位于 `E:\zsglxt\dist`。

后端验证：

```powershell
.\verify-backend.ps1
```

浏览器 E2E 与完整验证：

```powershell
pnpm run test:e2e
.\verify-all.ps1
```

本地开发服务与 E2E 分离：E2E 固定使用 `8012/4181` 和独立 `backend/.e2e-data` 数据库；测试启动前会清理
该测试库，避免污染开发数据库。最终结果与截图写入 `artifacts/e2e` 和
`artifacts/acceptance/B15`。

B15 自动化使用 `llj / UatLlj!2026` 和 `nado / UatNado!2026` 两个本地分析员账号执行
Playwright pre-run。该结果验证登录、预测、7 步 BP 和签署路径及 10 分钟上限，但
自动 observation 的 `human_attested` 仍为 `false`。项目用户已于 2026-11-25
单独确认 llj/nado 完成 UAT、无问题且符合时限，确认记录保存在
`docs/B15-UAT-attestation.json`。

## 角色演示

右上角“分析师 / 游客”为演示身份切换。

- 管理员：拥有分析师全部业务权限，并可创建、停用、启用和注销分析师。
- 分析师：可执行同步、审核、战术新增、BP 签署、模型发布和回滚。
- 游客：全模块可浏览，写操作按钮禁用，BP 合法的只读查看仍可操作。

身份偏好保存在浏览器 `localStorage`，右下角小按钮可恢复分析师身份。

连接真实 API：

1. 点击顶部 `API 在线`。
2. 使用本地 Alpha 账号登录。
3. 徽标变为 `API · admin`、`API · analyst` 或 `API · guest`；支持页面会切换为真实数据库数据。

离线页面保留合成夹具并明确标识，不会将本地假数据伪装为 API 结果。

后端本地 Alpha 账号：

- 管理员：`root`；密码由第一次登录输入自动绑定
- 分析师：`analyst` / `Analyst!2026`
- 第二分析师：`zhouning` / `Analyst2!2026`
- UAT 分析师：`llj / UatLlj!2026`、`nado / UatNado!2026`
- 游客：`guest` / `Guest!2026`

`root` 首次登录前不存在固定密码。首次登录请求会原子保存输入值并立即登录，之后必须使用
已保存密码。该首次认领机制只允许当前回环部署，不适用于公开网站。
详细账号生命周期见 `docs/runbooks/admin-account-management.md` 和
`docs/access-control.md`。

## 目录

```text
src/
  components/       应用壳、图表、弹窗和共享 UI
  pages/            9 个业务页面
  data.ts           明确标注的 alpha 合成夹具
  types.ts          前端领域类型
  styles.css        设计令牌、应用壳和公共组件
  pages.css         页面布局、响应式与打印样式
docs/
  任务书映射.md     需求、页面和交互的对应说明
  后端与模型实现.md  数据库、接口、规则和机器学习实现说明
  completeness-audit.md  完整性复核与下一阶段闸门
  governance.md      基线、任务状态与治理
  adr/               架构决策记录
  openapi.json      导出的 API 契约
backend/
  app/              FastAPI、数据模型、规则、服务与 ML
  alembic/          数据库迁移
  tests/            API、权限、规则和模型测试
  data/mapbp.db     本地开发 SQLite 数据库
  artifacts/models/ 本地模型制品
```

## 外部数据源边界

- `MAPBP_LIQUIPEDIA_MODE=manual_only`
- `MAPBP_LIQUIPEDIA_API_URL` 与 `MAPBP_LIQUIPEDIA_API_KEY` 默认为空。
- 代码中不存在 Liquipedia 请求客户端、网页抓取或 HTML 解析。
- 分析师可通过 `POST /api/v1/imports/competition-teams` 先预览、再提交手工参赛名单。
- R6TV 的 `MAPBP_R6TV_MODE=manual_csv_zip`，API URL/Key 同样留空占位。
- 分析师可一次选择多份官方 R6TV CSV ZIP，由
  `POST /api/v1/imports/r6tv/zip-batch` 预检并原子提交。
- R6TV 文件仅在内存中解析；不保存 ZIP/CSV、不解压到磁盘，请求结束后立即关闭上传句柄。
- 由于 R6TV 条款明确禁止 scrape，服务端不自动登录或访问 R6TV。详见
  `docs/R6TV-import.md`。
- 解析器已用真实 `r6tv_9115.zip` 通过预检和隔离数据库提交：3 张地图、37 个回合、
  370 条干员记录。官方 ZIP 不包含地图 veto，相关缺失会显式记录。

## 赛事与队伍管理

- `teams` 保存全部可参赛战队；`competition_teams` 只保存具体赛事参赛关系。
- 赛事队伍库提供“全局队伍库”和“赛事与参赛名单”两个子项目。
- 新建赛事默认生成 9 图赛事池和人工确认快照；创建比赛时选择 7 图作为 BP 工作池。
- 全局队伍库默认显示所有手动记录队伍，可按任一赛事筛选参赛队。
- “导入参赛名单”只在赛事子页提供，用于写 `competition_teams`。
- 分析师可新建、删除全局队伍，新建/删除赛事，手动加入赛事名单，并创建带 `external_ref` 的比赛。
- “维护档案与名单”可一次更新现役 5 人、最多 1 名教练和多名分析师；该操作不改写历史战术，新建战术时默认把最新现役名单填入独立玩家映射。
- “载入赛前工作台”会把所选队伍带入任意对阵创建窗口；“打开独立战术库”会跳转并自动按该队伍过滤战术结果。
- Liquipedia 自动名单按钮保留；API 未配置时禁用，不进行外部请求。
- 详细流程见 `docs/competition-management.md`。

## 生产等价部署

- `docker-compose.yml` 包含 PostgreSQL 16、Redis 7、FastAPI、Nginx Web、
  Caddy TLS、Prometheus/Alertmanager/blackbox 和对象存储接入边界。
- API 与 Web 不公开宿主端口；仅 Caddy 暴露 80/443，数据库和监控位于内网。
- Prometheus 指标：`/metrics/prometheus`。
- 部署、监控、备份恢复、升级回滚步骤见
  `docs/runbooks/B17-deploy-runbook.md`。

本机无 Docker daemon 时，可运行：

```powershell
.\verify-backend.ps1
.\scripts\verify-b17.ps1
```

该命令验证 Compose 渲染、Caddy TLS/反向代理、Prometheus 指标和告警触发。真实生产
容器部署仍需在具备 Docker 的目标主机执行。

本机已在 `E:\zsglxt\runtime` 完成 Windows 原生等价部署：

- HTTPS：`https://127.0.0.1:8443`
- PostgreSQL 16.10：`127.0.0.1:5433`
- Redis 8.10.3：`127.0.0.1:6380`
- Prometheus：`http://127.0.0.1:9090`
- Alertmanager：`http://127.0.0.1:9093`
- SeaweedFS S3：`http://127.0.0.1:8333`，备份与制品桶开启版本化
- 原生 HTTPS E2E：`playwright.native.config.ts`

全部验收端口仅监听 `127.0.0.1`；Caddy 配置显式保留 `bind 127.0.0.1`。本方案不申请
域名、不注册开机自启或服务守护，机器重启后需手动运行启动脚本。备份按需手动执行，
不存在每日备份计划。外部告警 receiver 会在正式投产前由人员填写并单独验证。

启停、备份恢复、升级和证据命令见
`docs/runbooks/B17-deploy-runbook.md#windows-原生等价部署`。

## 生产边界

- 当前开发数据库为 SQLite；生产 Compose 已配置 PostgreSQL 16 + Redis 7 和同源反向代理。
- B17 已完成真实 PostgreSQL/Redis/API/Caddy/监控等价部署、备份恢复、迁移往返和实际告警触发/恢复。
- 页面中的概率、模型指标、快照、账号和审计记录全部为演示夹具。
- API 已在路由层逐请求校验管理员/分析师/游客角色；管理员继承业务写权限，游客写请求返回 403 并写入审计。
- 不能将演示概率用于真实 BP 决策，也不能把页面建议理解为模型裁决。
- 当前没有 Celery Worker、自动 Liquipedia 拉取、R6TV 官方赛事级 API、正式生产对象存储服务或正式 G7 证据包；R6TV 数据通过分析师取得的官方 ZIP 批量导入，本机 SeaweedFS 仅用于等价验收。
- 合成数据训练出的模型即使在本机标为 production，也仍是开发夹具，不能进入真实赛前流程。
- B15 已完成：主 Playwright 11 个流程、Edge/Chromium/Firefox 3 个打印回归、A4 横向 PDF、
  llj/nado UAT 和项目用户电子确认均通过。B16 的契约、性质、越权、并发、
  故障注入、axe、P95 和恢复门禁已通过；Codex Security 由项目用户明确放弃并
  接受风险，不得表述为安全扫描通过。
- B17 本地范围已完成：原生等价部署、备份恢复、迁移往返、迁移失败自动回滚、
  PostgreSQL 模型回滚、版本化对象存储和回环监听验证均通过。第二人复现经用户豁免；
  正式 DNS、可信证书和外部告警通知 receiver 延后到投产前由人员配置。
