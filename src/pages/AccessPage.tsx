import { useEffect, useState } from 'react'
import {
  Check,
  Clock3,
  Filter,
  KeyRound,
  LoaderCircle,
  LockKeyhole,
  MailPlus,
  Search,
  Shield,
  ShieldAlert,
  UserRound,
  UsersRound,
  X,
} from 'lucide-react'
import { AUDIT_EVENTS } from '../data'
import type { AuditEvent, Role } from '../types'
import { useApiSession } from '../api/ApiSession'
import {
  createAnalyst,
  deactivateUser,
  fetchAudit,
  fetchUsers,
  inviteGuest,
  reactivateUser,
  revokeUser,
} from '../api/client'
import type { ApiAuditEvent, ApiUser } from '../api/types'
import { apiErrorMessage } from '../api/ApiSession'
import { Modal } from '../components/Modal'
import { Callout, KeyValue, SectionHeading, StatusDot, Tag } from '../components/ui'

export function AccessPage({
  role,
  setRole,
  notify,
}: {
  role: Role
  setRole: (role: Role) => void
  notify: (message: string) => void
}) {
  const api = useApiSession()
  const isAdmin = role === 'admin'
  const isAnalyst = role === 'analyst'
  const canManageGuests = isAdmin || isAnalyst
  const canManageAnalysts = isAdmin
  const [inviteOpen, setInviteOpen] = useState(false)
  const [email, setEmail] = useState('')
  const [username, setUsername] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [temporaryPassword, setTemporaryPassword] = useState('')
  const [inviting, setInviting] = useState(false)
  const [inviteError, setInviteError] = useState('')
  const [search, setSearch] = useState('')
  const [apiUsers, setApiUsers] = useState<ApiUser[]>([])
  const [apiAudits, setApiAudits] = useState<ApiAuditEvent[]>([])
  const [apiMode, setApiMode] = useState(false)
  const [deactivatingId, setDeactivatingId] = useState('')

  useEffect(() => {
    if (!api.isAuthenticated) {
      setApiMode(false)
      setApiUsers([])
      setApiAudits([])
      return
    }
    let cancelled = false
    const load = async () => {
      try {
        const [rows, events] = await Promise.all([
          api.user?.role && api.user.role !== 'guest'
            ? fetchUsers()
            : Promise.resolve(api.user ? [api.user] : []),
          fetchAudit(),
        ])
        if (!cancelled) {
          setApiUsers(rows)
          setApiAudits(events)
          setApiMode(true)
        }
      } catch (error) {
        if (!cancelled) notify(apiErrorMessage(error),)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [api.isAuthenticated, api.user, notify])

  const displayAudit: AuditEvent[] = apiMode ? apiAudits.map(mapApiAudit) : AUDIT_EVENTS
  const filteredAudit = displayAudit.filter(
    (event) =>
      !search ||
      event.actor.includes(search) ||
      event.action.toLowerCase().includes(search.toLowerCase()) ||
      event.object.toLowerCase().includes(search.toLowerCase()),
  )

  const deactivateAccount = async (user: ApiUser) => {
    if (
      !canManageGuests ||
      (user.role === 'analyst' && !canManageAnalysts) ||
      user.role === 'admin' ||
      !user.is_active ||
      !window.confirm(
        `停用${roleLabel(user.role)} ${user.display_name}（${user.username}）？该账号将无法继续登录，审计记录会保留。`,
      )
    ) {
      return
    }
    setDeactivatingId(user.id)
    try {
      const updated = await deactivateUser(user.id)
      setApiUsers((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      )
      notify(`${roleLabel(updated.role)} ${updated.username} 已停用`)
    } catch (error) {
      notify(apiErrorMessage(error),)
    } finally {
      setDeactivatingId('')
    }
  }

  const reactivateAccount = async (user: ApiUser) => {
    if (!canManageAnalysts || user.role === 'admin' || user.revoked_at) return
    setDeactivatingId(user.id)
    try {
      const updated = await reactivateUser(user.id)
      setApiUsers((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      )
      notify(`${roleLabel(updated.role)} ${updated.username} 已启用`)
    } catch (error) {
      notify(apiErrorMessage(error),)
    } finally {
      setDeactivatingId('')
    }
  }

  const revokeAccount = async (user: ApiUser) => {
    if (
      !canManageAnalysts ||
      user.role === 'admin' ||
      user.revoked_at ||
      !window.confirm(
        `注销${roleLabel(user.role)} ${user.display_name}（${user.username}）？账号将永久失效，但历史与审计保留。`,
      )
    ) {
      return
    }
    setDeactivatingId(user.id)
    try {
      const updated = await revokeUser(user.id, '管理员注销分析师账号')
      setApiUsers((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      )
      notify(`${roleLabel(updated.role)} ${updated.username} 已注销`)
    } catch (error) {
      notify(apiErrorMessage(error),)
    } finally {
      setDeactivatingId('')
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="title-line">
            <h1>身份与审计</h1>
            <Tag tone="positive">
              <StatusDot tone="positive" /> 管理员 / 分析师 / 游客
            </Tag>
          </div>
          <p>管理员拥有分析师全部业务权限，并唯一负责分析师的创建、停用、启用与注销。</p>
        </div>
        <div className="page-actions">
          {!isAdmin && (
            <button className="button button-secondary" type="button" onClick={() => setRole(role === 'analyst' ? 'guest' : 'analyst')}>
              <UserRound size={15} /> 切换到{role === 'analyst' ? '游客' : '分析师'}
            </button>
          )}
          <button className="button button-primary" type="button" disabled={!canManageGuests} onClick={() => setInviteOpen(true)}>
            <MailPlus size={15} /> {isAdmin ? '创建分析师' : '邀请游客'}
          </button>
        </div>
      </div>

      <div className="access-banner">
        <div className={`access-role-card ${role !== 'guest' ? 'active' : ''}`}>
          <span className="access-icon"><Shield size={20} /></span>
          <div>
            <small>当前身份</small>
            <strong>
              {role === 'admin'
                ? 'root · 系统管理员'
                : role === 'analyst'
                  ? '分析师账号'
                  : '访客账号 · 游客'}
            </strong>
            <span>
              {role === 'admin'
                ? '全业务权限 + 分析师账号生命周期管理'
                : role === 'analyst'
                  ? '全模块可编辑，高风险操作二次确认'
                  : '全模块只读，所有写请求返回 403'}
            </span>
          </div>
          <Tag tone={role === 'guest' ? 'info' : 'positive'}>{role}</Tag>
        </div>
        <div className="access-checks">
          <div><LockKeyhole size={16} /><span>路由守卫</span><strong>开启</strong></div>
          <div><KeyRound size={16} /><span>API 角色校验</span><strong>开启</strong></div>
          <div><ShieldAlert size={16} /><span>越权请求</span><strong>403</strong></div>
        </div>
      </div>

      <div className="access-layout">
        <section className="panel permission-panel">
          <SectionHeading title="全模块权限矩阵" description="游客不通过隐藏按钮实现权限；后端逐请求校验。" />
          <div className="table-wrap">
            <table className="data-table permission-table">
              <thead>
                <tr>
                  <th>业务板块</th>
                  <th>管理员</th>
                  <th>分析师</th>
                  <th>游客</th>
                  <th>后端规则</th>
                </tr>
              </thead>
              <tbody>
                <PermissionRow label="账号管理" admin="创建 / 停用 / 注销分析师" analyst="管理游客" guest="仅本人" rule="admin only · analysts" />
                <PermissionRow label="赛事、比分与快照" admin="全部权限" analyst="查看 + 同步 + 校正" guest="只读" rule="analyst or admin" />
                <PermissionRow label="赛事队伍库" admin="全部权限" analyst="查看 + 新增 + 校正" guest="只读" rule="competition_teams" />
                <PermissionRow label="战术与证据" admin="全部权限" analyst="录入 + 复核 + 发布" guest="只读" rule="双人复核" />
                <PermissionRow label="预测与 BP" admin="全部权限" analyst="执行 + 情景 + 签字" guest="只读结果" rule="guest → 403" />
                <PermissionRow label="模型与发布" admin="全部权限" analyst="批准 + 回滚" guest="只读状态" rule="二次确认" />
                <PermissionRow label="审计日志" admin="全部日志" analyst="查看 + 导出" guest="仅概要" rule="actor + hash" />
              </tbody>
            </table>
          </div>
          <div className="permission-note">
            <Callout tone="info" title="管理员边界">
              `root` 是唯一内置管理员，可执行业务并管理分析师；不能停用或注销自身。
            </Callout>
          </div>
        </section>

        <aside className="panel users-panel">
          <SectionHeading
            title="账号"
            action={<Tag tone={apiMode ? 'positive' : 'neutral'}>{apiMode ? 'API' : '合成'}</Tag>}
          />
          {apiMode ? (
            apiUsers.map((user) => (
              <div className="user-account" key={user.id}>
                <div className={`account-avatar ${user.role}`}>
                  {user.display_name.slice(0, 2).toUpperCase()}
                </div>
                <div>
                  <strong>{user.display_name}</strong>
                  <span>{user.email ?? user.username}</span>
                  <small>
                    {user.revoked_at
                      ? '账号已注销'
                      : user.is_active
                        ? '账号启用'
                        : '账号已停用'}
                  </small>
                </div>
                <Tag tone={user.role === 'admin' ? 'warning' : user.role === 'analyst' ? 'positive' : 'info'}>
                  {roleLabel(user.role)}
                </Tag>
                <div className="inline-actions">
                  {user.is_active &&
                    user.role !== 'admin' &&
                    (user.role === 'guest' || canManageAnalysts) && (
                      <button
                        className="button button-ghost button-small"
                        type="button"
                        disabled={deactivatingId === user.id}
                        onClick={() => void deactivateAccount(user)}
                      >
                        {deactivatingId === user.id ? (
                          <LoaderCircle size={13} className="spin" />
                        ) : (
                          <X size={13} />
                        )}
                        停用
                      </button>
                    )}
                  {!user.is_active &&
                    !user.revoked_at &&
                    user.role !== 'admin' &&
                    canManageAnalysts && (
                      <button
                        className="button button-ghost button-small"
                        type="button"
                        disabled={deactivatingId === user.id}
                        onClick={() => void reactivateAccount(user)}
                      >
                        启用
                      </button>
                    )}
                  {canManageAnalysts &&
                    user.role === 'analyst' &&
                    !user.revoked_at && (
                      <button
                        className="button button-danger-outline button-small"
                        type="button"
                        disabled={deactivatingId === user.id}
                        onClick={() => void revokeAccount(user)}
                      >
                        注销
                      </button>
                    )}
                </div>
              </div>
            ))
          ) : (
            <>
              <div className="user-account">
                <div className="account-avatar analyst">LC</div>
                <div>
                  <strong>林澈</strong>
                  <span>lin.chen@mapbp.local</span>
                  <small>离线预览</small>
                </div>
                <Tag tone="positive">分析师</Tag>
              </div>
              <div className="user-account">
                <div className="account-avatar analyst">ZN</div>
                <div>
                  <strong>周宁</strong>
                  <span>ning.zhou@mapbp.local</span>
                  <small>离线预览</small>
                </div>
                <Tag tone="positive">分析师</Tag>
              </div>
              <div className="user-account">
                <div className="account-avatar guest">GU</div>
                <div>
                  <strong>访客账号</strong>
                  <span>guest.demo@mapbp.local</span>
                  <small>离线预览</small>
                </div>
                <Tag tone="info">游客</Tag>
              </div>
            </>
          )}
          <div className="users-foot">
            <span>
              {apiMode
                ? `${apiUsers.filter((user) => user.role === 'admin').length} 管理员 · ${apiUsers.filter((user) => user.role === 'analyst').length} 分析师 · ${apiUsers.filter((user) => user.role === 'guest').length} 游客`
                : '1 管理员 · 2 分析师 · 1 游客'}
            </span>
            <Tag tone="neutral">单队单租户</Tag>
          </div>
        </aside>
      </div>

      <section className="panel audit-panel">
        <div className="table-toolbar">
          <SectionHeading title="操作审计" description="追加写日志；包含角色、结果、理由和时间。" />
          <div className="toolbar-controls">
            <label className="search-box">
              <Search size={15} />
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="搜索操作人或对象"
                aria-label="搜索审计记录"
              />
            </label>
            <button
              className="button button-secondary button-small"
              type="button"
              onClick={() => notify('当前审计列表已按最近操作排序')}
            >
              <Filter size={14} /> 筛选
            </button>
          </div>
        </div>
        <div className="table-wrap">
          <table className="data-table audit-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>操作人 / 角色</th>
                <th>动作</th>
                <th>对象</th>
                <th>结果</th>
                <th>理由</th>
              </tr>
            </thead>
            <tbody>
              {filteredAudit.map((event) => (
                <tr key={event.id}>
                  <td className="mono">{event.time}</td>
                  <td>
                    <strong>{event.actor}</strong>
                    <span className="table-subline">{event.role}</span>
                  </td>
                  <td>{event.action}</td>
                  <td className="mono">{event.object}</td>
                  <td>
                    <Tag tone={event.result === '成功' ? 'positive' : 'danger'}>
                      {event.result === '成功' ? <Check size={12} /> : <X size={12} />}
                      {event.result}
                    </Tag>
                  </td>
                  <td className="audit-reason">{event.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="table-foot">
          <span>
            仅显示最近 {filteredAudit.length} / {apiMode ? apiAudits.length : 3842} 条事件
          </span>
          <Tag tone="neutral">append-only</Tag>
        </div>
      </section>

      <Modal
        open={inviteOpen}
        title={isAdmin ? '创建分析师账号' : '邀请游客账号'}
        description={
          isAdmin
            ? '管理员创建分析师；分析师拥有全部业务写入权限，但不能管理其他分析师。'
            : '游客可查看全部业务板块，但不能新建、修改、删除、预测、训练、签字、发布或回滚。'
        }
        onClose={() => setInviteOpen(false)}
        footer={
          <>
            <button className="button button-secondary" type="button" onClick={() => setInviteOpen(false)}>取消</button>
            <button
              className="button button-primary"
              type="button"
              disabled={
                inviting ||
                !email.includes('@') ||
                !username.trim() ||
                !displayName.trim() ||
                temporaryPassword.length < 12
              }
              onClick={async () => {
                setInviteError('')
                if (apiMode) {
                  setInviting(true)
                  try {
                    const payload = {
                      username: username.trim(),
                      email: email.trim(),
                      display_name: displayName.trim(),
                      temporary_password: temporaryPassword,
                    }
                    const created = isAdmin
                      ? await createAnalyst(payload)
                      : await inviteGuest(payload)
                    setApiUsers((current) => [...current, created])
                    notify(`API ${roleLabel(created.role)}已创建：${created.username}`)
                  } catch (error) {
                    setInviteError(apiErrorMessage(error))
                    return
                  } finally {
                    setInviting(false)
                  }
                } else {
                  notify(`离线预览：只读邀请未发送到真实 API（${email}）`)
                }
                setInviteOpen(false)
                setEmail('')
                setUsername('')
                setDisplayName('')
                setTemporaryPassword('')
              }}
            >
              <MailPlus size={15} />{' '}
              {inviting
                ? '正在创建'
                : isAdmin
                  ? '创建分析师'
                  : '创建只读账号'}
            </button>
          </>
        }
      >
        <div className="form-stack">
          <div className="form-grid">
            <label className="field-block">
              <span>账号名</span>
              <input
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                placeholder="guest_analyst"
                autoComplete="off"
              />
            </label>
            <label className="field-block">
              <span>显示名</span>
              <input
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                placeholder="赛事访客"
              />
            </label>
          </div>
          <label className="field-block">
            <span>{isAdmin ? '分析师邮箱' : '游客邮箱'}</span>
            <input
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="guest@example.com"
              type="email"
            />
          </label>
          <label className="field-block">
            <span>临时密码（至少 12 位）</span>
            <input
              value={temporaryPassword}
              onChange={(event) => setTemporaryPassword(event.target.value)}
              type="password"
              autoComplete="new-password"
            />
          </label>
          <div className="invite-permissions">
            <KeyValue label="角色" value={isAdmin ? 'analyst' : 'guest'} mono />
            <KeyValue label="写权限" value={isAdmin ? '按业务权限' : '0'} />
            <KeyValue label="访问范围" value="全部业务板块" />
            <KeyValue label="会话" value="邀请后 7 天有效" />
          </div>
          <Callout tone={isAdmin ? 'warning' : 'info'} title={isAdmin ? '管理员授权' : '默认只读'}>
            {isAdmin
              ? '新账号不会获得管理员权限；只有 root 可以创建或注销分析师。'
              : '邀请只授予读取权限。分析师可在账号列表停用游客，不提供提权入口。'}
          </Callout>
          {inviteError && <Callout tone="danger" title="创建失败">{inviteError}</Callout>}
        </div>
      </Modal>
    </div>
  )
}

function mapApiAudit(event: ApiAuditEvent): AuditEvent {
  const successful = ['success', 'succeeded', 'accepted', 'verified'].includes(event.result)
  return {
    id: event.id,
    actor: event.actor_name,
    role: event.actor_role,
    action: event.action,
    object: `${event.object_type}${event.object_id ? ` · ${event.object_id.slice(0, 8)}` : ''}`,
    result: successful ? '成功' : '拒绝',
    reason: event.reason,
    time: new Date(event.created_at).toLocaleString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }),
  }
}

function roleLabel(role: string) {
  return role === 'admin' ? '管理员' : role === 'analyst' ? '分析师' : '游客'
}

function PermissionRow({
  label,
  admin,
  analyst,
  guest,
  rule,
}: {
  label: string
  admin: string
  analyst: string
  guest: string
  rule: string
}) {
  return (
    <tr>
      <td><strong>{label}</strong></td>
      <td><span className="permission-value positive"><Shield size={13} /> {admin}</span></td>
      <td><span className="permission-value positive"><Check size={13} /> {analyst}</span></td>
      <td><span className="permission-value muted"><UserRound size={13} /> {guest}</span></td>
      <td className="mono permission-rule">{rule}</td>
    </tr>
  )
}
