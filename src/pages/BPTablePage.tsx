import { useEffect, useMemo, useState } from 'react'
import {
  ArrowRight,
  Check,
  ChevronRight,
  CircleAlert,
  FileDown,
  GripVertical,
  LockKeyhole,
  RotateCcw,
  ShieldAlert,
  Signature,
  Sparkles,
  Swords,
  TriangleAlert,
} from 'lucide-react'
import { MAP_STATS, TEAMS } from '../data'
import type { Role } from '../types'
import { useApiSession } from '../api/ApiSession'
import {
  createMapPrediction,
  createSeriesDecision,
  fetchMapPools,
  fetchPredictions,
  signDecision,
} from '../api/client'
import type {
  ApiCompetition,
  ApiMatch,
  ApiMapPool,
  ApiSnapshot,
  ApiTeam,
  ApiPrediction,
} from '../api/types'
import { SeriesProjectionChart } from '../components/Charts'
import { Modal } from '../components/Modal'
import {
  Callout,
  KeyValue,
  Metric,
  SectionHeading,
  StatusDot,
  Tag,
  TeamMark,
} from '../components/ui'

interface Step {
  actor: string
  action: 'BAN' | 'PICK' | 'SIDE' | 'AUTO'
}

type BestOf = 1 | 3 | 5

function banSteps(count: number): Step[] {
  return Array.from({ length: count }, (_, index) => ({
    actor: index % 2 === 0 ? 'A' : 'B',
    action: 'BAN' as const,
  }))
}

function pickAndSideSteps(pickCount: number): Step[] {
  return Array.from({ length: pickCount }, (_, index) => {
    const picker = index % 2 === 0 ? 'A' : 'B'
    return [
      { actor: picker, action: 'PICK' as const },
      { actor: picker === 'A' ? 'B' : 'A', action: 'SIDE' as const },
    ]
  }).flat()
}

function stepsForRules(mapCount: number, bestOf: BestOf): Step[] {
  const nineMap = mapCount === 9
  if (bestOf === 1) {
    return [...banSteps(nineMap ? 8 : 6), { actor: '决胜图', action: 'AUTO' }]
  }
  if (bestOf === 3) {
    return [
      ...banSteps(nineMap ? 4 : 2),
      ...pickAndSideSteps(2),
      ...banSteps(2),
      { actor: '决胜图', action: 'AUTO' },
    ]
  }
  return [
    ...pickAndSideSteps(4),
    ...banSteps(nineMap ? 4 : 2),
    { actor: '决胜图', action: 'AUTO' },
  ]
}

const DEFAULT_NINE_MAP_IDS = [
  'chalet',
  'nighthaven-labs',
  'lair',
  'clubhouse',
  'bank',
  'border',
  'fortress',
  'kafe-dostoyevsky',
  'villa',
]

export function BPTablePage({
  role,
  notify,
}: {
  role: Role
  notify: (message: string, tone?: 'default' | 'warning') => void
}) {
  const api = useApiSession()
  const canEdit = role === 'analyst' || role === 'admin'
  const [completedCount, setCompletedCount] = useState(0)
  const [overrides, setOverrides] = useState<Record<number, string>>({})
  const [sideOverrides, setSideOverrides] = useState<
    Record<number, 'attack' | 'defense'>
  >({})
  const [scenario, setScenario] = useState<'基准' | '乐观' | '悲观'>('基准')
  const [signOpen, setSignOpen] = useState(false)
  const [reason, setReason] = useState('R-04 · 对手二 ban 反应')
  const [confirmed, setConfirmed] = useState(false)
  const [signed, setSigned] = useState(false)
  const [apiSignBusy, setApiSignBusy] = useState(false)
  const [apiSeriesPrediction, setApiSeriesPrediction] =
    useState<ApiPrediction | null>(null)
  const [apiMapPredictions, setApiMapPredictions] = useState<ApiPrediction[]>([])
  const [apiMapPool, setApiMapPool] = useState<ApiMapPool | null>(null)
  const [apiContext] = useState<{
    competition: ApiCompetition
    match: ApiMatch
    snapshot: ApiSnapshot
    teamA: ApiTeam
    teamB: ApiTeam
  } | null>(() => {
    try {
      const raw = sessionStorage.getItem('mapbp:api-match-context')
      return raw
        ? (JSON.parse(raw) as {
            competition: ApiCompetition
            match: ApiMatch
            snapshot: ApiSnapshot
            teamA: ApiTeam
            teamB: ApiTeam
          })
        : null
    } catch {
      return null
    }
  })
  const [bestOf, setBestOf] = useState<BestOf>(() => {
    const value = apiContext?.match.best_of
    return value === 1 || value === 5 ? value : 3
  })

  useEffect(() => {
    if (!api.isAuthenticated || !apiContext) return
    let cancelled = false
    void fetchMapPools(apiContext.match.competition_id)
      .then((rows) => {
        if (cancelled) return
        setApiMapPool(
          rows.find(
            (row) => row.id === apiContext.match.map_pool_version_id,
          ) ?? null,
        )
      })
      .catch(() => {
        if (!cancelled) setApiMapPool(null)
      })
    return () => {
      cancelled = true
    }
  }, [api.isAuthenticated, apiContext])

  useEffect(() => {
    if (!api.isAuthenticated || !apiContext) return
    let cancelled = false
    void fetchPredictions('series_decision')
      .then((rows) => {
        if (cancelled) return
        const matchRows = rows.filter(
          (row) =>
            row.team_a_id === apiContext.match.team_a_id &&
            row.team_b_id === apiContext.match.team_b_id,
        )
        setApiSeriesPrediction(matchRows[0] ?? null)
      })
      .catch(() => {
        if (!cancelled) setApiSeriesPrediction(null)
      })
    return () => {
      cancelled = true
    }
  }, [api.isAuthenticated, apiContext])

  const poolMapIds =
    apiMapPool?.maps ??
    DEFAULT_NINE_MAP_IDS
  const mapPool = useMemo(
    () =>
      poolMapIds.map((mapId) => resolveMapStat(mapId)),
    [poolMapIds],
  )
  const steps = useMemo(
    () => stepsForRules(mapPool.length, bestOf),
    [bestOf, mapPool.length],
  )
  const selectedRulesVersion = `BO${bestOf}-${
    mapPool.length === 9 ? 'v2.2-nine-map' : 'v2.1-alpha'
  }`
  const completedMapIds = useMemo(
    () =>
      Array.from({ length: completedCount })
        .map((_, index) => overrides[index])
        .filter(Boolean),
    [completedCount, overrides],
  )

  const remainingMaps = mapPool.filter((map) => !completedMapIds.includes(map.id))
  const currentStep = steps[Math.min(completedCount, steps.length - 1)]
  const sideSelectionMapId = useMemo(() => {
    for (let index = Math.min(completedCount, steps.length) - 1; index >= 0; index -= 1) {
      if (steps[index]?.action === 'PICK' && overrides[index]) {
        return overrides[index]
      }
    }
    return ''
  }, [completedCount, overrides, steps])
  const sideSelectionMap = mapPool.find((map) => map.id === sideSelectionMapId)
  const completed = completedCount >= steps.length
  const legalMaps = remainingMaps
  const selectedSeriesWin = 54.8 + Math.min(completedCount, steps.length - 1) * 0.4
  const liveTopActions = Array.isArray(
    apiSeriesPrediction?.probabilities.top_actions,
  )
    ? (apiSeriesPrediction.probabilities.top_actions as Array<Record<string, unknown>>)
    : []
  const liveBestAction = liveTopActions[0]
  const displaySeriesWin =
    typeof liveBestAction?.ev === 'number'
      ? liveBestAction.ev * 100
      : Math.min(selectedSeriesWin, 58.1)
  const displayP10 =
    typeof liveBestAction?.p10 === 'number'
      ? liveBestAction.p10 * 100
      : 45.2
  const displayUpper =
    typeof liveBestAction?.upper_90 === 'number'
      ? liveBestAction.upper_90 * 100
      : 62.1
  const teamAName = apiContext?.teamA.short_name ?? 'FURIA'
  const teamBName = apiContext?.teamB.short_name ?? 'G2'
  const actorLabel = (actor: string) =>
    actor === 'A' ? teamAName : actor === 'B' ? teamBName : actor

  const handleChoose = (mapId: string) => {
    if (!canEdit) return
    if (completed) {
      notify('系列赛 BP 状态已经完成', 'warning')
      return
    }
    setOverrides((current) => ({ ...current, [completedCount]: mapId }))
    const map = mapPool.find((item) => item.id === mapId)
    setCompletedCount((count) => Math.min(steps.length, count + 1))
    notify(`${actorLabel(currentStep.actor)} ${currentStep.action === 'PICK' ? '选择' : '禁用'} ${map?.cnName ?? mapId}`)
  }

  const handleChooseSide = (side: 'attack' | 'defense') => {
    if (!canEdit || completed || currentStep.action !== 'SIDE') return
    setSideOverrides((current) => ({
      ...current,
      [completedCount]: side,
    }))
    setCompletedCount((count) => Math.min(steps.length, count + 1))
    notify(
      `${actorLabel(currentStep.actor)} 为 ${
        sideSelectionMap?.cnName ?? sideSelectionMapId
      } 选择${side === 'attack' ? '进攻方' : '防守方'}`,
    )
  }

  const changeBestOf = (nextBestOf: BestOf) => {
    setBestOf(nextBestOf)
    setCompletedCount(0)
    setOverrides({})
    setSideOverrides({})
    setSigned(false)
    notify(`已切换为 BO${nextBestOf} 规则，BP 序列已重置`)
  }

  const handleAutoDecider = () => {
    if (!canEdit || completed) return
    const map = remainingMaps[0]
    if (!map) return
    setOverrides((current) => ({
      ...current,
      [steps.length - 1]: map.id,
    }))
    setCompletedCount(steps.length)
    notify(`决胜图已按规则自动落位：${map.cnName}`)
  }

  const reset = () => {
    setCompletedCount(0)
    setOverrides({})
    setSideOverrides({})
    setSigned(false)
    notify('已回到第 1 个 BP 动作')
  }

  const rewindTo = (index: number) => {
    if (!canEdit || index > completedCount) return
    setOverrides((current) =>
      Object.fromEntries(
        Object.entries(current)
          .map(([key, value]) => [Number(key), value] as const)
          .filter(([key]) => key < index),
      ),
    )
    setCompletedCount(index)
    setSideOverrides((current) =>
      Object.fromEntries(
        Object.entries(current)
          .map(([key, value]) => [Number(key), value] as const)
          .filter(([key]) => key < index),
      ),
    )
    setSigned(false)
    notify(`已回到第 ${index + 1} 个 BP 动作，后续动作可重新选择`)
  }

  const signPlan = async () => {
    if (!confirmed) return
    if (api.isAuthenticated && apiContext) {
      if (bestOf !== apiContext.match.best_of) {
        notify(
          `当前 API 比赛绑定 BO${apiContext.match.best_of}，请将规则切换回 BO${apiContext.match.best_of} 后再签署`,
          'warning',
        )
        return
      }
      setApiSignBusy(true)
      try {
        const plannedActions = Object.values(overrides)
          .slice(0, 3)
          .map((mapId, index) => ({
            map_id: mapId,
            action_id: `bp-${index + 1}-${mapId}`,
            label: `${index === 0 ? '主选' : index === 1 ? '备选' : '保留'} ${mapId}`,
            side: index === 1 ? ('defense' as const) : ('attack' as const),
          }))
        const mapPredictions = await Promise.all(
          plannedActions.map((action) =>
            createMapPrediction({
              match_id: apiContext.match.id,
              data_snapshot_id: apiContext.snapshot.id,
              acting_team_id: apiContext.teamB.id,
              target_team_id: apiContext.teamA.id,
              rules_version: selectedRulesVersion,
              map_id: action.map_id,
              side: action.side,
              prediction_stage: 'pre_match',
              scenario:
                scenario === '基准'
                  ? 'baseline'
                  : scenario === '乐观'
                    ? 'optimistic'
                    : 'pessimistic',
            }),
          ),
        )
        setApiMapPredictions(mapPredictions)
        const seriesPrediction = await createSeriesDecision({
          match_id: apiContext.match.id,
          data_snapshot_id: apiContext.snapshot.id,
          acting_team_id: apiContext.teamA.id,
          target_team_id: apiContext.teamA.id,
          rules_version: selectedRulesVersion,
          prediction_stage: 'pre_match',
          best_of: bestOf,
          simulations: 2000,
          seed: 42017,
          actions: plannedActions.map((action) => ({
            action_id: action.action_id,
            label: action.label,
            map_id: action.map_id,
            side: action.side,
          })),
        })
        setApiSeriesPrediction(seriesPrediction)
        const liveActions = Array.isArray(
          seriesPrediction.probabilities.top_actions,
        )
          ? (seriesPrediction.probabilities.top_actions as Array<
              Record<string, unknown>
            >)
          : []
        const bestAction = liveActions[0]
        const decision = await signDecision(seriesPrediction.prediction_id, {
          selected_action: {
            action_id:
              seriesPrediction.probabilities.best_action_id ??
              plannedActions[0].action_id,
            label: bestAction?.label ?? plannedActions[0].label,
          },
          model_action: {
            top_actions: seriesPrediction.probabilities.top_actions,
          },
          reason_code: 'R-04',
          note: 'Analyst signed the immutable series plan after the API replay.',
          confidence_at_sign: 0.61,
        })
        setSigned(true)
        setSignOpen(false)
        notify(`真实 BP 决策已签署：${decision.signature_hash.slice(0, 12)}…`)
      } catch (error) {
        notify(error instanceof Error ? error.message : 'BP 决策签署失败', 'warning')
      } finally {
        setApiSignBusy(false)
      }
      return
    }
    setSigned(true)
    setSignOpen(false)
    notify('BP 计划已签署并冻结为不可变本地演示快照')
  }

  return (
    <div className="page page-bp">
      <div className="page-head">
        <div>
          <div className="title-line">
            <h1>BP 决策台</h1>
            <Tag tone="warning">规则演练 · 合成</Tag>
            <Tag tone="info">prediction · pre_match</Tag>
          </div>
          <p>规则只负责合法性；概率、区间和证据负责解释，不替代教练决定。</p>
        </div>
        <div className="page-actions">
          <button className="button button-secondary" type="button" onClick={() => window.print()}>
            <FileDown size={15} />
            导出计划
          </button>
          <button
            className={`button ${signed ? 'button-success' : 'button-primary'}`}
            type="button"
            disabled={!canEdit || signed || !completed || apiSignBusy}
            onClick={() => setSignOpen(true)}
            title={!completed ? '完成全部合法 BP 动作后才能签署' : undefined}
          >
            {signed ? <Check size={15} /> : <Signature size={15} />}
            {signed ? '计划已签署' : '签署 BP 计划'}
          </button>
        </div>
      </div>

      <div className="bp-commandbar">
        <div className="bp-matchup">
          <TeamMark initials={teamAName.slice(0, 2).toUpperCase()} accent={TEAMS[0].accent} accentSoft={TEAMS[0].accentSoft} size="sm" />
          <strong>{teamAName}</strong>
          <span>VS</span>
          <strong>{teamBName}</strong>
          <TeamMark initials={teamBName.slice(0, 2).toUpperCase()} accent={TEAMS[1].accent} accentSoft={TEAMS[1].accentSoft} size="sm" />
        </div>
        <div className="command-divider" />
        <span className="command-meta">
          <LockKeyhole size={14} />{' '}
          {apiContext?.snapshot.id.slice(0, 12) ?? '无 API 快照'}
        </span>
        <span className="command-meta">
          <Swords size={14} />{' '}
          {selectedRulesVersion}
        </span>
        <div className="bo-rule-switch" role="group" aria-label="BP 赛制">
          {([1, 3, 5] as const).map((item) => (
            <button
              key={item}
              type="button"
              className={bestOf === item ? 'active' : ''}
              onClick={() => changeBestOf(item)}
              aria-pressed={bestOf === item}
            >
              BO{item}
            </button>
          ))}
        </div>
        {apiContext && bestOf !== apiContext.match.best_of ? (
          <Tag tone="warning">与比赛规则不一致</Tag>
        ) : null}
        <Tag tone="positive">
          <StatusDot tone="positive" /> 状态合法
        </Tag>
        <div className="command-spacer" />
        <button className="icon-button text-button" type="button" onClick={reset} disabled={!canEdit}>
          <RotateCcw size={15} />
          重置演练
        </button>
      </div>

      <div className="bp-grid">
        <section className="panel bp-sequence">
          <SectionHeading
            title="行动序列"
            description="按规则版本逐步记录；动作不可跳过，概率不写入规则层。"
            action={<Tag tone="neutral">{completedCount} / {steps.length}</Tag>}
          />
          <div className="sequence-list">
            {steps.map((step, index) => {
              const map = overrides[index]
                ? mapPool.find((item) => item.id === overrides[index])
                : undefined
              const sideChoice = sideOverrides[index]
              const previousPickMap = step.action === 'SIDE'
                ? (() => {
                    for (let cursor = index - 1; cursor >= 0; cursor -= 1) {
                      if (steps[cursor]?.action === 'PICK' && overrides[cursor]) {
                        return mapPool.find(
                          (item) => item.id === overrides[cursor],
                        )
                      }
                    }
                    return undefined
                  })()
                : undefined
              const isCurrent = index === completedCount && !completed
              const isDone = index < completedCount || completed
              return (
                <button
                  type="button"
                  className={`sequence-item ${isCurrent ? 'current' : ''} ${isDone ? 'done' : ''}`}
                  key={`${step.actor}-${index}`}
                  disabled={!canEdit || index > completedCount}
                  onClick={() => rewindTo(index)}
                >
                  <div className="sequence-index">
                    {isDone ? <Check size={13} /> : isCurrent ? <span className="pulse-dot" /> : index + 1}
                  </div>
                  <div className="sequence-rail" />
                  <div className="sequence-copy">
                    <span>
                      {actorLabel(step.actor)} ·{' '}
                      {step.action === 'AUTO'
                        ? '自动'
                        : step.action === 'PICK'
                          ? '选图'
                          : step.action === 'SIDE'
                            ? '选边'
                            : '禁图'}
                    </span>
                    {sideChoice ? (
                      <strong>
                        {sideChoice === 'attack' ? '进攻方' : '防守方'}
                        <small>{previousPickMap?.cnName ?? '已选地图'}</small>
                      </strong>
                    ) : map ? (
                      <strong>
                        {map.cnName}
                        <small>{map.name}</small>
                      </strong>
                    ) : (
                      <strong className={isCurrent ? 'waiting' : 'muted'}>
                        {isCurrent
                          ? step.action === 'SIDE'
                            ? `为 ${previousPickMap?.cnName ?? '已选地图'} 选择攻防`
                            : '等待当前动作'
                          : step.action === 'AUTO'
                            ? '剩余地图自动落位'
                            : '待执行'}
                      </strong>
                    )}
                  </div>
                  {(map || sideChoice) && (
                    <span className="sequence-action-tag">{step.action}</span>
                  )}
                </button>
              )
            })}
          </div>
          <div className="rule-foot">
            <span>
              <ShieldAlert size={14} /> 非法动作会被双层拦截
            </span>
            <span>P95 · 3.8s</span>
          </div>
        </section>

        <section className="panel legal-panel">
          <div className="legal-head">
            <div>
              <span className="current-actor">
                <span className="live-pulse" />
                {completed ? '系列赛状态已完结' : `${actorLabel(currentStep.actor)} 的当前动作`}
              </span>
              <h2>
                {completed
                  ? 'BP 计划冻结'
                  : currentStep.action === 'PICK'
                    ? '选择一张地图'
                    : currentStep.action === 'SIDE'
                      ? '选择地图攻防'
                      : currentStep.action === 'AUTO'
                        ? '确认决胜图'
                        : '禁用一个地图'}
              </h2>
              <p>
                {completed
                  ? '所有动作合法；可以签署并导出计划。'
                  : currentStep.action === 'SIDE'
                    ? '为上一张已选地图指定本方进攻或防守，随后继续下一动作。'
                    : '仅展示当前规则生成的合法动作，概率不会改变可执行集合。'}
              </p>
            </div>
            <div className="scenario-switch">
              {(['基准', '乐观', '悲观'] as const).map((item) => (
                <button
                  type="button"
                  key={item}
                  className={scenario === item ? 'active' : ''}
                  onClick={() => setScenario(item)}
                >
                  {item}
                </button>
              ))}
            </div>
          </div>

          {!completed ? (
            currentStep.action === 'SIDE' ? (
              <div className="side-choice-panel">
                <div className="side-choice-target">
                  <span>待分配攻防</span>
                  <strong>{sideSelectionMap?.cnName ?? '已选地图'}</strong>
                  <small>
                    {actorLabel(currentStep.actor)} 为上一张选图选择本方阵营
                  </small>
                </div>
                <div className="side-choice-grid">
                  <button
                    type="button"
                    className="side-choice-card attack"
                    disabled={!canEdit}
                    onClick={() => handleChooseSide('attack')}
                  >
                    <strong>选择进攻方</strong>
                    <span>ATTACK</span>
                  </button>
                  <button
                    type="button"
                    className="side-choice-card defense"
                    disabled={!canEdit}
                    onClick={() => handleChooseSide('defense')}
                  >
                    <strong>选择防守方</strong>
                    <span>DEFENSE</span>
                  </button>
                </div>
              </div>
            ) : currentStep.action === 'AUTO' ? (
              <button
                type="button"
                className="auto-decider"
                disabled={!canEdit}
                onClick={handleAutoDecider}
              >
                <div className="auto-decider-icon">
                  <Sparkles size={22} />
                </div>
                <div>
                  <strong>自动落入剩余地图</strong>
                  <span>规则将最后一张未使用地图设为决胜图，无需人工选择。</span>
                </div>
                <ArrowRight size={18} />
              </button>
            ) : (
              <>
                <div className="legal-summary">
                  <span>合法动作 · {legalMaps.length}</span>
                  <span>概率之和 · 100%</span>
                  <span>seed · 42017</span>
                </div>
                <div className="legal-grid">
                  {legalMaps.map((map, index) => {
                    const probability =
                      clampNumber(
                        (currentStep.action === 'PICK' ? map.probability : 1 - map.probability) +
                          (scenario === '乐观' ? 0.025 : scenario === '悲观' ? -0.04 : 0) +
                          index * 0.002,
                      ) * 100
                    return (
                      <button
                        type="button"
                        key={map.id}
                        className="legal-map"
                        disabled={!canEdit}
                        onClick={() => handleChoose(map.id)}
                      >
                        <div className="legal-map-top">
                          <span className="map-code-chip" style={{ color: map.color }}>
                            {map.code}
                          </span>
                          <span className="legal-action">{currentStep.action}</span>
                        </div>
                        <strong>{map.cnName}</strong>
                        <span className="legal-map-en">{map.name}</span>
                        <div className="legal-prob">
                          <span>后续影响</span>
                          <strong>{probability.toFixed(1)}%</strong>
                        </div>
                        <div className="legal-sample">
                          <span>{map.sample} 回合样本</span>
                          <ChevronRight size={14} />
                        </div>
                      </button>
                    )
                  })}
                </div>
              </>
            )
          ) : (
            <div className="bp-complete">
              <div className="complete-mark">
                <Check size={26} />
              </div>
              <h3>所有 BP 动作已合法完成</h3>
              <p>计划已生成主方案、备选与反例。请分析师补充理由并完成冻结。</p>
              <button
                className="button button-primary"
                type="button"
                onClick={() => setSignOpen(true)}
                disabled={!canEdit || signed}
              >
                <Signature size={15} />
                {signed ? '已签署' : '签署并冻结'}
              </button>
            </div>
          )}

          <div className="refusal-row">
            <TriangleAlert size={16} />
            <div>
              <strong>低样本阻断条件</strong>
              <span>Skyscraper 与 Consulate 当前为低置信地图，不会进入正式计划的核心建议。</span>
            </div>
            <Tag tone="warning">2 张地图</Tag>
          </div>
        </section>

        <aside className="bp-impact">
          <div className="impact-head">
            <div>
              <small>系列赛期望胜率</small>
              <strong>{displaySeriesWin.toFixed(1)}%</strong>
            </div>
            <Tag tone={apiSeriesPrediction ? 'positive' : 'warning'}>
              {apiSeriesPrediction ? 'API EV' : '合成演练'}
            </Tag>
          </div>
          <div className="impact-range">
            <span>10% 分位 <strong>{displayP10.toFixed(1)}%</strong></span>
            <span>90% 分位 <strong>{displayUpper.toFixed(1)}%</strong></span>
          </div>
          <SeriesProjectionChart dark />
          <div className="impact-divider" />
          <div className="candidate-head">
            <span>可比较方案</span>
            <small>按 EV / P10 / 后悔值</small>
          </div>
          <div className="candidate-list">
            {(liveTopActions.length
              ? liveTopActions
              : [
                  {
                    label: `${teamBName} 抢 Nighthaven`,
                    ev: 0.554,
                    p10: 0.45,
                    max_regret: 0.021,
                  },
                  {
                    label: `${teamBName} 抢 Lair`,
                    ev: 0.529,
                    p10: 0.438,
                    max_regret: 0.046,
                  },
                  {
                    label: `保留 Kafe 至决胜`,
                    ev: 0.517,
                    p10: 0.412,
                    max_regret: 0.058,
                  },
                ]
            ).slice(0, 3).map((action, index) => (
              <div
                className={`candidate ${index === 0 ? 'best' : ''}`}
                key={String(action.action_id ?? action.label ?? index)}
              >
                <span className="candidate-rank">
                  {String(index + 1).padStart(2, '0')}
                </span>
                <div>
                  <strong>{String(action.label ?? action.action_id)}</strong>
                  <small>
                    EV {(Number(action.ev) * 100).toFixed(1)} · P10{' '}
                    {(Number(action.p10) * 100).toFixed(1)} · 后悔{' '}
                    {(Number(action.max_regret) * 100).toFixed(1)}
                  </small>
                </div>
                <Tag tone={index === 0 ? 'positive' : index === 1 ? 'warning' : 'neutral'}>
                  {index === 0 ? '主方案' : index === 1 ? '备选' : '诱饵'}
                </Tag>
              </div>
            ))}
          </div>
          <Callout tone="warning" title="反例">
            若 {teamBName} 将进攻侧执行率提高 8pp，主方案与备选差异缩小至 1.3pp，应视为无法区分。
          </Callout>
          <div className="impact-snapshot">
            <KeyValue
              label="prediction_id"
              value={apiSeriesPrediction?.prediction_id ?? '待生成'}
              mono
            />
            <KeyValue
              label="model"
              value={apiSeriesPrediction?.model_id ?? '未选择'}
              mono
            />
            <KeyValue
              label="snapshot"
              value={apiSeriesPrediction ? '不可变 API 快照' : '未生成'}
            />
            <KeyValue
              label="map predictions"
              value={String(apiMapPredictions.length)}
            />
          </div>
        </aside>
      </div>

      <div className="bp-lower">
        <section className="panel action-reactions">
          <SectionHeading title="双方条件反应" description="相同状态下，任意一方均可作为行动方解释。" />
          <div className="reaction-matrix">
            <div className="reaction-col">
              <div className="reaction-label">
                <TeamMark initials={teamAName.slice(0, 2).toUpperCase()} accent={TEAMS[0].accent} accentSoft={TEAMS[0].accentSoft} size="sm" />
                <strong>{teamAName} → {teamBName}</strong>
              </div>
              <div className="prob-stack">
                <span style={{ width: '38%', background: '#ff8058' }} />
                <span style={{ width: '29%', background: '#e3bd58' }} />
                <span style={{ width: '19%', background: '#6fa1f8' }} />
                <span style={{ width: '14%', background: '#7bd0c1' }} />
              </div>
              <div className="stack-legend">
                <span><i style={{ background: '#ff8058' }} />继续 ban</span>
                <span><i style={{ background: '#e3bd58' }} />保留</span>
                <span><i style={{ background: '#6fa1f8' }} />反抢</span>
              </div>
            </div>
            <div className="reaction-col">
              <div className="reaction-label">
                <TeamMark initials={teamBName.slice(0, 2).toUpperCase()} accent={TEAMS[1].accent} accentSoft={TEAMS[1].accentSoft} size="sm" />
                <strong>{teamBName} → {teamAName}</strong>
              </div>
              <div className="prob-stack">
                <span style={{ width: '34%', background: '#ff8058' }} />
                <span style={{ width: '27%', background: '#e3bd58' }} />
                <span style={{ width: '24%', background: '#6fa1f8' }} />
                <span style={{ width: '15%', background: '#7bd0c1' }} />
              </div>
              <div className="stack-legend">
                <span><i style={{ background: '#ff8058' }} />继续 ban</span>
                <span><i style={{ background: '#e3bd58' }} />保留</span>
                <span><i style={{ background: '#6fa1f8' }} />反抢</span>
              </div>
            </div>
          </div>
        </section>
        <section className="panel plan-anatomy">
          <SectionHeading title="主备 / 诱饵 / 触发" action={<Tag tone="info">一页计划</Tag>} />
          <div className="plan-steps">
            <div>
              <span>01</span>
              <strong>主方案</strong>
              <p>{teamBName} 抢 Nighthaven，保留 Chalet 到第二张。</p>
            </div>
            <div>
              <span>02</span>
              <strong>备选</strong>
              <p>若 {teamBName} 改 ban Chalet，立即转向 Lair 条件路径。</p>
            </div>
            <div>
              <span>03</span>
              <strong>失效条件</strong>
              <p>攻防选边变化超过 8pp 或名单未锁定。</p>
            </div>
          </div>
        </section>
      </div>

      <MogSignModal
        open={signOpen}
        onClose={() => setSignOpen(false)}
        reason={reason}
        setReason={setReason}
        confirmed={confirmed}
        setConfirmed={setConfirmed}
        onSign={signPlan}
        busy={apiSignBusy}
      />
    </div>
  )
}

function MogSignModal({
  open,
  onClose,
  reason,
  setReason,
  confirmed,
  setConfirmed,
  onSign,
  busy,
}: {
  open: boolean
  onClose: () => void
  reason: string
  setReason: (value: string) => void
  confirmed: boolean
  setConfirmed: (value: boolean) => void
  onSign: () => void
  busy: boolean
}) {
  return (
    <Modal
      open={open}
      title="签署并冻结 BP 计划"
      description="这是高影响操作。签署后 prediction snapshot 不可改写。"
      onClose={onClose}
      footer={
        <>
          <button className="button button-secondary" onClick={onClose} type="button">
            取消
          </button>
          <button
            className="button button-primary"
            onClick={onSign}
            disabled={!confirmed || busy}
            type="button"
          >
            <Signature size={15} />
            {busy ? '正在签署' : '确认签署'}
          </button>
        </>
      }
    >
      <div className="form-stack">
        <label className="field-label" htmlFor="sign-reason">
          理由码
        </label>
        <select id="sign-reason" value={reason} onChange={(event) => setReason(event.target.value)}>
          <option>R-04 · 对手二 ban 反应</option>
          <option>R-07 · 现场信息更新</option>
          <option>R-12 · 主教练要求调整</option>
        </select>
        <label className="checkbox-card">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
          />
          <span>
            <strong>我确认人工决定与模型建议分开保存</strong>
            <small>操作将记录 actor、前后值、理由、时间与对象哈希。</small>
          </span>
        </label>
        <Callout tone="info" title="不可改写预测">
          如果现场发生偏差，系统会创建 superseded 记录；历史计划仍然可以完整解释。
        </Callout>
      </div>
    </Modal>
  )
}

function canonicalMapId(mapId: string) {
  const normalized = mapId.trim().toLowerCase()
  if (normalized === 'kafe-dostoyevsky') return 'kafe'
  if (normalized === 'nighthaven-labs') return 'nighthaven'
  return normalized
}

function resolveMapStat(mapId: string) {
  const canonical = canonicalMapId(mapId)
  return (
    MAP_STATS.find((item) => canonicalMapId(item.id) === canonical) ?? {
      id: mapId,
      name: mapId
        .split('-')
        .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
        .join(' '),
      cnName: mapId,
      code: mapId.slice(0, 3).toUpperCase(),
      probability: 0.5,
      low: 0.35,
      high: 0.65,
      sample: 0,
      attackBias: 0.5,
      confidence: '低' as const,
      color: '#8fa3b5',
      note: '该地图尚无本地展示统计，使用中性占位并保持低置信。',
    }
  )
}

const clampNumber = (value: number) => Math.max(0.08, Math.min(0.88, value))
