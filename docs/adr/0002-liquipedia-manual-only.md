# ADR 0002：Liquipedia 保持 manual_only

## 状态

Accepted.

## 背景

用户明确要求本轮 Liquipedia API 留空，后续由分析师手工填入。

## 决策

- URL 与 Key 默认为空。
- 不实现请求客户端、HTML 抓取、绕过验证或缓存协议。
- 提供 JSON、CSV、XLSX 参赛名单预览/提交接口。
- 所有任务标记 `manual_only`。

## 后果

- B04 外部自动同步为后续工作；当前可完成合同、手工导入和幂等验证。
