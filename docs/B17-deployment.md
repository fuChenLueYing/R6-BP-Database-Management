# B17 部署与运行

状态：Done（当前本地部署范围）  
目标：在 `E:\zsglxt` 内完成可运行的等价部署、TLS、监控、版本化对象存储、备份恢复、
升级失败自动回滚、模型回滚和人工运行手册。

## 当前范围与用户确认边界

- 当前仅要求在本机正确运行，不申请域名，也不对外提供生产服务。
- 不要求第二人独立复现运行手册；原第二人复现项按项目用户决定豁免。
- 外部告警通知暂不配置。Prometheus/Alertmanager 的 firing 与恢复已经本地验证，
  投产前必须由人员手动填写实际值班 receiver。
- 只要求对象存储版本化，不创建每日备份计划或 24 小时 RPO 承诺；备份按需手动执行。
- 不注册 Windows 服务、不设置开机自启或守护进程；通过脚本显式启动和停止。
- 当前使用 Caddy internal TLS 与 `https://127.0.0.1:8443`，不配置公网 DNS 或可信证书。

## 后续生产拓扑

`docker-compose.yml` 保留为未来生产部署拓扑：

- PostgreSQL 16、Redis 7 和内网 FastAPI。
- 构建后的 React 静态站点由 Nginx 提供。
- Caddy 暴露 80/443，自动申请域名证书并反向代理 API 与 Web。
- Prometheus、Alertmanager 和 blackbox exporter 监控 API、readiness、5xx 和 P95。
- API/Web 不向宿主公开端口；PostgreSQL/Redis 仅在 internal network 可达。

生产环境只读取 `.env.docker`。示例文件仅含占位符，且不得提交真实密码。

## 数据源导入

- Liquipedia 保持可选 API 占位，URL/Key 为空时不产生外部请求。
- R6TV 使用分析师主动取得的官方 CSV ZIP；支持多文件预检与整批原子提交。
- 导入只读内存中的 ZIP，不创建解压目录，不持久化原始 ZIP/CSV，完成后关闭上传句柄。
- 因 R6TV 条款禁止 scrape，后台不自动登录或批量访问该站点。字段和清理规则见
  `docs/R6TV-import.md`。

## 监控

- API Prometheus 指标：`/metrics/prometheus`
- 健康：`/healthz`
- 就绪：`/readyz`
- Prometheus：宿主机 `127.0.0.1:9090`
- Alertmanager：宿主机 `127.0.0.1:9093`

告警覆盖 API target 消失、readiness 失败、5xx 比例超过 5%、HTTP P95 超过 5 秒。
Alertmanager 默认 receiver 不发送消息；当前不声称外部通知已接通。未来生产接入时，
必须由人员在受控配置中设置 Webhook/邮件 receiver 并单独验证送达。

## 对象存储与手动备份

- SeaweedFS S3 监听 `127.0.0.1:8333`，`mapbp-backups` 与 `mapbp-artifacts`
  两个桶均开启版本化。
- `scripts/b17-native-backup.ps1` 手动生成 PostgreSQL custom-format dump、SHA256 和
  metadata，并把三者上传到版本化 `mapbp-backups`。
- 当前不创建每日计划任务，不承诺固定 RPO；重要变更前后按需执行手动备份。
- `scripts/b17-native-restore.ps1` 强制 `-ConfirmRestore`、校验哈希、停止应用、
  执行 `pg_restore`、重启并等待 HTTP/HTTPS readiness。
- 已通过同 key 连续写入、版本枚举和历史版本读取证明对象版本化有效。

## 升级与回滚

原生等价升级使用 `scripts/b17-native-upgrade.ps1 -ConfirmUpgrade`：

1. 创建 PostgreSQL 升级前备份。
2. 可选择执行 Alembic 最后一版迁移往返。
3. 迁移失败时自动调用恢复脚本，使用升级前备份恢复数据库并恢复 API/Caddy。
4. 应用恢复后验证 HTTP 与 HTTPS readiness。
5. 证据分别记录成功往返和故障自动回滚，二者都纳入综合验收门禁。

数据库迁移只向前执行；失败恢复优先采用备份恢复，不依赖有损的 Alembic downgrade。
模型回滚在部署 PostgreSQL 的临时数据库内调用真实 `rollback_model`，确认只有一个
production 指针且目标模型恢复为 production；测试结束删除临时数据库。

## 已执行的原生等价部署

目标主机没有 Docker daemon，因此使用 `E:\zsglxt\runtime` 的 Windows 原生等价部署：

| 组件 | 实际运行 |
| --- | --- |
| PostgreSQL | 16.10，127.0.0.1:5433，`mapbp` 数据库 |
| Redis | 8.10.3，127.0.0.1:6380，AOF 开启 |
| FastAPI | 127.0.0.1:8005 |
| 本地 GUI | `http://127.0.0.1:4176`，同源代理 `/api`，无域名/HTTPS |
| Caddy | internal TLS，`https://127.0.0.1:8443` |
| Prometheus | 127.0.0.1:9090，2/2 targets up |
| Alertmanager | 127.0.0.1:9093 |
| blackbox exporter | 127.0.0.1:9115 |
| SeaweedFS S3 | 127.0.0.1:8333，两个版本化桶 |

实际完成：

- 全部 Alembic 迁移和合成夹具种子导入 PostgreSQL。
- 真实 `pg_dump`、SHA256、恢复前安全备份和 `pg_restore`。
- 恢复探针表在恢复后消失，证明恢复到了备份时点。
- Alembic 当前 head `e31a7c9d4f20` 完成 `e31a7c9d4f20 -> d27b65e1c4a9 -> e31a7c9d4f20` 往返升级。
- 原生验证脚本动态读取 Alembic head，不再写死旧 revision。
- 注入迁移失败后自动恢复升级前备份，数据库回到当前 head，API/HTTPS 恢复健康。
- PostgreSQL 模型回滚通过，production 指针数量为 1，目标模型状态为 production。
- 对象存储两个桶均为 `Enabled`，同 key 找到两个版本且历史版本可读取。
- 停止 API 后 `MapbpApiDown` 与 `MapbpReadinessProbeFailing` 实际进入 firing；恢复后告警清零。
- HTTPS 首页、readiness、Prometheus 指标和 Redis PING 均通过。
- Chromium/Edge 通过 HTTPS 使用同源反向代理登录 analyst，浏览器 console/page error 均为 0。
- 原生 HTTPS E2E：`playwright.native.config.ts` 1 passed，覆盖连接、读取 API 和生成真实预测。
- 完整停止并重启全部原生进程后，PostgreSQL、Redis、API、HTTPS、Prometheus 和 Alertmanager 均恢复健康。

## 本地暴露控制

- PostgreSQL、Redis、FastAPI、Caddy、Prometheus、Alertmanager、blackbox exporter 和
  SeaweedFS 的全部验收端口均只监听 `127.0.0.1`。
- Caddy 配置显式使用 `bind 127.0.0.1`；仅把站点地址写成 IP 仍会绑定 `0.0.0.0`，
  因此该 `bind` 是所有本机部署必须保留的安全约束。
- `Start-R6-MAPBP.cmd` 以 Edge 应用窗口打开 `http://127.0.0.1:4176`，前端 API 调用走
  同源本地代理；浏览器配置目录位于 `runtime\gui-edge-profile`，不写入项目相关 C 盘缓存。
- 本机使用 internal 自签名证书，不代表正式域名证书。没有域名、可信公网证书和外部
  告警 receiver 不影响当前本地验收，但这些项目仍是未来生产投产前置条件。
