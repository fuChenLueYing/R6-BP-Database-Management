export type ApiRole = 'admin' | 'analyst' | 'guest'

export interface ApiUser {
  id: string
  username: string
  email: string | null
  display_name: string
  role: ApiRole
  password_setup_required: boolean
  is_active: boolean
  revoked_at: string | null
}

export interface ApiLoginResponse {
  access_token: string
  token_type: 'bearer'
  expires_at: string
  user: ApiUser
}

export interface ApiCompetition {
  id: string
  slug: string
  name: string
  stage: string | null
  region: string | null
  status: string
  license_status: string
  starts_at: string | null
  ends_at: string | null
}

export interface ApiCapabilities {
  roles: ApiRole[]
  manual_import: boolean
  liquipedia_api: boolean
  liquipedia_api_configured: boolean
  liquipedia_mode: string
  r6tv_api: boolean
  r6tv_mode: string
  r6tv_outbound_scraping: boolean
}

export interface ApiTeam {
  id: string
  name: string
  short_name: string
  region: string
  aliases: string[]
  is_active: boolean
  default_style_epoch: string
}

export interface ApiCompetitionTeam {
  id: string
  competition_id: string
  team_id: string
  confirmed: boolean
  source_snapshot_id: string | null
  confirmed_at: string | null
}

export interface ApiTeamProfile {
  team: ApiTeam
  active_roster: Array<{
    player_handle: string
    player_name: string | null
    role: string | null
    valid_from: string
    valid_to: string | null
  }>
  staff: Array<{
    display_name: string
    role: 'coach' | 'analyst'
    valid_from: string
    valid_to: string | null
  }>
  competitions: Array<{ id: string; slug: string; name: string }>
  models: Array<{
    id: string
    version: string
    model_type: string
    status: string
    team_scope: boolean
  }>
  model_scope: 'team' | 'fallback'
  tactic_record_count: number
  reviewed_tactic_count: number
  round_sample_count: number
  veto_sample_count: number
  top_tactic_types: Array<{ tactic_type: string; count: number }>
}

export interface ApiTactic {
  id: string
  team_id: string
  match_id: string | null
  round_id: string | null
  map_id: string
  side: 'attack' | 'defense'
  opponent_team_id: string
  ban_context_json: string[] | Record<string, unknown>
  lineup: string[]
  player_lineup: string[] | null
  sample_count: number
  win_count: number | null
  loss_count: number | null
  tactic_type: string
  target_site: string | null
  tempo: string | null
  description: string | null
  review_status: string
  style_epoch: string
  taxonomy_version: string
  source_snapshot_id: string | null
  reviewer_a_id: string | null
  reviewer_b_id: string | null
  reviewed_at: string | null
  created_at: string
}

export interface ApiTaxonomy {
  id: string
  version: string
  parent_code: string | null
  code: string
  label: string
  description: string | null
}

export interface ApiTacticDetail {
  record: ApiTactic
  evidence: Array<{
    id: string
    evidence_type: string
    uri: string | null
    timestamp_seconds: number | null
    evidence_hash: string
    transcript: string | null
    observed_at: string | null
    source_snapshot_id: string | null
    review_status: string
  }>
}

export interface ApiManualImportResult {
  job_id: string
  status: string
  idempotent_replay: boolean
  success_count: number
  failure_count: number
  new_count: number
  update_count: number
  conflict_count: number
  ignored_count: number
  error_count: number
  rows: Array<Record<string, unknown>>
  snapshot_id: string | null
  manual_only: true
  liquipedia_configured: boolean
  cleanup?: {
    raw_files_persisted: boolean
    temporary_extraction_created: boolean
    upload_handles_closed: boolean
    policy: string
  } | null
}

export interface ApiFeedback {
  id: string
  prediction_id: string
  actual_sequence_json: Record<string, unknown> | Array<Record<string, unknown>>
  correction_type: string
  original_value_json: unknown
  corrected_value_json: unknown
  reason_code: string
  reason_text: string
  evidence_json: Record<string, unknown>
  rules_version: string | null
  source_snapshot_id: string | null
  team_a_id: string
  team_b_id: string
  acting_team_id: string
  target_team_id: string | null
  review_status: string
  entered_by: string
  reviewed_by: string | null
  reviewed_at: string | null
  created_at: string
}

export interface ApiMatch {
  id: string
  competition_id: string
  team_a_id: string
  team_b_id: string
  scheduled_at: string
  best_of: number
  rules_version: string
  map_pool_version_id: string
  data_snapshot_id: string | null
  stage: string | null
  status: string
  external_ref: string | null
}

export interface ApiMapPool {
  id: string
  competition_id: string
  version: string
  maps: string[]
  active_from: string
  active_to: string | null
  patch_version: string | null
  source_snapshot_id: string | null
}

export interface ApiSnapshot {
  id: string
  source_type: string
  source_url: string | null
  source_revision: string | null
  retrieved_at: string
  content_hash: string
  parser_version: string
  as_of_time: string
  status: string
  license_status: string
  published_at: string | null
  published_by: string | null
  immutable: boolean
}

export interface ApiDataQualityReport {
  snapshot_id: string
  as_of_time: string
  bp_completeness: number
  map_reconciliation: number
  team_completeness: number
  states_total: number
  states_with_actions: number
  map_results_total: number
  confirmed_competition_teams: number
  competition_teams_total: number
  source_traceable: boolean
  version_snapshot_bound: boolean
  license_status: string
  warnings: string[]
  publish_gate_passed: boolean
}

export interface ApiModelRun {
  id: string
  model_type: string
  version: string
  algorithm: string
  scope_type: string
  scope_id: string | null
  team_id: string | null
  training_snapshot_id: string | null
  rules_version: string | null
  taxonomy_version: string | null
  style_epoch: string | null
  status: string
  metrics_json: Record<string, unknown>
  model_card_json: Record<string, unknown>
  random_seed: number
  code_commit: string | null
  dependency_lock_hash: string | null
  artifact_hash: string | null
  trained_at: string | null
  evaluated_at: string | null
  created_at: string
}

export interface ApiModelRelease {
  id: string
  model_type: string
  model_run_id: string
  stage: string
  is_production_pointer: boolean
  approver_id: string | null
  reason: string | null
  released_at: string | null
}

export interface ApiDriftEvent {
  id: string
  team_id: string | null
  metric: string
  observed_value: number
  threshold: number
  status: string
  style_epoch: string | null
  recommended_action: string | null
}

export interface ApiReview {
  id: string
  target_table: string
  target_id: string
  field_name: string
  original_value: unknown
  proposed_value: unknown
  status: string
  reason_code: string
  reason_text: string
  confidence: number | null
  requested_by: string
  reviewed_by: string | null
  source_snapshot_id: string | null
  reviewed_at: string | null
  row_version: number
  created_at: string
}

export interface ApiIngestJob {
  id: string
  channel: string
  job_type: string
  status: string
  input_hash: string
  source_snapshot_id: string | null
  created_by: string
  started_at: string | null
  finished_at: string | null
  success_count: number
  failure_count: number
  details_json: Record<string, unknown>
  error_message: string | null
  created_at: string
}

export interface ApiIngestJobEvent {
  job_id: string
  status: string
  success_count: number
  failure_count: number
  source_snapshot_id: string | null
  error_message: string | null
}

export interface ApiPrediction {
  prediction_id: string
  prediction_type: string
  prediction_stage: string
  team_a_id: string
  team_b_id: string
  acting_team_id: string
  data_snapshot_id: string
  rules_version: string
  model_id: string
  generated_at: string
  status: string
  probabilities: Record<string, unknown>
  intervals: Record<string, unknown>
  evidence: Record<string, unknown>
  scenarios: Array<Record<string, unknown>>
  warnings: string[]
}

export interface ApiSeriesSimulation {
  mean: number
  p10: number
  upper_90: number
  simulations: number
  seed: number
  warnings: string[]
}

export interface ApiDecision {
  id: string
  prediction_id: string
  analyst_id: string
  reason_code: string
  note: string | null
  signed_at: string
  signature_hash: string
}

export interface ApiAuditEvent {
  id: string
  actor_name: string
  actor_role: ApiRole
  action: string
  object_type: string
  object_id: string | null
  result: string
  reason: string
  created_at: string
}

export interface ApiCandidateFeedbackExport {
  evidence_type: string
  training_allowed: boolean
  reason: string
  accepted_count: number
  rows: Array<Record<string, unknown>>
}
