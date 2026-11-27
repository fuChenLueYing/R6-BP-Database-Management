import type { LucideIcon } from 'lucide-react'
import {
  Bell,
  BookOpen,
  Bot,
  ChevronDown,
  ClipboardCheck,
  Database,
  History,
  Menu,
  Radar,
  ShieldCheck,
  Swords,
  Users,
  X,
} from 'lucide-react'
import type { PageId, Role } from '../types'
import { DEMO_MATCH } from '../data'
import type { ApiUser } from '../api/types'
import type { BackendStatus } from '../api/ApiSession'
import { StatusDot } from './ui'

export interface NavItem {
  id: PageId
  label: string
  icon: LucideIcon
  badge?: string
}

export const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: '现场决策',
    items: [
      { id: 'pre-match', label: '赛前工作台', icon: Radar },
      { id: 'bp-table', label: 'BP 决策台', icon: Swords, badge: 'LIVE' },
      { id: 'teams', label: '赛事队伍库', icon: Users },
      { id: 'tactics', label: '战术知识库', icon: BookOpen },
    ],
  },
  {
    label: '数据与学习',
    items: [
      { id: 'snapshots', label: '数据与快照', icon: Database },
      { id: 'review', label: '审核队列', icon: ClipboardCheck },
      { id: 'feedback', label: '赛后闭环', icon: History },
      { id: 'models', label: '模型治理', icon: Bot },
    ],
  },
  {
    label: '系统',
    items: [{ id: 'access', label: '身份与审计', icon: ShieldCheck }],
  },
]

export const PAGE_LABELS: Record<PageId, string> = Object.fromEntries(
  NAV_GROUPS.flatMap((group) => group.items.map((item) => [item.id, item.label])),
) as Record<PageId, string>

export function Sidebar({
  currentPage,
  navigate,
  mobileOpen,
  closeMobile,
  notify,
  apiUser,
}: {
  currentPage: PageId
  navigate: (page: PageId, options?: { teamId?: string }) => void
  mobileOpen: boolean
  closeMobile: () => void
  notify: (message: string) => void
  apiUser: ApiUser | null
}) {
  return (
    <>
      {mobileOpen && <button className="mobile-scrim" onClick={closeMobile} aria-label="关闭导航" />}
      <aside className={`sidebar ${mobileOpen ? 'sidebar-open' : ''}`}>
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <div className="brand-copy">
            <strong>R6 · MAPBP</strong>
            <span>赛训决策台</span>
          </div>
          <button className="mobile-close" onClick={closeMobile} aria-label="关闭导航">
            <X size={18} />
          </button>
        </div>

        <button
          className="competition-switcher"
          type="button"
          title="切换赛事（原型）"
          onClick={() => notify('当前版本已锁定 BLAST Major · Stage 2 演示赛事')}
        >
          <span className="competition-mark">M</span>
          <span>
            <small>当前赛事</small>
            <strong>BLAST Major · Stage 2</strong>
          </span>
          <ChevronDown size={15} />
        </button>

        <nav className="side-nav" aria-label="主导航">
          {NAV_GROUPS.map((group) => (
            <div className="nav-group" key={group.label}>
              <span className="nav-group-label">{group.label}</span>
              {group.items.map((item) => {
                const Icon = item.icon
                return (
                  <button
                    type="button"
                    key={item.id}
                    className={`nav-item ${currentPage === item.id ? 'active' : ''}`}
                    onClick={() => {
                      navigate(item.id)
                      closeMobile()
                    }}
                    aria-current={currentPage === item.id ? 'page' : undefined}
                  >
                    <Icon size={17} strokeWidth={1.8} />
                    <span>{item.label}</span>
                    {item.badge && (
                      <em className={item.badge === 'LIVE' ? 'nav-live' : ''}>{item.badge}</em>
                    )}
                  </button>
                )
              })}
            </div>
          ))}
        </nav>

        <div className="sidebar-foot">
          <div className="fixture-label">
            <StatusDot tone={apiUser ? 'positive' : 'warning'} />
            <span>{apiUser ? 'API 会话 · ALPHA' : '合成夹具 · ALPHA'}</span>
          </div>
          <div className="snapshot-mini">
            <div>
              <small>{apiUser ? '登录身份' : '当前演示快照'}</small>
              <strong>{apiUser ? `${apiUser.display_name} · ${apiUser.role}` : DEMO_MATCH.snapshotId}</strong>
            </div>
            <span>{apiUser ? 'LIVE' : `${DEMO_MATCH.completeness}%`}</span>
          </div>
          <p>
            {apiUser
              ? '数据来自本机 FastAPI；仍为 synthetic fixture 环境。'
              : '非生产数据，不产生赛事决策效力。'}
          </p>
        </div>
      </aside>
    </>
  )
}

export function Topbar({
  currentPage,
  role,
  requestRole,
  openMenu,
  notify,
  backendStatus,
  apiUser,
  openApiDialog,
}: {
  currentPage: PageId
  role: Role
  requestRole: (role: Role) => void
  openMenu: () => void
  notify: (message: string) => void
  backendStatus: BackendStatus
  apiUser: ApiUser | null
  openApiDialog: (preferredUsername?: string) => void
}) {
  return (
    <header className="topbar">
      <div className="topbar-left">
        <button className="menu-button" onClick={openMenu} aria-label="打开导航" type="button">
          <Menu size={19} />
        </button>
        <span className="crumb-root">R6-MAPBP</span>
        <span className="crumb-separator">/</span>
        <strong>{PAGE_LABELS[currentPage]}</strong>
      </div>
      <div className="topbar-actions">
        <button
          className={`api-status-button status-${backendStatus}`}
          type="button"
          onClick={() => openApiDialog(apiUser?.username)}
          title={apiUser ? '管理 API 会话' : '登录本地 FastAPI'}
        >
          <span />
          {backendStatus === 'online'
            ? apiUser
              ? `API · ${apiUser.role}`
              : 'API 在线'
            : backendStatus === 'checking'
              ? '连接中'
              : 'API 离线'}
        </button>
        <div className="data-indicator" title="数据截止与同步状态">
          <StatusDot tone="positive" />
          <span>数据截至</span>
          <strong>{apiUser ? 'LIVE' : '18:00'}</strong>
        </div>
        {role === 'admin' ? (
          <div className="role-switch">
            <button
              type="button"
              className="active"
              aria-pressed="true"
              title="系统管理员：业务权限 + 分析师账号管理"
            >
              <ShieldCheck size={13} /> 管理员
            </button>
          </div>
        ) : (
          <div className="role-switch" role="group" aria-label="切换演示身份">
            <button
              type="button"
              className={role === 'analyst' ? 'active' : ''}
              onClick={() => requestRole('analyst')}
              aria-pressed={role === 'analyst'}
              title="分析师：全模块可编辑"
            >
              分析师
            </button>
            <button
              type="button"
              className={role === 'guest' ? 'active' : ''}
              onClick={() => requestRole('guest')}
              aria-pressed={role === 'guest'}
              title="游客：全模块只读"
            >
              游客
            </button>
          </div>
        )}
        <button
          className="topbar-icon"
          type="button"
          aria-label="通知"
          onClick={() =>
            notify('通知与告警中心将在 B16 质量、安全与性能阶段接入')
          }
        >
          <Bell size={18} />
          <span className="notification-dot" />
        </button>
        <div
          className="current-user"
          title={
            apiUser?.display_name ??
            (role === 'analyst' ? '林澈 · 界面预览' : '游客 · 界面预览')
          }
        >
          <span>{apiUser?.display_name ?? (role === 'analyst' ? '林澈' : '游客')}</span>
          <small>
            {apiUser
              ? apiUser.role === 'admin'
                ? '管理员'
                : apiUser.role === 'analyst'
                  ? '分析师'
                  : '游客'
              : role === 'analyst'
                ? '界面预览'
                : '只读预览'}
          </small>
          <div className="user-mark">
            {apiUser
              ? apiUser.display_name.slice(0, 2).toUpperCase()
              : role === 'analyst'
                ? 'LC'
                : 'GU'}
          </div>
        </div>
      </div>
    </header>
  )
}
