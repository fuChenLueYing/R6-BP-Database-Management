import type { CSSProperties, ReactNode } from 'react'
import clsx from 'clsx'
import { ArrowUpRight, CircleAlert, Info, ShieldCheck } from 'lucide-react'
import type { Tone } from '../types'

export function Tag({
  children,
  tone = 'neutral',
  className,
}: {
  children: ReactNode
  tone?: Tone
  className?: string
}) {
  return <span className={clsx('tag', `tag-${tone}`, className)}>{children}</span>
}

export function StatusDot({ tone = 'positive' }: { tone?: Tone }) {
  return <span className={clsx('status-dot', `status-${tone}`)} aria-hidden="true" />
}

export function Progress({
  value,
  tone = 'positive',
  label,
  compact = false,
}: {
  value: number
  tone?: Tone
  label?: string
  compact?: boolean
}) {
  return (
    <div className={clsx('progress-wrap', compact && 'progress-compact')}>
      {label && <span className="progress-label">{label}</span>}
      <div
        className="progress-track"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(value)}
        aria-label={label ?? '完成度'}
      >
        <span className={clsx('progress-fill', `fill-${tone}`)} style={{ width: `${value}%` }} />
      </div>
      <span className="progress-value">{value.toFixed(1)}%</span>
    </div>
  )
}

export function ConfidenceBadge({ level }: { level: '高' | '中' | '低' }) {
  const tone: Tone = level === '高' ? 'positive' : level === '中' ? 'warning' : 'danger'
  return <Tag tone={tone}>{level}置信</Tag>
}

export function Metric({
  label,
  value,
  suffix,
  hint,
  tone = 'neutral',
}: {
  label: string
  value: string | number
  suffix?: string
  hint?: string
  tone?: Tone
}) {
  return (
    <div className="metric">
      <span className="metric-label">{label}</span>
      <div className="metric-line">
        <strong className={clsx('metric-value', `text-${tone}`)}>{value}</strong>
        {suffix && <span className="metric-suffix">{suffix}</span>}
      </div>
      {hint && <span className="metric-hint">{hint}</span>}
    </div>
  )
}

export function Callout({
  tone = 'info',
  title,
  children,
  icon,
}: {
  tone?: Tone
  title: string
  children: ReactNode
  icon?: ReactNode
}) {
  const FallbackIcon = tone === 'danger' ? CircleAlert : tone === 'positive' ? ShieldCheck : Info
  return (
    <div className={clsx('callout', `callout-${tone}`)}>
      <span className="callout-icon">{icon ?? <FallbackIcon size={16} />}</span>
      <div>
        <strong>{title}</strong>
        <p>{children}</p>
      </div>
    </div>
  )
}

export function TeamMark({
  initials,
  accent,
  accentSoft,
  size = 'md',
}: {
  initials: string
  accent: string
  accentSoft: string
  size?: 'sm' | 'md' | 'lg'
}) {
  const style = {
    '--team-accent': accent,
    '--team-soft': accentSoft,
  } as CSSProperties
  return (
    <span className={clsx('team-mark', `team-mark-${size}`)} style={style} aria-hidden="true">
      <span>{initials}</span>
    </span>
  )
}

export function SectionHeading({
  title,
  action,
  description,
}: {
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <div className="section-heading">
      <div>
        <h2>{title}</h2>
        {description && <p>{description}</p>}
      </div>
      {action}
    </div>
  )
}

export function IconText({
  children,
  onClick,
}: {
  children: ReactNode
  onClick?: () => void
}) {
  return (
    <button className="icon-text" onClick={onClick} type="button">
      {children}
      <ArrowUpRight size={14} />
    </button>
  )
}

export function KeyValue({
  label,
  value,
  mono = false,
}: {
  label: string
  value: ReactNode
  mono?: boolean
}) {
  return (
    <div className="key-value">
      <span>{label}</span>
      <strong className={clsx(mono && 'mono')}>{value}</strong>
    </div>
  )
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string
  description: string
  action?: ReactNode
}) {
  return (
    <div className="empty-state">
      <div className="empty-mark" aria-hidden="true">
        <span />
        <span />
        <span />
      </div>
      <h3>{title}</h3>
      <p>{description}</p>
      {action}
    </div>
  )
}
