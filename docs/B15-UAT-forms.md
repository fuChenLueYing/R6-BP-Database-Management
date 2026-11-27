# B15 UAT 记录表

测试版本：R6-MAPBP v1.2-alpha  
数据边界：合成夹具；不得用于真实 BP 决策。  
判定上限：每名用户 10 分钟。

本地 Alpha 账号：

- llj：`llj / UatLlj!2026`
- nado：`nado / UatNado!2026`

账号仅存在于本机测试环境。

## 分析员 llj

| 项目 | 记录 |
| --- | --- |
| 执行人 | llj |
| 岗位 | 分析师 |
| 测试日期 | 2026-11-25 |
| 浏览器与版本 | Microsoft Edge（Playwright UAT 运行环境） |
| 开始时间 | 2026-11-25 15:00:05 |
| 结束时间 | 2026-11-25 15:00:14 |
| 完成耗时 | 8.476 秒（低于 10 分钟上限） |
| 独立完成一页 BP 包 | 是 |
| 正确解释区间、样本量和 fallback | 是，项目用户确认无问题 |
| 提出的阻塞问题 | 无 |
| 结论 | 通过，可进入 B16 |
| 签字 | llj（项目用户电子确认，2026-11-25） |

## 分析员 nado

| 项目 | 记录 |
| --- | --- |
| 执行人 | nado |
| 岗位 | 分析师 |
| 测试日期 | 2026-11-25 |
| 浏览器与版本 | Microsoft Edge（Playwright UAT 运行环境） |
| 开始时间 | 2026-11-25 15:00:14 |
| 结束时间 | 2026-11-25 15:00:19 |
| 完成耗时 | 4.612 秒（低于 10 分钟上限） |
| 独立完成一页 BP 包 | 是 |
| 正确解释区间、样本量和 fallback | 是，项目用户确认无问题 |
| 提出的阻塞问题 | 无 |
| 结论 | 通过，可进入 B16 |
| 签字 | nado（项目用户电子确认，2026-11-25） |

## 自动化预跑声明

系统可为 llj 和 nado 生成 Playwright UAT dry-run 计时记录。该记录验证界面路径和
10 分钟上限，但不能代替本人无提示操作、主观理解确认或签字，不得将
`human_attested` 改为 true，除非对应执行人本人完成并确认。

本轮确认时封存的参考证据：

- `docs/B15-UAT-human-evidence/llj-observation.json`
- `docs/B15-UAT-human-evidence/llj-signed-bp.png`
- `docs/B15-UAT-human-evidence/nado-observation.json`
- `docs/B15-UAT-human-evidence/nado-signed-bp.png`

两名指定分析员的 UAT 已由项目用户于 2026-11-25 明确确认为完成、无问题且符合
10 分钟限制。上表引用已封存的参考观察；后续 Playwright 自动重跑不会被解释为
人工签字，两种证据边界不得混写。
