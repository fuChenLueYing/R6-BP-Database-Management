import { useEffect, useMemo, useState } from 'react'
import {
  ArrowDownToLine,
  Check,
  ChevronRight,
  CircleAlert,
  Clock3,
  CloudDownload,
  Database,
  ExternalLink,
  FileSearch,
  Filter,
  GitCompareArrows,
  History,
  LoaderCircle,
  LockKeyhole,
  RefreshCw,
  Search,
  ShieldCheck,
} from 'lucide-react'
import { SNAPSHOTS } from '../data'
import type { Role, SnapshotRow } from '../types'
import { useApiSession } from '../api/ApiSession'
import {
  createIngestJob,
  fetchDataQuality,
  fetchIngestJobs,
  fetchSnapshots,
  subscribeIngestJob,
} from '../api/client'
import type {
  ApiDataQualityReport,
  ApiIngestJob,
  ApiIngestJobEvent,
  ApiSnapshot,
} from '../api/types'
import { Callout, KeyValue, Metric, Progress, SectionHeading, StatusDot, Tag } from '../components/ui'

type SyncStatus = 'idle' | 'queued' | 'running' | 'succeeded' | 'partial' | 'failed'

export function SnapshotsPage({
  role,
  notify,
}: {
  role: Role
  notify: (message: string, tone?: 'default' | 'warning') => void
}) {
  const api = useApiSession()
  const canEdit = role === 'analyst' || role === 'admin'
  const [rows, setRows] = useState<SnapshotRow[]>(SNAPSHOTS)
  const [apiMode, setApiMode] = useState(false)
  const [jobs, setJobs] = useState<ApiIngestJob[]>([])
  const [liveJobStatus, setLiveJobStatus] = useState('')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('全部')
  const [selectedId, setSelectedId] = useState(SNAPSHOTS[0].id)
  const [syncStatus, setSyncStatus] = useState<SyncStatus>('idle')
  const [quality, setQuality] = useState<ApiDataQualityReport | null>(null)

  const loadApiData = async () => {
    const [snapshots, ingestJobs] = await Promise.all([
      fetchSnapshots(),
      fetchIngestJobs(),
    ])
    const mapped = snapshots.map(mapApiSnapshot)
    setRows(mapped)
    setJobs(ingestJobs)
    setSelectedId(mapped[0]?.id ?? '')
    return ingestJobs
  }

  useEffect(() => {
    if (!api.isAuthenticated) {
      setApiMode(false)
      setRows(SNAPSHOTS)
      setJobs([])
      setSelectedId(SNAPSHOTS[0].id)
      return
    }
    let cancelled = false
    const load = async () => {
      try {
        if (cancelled) return
        await loadApiData()
        setApiMode(true)
      } catch (error) {
        if (!cancelled) {
          notify(error instanceof Error ? error.message : '快照 API 加载失败', 'warning')
        }
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [api.isAuthenticated, notify])

  const filtered = useMemo(
    () =>
      rows.filter((row) => {
        const matchesSearch =
          !search ||
          row.match.toLowerCase().includes(search.toLowerCase()) ||
          row.id.toLowerCase().includes(search.toLowerCase())
        const matchesStatus = statusFilter === '全部' || row.status === statusFilter
        return matchesSearch && matchesStatus
      }),
    [rows, search, statusFilter],
  )

  const selected = rows.find((row) => row.id === selectedId) ?? filtered[0]

  useEffect(() => {
    if (!api.isAuthenticated || !apiMode || !selectedId) {
      setQuality(null)
      return
    }
    let cancelled = false
    void fetchDataQuality(selectedId)
      .then((result) => {
        if (!cancelled) setQuality(result)
      })
      .catch(() => {
        if (!cancelled) setQuality(null)
      })
    return () => {
      cancelled = true
    }
  }, [api.isAuthenticated, apiMode, selectedId])

  const startSync = () => {
    if (!canEdit) return
    if (apiMode) {
      setSyncStatus('queued')
      setLiveJobStatus('checking')
      void createIngestJob({
        job_type: 'manual_refresh',
        reason: 'analyst_requested_from_snapshot_page',
        source_snapshot_id: selectedId || null,
        details: { ui_action: 'refresh_task_status' },
      })
        .then(async (createdJob) => {
          setLiveJobStatus(createdJob.status)
          return loadApiData()
        })
        .then(async (ingestJobs) => {
          const latest = ingestJobs[0]
          if (!latest) {
            notify('当前没有导入任务可跟踪', 'warning')
            return
          }
          const currentStatus = toSyncStatus(latest.status)
          setSyncStatus(currentStatus)
          setLiveJobStatus(latest.status)
          if (['queued', 'running'].includes(latest.status)) {
            await subscribeIngestJob(
              latest.id,
              (event: ApiIngestJobEvent) => {
                setLiveJobStatus(event.status)
                setSyncStatus(toSyncStatus(event.status))
                setJobs((current) =>
                  current.map((job) =>
                    job.id === event.job_id
                      ? {
                          ...job,
                          status: event.status,
                          success_count: event.success_count,
                          failure_count: event.failure_count,
                          source_snapshot_id: event.source_snapshot_id,
                          error_message: event.error_message,
                        }
                      : job,
                  ),
                )
              },
            )
            await loadApiData()
          }
          notify(
            `已刷新 ${ingestJobs.length} 个真实任务，最近状态 ${latest.status}`,
            currentStatus === 'failed' ? 'warning' : 'default',
          )
        })
        .catch((error) => {
          setSyncStatus('failed')
          notify(
            error instanceof Error ? error.message : 'SSE 连接失败',
            'warning',
          )
        })
      return
    }
    setSyncStatus('queued')
    window.setTimeout(() => setSyncStatus('running'), 550)
    window.setTimeout(() => {
      setSyncStatus('succeeded')
      notify('同步任务 JOB-2047 已完成 · 8 个对象')
    }, 1300)
  }

  if (!selected) {
    return (
      <div className="page">
        <div className="page-head">
          <div><h1>数据与快照</h1><p>API 中尚无已发布快照。</p></div>
        </div>
        <section className="panel empty-state">
          <h3>没有快照记录</h3>
          <p>请先由分析师通过手工导入 API 提交并发布数据。</p>
        </section>
      </div>
    )
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="title-line">
            <h1>数据与快照</h1>
            <Tag tone={apiMode ? 'info' : 'positive'}>
              <StatusDot tone="positive" /> {apiMode ? 'FastAPI 数据' : '离线合成夹具'}
            </Tag>
          </div>
          <p>
            {apiMode
              ? 'Liquipedia API 为可选空白配置；R6TV ZIP 仅由分析师主动上传，来源、哈希与任务状态来自真实 FastAPI。'
              : '来源、版本、完整率与哈希同屏可追溯；自动同步先入 staging。'}
          </p>
        </div>
        <div className="page-actions">
          <button
            className="button button-secondary"
            type="button"
            onClick={() => {
              window.location.hash = '/review'
              notify('已跳转到字段级审核队列')
            }}
          >
            <GitCompareArrows size={15} />
            版本差异
          </button>
          <button
            className="button button-primary"
            type="button"
            disabled={!canEdit || syncStatus === 'queued' || syncStatus === 'running'}
            onClick={startSync}
          >
            {syncStatus === 'queued' || syncStatus === 'running' ? (
              <LoaderCircle size={15} className="spin" />
            ) : (
              <CloudDownload size={15} />
            )}
            {apiMode ? '刷新任务' : syncStatus === 'succeeded' ? '重新同步' : '发起同步'}
          </button>
        </div>
      </div>

      {syncStatus !== 'idle' && (
        <div className={`task-banner ${syncStatus}`}>
          {syncStatus === 'succeeded' ? (
            <Check size={16} />
          ) : syncStatus === 'partial' || syncStatus === 'failed' ? (
            <CircleAlert size={16} />
          ) : (
            <LoaderCircle size={16} className="spin" />
          )}
          <div>
            <strong>
              {syncStatus === 'queued'
                ? '任务已排队'
                : syncStatus === 'running'
                  ? '正在校验来源与参赛名单'
                  : syncStatus === 'succeeded'
                    ? '同步完成'
                    : syncStatus === 'partial'
                      ? '任务部分成功'
                      : '任务失败'}
            </strong>
            <span>
              {apiMode
                ? `最近任务 ${jobs[0]?.id.slice(0, 8) ?? '—'} · ${liveJobStatus || jobs[0]?.status || '无任务'}`
                : 'JOB-2047 · manual_only test adapter · 幂等键 blast-stage2-20261122'}
            </span>
          </div>
          <Tag
            tone={
              syncStatus === 'succeeded'
                ? 'positive'
                : syncStatus === 'failed'
                  ? 'danger'
                  : syncStatus === 'partial'
                    ? 'warning'
                    : 'info'
            }
          >
            {syncStatus}
          </Tag>
        </div>
      )}

      <div className="snapshot-kpis">
        <div className="snapshot-kpi primary">
          <span>当前发布快照</span>
          <strong>{selected.id}</strong>
          <small>
            <LockKeyhole size={13} /> {selected.cutoff} 锁定
          </small>
        </div>
        <div className="snapshot-kpi">
          <Metric
            label="完整率"
            value={quality?.bp_completeness ?? selected.completeness ?? '未计算'}
            suffix={quality || selected.completeness !== null ? '%' : undefined}
            tone={
              (quality?.bp_completeness ?? selected.completeness ?? 0) >= 95
                ? 'positive'
                : 'warning'
            }
            hint={quality ? 'API 质量报告 · 门槛 ≥ 95%' : 'API 尚未返回质量报告'}
          />
        </div>
        <div className="snapshot-kpi">
          <Metric
            label="已对账参赛队"
            value={
              quality
                ? `${quality.confirmed_competition_teams} / ${quality.competition_teams_total}`
                : apiMode
                  ? '未计算'
                  : '8 / 8'
            }
            hint="competition_teams"
            tone={apiMode ? 'neutral' : 'positive'}
          />
        </div>
        <div className="snapshot-kpi">
          <Metric
            label="最近任务失败"
            value={jobs.reduce((sum, job) => sum + job.failure_count, 0)}
            suffix="项"
            tone={jobs.some((job) => job.failure_count) ? 'warning' : 'positive'}
            hint="API 任务计数"
          />
        </div>
        <div className="snapshot-kpi">
          <Metric label="数据截止" value={selected.cutoff} hint="Asia/Shanghai" />
        </div>
      </div>

      <div className="snapshot-layout">
        <section className="panel data-table-panel">
          <div className="table-toolbar">
            <SectionHeading
              title="同步与发布记录"
              description={
                apiMode
                  ? '手工导入或分析师录入形成 staging，经审核后发布快照。'
                  : '自动数据进入 staging，审核后形成规范化快照。'
              }
            />
            <div className="toolbar-controls">
              <label className="search-box">
                <Search size={15} />
                <input
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="搜索比赛或快照 ID"
                  aria-label="搜索快照"
                />
              </label>
              <label className="filter-select">
                <Filter size={14} />
                <select
                  value={statusFilter}
                  onChange={(event) => setStatusFilter(event.target.value)}
                  aria-label="筛选状态"
                >
                  <option>全部</option>
                  <option>已发布</option>
                  <option>待审核</option>
                  <option>部分成功</option>
                  <option>已阻断</option>
                </select>
              </label>
            </div>
          </div>
          <div className="table-wrap">
            <table className="data-table snapshot-table">
              <thead>
                <tr>
                  <th>快照 / 对阵</th>
                  <th>来源</th>
                  <th>数据截止</th>
                  <th>完整率</th>
                  <th>状态</th>
                  <th aria-label="详情" />
                </tr>
              </thead>
              <tbody>
                {filtered.map((row) => (
                  <tr
                    key={row.id}
                    className={selected.id === row.id ? 'selected' : ''}
                    onClick={() => setSelectedId(row.id)}
                  >
                    <td>
                      <strong>{row.match}</strong>
                      <span className="mono table-subline">{row.id}</span>
                    </td>
                    <td>
                      <span className="source-cell">
                        <Database size={14} /> {row.source}
                      </span>
                    </td>
                    <td className="mono">{row.cutoff}</td>
                    <td>
                      <div className="inline-progress">
                        <span>{row.completeness === null ? '—' : `${row.completeness}%`}</span>
                        {row.completeness !== null && (
                          <Progress
                            value={row.completeness}
                            compact
                            tone={row.completeness >= 95 ? 'positive' : 'warning'}
                          />
                        )}
                      </div>
                    </td>
                    <td>
                      <SnapshotStatus status={row.status} />
                    </td>
                    <td>
                      <ChevronRight size={15} className="muted-icon" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="table-foot">
            <span>{filtered.length} 条记录 · 原始对象不可变</span>
            <button
              className="icon-text"
              type="button"
              onClick={() =>
                notify(apiMode ? '当前已显示全部 API 快照' : '当前已显示全部演示快照')
              }
            >
              查看全部 <ChevronRight size={13} />
            </button>
          </div>
        </section>

        <aside className="snapshot-inspector">
          <div className="inspector-head">
            <div>
              <small>快照详情</small>
              <strong>{selected.id}</strong>
            </div>
            <SnapshotStatus status={selected.status} />
          </div>
          <div className="inspector-match">
            <div className="match-monogram">M</div>
            <div>
              <strong>{selected.match}</strong>
              <span>{selected.competition}</span>
            </div>
          </div>
          <div className="inspector-grid">
            <KeyValue label="来源" value={selected.source} />
            <KeyValue label="对象行数" value={selected.rows ? selected.rows.toLocaleString() : '未提供'} />
            <KeyValue
              label="完整率"
              value={selected.completeness === null ? '未计算' : `${selected.completeness}%`}
            />
            <KeyValue label="发布人" value={selected.owner} />
            <KeyValue label="截止时间" value={selected.cutoff} />
            <KeyValue label="内容哈希" value={selected.hash} mono />
          </div>
          <Callout tone={selected.status === '已发布' ? 'positive' : 'warning'} title="发布检查">
            {apiMode
              ? selected.status === '已发布'
                ? '该快照状态为 verified；完整率、来源许可和正式质量报告仍需单独验收。'
                : '当前记录未满足 API 发布条件。'
              : selected.status === '已发布'
                ? '来源 revision、参赛队名单和规则版本全部匹配。'
              : '当前记录尚未满足正式发布条件，仍只可在 staging 查看。'}
          </Callout>
          <div className="inspector-actions">
            <button
              className="button button-secondary button-full"
              type="button"
              onClick={() =>
                notify(
                  apiMode
                    ? '当前为 manual_only，来源 URL 为空；请查看快照哈希'
                    : '原始来源地址已复制到证据追溯区',
                  apiMode ? 'warning' : 'default',
                )
              }
            >
              <FileSearch size={15} /> 查看原始来源
            </button>
            <button
              className="button button-ghost button-full"
              type="button"
                disabled={!canEdit}
                title={!canEdit ? '游客不能导出授权数据' : undefined}
              onClick={() => {
                downloadSnapshotEvidence(selected, jobs)
                notify(
                  apiMode
                    ? '已导出当前快照与任务关联 JSON'
                    : '已导出离线合成快照 JSON',
                )
              }}
            >
              <ArrowDownToLine size={15} /> 导出快照详情 JSON
            </button>
          </div>
          <div className="source-url">
            <ExternalLink size={13} />
            <span>
              {selected.sourceUrl ?? 'manual-only · no external URL'} ·{' '}
              {selected.sourceRevision ?? 'revision unavailable'}
            </span>
          </div>
        </aside>
      </div>

      <div className="quality-grid">
        <section className="panel quality-panel">
          <SectionHeading title="数据质量硬门槛" description="发布阻断以硬性检查为准，不由页面提示替代。" />
          <div className="quality-list">
            {apiMode ? (
              <>
              <QualityRow
                label="BP 完整率"
                value={quality ? `${quality.bp_completeness}%` : '未计算'}
                threshold="≥ 95%"
                pass={(quality?.bp_completeness ?? 0) >= 95}
                warning={(quality?.bp_completeness ?? 0) < 95}
              />
              <QualityRow
                label="地图 / 比分 / 顺序对账"
                value={quality ? `${quality.map_reconciliation}%` : '未计算'}
                threshold="100%"
                pass={quality?.map_reconciliation === 100}
                warning={quality?.map_reconciliation !== 100}
              />
              <QualityRow
                label="来源与版本追溯"
                value={quality?.source_traceable ? '可追溯' : '不可追溯'}
                threshold="哈希 + parser + snapshot"
                pass={quality?.source_traceable === true}
                warning={quality?.source_traceable !== true}
              />
              <QualityRow
                label="参赛名单确认"
                value={quality ? `${quality.team_completeness}%` : '未计算'}
                threshold="100%"
                pass={quality?.team_completeness === 100}
                warning={quality?.team_completeness !== 100}
              />
              <QualityRow
                label="规则来源"
                value={quality ? '合成测试规则' : '未计算'}
                threshold="生产需官方规则"
                pass={false}
                warning
              />
              </>
            ) : (
              <>
                <QualityRow label="BP 完整率" value="95.4%" threshold="≥ 95%" pass />
                <QualityRow label="地图 / 比分 / 顺序对账" value="100%" threshold="100%" pass />
                <QualityRow label="未来信息泄漏" value="0 项" threshold="= 0" pass />
                <QualityRow label="低样本地图标记" value="2 张" threshold="必须显式" pass warning />
                <QualityRow label="官方规则来源" value="有效" threshold="未过期" pass />
              </>
            )}
          </div>
        </section>
        <section className="panel sync-log">
          <SectionHeading title="最近任务" action={<History size={16} />} />
          <div className="log-list">
            {apiMode
              ? jobs.slice(0, 5).map((job) => (
                  <LogRow
                    key={job.id}
                    time={formatTime(job.created_at)}
                    title={`${job.job_type} · ${job.id.slice(0, 8)}`}
                    status={toLogStatus(job.status)}
                  />
                ))
              : (
                <>
                  <LogRow time="17:00" title="手工数据导入预检" status="succeeded" />
                  <LogRow time="16:44" title="队伍别名对账" status="partial" />
                  <LogRow time="16:18" title="规则 revision 校验" status="succeeded" />
                  <LogRow time="15:56" title="空内容负例测试" status="failed" />
                </>
              )}
          </div>
        </section>
      </div>
    </div>
  )
}

function SnapshotStatus({ status }: { status: SnapshotRow['status'] }) {
  const tone =
    status === '已发布'
      ? 'positive'
      : status === '已阻断'
        ? 'danger'
        : status === '部分成功'
          ? 'warning'
          : 'info'
  return (
    <Tag tone={tone}>
      <StatusDot tone={tone} /> {status}
    </Tag>
  )
}

function QualityRow({
  label,
  value,
  threshold,
  pass,
  warning,
}: {
  label: string
  value: string
  threshold: string
  pass: boolean
  warning?: boolean
}) {
  return (
    <div className="quality-row">
      <span className={pass ? 'quality-check' : 'quality-check fail'}>
        {warning ? <CircleAlert size={14} /> : <Check size={14} />}
      </span>
      <div>
        <strong>{label}</strong>
        <small>门槛 {threshold}</small>
      </div>
      <strong>{value}</strong>
    </div>
  )
}

function LogRow({
  time,
  title,
  status,
}: {
  time: string
  title: string
  status: 'queued' | 'running' | 'succeeded' | 'partial' | 'failed'
}) {
  const tone =
    status === 'succeeded'
      ? 'positive'
      : status === 'partial'
        ? 'warning'
        : status === 'failed'
          ? 'danger'
          : 'info'
  return (
    <div className="log-row">
      <span className="mono">{time}</span>
      <div>
        <strong>{title}</strong>
        <small>
          {status === 'succeeded'
            ? '完成'
            : status === 'partial'
              ? '部分成功 · 可查看失败行'
              : status === 'failed'
                ? '失败 · 可行动原因'
                : status === 'queued'
                  ? '排队中'
                  : '运行中'}
        </small>
      </div>
      <Tag tone={tone}>{status}</Tag>
    </div>
  )
}

function mapApiSnapshot(row: ApiSnapshot): SnapshotRow {
  const status: SnapshotRow['status'] =
    row.status === 'verified' || row.status === 'published'
      ? '已发布'
      : row.status === 'rejected'
        ? '已阻断'
        : row.status === 'partial'
          ? '部分成功'
          : '待审核'
  return {
    id: row.id,
    match: row.source_revision ?? row.source_type,
    competition: row.source_type,
    source: row.source_type === 'r6tv_csv_zip_batch' ? 'R6TV ZIP' : '手工录入',
    cutoff: formatDateTime(row.as_of_time),
    completeness: null,
    rows: 0,
    status,
    hash: `${row.content_hash.slice(0, 6)}…${row.content_hash.slice(-4)}`,
    owner: 'API',
    sourceUrl: row.source_url,
    sourceRevision: row.source_revision,
  }
}

function formatDateTime(value: string) {
  return new Date(value).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

function formatTime(value: string) {
  return new Date(value).toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

function toSyncStatus(status: string): SyncStatus {
  if (status === 'queued' || status === 'running') return status
  if (status === 'partial') return 'partial'
  if (status === 'failed' || status === 'dead_letter') return 'failed'
  return 'succeeded'
}

function toLogStatus(
  status: string,
): 'queued' | 'running' | 'succeeded' | 'partial' | 'failed' {
  if (status === 'queued' || status === 'running' || status === 'partial') {
    return status
  }
  return status === 'succeeded' ? 'succeeded' : 'failed'
}

function downloadSnapshotEvidence(snapshot: SnapshotRow, jobs: ApiIngestJob[]) {
  const payload = {
    evidence_type: 'snapshot_detail',
    generated_at: new Date().toISOString(),
    snapshot,
    related_jobs: jobs.filter(
      (job) => job.source_snapshot_id === snapshot.id || snapshot.id === '',
    ),
  }
  const blob = new Blob([JSON.stringify(payload, null, 2)], {
    type: 'application/json;charset=utf-8',
  })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `snapshot-${snapshot.id.slice(0, 12)}.json`
  anchor.click()
  URL.revokeObjectURL(url)
}
