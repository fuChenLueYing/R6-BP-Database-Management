# B16 质量、安全与性能记录

执行日期：2026-11-25  
状态：Done（项目用户接受安全扫描缺项）  
安全扫描：Codex Security 不可用，项目用户明确放弃扫描；未宣称完成全仓安全扫描。

## 已通过门禁

| 门禁 | 结果 |
| --- | --- |
| Ruff / Pyright / TypeScript / Vite build | 通过 |
| 后端 pytest | 35 passed |
| OpenAPI 契约 | 67 paths，所有内部操作具备鉴权契约 |
| 游客越权矩阵 | 全部状态变更路由返回 403 |
| 性质测试 | BO1/BO3/BO5 共 72 条随机合法路径状态不变量通过 |
| 并发审核创建/决策/撤销 | 每类竞争仅一个请求成功 |
| 故障注入 | 无效令牌 401、超限文件 413、数据库故障 503、后端离线 UI 不白屏 |
| axe WCAG 2 A/AA | 桌面与移动端 0 violations；serious/critical 为 0 |
| Playwright 主套件 | 9 passed |
| Edge / Chromium / Firefox | 3 passed，打印 PDF 仍为 A4 横向 |
| BP 单次模拟 P95 | 7.730 ms，目标 < 5,000 ms |
| 12 并发模拟 P95 | 71.893 ms，失败 0 |
| 单次地图预测写入 | 最大 78.121 ms，失败 0 |
| secret scan | 通过；Liquipedia URL/Key 为空 |
| SQLite 备份恢复 | 32 表行数一致、integrity ok、外键 0 违规、恢复后 API 可登录读取 |

## 本轮发现并修复

- 并发审核决定曾可在相同 `expected_version` 下返回两个 200。改为数据库条件更新，
  只有拿到版本声明的请求可以继续。
- 并发审核创建可产生重复活动覆盖。增加活动字段的部分唯一索引与 409 映射。
- 模态框缺少焦点进入、Tab 环回、关闭后焦点恢复和唯一标题 ID。已补齐。
- axe 发现地图按钮角色/ARIA 冲突、无名称选择框、图表 ARIA 使用错误及低对比度。
  已修复并达到两视口 0 violations。
- 数据库故障响应原先缺少内部异常日志。增加请求 ID、路径和 SQLAlchemy 栈日志，
  客户端仍只收到通用 503，不泄露内部细节。

## 安全扫描放弃记录

Codex Security 在本次会话中无法启动，项目用户明确放弃扫描并接受该缺项风险。因此：

- B16 按“已完成但带接受例外”关闭。
- 不声明完成全仓安全扫描、CVE/供应链扫描或渗透测试。
- 后续若 Codex Security 恢复，仍建议补扫；生产/G7 仍受其他真实数据、影子、
  UAT、部署和签字门禁约束。

## 证据

- `artifacts/acceptance/B16/performance.json`
- `artifacts/acceptance/B16/recovery/recovery.json`
- `artifacts/acceptance/B16/a11y/axe-results.json`
- `artifacts/acceptance/B16/test-report.xml`
- `artifacts/e2e/results.json`
- `artifacts/e2e/cross-browser-results.json`
