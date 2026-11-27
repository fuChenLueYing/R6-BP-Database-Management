import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowRight,
  Check,
  ChevronRight,
  CircleAlert,
  Clock3,
  FileCheck2,
  Map,
  Printer,
  Radar,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Swords,
} from 'lucide-react'
import { DEMO_MATCH, MAP_STATS, OPPONENT_RESPONSES, TEAMS } from '../data'
import type { PageId, Role } from '../types'
import { useApiSession } from '../api/ApiSession'
import {
  createMapPrediction,
  createMatch,
  createVetoPrediction,
  fetchCompetitionTeams,
  fetchCompetitions,
  fetchMapPools,
  fetchMatches,
  fetchSnapshots,
  fetchTeams,
  simulateSeries,
} from '../api/client'
import type {
  ApiCompetition,
  ApiCompetitionTeam,
  ApiMatch,
  ApiMapPool,
  ApiPrediction,
  ApiSeriesSimulation,
  ApiSnapshot,
  ApiTeam,
} from '../api/types'
import { SeriesProjectionChart } from '../components/Charts'
import { Modal } from '../components/Modal'
import {
  Callout,
  ConfidenceBadge,
  KeyValue,
  Metric,
  Progress,
  SectionHeading,
  StatusDot,
  Tag,
  TeamMark,
} from '../components/ui'

const clamp = (value: number, low = 0.05, high = 0.95) => Math.min(high, Math.max(low, value))

interface MatchupContext {
  competition: ApiCompetition
  match: ApiMatch
  snapshot: ApiSnapshot
  teamA: ApiTeam
  teamB: ApiTeam
}

interface MatchupCandidate {
  id: string
  competition: ApiCompetition
  teamA: ApiTeam
  teamB: ApiTeam
  match?: ApiMatch
}

export function PreMatchPage({
  role,
  navigate,
  notify,
  initialTeamId,
}: {
  role: Role
  navigate: (page: PageId, options?: { teamId?: string }) => void
  notify: (message: string, tone?: 'default' | 'warning') => void
  initialTeamId?: string
}) {
  const api = useApiSession()
  const canEdit = role === 'analyst' || role === 'admin'
  const [actingTeam, setActingTeam] = useState<'A' | 'B'>('A')
  const [scenario, setScenario] = useState<'基准' | '乐观' | '悲观'>('基准')
  const [mapSide, setMapSide] = useState<'attack' | 'defense'>('attack')
  const [selectedMapId, setSelectedMapId] = useState('chalet')
  const [apiContext, setApiContext] = useState<MatchupContext | null>(null)
  const [availableTeams, setAvailableTeams] = useState<ApiTeam[]>([])
  const [availableCompetitions, setAvailableCompetitions] = useState<
    ApiCompetition[]
  >([])
  const [availableCompetitionTeams, setAvailableCompetitionTeams] = useState<
    Record<string, ApiCompetitionTeam[]>
  >({})
  const [availableMatches, setAvailableMatches] = useState<ApiMatch[]>([])
  const [availableSnapshots, setAvailableSnapshots] = useState<ApiSnapshot[]>([])
  const [availableMapPools, setAvailableMapPools] = useState<ApiMapPool[]>([])
  const [selectedCompetitionId, setSelectedCompetitionId] = useState('')
  const [selectedCandidateId, setSelectedCandidateId] = useState('')
  const [pairOpen, setPairOpen] = useState(false)
  const [pairCompetitionId, setPairCompetitionId] = useState('')
  const [pairTeamA, setPairTeamA] = useState('')
  const [pairTeamB, setPairTeamB] = useState('')
  const [pairBestOf, setPairBestOf] = useState<1 | 3 | 5>(3)
  const [pairBusy, setPairBusy] = useState(false)
  const [apiPrediction, setApiPrediction] = useState<ApiPrediction | null>(null)
  const [apiVetoPrediction, setApiVetoPrediction] =
    useState<ApiPrediction | null>(null)
  const [apiSeriesSimulation, setApiSeriesSimulation] =
    useState<ApiSeriesSimulation | null>(null)
  const [apiBusy, setApiBusy] = useState(false)
  const initialTeamHandledRef = useRef('')

  useEffect(() => {
    if (!api.isAuthenticated) {
      setApiContext(null)
      setSelectedCompetitionId('')
      setSelectedCandidateId('')
      setAvailableTeams([])
      setAvailableCompetitions([])
      setAvailableCompetitionTeams({})
      setAvailableMatches([])
      setAvailableSnapshots([])
      setAvailableMapPools([])
      setApiPrediction(null)
      setApiVetoPrediction(null)
      setApiSeriesSimulation(null)
      return
    }
    let cancelled = false
    const load = async () => {
      try {
        const [competitions, teams, matches, snapshots, mapPools] = await Promise.all([
          fetchCompetitions(),
          fetchTeams(),
          fetchMatches(),
          fetchSnapshots(),
          fetchMapPools(),
        ])
        const relationRows = await Promise.all(
          competitions.map((competition) =>
            fetchCompetitionTeams(competition.id),
          ),
        )
        if (!cancelled) {
          setAvailableCompetitions(competitions)
          setAvailableTeams(teams)
          setAvailableCompetitionTeams(
            Object.fromEntries(
              competitions.map((competition, index) => [
                competition.id,
                relationRows[index] ?? [],
              ]),
            ),
          )
          setAvailableMatches(matches)
          setAvailableSnapshots(snapshots)
          setAvailableMapPools(mapPools)
          setPairCompetitionId(competitions[0]?.id ?? '')
          setPairTeamA('')
          setPairTeamB('')
        }
      } catch {
        if (!cancelled) setApiContext(null)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [api.isAuthenticated])

  const matchupCandidates = useMemo(() => {
    const candidates: MatchupCandidate[] = []
    const teamById = new globalThis.Map(
      availableTeams.map((team) => [team.id, team]),
    )
    const seenPairs = new Set<string>()

    for (const match of availableMatches) {
      const competition = availableCompetitions.find(
        (item) => item.id === match.competition_id,
      )
      const teamA = teamById.get(match.team_a_id)
      const teamB = teamById.get(match.team_b_id)
      if (!competition || !teamA || !teamB) continue
      const key = `${competition.id}:${unorderedPairKey(teamA.id, teamB.id)}`
      if (seenPairs.has(key)) continue
      seenPairs.add(key)
      candidates.push({
        id: `match:${match.id}`,
        competition,
        teamA,
        teamB,
        match,
      })
    }

    for (const competition of availableCompetitions) {
      const participantTeams = [
        ...new Set(
          (availableCompetitionTeams[competition.id] ?? [])
            .filter((relation) => relation.confirmed)
            .map((relation) => relation.team_id),
        ),
      ]
        .map((teamId) => teamById.get(teamId))
        .filter((team): team is ApiTeam => Boolean(team))
        .sort((left, right) =>
          left.short_name.localeCompare(right.short_name, 'zh-CN'),
        )
      for (let leftIndex = 0; leftIndex < participantTeams.length; leftIndex += 1) {
        for (
          let rightIndex = leftIndex + 1;
          rightIndex < participantTeams.length;
          rightIndex += 1
        ) {
          const teamA = participantTeams[leftIndex]
          const teamB = participantTeams[rightIndex]
          const key = `${competition.id}:${unorderedPairKey(teamA.id, teamB.id)}`
          if (seenPairs.has(key)) continue
          seenPairs.add(key)
          candidates.push({
            id: `pair:${competition.id}:${unorderedPairKey(teamA.id, teamB.id)}`,
            competition,
            teamA,
            teamB,
          })
        }
      }
    }
    return candidates
  }, [
    availableCompetitionTeams,
    availableCompetitions,
    availableMatches,
    availableTeams,
  ])

  const selectedCompetition =
    availableCompetitions.find(
      (competition) => competition.id === selectedCompetitionId,
    ) ?? null
  const eventMatchupCandidates = useMemo(
    () =>
      selectedCompetition
        ? matchupCandidates.filter(
            (candidate) =>
              candidate.competition.id === selectedCompetition.id,
          )
        : [],
    [matchupCandidates, selectedCompetition],
  )
  const selectedCompetitionTeamCount = selectedCompetition
    ? new Set(
        (availableCompetitionTeams[selectedCompetition.id] ?? [])
          .filter((relation) => relation.confirmed)
          .map((relation) => relation.team_id),
      ).size
    : 0
  const matchupCandidateGroups = selectedCompetition
    ? [{ competition: selectedCompetition, candidates: eventMatchupCandidates }]
    : []

  const selectedCandidate =
    eventMatchupCandidates.find(
      (candidate) => candidate.id === selectedCandidateId,
    ) ??
    null

  useEffect(() => {
    if (
      !initialTeamId ||
      initialTeamHandledRef.current === initialTeamId ||
      !availableTeams.some((team) => team.id === initialTeamId)
    ) {
      return
    }
    initialTeamHandledRef.current = initialTeamId
    const competition = availableCompetitions.find((item) =>
      (availableCompetitionTeams[item.id] ?? []).some(
        (relation) =>
          relation.confirmed && relation.team_id === initialTeamId,
      ),
    )
    const team = availableTeams.find((item) => item.id === initialTeamId)
    setSelectedCompetitionId(competition?.id ?? availableCompetitions[0]?.id ?? '')
    setSelectedCandidateId('')
    setPairCompetitionId(competition?.id ?? availableCompetitions[0]?.id ?? '')
    setPairTeamA(initialTeamId)
    setPairTeamB('')
    setPairOpen(true)
    notify(`已载入 ${team?.short_name ?? '所选队伍'}，请选择对手`)
  }, [
    availableCompetitionTeams,
    availableCompetitions,
    availableTeams,
    initialTeamId,
    notify,
  ])

  const furia = TEAMS.find((team) => team.id === 'furia')!
  const g2 = TEAMS.find((team) => team.id === 'g2')!
  const selectedPair = apiContext
    ? {
        competition: apiContext.competition,
        teamA: apiContext.teamA,
        teamB: apiContext.teamB,
        match: apiContext.match,
      }
    : selectedCandidate
  const teamAName = selectedPair?.teamA.short_name ?? '待选择'
  const teamBName = selectedPair?.teamB.short_name ?? '待选择'
  const teamAFullName = selectedPair?.teamA.name ?? '请先选择对阵'
  const teamBFullName = selectedPair?.teamB.name ?? '请先选择对阵'
  const teamAInitials = teamAName.slice(0, 2).toUpperCase()
  const teamBInitials = teamBName.slice(0, 2).toUpperCase()
  const actingTeamName = actingTeam === 'A' ? teamAName : teamBName
  const selectedMap = MAP_STATS.find((map) => map.id === selectedMapId) ?? MAP_STATS[0]
  const scenarioDelta = scenario === '乐观' ? 0.035 : scenario === '悲观' ? -0.055 : 0

  const adjustedMaps = useMemo(
    () =>
      MAP_STATS.map((map, index) => {
        const attackSideProbability =
          actingTeam === 'A' ? map.probability : 1 - map.probability
        const base =
          mapSide === 'attack' ? attackSideProbability : 1 - attackSideProbability
        const probability = clamp(base + scenarioDelta + (index % 2 === 0 ? 0.003 : -0.003))
        const intervalWidth = (map.high - map.low) / 2
        const estimate = {
          ...map,
          displayProbability: probability,
          displayLow: clamp(probability - intervalWidth),
          displayHigh: clamp(probability + intervalWidth),
        }
        if (
          apiPrediction &&
          map.id === selectedMapId &&
          typeof apiPrediction.probabilities.mean === 'number'
        ) {
          const interval = apiPrediction.intervals.mean
          if (Array.isArray(interval) && interval.length === 2) {
            estimate.displayProbability = apiPrediction.probabilities.mean
            estimate.displayLow = Number(interval[0])
            estimate.displayHigh = Number(interval[1])
          }
        }
        return estimate
      }),
    [actingTeam, mapSide, scenarioDelta, apiPrediction, selectedMapId],
  )

  const activeMap = adjustedMaps.find((map) => map.id === selectedMapId) ?? adjustedMaps[0]
  const expectedSeriesWin =
    apiSeriesSimulation
      ? apiSeriesSimulation.mean * 100
      : actingTeam === 'A'
        ? 54.8 + scenarioDelta * 100
        : 45.2 - scenarioDelta * 100
  const expectedSeriesP10 = apiSeriesSimulation
    ? apiSeriesSimulation.p10 * 100
    : 44.1
  const expectedSeriesUpper = apiSeriesSimulation
    ? apiSeriesSimulation.upper_90 * 100
    : 62.1
  const expectedSeriesWidth = expectedSeriesUpper - expectedSeriesP10
  const responseRows = useMemo(() => {
    if (!apiVetoPrediction) {
      return OPPONENT_RESPONSES
    }
    return Object.entries(apiVetoPrediction.probabilities)
      .filter((entry): entry is [string, number] => typeof entry[1] === 'number')
      .sort((left, right) => right[1] - left[1])
      .slice(0, 5)
      .map(([mapId, value], index) => ({
        label:
          MAP_STATS.find(
            (map) =>
              (map.id === 'nighthaven' ? 'nighthaven_labs' : map.id) === mapId,
          )?.cnName ?? mapId,
        value,
        tone: ['#e95021', '#2b9b9b', '#5d79d6', '#c79b31', '#8f7cc9'][index],
      }))
  }, [apiVetoPrediction])
  const responseGap =
    responseRows.length > 1
      ? Math.abs(responseRows[0].value - responseRows[1].value) * 100
      : 0

  const buildMatchContext = (match: ApiMatch): MatchupContext | null => {
    const teamA = availableTeams.find((team) => team.id === match.team_a_id)
    const teamB = availableTeams.find((team) => team.id === match.team_b_id)
    const snapshot =
      availableSnapshots.find((item) => item.id === match.data_snapshot_id) ??
      availableSnapshots.find((item) =>
        ['verified', 'published'].includes(item.status),
      )
    if (!teamA || !teamB || !snapshot) return null
    const competition = availableCompetitions.find(
      (item) => item.id === match.competition_id,
    )
    if (!competition) return null
    return {
      competition,
      match,
      snapshot,
      teamA,
      teamB,
    }
  }

  const applyMatchContext = (match: ApiMatch) => {
    const context = buildMatchContext(match)
    if (!context) return null
    setApiContext(context)
    setSelectedCandidateId(`match:${match.id}`)
    setActingTeam('A')
    sessionStorage.setItem('mapbp:api-match-context', JSON.stringify(context))
    return context
  }

  const selectCompetition = (competitionId: string) => {
    setSelectedCompetitionId(competitionId)
    setSelectedCandidateId('')
    setApiContext(null)
    setApiPrediction(null)
    setApiVetoPrediction(null)
    setApiSeriesSimulation(null)
    sessionStorage.removeItem('mapbp:api-match-context')
  }

  const selectMatchupCandidate = (candidateId: string) => {
    const candidate =
      matchupCandidates.find((item) => item.id === candidateId) ?? null
    setSelectedCandidateId(candidateId)
    setApiPrediction(null)
    setApiVetoPrediction(null)
    setApiSeriesSimulation(null)
    if (candidate?.match) {
      applyMatchContext(candidate.match)
      return
    }
    setApiContext(null)
    sessionStorage.removeItem('mapbp:api-match-context')
  }

  const ensureCandidateContext = async (): Promise<MatchupContext | null> => {
    if (apiContext) return apiContext
    if (!selectedCandidate) return null
    if (selectedCandidate.match) return applyMatchContext(selectedCandidate.match)
    const competitionId = selectedCandidate.competition.id
    const mapPool = [...availableMapPools]
      .filter(
        (item) =>
          item.competition_id === competitionId &&
          (item.active_to === null ||
            new Date(item.active_to).getTime() > Date.now()),
      )
      .sort(
        (left, right) =>
          new Date(right.active_from).getTime() -
          new Date(left.active_from).getTime(),
      )[0]
    const snapshot = [...availableSnapshots]
      .filter((item) => ['verified', 'published'].includes(item.status))
      .sort(
        (left, right) =>
          new Date(right.as_of_time).getTime() -
          new Date(left.as_of_time).getTime(),
      )[0]
    if (!mapPool || !snapshot) {
      notify('该赛事缺少可用地图池或已验证数据版本，无法载入候选对阵', 'warning')
      return null
    }
    const match = await createMatch({
      competition_id: competitionId,
      team_a_id: selectedCandidate.teamA.id,
      team_b_id: selectedCandidate.teamB.id,
      scheduled_at: new Date().toISOString(),
      best_of: 3,
      rules_version:
        mapPool.maps.length === 9
          ? 'BO3-v2.2-nine-map'
          : 'BO3-v2.1-alpha',
      map_pool_version_id: mapPool.id,
      data_snapshot_id: snapshot.id,
      stage: 'event_candidate',
      match_maps: mapPool.maps,
    })
    setAvailableMatches((current) => [match, ...current])
    return applyMatchContext(match)
  }

  const createPair = async () => {
    if (
      !api.isAuthenticated ||
      !canEdit ||
      !pairTeamA ||
      !pairTeamB ||
      pairTeamA === pairTeamB ||
      !pairCompetitionId
    ) {
      return
    }
    const competitionId = pairCompetitionId
    const mapPool = availableMapPools.find(
      (item) => item.competition_id === competitionId,
    )
    const snapshot =
      availableSnapshots.find((item) =>
        ['verified', 'published'].includes(item.status),
      ) ?? availableSnapshots[0]
    if (!competitionId || !mapPool || !snapshot) {
      notify('缺少赛事、地图池或已验证数据版本，无法新建对阵', 'warning')
      return
    }
    setPairBusy(true)
    try {
      const match = await createMatch({
        competition_id: competitionId,
        team_a_id: pairTeamA,
        team_b_id: pairTeamB,
        scheduled_at: new Date().toISOString(),
        best_of: pairBestOf,
        rules_version:
          mapPool.maps.length === 9
            ? `BO${pairBestOf}-v2.2-nine-map`
            : `BO${pairBestOf}-v2.1-alpha`,
        map_pool_version_id: mapPool.id,
        data_snapshot_id: snapshot.id,
        stage: 'ad_hoc_comparison',
        match_maps: mapPool.maps,
      })
      setAvailableMatches((current) => [match, ...current])
      setSelectedCompetitionId(competitionId)
      applyMatchContext(match)
      setPairOpen(false)
      notify('任意两队对比上下文已创建')
    } catch (error) {
      notify(error instanceof Error ? error.message : '临时对阵创建失败', 'warning')
    } finally {
      setPairBusy(false)
    }
  }

  const generateScenario = async () => {
    if (!canEdit) return
    if (!api.isAuthenticated) {
      notify('当前为离线界面预览；登录 API 后可生成真实预测', 'warning')
      navigate('bp-table')
      return
    }
    setApiBusy(true)
    try {
      const context = await ensureCandidateContext()
      if (!context) {
        notify('请先从赛事候选对阵中选择双方，或新建任意对阵', 'warning')
        return
      }
      const targetId =
        actingTeam === 'A' ? context.teamA.id : context.teamB.id
      const actingId =
        actingTeam === 'A' ? context.teamB.id : context.teamA.id
      const backendMapId =
        selectedMapId === 'nighthaven' ? 'nighthaven_labs' : selectedMapId
      const prediction = await createMapPrediction({
        match_id: context.match.id,
        data_snapshot_id: context.snapshot.id,
        acting_team_id: actingId,
        target_team_id: targetId,
        rules_version: context.match.rules_version,
        map_id: backendMapId,
        side: mapSide,
        prediction_stage: 'pre_match',
        scenario:
          scenario === '基准'
            ? 'baseline'
            : scenario === '乐观'
              ? 'optimistic'
              : 'pessimistic',
      })
      setApiPrediction(prediction)
      sessionStorage.setItem('mapbp:last-map-prediction', JSON.stringify(prediction))
      const secondaryWarnings: string[] = []
      const mapProbability = Number(prediction.probabilities.mean)
      const bestOf = [1, 3, 5].includes(context.match.best_of)
        ? (context.match.best_of as 1 | 3 | 5)
        : 3
      try {
        const simulation = await simulateSeries({
          team_a_map_probability: mapProbability,
          team_b_map_probability: 1 - mapProbability,
          best_of: bestOf,
          simulations: 2000,
          seed: 42017,
        })
        setApiSeriesSimulation(simulation)
      } catch (error) {
        secondaryWarnings.push(
          `系列赛模拟失败：${
            error instanceof Error ? error.message : 'unknown_simulation_error'
          }`,
        )
      }
      try {
        const contextMapPool = availableMapPools.find(
          (pool) => pool.id === context.match.map_pool_version_id,
        )
        const vetoPrediction = await createVetoPrediction({
          match_id: context.match.id,
          data_snapshot_id: context.snapshot.id,
          acting_team_id: context.teamA.id,
          other_team_id: context.teamB.id,
          rules_version: context.match.rules_version,
          remaining_maps:
            contextMapPool?.maps ??
            MAP_STATS.slice(0, 7).map((map) =>
              map.id === 'nighthaven' ? 'nighthaven_labs' : map.id,
            ),
          sequence_index: 0,
          action_type:
            context.match.best_of === 5 ? 'PICK_MAP' : 'BAN_MAP',
          scenario:
            scenario === '基准'
              ? 'baseline'
              : scenario === '乐观'
                ? 'optimistic'
                : 'pessimistic',
        })
        setApiVetoPrediction(vetoPrediction)
      } catch (error) {
        secondaryWarnings.push(
          `对手 veto 分布失败：${
            error instanceof Error ? error.message : 'unknown_veto_error'
          }`,
        )
      }
      notify(
        secondaryWarnings.length
          ? `地图预测已创建；${secondaryWarnings.join('；')}`
          : `真实预测已创建：${selectedMap.cnName} ${(Number(prediction.probabilities.mean) * 100).toFixed(1)}%`,
        secondaryWarnings.length ? 'warning' : 'default',
      )
    } catch (error) {
      notify(error instanceof Error ? error.message : '预测 API 调用失败', 'warning')
    } finally {
      setApiBusy(false)
    }
  }

  return (
    <div className="page page-pre-match">
      <div className="page-head">
        <div>
          <div className="title-line">
            <h1>赛前工作台</h1>
            <Tag tone={apiPrediction ? 'info' : 'warning'}>
              {apiPrediction ? 'API 预测结果' : '合成夹具'}
            </Tag>
          </div>
          <p>围绕规则、条件概率、不确定性与证据生成一页 BP 包。</p>
        </div>
        <div className="page-actions">
          <button
            className="button button-secondary"
            type="button"
            onClick={() => {
              window.print()
              notify('已打开打印视图')
            }}
          >
            <Printer size={15} />
            打印一页视图
          </button>
          <button
            className="button button-primary"
            type="button"
            disabled={!canEdit || apiBusy || !selectedPair}
            onClick={() => void generateScenario()}
            title={
              !canEdit
                ? '游客不可执行预测'
                : !selectedPair
                  ? '请先从赛事候选对阵中选择双方'
                  : undefined
            }
          >
            {apiBusy ? <RefreshCw size={15} className="spin" /> : <Sparkles size={15} />}
            {apiBusy ? '正在生成' : api.isAuthenticated ? '生成真实预测' : '生成 BP 情景'}
          </button>
        </div>
      </div>

      <div className="context-strip">
        <div className="context-event">
          <span className="competition-mark large">M</span>
          <div>
            <span>已记录赛事</span>
            <select
              className="context-event-select"
              aria-label="赛前赛事"
              value={selectedCompetitionId}
              onChange={(event) => selectCompetition(event.target.value)}
            >
              <option value="">请选择赛事</option>
              {availableCompetitions.map((competition) => (
                <option key={competition.id} value={competition.id}>
                  {competition.name}
                </option>
              ))}
            </select>
            <strong>
              {selectedCompetition
                ? `${selectedCompetitionTeamCount} 支确认队伍 · ${eventMatchupCandidates.length} 种可能对阵`
                : '先选择赛事，再选择当前对阵'}
            </strong>
          </div>
        </div>
        <div className="context-divider" />
        <div className="context-meta">
          <span>
            <Swords size={14} />{' '}
            {selectedCandidate
              ? `${selectedCandidate.teamA.short_name} vs ${selectedCandidate.teamB.short_name}`
              : '当前对阵待选择'}
          </span>
          <span>
            <Clock3 size={14} />{' '}
            {apiContext
              ? new Date(apiContext.match.scheduled_at).toLocaleString('zh-CN')
              : '从赛事候选对阵中选择'}
          </span>
          <span>
            <FileCheck2 size={14} />{' '}
            {apiContext?.match.rules_version ??
              (selectedCandidate ? '赛事候选 · 待生成规则' : '待选择规则')}
          </span>
        </div>
        <Tag tone={selectedCandidate ? 'positive' : 'warning'}>
          <StatusDot tone={selectedCandidate ? 'positive' : 'warning'} />{' '}
          {selectedCandidate
            ? '候选对阵就绪'
            : selectedCompetition
              ? '待选择对阵'
              : '待选择赛事'}
        </Tag>
      </div>

      {apiPrediction && (
        <Callout tone="info" title="真实 API 预测结果">
          prediction {apiPrediction.prediction_id.slice(0, 8)} · {apiPrediction.status} ·
          条件概率 {(Number(apiPrediction.probabilities.mean) * 100).toFixed(1)}% · 模型{' '}
          {apiPrediction.model_id.slice(0, 8)}
          {apiPrediction.warnings.length > 0
            ? ` · ${apiPrediction.warnings.join(' / ')}`
            : ''}
        </Callout>
      )}

      <section className="match-hero">
        <div className="match-hero-main">
          <div className="match-label">
            <span>当前对阵</span>
            <Tag tone="info">
              {apiContext
                ? `BO${apiContext.match.best_of}`
                : selectedCandidate
                  ? 'BO3 预案'
                  : '--'}
            </Tag>
          </div>
          <div className="matchup-row">
            <div className={`match-team ${actingTeam === 'A' ? 'is-acting' : ''}`}>
              <TeamMark
                initials={teamAInitials}
                accent={furia.accent}
                accentSoft={furia.accentSoft}
                size="lg"
              />
              <div>
                <strong>{teamAName}</strong>
                <span>{teamAFullName}</span>
              </div>
              {actingTeam === 'A' && <em>目标队伍</em>}
            </div>
            <div className="versus">
              <span>VS</span>
              <small>{apiContext ? `BO${apiContext.match.best_of}` : '--'}</small>
            </div>
            <div className={`match-team ${actingTeam === 'B' ? 'is-acting' : ''}`}>
              <TeamMark initials={teamBInitials} accent={g2.accent} accentSoft={g2.accentSoft} size="lg" />
              <div>
                <strong>{teamBName}</strong>
                <span>{teamBFullName}</span>
              </div>
              {actingTeam === 'B' && <em>目标队伍</em>}
            </div>
          </div>
          <div className="match-controls">
            <div>
              <span className="control-label">当前对阵</span>
              <select
                className="control-select"
                aria-label="当前对阵"
                value={apiContext ? `match:${apiContext.match.id}` : selectedCandidateId}
                disabled={!selectedCompetition}
                onChange={(event) => {
                  selectMatchupCandidate(event.target.value)
                }}
              >
                <option value="">
                  {selectedCompetition
                    ? eventMatchupCandidates.length
                      ? '请选择当前赛事中的可能对阵'
                      : '该赛事暂无确认队伍或可能对阵'
                    : '请先选择赛事'}
                </option>
                {matchupCandidateGroups.map((group) => (
                  <optgroup key={group.competition.id} label={group.competition.name}>
                    {group.candidates.map((candidate) => (
                      <option key={candidate.id} value={candidate.id}>
                        {candidate.teamA.short_name} vs {candidate.teamB.short_name}
                        {candidate.match
                          ? ` · BO${candidate.match.best_of}`
                          : ' · 可能对阵'}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
              <button
                className="icon-text"
                type="button"
                disabled={!canEdit}
                onClick={() => setPairOpen(true)}
              >
                新建任意对阵
              </button>
            </div>
            <div>
              <span className="control-label">目标队伍</span>
              <div className="segmented">
                <button
                  type="button"
                  className={actingTeam === 'A' ? 'active' : ''}
                  disabled={!selectedPair}
                  onClick={() => setActingTeam('A')}
                >
                  {teamAName}
                </button>
                <button
                  type="button"
                  className={actingTeam === 'B' ? 'active' : ''}
                  disabled={!selectedPair}
                  onClick={() => setActingTeam('B')}
                >
                  {teamBName}
                </button>
              </div>
            </div>
            <div>
              <span className="control-label">反应情景</span>
              <div className="segmented">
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
            <div>
              <span className="control-label">目标攻防</span>
              <div className="segmented">
                <button
                  type="button"
                  className={mapSide === 'attack' ? 'active' : ''}
                  onClick={() => setMapSide('attack')}
                >
                  进攻
                </button>
                <button
                  type="button"
                  className={mapSide === 'defense' ? 'active' : ''}
                  onClick={() => setMapSide('defense')}
                >
                  防守
                </button>
              </div>
            </div>
          </div>
        </div>
        <div className="match-hero-side">
          <div className="lock-orbit" aria-hidden="true">
            <div className="orbit-ring orbit-ring-one" />
            <div className="orbit-ring orbit-ring-two" />
            <div className="orbit-core">
              <Radar size={30} strokeWidth={1.45} />
            </div>
            <span className="orbit-node node-a" />
            <span className="orbit-node node-b" />
          </div>
          <div>
            <small>规则 / 地图池</small>
            <strong>
              {apiContext?.match.rules_version ??
                (selectedCandidate ? '候选对阵 · 待生成规则' : '待选择')}
            </strong>
            <span>
              {apiContext
                ? '规则绑定比赛 · 概率由服务端校验'
                : selectedCandidate
                  ? '选择候选对阵后加载赛事地图池与规则'
                  : '先从已记录赛事中加载可能对阵'}
            </span>
          </div>
        </div>
      </section>

      <div className="prematch-grid">
        <section className="panel map-panel">
          <SectionHeading
            title="地图条件概率"
            description={`${actingTeamName} 目标 · ${mapSide === 'attack' ? '进攻' : '防守'} · ${scenario}情景`}
            action={
              <Tag tone={scenario === '乐观' ? 'positive' : scenario === '悲观' ? 'warning' : 'neutral'}>
                {scenario}反应
              </Tag>
            }
          />
          <div className="map-table-head">
            <span>地图</span>
            <span>样本</span>
            <span>条件概率与 90% 区间</span>
            <span>结论</span>
          </div>
          <div className="map-list" role="group" aria-label="地图选择">
            {adjustedMaps.map((map) => {
              const active = selectedMapId === map.id
              return (
                <button
                  type="button"
                  key={map.id}
                  className={`map-row ${active ? 'active' : ''}`}
                  onClick={() => setSelectedMapId(map.id)}
                  aria-pressed={active}
                >
                  <span className="map-identity">
                    <span className="map-token" style={{ '--map-color': map.color } as React.CSSProperties}>
                      <Map size={14} />
                      {map.code}
                    </span>
                    <span>
                      <strong>{map.cnName}</strong>
                      <small>{map.name}</small>
                    </span>
                  </span>
                  <span className="sample-cell">
                    <strong>{map.sample}</strong>
                    <small>回合</small>
                  </span>
                  <span className="probability-cell">
                    <span className="prob-number">{(map.displayProbability * 100).toFixed(1)}%</span>
                    <span className="range-track">
                      <span
                        className="range-fill"
                        style={{
                          left: `${map.displayLow * 100}%`,
                          width: `${(map.displayHigh - map.displayLow) * 100}%`,
                          '--map-color': map.color,
                        } as React.CSSProperties}
                      />
                      <span
                        className="range-dot"
                        style={{ left: `${map.displayProbability * 100}%` }}
                      />
                    </span>
                    <small>
                      {Math.round(map.displayLow * 100)}–{Math.round(map.displayHigh * 100)}%
                    </small>
                  </span>
                  <span className="confidence-cell">
                    <ConfidenceBadge level={map.confidence} />
                    {map.confidence === '低' && <small>禁止高置信</small>}
                  </span>
                  <ChevronRight size={15} className="row-chevron" />
                </button>
              )
            })}
          </div>
          <div className="map-panel-foot">
            <span>
              <ShieldCheck size={14} />
              模型状态：
              {apiPrediction
                ? ` ${apiPrediction.status}`
                : api.isAuthenticated
                  ? ' 等待 API 预测'
                  : ' 合成夹具'}
            </span>
            <span>
              <RefreshCw size={14} />
              已重算 12 秒前
            </span>
            <span>seed · 42017</span>
          </div>
        </section>

        <aside className="decision-panel">
          <div className="decision-head">
            <div>
              <small>当前地图卡</small>
              <h2>{activeMap.cnName}</h2>
            </div>
            <span className="map-code-large">{activeMap.code}</span>
          </div>
          <div className="decision-main-prob">
            <strong>{(activeMap.displayProbability * 100).toFixed(1)}%</strong>
            <span>
              {actingTeamName} 条件胜率
              <small>
                90% CI {Math.round(activeMap.displayLow * 100)}–{Math.round(activeMap.displayHigh * 100)}%
              </small>
            </span>
          </div>
          <div className="mini-metrics">
            <Metric
              label="系列赛期望"
              value={expectedSeriesWin.toFixed(1)}
              suffix="%"
              tone="positive"
            />
            <Metric
              label="10% 分位"
              value={expectedSeriesP10.toFixed(1)}
              suffix="%"
              hint="保守结果"
            />
            <Metric
              label="区间宽度"
              value={expectedSeriesWidth.toFixed(1)}
              suffix="pp"
              hint={apiSeriesSimulation ? `${apiSeriesSimulation.simulations} 次模拟` : '中等不确定'}
              tone="warning"
            />
          </div>
          <div className="decision-chart-title">
            <span>BP 阶段胜率投影</span>
            <Tag tone="neutral">4 / 7</Tag>
          </div>
          {apiSeriesSimulation ? (
            <div className="api-series-result">
              <KeyValue
                label="P10"
                value={`${(apiSeriesSimulation.p10 * 100).toFixed(1)}%`}
              />
              <KeyValue
                label="Upper 90"
                value={`${(apiSeriesSimulation.upper_90 * 100).toFixed(1)}%`}
              />
              <KeyValue
                label="seed"
                value={String(apiSeriesSimulation.seed)}
                mono
              />
            </div>
          ) : (
            <SeriesProjectionChart dark />
          )}
          <Callout tone="warning" title="解释边界">
            {activeMap.note} 当前输出是条件概率与证据，不是最终选图裁决。
          </Callout>
          <button className="button button-light button-full" type="button" onClick={() => navigate('bp-table')}>
            进入逐步 BP 演练
            <ArrowRight size={15} />
          </button>
        </aside>
      </div>

      <div className="prematch-lower">
        <section className="panel evidence-panel">
          <SectionHeading
            title="证据与数据闸门"
            description="每项概率都可追溯到赛事、规则版本、模型和样本。"
            action={
              <button className="icon-text" type="button" onClick={() => navigate('snapshots')}>
                打开证据包 <ChevronRight size={14} />
              </button>
            }
          />
          {api.isAuthenticated ? (
            <div className="evidence-stack">
              <div className="evidence-item">
                <span className="evidence-icon">
                  <FileCheck2 size={15} />
                </span>
                <div>
                  <strong>赛事候选对阵范围</strong>
                  <span>
                    {selectedCompetition
                      ? `${selectedCompetition.name} · ${selectedCompetitionTeamCount} 队 · ${eventMatchupCandidates.length} 种可能对阵`
                      : '尚未选择已记录赛事'}
                  </span>
                </div>
                <Tag tone={selectedCompetition ? 'positive' : 'warning'}>
                  {selectedCompetition ? '已加载' : '未选择'}
                </Tag>
              </div>
              <div className="evidence-item">
                <span className="evidence-icon warning">
                  <CircleAlert size={15} />
                </span>
                <div>
                  <strong>质量报告与官方规则</strong>
                  <span>API 当前不提供完整率报告或官方规则签字，仅可作探索</span>
                </div>
                <Tag tone="warning">未验收</Tag>
              </div>
              <div className="evidence-item">
                <span className="evidence-icon warning">
                  <CircleAlert size={15} />
                </span>
                <div>
                  <strong>模型状态</strong>
                  <span>
                    {apiPrediction?.status ?? '尚未生成预测'} ·{' '}
                    {apiPrediction?.warnings.join(' / ') || '等待 API 警告'}
                  </span>
                </div>
                <Tag tone="warning">fallback</Tag>
              </div>
            </div>
          ) : (
            <>
              <div className="evidence-metrics">
            <div>
              <Progress value={DEMO_MATCH.completeness} label="数据完整率" />
              <span className="evidence-note">高于 95% 发布门槛</span>
            </div>
            <div>
              <Progress value={100} label="规则合法路径" />
              <span className="evidence-note">17 / 17 已验证</span>
            </div>
            <div>
              <Progress value={87.6} label="近 30 日校准覆盖" tone="warning" />
              <span className="evidence-note">中风险 · 需保留反例</span>
            </div>
              </div>
              <div className="evidence-stack">
            <div className="evidence-item">
              <span className="evidence-icon">
                <Check size={15} />
              </span>
              <div>
                <strong>参赛队名单 100% 对账</strong>
                <span>competition_teams · 8 / 8 · revision 2841</span>
              </div>
              <Tag tone="positive">通过</Tag>
            </div>
            <div className="evidence-item">
              <span className="evidence-icon warning">
                <CircleAlert size={15} />
              </span>
              <div>
                <strong>Skyscraper 低频样本</strong>
                <span>74 回合 · 区间跨 23–48% · 模型处于 fallback</span>
              </div>
              <Tag tone="warning">需复核</Tag>
            </div>
            <div className="evidence-item">
              <span className="evidence-icon">
                <FileCheck2 size={15} />
              </span>
              <div>
                <strong>官方规则版本已核验</strong>
                <span>{DEMO_MATCH.rulesVersion} · {DEMO_MATCH.mapPoolVersion}</span>
              </div>
              <Tag tone="positive">有效</Tag>
            </div>
              </div>
            </>
          )}
        </section>

        <section className="panel response-panel">
          <SectionHeading
            title="对手反应分布"
            description={
              apiVetoPrediction
                ? '最近一次 veto API 返回的合法地图动作分布。'
                : `${teamBName} 在当前状态下最可能触发的后续动作。`
            }
            action={
              <Tag tone={apiVetoPrediction ? 'positive' : 'info'}>
                {apiVetoPrediction ? 'veto API' : '合成演示'}
              </Tag>
            }
          />
          <div className="response-chart">
            {responseRows.map((item) => (
              <div className="response-row" key={item.label}>
                <span>{item.label}</span>
                <div className="response-track">
                  <span style={{ width: `${item.value * 100}%`, background: item.tone }} />
                </div>
                <strong>{Math.round(item.value * 100)}%</strong>
              </div>
            ))}
          </div>
          <div className="response-foot">
            <Swords size={15} />
            <span>
              主路径与次路径差 <strong>{responseGap.toFixed(1)}pp</strong>
              {apiVetoPrediction
                ? `；合法动作已归一，模型 ${apiVetoPrediction.model_id.slice(0, 8)}。`
                : '，高于当前区间误差，可区分。'}
            </span>
          </div>
        </section>
      </div>

      <div className="snapshot-footline">
        <span>赛事 {selectedCompetition?.name ?? '未选择'}</span>
        <span>模型 {apiPrediction?.model_id ?? '未生成'}</span>
        <span>
          规则{' '}
          {apiContext?.match.rules_version ??
            (selectedCandidate ? '待生成' : '未选择')}
        </span>
        <span>
          候选对阵 {selectedCompetition ? eventMatchupCandidates.length : 0} 组
        </span>
        <span>{apiPrediction ? '预测结果已生成' : '等待生成预测'}</span>
      </div>
      <Modal
        open={pairOpen}
        title="新建任意两队对比"
        description="从全局队伍库选择双方；赛事规则由所选赛事确定。"
        onClose={() => setPairOpen(false)}
        footer={
          <>
            <button className="button button-secondary" type="button" onClick={() => setPairOpen(false)}>
              取消
            </button>
            <button
              className="button button-primary"
              type="button"
              disabled={
                pairBusy ||
                !pairCompetitionId ||
                !pairTeamA ||
                !pairTeamB ||
                pairTeamA === pairTeamB
              }
              onClick={() => void createPair()}
            >
              {pairBusy ? <RefreshCw size={15} className="spin" /> : <Sparkles size={15} />}
              创建对比上下文
            </button>
          </>
        }
      >
        <div className="form-stack">
          <label className="field-block">
            <span>所属赛事</span>
            <select
              aria-label="所属赛事"
              value={pairCompetitionId}
              onChange={(event) => setPairCompetitionId(event.target.value)}
            >
              <option value="">请选择赛事</option>
              {availableCompetitions.map((competition) => (
                <option key={competition.id} value={competition.id}>
                  {competition.name}
                </option>
              ))}
            </select>
          </label>
          <div className="form-grid">
            <label className="field-block">
              <span>Team A</span>
              <select
                aria-label="Team A"
                value={pairTeamA}
                onChange={(event) => {
                  const nextTeam = event.target.value
                  setPairTeamA(nextTeam)
                  if (pairTeamB === nextTeam) setPairTeamB('')
                }}
              >
                <option value="">请选择全局队伍</option>
                {availableTeams.map((team) => (
                  <option key={team.id} value={team.id}>{team.short_name} · {team.name}</option>
                ))}
              </select>
            </label>
            <label className="field-block">
              <span>Team B</span>
              <select
                aria-label="Team B"
                value={pairTeamB}
                onChange={(event) => setPairTeamB(event.target.value)}
              >
                <option value="">请选择全局队伍</option>
                {availableTeams.filter((team) => team.id !== pairTeamA).map((team) => (
                  <option key={team.id} value={team.id}>{team.short_name} · {team.name}</option>
                ))}
              </select>
            </label>
          </div>
          <label className="field-block">
            <span>赛制</span>
            <select
              value={pairBestOf}
              onChange={(event) =>
                setPairBestOf(Number(event.target.value) as 1 | 3 | 5)
              }
            >
              <option value={1}>BO1</option>
              <option value={3}>BO3</option>
              <option value={5}>BO5</option>
            </select>
          </label>
          <Callout tone="info" title="数据边界">
            当前仅合成规则可用；创建后仍需检查 fallback、样本量与数据截止。
          </Callout>
        </div>
      </Modal>
    </div>
  )
}

function unorderedPairKey(leftTeamId: string, rightTeamId: string) {
  return [leftTeamId, rightTeamId].sort().join(':')
}
