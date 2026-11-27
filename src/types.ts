export type Role = 'admin' | 'analyst' | 'guest'

export type PageId =
  | 'pre-match'
  | 'bp-table'
  | 'teams'
  | 'snapshots'
  | 'review'
  | 'tactics'
  | 'feedback'
  | 'models'
  | 'access'

export type Tone = 'positive' | 'warning' | 'danger' | 'neutral' | 'info'

export interface MapStat {
  id: string
  name: string
  cnName: string
  code: string
  probability: number
  low: number
  high: number
  sample: number
  attackBias: number
  confidence: '高' | '中' | '低'
  color: string
  note: string
}

export interface Team {
  id: string
  shortName: string
  name: string
  region: string
  aliases?: string[]
  initials: string
  accent: string
  accentSoft: string
  roster: string[]
  staff?: Array<{
    displayName: string
    role: 'coach' | 'analyst'
  }>
  coverage: number
  vetoSamples: number
  tacticSamples: number
  modelScope: 'team' | 'fallback'
  epoch: string
  lastUpdated: string
  strengths: string[]
}

export interface SnapshotRow {
  id: string
  match: string
  competition: string
  source: 'Liquipedia' | 'R6TV ZIP' | '人工导入' | '赛事官方' | '手工录入' | 'API'
  cutoff: string
  completeness: number | null
  rows: number
  status: '已发布' | '待审核' | '部分成功' | '已阻断'
  hash: string
  owner: string
  sourceUrl?: string | null
  sourceRevision?: string | null
}

export interface ReviewItem {
  id: string
  match: string
  field: string
  source: string
  confidence: number
  status: '待审核' | '已通过' | '已拒绝' | '已撤销'
  original: string
  suggested: string
  reason: string
  reviewer?: string
  apiVersion?: number
  apiId?: string
  confidenceKnown?: boolean
  sourceSnapshot?: string | null
  requestedBy?: string
  targetId?: string
}

export interface TacticRecord {
  id: string
  teamId: string
  mapId: string
  side: '进攻' | '防守'
  name: string
  displayName?: string
  tags: string[]
  lineup: string[]
  playerLineup?: string[] | null
  evidence: string
  reviewed: boolean
  sample: number
  winCount?: number | null
  lossCount?: number | null
  apiId?: string
  teamLabel?: string
  teamFullLabel?: string
  taxonomyVersion?: string
  tacticType?: string
  targetSite?: string | null
  tempo?: string | null
  description?: string | null
  banContext?: string[]
  opponentTeamId?: string
  reviewerAId?: string | null
  reviewerBId?: string | null
}

export interface ModelRun {
  id: string
  name: string
  version: string
  type: string
  stage: '生产' | '候选' | '已评估' | '影子' | '已批准' | '已回滚' | '已拒绝'
  metricLabel: string
  metric: number
  baseline: number
  calibration: number
  updatedAt: string
  owner: string
  metricsJson?: Record<string, unknown>
  modelCardJson?: Record<string, unknown>
  trainingSnapshotId?: string | null
  rulesVersion?: string | null
  taxonomyVersion?: string | null
  artifactHash?: string | null
  codeCommit?: string | null
  dependencyLockHash?: string | null
  randomSeed?: number
}

export interface FeedbackComparison {
  id: string
  map: string
  predictedTop: string
  predictedProbability: number
  predictedInterval?: string
  actual: string
  originalValue?: string
  correctedValue?: string
  matched: boolean
  status: '待审核' | '已接受' | '已拒绝'
  apiFeedbackId?: string
  predictionId?: string
  teamAId?: string
  teamBId?: string
  actingTeamId?: string
  correctionType?: string
  reasonCode?: string
  reasonText?: string
  evidenceText?: string
  dataSnapshotId?: string
  rulesVersion?: string
  modelId?: string
  reviewedBy?: string | null
}

export interface AuditEvent {
  id: string
  actor: string
  role: Role
  action: string
  object: string
  result: '成功' | '拒绝'
  reason: string
  time: string
}
