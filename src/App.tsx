import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { CircleAlert, Info, RotateCcw, ShieldCheck, X } from 'lucide-react'
import { ApiConnectionModal } from './components/ApiConnectionModal'
import { Sidebar, Topbar } from './components/Layout'
import { useApiSession } from './api/ApiSession'
import type { PageId, Role } from './types'
import { PAGE_LABELS } from './components/Layout'

interface AppRoute {
  page: PageId
  params: URLSearchParams
}

const PreMatchPage = lazy(() =>
  import('./pages/PreMatchPage').then((module) => ({ default: module.PreMatchPage })),
)
const BPTablePage = lazy(() =>
  import('./pages/BPTablePage').then((module) => ({ default: module.BPTablePage })),
)
const TeamsPage = lazy(() =>
  import('./pages/TeamsPage').then((module) => ({ default: module.TeamsPage })),
)
const SnapshotsPage = lazy(() =>
  import('./pages/SnapshotsPage').then((module) => ({ default: module.SnapshotsPage })),
)
const ReviewPage = lazy(() =>
  import('./pages/ReviewPage').then((module) => ({ default: module.ReviewPage })),
)
const TacticsPage = lazy(() =>
  import('./pages/TacticsPage').then((module) => ({ default: module.TacticsPage })),
)
const FeedbackPage = lazy(() =>
  import('./pages/FeedbackPage').then((module) => ({ default: module.FeedbackPage })),
)
const ModelsPage = lazy(() =>
  import('./pages/ModelsPage').then((module) => ({ default: module.ModelsPage })),
)
const AccessPage = lazy(() =>
  import('./pages/AccessPage').then((module) => ({ default: module.AccessPage })),
)

const VALID_PAGES = new Set<PageId>([
  'pre-match',
  'bp-table',
  'teams',
  'snapshots',
  'review',
  'tactics',
  'feedback',
  'models',
  'access',
])

function routeFromHash(): AppRoute {
  const raw = window.location.hash.replace(/^#\/?/, '')
  const [rawPage, rawQuery = ''] = raw.split('?', 2)
  const page = rawPage as PageId
  return {
    page: VALID_PAGES.has(page) ? page : 'pre-match',
    params: new URLSearchParams(rawQuery),
  }
}

function initialRole(): Role {
  try {
    return localStorage.getItem('mapbp:role') === 'guest' ? 'guest' : 'analyst'
  } catch {
    return 'analyst'
  }
}

interface ToastState {
  id: number
  message: string
  tone: 'default' | 'warning'
}

export default function App() {
  const api = useApiSession()
  const [route, setRoute] = useState<AppRoute>(routeFromHash)
  const currentPage = route.page
  const routeTeamId = route.params.get('team') ?? undefined
  const [role, setRoleState] = useState<Role>(initialRole)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [toast, setToast] = useState<ToastState | null>(null)
  const [apiDialog, setApiDialog] = useState<{
    open: boolean
    preferredUsername?: string
  }>({ open: false })
  const toastTimer = useRef<number | null>(null)

  const navigate = useCallback((page: PageId, options?: { teamId?: string }) => {
    const params = new URLSearchParams()
    if (options?.teamId) params.set('team', options.teamId)
    const query = params.size ? `?${params.toString()}` : ''
    window.location.hash = `/${page}${query}`
    setRoute({ page, params })
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [])

  const setPreviewRole = useCallback((nextRole: Role) => {
    setRoleState(nextRole)
    try {
      localStorage.setItem('mapbp:role', nextRole)
    } catch {
      // Storage can be unavailable in private or embedded contexts.
    }
    showToast(
      nextRole === 'guest'
        ? '已切换为游客：全模块只读，写操作不可用'
        : nextRole === 'admin'
          ? '系统管理员：全部业务权限和分析师账号管理'
          : '已切换为分析师：全模块可编辑，高风险操作需二次确认',
      nextRole === 'guest' ? 'warning' : 'default',
    )
  }, [])

  const showToast = useCallback(
    (message: string, tone: 'default' | 'warning' = 'default') => {
      if (toastTimer.current) window.clearTimeout(toastTimer.current)
      setToast({ id: Date.now(), message, tone })
      toastTimer.current = window.setTimeout(() => setToast(null), 3600)
    },
    [],
  )

  useEffect(() => {
    const onHashChange = () => setRoute(routeFromHash())
    window.addEventListener('hashchange', onHashChange)
    if (!window.location.hash) window.location.hash = '/pre-match'
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  useEffect(() => {
    document.title = `${PAGE_LABELS[currentPage]} · R6-MAPBP`
  }, [currentPage])

  useEffect(
    () => () => {
      if (toastTimer.current) window.clearTimeout(toastTimer.current)
    },
    [],
  )

  const effectiveRole =
    api.user?.role ?? (api.backendStatus === 'online' ? 'guest' : role)
  const openApiDialog = useCallback((preferredUsername?: string) => {
    setApiDialog({ open: true, preferredUsername })
  }, [])
  const requestRole = useCallback(
    (nextRole: Role) => {
      if (api.backendStatus === 'online') {
        openApiDialog(nextRole === 'analyst' ? 'analyst' : 'guest')
      } else {
        setPreviewRole(nextRole)
      }
    },
    [api.backendStatus, openApiDialog, setPreviewRole],
  )
  const pageProps = { role: effectiveRole, notify: showToast }

  return (
    <div className="app-shell">
      <Sidebar
        currentPage={currentPage}
        navigate={navigate}
        mobileOpen={mobileOpen}
        closeMobile={() => setMobileOpen(false)}
        notify={(message) => showToast(message)}
        apiUser={api.user}
      />
      <div className="app-main">
        <Topbar
          currentPage={currentPage}
          role={effectiveRole}
          requestRole={requestRole}
          openMenu={() => setMobileOpen(true)}
          notify={(message) => showToast(message)}
          backendStatus={api.backendStatus}
          apiUser={api.user}
          openApiDialog={openApiDialog}
        />
        {effectiveRole === 'guest' && (
          <div className="guest-banner">
            <ShieldCheck size={16} />
            <span>
              <strong>{api.user ? '游客只读模式' : '未登录只读模式'}</strong>
              {api.user
                ? '所有生成、编辑、审核、签署、发布与回滚入口已关闭；写请求在 API 侧也会返回 403。'
                : 'API 在线但尚未登录；业务页面保持只读。点击登录后按后端角色启用权限。'}
            </span>
            <button type="button" onClick={() => requestRole('analyst')}>
              {api.user ? '重新登录分析师' : '登录分析师账号'}
            </button>
          </div>
        )}
        <main
          className={`content content-${currentPage}`}
          key={`${currentPage}:${routeTeamId ?? ''}`}
        >
          <Suspense fallback={<PageLoading />}>
            {currentPage === 'pre-match' && (
              <PreMatchPage
                {...pageProps}
                navigate={navigate}
                initialTeamId={routeTeamId}
              />
            )}
            {currentPage === 'bp-table' && <BPTablePage {...pageProps} />}
            {currentPage === 'teams' && (
              <TeamsPage {...pageProps} navigate={navigate} />
            )}
            {currentPage === 'snapshots' && <SnapshotsPage {...pageProps} />}
            {currentPage === 'review' && (
              <ReviewPage {...pageProps} navigate={navigate} />
            )}
            {currentPage === 'tactics' && (
              <TacticsPage {...pageProps} initialTeamId={routeTeamId} />
            )}
            {currentPage === 'feedback' && <FeedbackPage {...pageProps} />}
            {currentPage === 'models' && <ModelsPage {...pageProps} />}
            {currentPage === 'access' && (
              <AccessPage
                {...pageProps}
                setRole={requestRole}
                notify={(message) => showToast(message)}
              />
            )}
          </Suspense>
        </main>
      </div>

      {toast && (
        <div className={`toast ${toast.tone === 'warning' ? 'toast-warning' : ''}`} role="status" key={toast.id}>
          <span className="toast-icon">
            {toast.tone === 'warning' ? <CircleAlert size={16} /> : <Info size={16} />}
          </span>
          <p>{toast.message}</p>
          <button type="button" onClick={() => setToast(null)} aria-label="关闭提示">
            <X size={15} />
          </button>
        </div>
      )}

      <button
        className="reset-demo"
        type="button"
        title="恢复默认演示身份"
        aria-label="恢复默认演示身份"
        onClick={() => requestRole('analyst')}
      >
        <RotateCcw size={14} />
      </button>
      <ApiConnectionModal
        open={apiDialog.open}
        preferredUsername={apiDialog.preferredUsername}
        onClose={() => setApiDialog({ open: false })}
        notify={showToast}
      />
    </div>
  )
}

function PageLoading() {
  return (
    <div className="page-loading" role="status" aria-live="polite" aria-label="页面加载中">
      <span />
      <span />
      <span />
    </div>
  )
}
