# ADR 0003：Baseline-first 机器学习

## 状态

Accepted.

## 决策

- 地图概率先用 Beta-Binomial 部分池化。
- veto 先用 scikit-learn LogisticRegression 和合法动作 mask。
- 战术先按 team_id 使用 TF-IDF 检索与因子化联合候选。
- 少于门槛时不训练 Set Transformer 或离线 RL 候选。
- 合成数据模型只能保持 candidate/fallback，不能通过正式发布闸门。
