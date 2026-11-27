import type {
  ApiCompetition,
  ApiCompetitionTeam,
  ApiCapabilities,
  ApiCandidateFeedbackExport,
  ApiAuditEvent,
  ApiDecision,
  ApiDriftEvent,
  ApiDataQualityReport,
  ApiFeedback,
  ApiIngestJobEvent,
  ApiIngestJob,
  ApiLoginResponse,
  ApiManualImportResult,
  ApiMatch,
  ApiMapPool,
  ApiModelRun,
  ApiModelRelease,
  ApiPrediction,
  ApiReview,
  ApiSnapshot,
  ApiSeriesSimulation,
  ApiTeam,
  ApiTeamProfile,
  ApiTactic,
  ApiTacticDetail,
  ApiTaxonomy,
  ApiUser,
} from './types'

export const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ??
  'http://127.0.0.1:8002'

export class ApiError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

let accessToken: string | null = null

export function setAccessToken(token: string | null) {
  accessToken = token
}

export function getAccessToken() {
  return accessToken
}

export async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers)
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`)
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers,
    })
  } catch {
    throw new ApiError(0, 'backend_unreachable', '无法连接本地后端服务')
  }
  if (!response.ok) {
    let code = `http_${response.status}`
    let message = response.statusText || '请求失败'
    try {
      const body = (await response.json()) as {
        detail?:
          | string
          | { code?: string; message?: string }
          | Array<{ msg?: string; loc?: Array<string | number> }>
      }
      if (typeof body.detail === 'string') {
        code = body.detail
        message = body.detail
      } else if (Array.isArray(body.detail)) {
        code = 'validation_error'
        const first = body.detail[0]
        message = first?.msg
          ? `${first.msg}${first.loc?.length ? ` (${first.loc.join('.')})` : ''}`
          : '请求参数校验失败'
      } else if (body.detail) {
        code = body.detail.code ?? code
        message = body.detail.message ?? code
      }
    } catch {
      // Keep the HTTP fallback message when the response has no JSON body.
    }
    throw new ApiError(response.status, code, message)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export async function health() {
  return request<{ status: string }>('/healthz')
}

export async function login(username: string, password: string) {
  return request<ApiLoginResponse>('/api/v1/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
}

export async function me() {
  return request<ApiUser>('/api/v1/auth/me')
}

export async function fetchCompetitions() {
  return request<ApiCompetition[]>('/api/v1/competitions')
}

export async function createCompetition(payload: {
  slug: string
  name: string
  stage?: string | null
  region?: string | null
  starts_at?: string | null
  ends_at?: string | null
  map_pool?: string[]
  map_pool_version?: string
}) {
  return request<ApiCompetition>('/api/v1/competitions', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function deleteCompetition(competitionId: string) {
  return request<ApiCompetition>(`/api/v1/competitions/${competitionId}`, {
    method: 'DELETE',
  })
}

export async function createCompetitionMapPool(
  competitionId: string,
  payload: {
    version: string
    maps: string[]
    active_from?: string | null
    patch_version?: string | null
  },
) {
  return request<ApiMapPool>(
    `/api/v1/competitions/${competitionId}/map-pools`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export async function fetchTeams() {
  return request<ApiTeam[]>('/api/v1/teams')
}

export async function fetchTeamProfile(teamId: string) {
  return request<ApiTeamProfile>(`/api/v1/teams/${teamId}/profile`)
}

export async function createGlobalTeam(payload: {
  name: string
  short_name: string
  region: string
  aliases?: string[]
}) {
  return request<ApiTeam>('/api/v1/teams', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function updateTeam(
  teamId: string,
  payload: Record<string, unknown>,
) {
  return request<ApiTeam>(`/api/v1/teams/${teamId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export async function deleteTeam(teamId: string) {
  return request<ApiTeam>(`/api/v1/teams/${teamId}`, {
    method: 'DELETE',
  })
}

export async function addRosterEntry(
  teamId: string,
  payload: Record<string, unknown>,
) {
  return request<Record<string, unknown>>(`/api/v1/teams/${teamId}/rosters`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function replaceCurrentRoster(
  teamId: string,
  payload: {
    players: string[]
    staff: Array<{ display_name: string; role: 'coach' | 'analyst' }>
    effective_from?: string
  },
) {
  return request<{
    team_id: string
    players: string[]
    staff: Array<{ display_name: string; role: 'coach' | 'analyst' }>
    effective_from: string
  }>(`/api/v1/teams/${teamId}/rosters/current`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

export async function createTeamModelScope(
  teamId: string,
  payload: {
    source_model_run_id: string
    style_epoch?: string | null
    reason: string
  },
) {
  return request<ApiModelRun>(`/api/v1/teams/${teamId}/model-scope`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function fetchCompetitionTeams(competitionId: string) {
  return request<ApiCompetitionTeam[]>(
    `/api/v1/competitions/${competitionId}/teams`,
  )
}

export async function addCompetitionTeam(
  competitionId: string,
  teamId: string,
  confirmed = true,
) {
  return request<ApiCompetitionTeam>(
    `/api/v1/competitions/${competitionId}/teams`,
    {
      method: 'POST',
      body: JSON.stringify({ team_id: teamId, confirmed }),
    },
  )
}

export async function autoImportCompetitionTeams(competitionId: string) {
  return request<Record<string, unknown>>(
    `/api/v1/competitions/${competitionId}/teams/auto-import`,
    { method: 'POST' },
  )
}

export async function fetchTactics() {
  return request<ApiTactic[]>('/api/v1/tactics')
}

export async function fetchTaxonomies() {
  return request<ApiTaxonomy[]>('/api/v1/tactics/taxonomies')
}

export async function createTacticTaxonomy(payload: {
  version: string
  code: string
  label: string
  description?: string | null
  parent_code?: string | null
}) {
  return request<ApiTaxonomy>('/api/v1/tactics/taxonomies', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function updateTacticTaxonomy(
  taxonomyId: string,
  payload: {
    code?: string
    label?: string
    description?: string | null
    parent_code?: string | null
    is_active?: boolean
  },
) {
  return request<ApiTaxonomy>(`/api/v1/tactics/taxonomies/${taxonomyId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export async function deleteTacticTaxonomy(taxonomyId: string) {
  return request<{ id: string; action: string; usage_count: number }>(
    `/api/v1/tactics/taxonomies/${taxonomyId}`,
    { method: 'DELETE' },
  )
}

export async function fetchTacticDetail(tacticId: string) {
  return request<ApiTacticDetail>(`/api/v1/tactics/${tacticId}`)
}

export async function addTacticEvidence(
  tacticId: string,
  payload: {
    evidence_type: 'vod' | 'screenshot' | 'annotation' | 'transcript'
    uri?: string | null
    timestamp_seconds?: number | null
    transcript?: string | null
    evidence_hash?: string | null
    observed_at?: string | null
  },
) {
  return request<Record<string, unknown>>(`/api/v1/tactics/${tacticId}/evidence`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function createTactic(payload: Record<string, unknown>) {
  return request<ApiTactic>('/api/v1/tactics', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function reviewTactic(
  tacticId: string,
  payload: { decision: 'accepted' | 'rejected'; reason: string },
) {
  return request<ApiTactic>(`/api/v1/tactics/${tacticId}/review`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function updateTactic(
  tacticId: string,
  payload: Record<string, unknown>,
) {
  return request<ApiTactic>(`/api/v1/tactics/${tacticId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export async function importTacticsFile(file: File, commit: boolean) {
  const form = new FormData()
  form.set('commit', String(commit))
  form.set('file', file)
  return request<ApiManualImportResult>('/api/v1/tactics/import/file', {
    method: 'POST',
    body: form,
  })
}

export async function importCompetitionTeamsFile(
  competitionId: string,
  file: File,
  commit: boolean,
) {
  const form = new FormData()
  form.set('competition_id', competitionId)
  form.set('commit', String(commit))
  form.set('file', file)
  return request<ApiManualImportResult>('/api/v1/imports/competition-teams/file', {
    method: 'POST',
    body: form,
  })
}

export async function importMatchesFile(
  competitionId: string,
  file: File,
  commit: boolean,
) {
  const form = new FormData()
  form.set('competition_id', competitionId)
  form.set('commit', String(commit))
  form.set('file', file)
  return request<ApiManualImportResult>('/api/v1/imports/matches/file', {
    method: 'POST',
    body: form,
  })
}

export async function importRoundsFile(file: File, commit: boolean) {
  const form = new FormData()
  form.set('commit', String(commit))
  form.set('file', file)
  return request<ApiManualImportResult>('/api/v1/imports/rounds/file', {
    method: 'POST',
    body: form,
  })
}

export async function importR6tvZipBatch(
  competitionId: string,
  files: File[],
  commit: boolean,
  rightsAttested: boolean,
) {
  const form = new FormData()
  form.set('competition_id', competitionId)
  form.set('commit', String(commit))
  form.set('rights_attested', String(rightsAttested))
  files.forEach((file) => form.append('files', file))
  return request<ApiManualImportResult>('/api/v1/imports/r6tv/zip-batch', {
    method: 'POST',
    body: form,
  })
}

export async function fetchFeedback() {
  return request<ApiFeedback[]>('/api/v1/feedback')
}

export async function fetchFeedbackDiff(predictionId: string) {
  return request<{
    prediction_id: string
    prediction: Record<string, unknown>
    feedback: Array<Record<string, unknown>>
    differences: Array<{
      feedback_id: string
      changed_fields: string[]
      actual_sequence: unknown
    }>
    review_status: string
  }>(`/api/v1/feedback/diff/${predictionId}`)
}

export async function fetchPredictions(predictionType?: string) {
  const query = predictionType
    ? `?prediction_type=${encodeURIComponent(predictionType)}`
    : ''
  return request<ApiPrediction[]>(`/api/v1/predictions${query}`)
}

export async function reviewFeedback(
  feedbackId: string,
  payload: { decision: 'accepted' | 'rejected'; note: string },
) {
  return request<ApiFeedback>(`/api/v1/feedback/${feedbackId}/review`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function createFeedback(payload: Record<string, unknown>) {
  return request<ApiFeedback>('/api/v1/feedback', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function exportCandidateFeedback() {
  return request<ApiCandidateFeedbackExport>('/api/v1/feedback/export/candidates')
}

export async function fetchMatches(competitionId?: string) {
  const query = competitionId
    ? `?competition_id=${encodeURIComponent(competitionId)}`
    : ''
  return request<ApiMatch[]>(`/api/v1/matches${query}`)
}

export async function fetchMapPools(competitionId?: string) {
  const query = competitionId
    ? `?competition_id=${encodeURIComponent(competitionId)}`
    : ''
  return request<ApiMapPool[]>(`/api/v1/map-pools${query}`)
}

export async function createMatch(payload: {
  competition_id: string
  team_a_id: string
  team_b_id: string
  scheduled_at: string
  best_of: 1 | 3 | 5
  rules_version: string
  map_pool_version_id: string
  data_snapshot_id: string
  stage?: string | null
  external_ref?: string | null
  match_maps?: string[] | null
}) {
  return request<ApiMatch>('/api/v1/matches', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function fetchCapabilities() {
  return request<ApiCapabilities>('/api/v1/capabilities')
}

export async function fetchSnapshots() {
  return request<ApiSnapshot[]>('/api/v1/snapshots')
}

export async function fetchDataQuality(snapshotId: string) {
  return request<ApiDataQualityReport>(
    `/api/v1/data-quality/${snapshotId}`,
  )
}

export async function fetchModels() {
  return request<ApiModelRun[]>('/api/v1/models')
}

export async function trainBaselines(payload: {
  snapshot_id: string
  rules_version: string
}) {
  return request<{
    snapshot_id: string
    status: string
    model_runs: ApiModelRun[]
    warnings: string[]
  }>('/api/v1/models/train-baselines', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function fetchDriftEvents() {
  return request<ApiDriftEvent[]>('/api/v1/models/drift')
}

export async function fetchModelReleases() {
  return request<ApiModelRelease[]>('/api/v1/models/releases')
}

export async function fetchReviews() {
  return request<ApiReview[]>('/api/v1/reviews')
}

export async function decideReview(
  reviewId: string,
  payload: {
    decision: 'verified' | 'rejected'
    reason: string
    expected_version: number
  },
) {
  return request<ApiReview>(`/api/v1/reviews/${reviewId}/decision`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function revokeReview(
  reviewId: string,
  payload: { reason: string; expected_version: number },
) {
  return request<ApiReview>(`/api/v1/reviews/${reviewId}/revoke`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function advanceModel(
  modelId: string,
  payload: {
    reason: string
    evidence: Record<string, unknown>
    advance_to: 'evaluated' | 'shadow' | 'approved' | 'production'
  },
) {
  return request<Record<string, unknown>>(`/api/v1/models/${modelId}/release`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function rollbackModel(
  modelType: string,
  payload: { target_model_run_id: string; reason: string },
) {
  return request<Record<string, unknown>>(`/api/v1/models/${modelType}/rollback`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function rejectModel(modelId: string, reason: string) {
  return request<Record<string, unknown>>(`/api/v1/models/${modelId}/reject`, {
    method: 'POST',
    body: JSON.stringify({ reason }),
  })
}

export async function fetchIngestJobs() {
  return request<ApiIngestJob[]>('/api/v1/ingest/jobs?limit=20')
}

export async function createIngestJob(payload: {
  job_type: string
  reason: string
  idempotency_key?: string
  source_snapshot_id?: string | null
  details?: Record<string, unknown>
}) {
  return request<ApiIngestJob>('/api/v1/ingest/jobs', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function searchTacticEvidence(params: {
  team_id?: string
  map_id?: string
  query?: string
  limit?: number
}) {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== '') search.set(key, String(value))
  })
  return request<Array<Record<string, unknown>>>(
    `/api/v1/tactics/evidence/search?${search.toString()}`,
  )
}

export async function subscribeIngestJob(
  jobId: string,
  onEvent: (event: ApiIngestJobEvent) => void,
  signal?: AbortSignal,
) {
  const headers = new Headers()
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`)
  const response = await fetch(`${API_BASE_URL}/api/v1/ingest/jobs/${jobId}/events`, {
    headers,
    signal,
  })
  if (!response.ok || !response.body) {
    throw new ApiError(response.status, 'sse_unavailable', '任务状态流不可用')
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const events = buffer.split('\n\n')
    buffer = events.pop() ?? ''
    for (const block of events) {
      const dataLine = block
        .split('\n')
        .find((line) => line.startsWith('data:'))
      if (!dataLine) continue
      try {
        onEvent(JSON.parse(dataLine.slice(5).trim()) as ApiIngestJobEvent)
      } catch {
        // Ignore malformed diagnostics from the local stream.
      }
    }
  }
}

export async function fetchUsers() {
  return request<ApiUser[]>('/api/v1/users')
}

export async function inviteGuest(payload: {
  username: string
  email: string
  display_name: string
  temporary_password: string
}) {
  return request<ApiUser>('/api/v1/users/invite', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function createAnalyst(payload: {
  username: string
  email: string
  display_name: string
  temporary_password: string
}) {
  return request<ApiUser>('/api/v1/users/analysts', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function deactivateUser(userId: string) {
  return request<ApiUser>(`/api/v1/users/${userId}/deactivate`, {
    method: 'POST',
  })
}

export async function reactivateUser(userId: string) {
  return request<ApiUser>(`/api/v1/users/${userId}/reactivate`, {
    method: 'POST',
  })
}

export async function revokeUser(userId: string, reason: string) {
  return request<ApiUser>(`/api/v1/users/${userId}/revoke`, {
    method: 'POST',
    body: JSON.stringify({ reason }),
  })
}

export async function fetchAudit(limit = 100) {
  return request<ApiAuditEvent[]>(`/api/v1/audit?limit=${limit}`)
}

export async function createMapPrediction(payload: Record<string, unknown>) {
  return request<ApiPrediction>('/api/v1/predictions/map', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function createVetoPrediction(payload: Record<string, unknown>) {
  return request<ApiPrediction>('/api/v1/predictions/veto', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function createSeriesDecision(payload: Record<string, unknown>) {
  return request<ApiPrediction>('/api/v1/predictions/series-decision', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function simulateSeries(payload: {
  team_a_map_probability: number
  team_b_map_probability: number
  best_of: 1 | 3 | 5
  simulations?: number
  seed?: number
}) {
  return request<ApiSeriesSimulation>('/api/v1/predictions/simulate', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function signDecision(
  predictionId: string,
  payload: Record<string, unknown>,
) {
  return request<ApiDecision>(`/api/v1/predictions/${predictionId}/decision`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
