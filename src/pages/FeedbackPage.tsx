import { useEffect, useState } from 'react'
import {
  ArrowDownToLine,
  Check,
  ChevronRight,
  CircleAlert,
  FileCheck2,
  FileJson,
  LoaderCircle,
  Link2,
  LockKeyhole,
  MessageSquareText,
  Plus,
  RotateCcw,
  Target,
  X,
} from 'lucide-react'
import { FEEDBACK_ROWS } from '../data'
import type { FeedbackComparison, Role } from '../types'
import { useApiSession } from '../api/ApiSession'
import {
  createFeedback,
  exportCandidateFeedback,
  fetchFeedback,
  fetchFeedbackDiff,
  fetchPredictions,
  fetchTeams,
  reviewFeedback,
} from '../api/client'
import type { ApiFeedback, ApiPrediction, ApiTeam } from '../api/types'
import { FeedbackMiniChart } from '../components/Charts'
import { Modal } from '../components/Modal'
import { Callout, KeyValue, Metric, SectionHeading, StatusDot, Tag, TeamMark } from '../components/ui'

export function FeedbackPage({
  role,
  notify,
}: {
  role: Role
  notify: (message: string, tone?: 'default' | 'warning') => void
}) {
  const api = useApiSession()
  const canEdit = role === 'analyst' || role === 'admin'
  const [rows, setRows] = useState<FeedbackComparison[]>(FEEDBACK_ROWS)
  const [selectedId, setSelectedId] = useState(FEEDBACK_ROWS[0].id)
  const [apiMode, setApiMode] = useState(false)
  const [predictions, setPredictions] = useState<ApiPrediction[]>([])
  const [teams, setTeams] = useState<ApiTeam[]>([])
  const [newOpen, setNewOpen] = useState(false)
  const [creating, setCreating] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [formError, setFormError] = useState('')
  const [formSuccess, setFormSuccess] = useState('')
  const [formPredictionId, setFormPredictionId] = useState('')
  const [formCorrectionType, setFormCorrectionType] = useState<
    'fact' | 'label' | 'rule' | 'style' | 'reward'
  >('fact')
  const [formActual, setFormActual] = useState(
    '{"map_winner":"team_a","observed_tactic":"2F smoke split"}',
  )
  const [formOriginal, setFormOriginal] = useState(
    '{"map_winner":"team_a","observed_tactic":"2F smoke split"}',
  )
  const [formCorrected, setFormCorrected] = useState('')
  const [formReasonCode, setFormReasonCode] = useState('FACT-CONFIRMED')
  const [formReason, setFormReason] = useState(
    '赛后 VOD 与回合记录核验一致，提交事实反馈。',
  )
  const [formEvidence, setFormEvidence] = useState(
    '{"vod_timestamp":8324,"source":"analyst_manual_entry"}',
  )
  const [reviewNote, setReviewNote] = useState(
    '预测主路径成立。实际执行中 2F 转点时机提前 8 秒，需纳入教练意见，不改变事实标签。',
  )
  const [diffFields, setDiffFields] = useState<string[]>([])

  useEffect(() => {
    if (!api.isAuthenticated) {
      setApiMode(false)
      setRows(FEEDBACK_ROWS)
      setSelectedId(FEEDBACK_ROWS[0].id)
      setPredictions([])
      setTeams([])
      return
    }
    let cancelled = false
    const load = async () => {
      try {
        const [feedbackRows, predictionRows, teamRows] = await Promise.all([
          fetchFeedback(),
          fetchPredictions(),
          fetchTeams(),
        ])
        if (cancelled) return
        const mapped = feedbackRows.map((row) =>
          mapApiFeedback(row, predictionRows),
        )
        setApiMode(true)
        setRows(mapped)
        setPredictions(predictionRows)
        setTeams(teamRows)
        setFormPredictionId(predictionRows[0]?.prediction_id ?? '')
        setSelectedId(mapped[0]?.id ?? '')
      } catch (error) {
        if (!cancelled) notify(error instanceof Error ? error.message : '反馈 API 加载失败', 'warning')
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [api.isAuthenticated, notify])

  const selected = rows.find((row) => row.id === selectedId)
  const accepted = rows.filter((row) => row.status === '已接受').length
  const teamName = (teamId?: string) =>
    teams.find((team) => team.id === teamId)?.short_name ?? teamId?.slice(0, 8) ?? '—'
  const selectedTeamA = teamName(selected?.teamAId)
  const selectedTeamB = teamName(selected?.teamBId)
  const top3Covered = rows.filter((row) => {
    const prediction = predictions.find(
      (item) => item.prediction_id === row.predictionId,
    )
    return prediction ? predictionTopActions(prediction).length >= 1 : row.matched
  }).length

  useEffect(() => {
    if (!apiMode || !selected?.predictionId) {
      setDiffFields([])
      return
    }
    let cancelled = false
    void fetchFeedbackDiff(selected.predictionId)
      .then((result) => {
        if (!cancelled) {
          setDiffFields(
            [...new Set(result.differences.flatMap((item) => item.changed_fields))],
          )
        }
      })
      .catch(() => {
        if (!cancelled) setDiffFields([])
      })
    return () => {
      cancelled = true
    }
  }, [apiMode, selected?.predictionId])

  const decide = async (status: '已接受' | '已拒绝') => {
    if (!canEdit || !selected) return
    if (apiMode) {
      try {
        const updated = await reviewFeedback(selected.apiFeedbackId!, {
          decision: status === '已接受' ? 'accepted' : 'rejected',
          note: reviewNote,
        })
        const mapped = mapApiFeedback(updated, predictions)
        setRows((current) =>
          current.map((row) =>
            row.id === selected.id ? mapped : row,
          ),
        )
        notify(`${updated.id.slice(0, 8)} 已写入真实反馈审核`)
      } catch (error) {
        notify(error instanceof Error ? error.message : '反馈审核失败', 'warning')
      }
      return
    }
    setRows((current) =>
      current.map((row) => (row.id === selected.id ? { ...row, status } : row)),
    )
    notify(`${selected.id} 已${status === '已接受' ? '接受并写入候选训练集' : '拒绝'}`)
  }

  const submitAfterMatchFeedback = async () => {
    setFormError('')
    setFormSuccess('')
    if (!formPredictionId) {
      setFormError('请选择要关联的不可变预测快照')
      return
    }
    setCreating(true)
    try {
      const actualValue = parseJsonValue(formActual, 'actual_sequence')
      if (
        actualValue === null ||
        typeof actualValue !== 'object' ||
        (!Array.isArray(actualValue) &&
          Object.keys(actualValue as Record<string, unknown>).length === 0)
      ) {
        throw new Error('actual_sequence 必须是非空 JSON 对象或数组')
      }
      const actualSequence = actualValue as
        | Record<string, unknown>
        | Array<Record<string, unknown>>
      const originalValue = parseJsonValue(formOriginal, 'original_value')
      const correctedValue = formCorrected.trim()
        ? parseJsonValue(formCorrected, 'corrected_value')
        : null
      const evidence = parseJsonValue(formEvidence, 'evidence')
      if (
        Array.isArray(evidence) ||
        evidence === null ||
        typeof evidence !== 'object'
      ) {
        throw new Error('evidence 必须是 JSON 对象')
      }
      const created = await createFeedback({
        prediction_id: formPredictionId,
        actual_sequence: actualSequence,
        correction_type: formCorrectionType,
        original_value: originalValue,
        corrected_value: correctedValue,
        reason_code: formReasonCode.trim(),
        reason_text: formReason.trim(),
        evidence,
      })
      const mapped = mapApiFeedback(created, predictions)
      setRows((current) => [mapped, ...current])
      setSelectedId(mapped.id)
      setNewOpen(false)
      setFormSuccess(`反馈 ${mapped.id} 已提交，等待分析师审核`)
      notify(`真实赛后反馈已提交：${mapped.id}`, 'default')
    } catch (error) {
      setFormError(error instanceof Error ? error.message : '赛后反馈提交失败')
    } finally {
      setCreating(false)
    }
  }

  const exportCandidates = async () => {
    if (!apiMode) {
      notify('候选训练集导出仅在真实 API 会话中开放', 'warning')
      return
    }
    setExporting(true)
    try {
      const payload = await exportCandidateFeedback()
      downloadJsonFile(
        `feedback-candidates-${new Date().toISOString().slice(0, 10)}.json`,
        payload,
      )
      notify(
        `候选反馈已导出：${payload.accepted_count} 条；training_allowed=${String(payload.training_allowed)}`,
        payload.training_allowed ? 'default' : 'warning',
      )
    } catch (error) {
      notify(error instanceof Error ? error.message : '候选反馈导出失败', 'warning')
    } finally {
      setExporting(false)
    }
  }

  if (!selected) {
    return (
      <div className="page">
        <div className="page-head">
          <div>
            <div className="title-line">
              <h1>赛后闭环</h1>
              <Tag tone="info">API 数据</Tag>
            </div>
            <p>当前没有已关联预测的赛后反馈。</p>
          </div>
          <div className="page-actions">
            <button
              className="button button-primary"
              type="button"
              disabled={!canEdit || !apiMode || predictions.length === 0}
              onClick={() => {
                setFormError('')
                setFormSuccess('')
                setNewOpen(true)
              }}
            >
              <Plus size={15} /> 新增赛后反馈
            </button>
          </div>
        </div>
        <section className="panel empty-state">
          <h3>没有待审核反馈</h3>
          <p>赛后录入会关联不可变 prediction snapshot，并进入审核队列。</p>
        </section>
        <FeedbackCreateModal
          open={newOpen}
          onClose={() => setNewOpen(false)}
          predictions={predictions}
          predictionId={formPredictionId}
          setPredictionId={setFormPredictionId}
          correctionType={formCorrectionType}
          setCorrectionType={setFormCorrectionType}
          actual={formActual}
          setActual={setFormActual}
          original={formOriginal}
          setOriginal={setFormOriginal}
          corrected={formCorrected}
          setCorrected={setFormCorrected}
          reasonCode={formReasonCode}
          setReasonCode={setFormReasonCode}
          reason={formReason}
          setReason={setFormReason}
          evidence={formEvidence}
          setEvidence={setFormEvidence}
          error={formError}
          success={formSuccess}
          creating={creating}
          onSubmit={() => void submitAfterMatchFeedback()}
        />
      </div>
    )
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="title-line">
            <h1>赛后闭环</h1>
            <Tag tone={apiMode ? 'info' : 'warning'}>
              {apiMode ? 'FastAPI 数据' : '离线合成视图'}
            </Tag>
            <Tag tone="info">不可改写预测对照</Tag>
          </div>
          <p>将赛前快照与赛场事实关联，分别审核事实、标签、奖励与教练意见。</p>
        </div>
        <div className="page-actions">
          <button
            className="button button-secondary"
            type="button"
            disabled={!canEdit || !apiMode || predictions.length === 0}
            onClick={() => {
              setFormError('')
              setFormSuccess('')
              setNewOpen(true)
            }}
          >
            <Plus size={15} /> 新增赛后反馈
          </button>
          <button className="button button-secondary" type="button" onClick={() => window.print()}>
            <ArrowDownToLine size={15} /> 导出对照
          </button>
          <button
            className="button button-primary"
            type="button"
            disabled={!canEdit || !apiMode || accepted === 0 || exporting}
            title={
              !apiMode
                ? '仅在真实 API 会话中导出已审核候选反馈'
                : accepted === 0
                  ? '至少接受一条反馈后才能导出'
                  : '仅导出 accepted 反馈；正式训练闸门单独控制'
            }
            onClick={() => void exportCandidates()}
          >
            {exporting ? (
              <LoaderCircle size={15} className="spin" />
            ) : (
              <FileJson size={15} />
            )}
            {exporting ? '正在导出' : '导出候选训练集'}
          </button>
        </div>
      </div>

      <div className="feedback-summary">
        <div className="panel feedback-match">
          <div className="match-line">
            <TeamMark
              initials={selectedTeamA.slice(0, 2).toUpperCase()}
              accent="#f4d14c"
              accentSoft="#312b15"
              size="sm"
            />
            <strong>{selectedTeamA}</strong>
            <span>{selected.map}</span>
            <strong>{selectedTeamB}</strong>
            <TeamMark
              initials={selectedTeamB.slice(0, 2).toUpperCase()}
              accent="#ff665d"
              accentSoft="#381b1d"
              size="sm"
            />
          </div>
          <span className="feedback-date">
            prediction {selected.predictionId?.slice(0, 8) ?? '—'} ·{' '}
            {selected.reasonCode ?? 'API'} · {selected.correctionType ?? 'feedback'}
          </span>
        </div>
        <div className="panel feedback-kpi">
          <Metric
            label="Top-1 匹配"
            value={`${rows.filter((row) => row.matched).length} / ${rows.length}`}
            hint={`${rows.length ? ((rows.filter((row) => row.matched).length / rows.length) * 100).toFixed(1) : 0}%`}
            tone="positive"
          />
        </div>
        <div className="panel feedback-kpi">
          <Metric
            label="Top-3 覆盖"
            value={`${top3Covered} / ${rows.length}`}
            hint="具备候选动作证据的反馈"
            tone={top3Covered === rows.length ? 'positive' : 'warning'}
          />
        </div>
        <div className="panel feedback-kpi">
          <Metric
            label="平均概率误差"
            value={apiMode ? '未计算' : '8.4'}
            suffix={apiMode ? undefined : 'pp'}
            hint={apiMode ? '需正式评估报告' : '离线合成视图'}
            tone={apiMode ? 'neutral' : 'warning'}
          />
        </div>
        <div className="panel feedback-kpi">
          <Metric label="已接受反馈" value={`${accepted} / ${rows.length}`} hint="审核后进入候选集" />
        </div>
      </div>

      <div className="feedback-layout">
        <section className="panel feedback-table-panel">
          <SectionHeading
            title="预测与实际"
            description="预测快照与事实分开保存，不接受页面回写。"
            action={<Tag tone="positive"><StatusDot tone="positive" /> snapshot linked</Tag>}
          />
          <div className="table-wrap">
            <table className="data-table feedback-table">
              <thead>
                <tr>
                  <th>地图 / 编号</th>
                  <th>预测 Top-1</th>
                  <th>实际战术</th>
                  <th>匹配</th>
                  <th>反馈状态</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr
                    key={row.id}
                    className={selected.id === row.id ? 'selected' : ''}
                    onClick={() => setSelectedId(row.id)}
                  >
                    <td>
                      <strong>{row.map}</strong>
                      <span className="mono table-subline">{row.id}</span>
                    </td>
                    <td>
                      <strong>{row.predictedTop}</strong>
                      <span className="table-subline">{Math.round(row.predictedProbability * 100)}% Top-1</span>
                    </td>
                    <td>{row.actual}</td>
                    <td>
                      <Tag tone={row.matched ? 'positive' : 'warning'}>
                        {row.matched ? <Check size={12} /> : <CircleAlert size={12} />}
                        {row.matched ? '匹配' : '偏差'}
                      </Tag>
                    </td>
                    <td><FeedbackStatus status={row.status} /></td>
                    <td><ChevronRight size={15} className="muted-icon" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Callout tone="info" title="学习出口">
            即使 Top-1 匹配，也需要确认实际动作、标签版本与奖励理由；单场结果不会自动上线。
          </Callout>
        </section>

        <aside className="panel feedback-review">
          <div className="feedback-review-head">
            <div>
              <span className="mono">{selected.id}</span>
              <h2>{selected.map} · 反馈审核</h2>
            </div>
            <FeedbackStatus status={selected.status} />
          </div>
          <div className="prediction-actual">
            <div>
              <span><Target size={14} /> 赛前预测</span>
              <strong>{selected.predictedTop}</strong>
              <small>
                Top-1 · {Math.round(selected.predictedProbability * 100)}% ·{' '}
                {selected.predictedInterval ?? '区间未提供'}
              </small>
            </div>
            <div>
              <span><FileCheck2 size={14} /> 实际动作</span>
              <strong>{selected.actual}</strong>
              <small>
                {selected.evidenceText ?? '证据未提供'} ·{' '}
                {selected.reviewedBy
                  ? `审核人 ${selected.reviewedBy.slice(0, 8)}`
                  : '待分析师审核'}
              </small>
            </div>
          </div>
          {apiMode ? (
            <div className="feedback-api-chart">
              <KeyValue
                label="预测概率"
                value={`${Math.round(selected.predictedProbability * 100)}%`}
              />
              <KeyValue
                label="区间"
                value={selected.predictedInterval ?? 'API 未提供'}
              />
              <KeyValue
                label="纠错类型"
                value={correctionTypeLabel(selected.correctionType)}
              />
              <KeyValue
                label="证据"
                value={selected.evidenceText ?? '未提供'}
              />
            </div>
          ) : (
            <FeedbackMiniChart />
          )}
          <div className="feedback-classification">
            <span className="profile-section-label">反馈分类</span>
            <div>
              <Tag tone="info">
                <MessageSquareText size={12} />{' '}
                {correctionTypeLabel(selected.correctionType)}
              </Tag>
              <Tag tone="neutral">
                <RotateCcw size={12} /> 原值只追加不覆盖
              </Tag>
            </div>
          </div>
          {apiMode && (
            <div className="feedback-corrected-value">
              <span>原值</span>
              <strong>{selected.originalValue ?? '未提供'}</strong>
              <span>纠错值</span>
              <strong>{selected.correctedValue}</strong>
              <small>{selected.reasonText ?? '未提供原因说明'}</small>
              <small>
                差异字段：{diffFields.length ? diffFields.join(' / ') : 'API 未返回字段差异'}
              </small>
            </div>
          )}
          <label className="field-block">
            <span>审核说明</span>
          <textarea
            rows={3}
            value={reviewNote}
            onChange={(event) => setReviewNote(event.target.value)}
            disabled={!canEdit}
          />
          </label>
          <div className="feedback-actions">
            <button
              className="button button-secondary"
              type="button"
              disabled={!canEdit || selected.status !== '待审核'}
              onClick={() => void decide('已拒绝')}
            >
              <X size={15} /> 拒绝反馈
            </button>
            <button
              className="button button-primary"
              type="button"
              disabled={!canEdit || selected.status !== '待审核'}
              onClick={() => void decide('已接受')}
            >
              <Check size={15} /> 接受并复核
            </button>
          </div>
          <div className="immutable-strip">
            <LockKeyhole size={14} />
            <span>feedback_id {selected.id} · prediction snapshot 只追加，不更新</span>
          </div>
        </aside>
      </div>

      <section className="panel feedback-envelope">
        <SectionHeading title="快照关联记录" action={<Link2 size={16} />} />
        <div className="envelope-grid">
          <KeyValue label="feedback_id" value={selected.id} mono />
          <KeyValue
            label="data_snapshot"
            value={selected.dataSnapshotId ?? 'DS-2026-11-22-A7'}
            mono
          />
          <KeyValue
            label="rules_version"
            value={selected.rulesVersion ?? 'BO3-v2.1-alpha'}
            mono
          />
          <KeyValue
            label="model_id"
            value={selected.modelId?.slice(0, 12) ?? 'tactic-retrieval-v1.3.2'}
            mono
          />
          <KeyValue label="review_status" value={selected.status} />
          <KeyValue
            label="training_export"
            value={
              apiMode
                ? `accepted ${accepted} · formal gate blocked`
                : 'blocked · 2 项待审核'
            }
          />
        </div>
      </section>
      <FeedbackCreateModal
        open={newOpen}
        onClose={() => setNewOpen(false)}
        predictions={predictions}
        predictionId={formPredictionId}
        setPredictionId={setFormPredictionId}
        correctionType={formCorrectionType}
        setCorrectionType={setFormCorrectionType}
        actual={formActual}
        setActual={setFormActual}
        original={formOriginal}
        setOriginal={setFormOriginal}
        corrected={formCorrected}
        setCorrected={setFormCorrected}
        reasonCode={formReasonCode}
        setReasonCode={setFormReasonCode}
        reason={formReason}
        setReason={setFormReason}
        evidence={formEvidence}
        setEvidence={setFormEvidence}
        error={formError}
        success={formSuccess}
        creating={creating}
        onSubmit={() => void submitAfterMatchFeedback()}
      />
    </div>
  )
}

function FeedbackStatus({ status }: { status: FeedbackComparison['status'] }) {
  const tone = status === '已接受' ? 'positive' : status === '已拒绝' ? 'danger' : 'warning'
  return (
    <Tag tone={tone}>
      <StatusDot tone={tone} /> {status}
    </Tag>
  )
}

function FeedbackCreateModal({
  open,
  onClose,
  predictions,
  predictionId,
  setPredictionId,
  correctionType,
  setCorrectionType,
  actual,
  setActual,
  original,
  setOriginal,
  corrected,
  setCorrected,
  reasonCode,
  setReasonCode,
  reason,
  setReason,
  evidence,
  setEvidence,
  error,
  success,
  creating,
  onSubmit,
}: {
  open: boolean
  onClose: () => void
  predictions: ApiPrediction[]
  predictionId: string
  setPredictionId: (value: string) => void
  correctionType: 'fact' | 'label' | 'rule' | 'style' | 'reward'
  setCorrectionType: (
    value: 'fact' | 'label' | 'rule' | 'style' | 'reward',
  ) => void
  actual: string
  setActual: (value: string) => void
  original: string
  setOriginal: (value: string) => void
  corrected: string
  setCorrected: (value: string) => void
  reasonCode: string
  setReasonCode: (value: string) => void
  reason: string
  setReason: (value: string) => void
  evidence: string
  setEvidence: (value: string) => void
  error: string
  success: string
  creating: boolean
  onSubmit: () => void
}) {
  return (
    <Modal
      open={open}
      title="录入赛后反馈"
      description="反馈只关联已冻结的 prediction_id；事实、标签、规则、风格和奖励分别进入审核。"
      onClose={onClose}
      size="lg"
      footer={
        <>
          <button className="button button-secondary" type="button" onClick={onClose}>
            取消
          </button>
          <button
            className="button button-primary"
            type="button"
            disabled={
              creating ||
              !predictionId ||
              !reasonCode.trim() ||
              reason.trim().length < 2 ||
              !actual.trim() ||
              !original.trim()
            }
            onClick={onSubmit}
          >
            {creating ? (
              <LoaderCircle size={15} className="spin" />
            ) : (
              <Plus size={15} />
            )}
            {creating ? '正在提交' : '提交待审核反馈'}
          </button>
        </>
      }
    >
      <div className="form-stack">
        <label className="field-block">
          <span>不可变预测快照</span>
          <select
            value={predictionId}
            onChange={(event) => setPredictionId(event.target.value)}
          >
            {predictions.map((prediction) => (
              <option key={prediction.prediction_id} value={prediction.prediction_id}>
                {prediction.prediction_type} · {prediction.prediction_id.slice(0, 8)} ·{' '}
                {prediction.status}
              </option>
            ))}
          </select>
        </label>
        <div className="form-grid">
          <label className="field-block">
            <span>纠错类型</span>
            <select
              value={correctionType}
              onChange={(event) =>
                setCorrectionType(
                  event.target.value as
                    | 'fact'
                    | 'label'
                    | 'rule'
                    | 'style'
                    | 'reward',
                )
              }
            >
              <option value="fact">事实补录</option>
              <option value="label">标签修正</option>
              <option value="rule">规则修正</option>
              <option value="style">风格变化</option>
              <option value="reward">奖励意见</option>
            </select>
          </label>
          <label className="field-block">
            <span>原因代码</span>
            <input
              value={reasonCode}
              onChange={(event) => setReasonCode(event.target.value)}
              placeholder="FACT-CONFIRMED"
            />
          </label>
        </div>
        <label className="field-block">
          <span>实际动作序列（JSON 对象或数组）</span>
          <textarea
            rows={3}
            value={actual}
            onChange={(event) => setActual(event.target.value)}
          />
        </label>
        <label className="field-block">
          <span>原始值（JSON，审核前的事实/标签值）</span>
          <textarea
            rows={2}
            value={original}
            onChange={(event) => setOriginal(event.target.value)}
          />
        </label>
        <label className="field-block">
          <span>纠错值（可选 JSON，原值不会被覆盖）</span>
          <textarea
            rows={2}
            value={corrected}
            onChange={(event) => setCorrected(event.target.value)}
            placeholder='{"tactic_type":"smoke_split"}'
          />
        </label>
        <label className="field-block">
          <span>原因说明</span>
          <textarea
            rows={2}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
        </label>
        <label className="field-block">
          <span>证据 JSON（来源、VOD 时间戳或哈希）</span>
          <textarea
            rows={2}
            value={evidence}
            onChange={(event) => setEvidence(event.target.value)}
          />
        </label>
        {error && <Callout tone="danger" title="提交失败">{error}</Callout>}
        {success && <Callout tone="positive" title="提交成功">{success}</Callout>}
        <Callout tone="warning" title="训练边界">
          未审核反馈不会进入候选导出；即使 accepted，正式训练仍受数据和发布闸门控制。
        </Callout>
      </div>
    </Modal>
  )
}

function mapApiFeedback(row: ApiFeedback, predictions: ApiPrediction[]): FeedbackComparison {
  const prediction = predictions.find((item) => item.prediction_id === row.prediction_id)
  const probabilities = prediction?.probabilities ?? {}
  const topActions = Array.isArray(probabilities.top_actions)
    ? (probabilities.top_actions as Array<Record<string, unknown>>)
    : []
  const topAction = topActions[0]
  const numericProbabilities = Object.entries(probabilities)
    .filter((entry): entry is [string, number] => typeof entry[1] === 'number')
    .sort((left, right) => right[1] - left[1])
  const leadingProbability = numericProbabilities[0]
  const predictedTop =
    prediction?.prediction_type === 'map_probability'
      ? `${String(probabilities.target ?? 'round_win')} · ${String(probabilities.side ?? 'side')}`
      : typeof topAction?.label === 'string'
        ? topAction.label
        : typeof topAction?.action_id === 'string'
          ? topAction.action_id
          : leadingProbability?.[0] ?? prediction?.prediction_type ?? '预测快照'
  const predictedProbability =
    typeof topAction?.ev === 'number'
      ? topAction.ev
      : leadingProbability?.[1] ?? 0
  const intervalValue =
    leadingProbability && Array.isArray(prediction?.intervals[leadingProbability[0]])
      ? (prediction.intervals[leadingProbability[0]] as number[])
      : []
  const actual = formatFeedbackValue(row.actual_sequence_json)
  const corrected = formatFeedbackValue(row.corrected_value_json)
  const actualSearchText = `${actual} ${corrected}`.toLocaleLowerCase()
  const statusMap: Record<string, FeedbackComparison['status']> = {
    submitted: '待审核',
    accepted: '已接受',
    rejected: '已拒绝',
  }
  return {
    id: row.id,
    apiFeedbackId: row.id,
    map:
      typeof probabilities.map_id === 'string'
        ? probabilities.map_id
        : typeof prediction?.evidence.map_id === 'string'
          ? prediction.evidence.map_id
        : prediction?.prediction_type ?? 'API',
    predictedTop,
    predictedProbability,
    actual,
    originalValue: formatFeedbackValue(row.original_value_json),
    correctedValue: row.corrected_value_json === null ? undefined : corrected,
    matched:
      predictedTop !== '预测快照' &&
      actualSearchText.includes(predictedTop.toLocaleLowerCase()),
    status: statusMap[row.review_status] ?? '待审核',
    predictedInterval:
      intervalValue.length === 2
        ? `区间 ${Math.round(intervalValue[0] * 100)}–${Math.round(intervalValue[1] * 100)}%`
        : undefined,
    predictionId: row.prediction_id,
    teamAId: row.team_a_id,
    teamBId: row.team_b_id,
    actingTeamId: row.acting_team_id,
    correctionType: row.correction_type,
    reasonCode: row.reason_code,
    reasonText: row.reason_text,
    evidenceText: formatFeedbackValue(row.evidence_json),
    dataSnapshotId: prediction?.data_snapshot_id,
    rulesVersion: prediction?.rules_version,
    modelId: prediction?.model_id,
    reviewedBy: row.reviewed_by,
  }
}

function formatFeedbackValue(value: unknown) {
  if (value === null || value === undefined) return '未提供'
  if (typeof value === 'string') return value
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function predictionTopActions(prediction: ApiPrediction) {
  if (Array.isArray(prediction.probabilities.top_actions)) {
    return prediction.probabilities.top_actions as Array<Record<string, unknown>>
  }
  return Object.entries(prediction.probabilities)
    .filter((entry): entry is [string, number] => typeof entry[1] === 'number')
    .sort((left, right) => right[1] - left[1])
    .slice(0, 3)
    .map(([label, probability]) => ({ label, probability }))
}

function correctionTypeLabel(value?: string) {
  const labels: Record<string, string> = {
    fact: '事实补录',
    label: '标签修正',
    rule: '规则修正',
    style: '风格变化',
    reward: '奖励意见',
  }
  return labels[value ?? ''] ?? '待分类反馈'
}

function parseJsonValue(value: string, field: string): unknown {
  try {
    return JSON.parse(value)
  } catch {
    throw new Error(`${field} 必须是有效 JSON`)
  }
}

function downloadJsonFile(filename: string, value: unknown) {
  const blob = new Blob([JSON.stringify(value, null, 2)], {
    type: 'application/json;charset=utf-8',
  })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  URL.revokeObjectURL(url)
}
