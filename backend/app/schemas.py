from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

DEFAULT_COMPETITION_MAP_POOL = [
    "bank",
    "border",
    "chalet",
    "clubhouse",
    "fortress",
    "kafe-dostoyevsky",
    "lair",
    "nighthaven-labs",
    "villa",
]


def _normalize_optional_player_lineup(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    normalized = [player.strip() for player in value]
    if any(not player for player in normalized):
        raise ValueError("参赛选手不能为空")
    if len({player.casefold() for player in normalized}) != 5:
        raise ValueError("参赛选手必须恰好包含 5 位唯一选手")
    return normalized


def _validate_outcome_counts(
    win_count: int | None,
    loss_count: int | None,
) -> None:
    if (win_count is None) != (loss_count is None):
        raise ValueError("win_count and loss_count must be provided together")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TokenRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: "UserRead"


class UserRead(ORMModel):
    id: UUID
    username: str
    email: str | None
    display_name: str
    role: str
    password_setup_required: bool
    is_active: bool
    revoked_at: datetime | None


class UserInviteRequest(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    email: str = Field(min_length=5, max_length=200)
    display_name: str = Field(min_length=2, max_length=120)
    temporary_password: str = Field(min_length=12, max_length=200)


class AnalystCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    email: str = Field(min_length=5, max_length=200)
    display_name: str = Field(min_length=2, max_length=120)
    temporary_password: str = Field(min_length=12, max_length=200)


class UserRevokeRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=500)


class CompetitionCreate(BaseModel):
    slug: str = Field(min_length=2, max_length=120)
    name: str = Field(min_length=2, max_length=200)
    stage: str | None = None
    region: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    map_pool: list[str] = Field(
        default_factory=lambda: list(DEFAULT_COMPETITION_MAP_POOL),
        min_length=7,
        max_length=9,
    )
    map_pool_version: str = Field(default="MAP-POOL-MANUAL-v1", min_length=2, max_length=80)
    source_as_of: datetime | None = None

    @model_validator(mode="after")
    def validate_map_pool(self) -> "CompetitionCreate":
        normalized = [map_id.strip() for map_id in self.map_pool]
        if any(not map_id for map_id in normalized):
            raise ValueError("map_pool entries must not be empty")
        if len(normalized) not in {7, 9}:
            raise ValueError("map_pool must contain seven or nine maps")
        if len(set(normalized)) != len(normalized):
            raise ValueError("map_pool must contain unique maps")
        self.map_pool = normalized
        if self.ends_at and self.starts_at and self.ends_at < self.starts_at:
            raise ValueError("competition end time must not precede start time")
        return self


class CompetitionRead(ORMModel):
    id: UUID
    slug: str
    name: str
    stage: str | None
    region: str | None
    status: str
    license_status: str
    starts_at: datetime | None
    ends_at: datetime | None


class MapPoolVersionCreate(BaseModel):
    version: str = Field(min_length=2, max_length=80)
    maps: list[str] = Field(min_length=7, max_length=9)
    active_from: datetime | None = None
    patch_version: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def validate_maps(self) -> "MapPoolVersionCreate":
        normalized = [map_id.strip() for map_id in self.maps]
        if len(normalized) not in {7, 9}:
            raise ValueError("maps must contain seven or nine entries")
        if any(not map_id for map_id in normalized):
            raise ValueError("map ids must not be empty")
        if len(set(normalized)) != len(normalized):
            raise ValueError("maps must be unique")
        self.maps = normalized
        return self


class TeamCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    short_name: str = Field(min_length=1, max_length=40)
    region: str = Field(min_length=1, max_length=80)
    aliases: list[str] = Field(default_factory=list)


class TeamRead(ORMModel):
    id: UUID
    name: str
    short_name: str
    region: str
    aliases: list[str]
    is_active: bool
    default_style_epoch: str


class TeamUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    short_name: str | None = Field(default=None, min_length=1, max_length=40)
    region: str | None = Field(default=None, min_length=1, max_length=80)
    aliases: list[str] | None = None
    is_active: bool | None = None
    default_style_epoch: str | None = Field(default=None, min_length=1, max_length=40)


class RosterCreate(BaseModel):
    player_handle: str = Field(min_length=1, max_length=100)
    player_name: str | None = Field(default=None, max_length=160)
    role: str | None = Field(default=None, max_length=60)
    valid_from: date
    valid_to: date | None = None


class RosterRead(ORMModel):
    id: UUID
    team_id: UUID
    player_handle: str
    player_name: str | None
    role: str | None
    valid_from: date
    valid_to: date | None
    is_active: bool
    review_status: str
    source_snapshot_id: UUID | None


class TeamStaffMember(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    role: Literal["coach", "analyst"]


class CurrentRosterUpdate(BaseModel):
    players: list[str] = Field(min_length=5, max_length=5)
    staff: list[TeamStaffMember] = Field(default_factory=list, max_length=20)
    effective_from: date = Field(default_factory=date.today)

    @model_validator(mode="after")
    def validate_roster(self) -> "CurrentRosterUpdate":
        players = [player.strip() for player in self.players]
        if any(not player for player in players):
            raise ValueError("all five player handles are required")
        if len({player.casefold() for player in players}) != 5:
            raise ValueError("players must contain five unique handles")
        staff = [
            TeamStaffMember(
                display_name=member.display_name.strip(),
                role=member.role,
            )
            for member in self.staff
            if member.display_name.strip()
        ]
        if sum(member.role == "coach" for member in staff) > 1:
            raise ValueError("at most one coach is allowed")
        identities = [
            (member.display_name.casefold(), member.role)
            for member in staff
        ]
        if len(set(identities)) != len(identities):
            raise ValueError("staff members must be unique")
        self.players = players
        self.staff = staff
        return self


class MatchCreate(BaseModel):
    competition_id: UUID
    team_a_id: UUID
    team_b_id: UUID
    scheduled_at: datetime
    best_of: Literal[1, 3, 5] = 3
    rules_version: str = Field(min_length=2, max_length=80)
    map_pool_version_id: UUID
    data_snapshot_id: UUID
    stage: str | None = None
    external_ref: str | None = Field(default=None, max_length=120)
    match_maps: list[str] | None = Field(
        default=None,
        min_length=7,
        max_length=9,
    )

    @model_validator(mode="after")
    def validate_teams(self) -> "MatchCreate":
        if self.team_a_id == self.team_b_id:
            raise ValueError("team_a_id and team_b_id must differ")
        if not self.rules_version.startswith(f"BO{self.best_of}-"):
            raise ValueError("rules_version must match best_of")
        if self.match_maps is not None:
            normalized_maps = [map_id.strip() for map_id in self.match_maps]
            if any(not map_id for map_id in normalized_maps):
                raise ValueError("match_maps entries must not be empty")
            if len(normalized_maps) not in {7, 9}:
                raise ValueError("match_maps must contain seven or nine unique maps")
            if len(set(normalized_maps)) != len(normalized_maps):
                raise ValueError("match_maps must contain unique maps")
            if len(normalized_maps) == 9 and not self.rules_version.endswith(
                "v2.2-nine-map"
            ):
                raise ValueError("nine match maps require a nine-map rules version")
            if len(normalized_maps) == 7 and "nine-map" in self.rules_version:
                raise ValueError("seven match maps require a seven-map rules version")
            self.match_maps = normalized_maps
        return self


class TeamModelScopeCreate(BaseModel):
    source_model_run_id: UUID
    style_epoch: str | None = Field(default=None, max_length=80)
    reason: str = Field(min_length=2, max_length=500)


class CompetitionTeamCreate(BaseModel):
    team_id: UUID
    confirmed: bool = True


class CompetitionTeamRead(ORMModel):
    id: UUID
    competition_id: UUID
    team_id: UUID
    confirmed: bool
    source_snapshot_id: UUID | None
    confirmed_at: datetime | None


class ManualTeamRow(BaseModel):
    team_name: str = Field(min_length=2, max_length=160)
    team_short_name: str = Field(min_length=1, max_length=40)
    region: str = Field(min_length=1, max_length=80)
    aliases: list[str] = Field(default_factory=list)
    confirmed: bool = True


class ManualTeamImportRequest(BaseModel):
    competition_id: UUID
    rows: list[ManualTeamRow] = Field(min_length=1, max_length=200)
    commit: bool = False
    source_name: str = Field(default="analyst-manual-input", max_length=200)
    idempotency_key: str | None = Field(default=None, max_length=180)


class ManualImportResult(BaseModel):
    job_id: UUID
    status: str
    idempotent_replay: bool = False
    success_count: int
    failure_count: int
    new_count: int = 0
    update_count: int = 0
    conflict_count: int = 0
    ignored_count: int = 0
    error_count: int = 0
    rows: list[dict[str, Any]]
    snapshot_id: UUID | None = None
    manual_only: Literal[True] = True
    liquipedia_configured: bool = False
    cleanup: dict[str, Any] | None = None


class IngestJobRead(ORMModel):
    id: UUID
    channel: str
    job_type: str
    status: str
    input_hash: str
    source_snapshot_id: UUID | None
    created_by: UUID
    started_at: datetime | None
    finished_at: datetime | None
    success_count: int
    failure_count: int
    details_json: dict[str, Any]
    error_message: str | None
    created_at: datetime


class IngestJobCreate(BaseModel):
    job_type: str = Field(default="manual_refresh", min_length=2, max_length=80)
    reason: str = Field(default="analyst_requested_refresh", min_length=2, max_length=500)
    idempotency_key: str | None = Field(default=None, max_length=180)
    source_snapshot_id: UUID | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class ManualOverrideCreate(BaseModel):
    target_table: str = Field(min_length=2, max_length=80)
    target_id: str = Field(min_length=1, max_length=120)
    field_name: str = Field(min_length=1, max_length=120)
    original_value: Any | None = None
    proposed_value: Any
    reason_code: str = Field(min_length=1, max_length=40)
    reason_text: str = Field(min_length=2, max_length=1000)
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_snapshot_id: UUID | None = None


class ManualOverrideDecision(BaseModel):
    decision: Literal["verified", "rejected"]
    reason: str = Field(min_length=2, max_length=500)
    expected_version: int = Field(ge=1)


class ManualOverrideRevoke(BaseModel):
    reason: str = Field(min_length=2, max_length=500)
    expected_version: int = Field(ge=1)


class ManualOverrideRead(ORMModel):
    id: UUID
    target_table: str
    target_id: str
    field_name: str
    original_value: Any | None
    proposed_value: Any
    status: str
    reason_code: str
    reason_text: str
    confidence: float | None
    requested_by: UUID
    reviewed_by: UUID | None
    source_snapshot_id: UUID | None
    reviewed_at: datetime | None
    row_version: int
    created_at: datetime


class SourceSnapshotRead(ORMModel):
    id: UUID
    source_type: str
    source_url: str | None
    source_revision: str | None
    retrieved_at: datetime
    content_hash: str
    parser_version: str
    as_of_time: datetime
    status: str
    license_status: str
    published_at: datetime | None
    published_by: UUID | None
    immutable: bool


class TacticCreate(BaseModel):
    team_id: UUID
    map_id: str = Field(min_length=1, max_length=80)
    side: Literal["attack", "defense"] = "attack"
    opponent_team_id: UUID
    lineup: list[str] = Field(min_length=5, max_length=5)
    player_lineup: list[str] | None = Field(default=None, min_length=5, max_length=5)
    sample_count: int = Field(default=1, ge=0, le=1_000_000)
    win_count: int | None = Field(default=None, ge=0, le=1_000_000)
    loss_count: int | None = Field(default=None, ge=0, le=1_000_000)
    tactic_type: str = Field(min_length=1, max_length=160)
    target_site: str | None = Field(default=None, max_length=100)
    tempo: str | None = Field(default=None, max_length=80)
    description: str | None = None
    style_epoch: str = Field(min_length=1, max_length=80)
    taxonomy_version: str = Field(default="TAX-3.2", max_length=40)
    match_id: UUID | None = None
    round_id: UUID | None = None
    ban_context: list[str] | dict[str, Any]
    source_snapshot_id: UUID | None = None

    @model_validator(mode="after")
    def validate_lineup(self) -> "TacticCreate":
        normalized = [operator.strip().lower() for operator in self.lineup]
        if any(not operator for operator in normalized):
            raise ValueError("阵容中的干员不能为空")
        if len(set(normalized)) != 5:
            raise ValueError("阵容必须恰好包含 5 个唯一干员")
        self.player_lineup = _normalize_optional_player_lineup(self.player_lineup)
        _validate_outcome_counts(self.win_count, self.loss_count)
        if self.team_id == self.opponent_team_id:
            raise ValueError("对战双方不能是同一支队伍")
        if not self.ban_context:
            raise ValueError("双方禁选上下文不能为空；未知状态必须显式标记")
        return self


class TacticTaxonomyCreate(BaseModel):
    version: str = Field(default="TAX-3.2", min_length=2, max_length=40)
    parent_code: str | None = Field(default=None, max_length=80)
    code: str = Field(min_length=2, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    label: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)


class TacticTaxonomyUpdate(BaseModel):
    parent_code: str | None = Field(default=None, max_length=80)
    code: str | None = Field(
        default=None,
        min_length=2,
        max_length=80,
        pattern=r"^[A-Za-z0-9._-]+$",
    )
    label: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class TacticRead(ORMModel):
    id: UUID
    team_id: UUID
    match_id: UUID | None
    round_id: UUID | None
    map_id: str
    side: str
    opponent_team_id: UUID
    ban_context_json: list[str] | dict[str, Any]
    lineup: list[str]
    player_lineup: list[str] | None
    sample_count: int
    win_count: int | None
    loss_count: int | None
    tactic_type: str
    target_site: str | None
    tempo: str | None
    description: str | None
    review_status: str
    style_epoch: str
    taxonomy_version: str
    source_snapshot_id: UUID | None
    reviewer_a_id: UUID | None
    reviewer_b_id: UUID | None
    reviewed_at: datetime | None
    created_at: datetime


class TacticReviewRequest(BaseModel):
    decision: Literal["accepted", "rejected"]
    reason: str = Field(min_length=2, max_length=500)
    reviewer_b_id: UUID | None = None


class TacticUpdate(BaseModel):
    lineup: list[str] | None = Field(default=None, min_length=5, max_length=5)
    player_lineup: list[str] | None = Field(default=None, min_length=5, max_length=5)
    sample_count: int | None = Field(default=None, ge=0, le=1_000_000)
    win_count: int | None = Field(default=None, ge=0, le=1_000_000)
    loss_count: int | None = Field(default=None, ge=0, le=1_000_000)
    tactic_type: str | None = Field(default=None, min_length=1, max_length=160)
    target_site: str | None = Field(default=None, max_length=100)
    tempo: str | None = Field(default=None, max_length=80)
    description: str | None = None
    ban_context: list[str] | dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_lineup(self) -> "TacticUpdate":
        if self.lineup is not None:
            normalized = [operator.strip().lower() for operator in self.lineup]
            if any(not operator for operator in normalized) or len(set(normalized)) != 5:
                raise ValueError("阵容必须恰好包含 5 个唯一干员")
        if self.player_lineup is not None:
            self.player_lineup = _normalize_optional_player_lineup(self.player_lineup)
        if "win_count" in self.model_fields_set or "loss_count" in self.model_fields_set:
            _validate_outcome_counts(self.win_count, self.loss_count)
        if self.ban_context is not None and not self.ban_context:
            raise ValueError("双方禁选上下文不能为空；未知状态必须显式标记")
        return self


class TacticEvidenceCreate(BaseModel):
    evidence_type: Literal["vod", "screenshot", "annotation", "transcript"] = "vod"
    uri: str | None = Field(default=None, max_length=1000)
    timestamp_seconds: int | None = Field(default=None, ge=0, le=86_400)
    transcript: str | None = Field(default=None, max_length=5000)
    evidence_hash: str | None = Field(default=None, min_length=8, max_length=128)
    observed_at: datetime | None = None

    @model_validator(mode="after")
    def validate_evidence_source(self) -> "TacticEvidenceCreate":
        if not any((self.uri, self.transcript, self.evidence_hash)):
            raise ValueError("证据至少需要 URI、转写文本或显式哈希")
        return self


class TacticEvidenceRead(ORMModel):
    id: UUID
    tactic_record_id: UUID
    evidence_type: str
    uri: str | None
    timestamp_seconds: int | None
    evidence_hash: str
    transcript: str | None
    observed_at: datetime | None
    source_snapshot_id: UUID | None
    reviewed_by: UUID | None
    review_status: str
    created_at: datetime


class PredictionRequest(BaseModel):
    match_id: UUID
    data_snapshot_id: UUID
    acting_team_id: UUID
    target_team_id: UUID
    rules_version: str = Field(min_length=2, max_length=80)
    map_id: str | None = None
    side: Literal["attack", "defense"] | None = None
    prediction_stage: Literal["pre_match", "post_ban", "post_lineup"] = "pre_match"
    scenario: Literal["baseline", "optimistic", "pessimistic"] = "baseline"


class ProbabilityResult(BaseModel):
    mean: float
    lower_90: float
    upper_90: float
    effective_sample_size: float
    prediction_status: str
    target: str
    side: str | None
    p_advantage_positive: float


class PredictionEnvelope(BaseModel):
    prediction_id: UUID
    prediction_type: str
    prediction_stage: str
    team_a_id: UUID
    team_b_id: UUID
    acting_team_id: UUID
    data_snapshot_id: UUID
    rules_version: str
    model_id: UUID
    generated_at: datetime
    status: str
    probabilities: dict[str, Any]
    intervals: dict[str, Any]
    evidence: dict[str, Any]
    scenarios: list[dict[str, Any]]
    warnings: list[str]


class DecisionCreate(BaseModel):
    selected_action: dict[str, Any]
    model_action: dict[str, Any] | None = None
    reason_code: str = Field(min_length=1, max_length=40)
    note: str | None = Field(default=None, max_length=1000)
    confidence_at_sign: float | None = Field(default=None, ge=0, le=1)


class DecisionRead(ORMModel):
    id: UUID
    prediction_id: UUID
    analyst_id: UUID
    selected_action_json: dict[str, Any]
    model_action_json: dict[str, Any] | None
    reason_code: str
    note: str | None
    signed_at: datetime
    signature_hash: str


class VetoPredictionRequest(BaseModel):
    match_id: UUID
    data_snapshot_id: UUID
    acting_team_id: UUID
    other_team_id: UUID
    rules_version: str = Field(default="BO3-v2.1-alpha", max_length=80)
    remaining_maps: list[str] = Field(min_length=1, max_length=9)
    sequence_index: int = Field(ge=0, le=20)
    action_type: Literal["BAN_MAP", "PICK_MAP"] = "PICK_MAP"
    scenario: Literal["baseline", "optimistic", "pessimistic"] = "baseline"


class TacticPredictionRequest(BaseModel):
    match_id: UUID
    data_snapshot_id: UUID
    team_id: UUID
    rules_version: str = Field(min_length=2, max_length=80)
    map_id: str = Field(min_length=1, max_length=80)
    lineup: list[str] = Field(default_factory=list, max_length=5)
    tags: list[str] = Field(default_factory=list)
    prediction_stage: Literal["pre_match", "post_ban", "post_lineup"] = "pre_match"

    @model_validator(mode="after")
    def validate_lineup(self) -> "TacticPredictionRequest":
        if self.lineup and len({operator.casefold() for operator in self.lineup}) != len(
            self.lineup
        ):
            raise ValueError("阵容必须是无序且唯一的干员集合")
        return self


class SeriesSimulationRequest(BaseModel):
    team_a_map_probability: float = Field(gt=0, lt=1)
    team_b_map_probability: float = Field(gt=0, lt=1)
    best_of: Literal[1, 3, 5] = 3
    simulations: int = Field(default=2000, ge=200, le=50_000)
    seed: int = 42017

    @model_validator(mode="after")
    def validate_probabilities(self) -> "SeriesSimulationRequest":
        if abs(self.team_a_map_probability + self.team_b_map_probability - 1) > 0.15:
            raise ValueError("双方条件概率必须接近互补，不能在未说明目标时直接拼接")
        return self


class SeriesSimulationResult(BaseModel):
    mean: float
    p10: float
    upper_90: float
    simulations: int
    seed: int
    warnings: list[str] = Field(default_factory=list)


class SeriesDecisionAction(BaseModel):
    action_id: str = Field(min_length=1, max_length=100)
    label: str = Field(min_length=1, max_length=160)
    map_id: str = Field(min_length=1, max_length=80)
    side: Literal["attack", "defense"] = "attack"
    target_team_map_probability: float | None = Field(default=None, gt=0, lt=1)
    counterparty_map_probability: float | None = Field(default=None, gt=0, lt=1)

    @model_validator(mode="after")
    def probabilities_are_complementary(self) -> "SeriesDecisionAction":
        if (self.target_team_map_probability is None) != (
            self.counterparty_map_probability is None
        ):
            raise ValueError("both supplied map probabilities must be present")
        if (
            self.target_team_map_probability is not None
            and self.counterparty_map_probability is not None
            and abs(self.target_team_map_probability + self.counterparty_map_probability - 1) > 0.15
        ):
            raise ValueError("actions require near-complementary map probabilities")
        return self


class SeriesDecisionRequest(BaseModel):
    match_id: UUID
    data_snapshot_id: UUID
    acting_team_id: UUID
    target_team_id: UUID
    rules_version: str = Field(min_length=2, max_length=80)
    prediction_stage: Literal["pre_match", "post_ban", "post_lineup"] = "pre_match"
    best_of: Literal[1, 3, 5] = 3
    simulations: int = Field(default=2000, ge=200, le=50_000)
    seed: int = 42017
    actions: list[SeriesDecisionAction] = Field(min_length=1, max_length=8)


class FeedbackCreate(BaseModel):
    prediction_id: UUID
    actual_sequence: dict[str, Any] | list[dict[str, Any]]
    correction_type: Literal["fact", "label", "rule", "style", "reward"]
    original_value: Any
    corrected_value: Any | None = None
    reason_code: str = Field(min_length=1, max_length=40)
    reason_text: str = Field(min_length=2, max_length=2000)
    evidence: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_correction(self) -> "FeedbackCreate":
        if self.original_value is None:
            raise ValueError("original_value is required for auditable corrections")
        if not self.actual_sequence:
            raise ValueError("actual_sequence must not be empty")
        if not self.evidence:
            raise ValueError("evidence must identify a verifiable source")
        return self


class FeedbackRead(ORMModel):
    id: UUID
    prediction_id: UUID
    actual_sequence_json: dict[str, Any] | list[dict[str, Any]]
    correction_type: str
    original_value_json: Any | None
    corrected_value_json: Any | None
    reason_code: str
    reason_text: str
    evidence_json: dict[str, Any]
    rules_version: str | None
    source_snapshot_id: UUID | None
    team_a_id: UUID
    team_b_id: UUID
    acting_team_id: UUID
    target_team_id: UUID | None
    review_status: str
    entered_by: UUID
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    created_at: datetime


class FeedbackReviewRequest(BaseModel):
    decision: Literal["accepted", "rejected"]
    note: str = Field(min_length=2, max_length=500)


class ModelRunRead(ORMModel):
    id: UUID
    model_type: str
    version: str
    algorithm: str
    scope_type: str
    scope_id: str | None
    team_id: UUID | None
    training_snapshot_id: UUID | None
    rules_version: str | None
    taxonomy_version: str | None
    style_epoch: str | None
    status: str
    metrics_json: dict[str, Any]
    model_card_json: dict[str, Any]
    random_seed: int
    code_commit: str | None
    dependency_lock_hash: str | None
    artifact_hash: str | None
    trained_at: datetime | None
    evaluated_at: datetime | None
    created_at: datetime


class MatchRead(ORMModel):
    id: UUID
    competition_id: UUID
    team_a_id: UUID
    team_b_id: UUID
    scheduled_at: datetime
    best_of: int
    rules_version: str
    map_pool_version_id: UUID
    data_snapshot_id: UUID | None
    stage: str | None
    status: str
    external_ref: str | None


class RuleTreeRequest(BaseModel):
    team_a_id: UUID
    team_b_id: UUID
    map_pool: list[str] = Field(min_length=7, max_length=9)

    @model_validator(mode="after")
    def validate_map_count(self) -> "RuleTreeRequest":
        if len(self.map_pool) not in {7, 9}:
            raise ValueError("map_pool must contain seven or nine maps")
        return self


class RuleTreeResult(BaseModel):
    rules_version: str
    best_of: int
    test_fixture: bool
    steps: list[dict[str, str]]
    leaf_count: int
    all_completed: bool
    selected_map_count_distribution: dict[int, int]
    state_hash_algorithm: str


class ModelReleaseRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=500)
    evidence: dict[str, Any] = Field(default_factory=dict)
    advance_to: Literal["evaluated", "shadow", "approved", "production"]


class RollbackRequest(BaseModel):
    target_model_run_id: UUID
    reason: str = Field(min_length=2, max_length=500)


class ModelRejectRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=500)


class TrainModelsRequest(BaseModel):
    snapshot_id: UUID
    rules_version: str = Field(default="BO3-v2.1-alpha", max_length=80)


class TrainingResult(BaseModel):
    snapshot_id: UUID
    status: str
    model_runs: list[ModelRunRead]
    warnings: list[str] = Field(default_factory=list)


class AuditRead(ORMModel):
    id: UUID
    actor_name: str
    actor_role: str
    action: str
    object_type: str
    object_id: str | None
    result: str
    reason: str
    created_at: datetime


TokenResponse.model_rebuild()
