# 全局队伍与赛事参赛名单

## 数据边界

- `teams` 是全局可参赛队伍库，不因某场赛事而复制。
- `competition_teams` 只记录一支全局队伍参加某一赛事的确认关系。
- 赛事参赛关系用于检索和比赛创建校验，不是新的队伍身份。
- 没有永久的己方、敌方或 `team_a/team_b` 字段。

## 赛事队伍库子项目

分析师可在“赛事队伍库 -> 赛事与参赛名单”中：

1. 新建赛事。
2. 创建新的全局队伍。
3. 从全局队伍库勾选并手动加入当前赛事。
4. 通过 CSV/XLSX 导入赛事参赛名单。
5. 修改赛事地图池。
6. 查看当前赛事比赛记录。
7. 从当前赛事参赛队中选择双方创建比赛。
8. 删除赛事。

全局队伍库不再提供“导入参赛名单”；名单导入完全由赛事子页负责。

全局队伍库默认显示所有手动记录的全局队伍，也可选择任一赛事，仅显示该赛事已确认的
参赛队。赛事关系只是筛选条件，不复制队伍。

队伍详情提供两个跨页面动作：

- “载入赛前工作台”以 `#/pre-match?team=<team_id>` 打开工作台，并预选该队为任意对阵的一方；
- “打开独立战术库”以 `#/tactics?team=<team_id>` 打开战术库，并自动应用该队筛选。

## 赛前赛事与候选对阵

赛前工作台不以快照作为人工操作入口。分析师先在“已记录赛事”中选择赛事，
“当前对阵”随后自动加载该赛事全部已确认参赛队的可能对阵：

- 已有比赛记录的对阵优先保留比赛与规则上下文；
- 尚未建立比赛的队伍组合作为候选对阵显示；
- 选择候选对阵后，系统再解析赛事地图池和规则；
- 生成真实预测时，服务端继续在后台使用满足数据完整性要求的数据版本，
  但不再要求分析师选择或绑定快照。

## 队伍现役名单与赛训组

在“全局队伍库 -> 维护档案与名单”中，分析师可直接替换一支队伍的当前信息：

- 现役选手必须恰好 5 人，去除首尾空白后不得为空，并按大小写不敏感去重；
- 赛训组最多 1 名主教练，可包含多名分析师，总计最多 20 人；
- 保存时关闭旧的活动名单区间，并以当天为起点追加新的人员区间和完整审计记录；
- 队伍档案分别返回 `active_roster`（仅现役选手）和 `staff`（教练/分析师）。

接口：

```text
PUT /api/v1/teams/{team_id}/rosters/current
```

名单更新只影响全局队伍档案与后续新建战术的默认玩家映射。已有 `tactic_records`
的五人干员集合、玩家映射、证据、复核状态和标签不会被改写。

任务书中的战术“五人唯一阵容”仍表示 5 个唯一干员。新增战术时：

- 干员阵容继续单独校验为 5 个唯一干员；
- “参赛选手”从所选行动队伍的最新现役名单预填，可因临时替补手动修改；
- 玩家映射保存在独立的 `player_lineup` 字段，允许为空以兼容历史战术；
- 全局队伍名单后续变更不会回写已经保存的战术玩家映射。

删除赛事和队伍采用逻辑删除：

- 队伍设置 `is_active=false`，赛事设置 `status=deleted`；
- 默认查询不再返回它们；
- 比赛、预测和审计中的历史引用保持不变；
- 删除队伍时，其赛事参赛关系转为未确认。

“Liquipedia 自动名单”按钮始终保留；在 Liquipedia API URL/Key 为空时禁用。
配置完成后，前端会调用：

```text
POST /api/v1/competitions/{competition_id}/teams/auto-import
```

当前后端仅保留适配器入口，正式自动拉取仍需实现对应 API 客户端。

## 7/9 图赛事池与自定义版本

新建赛事默认创建 9 张地图的赛事级地图池：

```text
bank
border
chalet
clubhouse
fortress
kafe-dostoyevsky
lair
nighthaven-labs
villa
```

新建赛事默认使用上述 9 图，但分析师也可提交 7 图配置。创建比赛时：

- 选择 7 图时使用 `*-v2.1-alpha` 规则；
- 选择 9 图时使用 `*-v2.2-nine-map` 规则；
- 如果比赛选择的是赛事地图池子集，后端创建派生的比赛级 `MapPoolVersion`；
- 如果选择完整赛事池，比赛直接引用该版本。

赛事创建同时生成：

- 一个 `manual_competition_bootstrap` 已验证快照；
- 一个默认 9 图或分析师自定义的 7 图 `MapPoolVersion`；
- 对应审计记录。

赛事创建后仍可修改：

```text
POST /api/v1/competitions/{competition_id}/map-pools
```

每次修改生成新的 `MapPoolVersion` 和人工确认快照，并把上一版本标记为失效；历史比赛
仍引用原版本，不被改写。

## 新建比赛

比赛创建要求：

- 双方均为当前赛事 `competition_teams.confirmed=true`；
- 赛事存在地图池和已验证快照；
- 从赛事地图池选择 7 张或 9 张唯一地图；
- `rules_version` 与 BO1/BO3/BO5 一致；
- 可选 `external_ref` 用于关联 R6TV 等外部比赛。

示例：

```json
{
  "competition_id": "<event>",
  "team_a_id": "<team-a>",
  "team_b_id": "<team-b>",
  "scheduled_at": "2026-11-25T12:00:00Z",
  "best_of": 3,
  "rules_version": "BO3-v2.2-nine-map",
  "map_pool_version_id": "<event-nine-map-pool>",
  "data_snapshot_id": "<event-bootstrap-snapshot>",
  "match_maps": ["bank", "border", "chalet", "clubhouse", "fortress", "kafe-dostoyevsky", "lair", "nighthaven-labs", "villa"],
  "external_ref": "r6tv:9115"
}
```
