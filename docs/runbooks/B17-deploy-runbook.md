# B17 部署与运行手册

当前验收范围是 `E:\zsglxt` 的 Windows 原生等价部署：

- 只在本机 `127.0.0.1` 提供服务，不申请域名。
- 日常图形界面使用 `http://127.0.0.1:4176`，不需要 TLS 证书。
- B17 验收仍使用 Caddy internal TLS：`https://127.0.0.1:8443`。
- 不注册开机自启、Windows 服务或守护进程；需要使用时手动执行启动脚本。
- 不创建每日备份计划；对象存储开启版本化，备份按需手动执行。
- 外部告警通知由人员在正式投产前配置，本机只验证告警 firing 与恢复。
- 第二人独立复现已由项目用户明确豁免，不得伪造第二人记录。

## 未来生产准备

切换正式生产环境前需要：

- 目标主机已安装 Docker Engine 与 Compose v2。
- DNS 已把 `MAPBP_SITE_ADDRESS` 指向目标主机。
- 80/443 可从客户端访问，防火墙策略已审批。
- `.env.docker` 已按 `.env.docker.example` 配置，真实密钥位于受控密钥存储。
- 当前版本哈希、数据库迁移版本和上一稳定镜像标签已记录。

## Windows 原生等价部署

本机已验证的无 Docker 方案：

```powershell
cd E:\zsglxt
.\Start-R6-MAPBP.cmd
.\scripts\b17-native-deploy.ps1
.\scripts\b17-native-status.ps1
.\scripts\b17-native-object-store-test.ps1
.\scripts\b17-native-model-rollback-test.ps1
.\scripts\b17-native-verify.ps1
```

后台进程和 PID 保存在 `runtime\pids`，日志保存在 `runtime\logs`，密钥保存在
`runtime\secrets`，数据库、Redis、TLS、Prometheus 和备份数据均位于 `runtime`。

- 启动：`.\scripts\b17-native-start.ps1`
- 停止：`.\scripts\b17-native-stop.ps1`
- 备份：`.\scripts\b17-native-backup.ps1`
- 恢复：`.\scripts\b17-native-restore.ps1 -BackupFile <dump> -ConfirmRestore`
- 升级：`.\scripts\b17-native-upgrade.ps1 -ConfirmUpgrade -RoundTripLastMigration`
- 对象版本化验收：`.\scripts\b17-native-object-store-test.ps1`
- PostgreSQL 模型回滚验收：`.\scripts\b17-native-model-rollback-test.ps1`
- 综合证据：`.\scripts\b17-native-verify.ps1`
- HTTPS E2E：

  ```powershell
  $env:PLAYWRIGHT_BROWSERS_PATH = "E:\zsglxt\.playwright-browsers"
  node node_modules\@playwright\test\cli.js test -c playwright.native.config.ts
  ```

原生方案只监听 `127.0.0.1`，Caddy 通过 `bind 127.0.0.1` 强制回环绑定。不要删除该
约束，否则仅写站点 IP 时 Caddy 可能仍监听 `0.0.0.0`。

项目不安装 Windows 服务或开机自启项。机器重启后必须由操作人手动运行
`b17-native-start.ps1`；应用启动不会在后台写入 C 盘缓存。正式 DNS、可信证书与外部
告警 receiver 只在未来生产部署时配置。

## 未来生产方式首次部署

1. 将源码切换到批准的发布 commit/tag。
2. 运行 `pnpm install --frozen-lockfile`、`pnpm run build`。
3. 运行 `.\verify-all.ps1`，确认 B16/B17 前置门禁。
4. 复制 `.env.docker.example` 为 `.env.docker`，只填写受控密钥和正式域名。
5. 运行：

   ```powershell
   docker compose --env-file .env.docker config --quiet
   docker compose --env-file .env.docker build
   docker compose --env-file .env.docker up -d
   ```

6. 检查：

   ```powershell
   docker compose ps
   curl.exe -fsS https://<site>/healthz
   curl.exe -fsS https://<site>/readyz
   curl.exe -fsS https://<site>/metrics/prometheus
   ```

7. 在 Prometheus targets 页面确认 `mapbp-api` 和 `mapbp-probe` 均为 UP。
8. 记录镜像 digest、Caddy 证书到期时间、数据库版本和部署时间。

## 手动备份与对象版本化

```powershell
.\scripts\b17-native-backup.ps1
```

要求：

- `.dump`、`.sha256` 和 `.json` 一并写入 `mapbp-backups`。
- `mapbp-backups` 与 `mapbp-artifacts` 的版本化状态均为 `Enabled`。
- 不创建每日计划任务，也不以固定 RPO 宣称替代实际备份。
- 重要升级、恢复演练或批量导入前后按需手动备份。

## 恢复演练

```powershell
.\scripts\b17-native-restore.ps1 `
  -BackupFile runtime\backups\<backup>.dump `
  -ConfirmRestore
```

验收：

- 备份哈希一致。
- 恢复前安全备份存在。
- `pg_restore` 无致命错误。
- `/readyz` 返回 200，登录和关键列表读取正常。
- 记录实际 RPO/RTO、执行人和恢复日志。

## 升级与自动回滚

原生等价升级：

```powershell
.\scripts\b17-native-upgrade.ps1 -ConfirmUpgrade -RoundTripLastMigration
```

脚本先备份 PostgreSQL，再执行迁移并验证 API/HTTPS。迁移或健康检查失败时会自动调用
原生恢复脚本，从升级前备份恢复数据库，再启动 API/Caddy 并验证 readiness。成功记录
状态为 `passed`；故障回滚记录状态为 `failed_rolled_back` 且 `rollback.success=true`。

`-InjectMigrationFailure` 仅用于故障注入验收，不用于正常发布。已生成的故障证据为：

`artifacts\acceptance\B17\native\upgrade\upgrade-20261125-175500.json`

未来 Docker 生产升级步骤：

1. 确认没有正在执行的模型训练和长任务。
2. 记录当前镜像 digest、迁移版本和备份哈希。
3. 运行：

   ```powershell
   .\scripts\b17-upgrade.ps1 `
     -ConfirmUpgrade `
     -PreviousApiImage mapbp-api:<stable> `
     -PreviousWebImage mapbp-web:<stable>
   ```

4. 检查健康、readiness、错误率、P95、登录和关键 BP 流程。
5. 将升级证据写入 `artifacts/acceptance/B17/upgrade/`。

原生部署还应在部署后运行：

```powershell
.\scripts\b17-native-model-rollback-test.ps1
.\scripts\b17-native-verify.ps1
```

## 回滚

- 应用镜像失败：使用上一稳定镜像标签重新 `docker compose up -d api web caddy`。
- 数据/迁移失败：原生升级脚本会自动使用升级前备份恢复；手动处置可执行
  `b17-native-restore.ps1 -BackupFile <dump> -ConfirmRestore`。
- 模型失败：保持当前生产指针，使用 B14 模型回滚接口选择上一稳定模型。
- 回滚后必须重新验证 `/readyz`、登录、预测、模型卡和审计记录。

## API Down

1. 检查 `docker compose ps` 和 `docker compose logs --since=15m api caddy`。
2. 访问 `/healthz`、`/readyz`，区分进程、数据库和反代故障。
3. 若为数据库故障，停止写操作，按恢复手册处理。
4. 保持上一稳定镜像和数据备份可用。

## High Error Rate

1. 查看 Prometheus 5xx 比率和 API 日志中的 `X-Request-ID`。
2. 确认是否由单一路由、数据库锁或上游故障造成。
3. 达到 P0/P1 条件时停止发布并执行应用/数据库回滚。

## Latency

1. 对比 B16 固定基准与当前 P95。
2. 检查 PostgreSQL 锁、慢查询、CPU/内存和容器重启。
3. 持续超过 5 秒时停止训练/重计算任务，保留旧模型并进行容量处置。

## 验收豁免与生产边界

- P1-1 第二人复现：项目用户明确豁免，当前 B17 关闭不依赖该记录。
- P1-2 外部告警送达：暂缓，正式投产前由人员填写并验证 receiver。
- P1-4 开机自启/服务守护：当前范围不需要，只要求手动启动运行无误。
- 当前关闭结论只覆盖本地等价部署，不代表 B18 生产投产、真实数据或 G7 已批准。

综合验收以 `artifacts\acceptance\B17\verification.json` 为准。脚本同时要求成功升级、
故障自动回滚、对象版本化、模型回滚和全部端口仅监听回环地址；任一项缺失都不能标记
本地 B17 完成。
