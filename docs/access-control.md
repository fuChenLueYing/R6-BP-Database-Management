# 管理员、分析师与游客权限

## 角色层级

1. `admin`：全部业务权限，并独占分析师账号生命周期管理。
2. `analyst`：业务编辑权限；可管理游客，但不能创建、注销或启用分析师。
3. `guest`：只读；全部写请求返回 403 并写审计事件。

业务写路由使用 `AnalystUser` 守卫，admin 和 analyst 均通过。用户管理路由使用
`AdminUser` 守卫，仅 admin 通过。

## root 首次登录绑定

启动时若不存在 `root`，系统自动创建：

- username：`root`
- role：`admin`
- `password_setup_required=true`
- 初始密码哈希为随机不可用值，无法通过正常登录猜中

第一次以 `root` 登录时：

1. 请求中的密码不需要匹配预置值。
2. 系统用条件更新原子保存该密码，并把 `password_setup_required` 设为 false。
3. 当前请求直接建立管理员会话。
4. 后续登录必须使用已绑定密码；错误密码返回 401。
5. 如果两个首次请求并发，只有一个请求能完成绑定，另一个必须匹配已经写入的密码。

该机制适用于当前只监听 `127.0.0.1` 的本地 GUI。公开部署前必须改成受控初始密码、
一次性邀请或带外初始化，否则第一个访问登录接口的人可能认领 root。

在 root 尚未完成首次绑定前，管理员角色迁移禁止 Alembic 降级；升级失败恢复必须使用
升级前备份。root 绑定完成后才允许普通迁移降级。

## 分析师生命周期

管理员可以：

- `POST /api/v1/users/analysts` 创建分析师；
- `POST /api/v1/users/{id}/deactivate` 停用；
- `POST /api/v1/users/{id}/reactivate` 启用未注销账号；
- `POST /api/v1/users/{id}/revoke` 注销。

注销采用逻辑注销：

- `is_active=false`
- `revoked_at` 写入时间
- 历史外键、预测、审核和审计不变
- 注销账号不能重新启用

`root` 不能停用或注销自身，也不允许由其他账号管理。
