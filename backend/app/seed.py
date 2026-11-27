from __future__ import annotations

import random
import secrets
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.domain.bp_rules import apply_action, legal_actions, start_state
from app.models import (
    AuditEvent,
    Competition,
    CompetitionTeam,
    IngestJob,
    ManualOverride,
    MapPoolVersion,
    MapResult,
    Match,
    OperatorBan,
    Patch,
    Roster,
    Round,
    SourceSnapshot,
    TacticEvidence,
    TacticLabel,
    TacticRecord,
    TacticTaxonomy,
    Team,
    User,
    VetoAction,
    VetoState,
    VodAnnotation,
)
from app.security import hash_password
from app.utils import stable_hash

DEMO_NAMESPACE = UUID("8615ea64-135d-49c5-b47e-bbb8ca291fc8")
ROOT_USER_ID = UUID("2f255b60-7fa5-4c2e-99ca-8976255ba8a1")
NOW = datetime(2026, 11, 24, 4, 0, tzinfo=UTC)
MAP_POOL = [
    "chalet",
    "nighthaven_labs",
    "lair",
    "clubhouse",
    "consulate",
    "kafe",
    "skyscraper",
]
MAP_NAMES = {
    "chalet": "Chalet",
    "nighthaven_labs": "Nighthaven Labs",
    "lair": "Lair",
    "clubhouse": "Clubhouse",
    "consulate": "Consulate",
    "kafe": "Kafe Dostoyevsky",
    "skyscraper": "Skyscraper",
}
TEAM_FIXTURES = [
    ("FURIA Esports", "FURIA", "Brazil", ["F0rest77", "H4ze", "Lagonis", "Nesk", "Volpz"]),
    ("G2 Esports", "G2", "Europe", ["Alem4o", "Benjamaster", "Hirlas", "Terdix", "Virtue"]),
    ("Team BDS", "BDS", "Europe", ["LikEfac", "BriD", "Shaiiko", "Elemzje", "Renshiro"]),
    ("Team Liquid", "Liquid", "Brazil", ["AsK", "Nesk", "Paluh", "Lagonis", "Volpz"]),
    ("Virtus.pro", "VP", "Europe", ["Always", "Dan", "JoyStiCK", "Kendrew", "P4sha"]),
    ("Wolves Esports", "Wolves", "China", ["Hoven", "Reeps96", "Sapper", "Sweater", "Yz"]),
    ("Team Secret", "Secret", "Europe", ["AceeZ", "Fonkers", "Jume", "Keagan", "Savage"]),
    ("Shopify Rebellion", "SR", "North America", ["Bosco", "Fultz", "Gryxr", "J9O", "Rexen"]),
]
TACTIC_TYPES = [
    ("vertical_pressure", "垂直施压"),
    ("soft_rotation", "软转点"),
    ("split_execute", "分割夹击"),
    ("info_freeze", "信息冻结"),
    ("delayed_retake", "延迟回防"),
    ("bait_site", "假站点"),
]
OPERATORS = [
    "Lion",
    "Dokkaebi",
    "Sens",
    "Ace",
    "Hibana",
    "Valkyrie",
    "Castle",
    "Mute",
    "Azami",
    "Mira",
    "Thermite",
    "Thatcher",
    "Iana",
    "Nomad",
    "Sledge",
    "Buck",
    "Capitao",
    "Ying",
    "Fenrir",
    "Lesion",
]


def demo_uuid(name: str) -> UUID:
    return uuid5(DEMO_NAMESPACE, name)


def ensure_root_user(db: Session) -> bool:
    root = db.scalar(select(User).where(User.username == "root"))
    if root is not None:
        return False
    root = User(
        id=ROOT_USER_ID,
        username="root",
        email=None,
        display_name="系统管理员",
        role="admin",
        password_hash=hash_password(secrets.token_urlsafe(48)),
        password_setup_required=True,
        is_active=True,
    )
    db.add(root)
    db.flush()
    db.add(
        AuditEvent(
            actor_id=None,
            actor_name="system",
            actor_role="admin",
            action="root_bootstrap",
            object_type="user",
            object_id=str(root.id),
            result="success",
            reason="first_use_root_password_setup_required",
            after_value={
                "username": "root",
                "password_setup_required": True,
            },
        )
    )
    db.commit()
    return True


def seed_demo_data(db: Session, *, reset: bool = False) -> dict:
    if reset:
        raise ValueError("reset is intentionally unsupported; use a new database file")
    existing = db.scalar(select(Competition.id).limit(1))
    if existing is not None:
        return {"seeded": False, "reason": "database_already_contains_demo_data"}

    rng = random.Random(42017)
    analyst = User(
        id=demo_uuid("user:analyst"),
        username="analyst",
        email="analyst@mapbp.local",
        display_name="林澈",
        role="analyst",
        password_hash=hash_password("Analyst!2026"),
    )
    second_analyst = User(
        id=demo_uuid("user:analyst-2"),
        username="zhouning",
        email="zhouning@mapbp.local",
        display_name="周宁",
        role="analyst",
        password_hash=hash_password("Analyst2!2026"),
    )
    guest = User(
        id=demo_uuid("user:guest"),
        username="guest",
        email="guest@mapbp.local",
        display_name="访客账号",
        role="guest",
        password_hash=hash_password("Guest!2026"),
    )
    db.add_all([analyst, second_analyst, guest])
    db.flush()

    snapshot = SourceSnapshot(
        id=demo_uuid("snapshot:blast-a7"),
        source_type="manual",
        source_url=None,
        retrieved_at=NOW,
        source_revision="manual-fixture-2026-11-22",
        content_hash=stable_hash({"fixture": "blast-major-stage2", "version": 1}),
        parser_version="manual-v1",
        as_of_time=datetime(2026, 11, 22, 10, 0, tzinfo=UTC),
        payload_json={
            "evidence_type": "test",
            "manual_only": True,
            "note": "Synthetic alpha fixture; no Liquipedia API data was fetched.",
        },
        status="verified",
        license_status="fixture",
        published_by=analyst.id,
        published_at=NOW,
    )
    db.add(snapshot)
    db.flush()

    competition = Competition(
        id=demo_uuid("competition:blast-stage2"),
        slug="blast-major-stage2-2026",
        name="BLAST R6 Major · Stage 2",
        stage="Playoffs",
        region="International",
        starts_at=datetime(2026, 11, 20, tzinfo=UTC),
        ends_at=datetime(2026, 11, 28, tzinfo=UTC),
        status="active",
        license_status="fixture",
    )
    patch = Patch(
        id=demo_uuid("patch:2.1"),
        version="Y11S4-alpha-fixture",
        released_on=date(2026, 11, 10),
        notes="Synthetic patch marker for the alpha build.",
    )
    map_pool = MapPoolVersion(
        id=demo_uuid("map-pool:blast-stage2"),
        competition_id=competition.id,
        version="MAP-POOL-2026.4",
        maps=MAP_POOL,
        active_from=datetime(2026, 11, 1, tzinfo=UTC),
        patch_version=patch.version,
        source_snapshot_id=snapshot.id,
    )
    db.add_all([competition, patch, map_pool])
    db.flush()

    teams: list[Team] = []
    for index, (name, short_name, region, players) in enumerate(TEAM_FIXTURES):
        team = Team(
            id=demo_uuid(f"team:{short_name}"),
            name=name,
            short_name=short_name,
            region=region,
            aliases=[],
            default_style_epoch=f"2026.{4 if index < 4 else 3}",
        )
        teams.append(team)
        db.add(team)
        db.flush()
        db.add(
            CompetitionTeam(
                id=demo_uuid(f"competition-team:{short_name}"),
                competition_id=competition.id,
                team_id=team.id,
                confirmed=True,
                source_snapshot_id=snapshot.id,
                confirmed_at=NOW,
                confirmed_by=analyst.id,
            )
        )
        for player_index, player in enumerate(players):
            db.add(
                Roster(
                    id=demo_uuid(f"roster:{short_name}:{player_index}"),
                    team_id=team.id,
                    player_handle=player,
                    player_name=player,
                    role="player",
                    valid_from=date(2026, 1, 1),
                    is_active=True,
                    review_status="verified",
                    source_snapshot_id=snapshot.id,
                )
            )
    db.flush()

    source_job = IngestJob(
        id=demo_uuid("ingest:initial-fixture"),
        channel="manual_only",
        job_type="fixture_load",
        idempotency_key="fixture-load-v1",
        status="succeeded",
        input_hash=stable_hash({"fixture": "seed-v1"}),
        source_snapshot_id=snapshot.id,
        created_by=analyst.id,
        started_at=NOW,
        finished_at=NOW,
        success_count=8,
        details_json={"manual_only": True, "evidence_type": "test"},
    )
    db.add(source_job)
    db.add(
        ManualOverride(
            id=demo_uuid("manual-override:region"),
            target_table="teams",
            target_id=str(teams[0].id),
            field_name="region",
            original_value="Brazil",
            proposed_value="BR",
            status="needs_review",
            reason_code="FIELD-DIFF",
            reason_text="Synthetic region normalization awaiting analyst confirmation.",
            confidence=0.91,
            requested_by=analyst.id,
            source_snapshot_id=snapshot.id,
            row_version=1,
        )
    )

    ratings = {team.id: 0.48 + index * 0.015 for index, team in enumerate(teams)}
    pairings = [
        (0, 1),
        (2, 5),
        (3, 4),
        (6, 7),
        (0, 2),
        (1, 5),
        (3, 6),
        (4, 7),
        (0, 3),
        (1, 4),
        (2, 6),
        (5, 7),
        (0, 5),
        (1, 2),
        (3, 7),
        (4, 6),
    ]

    taxonomy_rows: list[TacticTaxonomy] = []
    for code, label in TACTIC_TYPES:
        row = TacticTaxonomy(
            id=demo_uuid(f"taxonomy:{code}"),
            version="TAX-3.2",
            parent_code="strategy",
            code=code,
            label=label,
            description=f"Synthetic controlled tactic category: {label}",
            is_active=True,
        )
        taxonomy_rows.append(row)
        db.add(row)
    db.flush()

    map_popularity = {
        "chalet": 0.22,
        "nighthaven_labs": 0.19,
        "lair": 0.13,
        "clubhouse": 0.18,
        "consulate": 0.1,
        "kafe": 0.11,
        "skyscraper": 0.07,
    }
    tactic_index = 0
    for match_number, (a_index, b_index) in enumerate(pairings):
        team_a = teams[a_index]
        team_b = teams[b_index]
        match_id = demo_uuid(f"match:{match_number}")
        match = Match(
            id=match_id,
            competition_id=competition.id,
            team_a_id=team_a.id,
            team_b_id=team_b.id,
            scheduled_at=datetime(2026, 11, 1, 10, tzinfo=UTC) + timedelta(hours=match_number * 6),
            best_of=3,
            rules_version="BO3-v2.1-alpha",
            map_pool_version_id=map_pool.id,
            data_snapshot_id=snapshot.id,
            stage="fixture",
            status="completed",
            external_ref=f"fixture-match-{match_number + 1:03d}",
        )
        db.add(match)
        db.flush()

        state = start_state(
            match_id=match.id,
            team_a_id=team_a.id,
            team_b_id=team_b.id,
            map_pool=MAP_POOL,
            rules_version="BO3-v2.1-alpha",
        )
        while not state.completed:
            state_row = VetoState(
                id=demo_uuid(f"veto-state:{match_number}:{state.sequence_index}"),
                match_id=match.id,
                data_snapshot_id=snapshot.id,
                rules_version=state.rules_version,
                sequence_index=state.sequence_index,
                state_json=state.to_dict(),
                state_hash=state.state_hash,
                completed=False,
            )
            db.add(state_row)
            db.flush()
            actions = legal_actions(state)
            if actions[0]["action_type"] == "SELECT_SIDE":
                chosen = rng.choice(actions)
            else:
                weights = []
                for action in actions:
                    base = map_popularity[action["target"]]
                    if action["actor"] == "A":
                        base *= 1.0 + (ratings[team_a.id] - ratings[team_b.id])
                    weights.append(max(0.01, base))
                chosen = rng.choices(actions, weights=weights, k=1)[0]
            db.add(
                VetoAction(
                    id=demo_uuid(
                        f"veto-action:{match_number}:{state.sequence_index}:{chosen['target']}"
                    ),
                    veto_state_id=state_row.id,
                    actor_team_id=UUID(chosen["actor_team_id"])
                    if chosen["actor_team_id"]
                    else team_a.id,
                    action_type=chosen["action_type"],
                    target=chosen["target"],
                    action_id=chosen["action_id"],
                    action_json=chosen,
                    sequence_index=state.sequence_index,
                    legal=True,
                    model_probability=None,
                )
            )
            state = apply_action(state, chosen)

        sides_for_a = {}
        for map_id in state.map_side_assignments:
            sides_for_a[map_id] = rng.choice(["attack", "defense"])
        for map_order, map_id in enumerate(state.selected_maps):
            map_result = MapResult(
                id=demo_uuid(f"map-result:{match_number}:{map_id}"),
                match_id=match.id,
                map_id=map_id,
                map_order=map_order + 1,
                team_a_rounds=0,
                team_b_rounds=0,
                winner_team_id=team_a.id,
                side_assignments={
                    "team_a_start": sides_for_a.get(map_id, "attack"),
                    "team_b_start": "defense"
                    if sides_for_a.get(map_id, "attack") == "attack"
                    else "attack",
                },
                review_status="verified",
                source_snapshot_id=snapshot.id,
            )
            db.add(map_result)
            db.flush()
            round_number = 1
            score_a = 0
            score_b = 0
            while max(score_a, score_b) < 7:
                team_a_attacks = (
                    round_number <= 6 and sides_for_a.get(map_id, "attack") == "attack"
                ) or (round_number > 6 and sides_for_a.get(map_id, "attack") == "defense")
                attacking = team_a if team_a_attacks else team_b
                defending = team_b if team_a_attacks else team_a
                attack_advantage = 0.08
                probability_a = min(
                    0.9,
                    max(
                        0.1,
                        0.5
                        + (ratings[team_a.id] - ratings[team_b.id]) * 1.8
                        + (attack_advantage if team_a_attacks else -attack_advantage),
                    ),
                )
                a_wins = rng.random() < probability_a
                winner = team_a if a_wins else team_b
                round_row = Round(
                    id=demo_uuid(f"round:{match_number}:{map_id}:{round_number}"),
                    map_result_id=map_result.id,
                    round_number=round_number,
                    half=1 if round_number <= 6 else 2,
                    attacking_team_id=attacking.id,
                    defending_team_id=defending.id,
                    winner_team_id=winner.id,
                    outcome="elimination",
                    score_a_before=score_a,
                    score_b_before=score_b,
                    as_of_time=match.scheduled_at,
                )
                db.add(round_row)
                db.flush()
                if round_number in {1, 4, 8}:
                    for ban_index, operator in enumerate(rng.sample(OPERATORS, k=4)):
                        db.add(
                            OperatorBan(
                                id=demo_uuid(
                                    f"op-ban:{match_number}:{map_id}:{round_number}:{ban_index}"
                                ),
                                round_id=round_row.id,
                                team_id=(team_a if ban_index % 2 == 0 else team_b).id,
                                action_type="ban",
                                operator_id=operator,
                                sequence_index=ban_index,
                                rules_source="fixture-rules-v1",
                            )
                        )
                if round_number == 2:
                    db.add(
                        VodAnnotation(
                            id=demo_uuid(f"vod:{match_number}:{map_id}"),
                            round_id=round_row.id,
                            timestamp_seconds=(118 + match_number * 5),
                            screenshot_uri=f"fixture://evidence/{match_number}-{map_id}.png",
                            evidence_hash=stable_hash(
                                {"match": match_number, "map": map_id, "round": round_number}
                            ),
                            notes="Synthetic evidence frame.",
                            reviewed_by=analyst.id,
                            review_status="verified",
                        )
                    )
                if a_wins:
                    score_a += 1
                else:
                    score_b += 1
                round_number += 1
            map_result.team_a_rounds = score_a
            map_result.team_b_rounds = score_b
            map_result.winner_team_id = team_a.id if score_a > score_b else team_b.id

        for local_index in range(4):
            team = teams[(a_index + local_index + match_number) % len(teams)]
            if team.id == team_a.id:
                team = team_b
            taxonomy = taxonomy_rows[(match_number + local_index) % len(taxonomy_rows)]
            lineup = rng.sample(OPERATORS, k=5)
            tactic_id = demo_uuid(f"tactic:{match_number}:{local_index}")
            tactic = TacticRecord(
                id=tactic_id,
                team_id=team.id,
                match_id=match.id,
                round_id=None,
                map_id=MAP_POOL[(match_number + local_index) % len(MAP_POOL)],
                side="attack" if local_index % 2 == 0 else "defense",
                acting_team_id=team.id,
                opponent_team_id=team_b.id if team.id == team_a.id else team_a.id,
                ban_context_json=rng.sample(OPERATORS, k=2),
                lineup=lineup,
                sample_count=18 + local_index * 4,
                win_count=11 + local_index * 2,
                loss_count=7 + local_index * 2,
                taxonomy_id=taxonomy.id,
                tactic_type=taxonomy.label,
                target_site=["2F", "Kitchen", "Garage", "Site B"][local_index],
                tempo=["early", "mid", "late", "delayed"][local_index],
                description="Synthetic reviewed tactic fixture, not a real team call.",
                style_epoch=team.default_style_epoch,
                taxonomy_version="TAX-3.2",
                source_snapshot_id=snapshot.id,
                review_status="verified",
                created_by=analyst.id,
                reviewer_a_id=analyst.id,
                reviewer_b_id=second_analyst.id,
                reviewed_at=NOW,
            )
            db.add(tactic)
            db.flush()
            db.add(
                TacticLabel(
                    id=demo_uuid(f"tactic-label:{match_number}:{local_index}"),
                    tactic_record_id=tactic.id,
                    taxonomy_id=taxonomy.id,
                    confidence=0.82 + (local_index * 0.02),
                    reviewed=True,
                    reviewer_a_id=analyst.id,
                    reviewer_b_id=second_analyst.id,
                    consistency=0.88,
                )
            )
            db.add(
                TacticEvidence(
                    id=demo_uuid(f"tactic-evidence:{match_number}:{local_index}"),
                    tactic_record_id=tactic.id,
                    evidence_type="vod_frame",
                    uri=f"fixture://vod/{match_number:02d}/frame-{local_index + 1}.png",
                    timestamp_seconds=118 + match_number * 5 + local_index,
                    evidence_hash=stable_hash({"tactic": str(tactic.id), "frame": local_index}),
                    transcript="Synthetic evidence.",
                    observed_at=snapshot.as_of_time,
                    source_snapshot_id=snapshot.id,
                    reviewed_by=analyst.id,
                    review_status="verified",
                )
            )
            tactic_index += 1

    db.add(
        AuditEvent(
            id=demo_uuid("audit:seed"),
            actor_id=analyst.id,
            actor_name=analyst.display_name,
            actor_role=analyst.role,
            action="seed_demo_fixture",
            object_type="database",
            object_id=None,
            result="success",
            reason="alpha_synthetic_fixture",
            after_value={
                "teams": len(teams),
                "matches": len(pairings),
                "tactics": tactic_index,
            },
        )
    )
    db.commit()
    return {
        "seeded": True,
        "competition_id": str(competition.id),
        "snapshot_id": str(snapshot.id),
        "teams": len(teams),
        "matches": len(pairings),
        "tactics": tactic_index,
    }


def main() -> None:
    with SessionLocal() as db:
        result = seed_demo_data(db)
        print(result)


if __name__ == "__main__":
    main()
