import { useEffect, useState } from 'react'
import { LogIn, PlugZap, ShieldCheck } from 'lucide-react'
import { apiErrorMessage } from '../api/ApiSession'
import { useApiSession } from '../api/ApiSession'
import { Modal } from './Modal'
import { Callout, Tag } from './ui'

export function ApiConnectionModal({
  open,
  preferredUsername,
  onClose,
  notify,
}: {
  open: boolean
  preferredUsername?: string
  onClose: () => void
  notify: (message: string, tone?: 'default' | 'warning') => void
}) {
  const { backendStatus, login, user, logout } = useApiSession()
  const [username, setUsername] = useState(preferredUsername ?? user?.username ?? 'analyst')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (open) {
      setUsername(preferredUsername ?? user?.username ?? 'analyst')
      setPassword('')
      setError('')
    }
  }, [open, preferredUsername, user])

  const authenticate = async () => {
    setSubmitting(true)
    setError('')
    try {
      await login(username.trim(), password)
      notify(`API 已连接：${username.trim()}`)
      setPassword('')
      onClose()
    } catch (caught) {
      setError(apiErrorMessage(caught))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Modal
      open={open}
      title="连接真实后端"
      description="登录后页面会读取 FastAPI 数据库；未连接时仍保留明确标记的离线设计预览。"
      onClose={onClose}
      footer={
        <>
          <button className="button button-secondary" type="button" onClick={onClose}>
            关闭
          </button>
          <button
            className="button button-primary"
            type="button"
            disabled={submitting || !username.trim()}
            onClick={() => void authenticate()}
          >
            <LogIn size={15} />
            {submitting ? '正在登录' : '登录并连接'}
          </button>
        </>
      }
    >
      <div className="api-connection-state">
        <span className={`api-state-icon ${backendStatus}`}>
          <PlugZap size={19} />
        </span>
        <div>
          <strong>
            {backendStatus === 'online'
              ? 'FastAPI 在线'
              : backendStatus === 'checking'
                ? '正在检查后端'
                : 'FastAPI 离线'}
          </strong>
          <span>本地 GUI 使用同源 `/api` 代理</span>
        </div>
        <Tag tone={backendStatus === 'online' ? 'positive' : 'warning'}>
          {backendStatus}
        </Tag>
      </div>
      {user && (
        <div className="api-current-session">
          <ShieldCheck size={16} />
          <span>
            当前会话：{user.display_name} · {user.role}
          </span>
          <button
            type="button"
            onClick={() => {
              logout()
              notify('已退出 API 会话', 'warning')
            }}
          >
            退出会话
          </button>
        </div>
      )}
      <div className="form-grid">
        <label className="field-block">
          <span>账号</span>
          <input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" />
        </label>
        <label className="field-block">
          <span>密码</span>
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete="current-password"
            onKeyDown={(event) => {
              if (event.key === 'Enter' && username) void authenticate()
            }}
          />
        </label>
      </div>
      {username.trim().toLowerCase() === 'root' && !user && (
        <Callout tone="warning" title="root 首次密码绑定">
          如果 root 尚未完成首次绑定，本次输入的密码会被保存为管理员密码；绑定后必须继续使用该密码。
        </Callout>
      )}
      {error && <Callout tone="danger" title="连接失败">{error}</Callout>}
      <Callout tone="info" title="本地 Alpha 账号">
        管理员首次使用 <code>root</code>，密码由第一次登录输入决定。分析师可使用{' '}
        <code>analyst / Analyst!2026</code>；游客使用 <code>guest / Guest!2026</code>。
        这些仅是本机合成夹具账号。
      </Callout>
    </Modal>
  )
}
