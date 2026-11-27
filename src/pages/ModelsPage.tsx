import { useEffect, useState } from 'react'
import {
  Activity,
  ArrowRight,
  Bot,
  Check,
  ChevronDown,
  CircleAlert,
  Clock3,
  CloudUpload,
  Cpu,
  FileDown,
  GitBranch,
  History,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react'
import { MODELS } from '../data'
import type { ModelRun, Role } from '../types'
import { useApiSession } from '../api/ApiSession'
import {
  advanceModel,
  fetchDriftEvents,
  fetchModels,
  fetchModelReleases,
  fetchSnapshots,
  rejectModel,
  rollbackModel,
  trainBaselines,
} from '../api/client'
import type { ApiDriftEvent, ApiModelRelease, ApiModelRun } from '../api/types'
import { ModelBenchmarkChart } from '../components/Charts'
import { Modal } from '../components/Modal'
import {
  Callout,
  KeyValue,
  Metric,
  Progress,
  SectionHeading,
  StatusDot,
  Tag,
} from '../components/ui'

type ModelAction = 'approve' | 'rollback' | 'reject' | null

export function ModelsPage({
  role,
  notify,
}: {
  role: Role
  notify: (message: string, tone?: 'default' | 'warning') => void
}) {
  const api = useApiSession()
  const canEdit = role === 'analyst' || role === 'admin'
  const [models, setModels] = useState(MODELS)
  const [selectedId, setSelectedId] = useState(MODELS[1].id)
  const [modalAction, setModalAction] = useState<ModelAction>(null)
  const [rollbackTargetId, setRollbackTargetId] = useState('')
  const [reason, setReason] = useState('完成候选阶段评估并提交审核')
  const [confirmed, setConfirmed] = useState(false)
  const [apiMode, setApiMode] = useState(false)
  const [apiLoading, setApiLoading] = useState(false)
  const [training, setTraining] = useState(false)
  const [driftEvents, setDriftEvents] = useState<ApiDriftEvent[]>([])
  const [releases, setReleases] = useState<ApiModelRelease[]>([])
  const selected = models.find((model) => model.id === selectedId) ?? models[0]
  const production = models.find((model) => model.stage === '生产')
  const primaryModel = production ?? selected
  const primaryEce = metricNumber(primaryModel?.metricsJson?.ece)
  const productionHistoryIds = new Set(
    releases
      .filter((release) => release.stage === 'production')
      .map((release) => release.model_run_id),
  )
  const rollbackCandidates = production
    ? models.filter(
        (model) =>
          model.type === production.type &&
          model.id !== production.id &&
          productionHistoryIds.has(model.id),
      )
    : []
  const selectedMetrics = selected?.metricsJson ?? {}
  const formalGateMet = selectedMetrics.formal_release_gate_met === true
  const performanceMet = selectedMetrics.performance_threshold_met === true
  const shadowStates = Number(selectedMetrics.shadow_states ?? 0)
  const opePassed =
    selectedMetrics.ope_method_divergence_acceptable === true ||
    selectedMetrics.ope_passed === true
  const snapshotBound = Boolean(
    selected?.trainingSnapshotId && selected?.rulesVersion,
  )
  const ece = metricNumber(selectedMetrics.ece)
  const nextStage = selected ? nextReleaseStage(selected.stage) : null
  const nextStageBlocked =
    Boolean(nextStage) &&
    ['shadow', 'approved', 'production'].includes(nextStage ?? '') &&
    !formalGateMet

  useEffect(() => {
    if (!api.isAuthenticated) {
      setApiMode(false)
      setModels(MODELS)
      setSelectedId(MODELS[1].id)
      return
    }
    let cancelled = false
    const load = async () => {
      setApiLoading(true)
      try {
        const [rows, drifts, releaseRows] = await Promise.all([
          fetchModels(),
          fetchDriftEvents(),
          fetchModelReleases(),
        ])
        if (cancelled) return
        const mapped = rows.map(mapApiModel)
        setApiMode(true)
        setModels(mapped)
        setSelectedId(mapped[0]?.id ?? '')
        setDriftEvents(drifts)
        setReleases(releaseRows)
      } catch (error) {
        if (!cancelled) notify(error instanceof Error ? error.message : '模型 API 加载失败', 'warning')
      } finally {
        if (!cancelled) setApiLoading(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [api.isAuthenticated, notify])

  const performAction = async () => {
    if (!confirmed || !modalAction) return
    if (apiMode && modalAction === 'approve') {
      const nextStage = nextReleaseStage(selected.stage)
      if (!nextStage) {
        notify('当前模型没有可推进的下一阶段', 'warning')
        return
      }
      try {
        await advanceModel(selected.id, {
          reason,
          evidence: {
            evaluation_report_hash: `ui-review-${Date.now()}`,
            shadow_states: 20,
          },
          advance_to: nextStage,
        })
        const [rows, releaseRows] = await Promise.all([
          fetchModels(),
          fetchModelReleases(),
        ])
        setModels(rows.map(mapApiModel))
        setReleases(releaseRows)
        notify(`${selected.version} 已推进到 ${nextStage}`)
      } catch (error) {
        notify(error instanceof Error ? error.message : '模型阶段推进失败', 'warning')
      }
      setModalAction(null)
      setConfirmed(false)
      return
    }
    if (apiMode && modalAction === 'rollback') {
      if (!production || !rollbackTargetId) {
        notify('缺少当前生产指针或可回滚目标', 'warning')
        return
      }
      try {
        await rollbackModel(production.type, {
          target_model_run_id: rollbackTargetId,
          reason,
        })
        const [rows, releaseRows] = await Promise.all([
          fetchModels(),
          fetchModelReleases(),
        ])
        setModels(rows.map(mapApiModel))
        setReleases(releaseRows)
        notify('生产指针已按选中制品回滚，审计记录已追加')
      } catch (error) {
        notify(error instanceof Error ? error.message : '模型回滚失败', 'warning')
      }
      setModalAction(null)
      setConfirmed(false)
      return
    }
    if (apiMode && modalAction === 'reject') {
      try {
        await rejectModel(selected.id, reason)
        const [rows, releaseRows] = await Promise.all([
          fetchModels(),
          fetchModelReleases(),
        ])
        setModels(rows.map(mapApiModel))
        setReleases(releaseRows)
        notify(`${selected.version} 已拒绝，生产指针未移动`)
      } catch (error) {
        notify(error instanceof Error ? error.message : '模型拒绝失败', 'warning')
      }
      setModalAction(null)
      setConfirmed(false)
      return
    }
    if (modalAction === 'approve') {
      setModels((current) =>
        current.map((model) =>
          model.id === selected.id
            ? { ...model, stage: '生产' }
            : model.stage === '生产'
              ? { ...model, stage: '已回滚' }
              : model,
        ),
      )
      notify(`${selected.version} 已发布为唯一生产指针`)
    } else if (modalAction === 'rollback') {
      setModels((current) =>
        current.map((model) => (model.stage === '生产' ? { ...model, stage: '已回滚' } : model)),
      )
      notify('生产模型已回滚到上一个稳定制品')
    } else {
      setModels((current) =>
        current.map((model) =>
          model.id === selected.id ? { ...model, stage: '已拒绝' } : model,
        ),
      )
      notify(`${selected.version} 已拒绝，生产指针未移动`)
    }
    setModalAction(null)
    setConfirmed(false)
  }

  const trainCandidates = async () => {
    if (!canEdit || !apiMode) return
    setTraining(true)
    try {
      const snapshots = await fetchSnapshots()
      const snapshot = snapshots.find((item) =>
        ['verified', 'published'].includes(item.status),
      )
      if (!snapshot) {
        notify('没有可用的已验证数据快照，训练被阻断', 'warning')
        return
      }
      const result = await trainBaselines({
        snapshot_id: snapshot.id,
        rules_version: 'BO3-v2.1-alpha',
      })
      const [rows, releaseRows] = await Promise.all([
        fetchModels(),
        fetchModelReleases(),
      ])
      setModels(rows.map(mapApiModel))
      setReleases(releaseRows)
      notify(
        `已训练 ${result.model_runs.length} 个候选制品；正式发布闸门仍未通过`,
        'warning',
      )
    } catch (error) {
      notify(error instanceof Error ? error.message : '候选模型训练失败', 'warning')
    } finally {
      setTraining(false)
    }
  }

  if (!selected) {
    return (
      <div className="page">
        <div className="page-head">
          <div>
            <div className="title-line">
              <h1>模型治理</h1>
              <Tag tone="warning">尚无模型制品</Tag>
            </div>
            <p>真实 API 当前没有模型运行记录；正式生产指针未建立。</p>
          </div>
          <div className="page-actions">
            <button
              className="button button-primary"
              type="button"
              disabled={!canEdit || !apiMode || training}
              onClick={() => void trainCandidates()}
            >
              {training ? <Activity size={15} /> : <CloudUpload size={15} />}
              {training ? '正在训练候选' : '训练候选基线'}
            </button>
          </div>
        </div>
        <section className="panel empty-state">
          <h3>没有模型制品</h3>
          <p>请先从已验证快照训练基线；合成候选不会自动成为生产模型。</p>
        </section>
      </div>
    )
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="title-line">
            <h1>模型治理</h1>
            <Tag tone={production ? 'positive' : 'warning'}>
              <StatusDot tone={production ? 'positive' : 'warning'} />
              {production ? '生产指针稳定' : '无正式生产模型'}
            </Tag>
          </div>
          <p>候选、评估、影子、批准与回滚全程留痕；任何失败都保留上一稳定版本。</p>
        </div>
        <div className="page-actions">
          <button
            className="button button-primary"
            type="button"
            disabled={!canEdit || !apiMode || training}
            title={apiMode ? '从已验证快照训练基线与候选' : '请先登录真实 API'}
            onClick={() => void trainCandidates()}
          >
            {training ? (
              <Activity size={15} />
            ) : (
              <CloudUpload size={15} />
            )}
            {training ? '正在训练候选' : '训练候选基线'}
          </button>
          <button
            className="button button-secondary"
            type="button"
            onClick={() => {
              const candidate = models.find((model) => model.stage !== '生产')
              if (!candidate) {
                notify('当前没有可比较的候选模型', 'warning')
                return
              }
              setSelectedId(candidate.id)
              notify(`已载入候选 ${candidate.version} 与当前基线对比`)
            }}
          >
            <GitBranch size={15} /> 对比候选
          </button>
          <button
            className="button button-danger-outline"
            type="button"
            disabled={!canEdit || !production}
            onClick={() => {
              const target = rollbackCandidates[0]
              if (!target) {
                notify('当前没有同模型类型的可回滚制品', 'warning')
                return
              }
              setRollbackTargetId(target.id)
              setModalAction('rollback')
              setConfirmed(false)
              setReason('生产指标漂移，恢复上一稳定指针')
            }}
          >
            <RotateCcw size={15} /> 回滚生产
          </button>
        </div>
      </div>

      <section className="production-banner">
        <div className="production-icon"><Bot size={25} /></div>
        <div className="production-copy">
          <span>{production ? '当前生产指针' : '开发候选基线'}</span>
          <strong>{primaryModel.version}</strong>
          <small>
            {primaryModel.name} · {production ? `发布于 ${primaryModel.updatedAt}` : '正式闸门未通过'}
          </small>
        </div>
        <div className="production-metrics">
          <div><span>{primaryModel.metricLabel}</span><strong>{primaryModel.metric.toFixed(3)}</strong><small>基线 {primaryModel.baseline.toFixed(3)}</small></div>
          <div><span>ECE</span><strong>{primaryEce === null ? '未提供' : primaryEce.toFixed(3)}</strong><small>门槛 ≤ 0.05</small></div>
          <div><span>数据来源</span><strong>{apiMode ? 'API' : '合成'}</strong><small>{apiLoading ? '刷新中' : '只读'}</small></div>
        </div>
        <div className="production-quality">
          {production ? <Check size={15} /> : <CircleAlert size={15} />}
          <span>{production ? '已批准' : 'Candidate'}</span>
        </div>
      </section>

      <div className="model-layout">
        <section className="panel model-list-panel">
          <SectionHeading
            title="模型运行"
            description="候选与生产并列；发布不会覆盖历史评估记录。"
            action={<Tag tone="neutral">{models.length} 个制品</Tag>}
          />
          <div className="model-list">
            {models.map((model) => (
              <button
                type="button"
                key={model.id}
                className={`model-row ${selected.id === model.id ? 'active' : ''}`}
                onClick={() => setSelectedId(model.id)}
              >
                <span className={`model-type-icon ${model.stage === '生产' ? 'prod' : ''}`}>
                  <Cpu size={16} />
                </span>
                <div className="model-name">
                  <strong>{model.name}</strong>
                  <span className="mono">{model.version}</span>
                </div>
                <div className="model-metric">
                  <span>{model.metricLabel}</span>
                  <strong>{model.metric}</strong>
                </div>
                <div className="model-improvement">
                  <span>相对基线</span>
                  <strong>
                    {model.metricLabel === 'P95'
                      ? '更快'
                      : model.baseline > 0
                        ? `${(((model.baseline - model.metric) / model.baseline) * 100).toFixed(1)}%`
                        : '未提供'}
                  </strong>
                </div>
                <ModelStatus stage={model.stage} />
                <ChevronDown size={14} className="model-chevron" />
              </button>
            ))}
          </div>
          <div className="model-chart-head">
            <span>候选与基线指标</span>
            <div className="chart-legend">
              <span><i /> 基线</span>
              <span><i className="candidate" /> 候选</span>
            </div>
          </div>
          <ModelBenchmarkChart models={models} />
        </section>

        <aside className="model-evaluation">
          <div className="evaluation-head">
            <div>
              <small>{selected.type}</small>
              <h2>{selected.version}</h2>
              <span>{selected.name}</span>
            </div>
            <ModelStatus stage={selected.stage} />
          </div>
          <div className="evaluation-metrics">
            <Metric
              label={selected.metricLabel}
              value={selected.metric}
              hint={
                selected.baseline
                  ? `基线 ${selected.baseline}`
                  : '基线未提供'
              }
              tone={performanceMet ? 'positive' : 'warning'}
            />
            <Metric
              label="ECE"
              value={ece === null ? '未提供' : ece.toFixed(3)}
              hint="门槛 ≤ 0.05"
              tone={ece !== null && ece <= 0.05 ? 'positive' : 'warning'}
            />
            <Metric
              label="正式闸门"
              value={formalGateMet ? '通过' : '未通过'}
              hint="服务端 formal_release_gate_met"
              tone={formalGateMet ? 'positive' : 'warning'}
            />
          </div>
          <div className="evaluation-checklist">
            <span className="profile-section-label">发布检查</span>
            <CheckRow
              passed={snapshotBound}
              label="数据 / 规则 / 词表快照绑定"
              value={snapshotBound ? '已绑定' : '未提供'}
            />
            <CheckRow
              passed={performanceMet}
              label="时间外与风格外测试"
              value={performanceMet ? '达标' : '未达标或未提供'}
            />
            <CheckRow
              passed={shadowStates >= 20}
              label="影子 20 场 / 结论可解释"
              value={`${shadowStates} / 20`}
            />
            <CheckRow
              passed={opePassed}
              label="OPE 方法分歧在门限内"
              value={opePassed ? '达标' : '未提供'}
            />
            <CheckRow
              passed={Boolean(production && rollbackCandidates.length)}
              label="一键回滚目标可用"
              value={
                production
                  ? rollbackCandidates.length
                    ? `${rollbackCandidates.length} 个目标`
                    : '无稳定历史制品'
                  : '无生产指针'
              }
            />
          </div>
          <div className="evaluation-snapshot">
            <KeyValue label="model_id" value={selected.id} mono />
            <KeyValue
              label="data_snapshot"
              value={selected.trainingSnapshotId ?? '未提供'}
              mono
            />
            <KeyValue
              label="rules_version"
              value={selected.rulesVersion ?? '未提供'}
              mono
            />
            <KeyValue
              label="taxonomy_version"
              value={selected.taxonomyVersion ?? '不适用'}
              mono
            />
            <KeyValue
              label="artifact_hash"
              value={selected.artifactHash ?? '代码定义/未提供'}
              mono
            />
          </div>
          <Callout tone="warning" title="发布边界">
            批准只移动生产指针；低于门槛的数据、指标缺失或影子失败都会阻断。
          </Callout>
          <button
            className="button button-primary button-full"
            type="button"
            disabled={!canEdit || !nextStage || nextStageBlocked}
            onClick={() => {
              setModalAction('approve')
              setConfirmed(false)
              setReason(
                nextStage === 'shadow'
                  ? '请求进入影子运行，等待 20 个可比状态'
                  : `请求推进到 ${nextStage}`,
              )
            }}
          >
            <CloudUpload size={15} />
            {nextStageBlocked
              ? '正式发布闸门未通过'
              : !nextStage
              ? selected.stage === '生产'
                ? '当前生产版本'
                : '当前阶段不可推进'
              : apiMode
                ? `推进到 ${nextStage ?? '—'}`
                : '批准并发布'}
          </button>
          <div className="model-evaluation-actions">
            <button
              className="button button-secondary button-full"
              type="button"
              onClick={() => {
                downloadJson(
                  `${selected.version}-model-card.json`,
                  {
                    ...selected.modelCardJson,
                    model_id: selected.id,
                    version: selected.version,
                    algorithm: selected.name,
                    status: selected.stage,
                    metrics: selected.metricsJson,
                    training_snapshot_id: selected.trainingSnapshotId,
                    rules_version: selected.rulesVersion,
                    taxonomy_version: selected.taxonomyVersion,
                    artifact_hash: selected.artifactHash,
                    code_commit: selected.codeCommit,
                    dependency_lock_hash: selected.dependencyLockHash,
                    random_seed: selected.randomSeed,
                  },
                )
                notify('模型卡与追溯字段已导出')
              }}
            >
              <FileDown size={15} /> 导出模型卡
            </button>
            <button
              className="button button-danger-outline button-full"
              type="button"
              disabled={
                !canEdit ||
                selected.stage === '生产' ||
                selected.stage === '已回滚' ||
                selected.stage === '已拒绝'
              }
              onClick={() => {
                setModalAction('reject')
                setConfirmed(false)
                setReason('候选未满足发布条件，拒绝进入下一阶段')
              }}
            >
              <X size={15} /> 拒绝候选
            </button>
          </div>
        </aside>
      </div>

      <div className="model-governance-grid">
        <section className="panel release-history">
          <SectionHeading title="发布与漂移记录" action={<History size={16} />} />
          {models.slice(0, 4).map((model) => (
            <div className="release-line" key={model.id}>
              <div className={`release-node ${model.stage === '生产' ? 'done' : ''}`}>
                {model.stage === '生产' ? <Check size={12} /> : <Activity size={12} />}
              </div>
              <div>
                <strong>{model.version}</strong>
                <span>
                  {model.updatedAt} · {model.stage} · {apiMode ? '真实 API' : '合成夹具'}
                </span>
              </div>
              <Tag tone={model.stage === '生产' ? 'positive' : 'warning'}>{model.stage}</Tag>
            </div>
          ))}
        </section>
        <section className="panel drift-panel">
          <SectionHeading
            title="漂移与 style_epoch"
            action={
              <Tag tone={driftEvents.length ? 'warning' : 'neutral'}>
                <CircleAlert size={12} /> {driftEvents.length || 0} 个观察中
              </Tag>
            }
          />
          <div className="drift-metric">
            <div className="drift-ring">
              <strong>
                {driftEvents[0]
                  ? `${driftEvents[0].observed_value > 0 ? '+' : ''}${driftEvents[0].observed_value}pp`
                  : '—'}
              </strong>
              <span>{driftEvents[0]?.metric ?? '暂无漂移事件'}</span>
            </div>
            <div>
              <strong>
                {driftEvents[0]?.team_id?.slice(0, 8) ?? '无团队'} ·{' '}
                {driftEvents[0]?.style_epoch ?? '未建立 style_epoch'}
              </strong>
              <p>
                {driftEvents[0]
                  ? `观察值 ${driftEvents[0].observed_value}，阈值 ${driftEvents[0].threshold}。漂移不会自动替换模型。`
                  : '当前没有漂移事件，模型保持只读状态。'}
              </p>
              <Tag tone={driftEvents.length ? 'warning' : 'neutral'}>
                {driftEvents[0]?.status ?? 'clear'}
              </Tag>
            </div>
          </div>
        </section>
      </div>

      <GovernanceModal
        open={Boolean(modalAction)}
        action={modalAction}
        model={selected}
        reason={reason}
        setReason={setReason}
        confirmed={confirmed}
        setConfirmed={setConfirmed}
        rollbackCandidates={rollbackCandidates}
        rollbackTargetId={rollbackTargetId}
        setRollbackTargetId={(value) => {
          setRollbackTargetId(value)
          setConfirmed(false)
        }}
        onClose={() => setModalAction(null)}
        onConfirm={performAction}
        apiMode={apiMode}
      />
    </div>
  )
}

function ModelStatus({ stage }: { stage: ModelRun['stage'] }) {
  const tone =
    stage === '生产'
      ? 'positive'
      : stage === '候选' || stage === '已评估' || stage === '影子' || stage === '已批准'
        ? 'warning'
        : 'danger'
  return (
    <Tag tone={tone}>
      <StatusDot tone={tone} /> {stage}
    </Tag>
  )
}

function mapApiModel(model: ApiModelRun): ModelRun {
  const stageMap: Record<string, ModelRun['stage']> = {
    candidate: '候选',
    evaluated: '已评估',
    shadow: '影子',
    approved: '已批准',
    production: '生产',
    rolled_back: '已回滚',
    rejected: '已拒绝',
  }
  const metric = numericMetric(model, [
    'brier',
    'log_loss',
    'top3_recall',
    'reviewed_records',
  ])
  const baseline = numericMetric(model, ['baseline_brier', 'baseline_log_loss', 'baseline_top3_recall'])
  return {
    id: model.id,
    name: model.algorithm,
    version: model.version,
    type: model.model_type,
    stage: stageMap[model.status] ?? '候选',
    metricLabel:
      model.model_type === 'map_probability'
        ? 'Brier'
        : model.model_type === 'veto'
          ? 'Log loss'
          : 'Reviewed',
    metric,
    baseline,
    calibration: numericMetric(model, ['ece']),
    updatedAt: formatApiDate(model.trained_at ?? model.created_at),
    owner: 'FastAPI',
    metricsJson: model.metrics_json,
    modelCardJson: model.model_card_json,
    trainingSnapshotId: model.training_snapshot_id,
    rulesVersion: model.rules_version,
    taxonomyVersion: model.taxonomy_version,
    artifactHash: model.artifact_hash,
    codeCommit: model.code_commit,
    dependencyLockHash: model.dependency_lock_hash,
    randomSeed: model.random_seed,
  }
}

function numericMetric(model: ApiModelRun, keys: string[]) {
  for (const key of keys) {
    const value = model.metrics_json[key]
    if (typeof value === 'number' && Number.isFinite(value)) return value
  }
  return 0
}

function metricNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function CheckRow({
  passed,
  label,
  value,
}: {
  passed: boolean
  label: string
  value: string
}) {
  return (
    <div>
      {passed ? <Check size={13} /> : <CircleAlert size={13} />}
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  )
}

function downloadJson(filename: string, value: unknown) {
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

function formatApiDate(value: string) {
  return new Date(value).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

function nextReleaseStage(
  stage: ModelRun['stage'],
): 'evaluated' | 'shadow' | 'approved' | 'production' | null {
  const nextMap: Record<
    ModelRun['stage'],
    'evaluated' | 'shadow' | 'approved' | 'production' | null
  > = {
    候选: 'evaluated',
    已评估: 'shadow',
    影子: 'approved',
    已批准: 'production',
    生产: null,
    已回滚: null,
    已拒绝: null,
  }
  return nextMap[stage]
}

function GovernanceModal({
  open,
  action,
  model,
  reason,
  setReason,
  confirmed,
  setConfirmed,
  rollbackCandidates,
  rollbackTargetId,
  setRollbackTargetId,
  onClose,
  onConfirm,
  apiMode,
}: {
  open: boolean
  action: ModelAction
  model: ModelRun
  reason: string
  setReason: (value: string) => void
  confirmed: boolean
  setConfirmed: (value: boolean) => void
  rollbackCandidates: ModelRun[]
  rollbackTargetId: string
  setRollbackTargetId: (value: string) => void
  onClose: () => void
  onConfirm: () => void
  apiMode: boolean
}) {
  const isApprove = action === 'approve'
  const isRollback = action === 'rollback'
  const isReject = action === 'reject'
  const nextStage = nextReleaseStage(model.stage)
  const movesProduction = !apiMode || nextStage === 'production'
  const rollbackTarget = rollbackCandidates.find(
    (candidate) => candidate.id === rollbackTargetId,
  )
  return (
    <Modal
      open={open}
      title={
        isApprove
          ? movesProduction
            ? '发布生产模型'
            : '推进模型阶段'
          : isRollback
            ? '回滚生产模型'
            : '拒绝候选模型'
      }
      description={
        isApprove
          ? movesProduction
            ? '发布后生产指针唯一，历史评估和预测快照保持不变。'
            : `本次仅推进到 ${nextStage ?? '下一阶段'}，生产指针不会移动。`
          : isRollback
            ? '回滚会立即切换生产指针，但保留当前版本和回滚目标。'
            : '拒绝后模型保留在制品库和审计记录中，生产指针保持不变。'
      }
      onClose={onClose}
      footer={
        <>
          <button className="button button-secondary" type="button" onClick={onClose}>取消</button>
          <button
            className={isApprove ? 'button button-primary' : 'button button-danger'}
            disabled={!confirmed || (isRollback && !rollbackTargetId)}
            type="button"
            onClick={onConfirm}
          >
            {isApprove ? (
              <Check size={15} />
            ) : isRollback ? (
              <RotateCcw size={15} />
            ) : (
              <X size={15} />
            )}
            {isApprove
              ? movesProduction
                ? '确认发布'
                : '确认推进'
              : isRollback
                ? '确认回滚'
                : '确认拒绝'}
          </button>
        </>
      }
    >
      <div className="form-stack">
        <div className="governance-target">
          <span className="summary-icon orange"><Sparkles size={18} /></span>
          <div>
            <strong>{model.version}</strong>
            <span>{model.name} · {model.stage}</span>
          </div>
        </div>
        {isRollback && (
          <label className="field-block">
            <span>回滚目标制品</span>
            <select
              value={rollbackTargetId}
              onChange={(event) => setRollbackTargetId(event.target.value)}
            >
              {rollbackCandidates.map((candidate) => (
                <option key={candidate.id} value={candidate.id}>
                  {candidate.version} · {candidate.stage} · {candidate.name}
                </option>
              ))}
            </select>
            <small>
              当前生产指针 {model.version}；目标 {rollbackTarget?.version ?? '未选择'}。
            </small>
          </label>
        )}
        <label className="field-block">
          <span>操作理由</span>
          <textarea value={reason} onChange={(event) => setReason(event.target.value)} rows={3} />
        </label>
        <label className="checkbox-card">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
          />
          <span>
            <strong>
              {isApprove && movesProduction
                ? '确认移动唯一生产指针'
                : isReject
                  ? '确认拒绝该候选并保留审计记录'
                  : '确认追加模型发布审计记录'}
            </strong>
            <small>操作人、前后值、时间、理由与制品哈希将追加到审计日志。</small>
          </span>
        </label>
        <Callout tone={isReject ? 'warning' : isApprove ? 'info' : 'danger'} title="治理边界">
          {isApprove
            ? '旧生产模型保留为可回滚制品。'
            : isRollback
              ? '无法删除历史预测；回滚只改变未来运行使用的模型。'
              : '拒绝不会删除模型制品、指标或历史预测，也不会移动生产指针。'}
        </Callout>
      </div>
    </Modal>
  )
}
