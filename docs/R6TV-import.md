# R6TV CSV ZIP 批量导入

## 合规边界

R6TV 的 `robots.txt` 允许普通页面访问，但使用条款第 3 条明确禁止 scrape。
因此本项目不自动访问、登录、模拟浏览或批量调用 R6TV：

- 分析师必须先通过 R6TV 官方 `Download CSV (zip)` 功能取得文件。
- 导入时勾选来源与使用确认。
- Liquipedia URL/API Key 与 R6TV API URL/API Key 均保持空白占位。
- 只有取得正式 API 或书面许可后，才可启用后台自动拉取。

## 文件关联前提

每份 ZIP 通过以下任一信息识别 R6TV match id：

1. ZIP 内 `match.json` 的 `external_match_id`、`match_id` 或 `id`。
2. CSV 行中的 `match_id`、`match` 或 `game_match_id`。
3. 文件名 `r6tv_<id>.zip`。

项目中必须已有对应比赛：

```text
matches.external_ref = r6tv:<match_id>
```

也可使用 `r6tv/<match_id>` 或纯 `<match_id>`。如果比赛尚不存在，预检会返回
`match_not_found`，不会猜测双方、时间或地图池。

## 支持的 CSV

CSV 必须是 UTF-8 或 UTF-8 BOM。文件名用于识别类型：

| 文件 | 必需内容 |
| --- | --- |
| `rounds.csv` | map、round、winner team、attacking team、site；可含 outcome 与比分 |
| `operators.csv` / `bans.csv` | map、round、team、operator、action=`pick/ban` |
| `veto.csv` / `bp.csv` | sequence、actor team、action=`ban/pick/decider`、map |
| `maps.csv` | 可选，地图结果以 rounds 汇总为权威 |
| `kills.csv` / `deaths.csv` | 可随包携带，用于来源完整性；当前事实表按 round/site 聚合 |

字段解析支持常见别名，例如 `game/game_number/map_order`、`round/round_number`、
`winner_team_index/winning_team_index`、`site/bomb_site/objective`。所有地图必须已属于
比赛绑定的 7 图地图池。

## 预检与提交

```text
POST /api/v1/imports/r6tv/zip-batch
Content-Type: multipart/form-data

competition_id=<uuid>
commit=false|true
rights_attested=false|true
files=<r6tv_<id>.zip> (可重复)
```

行为：

1. 预检只读业务表，返回每份 ZIP 的 match、地图、回合、干员事件、veto 数量和错误。
2. 提交要求整批无错误且 `rights_attested=true`，否则不产生业务写入。
3. 成功时创建不可变 `SourceSnapshot`，类型为 `r6tv_csv_zip_batch`，
   许可状态为 `analyst_attested_export`。
4. 相同文件、赛事和提交模式的幂等键直接返回已有任务。
5. 与已有地图结果、胜负方或攻防方冲突时整包阻断，不覆盖已确认事实。

## 自动清理

- 上传 ZIP 不保存到对象存储或 artifacts。
- 不创建解压目录；`zipfile` 直接从内存读取。
- CSV/JSON 仅存在于请求处理期间。
- 每个上传句柄在 `finally` 中关闭，由运行时回收临时缓冲。
- 失败任务只保留文件名、错误码、哈希与计数，不保留原始比赛数据。
- 单 ZIP 上限 12 MB，单批上限 100 MB、50 个 ZIP，防止空间和内存耗尽。

## 当前限制

- 不自动登录 R6TV。
- 不模拟浏览器或绕过访问控制。
- 当官方 ZIP 未包含地图 veto 或 operator 文件时，快照会明确标记缺项，不会生成猜测数据。
- 已用真实 `r6tv_9115.zip`（DarkZero vs FaZe Clan，SHA256
  `b6b80e6d3ba7ce70f9c356a8b814f85424b2e803223e5a87660c29e5638840c3`）
  完成预检和隔离数据库提交：3 张地图、37 个回合、370 条干员记录。
- 该官方 ZIP 不包含地图 veto 表；导入结果会明确记录
  `map_veto_file_not_present`，不会从回合结果反推 veto 顺序。
- 正式赛事级自动同步需等待 R6TV API、赛事级导出或书面授权。
