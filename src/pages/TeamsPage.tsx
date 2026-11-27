import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ArrowRight,
  BookOpen,
  CalendarDays,
  Check,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  Database,
  FileSpreadsheet,
  Filter,
  LoaderCircle,
  Map,
  Plus,
  Search,
  Settings2,
  ShieldCheck,
  Swords,
  Upload,
  Users,
} from 'lucide-react'
import { MAP_STATS, TEAMS } from '../data'
import type { PageId, Role, Team } from '../types'
import { useApiSession } from '../api/ApiSession'
import {
  addCompetitionTeam,
  autoImportCompetitionTeams,
  createCompetition,
  createCompetitionMapPool,
  createGlobalTeam,
  createMatch,
  deleteCompetition,
  deleteTeam,
  fetchCapabilities,
  fetchCompetitions,
  fetchCompetitionTeams,
  fetchMapPools,
  fetchMatches,
  fetchModels,
  fetchTeams,
  createTeamModelScope,
  importCompetitionTeamsFile,
  request,
  replaceCurrentRoster,
  subscribeIngestJob,
  updateTeam,
} from '../api/client'
import type {
  ApiCapabilities,
  ApiCompetition,
  ApiIngestJobEvent,
  ApiManualImportResult,
  ApiMapPool,
  ApiMatch,
  ApiModelRun,
  ApiTeamProfile,
} from '../api/types'
import { Modal } from '../components/Modal'
import {
  Callout,
  KeyValue,
  Progress,
  SectionHeading,
  StatusDot,
  Tag,
  TeamMark,
} from '../components/ui'

export function TeamsPage({
  role,
  navigate,
  notify,
}: {
  role: Role
  navigate: (page: PageId, options?: { teamId?: string }) => void
  notify: (message: string, tone?: 'default' | 'warning') => void
}) {
  const api = useApiSession()
  const canEdit = role === 'analyst' || role === 'admin'
  const [selectedId, setSelectedId] = useState('furia')
  const [activeSection, setActiveSection] = useState<'library' | 'competitions'>('library')
  const [search, setSearch] = useState('')
  const [region, setRegion] = useState('全部')
  const [participantScope, setParticipantScope] = useState<'all' | 'event'>('all')
  const [apiTeams, setApiTeams] = useState<Team[]>([])
  const [apiCompetitions, setApiCompetitions] = useState<ApiCompetition[]>([])
  const [apiCompetition, setApiCompetition] = useState<ApiCompetition | null>(null)
  const [participantCompetitionId, setParticipantCompetitionId] = useState('')
  const [competitionTeamIds, setCompetitionTeamIds] = useState<Set<string>>(new Set())
  const [competitionTeamCount, setCompetitionTeamCount] = useState(0)
  const [apiLoading, setApiLoading] = useState(false)
  const [apiError, setApiError] = useState('')
  const [manageOpen, setManageOpen] = useState(false)
  const [teamNameDraft, setTeamNameDraft] = useState('')
  const [teamShortDraft, setTeamShortDraft] = useState('')
  const [teamRegionDraft, setTeamRegionDraft] = useState('')
  const [teamAliasesDraft, setTeamAliasesDraft] = useState('')
  const [teamEpochDraft, setTeamEpochDraft] = useState('')
  const [playerDrafts, setPlayerDrafts] = useState(['', '', '', '', ''])
  const [coachDraft, setCoachDraft] = useState('')
  const [analystsDraft, setAnalystsDraft] = useState('')
  const [savingTeam, setSavingTeam] = useState(false)
  const [sourceModels, setSourceModels] = useState<ApiModelRun[]>([])
  const [scopeSourceId, setScopeSourceId] = useState('')

  const applyApiData = useCallback(
    (
      competitions: ApiCompetition[],
      profiles: ApiTeamProfile[],
      relationCount: number,
      participantIds: Set<string>,
    ) => {
      const mapped = mapTeamProfiles(profiles)
      setApiCompetitions(competitions)
      setParticipantCompetitionId((current) => {
        const nextId =
          competitions.some((competition) => competition.id === current)
            ? current
            : competitions[0]?.id ?? ''
        setApiCompetition(
          competitions.find((competition) => competition.id === nextId) ??
            competitions[0] ??
            null,
        )
        return nextId
      })
      setCompetitionTeamCount(relationCount)
      setCompetitionTeamIds(participantIds)
      setApiTeams(mapped)
      setSelectedId((current) =>
        mapped.some((team) => team.id === current)
          ? current
          : mapped[0]?.id ?? 'furia',
      )
    },
    [],
  )

  const loadApiData = useCallback(async () => {
    const competitions = await fetchCompetitions()
    const competition = competitions[0]
    const [relations, teams, models] = await Promise.all([
      competition
        ? fetchCompetitionTeams(competition.id)
        : Promise.resolve([]),
      fetchTeams(),
      fetchModels(),
    ])
    const confirmedIds = new Set(
      relations
        .filter((relation) => relation.confirmed)
        .map((relation) => relation.team_id),
    )
    const profiles = await Promise.all(
      teams.map((team) =>
        request<ApiTeamProfile>(`/api/v1/teams/${team.id}/profile`),
      ),
    )
    return {
      competitions,
      profiles,
      relationCount: confirmedIds.size,
      participantIds: confirmedIds,
      models,
    }
  }, [])

  useEffect(() => {
    if (!api.isAuthenticated) {
      setApiTeams([])
      setApiCompetitions([])
      setApiCompetition(null)
      return
    }
    let cancelled = false
    const load = async () => {
      setApiLoading(true)
      setApiError('')
      try {
        const data = await loadApiData()
        if (cancelled) return
        applyApiData(
          data.competitions,
          data.profiles,
          data.relationCount,
          data.participantIds,
        )
        setSourceModels(data.models)
        setScopeSourceId((current) => current || data.models[0]?.id || '')
      } catch (error) {
        if (!cancelled) {
          setApiError(error instanceof Error ? error.message : 'API 数据加载失败')
        }
      } finally {
        if (!cancelled) setApiLoading(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [api.isAuthenticated, applyApiData, loadApiData])

  const displayTeams = apiTeams.length > 0 ? apiTeams : TEAMS
  const selected = displayTeams.find((team) => team.id === selectedId) ?? displayTeams[0]
  const filtered = useMemo(
    () =>
      displayTeams.filter((team) => {
        const searchMatch =
          !search ||
          team.name.toLowerCase().includes(search.toLowerCase()) ||
          team.shortName.toLowerCase().includes(search.toLowerCase())
        const participantMatch =
          participantScope === 'all' || competitionTeamIds.has(team.id)
        return (
          searchMatch &&
          participantMatch &&
          (region === '全部' || team.region === region)
        )
      }),
    [competitionTeamIds, displayTeams, participantScope, region, search],
  )

  const filterByCompetition = async (competitionId: string) => {
    setParticipantCompetitionId(competitionId)
    setParticipantScope('event')
    const competition =
      apiCompetitions.find((item) => item.id === competitionId) ?? null
    setApiCompetition(competition)
    setApiLoading(true)
    try {
      const relations = await fetchCompetitionTeams(competitionId)
      const ids = new Set(
        relations
          .filter((relation) => relation.confirmed)
          .map((relation) => relation.team_id),
      )
      setCompetitionTeamIds(ids)
      setCompetitionTeamCount(ids.size)
    } finally {
      setApiLoading(false)
    }
  }

  const openTeamManagement = () => {
    setTeamNameDraft(selected.name)
    setTeamShortDraft(selected.shortName)
    setTeamRegionDraft(selected.region)
    setTeamAliasesDraft((selected.aliases ?? []).join(', '))
    setTeamEpochDraft(selected.epoch)
    setPlayerDrafts(
      Array.from({ length: 5 }, (_, index) => selected.roster[index] ?? ''),
    )
    setCoachDraft(
      selected.staff?.find((member) => member.role === 'coach')?.displayName ?? '',
    )
    setAnalystsDraft(
      (selected.staff ?? [])
        .filter((member) => member.role === 'analyst')
        .map((member) => member.displayName)
        .join(', '),
    )
    setManageOpen(true)
  }

  const saveTeamProfile = async () => {
    if (!api.isAuthenticated || !canEdit) return
    setSavingTeam(true)
    try {
      await updateTeam(selected.id, {
        name: teamNameDraft.trim(),
        short_name: teamShortDraft.trim(),
        region: teamRegionDraft.trim(),
        aliases: teamAliasesDraft
          .split(',')
          .map((item) => item.trim())
          .filter(Boolean),
        default_style_epoch: teamEpochDraft.trim(),
      })
      const data = await loadApiData()
      applyApiData(
        data.competitions,
        data.profiles,
        data.relationCount,
        data.participantIds,
      )
      setSourceModels(data.models)
      notify(`${teamShortDraft.trim()} 队伍档案已更新`)
    } catch (error) {
      notify(
        error instanceof Error ? error.message : '队伍档案更新失败',
        'warning',
      )
    } finally {
      setSavingTeam(false)
    }
  }

  const saveCurrentRoster = async () => {
    const players = playerDrafts.map((player) => player.trim())
    if (
      !api.isAuthenticated ||
      !canEdit ||
      players.some((player) => !player) ||
      new Set(players.map((player) => player.toLocaleLowerCase())).size !== 5
    ) {
      notify('现役名单必须填写 5 位不重复选手', 'warning')
      return
    }
    setSavingTeam(true)
    try {
      const staff: Array<{ display_name: string; role: 'coach' | 'analyst' }> = []
      if (coachDraft.trim()) {
        staff.push({ display_name: coachDraft.trim(), role: 'coach' })
      }
      analystsDraft
        .split(',')
        .map((name) => name.trim())
        .filter(Boolean)
        .forEach((display_name) => {
          staff.push({ display_name, role: 'analyst' })
        })
      await replaceCurrentRoster(selected.id, {
        players,
        staff,
        effective_from: new Date().toISOString().slice(0, 10),
      })
      const data = await loadApiData()
      applyApiData(
        data.competitions,
        data.profiles,
        data.relationCount,
        data.participantIds,
      )
      setSourceModels(data.models)
      notify(`${selected.shortName} 的现役五人名单与赛训组已更新`)
    } catch (error) {
      notify(
        error instanceof Error ? error.message : '现役名单更新失败',
        'warning',
      )
    } finally {
      setSavingTeam(false)
    }
  }

  const saveTeamModelScope = async () => {
    if (!api.isAuthenticated || !canEdit || !scopeSourceId) return
    setSavingTeam(true)
    try {
      await createTeamModelScope(selected.id, {
        source_model_run_id: scopeSourceId,
        style_epoch: teamEpochDraft.trim() || null,
        reason: 'Create isolated team-scoped model candidate.',
      })
      const data = await loadApiData()
      applyApiData(
        data.competitions,
        data.profiles,
        data.relationCount,
        data.participantIds,
      )
      setSourceModels(data.models)
      notify(`${selected.shortName} 已创建独立 model scope 候选`)
    } catch (error) {
      notify(
        error instanceof Error ? error.message : '队伍模型范围创建失败',
        'warning',
      )
    } finally {
      setSavingTeam(false)
    }
  }

  const archiveSelectedTeam = async () => {
    if (
      !api.isAuthenticated ||
      !canEdit ||
      !window.confirm(
        `删除全局队伍“${selected.name}”？队伍会从全局库隐藏，历史比赛与审计保留。`,
      )
    ) {
      return
    }
    setSavingTeam(true)
    try {
      await deleteTeam(selected.id)
      const data = await loadApiData()
      applyApiData(
        data.competitions,
        data.profiles,
        data.relationCount,
        data.participantIds,
      )
      setSourceModels(data.models)
      notify(`${selected.shortName} 已从全局队伍库删除`)
    } catch (error) {
      notify(error instanceof Error ? error.message : '队伍删除失败', 'warning')
    } finally {
      setSavingTeam(false)
    }
  }

  if (activeSection === 'competitions') {
    return (
      <CompetitionAdminPage
        role={role}
        notify={notify}
        onBack={() => {
          setActiveSection('library')
          void loadApiData().then((data) =>
            applyApiData(
              data.competitions,
              data.profiles,
              data.relationCount,
              data.participantIds,
            ),
          )
        }}
      />
    )
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="title-line">
            <h1>赛事队伍库</h1>
            <Tag tone={apiTeams.length ? 'info' : 'positive'}>
              <StatusDot tone="positive" /> {apiTeams.length ? `${apiTeams.length} 支全局队伍` : '8 / 8 合成对账'}
            </Tag>
          </div>
          <p>这里维护所有可参赛战队；具体赛事参赛关系仅用于筛选和比赛校验，不改变全局队伍身份。</p>
        </div>
        <div className="page-actions">
          <button className="button button-secondary" type="button" onClick={() => navigate('snapshots')}>
            <Database size={15} /> 查看来源快照
          </button>
          <button
            className="button button-secondary"
            type="button"
            onClick={() => setActiveSection('competitions')}
          >
            <Settings2 size={15} /> 赛事与参赛名单
          </button>
        </div>
      </div>

      <div className="competition-tabs" role="tablist" aria-label="赛事队伍库子项目">
        <button className="active" type="button" role="tab" aria-selected="true">
          <Users size={15} /> 全局队伍库
        </button>
        <button
          type="button"
          role="tab"
          aria-selected="false"
          onClick={() => setActiveSection('competitions')}
        >
          <CalendarDays size={15} /> 赛事与参赛名单
        </button>
      </div>

      <div className="competition-band">
        <div className="competition-crest">M</div>
        <div>
          <span>{apiCompetition?.name ?? 'BLAST R6 Major · Stage 2'}</span>
          <strong>全局 {displayTeams.length} 队 · 当前赛事 {competitionTeamCount} 队</strong>
        </div>
        <div className="competition-bin">
          <span>参赛关系</span>
          <strong>
            {apiTeams.length
              ? `${competitionTeamCount} / ${apiTeams.length} 全局队伍`
              : '100% 对账'}
          </strong>
        </div>
        <div className="competition-bin">
          <span>版本</span>
          <strong>{apiCompetition ? 'API 实时' : 'COMP-2841'}</strong>
        </div>
        <div className="competition-bin">
          <span>数据截止</span>
          <strong>{apiCompetition ? '实时' : '11-22 18:00'}</strong>
        </div>
        <Tag tone="info">competition_teams</Tag>
      </div>

      <div className="team-layout">
        <section className="panel team-library">
          <div className="table-toolbar">
            <SectionHeading
              title="全局队伍"
              description={
                apiError
                  ? `API 加载失败：${apiError}`
                  : apiLoading
                    ? '正在读取 FastAPI 队伍档案…'
                    : apiTeams.length
                      ? '默认显示所有手动记录的全局队伍，可按指定赛事参赛关系筛选。'
                      : '当前为明确标记的离线合成夹具。'
              }
            />
            <div className="toolbar-controls">
              <label className="search-box">
                <Search size={15} />
                <input
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="搜索队伍"
                  aria-label="搜索队伍"
                />
              </label>
              <label className="filter-select">
                <Filter size={14} />
                <select
                  value={participantScope}
                  onChange={(event) =>
                    setParticipantScope(event.target.value as 'all' | 'event')
                  }
                  aria-label="参赛关系筛选"
                >
                  <option value="all">全部全局队伍</option>
                  <option value="event">按指定赛事参赛队</option>
                </select>
              </label>
              {participantScope === 'event' && (
                <label className="filter-select">
                  <CalendarDays size={14} />
                  <select
                    value={participantCompetitionId}
                    onChange={(event) => void filterByCompetition(event.target.value)}
                    aria-label="筛选赛事"
                  >
                    {apiCompetitions.map((competition) => (
                      <option key={competition.id} value={competition.id}>
                        {competition.name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className="filter-select">
                <Filter size={14} />
                <select value={region} onChange={(event) => setRegion(event.target.value)}>
                  <option>全部</option>
                  {[...new Set(displayTeams.map((team) => team.region))]
                    .sort()
                    .map((regionName) => (
                      <option key={regionName}>{regionName}</option>
                    ))}
                </select>
              </label>
            </div>
          </div>
          <div className="table-wrap">
            <table className="data-table team-table">
              <thead>
                <tr>
                  <th>队伍</th>
                  <th>五人名单</th>
                  <th>数据覆盖</th>
                  <th>Veto / 战术</th>
                  <th>模型范围</th>
                  <th aria-label="详情" />
                </tr>
              </thead>
              <tbody>
                {filtered.map((team) => (
                  <tr
                    key={team.id}
                    className={selected.id === team.id ? 'selected' : ''}
                    onClick={() => setSelectedId(team.id)}
                  >
                    <td>
                      <div className="team-cell">
                        <TeamMark
                          initials={team.initials}
                          accent={team.accent}
                          accentSoft={team.accentSoft}
                          size="sm"
                        />
                        <div>
                          <strong>{team.shortName}</strong>
                          <span>{team.region}</span>
                        </div>
                      </div>
                    </td>
                    <td>
                      <div className="roster-dots">
                        {team.roster.slice(0, 5).map((player) => (
                          <span key={player} title={player}>{player.slice(0, 1)}</span>
                        ))}
                      </div>
                    </td>
                    <td>
                      <div className="coverage-cell">
                        <strong>{team.coverage || '—'}</strong>
                        {team.coverage > 0 && <Progress value={team.coverage} compact />}
                      </div>
                    </td>
                    <td>
                      <span className="sample-pair">
                        <strong>{team.vetoSamples}</strong> / {team.tacticSamples}
                      </span>
                    </td>
                    <td>
                      <Tag tone={team.modelScope === 'team' ? 'positive' : 'warning'}>
                        {team.modelScope === 'team' ? '专属模型' : 'Fallback'}
                      </Tag>
                    </td>
                    <td><ChevronRight size={15} className="muted-icon" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="table-foot">
            <span>没有永久 team_a / team_b 字段；比赛上下文在加载时生成。</span>
            <Tag tone="neutral">display-only</Tag>
          </div>
        </section>

        <aside className="team-profile">
          <div className="profile-hero" style={{ '--team-accent': selected.accent, '--team-soft': selected.accentSoft } as React.CSSProperties}>
            <div className="profile-grid" aria-hidden="true" />
            <TeamMark
              initials={selected.initials}
              accent={selected.accent}
              accentSoft={selected.accentSoft}
              size="lg"
            />
            <div className="profile-title">
              <span>{selected.region} · {selected.epoch}</span>
              <h2>{selected.name}</h2>
              <small>更新于 {selected.lastUpdated}</small>
            </div>
            <Tag tone={selected.modelScope === 'team' ? 'positive' : 'warning'}>
              {selected.modelScope === 'team' ? 'team scope' : 'no_model · fallback'}
            </Tag>
          </div>

          <div className="profile-roster">
            <span className="profile-section-label">当前五人名单</span>
            <div className="roster-chips">
              {selected.roster.map((player) => <span key={player}>{player}</span>)}
            </div>
            <span className="profile-section-label staff-label">赛训组</span>
            <div className="staff-chips">
              {(selected.staff ?? []).length > 0 ? (
                selected.staff?.map((member) => (
                  <span key={`${member.role}-${member.displayName}`}>
                    <b>{member.role === 'coach' ? '教练' : '分析师'}</b>
                    {member.displayName}
                  </span>
                ))
              ) : (
                <span className="muted">尚未录入</span>
              )}
            </div>
          </div>

          <div className="profile-stats">
            <div>
              <span>数据覆盖</span>
              <strong>{selected.coverage ? `${selected.coverage}%` : '待评估'}</strong>
            </div>
            <div><span>Veto 样本</span><strong>{selected.vetoSamples}</strong></div>
            <div><span>战术记录</span><strong>{selected.tacticSamples}</strong></div>
          </div>

          <div className="profile-section">
            <div className="profile-section-head">
              <span className="profile-section-label">地图攻防轮廓</span>
              <Map size={14} />
            </div>
            {apiTeams.length ? (
              <div className="api-profile-note">
                API 档案仅展示实际观测记录数；地图×攻防概率必须在赛前预测中按数据快照计算。
              </div>
            ) : (
              <div className="profile-map-list">
                {MAP_STATS.slice(0, 5).map((map, index) => {
                  const value = Math.max(
                    36,
                    Math.min(68, Math.round(map.probability * 100 + (selected.id === 'g2' ? 4 : 0) - index)),
                  )
                  return (
                    <div key={map.id}>
                      <span>{map.cnName}</span>
                      <div><i style={{ width: `${value}%`, background: map.color }} /></div>
                      <strong>{value}%</strong>
                    </div>
                  )
                })}
              </div>
            )}
          </div>

          <div className="profile-section">
            <div className="profile-section-head">
              <span className="profile-section-label">已知优势</span>
              <Swords size={14} />
            </div>
            <ul className="strength-list">
              {selected.strengths.map((strength) => (
                <li key={strength}><Check size={13} /> {strength}</li>
              ))}
            </ul>
          </div>

          {selected.modelScope === 'fallback' && (
            <Callout tone="warning" title="专属模型不可用">
              当前只显示全局基线与历史频次；正式 BP 包必须标记 fallback。
            </Callout>
          )}

          <div className="profile-actions">
            <button
              className="button button-primary button-full"
              type="button"
              onClick={() => {
                notify(`已将 ${selected.shortName} 载入对阵上下文`)
                navigate('pre-match', { teamId: selected.id })
              }}
            >
              载入赛前工作台 <ArrowRight size={15} />
            </button>
            <button
              className="button button-secondary button-full"
              type="button"
              onClick={() => navigate('tactics', { teamId: selected.id })}
            >
              <BookOpen size={15} /> 打开独立战术库
            </button>
            <button
              className="button button-ghost button-full"
              type="button"
              disabled={!canEdit || !api.isAuthenticated}
              onClick={openTeamManagement}
            >
              <Users size={15} /> 维护档案与名单
            </button>
            <button
              className="button button-danger-outline button-full"
              type="button"
              disabled={!canEdit || !api.isAuthenticated || savingTeam}
              onClick={() => void archiveSelectedTeam()}
            >
              删除全局队伍
            </button>
          </div>
        </aside>
      </div>

      <section className="panel team-context-strip">
        <div>
          <span className="context-strip-icon"><ShieldCheck size={19} /></span>
          <div>
            <strong>对称建模检查</strong>
            <span>team_a、team_b、acting_team_id 均来自当前比赛状态，不进入全局 teams 身份。</span>
          </div>
        </div>
        <div className="context-checks">
          <Tag tone="positive"><Check size={12} /> 无永久己方标签</Tag>
          <Tag tone="positive"><Check size={12} /> 每队独立数据源</Tag>
          <Tag tone="warning"><CircleAlert size={12} /> 3 队处于 fallback</Tag>
        </div>
      </section>

      <Modal
        open={manageOpen}
        title="维护队伍档案"
        description="修改会追加审计记录；名单变更保留时间区间，不覆盖历史。"
        onClose={() => setManageOpen(false)}
        footer={
          <>
            <button className="button button-secondary" type="button" onClick={() => setManageOpen(false)}>
              关闭
            </button>
            <button
              className="button button-primary"
              type="button"
              disabled={savingTeam || !teamNameDraft.trim() || !teamShortDraft.trim()}
              onClick={() => void saveTeamProfile()}
            >
              {savingTeam ? <LoaderCircle size={15} className="spin" /> : <Check size={15} />}
              保存档案
            </button>
          </>
        }
      >
        <div className="form-stack">
          <div className="form-grid">
            <label className="field-block">
              <span>队伍名称</span>
              <input value={teamNameDraft} onChange={(event) => setTeamNameDraft(event.target.value)} />
            </label>
            <label className="field-block">
              <span>队伍简称</span>
              <input value={teamShortDraft} onChange={(event) => setTeamShortDraft(event.target.value)} />
            </label>
            <label className="field-block">
              <span>地区</span>
              <input value={teamRegionDraft} onChange={(event) => setTeamRegionDraft(event.target.value)} />
            </label>
            <label className="field-block">
              <span>style_epoch</span>
              <input value={teamEpochDraft} onChange={(event) => setTeamEpochDraft(event.target.value)} />
            </label>
          </div>
          <label className="field-block">
            <span>别名（逗号分隔）</span>
            <input
              value={teamAliasesDraft}
              onChange={(event) => setTeamAliasesDraft(event.target.value)}
            />
          </label>
          <div className="field-block">
            <span>现役 5 位选手</span>
            <div className="current-roster-grid">
              {playerDrafts.map((player, index) => (
                <label key={index} className="field-block">
                  <small>选手 {index + 1}</small>
                  <input
                    value={player}
                    onChange={(event) =>
                      setPlayerDrafts((current) =>
                        current.map((item, itemIndex) =>
                          itemIndex === index ? event.target.value : item,
                        ),
                      )
                    }
                    placeholder="player_handle"
                  />
                </label>
              ))}
            </div>
            {new Set(
              playerDrafts
                .map((player) => player.trim().toLocaleLowerCase())
                .filter(Boolean),
            ).size !== 5 && (
              <small className="field-invalid">需要 5 位非空且不重复的现役选手</small>
            )}
          </div>
          <div className="form-grid">
            <label className="field-block">
              <span>主教练（可选 1 人）</span>
              <input
                value={coachDraft}
                onChange={(event) => setCoachDraft(event.target.value)}
                placeholder="coach name"
              />
            </label>
            <label className="field-block">
              <span>分析师（多人逗号分隔）</span>
              <input
                value={analystsDraft}
                onChange={(event) => setAnalystsDraft(event.target.value)}
                placeholder="analyst A, analyst B"
              />
            </label>
          </div>
          <button
            className="button button-secondary"
            type="button"
            disabled={savingTeam}
            onClick={() => void saveCurrentRoster()}
          >
            更新现役名单与赛训组
          </button>
          <div className="form-grid">
            <label className="field-block">
              <span>源模型制品</span>
              <select
                value={scopeSourceId}
                onChange={(event) => setScopeSourceId(event.target.value)}
              >
                {sourceModels.map((model) => (
                  <option key={model.id} value={model.id}>
                    {model.model_type} · {model.version} · {model.status}
                  </option>
                ))}
              </select>
            </label>
            <div className="field-block">
              <span>独立 model scope</span>
              <button
                className="button button-secondary"
                type="button"
                disabled={savingTeam || !scopeSourceId}
                onClick={() => void saveTeamModelScope()}
              >
                创建队伍专属候选
              </button>
            </div>
          </div>
          <Callout tone="info" title="不可变边界">
            名单更新只改变全局队伍档案和后续新战术的默认阵容；已有战术记录不会被修改。
          </Callout>
        </div>
      </Modal>
    </div>
  )
}

function CompetitionAdminPage({
  role,
  notify,
  onBack,
}: {
  role: Role
  notify: (message: string, tone?: 'default' | 'warning') => void
  onBack: () => void
}) {
  const api = useApiSession()
  const canEdit = role === 'analyst' || role === 'admin'
  const defaultMapPool =
    'bank, border, chalet, clubhouse, fortress, kafe-dostoyevsky, lair, nighthaven-labs, villa'
  const [competitions, setCompetitions] = useState<ApiCompetition[]>([])
  const [teams, setTeams] = useState<Array<{ id: string; name: string; short_name: string; region: string }>>([])
  const [selectedCompetitionId, setSelectedCompetitionId] = useState('')
  const [participantIds, setParticipantIds] = useState<Set<string>>(new Set())
  const [matches, setMatches] = useState<ApiMatch[]>([])
  const [mapPools, setMapPools] = useState<ApiMapPool[]>([])
  const [capabilities, setCapabilities] = useState<ApiCapabilities | null>(null)
  const [loading, setLoading] = useState(false)
  const [pageError, setPageError] = useState('')
  const [busy, setBusy] = useState(false)
  const [importOpen, setImportOpen] = useState(false)
  const [importFile, setImportFile] = useState<File | null>(null)
  const [importPreview, setImportPreview] = useState<ApiManualImportResult | null>(null)
  const [importResult, setImportResult] = useState<ApiManualImportResult | null>(null)
  const [importing, setImporting] = useState(false)
  const [importError, setImportError] = useState('')
  const [liveJobStatus, setLiveJobStatus] = useState('')

  const [newCompetitionOpen, setNewCompetitionOpen] = useState(false)
  const [mapPoolOpen, setMapPoolOpen] = useState(false)
  const [mapPoolDraft, setMapPoolDraft] = useState(defaultMapPool)
  const [mapPoolVersionDraft, setMapPoolVersionDraft] = useState('MAP-POOL-EVENT-v2')
  const [competitionName, setCompetitionName] = useState('')
  const [competitionSlug, setCompetitionSlug] = useState('')
  const [competitionStage, setCompetitionStage] = useState('Group Stage')
  const [competitionRegion, setCompetitionRegion] = useState('International')
  const [competitionStart, setCompetitionStart] = useState('')
  const [competitionEnd, setCompetitionEnd] = useState('')
  const [competitionMaps, setCompetitionMaps] = useState(defaultMapPool)
  const [competitionMapVersion, setCompetitionMapVersion] = useState('MAP-POOL-EVENT-v1')

  const [participantOpen, setParticipantOpen] = useState(false)
  const [participantDrafts, setParticipantDrafts] = useState<Set<string>>(new Set())
  const [newTeamOpen, setNewTeamOpen] = useState(false)
  const [newTeamName, setNewTeamName] = useState('')
  const [newTeamShort, setNewTeamShort] = useState('')
  const [newTeamRegion, setNewTeamRegion] = useState('International')

  const [matchOpen, setMatchOpen] = useState(false)
  const [matchTeamA, setMatchTeamA] = useState('')
  const [matchTeamB, setMatchTeamB] = useState('')
  const [matchScheduledAt, setMatchScheduledAt] = useState('')
  const [matchBestOf, setMatchBestOf] = useState<1 | 3 | 5>(3)
  const [matchStage, setMatchStage] = useState('Playoffs')
  const [matchExternalRef, setMatchExternalRef] = useState('')
  const [matchMaps, setMatchMaps] = useState<Set<string>>(new Set())

  const selectedCompetition =
    competitions.find((competition) => competition.id === selectedCompetitionId) ?? null
  const eventMapPool = mapPools[0] ?? null
  const participants = teams.filter((team) => participantIds.has(team.id))
  const availableParticipants = teams.filter((team) => !participantIds.has(team.id))
  const autoRosterConfigured = capabilities?.liquipedia_api_configured === true

  const loadBase = async (preferredCompetitionId?: string) => {
    const [competitionRows, teamRows, capabilityRow] = await Promise.all([
      fetchCompetitions(),
      fetchTeams(),
      fetchCapabilities(),
    ])
    setCompetitions(competitionRows)
    setTeams(teamRows)
    setCapabilities(capabilityRow)
    const nextId =
      preferredCompetitionId ??
      (competitionRows.some((item) => item.id === selectedCompetitionId)
        ? selectedCompetitionId
        : competitionRows[0]?.id ?? '')
    setSelectedCompetitionId(nextId)
  }

  const loadCompetition = async (competitionId: string) => {
    if (!competitionId) {
      setParticipantIds(new Set())
      setMatches([])
      setMapPools([])
      return
    }
    const [relations, matchRows, poolRows] = await Promise.all([
      fetchCompetitionTeams(competitionId),
      fetchMatches(competitionId),
      fetchMapPools(competitionId),
    ])
    setParticipantIds(
      new Set(
        relations
          .filter((relation) => relation.confirmed)
          .map((relation) => relation.team_id),
      ),
    )
    setMatches(matchRows)
    setMapPools(poolRows)
  }

  useEffect(() => {
    if (!api.isAuthenticated) {
      setCompetitions([])
      setTeams([])
      return
    }
    let cancelled = false
    setLoading(true)
    setPageError('')
    void loadBase()
      .catch((error) => {
        if (!cancelled) {
          setPageError(error instanceof Error ? error.message : '赛事管理数据加载失败')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // Initial load only; competition changes are handled by the next effect.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api.isAuthenticated])

  useEffect(() => {
    if (!api.isAuthenticated || !selectedCompetitionId) return
    let cancelled = false
    setLoading(true)
    setPageError('')
    void loadCompetition(selectedCompetitionId)
      .catch((error) => {
        if (!cancelled) {
          setPageError(error instanceof Error ? error.message : '赛事参赛关系加载失败')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api.isAuthenticated, selectedCompetitionId])

  useEffect(() => {
    if (!eventMapPool) {
      setMatchMaps(new Set())
      return
    }
    setMatchMaps(new Set(eventMapPool.maps))
  }, [eventMapPool])

  const saveMapPool = async () => {
    if (!canEdit || !selectedCompetitionId) return
    const maps = splitMapList(mapPoolDraft)
    if (![7, 9].includes(maps.length) || new Set(maps).size !== maps.length) {
      notify('赛事地图池必须是 7 张或 9 张唯一地图', 'warning')
      return
    }
    setBusy(true)
    try {
      await createCompetitionMapPool(selectedCompetitionId, {
        version: mapPoolVersionDraft.trim(),
        maps,
        active_from: new Date().toISOString(),
      })
      await loadCompetition(selectedCompetitionId)
      setMapPoolOpen(false)
      notify(`赛事地图池已更新为 ${maps.length} 图新版本`)
    } catch (error) {
      notify(error instanceof Error ? error.message : '地图池更新失败', 'warning')
    } finally {
      setBusy(false)
    }
  }

  const previewRosterImport = async () => {
    if (!importFile || !selectedCompetitionId) return
    setImporting(true)
    setImportError('')
    setImportPreview(null)
    setImportResult(null)
    try {
      const result = await importCompetitionTeamsFile(
        selectedCompetitionId,
        importFile,
        false,
      )
      setImportPreview(result)
      notify(
        result.failure_count
          ? `预检完成：${result.success_count} 行可用，${result.failure_count} 行需修正`
          : `预检完成：${result.success_count} 行可提交`,
        result.failure_count ? 'warning' : 'default',
      )
    } catch (error) {
      setImportError(error instanceof Error ? error.message : '赛事名单预检失败')
    } finally {
      setImporting(false)
    }
  }

  const commitRosterImport = async () => {
    if (!importFile || !selectedCompetitionId || !importPreview || importPreview.failure_count) {
      return
    }
    setImporting(true)
    setImportError('')
    setLiveJobStatus('queued')
    try {
      const result = await importCompetitionTeamsFile(
        selectedCompetitionId,
        importFile,
        true,
      )
      setImportResult(result)
      if (['succeeded', 'partial', 'failed', 'dead_letter'].includes(result.status)) {
        setLiveJobStatus(result.status)
      } else {
        await subscribeIngestJob(result.job_id, (event: ApiIngestJobEvent) => {
          setLiveJobStatus(event.status)
        })
      }
      await loadCompetition(selectedCompetitionId)
      notify(
        result.status === 'succeeded'
          ? `赛事参赛名单已提交：${result.success_count} 支队伍`
          : `名单提交结果为 ${result.status}`,
        result.status === 'succeeded' ? 'default' : 'warning',
      )
    } catch (error) {
      setImportError(error instanceof Error ? error.message : '赛事名单提交失败')
    } finally {
      setImporting(false)
    }
  }

  const closeRosterImport = () => {
    setImportOpen(false)
    setImportFile(null)
    setImportPreview(null)
    setImportResult(null)
    setImportError('')
    setLiveJobStatus('')
  }

  const archiveCompetition = async () => {
    if (
      !canEdit ||
      !selectedCompetition ||
      !window.confirm(
        `删除赛事“${selectedCompetition.name}”？赛事将从列表隐藏，历史比赛和审计保留。`,
      )
    ) {
      return
    }
    setBusy(true)
    try {
      await deleteCompetition(selectedCompetition.id)
      await loadBase()
      notify(`${selectedCompetition.name} 已删除`)
    } catch (error) {
      notify(error instanceof Error ? error.message : '赛事删除失败', 'warning')
    } finally {
      setBusy(false)
    }
  }

  const createEvent = async () => {
    if (!canEdit) return
    const maps = splitMapList(competitionMaps)
    if (![7, 9].includes(maps.length) || new Set(maps).size !== maps.length) {
      notify('赛事地图池必须包含 7 张或 9 张唯一地图', 'warning')
      return
    }
    setBusy(true)
    try {
      const created = await createCompetition({
        slug: competitionSlug.trim(),
        name: competitionName.trim(),
        stage: competitionStage.trim() || null,
        region: competitionRegion.trim() || null,
        starts_at: competitionStart ? new Date(competitionStart).toISOString() : null,
        ends_at: competitionEnd ? new Date(competitionEnd).toISOString() : null,
        map_pool: maps,
        map_pool_version: competitionMapVersion.trim(),
      })
      await loadBase(created.id)
      setSelectedCompetitionId(created.id)
      setNewCompetitionOpen(false)
      setCompetitionName('')
      setCompetitionSlug('')
      notify(`${created.name} 已创建，并生成 ${maps.length} 图赛事池与人工确认快照`)
    } catch (error) {
      notify(error instanceof Error ? error.message : '赛事创建失败', 'warning')
    } finally {
      setBusy(false)
    }
  }

  const createTeam = async () => {
    if (!canEdit || !newTeamName.trim() || !newTeamShort.trim()) return
    setBusy(true)
    try {
      const created = await createGlobalTeam({
        name: newTeamName.trim(),
        short_name: newTeamShort.trim(),
        region: newTeamRegion.trim(),
        aliases: [],
      })
      await loadBase(selectedCompetitionId)
      setParticipantDrafts((current) => new Set(current).add(created.id))
      setNewTeamOpen(false)
      setNewTeamName('')
      setNewTeamShort('')
      notify(`${created.short_name} 已加入全局队伍库，可继续加入当前赛事`)
    } catch (error) {
      notify(error instanceof Error ? error.message : '队伍创建失败', 'warning')
    } finally {
      setBusy(false)
    }
  }

  const addParticipants = async () => {
    if (!canEdit || !selectedCompetitionId || participantDrafts.size === 0) return
    setBusy(true)
    try {
      for (const teamId of participantDrafts) {
        await addCompetitionTeam(selectedCompetitionId, teamId, true)
      }
      await loadCompetition(selectedCompetitionId)
      setParticipantOpen(false)
      setParticipantDrafts(new Set())
      notify(`已手动加入 ${participantDrafts.size} 支赛事参赛队`)
    } catch (error) {
      notify(error instanceof Error ? error.message : '参赛队添加失败', 'warning')
    } finally {
      setBusy(false)
    }
  }

  const autoCreateRoster = async () => {
    if (!selectedCompetitionId || !autoRosterConfigured) return
    setBusy(true)
    try {
      const result = await autoImportCompetitionTeams(selectedCompetitionId)
      notify(`Liquipedia 名单任务已创建：${String(result.job_id ?? '已提交')}`)
    } catch (error) {
      notify(error instanceof Error ? error.message : '自动名单创建失败', 'warning')
    } finally {
      setBusy(false)
    }
  }

  const createEventMatch = async () => {
    if (
      !canEdit ||
      !selectedCompetitionId ||
      !eventMapPool ||
      !eventMapPool.source_snapshot_id ||
      !matchTeamA ||
      !matchTeamB ||
      matchTeamA === matchTeamB
    ) {
      notify('请选择不同参赛队并确认赛事地图池与快照', 'warning')
      return
    }
    const selectedMaps = [...matchMaps]
    if (![7, 9].includes(selectedMaps.length)) {
      notify('单场比赛必须选择 7 张或 9 张地图', 'warning')
      return
    }
    setBusy(true)
    try {
      const created = await createMatch({
        competition_id: selectedCompetitionId,
        team_a_id: matchTeamA,
        team_b_id: matchTeamB,
        scheduled_at: new Date(matchScheduledAt || Date.now()).toISOString(),
        best_of: matchBestOf,
        rules_version:
          selectedMaps.length === 9
            ? `BO${matchBestOf}-v2.2-nine-map`
            : `BO${matchBestOf}-v2.1-alpha`,
        map_pool_version_id: eventMapPool.id,
        data_snapshot_id: eventMapPool.source_snapshot_id,
        stage: matchStage.trim() || null,
        external_ref: matchExternalRef.trim() || null,
        match_maps: selectedMaps,
      })
      setMatches((current) => [created, ...current])
      setMatchOpen(false)
      notify(`比赛已创建：${teamLabel(matchTeamA)} vs ${teamLabel(matchTeamB)}`)
    } catch (error) {
      notify(error instanceof Error ? error.message : '比赛创建失败', 'warning')
    } finally {
      setBusy(false)
    }
  }

  const teamLabel = (teamId: string) =>
    teams.find((team) => team.id === teamId)?.short_name ?? teamId.slice(0, 8)

  const toggleParticipantDraft = (teamId: string) => {
    setParticipantDrafts((current) => {
      const next = new Set(current)
      if (next.has(teamId)) next.delete(teamId)
      else next.add(teamId)
      return next
    })
  }

  const toggleMatchMap = (mapId: string) => {
    setMatchMaps((current) => {
      const next = new Set(current)
      if (next.has(mapId)) next.delete(mapId)
      else if (next.size < 9) next.add(mapId)
      else notify('单场比赛最多选择 9 张地图', 'warning')
      return next
    })
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="title-line">
            <h1>赛事与参赛名单</h1>
            <Tag tone="info">赛事队伍库子项目</Tag>
          </div>
          <p>全局战队保持独立；每个赛事维护自己的 7/9 图地图池，分析师可随时创建新版本。</p>
        </div>
        <div className="page-actions">
          <button className="button button-secondary" type="button" onClick={onBack}>
            返回全局队伍库
          </button>
          <button
            className="button button-secondary"
            type="button"
            disabled={!canEdit || !selectedCompetitionId || busy}
            onClick={() => {
              setImportOpen(true)
              setImportError('')
            }}
          >
            <Upload size={15} /> 导入赛事参赛名单
          </button>
          <button
            className="button button-danger-outline"
            type="button"
            disabled={!canEdit || !selectedCompetitionId || busy}
            onClick={() => void archiveCompetition()}
          >
            删除赛事
          </button>
          <button
            className="button button-primary"
            type="button"
            disabled={!canEdit || busy}
            onClick={() => setNewCompetitionOpen(true)}
          >
            <Plus size={15} /> 新建赛事
          </button>
        </div>
      </div>

      <div className="competition-tabs" role="tablist" aria-label="赛事队伍库子项目">
        <button type="button" role="tab" aria-selected="false" onClick={onBack}>
          <Users size={15} /> 全局队伍库
        </button>
        <button className="active" type="button" role="tab" aria-selected="true">
          <CalendarDays size={15} /> 赛事与参赛名单
        </button>
      </div>

      {pageError && <Callout tone="danger" title="赛事管理加载失败">{pageError}</Callout>}

      <section className="panel competition-admin-panel">
        <div className="table-toolbar">
          <SectionHeading
            title="赛事选择"
            description="参赛名单只作为当前赛事筛选；比赛必须选择赛事参赛队。"
          />
          <label className="filter-select competition-select">
            <CalendarDays size={14} />
            <select
              value={selectedCompetitionId}
              onChange={(event) => setSelectedCompetitionId(event.target.value)}
            >
              {competitions.map((competition) => (
                <option key={competition.id} value={competition.id}>
                  {competition.name}
                </option>
              ))}
            </select>
          </label>
          <button
            className="button button-secondary button-small"
            type="button"
            disabled={!canEdit || !selectedCompetitionId || busy}
            onClick={() => {
              setMapPoolDraft((eventMapPool?.maps ?? splitMapList(defaultMapPool)).join(', '))
              setMapPoolVersionDraft(
                `${eventMapPool?.version ?? 'MAP-POOL-EVENT'}-v${mapPools.length + 1}`,
              )
              setMapPoolOpen(true)
            }}
          >
            <Map size={14} /> 修改赛事地图池
          </button>
        </div>
        <div className="competition-admin-grid">
          <div>
            <span>当前赛事</span>
            <strong>{selectedCompetition?.name ?? (loading ? '加载中…' : '尚未创建赛事')}</strong>
            <small>{selectedCompetition?.stage ?? 'Stage 未设置'} · {selectedCompetition?.region ?? 'Region 未设置'}</small>
          </div>
          <div>
            <span>全局队伍</span>
            <strong>{teams.length}</strong>
            <small>所有可参赛战队</small>
          </div>
          <div>
            <span>赛事参赛队</span>
            <strong>{participants.length}</strong>
            <small>competition_teams</small>
          </div>
          <div>
            <span>赛事地图池</span>
            <strong>{eventMapPool?.maps.length ?? 0} 图</strong>
            <small>{eventMapPool?.version ?? '未初始化'}</small>
          </div>
          <div>
            <span>已建比赛</span>
            <strong>{matches.length}</strong>
            <small>含外部引用</small>
          </div>
        </div>
      </section>

      <div className="competition-admin-columns">
        <section className="panel">
          <SectionHeading
            title="赛事参赛名单"
            action={<Tag tone="info">{participants.length} 队</Tag>}
          />
          <div className="inline-actions competition-admin-actions">
            <button
              className="button button-secondary button-small"
              type="button"
              disabled={!canEdit || !selectedCompetitionId || availableParticipants.length === 0}
              onClick={() => {
                setParticipantDrafts(new Set())
                setParticipantOpen(true)
              }}
            >
              <Plus size={14} /> 手动加入队伍
            </button>
            <button
              className="button button-ghost button-small"
              type="button"
              disabled={!canEdit || busy}
              onClick={() => setNewTeamOpen(true)}
            >
              新建全局队伍
            </button>
            <button
              className="button button-ghost button-small"
              type="button"
              disabled={!autoRosterConfigured || busy}
              title={
                autoRosterConfigured
                  ? '从已配置的 Liquipedia API 创建赛事名单'
                  : 'Liquipedia API URL/Key 尚未配置'
              }
              onClick={() => void autoCreateRoster()}
            >
              Liquipedia 自动名单
            </button>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>队伍</th><th>地区</th><th>全局身份</th><th>赛事关系</th></tr></thead>
              <tbody>
                {participants.map((team) => (
                  <tr key={team.id}>
                    <td><strong>{team.short_name}</strong><span className="table-subline">{team.name}</span></td>
                    <td>{team.region}</td>
                    <td><Tag tone="neutral">全局队伍</Tag></td>
                    <td><Tag tone="positive">confirmed</Tag></td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!participants.length && (
              <div className="empty-state compact-empty">
                <p>当前赛事尚无参赛队。手动加入或创建新的全局队伍。</p>
              </div>
            )}
          </div>
        </section>

        <section className="panel">
          <SectionHeading
            title="比赛记录"
            action={
              <button
                className="button button-primary button-small"
                type="button"
                disabled={!canEdit || participants.length < 2 || !eventMapPool}
                onClick={() => {
                  setMatchTeamA(participants[0]?.id ?? '')
                  setMatchTeamB(participants[1]?.id ?? '')
                  setMatchScheduledAt(new Date().toISOString().slice(0, 16))
                  setMatchExternalRef('')
                  setMatchOpen(true)
                }}
              >
                <Plus size={14} /> 新建比赛
              </button>
            }
          />
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>对阵</th><th>时间</th><th>BO</th><th>外部引用</th></tr></thead>
              <tbody>
                {matches.map((match) => (
                  <tr key={match.id}>
                    <td>{teamLabel(match.team_a_id)} vs {teamLabel(match.team_b_id)}</td>
                    <td className="mono">{formatShortDate(match.scheduled_at)}</td>
                    <td>BO{match.best_of}</td>
                    <td className="mono">{match.external_ref ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!matches.length && (
              <div className="empty-state compact-empty">
                <p>选择两支赛事参赛队后即可创建比赛。</p>
              </div>
            )}
          </div>
        </section>
      </div>

      <Modal
        open={importOpen}
        title="导入赛事参赛名单"
        description="仅向当前赛事写入 competition_teams；全局队伍档案仍由全局队伍库维护。"
        onClose={closeRosterImport}
        footer={
          <>
            <button className="button button-secondary" type="button" onClick={closeRosterImport}>
              关闭
            </button>
            <button
              className="button button-secondary"
              type="button"
              disabled={!importFile || importing}
              onClick={() => void previewRosterImport()}
            >
              {importing ? <LoaderCircle size={15} className="spin" /> : <Search size={15} />}
              预检文件
            </button>
            <button
              className="button button-primary"
              type="button"
              disabled={
                importing ||
                !importPreview ||
                importPreview.failure_count > 0 ||
                !importPreview.success_count
              }
              onClick={() => void commitRosterImport()}
            >
              {importing ? <LoaderCircle size={15} className="spin" /> : <Upload size={15} />}
              提交赛事关系
            </button>
          </>
        }
      >
        <div className="form-stack">
          <div className="summary-row">
            <div>
              <strong>{selectedCompetition?.name ?? '未加载赛事'}</strong>
              <span>competition_id · {selectedCompetitionId.slice(0, 8)}</span>
            </div>
            <Tag tone="info">competition_teams</Tag>
          </div>
          <label className="field-block">
            <span>CSV / XLSX 文件（≤ 5 MB）</span>
            <input
              type="file"
              accept=".csv,.xlsx"
              onChange={(event) => {
                setImportFile(event.target.files?.[0] ?? null)
                setImportPreview(null)
                setImportResult(null)
                setImportError('')
              }}
            />
          </label>
          <div className="inline-actions">
            <button
              className="button button-ghost button-small"
              type="button"
              onClick={() =>
                downloadTextFile(
                  'competition-teams-template.csv',
                  'team_name,team_short_name,region,aliases,confirmed\nExample Esports,EXE,Europe,Example|EX,true\n',
                )
              }
            >
              <FileSpreadsheet size={14} /> 下载 CSV 模板
            </button>
            <span>新队伍会同时进入全局队伍库；已有队伍只增加赛事关系。</span>
          </div>
          {importPreview && (
            <Callout
              tone={importPreview.failure_count ? 'warning' : 'positive'}
              title="预检结果"
            >
              {importPreview.new_count} 新增、{importPreview.update_count} 更新、
              {importPreview.conflict_count} 冲突、{importPreview.error_count} 错误。
            </Callout>
          )}
          {importResult && (
            <Callout tone="positive" title="赛事名单提交完成">
              <CircleCheck size={15} /> {importResult.success_count} 支队伍已写入当前赛事
              {liveJobStatus ? ` · ${liveJobStatus}` : ''}
            </Callout>
          )}
          {importError && <Callout tone="danger" title="导入失败">{importError}</Callout>}
        </div>
      </Modal>

      <Modal
        open={newCompetitionOpen}
        title="新建赛事"
        description="创建赛事时同时建立可自定义的 7/9 图赛事池和人工确认快照，随后可加入参赛队。"
        size="lg"
        onClose={() => setNewCompetitionOpen(false)}
        footer={
          <>
            <button className="button button-secondary" type="button" onClick={() => setNewCompetitionOpen(false)}>取消</button>
            <button
              className="button button-primary"
              type="button"
              disabled={busy || !competitionName.trim() || !competitionSlug.trim()}
              onClick={() => void createEvent()}
            >
              创建赛事
            </button>
          </>
        }
      >
        <div className="form-stack">
          <div className="form-grid">
            <label className="field-block"><span>赛事名称</span><input value={competitionName} onChange={(event) => setCompetitionName(event.target.value)} /></label>
            <label className="field-block"><span>slug</span><input value={competitionSlug} onChange={(event) => setCompetitionSlug(event.target.value)} placeholder="blast-major-2027" /></label>
            <label className="field-block"><span>阶段</span><input value={competitionStage} onChange={(event) => setCompetitionStage(event.target.value)} /></label>
            <label className="field-block"><span>地区</span><input value={competitionRegion} onChange={(event) => setCompetitionRegion(event.target.value)} /></label>
            <label className="field-block"><span>开始时间</span><input type="datetime-local" value={competitionStart} onChange={(event) => setCompetitionStart(event.target.value)} /></label>
            <label className="field-block"><span>结束时间</span><input type="datetime-local" value={competitionEnd} onChange={(event) => setCompetitionEnd(event.target.value)} /></label>
          </div>
          <label className="field-block"><span>赛事地图池版本</span><input value={competitionMapVersion} onChange={(event) => setCompetitionMapVersion(event.target.value)} /></label>
          <label className="field-block">
            <span>赛事地图池（7 或 9 张，逗号分隔）</span>
            <textarea rows={3} value={competitionMaps} onChange={(event) => setCompetitionMaps(event.target.value)} />
          </label>
          <Callout tone="info" title="赛事池与单场工作池">
            新建赛事默认 9 图，也可改为 7 图；创建比赛时从赛事池选择 7 图或 9 图作为该场 BP 工作池。
          </Callout>
        </div>
      </Modal>

      <Modal
        open={participantOpen}
        title="手动加入参赛队伍"
        description="只能从全局队伍库中勾选；参赛关系不会复制或创建另一支队伍。"
        onClose={() => setParticipantOpen(false)}
        footer={
          <>
            <button className="button button-secondary" type="button" onClick={() => setParticipantOpen(false)}>取消</button>
            <button className="button button-primary" type="button" disabled={busy || !participantDrafts.size} onClick={() => void addParticipants()}>
              加入 {participantDrafts.size} 支队伍
            </button>
          </>
        }
      >
        <div className="form-stack participant-picker">
          {availableParticipants.map((team) => (
            <label key={team.id} className="checkbox-field">
              <input
                type="checkbox"
                checked={participantDrafts.has(team.id)}
                onChange={() => toggleParticipantDraft(team.id)}
              />
              <span><strong>{team.short_name}</strong> · {team.name} · {team.region}</span>
            </label>
          ))}
          {!availableParticipants.length && <Callout tone="info" title="全局队伍均已在当前赛事中">可先创建新的全局队伍。</Callout>}
        </div>
      </Modal>

      <Modal
        open={newTeamOpen}
        title="新建全局队伍"
        description="先加入所有可参赛战队库；创建后可继续手动加入具体赛事。"
        onClose={() => setNewTeamOpen(false)}
        footer={
          <>
            <button className="button button-secondary" type="button" onClick={() => setNewTeamOpen(false)}>取消</button>
            <button className="button button-primary" type="button" disabled={busy || !newTeamName.trim() || !newTeamShort.trim()} onClick={() => void createTeam()}>
              创建全局队伍
            </button>
          </>
        }
      >
        <div className="form-stack">
          <div className="form-grid">
            <label className="field-block"><span>队伍名称</span><input value={newTeamName} onChange={(event) => setNewTeamName(event.target.value)} /></label>
            <label className="field-block"><span>简称</span><input value={newTeamShort} onChange={(event) => setNewTeamShort(event.target.value)} /></label>
            <label className="field-block"><span>地区</span><input value={newTeamRegion} onChange={(event) => setNewTeamRegion(event.target.value)} /></label>
          </div>
        </div>
      </Modal>

      <Modal
        open={matchOpen}
        title="新建比赛"
        description="比赛双方必须是当前赛事已确认参赛队；从赛事地图池选择本场 7 图或 9 图。"
        size="lg"
        onClose={() => setMatchOpen(false)}
        footer={
          <>
            <button className="button button-secondary" type="button" onClick={() => setMatchOpen(false)}>取消</button>
            <button className="button button-primary" type="button" disabled={busy || ![7, 9].includes(matchMaps.size)} onClick={() => void createEventMatch()}>
              创建比赛
            </button>
          </>
        }
      >
        <div className="form-stack">
          <div className="form-grid">
            <label className="field-block">
              <span>队伍 A</span>
              <select value={matchTeamA} onChange={(event) => setMatchTeamA(event.target.value)}>
                {participants.map((team) => <option key={team.id} value={team.id}>{team.short_name}</option>)}
              </select>
            </label>
            <label className="field-block">
              <span>队伍 B</span>
              <select value={matchTeamB} onChange={(event) => setMatchTeamB(event.target.value)}>
                {participants.map((team) => <option key={team.id} value={team.id}>{team.short_name}</option>)}
              </select>
            </label>
            <label className="field-block"><span>比赛时间</span><input type="datetime-local" value={matchScheduledAt} onChange={(event) => setMatchScheduledAt(event.target.value)} /></label>
            <label className="field-block">
              <span>赛制</span>
              <select value={matchBestOf} onChange={(event) => setMatchBestOf(Number(event.target.value) as 1 | 3 | 5)}>
                <option value={1}>BO1</option><option value={3}>BO3</option><option value={5}>BO5</option>
              </select>
            </label>
            <label className="field-block"><span>阶段</span><input value={matchStage} onChange={(event) => setMatchStage(event.target.value)} /></label>
            <label className="field-block"><span>外部引用（可选）</span><input value={matchExternalRef} onChange={(event) => setMatchExternalRef(event.target.value)} placeholder="r6tv:9115" /></label>
          </div>
          <div className="field-block">
            <span>本场工作池（已选 {matchMaps.size}）</span>
            <div className="map-checkbox-grid">
              {eventMapPool?.maps.map((mapId) => (
                <label key={mapId} className="checkbox-field">
                  <input type="checkbox" checked={matchMaps.has(mapId)} onChange={() => toggleMatchMap(mapId)} />
                  <span>{mapId}</span>
                </label>
              ))}
            </div>
            <small>可选择 7 图或 9 图；9 图将使用 v2.2-nine-map 规则。</small>
          </div>
        </div>
      </Modal>

      <Modal
        open={mapPoolOpen}
        title="修改赛事地图池"
        description="提交新版本而不覆盖历史；后续比赛使用新版本，历史比赛保持原地图池。"
        onClose={() => setMapPoolOpen(false)}
        footer={
          <>
            <button className="button button-secondary" type="button" onClick={() => setMapPoolOpen(false)}>
              取消
            </button>
            <button
              className="button button-primary"
              type="button"
              disabled={busy || !mapPoolVersionDraft.trim()}
              onClick={() => void saveMapPool()}
            >
              保存新版本
            </button>
          </>
        }
      >
        <div className="form-stack">
          <label className="field-block">
            <span>地图池版本</span>
            <input
              value={mapPoolVersionDraft}
              onChange={(event) => setMapPoolVersionDraft(event.target.value)}
            />
          </label>
          <label className="field-block">
            <span>地图列表（7 或 9 张，逗号分隔）</span>
            <textarea
              rows={4}
              value={mapPoolDraft}
              onChange={(event) => setMapPoolDraft(event.target.value)}
            />
          </label>
          <Callout tone="info" title="版本化">
            本次修改会生成人工确认快照和新 MapPoolVersion；不会改动已创建比赛的地图池。
          </Callout>
        </div>
      </Modal>
    </div>
  )
}

function splitMapList(value: string) {
  return value
    .split(/[\n,;；]+/)
    .map((item) => item.trim())
    .filter(Boolean)
}

function formatShortDate(value: string) {
  return new Date(value).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

function mapTeamProfiles(profiles: ApiTeamProfile[]): Team[] {
  const accents = [
    '#f4d14c',
    '#ff665d',
    '#8b9cff',
    '#73c6ff',
    '#ff9a57',
    '#83d6b2',
    '#d6b7ff',
    '#f49fbc',
  ]
  return profiles.map((profile, index) => ({
    id: profile.team.id,
    shortName: profile.team.short_name,
    name: profile.team.name,
    region: profile.team.region,
    aliases: profile.team.aliases,
    initials: profile.team.short_name.slice(0, 2).toUpperCase(),
    accent: accents[index % accents.length],
    accentSoft: '#1f2630',
    roster:
      profile.active_roster.length > 0
        ? profile.active_roster.map((player) => player.player_handle)
        : ['待补充名单'],
    staff: profile.staff.map((member) => ({
      displayName: member.display_name,
      role: member.role,
    })),
    coverage: 0,
    vetoSamples: profile.veto_sample_count,
    tacticSamples: profile.tactic_record_count,
    modelScope: profile.model_scope,
    epoch: profile.team.default_style_epoch,
    lastUpdated: 'API 实时读取',
    strengths:
      profile.top_tactic_types.length > 0
        ? profile.top_tactic_types.map((item) => item.tactic_type)
        : ['暂无已审核战术'],
  }))
}

function downloadTextFile(filename: string, content: string) {
  const blob = new Blob([content], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  URL.revokeObjectURL(url)
}
