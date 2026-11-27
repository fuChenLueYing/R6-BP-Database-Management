import { useEffect, useMemo, useState } from 'react'
import {
  Ban,
  BookOpenCheck,
  Check,
  ChevronRight,
  CircleCheck,
  CircleDot,
  FileSpreadsheet,
  FileVideo,
  Filter,
  LoaderCircle,
  MapPin,
  Plus,
  Search,
  SlidersHorizontal,
  Sparkles,
  Tags,
  Trash2,
  Upload,
  UserCheck,
} from 'lucide-react'
import { MAP_STATS, TACTICS, TEAMS } from '../data'
import type { Role, TacticRecord, Team } from '../types'
import { useApiSession } from '../api/ApiSession'
import {
  addTacticEvidence,
  createTactic,
  createTacticTaxonomy,
  deleteTacticTaxonomy,
  fetchTacticDetail,
  fetchTactics,
  fetchTaxonomies,
  fetchTeamProfile,
  fetchTeams,
  importTacticsFile,
  reviewTactic,
  searchTacticEvidence,
  subscribeIngestJob,
  updateTactic,
  updateTacticTaxonomy,
} from '../api/client'
import type {
  ApiIngestJobEvent,
  ApiManualImportResult,
  ApiTactic,
  ApiTaxonomy,
  ApiTeam,
} from '../api/types'
import { Modal } from '../components/Modal'
import {
  Callout,
  KeyValue,
  SectionHeading,
  StatusDot,
  Tag,
  TeamMark,
} from '../components/ui'

export function TacticsPage({
  role,
  notify,
  initialTeamId,
}: {
  role: Role
  notify: (message: string, tone?: 'default' | 'warning') => void
  initialTeamId?: string
}) {
  const api = useApiSession()
  const canEdit = role === 'analyst' || role === 'admin'
  const [records, setRecords] = useState(TACTICS)
  const [search, setSearch] = useState('')
  const [teamFilter, setTeamFilter] = useState('全部')
  const [mapFilter, setMapFilter] = useState('全部')
  const [banFilter, setBanFilter] = useState('')
  const [reviewFilter, setReviewFilter] = useState('全部')
  const [selectedId, setSelectedId] = useState(TACTICS[0].id)
  const [addOpen, setAddOpen] = useState(false)
  const [editOpen, setEditOpen] = useState(false)
  const [apiMode, setApiMode] = useState(false)
  const [apiTeams, setApiTeams] = useState<ApiTeam[]>([])
  const [teamRosters, setTeamRosters] = useState<Record<string, string[]>>({})
  const [taxonomies, setTaxonomies] = useState<ApiTaxonomy[]>([])
  const [taxonomyOpen, setTaxonomyOpen] = useState(false)
  const [taxonomyEditingId, setTaxonomyEditingId] = useState('')
  const [taxonomyCode, setTaxonomyCode] = useState('')
  const [taxonomyLabel, setTaxonomyLabel] = useState('')
  const [taxonomyDescription, setTaxonomyDescription] = useState('')
  const [taxonomyBusy, setTaxonomyBusy] = useState(false)
  const [evidenceText, setEvidenceText] = useState('VOD 02:18:44 · 证据帧 4 张')
  const [evidenceTime, setEvidenceTime] = useState('02:18:44')
  const [evidenceUri, setEvidenceUri] = useState('')
  const [evidenceTranscript, setEvidenceTranscript] = useState('')
  const [evidenceSeconds, setEvidenceSeconds] = useState('')
  const [evidenceObservedAt, setEvidenceObservedAt] = useState('')
  const [evidenceType, setEvidenceType] = useState<
    'vod' | 'screenshot' | 'annotation' | 'transcript'
  >('vod')
  const [addingEvidence, setAddingEvidence] = useState(false)
  const [similarEvidence, setSimilarEvidence] = useState<
    Array<Record<string, unknown>>
  >([])
  const [importOpen, setImportOpen] = useState(false)
  const [importFile, setImportFile] = useState<File | null>(null)
  const [importPreview, setImportPreview] = useState<ApiManualImportResult | null>(null)
  const [importResult, setImportResult] = useState<ApiManualImportResult | null>(null)
  const [importing, setImporting] = useState(false)
  const [importError, setImportError] = useState('')
  const [liveJobStatus, setLiveJobStatus] = useState('')

  useEffect(() => {
    if (!api.isAuthenticated) {
      setApiMode(false)
      setRecords(TACTICS)
      setSelectedId(TACTICS[0].id)
      return
    }
    let cancelled = false
    const load = async () => {
      try {
        const [tactics, teams, taxonomyRows] = await Promise.all([
          fetchTactics(),
          fetchTeams(),
          fetchTaxonomies(),
        ])
        const teamProfiles = await Promise.all(
          teams.map((team) => fetchTeamProfile(team.id)),
        )
        if (cancelled) return
        const mapped = tactics.map((record) => mapApiTactic(record, teams))
        setApiTeams(teams)
        setTaxonomies(taxonomyRows)
        setTeamRosters(
          Object.fromEntries(
            teamProfiles.map((profile) => [
              profile.team.id,
              profile.active_roster.map((player) => player.player_handle),
            ]),
          ),
        )
        setRecords(mapped)
        const preferredTeam = initialTeamId
          ? teams.find((team) => team.id === initialTeamId)
          : null
        if (preferredTeam) setTeamFilter(preferredTeam.short_name)
        const preferredRecord = initialTeamId
          ? mapped.find((record) => record.teamId === initialTeamId)
          : null
        setSelectedId(preferredRecord?.id ?? mapped[0]?.id ?? '')
        setApiMode(true)
      } catch (error) {
        if (!cancelled) notify(error instanceof Error ? error.message : '战术 API 加载失败', 'warning')
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [api.isAuthenticated, initialTeamId, notify])

  useEffect(() => {
    if (!apiMode || !selectedId || !api.isAuthenticated) return
    let cancelled = false
    void fetchTacticDetail(selectedId)
      .then((detail) => {
        if (cancelled) return
        const first = detail.evidence[0]
        setEvidenceTime(formatVodTime(first?.timestamp_seconds ?? null))
        setEvidenceUri(first?.uri ?? '')
        setEvidenceTranscript(first?.transcript ?? '')
        setEvidenceSeconds(
          first?.timestamp_seconds === null || first?.timestamp_seconds === undefined
            ? ''
            : String(first.timestamp_seconds),
        )
        setEvidenceObservedAt(
          first?.observed_at ? toDateTimeLocal(first.observed_at) : '',
        )
        setEvidenceType(
          first && ['vod', 'screenshot', 'annotation', 'transcript'].includes(first.evidence_type)
            ? (first.evidence_type as 'vod' | 'screenshot' | 'annotation' | 'transcript')
            : 'vod',
        )
        setEvidenceText(
          first
            ? `${first.evidence_type} · ${formatVodTime(first.timestamp_seconds)} · ${detail.evidence.length} 张证据`
            : 'API 未返回证据',
        )
      })
      .catch(() => {
        if (!cancelled) setEvidenceText('证据加载失败')
      })
    return () => {
      cancelled = true
    }
  }, [api.isAuthenticated, apiMode, selectedId])

  const filtered = useMemo(
    () =>
      records.filter((record) => {
        const team = teamForRecord(record, apiTeams)
        const map = mapForRecord(record.mapId)
        const matchesSearch =
          !search ||
          record.name.toLowerCase().includes(search.toLowerCase()) ||
          record.displayName?.toLowerCase().includes(search.toLowerCase()) ||
          record.description?.toLowerCase().includes(search.toLowerCase()) ||
          record.tags.some((tag) => tag.includes(search)) ||
          team.shortName.toLowerCase().includes(search.toLowerCase())
        const matchesTeam = teamFilter === '全部' || team.shortName === teamFilter
        const matchesMap = mapFilter === '全部' || map.id === mapFilter
        const banTerms = banFilter
          .split(/[,，、;；\n]/)
          .map((item) => item.trim().toLocaleLowerCase())
          .filter(Boolean)
        const normalizedBans = new Set(
          (record.banContext ?? []).map((item) => item.toLocaleLowerCase()),
        )
        const matchesBans = banTerms.every((term) => normalizedBans.has(term))
        const matchesReview =
          reviewFilter === '全部' || (reviewFilter === '已复核' ? record.reviewed : !record.reviewed)
        return (
          matchesSearch &&
          matchesTeam &&
          matchesMap &&
          matchesBans &&
          matchesReview &&
          Boolean(map)
        )
      }),
    [apiTeams, banFilter, mapFilter, records, reviewFilter, search, teamFilter],
  )

  const selected = records.find((record) => record.id === selectedId) ?? records[0]
  const teamOptions = useMemo(
    () =>
      apiMode
        ? apiTeams.map((team) => ({
            id: team.id,
            shortName: team.short_name,
            name: team.name,
            roster: teamRosters[team.id] ?? [],
          }))
        : TEAMS.map((team) => ({
            id: team.id,
            shortName: team.shortName,
            name: team.name,
            roster: team.roster,
          })),
    [apiMode, apiTeams, teamRosters],
  )
  const teamFilterOptions = useMemo(
    () =>
      apiMode
        ? apiTeams.map((team) => team.short_name).sort()
        : [...new Set(TEAMS.map((team) => team.shortName))].sort(),
    [apiMode, apiTeams],
  )

  if (!selected) {
    return (
      <div className="page">
        <div className="page-head"><div><h1>战术知识库</h1><p>当前 API 没有战术记录。</p></div></div>
        <section className="panel empty-state"><h3>没有战术记录</h3><p>请由分析师创建并完成复核。</p></section>
      </div>
    )
  }

  const selectedTeam = teamForRecord(selected, apiTeams)
  const selectedMap = mapForRecord(selected.mapId)

  const saveDraft = async (draft: TacticDraft) => {
    if (apiMode) {
      const team = apiTeams.find((item) => item.id === draft.teamId)
      if (!draft.teamId || !draft.opponentId) {
        notify('请选择真实且不同的行动队伍与对手', 'warning')
        return
      }
      try {
        const created = await createTactic({
          team_id: draft.teamId,
          opponent_team_id: draft.opponentId,
          map_id: toBackendMapId(draft.mapId),
          side: draft.side === '进攻' ? 'attack' : 'defense',
          lineup: draft.lineup,
          player_lineup:
            draft.playerLineup.length === 5 ? draft.playerLineup : null,
          sample_count: draft.sampleCount,
          win_count: draft.winCount,
          loss_count: draft.lossCount,
          tactic_type: draft.tacticType,
          target_site: draft.tags[0] ?? null,
          tempo: draft.tags[1] ?? null,
          description: encodeTacticDescription(draft.name, draft.description),
          style_epoch: team?.default_style_epoch ?? 'API',
          taxonomy_version: draft.taxonomyVersion,
          ban_context: draft.banContext,
        })
        const mapped = mapApiTactic(created, apiTeams)
        setRecords((current) => [mapped, ...current])
        setSelectedId(mapped.id)
        notify('真实战术记录已保存为待复核草稿')
      } catch (error) {
        notify(error instanceof Error ? error.message : '战术记录创建失败', 'warning')
      }
    } else {
      const record: TacticRecord = {
        id: `TAC-FU-${340 + Math.floor(Math.random() * 50)}`,
        teamId: draft.teamId,
        mapId: draft.mapId,
        side: draft.side,
        name: draft.name,
        tags: draft.tags,
        banContext: draft.banContext,
        lineup: draft.lineup,
        playerLineup: draft.playerLineup,
        evidence: '待关联 VOD 时间戳',
        reviewed: false,
        sample: draft.sampleCount,
        winCount: draft.winCount,
        lossCount: draft.lossCount,
      }
      setRecords((current) => [record, ...current])
      setSelectedId(record.id)
      notify('战术记录已保存为待复核草稿')
    }
    setAddOpen(false)
  }

  const saveEdit = async (draft: TacticDraft) => {
    if (!selected) return
    if (apiMode && selected.apiId) {
      try {
        const updated = await updateTactic(selected.apiId, {
          lineup: draft.lineup,
          player_lineup:
            draft.playerLineup.length === 5 ? draft.playerLineup : null,
          sample_count: draft.sampleCount,
          win_count: draft.winCount,
          loss_count: draft.lossCount,
          tactic_type: draft.tacticType,
          target_site: draft.tags[0] ?? null,
          tempo: draft.tags[1] ?? null,
          description: encodeTacticDescription(draft.name, draft.description),
          ban_context: draft.banContext,
        })
        const mapped = mapApiTactic(updated, apiTeams)
        setRecords((current) =>
          current.map((record) => (record.id === selected.id ? mapped : record)),
        )
        notify('战术记录已更新，状态重置为待复核')
      } catch (error) {
        notify(error instanceof Error ? error.message : '战术记录更新失败', 'warning')
      }
    } else {
      setRecords((current) =>
        current.map((record) =>
          record.id === selected.id
            ? {
                ...record,
                name: draft.name,
                tags: draft.tags,
                lineup: draft.lineup,
                playerLineup: draft.playerLineup,
                sample: draft.sampleCount,
                winCount: draft.winCount,
                lossCount: draft.lossCount,
                banContext: draft.banContext,
                description: draft.description,
                reviewed: false,
              }
            : record,
        ),
      )
      notify('战术记录已更新')
    }
    setEditOpen(false)
  }

  const submitReview = async () => {
    if (!canEdit || selected.reviewed) return
    if (apiMode && selected.apiId) {
      try {
        const updated = await reviewTactic(selected.apiId, {
          decision: 'accepted',
          reason: '证据与标签复核通过',
        })
        const mapped = mapApiTactic(updated, apiTeams)
        setRecords((current) =>
          current.map((record) => (record.id === selected.id ? mapped : record)),
        )
        notify(
          mapped.reviewed
            ? `${selected.id} 已完成双人复核`
            : `${selected.id} 已记录第一复核，等待第二分析师`,
        )
      } catch (error) {
        notify(error instanceof Error ? error.message : '战术复核失败', 'warning')
      }
      return
    }
    setRecords((current) =>
      current.map((record) =>
        record.id === selected.id ? { ...record, reviewed: true } : record,
      ),
    )
    notify(`${selected.id} 已通过双人复核`)
  }

  const saveEvidence = async () => {
    if (!selected.apiId || !canEdit) return
    if (!evidenceUri.trim() && !evidenceTranscript.trim()) {
      notify('请填写 VOD URI 或可核验转写文本', 'warning')
      return
    }
    setAddingEvidence(true)
    try {
      await addTacticEvidence(selected.apiId, {
        evidence_type: evidenceType,
        uri: evidenceUri.trim() || null,
        timestamp_seconds: evidenceSeconds.trim()
          ? Number(evidenceSeconds)
          : null,
        transcript: evidenceTranscript.trim() || null,
        observed_at: evidenceObservedAt
          ? new Date(evidenceObservedAt).toISOString()
          : new Date().toISOString(),
      })
      const detail = await fetchTacticDetail(selected.apiId)
      const mapped = mapApiTactic(detail.record, apiTeams)
      setRecords((current) =>
        current.map((record) => (record.id === selected.id ? mapped : record)),
      )
      const first = detail.evidence[0]
      setEvidenceTime(formatVodTime(first?.timestamp_seconds ?? null))
      setEvidenceText(
        first ? `${first.evidence_type} · 已写入哈希 ${first.evidence_hash.slice(0, 8)}…` : '证据已写入',
      )
      notify('真实 VOD 证据已关联，战术复核状态已重置')
    } catch (error) {
      notify(error instanceof Error ? error.message : '证据保存失败', 'warning')
    } finally {
      setAddingEvidence(false)
    }
  }

  const findSimilarEvidence = async () => {
    if (!selected.apiId) return
    try {
      const rows = await searchTacticEvidence({
        team_id: selected.teamId,
        map_id: toBackendMapId(selected.mapId),
        query: selected.tacticType ?? selected.name,
        limit: 5,
      })
      setSimilarEvidence(rows)
      notify(
        rows.length
          ? `找到 ${rows.length} 条已复核相似证据`
          : '没有找到同队、同地图的已复核证据',
        rows.length ? 'default' : 'warning',
      )
    } catch (error) {
      notify(error instanceof Error ? error.message : '证据检索失败', 'warning')
    }
  }

  const previewTacticImport = async () => {
    if (!importFile) return
    setImporting(true)
    setImportError('')
    setImportPreview(null)
    setImportResult(null)
    try {
      const result = await importTacticsFile(importFile, false)
      setImportPreview(result)
      notify(
        result.failure_count
          ? `战术预检：${result.success_count} 行通过，${result.failure_count} 行需修正`
          : `战术预检：${result.success_count} 行可提交`,
        result.failure_count ? 'warning' : 'default',
      )
    } catch (error) {
      setImportError(error instanceof Error ? error.message : '战术文件预检失败')
    } finally {
      setImporting(false)
    }
  }

  const commitTacticImport = async () => {
    if (!importFile || !importPreview || importPreview.failure_count) return
    setImporting(true)
    setImportError('')
    setLiveJobStatus('queued')
    try {
      const result = await importTacticsFile(importFile, true)
      setImportResult(result)
      if (['succeeded', 'partial', 'failed', 'dead_letter'].includes(result.status)) {
        setLiveJobStatus(result.status)
      } else {
        await subscribeIngestJob(result.job_id, (event: ApiIngestJobEvent) => {
          setLiveJobStatus(event.status)
        })
      }
      const rows = await fetchTactics()
      const mapped = rows.map((record) => mapApiTactic(record, apiTeams))
      setRecords(mapped)
      setSelectedId(mapped[0]?.id ?? selected.id)
      notify(
        result.status === 'succeeded'
          ? `战术文件已提交：${result.success_count} 条待复核记录`
          : `战术导入结果为 ${result.status}`,
        result.status === 'succeeded' ? 'default' : 'warning',
      )
    } catch (error) {
      setImportError(error instanceof Error ? error.message : '战术文件提交失败')
    } finally {
      setImporting(false)
    }
  }

  const closeImport = () => {
    setImportOpen(false)
    setImportFile(null)
    setImportPreview(null)
    setImportResult(null)
    setImportError('')
    setLiveJobStatus('')
  }

  const resetTaxonomyDraft = () => {
    setTaxonomyEditingId('')
    setTaxonomyCode('')
    setTaxonomyLabel('')
    setTaxonomyDescription('')
  }

  const beginTaxonomyEdit = (item: ApiTaxonomy) => {
    setTaxonomyEditingId(item.id)
    setTaxonomyCode(item.code)
    setTaxonomyLabel(item.label)
    setTaxonomyDescription(item.description ?? '')
  }

  const saveTaxonomy = async () => {
    if (!canEdit || !taxonomyCode.trim() || !taxonomyLabel.trim()) return
    setTaxonomyBusy(true)
    try {
      if (taxonomyEditingId) {
        await updateTacticTaxonomy(taxonomyEditingId, {
          code: taxonomyCode.trim(),
          label: taxonomyLabel.trim(),
          description: taxonomyDescription.trim() || null,
        })
        notify(`主标签已更新：${taxonomyLabel.trim()}`)
      } else {
        await createTacticTaxonomy({
          version: 'TAX-3.2',
          code: taxonomyCode.trim(),
          label: taxonomyLabel.trim(),
          description: taxonomyDescription.trim() || null,
        })
        notify(`主标签已创建：${taxonomyLabel.trim()}`)
      }
      setTaxonomies(await fetchTaxonomies())
      resetTaxonomyDraft()
    } catch (error) {
      notify(error instanceof Error ? error.message : '主标签保存失败', 'warning')
    } finally {
      setTaxonomyBusy(false)
    }
  }

  const removeTaxonomy = async (item: ApiTaxonomy) => {
    if (
      !canEdit ||
      !window.confirm(
        `删除或停用主标签“${item.label}”？已被战术引用的标签会保留历史并转为停用。`,
      )
    ) {
      return
    }
    setTaxonomyBusy(true)
    try {
      const result = await deleteTacticTaxonomy(item.id)
      setTaxonomies(await fetchTaxonomies())
      if (taxonomyEditingId === item.id) resetTaxonomyDraft()
      notify(
        result.action === 'deleted'
          ? `主标签已删除：${item.label}`
          : `主标签已停用并保留历史：${item.label}`,
      )
    } catch (error) {
      notify(error instanceof Error ? error.message : '主标签删除失败', 'warning')
    } finally {
      setTaxonomyBusy(false)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="title-line">
            <h1>战术知识库</h1>
            <Tag tone={apiMode ? 'info' : 'warning'}>
              {apiMode ? 'FastAPI 数据' : '离线合成视图'}
            </Tag>
            <Tag tone="positive">
              <StatusDot tone="positive" /> {records.filter((record) => record.reviewed).length} 条已审核
            </Tag>
          </div>
          <p>每队独立词表、五人集合与证据；team_id 与标签版本贯穿检索和训练。</p>
        </div>
        <div className="page-actions">
          <button
            className="button button-secondary"
            type="button"
            disabled={!canEdit || !api.isAuthenticated}
            onClick={() => {
              resetTaxonomyDraft()
              setTaxonomyOpen(true)
            }}
          >
            <Tags size={15} /> 管理主标签
          </button>
          <button
            className="button button-secondary"
            type="button"
            disabled={!canEdit || !api.isAuthenticated}
            title={api.isAuthenticated ? 'CSV/XLSX 预检后提交' : '请先登录分析师账号'}
            onClick={() => {
              setImportOpen(true)
              setImportError('')
            }}
          >
            <SlidersHorizontal size={15} /> 批量导入
          </button>
          <button className="button button-primary" type="button" disabled={!canEdit} onClick={() => setAddOpen(true)}>
            <BookOpenCheck size={15} /> 新增战术记录
          </button>
        </div>
      </div>

      <div className="tactics-metrics">
        <div>
          <span>当前队伍</span>
          <strong>{selectedTeam.shortName}</strong>
          <small>{apiMode ? 'API team_id' : 'team_id · 合成'}</small>
        </div>
        <div>
          <span>地图覆盖</span>
          <strong>{new Set(records.map((record) => record.mapId)).size} / 7</strong>
          <small>{apiMode ? '实际 API 记录' : '合成夹具'}</small>
        </div>
        <div>
          <span>五人唯一集合</span>
          <strong>{records.filter((record) => new Set(record.lineup.map((item) => item.toLowerCase())).size === 5).length}</strong>
          <small>通过阵容校验</small>
        </div>
        <div>
          <span>标签一致率</span>
          <strong>{apiMode ? 'API 未提供' : '87.4%'}</strong>
          <small>门槛 ≥ 85%</small>
        </div>
        <div>
          <span>双人复核</span>
          <strong>{records.filter((record) => record.reviewed).length}</strong>
          <small>{records.filter((record) => !record.reviewed).length} 条待复核</small>
        </div>
      </div>

      <div className="tactics-layout">
        <section className="panel tactics-browser">
          <div className="tactics-toolbar">
            <label className="search-box wide">
              <Search size={15} />
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="搜索战术、标签或队伍"
                aria-label="搜索战术"
              />
            </label>
            <label className="filter-select">
              <MapPin size={14} />
              <select
                value={mapFilter}
                onChange={(event) => setMapFilter(event.target.value)}
                aria-label="地图筛选"
              >
                <option value="全部">全部地图</option>
                {MAP_STATS.map((map) => (
                  <option key={map.id} value={map.id}>
                    {map.cnName}
                  </option>
                ))}
              </select>
            </label>
            <label className="search-box ban-combo-filter">
              <Ban size={15} />
              <input
                value={banFilter}
                onChange={(event) => setBanFilter(event.target.value)}
                placeholder="禁选组合，如 Mute, Castle"
                aria-label="禁选干员组合"
              />
            </label>
            <label className="filter-select">
              <Filter size={14} />
              <select
                value={teamFilter}
                onChange={(event) => setTeamFilter(event.target.value)}
                aria-label="队伍筛选"
              >
                <option>全部</option>
                {teamFilterOptions.map((teamName) => (
                  <option key={teamName}>{teamName}</option>
                ))}
              </select>
            </label>
            <label className="filter-select">
              <UserCheck size={14} />
              <select value={reviewFilter} onChange={(event) => setReviewFilter(event.target.value)}>
                <option>全部</option>
                <option>已复核</option>
                <option>待复核</option>
              </select>
            </label>
          </div>
          <div className="tactic-list-head">
            <span>战术 / 标签</span>
            <span>地图与阵营</span>
            <span>阵容</span>
            <span>样本</span>
            <span>状态</span>
          </div>
          <div className="tactic-records">
            {filtered.map((record) => {
              const team = teamForRecord(record, apiTeams)
              const map = mapForRecord(record.mapId)
              return (
                <button
                  type="button"
                  key={record.id}
                  className={`tactic-record ${selected.id === record.id ? 'active' : ''}`}
                  onClick={() => setSelectedId(record.id)}
                >
                  <div className="tactic-main">
                    <div className="tactic-idline">
                      <span className="mono">{record.id}</span>
                      <span>{team.shortName}</span>
                    </div>
                    <strong>{record.displayName ?? record.name}</strong>
                    {record.description && (
                      <span className="tactic-description">{record.description}</span>
                    )}
                    <div className="tactic-tags">
                      {record.tags.map((tag, index) => (
                        <span key={`${tag}-${index}`}>{tag}</span>
                      ))}
                    </div>
                  </div>
                  <div className="tactic-map">
                    <span className="map-dot" style={{ background: map.color }} />
                    <strong>{map.cnName}</strong>
                    <small>{record.side}方</small>
                  </div>
                  <div className="mini-lineup">
                    {record.lineup.slice(0, 5).map((operator) => (
                      <span key={operator} title={operator}>{operator.slice(0, 1)}</span>
                    ))}
                  </div>
                  <div className="tactic-sample">
                    <strong>{record.sample}</strong>
                    <small>{formatTacticOutcome(record)}</small>
                  </div>
                  <Tag tone={record.reviewed ? 'positive' : 'warning'}>
                    {record.reviewed ? '已复核' : '待复核'}
                  </Tag>
                  <ChevronRight size={15} className="muted-icon" />
                </button>
              )
            })}
          </div>
          {filtered.length === 0 && (
            <div className="queue-empty">没有符合筛选条件的战术记录。</div>
          )}
          <div className="table-foot">
            <span>显示 {filtered.length} / {records.length} 条 · 词表 version 3.2</span>
            <Tag tone="neutral">reviewed-only training</Tag>
          </div>
        </section>

        <aside className="tactic-detail">
          <div className="tactic-detail-head">
            <div>
              <span className="mono">{selected.id}</span>
              <h2>{selected.displayName ?? selected.name}</h2>
              {selected.description && (
                <p className="tactic-description">{selected.description}</p>
              )}
            </div>
            <Tag tone={selected.reviewed ? 'positive' : 'warning'}>
              {selected.reviewed ? '已复核' : '待复核'}
            </Tag>
          </div>
          <div className="tactic-team-line">
            <TeamMark
              initials={selectedTeam.initials}
              accent={selectedTeam.accent}
              accentSoft={selectedTeam.accentSoft}
              size="sm"
            />
            <div><strong>{selectedTeam.shortName}</strong><span>{selectedTeam.name}</span></div>
            <span className="tactic-biased">
              <CircleDot size={13} /> {selectedMap.cnName} · {selected.side}方
            </span>
          </div>

          <div className="tactical-board" aria-label="战术示意图">
            <span className="board-floor floor-one" />
            <span className="board-floor floor-two" />
            <span className="route-line route-one" />
            <span className="route-line route-two" />
            <span className="route-node node-start">A</span>
            <span className="route-node node-mid">B</span>
            <span className="route-node node-site">S</span>
            <span className="board-label">FLOOR 02 · OBJECTIVE</span>
          </div>

          <div className="lineup-block">
            <span className="profile-section-label">五人唯一集合</span>
            <div className="operator-lineup">
              {selected.lineup.map((operator, index) => (
                <div key={operator}>
                  <span>{index + 1}</span>
                  <strong>{operator}</strong>
                </div>
              ))}
            </div>
          </div>

          <div className="lineup-block">
            <span className="profile-section-label">参赛选手</span>
            {selected.playerLineup?.length === 5 ? (
              <div className="operator-lineup">
                {selected.playerLineup.map((player, index) => (
                  <div key={player}>
                    <span>{index + 1}</span>
                    <strong>{player}</strong>
                  </div>
                ))}
              </div>
            ) : (
              <p className="muted">该历史战术未附玩家映射。</p>
            )}
          </div>

          <div className="tactic-evidence">
            <div className="profile-section-head">
              <span className="profile-section-label">证据与审核</span>
              <FileVideo size={14} />
            </div>
            <div className="evidence-frame">
              <div className="frame-time">{apiMode ? evidenceTime : '02:18:44'}</div>
              <div className="frame-scrub"><span /></div>
              <button
                type="button"
                onClick={() => {
                  if (/^https?:\/\//i.test(evidenceUri)) {
                    window.open(evidenceUri, '_blank', 'noopener,noreferrer')
                    return
                  }
                  notify(
                    evidenceUri
                      ? `${evidenceText} · ${evidenceUri}`
                      : '当前记录没有可打开的外部证据 URI',
                    evidenceUri ? 'default' : 'warning',
                  )
                }}
              >
                打开 VOD 证据
              </button>
            </div>
            <div className="tactic-meta-grid">
              <KeyValue label="证据" value={apiMode ? evidenceText : selected.evidence} />
              <KeyValue label="标签版本" value={selected.taxonomyVersion ?? 'TAX-3.2'} mono />
              <KeyValue
                label="双方禁选"
                value={(selected.banContext ?? ['unknown']).join(' / ')}
              />
              <KeyValue label="样本" value={`${selected.sample} 回合`} />
              <KeyValue label="胜负" value={formatTacticOutcome(selected)} />
              <KeyValue label="胜率" value={formatTacticWinRate(selected)} />
              <KeyValue
                label="复核状态"
                value={
                  selected.reviewed
                    ? '双人完成'
                    : selected.reviewerAId
                      ? '第一人已完成'
                      : '待第一人'
                }
              />
            </div>
            {apiMode && (
              <div className="evidence-entry-form">
                <div className="form-grid">
                  <label className="field-block">
                    <span>证据类型</span>
                    <select
                      value={evidenceType}
                      onChange={(event) =>
                        setEvidenceType(
                          event.target.value as
                            | 'vod'
                            | 'screenshot'
                            | 'annotation'
                            | 'transcript',
                        )
                      }
                    >
                      <option value="vod">VOD</option>
                      <option value="screenshot">截图</option>
                      <option value="annotation">回合注释</option>
                      <option value="transcript">转写文本</option>
                    </select>
                  </label>
                  <label className="field-block">
                    <span>时间戳（秒）</span>
                    <input
                      type="number"
                      min="0"
                      value={evidenceSeconds}
                      onChange={(event) => setEvidenceSeconds(event.target.value)}
                      placeholder="8324"
                    />
                  </label>
                  <label className="field-block">
                    <span>证据实际观测时间</span>
                    <input
                      type="datetime-local"
                      value={evidenceObservedAt}
                      onChange={(event) => setEvidenceObservedAt(event.target.value)}
                    />
                  </label>
                  <label className="field-block span-2">
                    <span>证据 URI</span>
                    <input
                      value={evidenceUri}
                      onChange={(event) => setEvidenceUri(event.target.value)}
                      placeholder="fixture://vod/map-round-frame 或内部证据地址"
                    />
                  </label>
                  <label className="field-block span-2">
                    <span>转写 / 核验说明</span>
                    <textarea
                      rows={2}
                      value={evidenceTranscript}
                      onChange={(event) => setEvidenceTranscript(event.target.value)}
                      placeholder="标注具体回合、干员行为和可复核事实"
                    />
                  </label>
                </div>
                <button
                  className="button button-secondary"
                  type="button"
                  disabled={!canEdit || addingEvidence}
                  onClick={() => void saveEvidence()}
                >
                  {addingEvidence ? (
                    <LoaderCircle size={14} className="spin" />
                  ) : (
                    <FileVideo size={14} />
                  )}
                  保存真实证据并重置复核
                </button>
                <button
                  className="button button-ghost"
                  type="button"
                  onClick={() => void findSimilarEvidence()}
                >
                  <Search size={14} /> 检索同队同图相似证据
                </button>
                {similarEvidence.length > 0 && (
                  <div className="similar-evidence-list">
                    {similarEvidence.map((row, index) => {
                      const evidence = row.evidence as Record<string, unknown>
                      const tactic = row.tactic as Record<string, unknown>
                      return (
                        <div key={`${String(evidence.id)}-${index}`}>
                          <strong>{String(tactic.tactic_type ?? '战术')}</strong>
                          <span>
                            {String(evidence.evidence_type ?? 'evidence')} ·{' '}
                            {String(evidence.uri ?? evidence.evidence_hash ?? '')}
                          </span>
                          <small>{String(evidence.transcript ?? '无转写')}</small>
                        </div>
                      )
                    })}
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="tactic-actions">
            <button
              className="button button-secondary button-full"
              type="button"
              disabled={!canEdit}
              onClick={() => setEditOpen(true)}
            >
              <Tags size={15} /> 编辑战术与标签
            </button>
            <button
              className="button button-primary button-full"
              type="button"
              disabled={!canEdit || selected.reviewed}
              onClick={() => void submitReview()}
            >
              <CircleCheck size={15} />{' '}
              {selected.reviewed
                ? '已完成复核'
                : selected.reviewerAId
                  ? '第二人通过复核'
                  : '第一人通过复核'}
            </button>
          </div>
          <Callout tone="info" title="训练使用边界">
            未复核记录不会进入正式训练集；预测输出同时显示 Top-3 概率、标签版本与证据。
          </Callout>
        </aside>
      </div>

      <AddTacticModal
        open={addOpen}
        onClose={() => setAddOpen(false)}
        onSave={(draft) => void saveDraft(draft)}
        taxonomies={taxonomies}
        teams={teamOptions}
        canManageTaxonomies={canEdit && api.isAuthenticated}
        onManageTaxonomies={() => {
          setAddOpen(false)
          resetTaxonomyDraft()
          setTaxonomyOpen(true)
        }}
        mode="create"
      />
      <AddTacticModal
        open={editOpen}
        onClose={() => setEditOpen(false)}
        onSave={(draft) => void saveEdit(draft)}
        taxonomies={taxonomies}
        teams={teamOptions}
        canManageTaxonomies={canEdit && api.isAuthenticated}
        onManageTaxonomies={() => {
          setEditOpen(false)
          resetTaxonomyDraft()
          setTaxonomyOpen(true)
        }}
        mode="edit"
        initialRecord={selected}
      />
      <Modal
        open={taxonomyOpen}
        title="管理战术主标签"
        description="主标签受控但可由分析师自定义；已被引用的标签删除时转为停用并保留历史。"
        size="lg"
        onClose={() => setTaxonomyOpen(false)}
        footer={
          <>
            <button className="button button-secondary" type="button" onClick={() => setTaxonomyOpen(false)}>
              关闭
            </button>
            <button
              className="button button-primary"
              type="button"
              disabled={
                taxonomyBusy ||
                !taxonomyCode.trim() ||
                !taxonomyLabel.trim()
              }
              onClick={() => void saveTaxonomy()}
            >
              <Check size={15} />
              {taxonomyEditingId ? '保存标签修改' : '新增主标签'}
            </button>
          </>
        }
      >
        <div className="taxonomy-manager">
          <div className="taxonomy-list">
            {taxonomies.map((item) => (
              <div
                key={item.id}
                className={`taxonomy-row ${taxonomyEditingId === item.id ? 'active' : ''}`}
              >
                <button type="button" onClick={() => beginTaxonomyEdit(item)}>
                  <strong>{item.label}</strong>
                  <span className="mono">{item.code}</span>
                </button>
                <button
                  type="button"
                  className="icon-button"
                  aria-label={`删除 ${item.label}`}
                  disabled={taxonomyBusy}
                  onClick={() => void removeTaxonomy(item)}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
            {!taxonomies.length && (
              <Callout tone="warning" title="没有可用主标签">
                先新增至少一个主标签，战术记录才能提交。
              </Callout>
            )}
          </div>
          <div className="form-stack taxonomy-editor">
            <div className="inline-actions">
              <Tag tone="info">{taxonomyEditingId ? '编辑主标签' : '新增主标签'}</Tag>
              {taxonomyEditingId && (
                <button className="icon-text" type="button" onClick={resetTaxonomyDraft}>
                  <Plus size={13} /> 改为新增
                </button>
              )}
            </div>
            <label className="field-block">
              <span>显示名称</span>
              <input
                value={taxonomyLabel}
                onChange={(event) => setTaxonomyLabel(event.target.value)}
                placeholder="例如：双入口烟幕转点"
              />
            </label>
            <label className="field-block">
              <span>稳定代码</span>
              <input
                value={taxonomyCode}
                onChange={(event) => setTaxonomyCode(event.target.value)}
                placeholder="SMOKE_ROTATE"
              />
            </label>
            <label className="field-block">
              <span>说明</span>
              <textarea
                rows={3}
                value={taxonomyDescription}
                onChange={(event) => setTaxonomyDescription(event.target.value)}
              />
            </label>
            <Callout tone="info" title="版本与历史">
              当前使用 TAX-3.2。修改显示名称会将引用该标签的战术重置为待复核。
            </Callout>
          </div>
        </div>
      </Modal>
      <Modal
        open={importOpen}
        title="批量导入战术记录"
        description="CSV/XLSX 先进 dry-run；零错误后提交为待复核战术，不直接进入训练集。"
        onClose={closeImport}
        size="lg"
        footer={
          <>
            <button className="button button-secondary" type="button" onClick={closeImport}>
              关闭
            </button>
            <button
              className="button button-secondary"
              type="button"
              disabled={!importFile || importing}
              onClick={() => void previewTacticImport()}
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
              onClick={() => void commitTacticImport()}
            >
              {importing ? <LoaderCircle size={15} className="spin" /> : <Upload size={15} />}
              提交待复核记录
            </button>
          </>
        }
      >
        <div className="form-stack">
          <label className="field-block">
            <span>CSV / XLSX（≤ 5 MB，最多 500 行）</span>
            <input
              type="file"
              accept=".csv,.xlsx"
              onChange={(event) => {
                setImportFile(event.target.files?.[0] ?? null)
                setImportPreview(null)
                setImportResult(null)
                setImportError('')
                setLiveJobStatus('')
              }}
            />
          </label>
          <div className="inline-actions">
            <button
              className="button button-ghost button-small"
              type="button"
              onClick={() =>
                downloadTextFile(
                  'tactics-template.csv',
                  [
                    'team_short_name,opponent_short_name,map_id,side,lineup,tactic_type,target_site,tempo,taxonomy_version,description',
                    [
                      teamOptions[0]?.shortName ?? 'TEAM_A',
                      teamOptions[1]?.shortName ?? 'TEAM_B',
                      'chalet',
                      'attack',
                      'Lion|Dokkaebi|Sens|Ace|Hibana',
                      taxonomies[0]?.label ?? '烟幕拆分',
                      '2F',
                      'mid',
                      taxonomies[0]?.version ?? 'TAX-3.2',
                      'Analyst reviewed fixture',
                    ].join(','),
                    '',
                  ].join('\n'),
                )
              }
            >
              <FileSpreadsheet size={14} /> 下载 CSV 模板
            </button>
            <span>
              lineup 使用 | 分隔；队伍按 team_short_name 精确对账
            </span>
          </div>
          {importPreview && (
            <div className="import-preview">
              <div className="import-preview-head">
                <div>
                  <strong>预检结果</strong>
                  <span className="mono">job {importPreview.job_id.slice(0, 8)}</span>
                </div>
                <Tag tone={importPreview.failure_count ? 'warning' : 'positive'}>
                  {importPreview.failure_count ? '需修正' : '可提交'}
                </Tag>
              </div>
              <div className="metric-pair">
                <span><strong>{importPreview.new_count}</strong> 新增</span>
                <span><strong>{importPreview.conflict_count}</strong> 冲突</span>
                <span><strong>{importPreview.ignored_count}</strong> 忽略</span>
                <span><strong>{importPreview.error_count}</strong> 错误</span>
                <span>{importPreview.idempotent_replay ? '幂等重放' : '新建任务'}</span>
              </div>
              <div className="table-wrap import-row-table">
                <table className="data-table">
                  <thead>
                    <tr><th>索引</th><th>队伍</th><th>地图</th><th>结果</th><th>原因</th></tr>
                  </thead>
                  <tbody>
                    {importPreview.rows.slice(0, 10).map((row, index) => (
                      <tr key={`${String(row.index)}-${index}`}>
                        <td className="mono">{String(row.index ?? index)}</td>
                        <td>{String(row.team_id ?? '—').slice(0, 8)}</td>
                        <td>{String(row.map_id ?? '—')}</td>
                        <td>{String(row.result ?? '—')}</td>
                        <td>{String(row.code ?? '—')}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {importPreview.failure_count > 0 && (
                <Callout tone="warning" title="提交被阻断">
                  修正错误行并重新预检，避免批次中混入未对账队伍或非法五人阵容。
                </Callout>
              )}
            </div>
          )}
          {importResult && (
            <Callout tone="positive" title="任务完成">
              <div className="import-result-line">
                <CircleCheck size={15} />
                <span>
                  {importResult.success_count} 条记录已提交
                  {importResult.snapshot_id
                    ? ` · 快照 ${importResult.snapshot_id.slice(0, 8)}`
                    : ''}
                  {liveJobStatus ? ` · 任务 ${liveJobStatus}` : ''}
                </span>
              </div>
            </Callout>
          )}
          {importError && (
            <Callout tone="danger" title="战术导入失败">
              {importError}
            </Callout>
          )}
          <Callout tone="info" title="复核边界">
            所有导入记录仍为 needs_review；需补充真实证据并由两名不同分析师复核。
          </Callout>
        </div>
      </Modal>
    </div>
  )
}

interface TacticDraft {
  name: string
  mapId: string
  side: '进攻' | '防守'
  tags: string[]
  tacticType: string
  taxonomyVersion: string
  teamId: string
  opponentId: string
  lineup: string[]
  playerLineup: string[]
  sampleCount: number
  winCount: number | null
  lossCount: number | null
  description: string
  banContext: string[]
}

function AddTacticModal({
  open,
  onClose,
  onSave,
  taxonomies,
  teams,
  canManageTaxonomies,
  onManageTaxonomies,
  mode,
  initialRecord,
}: {
  open: boolean
  onClose: () => void
  onSave: (draft: TacticDraft) => void
  taxonomies: ApiTaxonomy[]
  teams: Array<{ id: string; shortName: string; name: string; roster: string[] }>
  canManageTaxonomies: boolean
  onManageTaxonomies: () => void
  mode: 'create' | 'edit'
  initialRecord?: TacticRecord
}) {
  const [name, setName] = useState('')
  const [mapId, setMapId] = useState('chalet')
  const [side, setSide] = useState<'进攻' | '防守'>('进攻')
  const [tags, setTags] = useState('转点, 烟幕拆分')
  const [teamId, setTeamId] = useState('')
  const [opponentId, setOpponentId] = useState('')
  const [lineupText, setLineupText] = useState('')
  const [playerLineupText, setPlayerLineupText] = useState('')
  const [sampleCountDraft, setSampleCountDraft] = useState('1')
  const [winCountDraft, setWinCountDraft] = useState('')
  const [lossCountDraft, setLossCountDraft] = useState('')
  const [description, setDescription] = useState('')
  const [banContext, setBanContext] = useState('Mute, Castle')
  const taxonomyChoices = useMemo(
    () =>
      taxonomies.length > 0
        ? taxonomies
        : [...new Set(TACTICS.map((record) => record.name))].map((label, index) => ({
            id: String(index),
            version: 'TAX-3.2',
            parent_code: null,
            code: `fallback-${index}`,
            label,
            description: null,
          })),
    [taxonomies],
  )
  const [tacticType, setTacticType] = useState(taxonomyChoices[0]?.label ?? '')
  const [taxonomyVersion, setTaxonomyVersion] = useState(
    taxonomyChoices[0]?.version ?? 'TAX-3.2',
  )

  useEffect(() => {
    if (!open) return
    if (mode === 'edit' && initialRecord) {
      setName(initialRecord.name)
      setMapId(initialRecord.mapId)
      setSide(initialRecord.side)
      setTags(initialRecord.tags.join(', '))
      setTacticType(initialRecord.tacticType ?? initialRecord.name)
      setTaxonomyVersion(initialRecord.taxonomyVersion ?? 'TAX-3.2')
      setTeamId(initialRecord.teamId)
      setOpponentId(
        initialRecord.opponentTeamId ??
          teams.find((team) => team.id !== initialRecord.teamId)?.id ??
          '',
      )
      setLineupText(initialRecord.lineup.join(', '))
      setPlayerLineupText((initialRecord.playerLineup ?? []).join(', '))
      setSampleCountDraft(String(initialRecord.sample))
      setWinCountDraft(
        initialRecord.winCount === null || initialRecord.winCount === undefined
          ? ''
          : String(initialRecord.winCount),
      )
      setLossCountDraft(
        initialRecord.lossCount === null || initialRecord.lossCount === undefined
          ? ''
          : String(initialRecord.lossCount),
      )
      setDescription(initialRecord.description ?? '')
      setBanContext((initialRecord.banContext ?? ['unknown']).join(', '))
      return
    }
    setName('')
    setMapId('chalet')
    setSide('进攻')
    setTags('转点, 烟幕拆分')
    setTeamId(teams[0]?.id ?? '')
    setOpponentId(teams.find((team) => team.id !== teams[0]?.id)?.id ?? '')
    setLineupText('Lion, Dokkaebi, Sens, Ace, Hibana')
    setPlayerLineupText((teams[0]?.roster ?? []).join(', '))
    setSampleCountDraft('1')
    setWinCountDraft('')
    setLossCountDraft('')
    setDescription('')
    setBanContext('Mute, Castle')
    setTacticType(taxonomyChoices[0]?.label ?? '')
    setTaxonomyVersion(taxonomyChoices[0]?.version ?? 'TAX-3.2')
  }, [initialRecord?.id, mode, open])

  useEffect(() => {
    if (!open || teams.length === 0) return
    const teamIds = new Set(teams.map((team) => team.id))
    setTeamId((current) =>
      teamIds.has(current) ? current : (teams[0]?.id ?? ''),
    )
    setOpponentId((current) => {
      if (current && current !== teamId && teamIds.has(current)) return current
      return teams.find((team) => team.id !== teamId)?.id ?? ''
    })
  }, [open, teamId, teams])

  useEffect(() => {
    if (!open || mode !== 'create') return
    const roster = teams.find((team) => team.id === teamId)?.roster ?? []
    setPlayerLineupText(roster.join(', '))
  }, [mode, open, teamId])

  useEffect(() => {
    if (!open || taxonomyChoices.length === 0) return
    if (
      taxonomyChoices.some(
        (item) =>
          item.label === tacticType && item.version === taxonomyVersion,
      )
    ) {
      return
    }
    const first = taxonomyChoices[0]
    setTacticType(first?.label ?? '')
    setTaxonomyVersion(first?.version ?? 'TAX-3.2')
  }, [open, tacticType, taxonomyChoices, taxonomyVersion])

  const lineup = parseLineup(lineupText)
  const validLineup =
    lineup.length === 5 && new Set(lineup.map((item) => item.toLocaleLowerCase())).size === 5
  const playerLineup = parseLineup(playerLineupText)
  const validPlayerLineup =
    playerLineup.length === 0 ||
    (playerLineup.length === 5 &&
      new Set(playerLineup.map((item) => item.toLocaleLowerCase())).size === 5)
  const validTeams = Boolean(teamId && opponentId && teamId !== opponentId)
  const sampleCount = Number(sampleCountDraft)
  const winCount =
    winCountDraft.trim() === '' ? null : Number(winCountDraft)
  const lossCount =
    lossCountDraft.trim() === '' ? null : Number(lossCountDraft)
  const validSampleCount =
    Number.isInteger(sampleCount) && sampleCount >= 0
  const outcomesEmpty = winCount === null && lossCount === null
  const outcomesComplete = winCount !== null && lossCount !== null
  const validOutcomes =
    outcomesEmpty ||
    (outcomesComplete &&
      Number.isInteger(winCount) &&
      Number.isInteger(lossCount) &&
      winCount >= 0 &&
      lossCount >= 0)
  const outcomeTotal =
    outcomesComplete && Number.isInteger(winCount) && Number.isInteger(lossCount)
      ? winCount + lossCount
      : 0
  const winRate = outcomeTotal > 0 ? (winCount! / outcomeTotal) * 100 : null
  const parsedBanContext = banContext
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)

  return (
    <Modal
      open={open}
      title={mode === 'edit' ? '编辑战术记录' : '新增战术记录'}
      description="所有字段先保存为待复核草稿，不直接进入正式训练集。"
      onClose={onClose}
      footer={
        <>
          <button className="button button-secondary" type="button" onClick={onClose}>取消</button>
          <button
            className="button button-primary"
            type="button"
            disabled={
              !name.trim() ||
              !tacticType ||
              !validLineup ||
              !validPlayerLineup ||
              !validSampleCount ||
              !validOutcomes ||
              !validTeams ||
              parsedBanContext.length === 0
            }
            onClick={() =>
              onSave({
                name: name.trim(),
                mapId,
                side,
                tags: tags.split(',').map((tag) => tag.trim()).filter(Boolean),
                tacticType,
                taxonomyVersion,
                teamId,
                opponentId,
                lineup,
                playerLineup,
                sampleCount,
                winCount,
                lossCount,
                description: description.trim(),
                banContext: parsedBanContext,
              })
            }
          >
            <Check size={15} /> {mode === 'edit' ? '保存并重置复核' : '保存草稿'}
          </button>
        </>
      }
    >
      <div className="form-grid">
        <label className="field-block span-2">
          <span>战术名称</span>
          <input value={name} onChange={(event) => setName(event.target.value)} placeholder="例如：双入口烟幕转二楼" />
        </label>
        <label className="field-block">
          <span>行动队伍</span>
          <select
            value={teamId}
            disabled={mode === 'edit'}
            onChange={(event) => {
              const nextTeam = event.target.value
              setTeamId(nextTeam)
              if (mode === 'create') {
                setPlayerLineupText(
                  (teams.find((team) => team.id === nextTeam)?.roster ?? []).join(
                    ', ',
                  ),
                )
              }
              if (opponentId === nextTeam) {
                setOpponentId(
                  teams.find((team) => team.id !== nextTeam)?.id ?? '',
                )
              }
            }}
          >
            {teams.map((team) => (
              <option key={team.id} value={team.id}>
                {team.shortName} · {team.name}
              </option>
            ))}
          </select>
        </label>
        <label className="field-block">
          <span>对手队伍</span>
          <select
            value={opponentId}
            disabled={mode === 'edit'}
            onChange={(event) => setOpponentId(event.target.value)}
          >
            {teams
              .filter((team) => team.id !== teamId)
              .map((team) => (
                <option key={team.id} value={team.id}>
                  {team.shortName} · {team.name}
                </option>
              ))}
          </select>
        </label>
        <label className="field-block span-2">
          <span>受控主标签</span>
          <select
            value={tacticType}
            onChange={(event) => {
              setTacticType(event.target.value)
              const selectedTaxonomy = taxonomyChoices.find(
                (item) => item.label === event.target.value,
              )
              if (selectedTaxonomy) setTaxonomyVersion(selectedTaxonomy.version)
            }}
          >
            {taxonomyChoices.map((item) => (
              <option key={`${item.version}-${item.code}`}>{item.label}</option>
            ))}
          </select>
          <button
            className="icon-text taxonomy-manage-link"
            type="button"
            disabled={!canManageTaxonomies}
            onClick={onManageTaxonomies}
          >
            <Tags size={13} /> 新增 / 编辑 / 删除受控主标签
          </button>
        </label>
        <label className="field-block">
          <span>地图</span>
          <select value={mapId} onChange={(event) => setMapId(event.target.value)}>
            {MAP_STATS.map((map) => <option key={map.id} value={map.id}>{map.cnName}</option>)}
          </select>
        </label>
        <label className="field-block">
          <span>阵营</span>
          <select value={side} onChange={(event) => setSide(event.target.value as '进攻' | '防守')}>
            <option>进攻</option>
            <option>防守</option>
          </select>
        </label>
        <label className="field-block span-2">
          <span>受控标签（逗号分隔）</span>
          <input value={tags} onChange={(event) => setTags(event.target.value)} />
        </label>
        <label className="field-block span-2">
          <span>五人唯一干员阵容（顿号、逗号或分号分隔）</span>
          <textarea
            rows={2}
            value={lineupText}
            onChange={(event) => setLineupText(event.target.value)}
            placeholder="Lion, Dokkaebi, Sens, Ace, Hibana"
          />
          <small className={validLineup ? 'field-valid' : 'field-invalid'}>
            {validLineup
              ? '已通过 5 个唯一干员校验'
              : `当前识别 ${lineup.length} 个，需恰好 5 个且不可重复`}
          </small>
        </label>
        <label className="field-block span-2">
          <span>参赛选手（默认取所选队伍的最新现役名单）</span>
          <textarea
            rows={2}
            value={playerLineupText}
            onChange={(event) => setPlayerLineupText(event.target.value)}
            placeholder="留空表示本战术暂未附玩家映射"
          />
          <small className={validPlayerLineup ? 'field-valid' : 'field-invalid'}>
            {validPlayerLineup
              ? playerLineup.length === 5
                ? '已关联 5 位唯一参赛选手'
                : '未附玩家映射'
              : `当前识别 ${playerLineup.length} 位，需恰好 5 位且不可重复，或全部留空`}
          </small>
        </label>
        <label className="field-block">
          <span>样本量</span>
          <input
            type="number"
            min="0"
            step="1"
            value={sampleCountDraft}
            onChange={(event) => setSampleCountDraft(event.target.value)}
          />
          <small className={validSampleCount ? 'field-valid' : 'field-invalid'}>
            可手动维护该战术的累计样本数
          </small>
        </label>
        <label className="field-block">
          <span>胜利次数（可选）</span>
          <input
            type="number"
            min="0"
            step="1"
            value={winCountDraft}
            onChange={(event) => setWinCountDraft(event.target.value)}
            placeholder="例如 11"
          />
        </label>
        <label className="field-block">
          <span>失败次数（可选）</span>
          <input
            type="number"
            min="0"
            step="1"
            value={lossCountDraft}
            onChange={(event) => setLossCountDraft(event.target.value)}
            placeholder="例如 6"
          />
          <small className={validOutcomes ? 'field-valid' : 'field-invalid'}>
            {validOutcomes
              ? winRate === null
                ? '未填写胜负记录'
                : `胜负比 ${winCount}–${lossCount} · 胜率 ${winRate.toFixed(1)}%`
              : '胜利和失败次数需同时留空或同时填写'}
          </small>
        </label>
        <label className="field-block span-2">
          <span>战术说明</span>
          <textarea
            rows={2}
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            placeholder="描述行动路径、时机和可核验的执行事实"
          />
        </label>
        <label className="field-block span-2">
          <span>双方禁选上下文（逗号分隔）</span>
          <input
            value={banContext}
            onChange={(event) => setBanContext(event.target.value)}
            placeholder="Mute, Castle；未知请显式填写 unknown"
          />
        </label>
      </div>
      <Callout tone="warning" title="草稿边界">
        保存后仍处于 staged 状态，需要补充 VOD 证据并经第二名分析师复核。
      </Callout>
    </Modal>
  )
}

function teamForRecord(record: TacticRecord, apiTeams: ApiTeam[]): Team {
  const local = TEAMS.find((team) => team.id === record.teamId)
  if (local) return local
  const apiTeam = apiTeams.find((team) => team.id === record.teamId)
  const label = apiTeam?.short_name ?? record.teamLabel ?? 'API'
  return {
    id: record.teamId,
    shortName: label,
    name: apiTeam?.name ?? record.teamFullLabel ?? label,
    region: apiTeam?.region ?? 'API',
    initials: label.slice(0, 2).toUpperCase(),
    accent: '#77a7ff',
    accentSoft: '#1f2630',
    roster: [],
    coverage: 0,
    vetoSamples: 0,
    tacticSamples: 0,
    modelScope: 'fallback',
    epoch: apiTeam?.default_style_epoch ?? 'API',
    lastUpdated: 'API',
    strengths: [],
  }
}

function mapForRecord(mapId: string) {
  const normalized = mapId === 'nighthaven_labs' ? 'nighthaven' : mapId
  return MAP_STATS.find((map) => map.id === normalized) ?? {
    ...MAP_STATS[0],
    id: mapId,
    name: mapId,
    cnName: mapId,
    code: mapId.slice(0, 3).toUpperCase(),
  }
}

function mapApiTactic(record: ApiTactic, teams: ApiTeam[]): TacticRecord {
  const team = teams.find((item) => item.id === record.team_id)
  const description = parseTacticDescription(record.description)
  return {
    id: record.id,
    apiId: record.id,
    teamId: record.team_id,
    teamLabel: team?.short_name ?? 'API',
    teamFullLabel: team?.name ?? 'API Team',
    mapId: record.map_id,
    side: record.side === 'attack' ? '进攻' : '防守',
    name: record.tactic_type,
    displayName: description.title,
    tags: [
      record.tactic_type,
      record.target_site,
      record.tempo,
      record.side === 'attack' ? '进攻' : '防守',
    ].filter((value): value is string => Boolean(value)),
    lineup: record.lineup,
    playerLineup: record.player_lineup,
    evidence: 'API evidence',
    reviewed: record.review_status === 'verified',
    sample: record.sample_count,
    winCount: record.win_count,
    lossCount: record.loss_count,
    taxonomyVersion: record.taxonomy_version,
    tacticType: record.tactic_type,
    description: description.body,
    targetSite: record.target_site,
    tempo: record.tempo,
    banContext: Array.isArray(record.ban_context_json)
      ? record.ban_context_json
      : Object.keys(record.ban_context_json),
    opponentTeamId: record.opponent_team_id,
    reviewerAId: record.reviewer_a_id,
    reviewerBId: record.reviewer_b_id,
  }
}

function formatTacticOutcome(record: TacticRecord) {
  if (
    typeof record.winCount !== 'number' ||
    typeof record.lossCount !== 'number'
  ) {
    return '未记录胜负'
  }
  return `${record.winCount}胜 / ${record.lossCount}负`
}

function formatTacticWinRate(record: TacticRecord) {
  if (
    typeof record.winCount !== 'number' ||
    typeof record.lossCount !== 'number'
  ) {
    return '未计算'
  }
  const total = record.winCount + record.lossCount
  return total > 0 ? `${((record.winCount / total) * 100).toFixed(1)}%` : '暂无正负样本'
}

function encodeTacticDescription(title: string, body: string) {
  return [`TITLE: ${title.trim()}`, body.trim()].filter(Boolean).join('\n')
}

function parseTacticDescription(value: string | null) {
  if (!value) return { title: undefined, body: undefined }
  const [firstLine, ...remaining] = value.split('\n')
  if (!firstLine.startsWith('TITLE:')) {
    return { title: undefined, body: value }
  }
  return {
    title: firstLine.slice('TITLE:'.length).trim() || undefined,
    body: remaining.join('\n').trim() || undefined,
  }
}

function toBackendMapId(mapId: string) {
  return mapId === 'nighthaven' ? 'nighthaven_labs' : mapId
}

function parseLineup(value: string) {
  return value
    .split(/[,，、;；\n]/)
    .map((item) => item.trim())
    .filter(Boolean)
}

function formatVodTime(seconds: number | null) {
  if (seconds === null) return '时间戳未提供'
  const minute = Math.floor(seconds / 60)
  const second = seconds % 60
  return `${String(minute).padStart(2, '0')}:${String(second).padStart(2, '0')}`
}

function toDateTimeLocal(value: string) {
  const date = new Date(value)
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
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
