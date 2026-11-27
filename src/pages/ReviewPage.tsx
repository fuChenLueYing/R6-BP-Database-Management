import { useEffect, useMemo, useState } from 'react'
import {
  ArrowLeftRight,
  Check,
  CheckCheck,
  ChevronRight,
  CircleAlert,
  Clock3,
  Database,
  FileInput,
  Filter,
  History,
  ListFilter,
  Search,
  ShieldCheck,
  UserRoundCheck,
  X,
} from 'lucide-react'
import { REVIEW_ITEMS } from '../data'
import type { PageId, Role, ReviewItem } from '../types'
import { useApiSession } from '../api/ApiSession'
import {
  decideReview,
  fetchCompetitions,
  fetchReviews,
  importMatchesFile,
  importR6tvZipBatch,
  importRoundsFile,
  revokeReview,
} from '../api/client'
import type { ApiCompetition, ApiManualImportResult, ApiReview } from '../api/types'
import { Modal } from '../components/Modal'
import { Callout, EmptyState, KeyValue, SectionHeading, StatusDot, Tag } from '../components/ui'

export function ReviewPage({
  role,
  navigate,
  notify,
}: {
  role: Role
  navigate: (page: PageId) => void
  notify: (message: string, tone?: 'default' | 'warning') => void
}) {
  const api = useApiSession()
  const canEdit = role === 'analyst' || role === 'admin'
  const [items, setItems] = useState<ReviewItem[]>(REVIEW_ITEMS)
  const [selectedId, setSelectedId] = useState(REVIEW_ITEMS[0].id)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<
    '全部' | '待审核' | '已通过' | '已拒绝' | '已撤销'
  >('全部')
  const [reason, setReason] = useState('来源与回放一致，接受建议值')
  const [apiMode, setApiMode] = useState(false)
  const [importOpen, setImportOpen] = useState(false)
  const [importType, setImportType] = useState<'matches' | 'rounds' | 'r6tv'>('matches')
  const [importFiles, setImportFiles] = useState<File[]>([])
  const [importCompetitionId, setImportCompetitionId] = useState('')
  const [importPreview, setImportPreview] = useState<ApiManualImportResult | null>(null)
  const [importBusy, setImportBusy] = useState(false)
  const [importError, setImportError] = useState('')
  const [rightsAttested, setRightsAttested] = useState(false)
  const [competitions, setCompetitions] = useState<ApiCompetition[]>([])

  useEffect(() => {
    if (!api.isAuthenticated) {
      setApiMode(false)
      setItems(REVIEW_ITEMS)
      setSelectedId(REVIEW_ITEMS[0].id)
      return
    }
    let cancelled = false
    const load = async () => {
      try {
        const [rows, competitionRows] = await Promise.all([
          fetchReviews(),
          fetchCompetitions(),
        ])
        if (cancelled) return
        const mapped = rows.map(mapApiReview)
        setApiMode(true)
        setItems(mapped)
        setSelectedId(mapped[0]?.id ?? '')
        setCompetitions(competitionRows)
        setImportCompetitionId(competitionRows[0]?.id ?? '')
      } catch (error) {
        if (!cancelled) {
          notify(error instanceof Error ? error.message : '审核队列加载失败', 'warning')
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
      items.filter(
        (item) =>
          (!search ||
            item.id.toLowerCase().includes(search.toLowerCase()) ||
            item.match.toLowerCase().includes(search.toLowerCase())) &&
          (statusFilter === '全部' || item.status === statusFilter),
      ),
    [items, search, statusFilter],
  )

  const selected = items.find((item) => item.id === selectedId)

  const decide = async (decision: '已通过' | '已拒绝') => {
    if (!canEdit || !selected) return
    if (apiMode && selected.apiId) {
      try {
        const updated = await decideReview(selected.apiId, {
          decision: decision === '已通过' ? 'verified' : 'rejected',
          reason,
          expected_version: selected.apiVersion ?? 1,
        })
        const mapped = mapApiReview(updated)
        setItems((current) =>
          current.map((item) => (item.id === selected.id ? mapped : item)),
        )
        notify(`${selected.id} 已写入真实审核 API`, decision === '已拒绝' ? 'warning' : 'default')
      } catch (error) {
        notify(error instanceof Error ? error.message : '审核写入失败', 'warning')
      }
      return
    }
    setItems((current) =>
      current.map((item) =>
        item.id === selected.id ? { ...item, status: decision, reviewer: '林澈' } : item,
      ),
    )
    notify(`${selected.id} 已${decision === '已通过' ? '通过' : '拒绝'}，审计记录已追加`)
  }

  const revoke = async () => {
    if (!canEdit || !selected?.apiId || selected.status !== '已通过') return
    try {
      const updated = await revokeReview(selected.apiId, {
        reason,
        expected_version: selected.apiVersion ?? 1,
      })
      setItems((current) =>
        current.map((item) =>
          item.id === selected.id ? mapApiReview(updated) : item,
        ),
      )
      notify(`${selected.id} 已撤销，原修正保留为 superseded 历史记录`)
    } catch (error) {
      notify(error instanceof Error ? error.message : '撤销审核失败', 'warning')
    }
  }

  const previewImport = async () => {
    if (!importFiles.length) return
    setImportBusy(true)
    setImportError('')
    setImportPreview(null)
    try {
      const result =
        importType === 'matches'
          ? await importMatchesFile(importCompetitionId, importFiles[0], false)
          : importType === 'rounds'
            ? await importRoundsFile(importFiles[0], false)
            : await importR6tvZipBatch(
                importCompetitionId,
                importFiles,
                false,
                rightsAttested,
              )
      setImportPreview(result)
      notify(
        result.failure_count
          ? `预检完成：${result.success_count} 行通过，${result.failure_count} 行需修正`
          : `预检完成：${result.success_count} 行可提交`,
        result.failure_count ? 'warning' : 'default',
      )
    } catch (error) {
      setImportError(error instanceof Error ? error.message : '文件预检失败')
    } finally {
      setImportBusy(false)
    }
  }

  const commitImport = async () => {
    if (
      !importFiles.length ||
      !importPreview ||
      importPreview.failure_count ||
      (importType === 'r6tv' && !rightsAttested)
    ) {
      return
    }
    setImportBusy(true)
    setImportError('')
    try {
      const result =
        importType === 'matches'
          ? await importMatchesFile(importCompetitionId, importFiles[0], true)
          : importType === 'rounds'
            ? await importRoundsFile(importFiles[0], true)
            : await importR6tvZipBatch(
                importCompetitionId,
                importFiles,
                true,
                rightsAttested,
              )
      setImportPreview(result)
      notify(
        `导入任务 ${result.status}：${result.success_count} 行提交`,
        result.status === 'succeeded' ? 'default' : 'warning',
      )
    } catch (error) {
      setImportError(error instanceof Error ? error.message : '文件提交失败')
    } finally {
      setImportBusy(false)
    }
  }

  const pendingCount = items.filter((item) => item.status === '待审核').length
  const approvedCount = items.filter((item) => item.status === '已通过').length

  if (!selected) {
    return (
      <div className="page">
        <div className="page-head">
          <div>
            <div className="title-line">
              <h1>审核队列</h1>
              <Tag tone="positive">API 队列为空</Tag>
            </div>
            <p>当前真实数据库没有待处理字段差异。</p>
          </div>
        </div>
        <section className="panel">
          <EmptyState
            title="没有待审核记录"
            description="新的手工导入或字段覆盖会自动进入此队列。"
          />
        </section>
      </div>
    )
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="title-line">
            <h1>审核队列</h1>
            <Tag tone={pendingCount ? 'warning' : 'positive'}>
              {pendingCount} 项待审核{apiMode ? ' · API' : ''}
            </Tag>
          </div>
          <p>逐字段比较原值与建议值；自动数据不会覆盖已经确认的事实。</p>
        </div>
        <div className="page-actions">
          <button
            className="button button-secondary"
            type="button"
            disabled={!api.isAuthenticated || !canEdit}
            onClick={() => {
              setImportOpen(true)
              setImportFiles([])
              setImportPreview(null)
              setImportError('')
              setRightsAttested(false)
            }}
          >
            <FileInput size={15} /> 批量导入预览
          </button>
          <button
            className="button button-primary"
            type="button"
            onClick={() => setStatusFilter('待审核')}
          >
            <CheckCheck size={15} /> 仅看待审核
          </button>
        </div>
      </div>

      <div className="review-summary">
        <div>
          <span className="summary-icon orange"><ListFilter size={18} /></span>
          <div><strong>{pendingCount}</strong><span>待审核冲突</span></div>
        </div>
        <div>
          <span className="summary-icon teal"><ShieldCheck size={18} /></span>
          <div><strong>{approvedCount}</strong><span>已通过记录</span></div>
        </div>
        <div>
          <span className="summary-icon blue"><History size={18} /></span>
          <div><strong>100%</strong><span>修正可审计</span></div>
        </div>
        <div>
          <span className="summary-icon violet"><UserRoundCheck size={18} /></span>
          <div><strong>2 人</strong><span>当班审核人</span></div>
        </div>
      </div>

      <div className="review-layout">
        <section className="panel review-queue">
          <div className="queue-head">
            <div>
              <h2>字段级差异</h2>
              <span>staging → reviewed view</span>
            </div>
            <label className="search-box compact">
              <Search size={14} />
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="搜索编号"
                aria-label="搜索审核项"
              />
            </label>
          </div>
          <div className="queue-tabs">
            {(['全部', '待审核', '已通过', '已拒绝', '已撤销'] as const).map((status) => (
              <button
                key={status}
                className={statusFilter === status ? 'active' : ''}
                type="button"
                onClick={() => setStatusFilter(status)}
              >
                {status}{' '}
                <span>
                  {status === '全部'
                    ? items.length
                    : status === '待审核'
                      ? pendingCount
                      : status === '已通过'
                        ? approvedCount
                        : items.filter((item) => item.status === status).length}
                </span>
              </button>
            ))}
            <Filter size={14} />
          </div>
          <div className="review-list">
            {filtered.map((item) => (
              <button
                type="button"
                key={item.id}
                className={`review-item ${item.id === selected.id ? 'active' : ''}`}
                onClick={() => setSelectedId(item.id)}
              >
                <div className="review-item-top">
                  <span className="mono">{item.id}</span>
                  <ItemStatus status={item.status} />
                </div>
                <strong>{item.field}</strong>
                <span>{item.match}</span>
                <div className="review-item-foot">
                  <span><Database size={12} /> {item.source}</span>
                  <span><Clock3 size={12} /> 待处理</span>
                </div>
              </button>
            ))}
          </div>
          <div className="queue-footer">
            <span>显示 {filtered.length} / {items.length}</span>
            <ChevronRight size={14} />
          </div>
        </section>

        <section className="panel review-detail">
          <div className="review-detail-head">
            <div>
              <div className="detail-idline">
                <span className="mono">{selected.id}</span>
                <ItemStatus status={selected.status} />
              </div>
              <h2>确认字段修正</h2>
              <p>{selected.match} · {selected.field}</p>
            </div>
            <div
              className={`confidence-ring ${selected.confidenceKnown === false ? 'unknown' : ''}`}
              style={{ '--confidence': `${selected.confidence * 360}deg` } as React.CSSProperties}
            >
              <strong>
                {selected.confidenceKnown === false
                  ? '人工'
                  : `${Math.round(selected.confidence * 100)}%`}
              </strong>
              <span>{selected.confidenceKnown === false ? '未提供置信' : '匹配置信'}</span>
            </div>
          </div>

          <div className="diff-block">
            <div className="diff-head">
              <span><ArrowLeftRight size={14} /> 字段级比较</span>
              <Tag tone="neutral">{selected.source}</Tag>
            </div>
            <div className="diff-columns">
              <div className="diff-side original">
                <span>当前原始值</span>
                <strong>{selected.original}</strong>
                <small>
                  {apiMode
                    ? `source_snapshot · ${selected.sourceSnapshot?.slice(0, 8) ?? '—'}`
                    : 'source_revision · 2841'}
                </small>
              </div>
              <div className="diff-arrow">
                <ArrowLeftRight size={18} />
              </div>
              <div className="diff-side suggested">
                <span>建议值</span>
                <strong>{selected.suggested}</strong>
                <small>{apiMode ? 'analyst override · 待确认' : 'parser v3.8 · 待人工确认'}</small>
              </div>
            </div>
          </div>

          <div className="reason-panel">
            <div className="reason-head">
              <div>
                <span>差异原因</span>
                <p>{selected.reason}</p>
              </div>
              <Tag tone="warning">需人工判断</Tag>
            </div>
            <div className="reason-evidence">
              {apiMode ? (
                <>
                  <div>
                    <strong>请求人</strong>
                    <span>{selected.requestedBy ?? '—'}</span>
                  </div>
                  <div>
                    <strong>来源快照</strong>
                    <span>{selected.sourceSnapshot?.slice(0, 12) ?? '未绑定'}</span>
                  </div>
                  <div>
                    <strong>目标记录</strong>
                    <span>{selected.targetId?.slice(0, 12) ?? '—'}</span>
                  </div>
                </>
              ) : (
                <>
                  <div>
                    <strong>证据 01</strong>
                    <span>官方记分牌 revision 2843</span>
                  </div>
                  <div>
                    <strong>证据 02</strong>
                    <span>VOD 回合注释 · 04:18</span>
                  </div>
                  <div>
                    <strong>影响范围</strong>
                    <span>3 场比赛 · 1 个预测快照</span>
                  </div>
                </>
              )}
            </div>
          </div>

          <label className="field-block">
            <span>审核理由</span>
            <textarea
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              rows={3}
              disabled={!canEdit}
            />
          </label>

          <div className="review-audit">
            <KeyValue label="审核人" value={selected.reviewer ?? '未分配'} />
            <KeyValue label="原值保留" value="是" />
            <KeyValue label="可回滚" value="是" />
            <KeyValue label="并发版本" value={`v${selected.apiVersion ?? 7}`} mono />
          </div>

          <div className="decision-actions">
            {selected.status === '已通过' && (
              <button
                className="button button-danger-outline"
                type="button"
                disabled={!canEdit}
                onClick={() => void revoke()}
              >
                <X size={15} /> 撤销已通过修正
              </button>
            )}
            <button
              className="button button-secondary"
              type="button"
              disabled={!canEdit || selected.status !== '待审核'}
              onClick={() => void decide('已拒绝')}
            >
              <X size={15} /> 拒绝建议
            </button>
            <button
              className="button button-primary"
              type="button"
              disabled={!canEdit || selected.status !== '待审核'}
              onClick={() => void decide('已通过')}
            >
              <Check size={15} /> 接受并发布
            </button>
          </div>
        </section>

        <aside className="review-guide">
          <Callout tone="warning" title="冲突不是自动错误">
            当来源 revision、赛事名单或字段语义不一致时，保留两种候选，等待人工判断。
          </Callout>
          <div className="guide-card">
            <span>提交前检查</span>
            <ul>
              <li><Check size={13} /> 原值已保留</li>
              <li><Check size={13} /> 影响范围可计算</li>
              <li><Check size={13} /> 审核理由已填写</li>
              <li><Check size={13} /> 当前并发版本未变化</li>
            </ul>
          </div>
          <div className="guide-card">
            <span>队列约束</span>
            <p>一位分析师可提交，但进入正式训练前仍需双人复核。</p>
            <Tag tone="info">二次复核开启</Tag>
          </div>
        </aside>
      </div>
      <Modal
        open={importOpen}
        title="批量数据导入"
        description="先 dry-run 再加锁提交；R6TV ZIP 只读取分析师通过官方导出功能取得的文件。"
        onClose={() => setImportOpen(false)}
        footer={
          <>
            <button className="button button-secondary" type="button" onClick={() => setImportOpen(false)}>
              关闭
            </button>
            <button
              className="button button-secondary"
              type="button"
              disabled={!importFiles.length || importBusy}
              onClick={() => void previewImport()}
            >
              预检文件
            </button>
            <button
              className="button button-primary"
              type="button"
              disabled={
                importBusy ||
                !importPreview ||
                importPreview.failure_count > 0 ||
                !importPreview.success_count ||
                (importType === 'r6tv' && !rightsAttested)
              }
              onClick={() => void commitImport()}
            >
              提交导入
            </button>
          </>
        }
      >
        <div className="form-stack">
          <div className="form-grid">
            <label className="field-block">
              <span>导入类型</span>
              <select
                value={importType}
                onChange={(event) => {
                  setImportType(event.target.value as 'matches' | 'rounds' | 'r6tv')
                  setImportPreview(null)
                  setImportError('')
                }}
              >
                <option value="matches">比赛记录</option>
                <option value="rounds">回合记录</option>
                <option value="r6tv">R6TV CSV ZIP 批量包</option>
              </select>
            </label>
            {importType !== 'rounds' && (
              <label className="field-block">
                <span>赛事</span>
                <select
                  value={importCompetitionId}
                  onChange={(event) => setImportCompetitionId(event.target.value)}
                >
                  {competitions.map((competition) => (
                    <option key={competition.id} value={competition.id}>
                      {competition.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
          <label className="field-block">
            <span>{importType === 'r6tv' ? 'R6TV ZIP 文件（可多选）' : 'CSV / XLSX 文件'}</span>
            <input
              type="file"
              accept={importType === 'r6tv' ? '.zip,application/zip' : '.csv,.xlsx'}
              multiple={importType === 'r6tv'}
              onChange={(event) => {
                setImportFiles(Array.from(event.target.files ?? []))
                setImportPreview(null)
                setImportError('')
              }}
            />
            {importFiles.length > 0 && (
              <small>
                已选择 {importFiles.length} 个文件 ·{' '}
                {(importFiles.reduce((sum, file) => sum + file.size, 0) / 1024 / 1024).toFixed(2)} MB
              </small>
            )}
          </label>
          {importType === 'r6tv' && (
            <>
              <Callout tone="info" title="合规导入与自动清理">
                不在服务器访问 R6TV，也不保留 ZIP、CSV 或解压目录。文件仅在内存中处理，结束后立即释放。
              </Callout>
              <label className="field-block checkbox-field">
                <input
                  type="checkbox"
                  checked={rightsAttested}
                  onChange={(event) => setRightsAttested(event.target.checked)}
                />
                <span>
                  我确认这些 ZIP 由分析师通过 R6TV 官方导出功能取得，并允许用于本项目分析。
                </span>
              </label>
            </>
          )}
          <button
            className="icon-text"
            type="button"
            onClick={() => {
              setImportOpen(false)
              navigate('teams')
            }}
          >
            前往赛事队伍库导入名单
          </button>
          {importPreview && (
            <Callout
              tone={importPreview.failure_count ? 'warning' : 'positive'}
              title="预检结果"
            >
              {importPreview.success_count} {importType === 'r6tv' ? '个 ZIP' : '行'}可提交，
              {importPreview.failure_count} {importType === 'r6tv' ? '个 ZIP' : '行'}错误，
              {importPreview.ignored_count} 行已存在/忽略。
              {importType === 'r6tv' &&
                importPreview.cleanup?.raw_files_persisted === false &&
                ' 原始 ZIP/CSV 未持久化，上传句柄已关闭。'}
            </Callout>
          )}
          {importError && <Callout tone="danger" title="导入失败">{importError}</Callout>}
        </div>
      </Modal>
    </div>
  )
}

function ItemStatus({ status }: { status: ReviewItem['status'] }) {
  const tone =
    status === '已通过'
      ? 'positive'
      : status === '已拒绝' || status === '已撤销'
        ? 'danger'
        : 'warning'
  return (
    <Tag tone={tone}>
      <StatusDot tone={tone} /> {status}
    </Tag>
  )
}

function mapApiReview(row: ApiReview): ReviewItem {
  const statusMap: Record<string, ReviewItem['status']> = {
    needs_review: '待审核',
    verified: '已通过',
    rejected: '已拒绝',
    superseded: '已撤销',
  }
  return {
    id: `API-${row.id.slice(0, 8)}`,
    apiId: row.id,
    apiVersion: row.row_version,
    match: `${row.target_table} · ${row.target_id.slice(0, 8)}`,
    field: row.field_name,
    source: '真实 API',
    confidence: row.confidence ?? 0,
    confidenceKnown: row.confidence !== null,
    status: statusMap[row.status] ?? '待审核',
    original: formatApiValue(row.original_value),
    suggested: formatApiValue(row.proposed_value),
    reason: row.reason_text,
    reviewer: row.reviewed_by?.slice(0, 8),
    sourceSnapshot: row.source_snapshot_id,
    requestedBy: row.requested_by.slice(0, 8),
    targetId: row.target_id,
  }
}

function formatApiValue(value: unknown) {
  if (value === null || value === undefined) return '—'
  return typeof value === 'string' ? value : JSON.stringify(value)
}
