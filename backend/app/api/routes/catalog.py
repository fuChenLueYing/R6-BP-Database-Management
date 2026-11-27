from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import distinct, func, select

from app.config import get_settings
from app.deps import AnalystUser, CurrentUser, DbSession
from app.domain.bp_rules import RuleError, start_state
from app.models import (
    Competition,
    CompetitionTeam,
    MapPoolVersion,
    MapResult,
    Match,
    ModelRelease,
    ModelRun,
    Roster,
    Round,
    SourceSnapshot,
    TacticRecord,
    Team,
    VetoAction,
    VetoState,
)
from app.schemas import (
    CompetitionCreate,
    CompetitionRead,
    CompetitionTeamCreate,
    CompetitionTeamRead,
    CurrentRosterUpdate,
    MapPoolVersionCreate,
    MatchCreate,
    MatchRead,
    ModelRunRead,
    RosterCreate,
    RosterRead,
    SourceSnapshotRead,
    TacticRead,
    TeamCreate,
    TeamModelScopeCreate,
    TeamRead,
    TeamUpdate,
)
from app.services.audit import append_audit_event
from app.utils import stable_hash

router = APIRouter(prefix="/api/v1", tags=["赛事目录"])


@router.get("/competitions", response_model=list[CompetitionRead])
def list_competitions(
    _: CurrentUser,
    db: DbSession,
    include_deleted: bool = Query(default=False),
) -> list[Competition]:
    statement = select(Competition).order_by(Competition.starts_at.desc())
    if not include_deleted:
        statement = statement.where(Competition.status != "deleted")
    return list(db.scalars(statement).all())


@router.post(
    "/competitions",
    response_model=CompetitionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_competition(
    request: CompetitionCreate,
    db: DbSession,
    actor: AnalystUser,
) -> Competition:
    existing = db.scalar(select(Competition).where(Competition.slug == request.slug))
    if existing is not None:
        raise HTTPException(status_code=409, detail={"code": "competition_slug_exists"})
    now = datetime.now(UTC)
    competition_values = request.model_dump(
        exclude={"map_pool", "map_pool_version", "source_as_of"}
    )
    competition = Competition(**competition_values, license_status="manual_attestation")
    db.add(competition)
    db.flush()
    snapshot = SourceSnapshot(
        source_type="manual_competition_bootstrap",
        source_url=None,
        retrieved_at=now,
        source_revision=f"competition-{competition.slug}-v1",
        content_hash=stable_hash(
            {
                "competition_slug": competition.slug,
                "map_pool": request.map_pool,
                "map_pool_version": request.map_pool_version,
                "created_by": str(actor.id),
            }
        ),
        parser_version="competition-bootstrap-v1",
        as_of_time=request.source_as_of or now,
        payload_json={
            "manual_analyst_attestation": True,
            "competition_id": str(competition.id),
            "map_pool": request.map_pool,
            "map_pool_version": request.map_pool_version,
        },
        status="verified",
        license_status="manual_attestation",
        published_by=actor.id,
        published_at=now,
        immutable=True,
    )
    db.add(snapshot)
    db.flush()
    map_pool = MapPoolVersion(
        competition_id=competition.id,
        version=request.map_pool_version,
        maps=request.map_pool,
        active_from=request.starts_at or now,
        source_snapshot_id=snapshot.id,
    )
    db.add(map_pool)
    db.flush()
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="competition_create",
        object_type="competition",
        object_id=competition.id,
        result="success",
        reason="manual_input",
        after_value={
            **request.model_dump(mode="json", exclude={"source_as_of"}),
            "snapshot_id": str(snapshot.id),
            "map_pool_version_id": str(map_pool.id),
        },
        object_hash=snapshot.content_hash,
    )
    db.commit()
    return competition


@router.post(
    "/competitions/{competition_id}/map-pools",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
)
def create_competition_map_pool(
    competition_id: UUID,
    request: MapPoolVersionCreate,
    db: DbSession,
    actor: AnalystUser,
) -> dict:
    competition = db.get(Competition, competition_id)
    if competition is None or competition.status == "deleted":
        raise HTTPException(status_code=404, detail={"code": "competition_not_found"})
    existing = db.scalar(
        select(MapPoolVersion).where(
            MapPoolVersion.competition_id == competition.id,
            MapPoolVersion.version == request.version,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail={"code": "map_pool_version_exists"})
    now = datetime.now(UTC)
    active_from = request.active_from or now
    snapshot = SourceSnapshot(
        source_type="manual_map_pool_update",
        source_url=None,
        retrieved_at=now,
        source_revision=f"{competition.slug}-{request.version}",
        content_hash=stable_hash(
            {
                "competition_id": str(competition.id),
                "version": request.version,
                "maps": request.maps,
                "analyst_id": str(actor.id),
            }
        ),
        parser_version="manual-map-pool-v1",
        as_of_time=active_from,
        payload_json={
            "competition_id": str(competition.id),
            "map_pool_version": request.version,
            "maps": request.maps,
            "manual_analyst_attestation": True,
        },
        status="verified",
        license_status="manual_attestation",
        published_by=actor.id,
        published_at=now,
        immutable=True,
    )
    db.add(snapshot)
    db.flush()
    previous_pools = db.scalars(
        select(MapPoolVersion).where(
            MapPoolVersion.competition_id == competition.id,
            MapPoolVersion.active_to.is_(None),
        )
    ).all()
    for previous in previous_pools:
        previous.active_to = active_from
    map_pool = MapPoolVersion(
        competition_id=competition.id,
        version=request.version,
        maps=request.maps,
        active_from=active_from,
        patch_version=request.patch_version,
        source_snapshot_id=snapshot.id,
    )
    db.add(map_pool)
    db.flush()
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="competition_map_pool_create",
        object_type="map_pool_version",
        object_id=map_pool.id,
        result="success",
        reason="analyst_custom_event_map_pool",
        after_value={
            "competition_id": str(competition.id),
            "version": map_pool.version,
            "maps": map_pool.maps,
            "snapshot_id": str(snapshot.id),
        },
        object_hash=snapshot.content_hash,
    )
    db.commit()
    return {
        "id": str(map_pool.id),
        "competition_id": str(competition.id),
        "version": map_pool.version,
        "maps": map_pool.maps,
        "active_from": map_pool.active_from,
        "active_to": map_pool.active_to,
        "patch_version": map_pool.patch_version,
        "source_snapshot_id": str(snapshot.id),
    }


@router.delete("/competitions/{competition_id}", response_model=CompetitionRead)
def delete_competition(
    competition_id: UUID,
    db: DbSession,
    actor: AnalystUser,
) -> Competition:
    competition = db.get(Competition, competition_id)
    if competition is None or competition.status == "deleted":
        raise HTTPException(status_code=404, detail={"code": "competition_not_found"})
    now = datetime.now(UTC)
    before = {"status": competition.status}
    competition.status = "deleted"
    for relation in db.scalars(
        select(CompetitionTeam).where(
            CompetitionTeam.competition_id == competition.id,
            CompetitionTeam.confirmed.is_(True),
        )
    ).all():
        relation.confirmed = False
    for map_pool in db.scalars(
        select(MapPoolVersion).where(
            MapPoolVersion.competition_id == competition.id,
            MapPoolVersion.active_to.is_(None),
        )
    ).all():
        map_pool.active_to = now
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="competition_delete",
        object_type="competition",
        object_id=competition.id,
        result="success",
        reason="analyst_archived_competition",
        before_value=before,
        after_value={"status": "deleted"},
    )
    db.commit()
    return competition


@router.post("/competitions/{competition_id}/teams/auto-import")
def auto_import_competition_teams(
    competition_id: UUID,
    db: DbSession,
    _: AnalystUser,
) -> dict:
    if db.get(Competition, competition_id) is None:
        raise HTTPException(status_code=404, detail={"code": "competition_not_found"})
    settings = get_settings()
    if not settings.liquipedia_configured:
        raise HTTPException(
            status_code=409,
            detail={"code": "liquipedia_api_not_configured"},
        )
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail={"code": "liquipedia_auto_roster_adapter_not_implemented"},
    )


@router.get("/teams", response_model=list[TeamRead])
def list_teams(
    _: CurrentUser,
    db: DbSession,
    include_inactive: bool = Query(default=False),
) -> list[Team]:
    statement = select(Team).order_by(Team.name)
    if not include_inactive:
        statement = statement.where(Team.is_active.is_(True))
    return list(db.scalars(statement).all())


@router.get("/teams/{team_id}/profile", response_model=dict)
def get_team_profile(team_id: UUID, _: CurrentUser, db: DbSession) -> dict:
    team = db.get(Team, team_id)
    if team is None:
        raise HTTPException(status_code=404, detail={"code": "team_not_found"})
    rosters = db.scalars(
        select(Roster)
        .where(Roster.team_id == team.id, Roster.is_active.is_(True))
        .order_by(Roster.player_handle)
    ).all()
    staff_roles = {"coach", "analyst"}
    active_players = sorted(
        (roster for roster in rosters if roster.role not in staff_roles),
        key=lambda roster: roster.player_handle.casefold(),
    )
    active_staff = sorted(
        (roster for roster in rosters if roster.role in staff_roles),
        key=lambda roster: (
            0 if roster.role == "coach" else 1,
            (roster.player_name or roster.player_handle).casefold(),
        ),
    )
    competitions = db.scalars(
        select(Competition)
        .join(CompetitionTeam, CompetitionTeam.competition_id == Competition.id)
        .where(CompetitionTeam.team_id == team.id, CompetitionTeam.confirmed.is_(True))
    ).all()
    team_models = db.scalars(
        select(ModelRun).where((ModelRun.team_id == team.id) | (ModelRun.scope_id == str(team.id)))
    ).all()
    tactic_count = (
        db.scalar(
            select(func.count()).select_from(TacticRecord).where(TacticRecord.team_id == team.id)
        )
        or 0
    )
    reviewed_tactic_count = (
        db.scalar(
            select(func.count())
            .select_from(TacticRecord)
            .where(
                TacticRecord.team_id == team.id,
                TacticRecord.review_status == "verified",
            )
        )
        or 0
    )
    round_sample_count = (
        db.scalar(
            select(func.count())
            .select_from(Round)
            .where((Round.attacking_team_id == team.id) | (Round.defending_team_id == team.id))
        )
        or 0
    )
    veto_sample_count = (
        db.scalar(
            select(func.count()).select_from(VetoAction).where(VetoAction.actor_team_id == team.id)
        )
        or 0
    )
    tactic_types = db.execute(
        select(TacticRecord.tactic_type, func.count())
        .where(TacticRecord.team_id == team.id)
        .group_by(TacticRecord.tactic_type)
        .order_by(func.count().desc())
        .limit(3)
    ).all()
    return {
        "team": TeamRead.model_validate(team),
        "active_roster": [
            {
                "player_handle": roster.player_handle,
                "player_name": roster.player_name,
                "role": roster.role,
                "valid_from": roster.valid_from,
                "valid_to": roster.valid_to,
            }
            for roster in active_players
        ],
        "staff": [
            {
                "display_name": roster.player_name or roster.player_handle,
                "role": roster.role,
                "valid_from": roster.valid_from,
                "valid_to": roster.valid_to,
            }
            for roster in active_staff
        ],
        "competitions": [
            {
                "id": competition.id,
                "slug": competition.slug,
                "name": competition.name,
            }
            for competition in competitions
        ],
        "models": [
            {
                "id": model.id,
                "version": model.version,
                "model_type": model.model_type,
                "status": model.status,
                "team_scope": model.team_id == team.id,
            }
            for model in team_models
        ],
        "model_scope": "team" if team_models else "fallback",
        "tactic_record_count": tactic_count,
        "reviewed_tactic_count": reviewed_tactic_count,
        "round_sample_count": round_sample_count,
        "veto_sample_count": veto_sample_count,
        "top_tactic_types": [
            {"tactic_type": tactic_type, "count": count} for tactic_type, count in tactic_types
        ],
    }


@router.get("/teams/{team_id}/tactics", response_model=list[TacticRead])
def list_team_tactics(team_id: UUID, _: CurrentUser, db: DbSession) -> list[TacticRecord]:
    if db.get(Team, team_id) is None:
        raise HTTPException(status_code=404, detail={"code": "team_not_found"})
    return list(
        db.scalars(
            select(TacticRecord)
            .where(TacticRecord.team_id == team_id)
            .order_by(TacticRecord.created_at.desc())
        ).all()
    )


@router.post("/teams/{team_id}/model-scope", response_model=ModelRunRead)
def create_team_model_scope(
    team_id: UUID,
    request: TeamModelScopeCreate,
    db: DbSession,
    actor: AnalystUser,
) -> ModelRun:
    team = db.get(Team, team_id)
    if team is None:
        raise HTTPException(status_code=404, detail={"code": "team_not_found"})
    source = db.get(ModelRun, request.source_model_run_id)
    if source is None:
        raise HTTPException(status_code=404, detail={"code": "source_model_not_found"})
    if source.scope_type == "team" and source.team_id != team.id:
        raise HTTPException(
            status_code=409,
            detail={"code": "source_model_belongs_to_another_team"},
        )
    style_epoch = request.style_epoch or team.default_style_epoch
    model = ModelRun(
        id=uuid4(),
        model_type=source.model_type,
        version=(f"{source.version}-{team.short_name.casefold()}-{uuid4().hex[:6]}"),
        algorithm=source.algorithm,
        scope_type="team",
        scope_id=str(team.id),
        team_id=team.id,
        training_snapshot_id=source.training_snapshot_id,
        rules_version=source.rules_version,
        taxonomy_version=source.taxonomy_version,
        style_epoch=style_epoch,
        status="candidate",
        metrics_json={
            **source.metrics_json,
            "source_model_run_id": str(source.id),
            "team_scope_only": True,
        },
        params_json=source.params_json,
        validation_json={
            **source.validation_json,
            "team_scope_clone": True,
            "source_model_run_id": str(source.id),
        },
        model_card_json={
            **source.model_card_json,
            "scope_type": "team",
            "scope_id": str(team.id),
            "style_epoch": style_epoch,
            "source_model_run_id": str(source.id),
        },
        code_commit=source.code_commit,
        dependency_lock_hash=source.dependency_lock_hash,
        artifact_uri=source.artifact_uri,
        artifact_hash=source.artifact_hash,
        random_seed=source.random_seed,
        trained_by=actor.id,
        trained_at=source.trained_at,
        evaluated_at=source.evaluated_at,
    )
    db.add(model)
    db.flush()
    db.add(
        ModelRelease(
            model_type=model.model_type,
            model_run_id=model.id,
            stage="candidate",
            is_production_pointer=False,
            approver_id=None,
            reason="team scope candidate clone",
            evidence_json={
                "source_model_run_id": str(source.id),
                "team_id": str(team.id),
            },
        )
    )
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="team_model_scope_create",
        object_type="model_run",
        object_id=model.id,
        result="success",
        reason=request.reason,
        after_value={
            "team_id": str(team.id),
            "source_model_run_id": str(source.id),
            "model_type": model.model_type,
            "style_epoch": style_epoch,
        },
        object_hash=model.artifact_hash,
    )
    db.commit()
    return model


@router.post("/teams", response_model=TeamRead, status_code=status.HTTP_201_CREATED)
def create_team(request: TeamCreate, db: DbSession, actor: AnalystUser) -> Team:
    existing = db.scalar(select(Team).where(func.lower(Team.name) == request.name.casefold()))
    if existing is not None:
        raise HTTPException(status_code=409, detail={"code": "team_name_exists"})
    team = Team(**request.model_dump())
    db.add(team)
    db.flush()
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="team_create",
        object_type="team",
        object_id=team.id,
        result="success",
        reason="manual_input",
        after_value=request.model_dump(mode="json"),
    )
    db.commit()
    return team


@router.patch("/teams/{team_id}", response_model=TeamRead)
def update_team(
    team_id: UUID,
    request: TeamUpdate,
    db: DbSession,
    actor: AnalystUser,
) -> Team:
    team = db.get(Team, team_id)
    if team is None:
        raise HTTPException(status_code=404, detail={"code": "team_not_found"})
    changes = request.model_dump(exclude_unset=True)
    if "name" in changes:
        duplicate = db.scalar(
            select(Team).where(
                func.lower(Team.name) == str(changes["name"]).casefold(),
                Team.id != team.id,
            )
        )
        if duplicate is not None:
            raise HTTPException(status_code=409, detail={"code": "team_name_exists"})
    before = {field: getattr(team, field) for field in changes}
    for field, value in changes.items():
        setattr(team, field, value)
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="team_update",
        object_type="team",
        object_id=team.id,
        result="success",
        reason="analyst_manual_correction",
        before_value=before,
        after_value=changes,
    )
    db.commit()
    return team


@router.delete("/teams/{team_id}", response_model=TeamRead)
def delete_team(
    team_id: UUID,
    db: DbSession,
    actor: AnalystUser,
) -> Team:
    team = db.get(Team, team_id)
    if team is None or not team.is_active:
        raise HTTPException(status_code=404, detail={"code": "team_not_found"})
    before = {"is_active": team.is_active}
    team.is_active = False
    for relation in db.scalars(
        select(CompetitionTeam).where(
            CompetitionTeam.team_id == team.id,
            CompetitionTeam.confirmed.is_(True),
        )
    ).all():
        relation.confirmed = False
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="team_delete",
        object_type="team",
        object_id=team.id,
        result="success",
        reason="analyst_archived_global_team",
        before_value=before,
        after_value={"is_active": False},
    )
    db.commit()
    return team


@router.post(
    "/teams/{team_id}/rosters",
    response_model=RosterRead,
    status_code=status.HTTP_201_CREATED,
)
def add_roster(
    team_id: UUID,
    request: RosterCreate,
    db: DbSession,
    actor: AnalystUser,
) -> Roster:
    if db.get(Team, team_id) is None:
        raise HTTPException(status_code=404, detail={"code": "team_not_found"})
    if request.valid_to and request.valid_to < request.valid_from:
        raise HTTPException(status_code=422, detail={"code": "roster_invalid_interval"})
    existing = db.scalar(
        select(Roster).where(
            Roster.team_id == team_id,
            func.lower(Roster.player_handle) == request.player_handle.casefold(),
            Roster.is_active.is_(True),
        )
    )
    if existing is not None:
        existing.is_active = False
        existing.valid_to = request.valid_from
    roster = Roster(
        team_id=team_id,
        player_handle=request.player_handle,
        player_name=request.player_name,
        role=request.role,
        valid_from=request.valid_from,
        valid_to=request.valid_to,
        review_status="verified",
    )
    db.add(roster)
    db.flush()
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="roster_add",
        object_type="roster",
        object_id=roster.id,
        result="success",
        reason="analyst_manual_roster",
        after_value={
            "team_id": str(team_id),
            "player_handle": roster.player_handle,
            "valid_from": roster.valid_from.isoformat(),
        },
    )
    db.commit()
    return roster


@router.put("/teams/{team_id}/rosters/current", response_model=dict)
def replace_current_roster(
    team_id: UUID,
    request: CurrentRosterUpdate,
    db: DbSession,
    actor: AnalystUser,
) -> dict:
    team = db.get(Team, team_id)
    if team is None or not team.is_active:
        raise HTTPException(status_code=404, detail={"code": "team_not_found"})
    active_rows = db.scalars(
        select(Roster)
        .where(Roster.team_id == team.id, Roster.is_active.is_(True))
        .order_by(Roster.role, Roster.player_handle)
    ).all()
    staff_roles = {"coach", "analyst"}
    before_players = [
        row.player_handle for row in active_rows if row.role not in staff_roles
    ]
    before_staff = [
        {
            "display_name": row.player_name or row.player_handle,
            "role": row.role,
        }
        for row in sorted(
            (item for item in active_rows if item.role in staff_roles),
            key=lambda item: (
                0 if item.role == "coach" else 1,
                (item.player_name or item.player_handle).casefold(),
            ),
        )
    ]
    for row in active_rows:
        row.is_active = False
        row.valid_to = (
            request.effective_from
            if row.valid_from <= request.effective_from
            else row.valid_from
        )
    for player in request.players:
        row = Roster(
            team_id=team.id,
            player_handle=player,
            player_name=player,
            role="player",
            valid_from=request.effective_from,
            is_active=True,
            review_status="verified",
        )
        db.add(row)
    for member in request.staff:
        row = Roster(
            team_id=team.id,
            player_handle=member.display_name,
            player_name=member.display_name,
            role=member.role,
            valid_from=request.effective_from,
            is_active=True,
            review_status="verified",
        )
        db.add(row)
    db.flush()
    after_players = request.players
    after_staff = [
        member.model_dump(mode="json")
        for member in sorted(
            request.staff,
            key=lambda member: (
                0 if member.role == "coach" else 1,
                member.display_name.casefold(),
            ),
        )
    ]
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="team_current_roster_replace",
        object_type="team",
        object_id=team.id,
        result="success",
        reason="analyst_replaced_global_current_roster",
        before_value={
            "players": before_players,
            "staff": before_staff,
        },
        after_value={
            "players": after_players,
            "staff": after_staff,
            "effective_from": request.effective_from.isoformat(),
        },
    )
    db.commit()
    return {
        "team_id": str(team.id),
        "players": after_players,
        "staff": after_staff,
        "effective_from": request.effective_from,
    }


@router.get(
    "/competitions/{competition_id}/teams",
    response_model=list[CompetitionTeamRead],
)
def list_competition_teams(
    competition_id: UUID,
    _: CurrentUser,
    db: DbSession,
) -> list[CompetitionTeam]:
    return list(
        db.scalars(
            select(CompetitionTeam).where(
                CompetitionTeam.competition_id == competition_id,
                CompetitionTeam.confirmed.is_(True),
            )
        ).all()
    )


@router.post(
    "/competitions/{competition_id}/teams",
    response_model=CompetitionTeamRead,
    status_code=status.HTTP_201_CREATED,
)
def add_competition_team(
    competition_id: UUID,
    request: CompetitionTeamCreate,
    db: DbSession,
    actor: AnalystUser,
) -> CompetitionTeam:
    if db.get(Competition, competition_id) is None or db.get(Team, request.team_id) is None:
        raise HTTPException(status_code=404, detail={"code": "competition_or_team_not_found"})
    competition = db.get(Competition, competition_id)
    team = db.get(Team, request.team_id)
    if (
        competition is None
        or competition.status == "deleted"
        or team is None
        or not team.is_active
    ):
        raise HTTPException(status_code=404, detail={"code": "competition_or_team_not_found"})
    existing = db.scalar(
        select(CompetitionTeam).where(
            CompetitionTeam.competition_id == competition_id,
            CompetitionTeam.team_id == request.team_id,
        )
    )
    if existing is not None:
        before_confirmed = existing.confirmed
        existing.confirmed = request.confirmed
        append_audit_event(
            db,
            actor=actor,
            actor_name=actor.display_name,
            actor_role=actor.role,
            action="competition_team_update",
            object_type="competition_team",
            object_id=existing.id,
            result="success",
            reason="analyst_confirmation_update",
            before_value={"confirmed": before_confirmed},
            after_value={"confirmed": request.confirmed},
        )
        db.commit()
        return existing
    relation = CompetitionTeam(
        competition_id=competition_id,
        team_id=request.team_id,
        confirmed=request.confirmed,
        confirmed_by=actor.id,
    )
    db.add(relation)
    db.flush()
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="competition_team_add",
        object_type="competition_team",
        object_id=relation.id,
        result="success",
        reason="manual_input",
        after_value={
            "competition_id": str(competition_id),
            "team_id": str(request.team_id),
            "confirmed": request.confirmed,
        },
    )
    db.commit()
    return relation


@router.get("/matches", response_model=list[MatchRead])
def list_matches(
    _: CurrentUser,
    db: DbSession,
    competition_id: UUID | None = Query(default=None),
) -> list[Match]:
    statement = select(Match).order_by(Match.scheduled_at.desc())
    if competition_id:
        statement = statement.where(Match.competition_id == competition_id)
    return list(db.scalars(statement).all())


@router.post(
    "/matches",
    response_model=MatchRead,
    status_code=status.HTTP_201_CREATED,
)
def create_match(
    request: MatchCreate,
    db: DbSession,
    actor: AnalystUser,
) -> Match:
    competition = db.get(Competition, request.competition_id)
    map_pool = db.get(MapPoolVersion, request.map_pool_version_id)
    snapshot = db.get(SourceSnapshot, request.data_snapshot_id)
    if competition is None or map_pool is None or snapshot is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "competition_map_pool_or_snapshot_not_found"},
        )
    if competition.status == "deleted":
        raise HTTPException(status_code=409, detail={"code": "competition_deleted"})
    if map_pool.competition_id != competition.id:
        raise HTTPException(status_code=409, detail={"code": "map_pool_mismatch"})
    if snapshot.status not in {"verified", "published"}:
        raise HTTPException(status_code=409, detail={"code": "snapshot_not_verified"})
    for team_id in (request.team_a_id, request.team_b_id):
        relation = db.scalar(
            select(CompetitionTeam).where(
                CompetitionTeam.competition_id == competition.id,
                CompetitionTeam.team_id == team_id,
                CompetitionTeam.confirmed.is_(True),
            )
        )
        if relation is None:
            raise HTTPException(
                status_code=409,
                detail={"code": "team_not_confirmed_for_competition"},
            )
    event_map_pool = map_pool
    match_pool = event_map_pool
    selected_match_maps = request.match_maps or event_map_pool.maps
    if len(selected_match_maps) not in {7, 9}:
        raise HTTPException(
            status_code=409,
            detail={"code": "match_map_selection_requires_seven_or_nine_maps"},
        )
    if not set(selected_match_maps).issubset(event_map_pool.maps):
        raise HTTPException(
            status_code=409,
            detail={"code": "match_maps_not_in_event_map_pool"},
        )
    if set(selected_match_maps) != set(event_map_pool.maps):
        derived_version = (
            f"{event_map_pool.version}-MATCH-{len(selected_match_maps)}-"
            f"{stable_hash(selected_match_maps)[:10]}"
        )
        match_pool = db.scalar(
            select(MapPoolVersion).where(
                MapPoolVersion.competition_id == competition.id,
                MapPoolVersion.version == derived_version,
            )
        )
        if match_pool is None:
            match_pool = MapPoolVersion(
                competition_id=competition.id,
                version=derived_version,
                maps=selected_match_maps,
                active_from=datetime.now(UTC),
                patch_version=event_map_pool.patch_version,
                source_snapshot_id=event_map_pool.source_snapshot_id,
            )
            db.add(match_pool)
            db.flush()
    external_ref = request.external_ref.strip() if request.external_ref else None
    if external_ref:
        duplicate = db.scalar(
            select(Match).where(
                Match.competition_id == competition.id,
                func.lower(Match.external_ref) == external_ref.casefold(),
            )
        )
        if duplicate is not None:
            raise HTTPException(status_code=409, detail={"code": "match_external_ref_exists"})
    match_values = request.model_dump(exclude={"external_ref", "match_maps"})
    match_values["map_pool_version_id"] = match_pool.id
    match = Match(
        **match_values,
        external_ref=external_ref,
        status="scheduled",
    )
    db.add(match)
    db.flush()
    try:
        state = start_state(
            match_id=match.id,
            team_a_id=match.team_a_id,
            team_b_id=match.team_b_id,
            map_pool=match_pool.maps,
            rules_version=match.rules_version,
        )
    except RuleError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc
    db.add(
        VetoState(
            match_id=match.id,
            data_snapshot_id=snapshot.id,
            rules_version=match.rules_version,
            sequence_index=state.sequence_index,
            state_json=state.to_dict(),
            state_hash=state.state_hash,
            completed=False,
        )
    )
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="match_create",
        object_type="match",
        object_id=match.id,
        result="success",
        reason="analyst_ad_hoc_comparison",
        after_value={
            **request.model_dump(mode="json"),
            "external_ref": external_ref,
            "event_map_pool_version_id": str(event_map_pool.id),
            "effective_match_map_pool_version_id": str(match_pool.id),
        },
    )
    db.commit()
    return match


@router.get("/map-pools", response_model=list[dict])
def list_map_pools(
    _: CurrentUser,
    db: DbSession,
    competition_id: UUID | None = Query(default=None),
) -> list[dict]:
    statement = select(MapPoolVersion).order_by(MapPoolVersion.active_from.desc())
    if competition_id:
        statement = statement.where(MapPoolVersion.competition_id == competition_id)
    rows = db.scalars(statement).all()
    return [
        {
            "id": str(row.id),
            "competition_id": str(row.competition_id),
            "version": row.version,
            "maps": row.maps,
            "active_from": row.active_from,
            "active_to": row.active_to,
            "patch_version": row.patch_version,
            "source_snapshot_id": str(row.source_snapshot_id)
            if row.source_snapshot_id
            else None,
        }
        for row in rows
    ]


@router.get("/snapshots", response_model=list[SourceSnapshotRead])
def list_snapshots(_: CurrentUser, db: DbSession) -> list[SourceSnapshot]:
    return list(db.scalars(select(SourceSnapshot).order_by(SourceSnapshot.as_of_time.desc())).all())


@router.get("/snapshots/{snapshot_id}", response_model=SourceSnapshotRead)
def get_snapshot(snapshot_id: UUID, _: CurrentUser, db: DbSession) -> SourceSnapshot:
    snapshot = db.get(SourceSnapshot, snapshot_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail={"code": "snapshot_not_found"})
    return snapshot


@router.get("/data-quality/{snapshot_id}", response_model=dict)
def data_quality_report(
    snapshot_id: UUID,
    _: CurrentUser,
    db: DbSession,
) -> dict:
    snapshot = db.get(SourceSnapshot, snapshot_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail={"code": "snapshot_not_found"})
    states_total = (
        db.scalar(
            select(func.count())
            .select_from(VetoState)
            .where(VetoState.data_snapshot_id == snapshot.id)
        )
        or 0
    )
    states_with_actions = (
        db.scalar(
            select(func.count(distinct(VetoAction.veto_state_id)))
            .select_from(VetoAction)
            .join(VetoState, VetoState.id == VetoAction.veto_state_id)
            .where(VetoState.data_snapshot_id == snapshot.id)
        )
        or 0
    )
    bp_completeness = round(states_with_actions / states_total * 100, 2) if states_total else 0.0
    map_rows = db.execute(
        select(MapResult, Match)
        .join(Match, MapResult.match_id == Match.id)
        .where(Match.data_snapshot_id == snapshot.id)
    ).all()
    reconciled = sum(
        1
        for result, match in map_rows
        if result.winner_team_id in {match.team_a_id, match.team_b_id}
        and result.team_a_rounds >= 0
        and result.team_b_rounds >= 0
    )
    map_reconciliation = round(reconciled / len(map_rows) * 100, 2) if map_rows else 0.0
    competition_ids = {match.competition_id for _result, match in map_rows} or {
        match.competition_id
        for match in db.scalars(select(Match).where(Match.data_snapshot_id == snapshot.id)).all()
    }
    team_relations = (
        db.scalars(
            select(CompetitionTeam).where(CompetitionTeam.competition_id.in_(competition_ids))
        ).all()
        if competition_ids
        else []
    )
    confirmed_relations = sum(1 for relation in team_relations if relation.confirmed)
    team_completeness = (
        round(confirmed_relations / len(team_relations) * 100, 2) if team_relations else 0.0
    )
    warnings = []
    if bp_completeness < 95:
        warnings.append("bp_completeness_below_95")
    if map_reconciliation < 100:
        warnings.append("map_reconciliation_below_100")
    if team_completeness < 100:
        warnings.append("competition_teams_not_fully_confirmed")
    if snapshot.license_status in {"fixture", "test"}:
        warnings.append("synthetic_or_unauthorized_source")
    return {
        "snapshot_id": str(snapshot.id),
        "as_of_time": snapshot.as_of_time,
        "bp_completeness": bp_completeness,
        "map_reconciliation": map_reconciliation,
        "team_completeness": team_completeness,
        "states_total": states_total,
        "states_with_actions": states_with_actions,
        "map_results_total": len(map_rows),
        "confirmed_competition_teams": confirmed_relations,
        "competition_teams_total": len(team_relations),
        "source_traceable": bool(snapshot.content_hash and snapshot.parser_version),
        "version_snapshot_bound": bool(snapshot.id),
        "license_status": snapshot.license_status,
        "warnings": warnings,
        "publish_gate_passed": not warnings,
    }
