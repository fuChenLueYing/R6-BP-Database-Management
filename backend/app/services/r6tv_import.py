from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    Competition,
    IngestJob,
    MapPoolVersion,
    MapResult,
    Match,
    OperatorBan,
    Round,
    SourceSnapshot,
    Team,
    VetoAction,
    VetoState,
)
from app.models.system import User
from app.services.audit import append_audit_event
from app.utils import stable_hash

R6TV_PARSER_VERSION = "r6tv-csv-zip-v2"
MAX_ZIP_BYTES = 12 * 1024 * 1024
MAX_BATCH_BYTES = 100 * 1024 * 1024
MAX_ZIP_MEMBERS = 128
MAX_MEMBER_BYTES = 10 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 48 * 1024 * 1024


class R6tvImportError(ValueError):
    pass


@dataclass
class CsvTable:
    name: str
    kind: str
    headers: list[str]
    rows: list[dict[str, str]]


@dataclass
class ParsedPackage:
    filename: str
    content_sha256: str
    external_match_id: str
    tables: list[CsvTable]
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass
class RoundPlan:
    map_order: int
    map_id: str
    round_number: int
    half: int
    attacking_team_id: UUID
    defending_team_id: UUID
    winner_team_id: UUID
    outcome: str
    score_a_before: int
    score_b_before: int
    site: str | None


@dataclass
class MapPlan:
    map_order: int
    map_id: str
    team_a_rounds: int
    team_b_rounds: int
    winner_team_id: UUID


@dataclass
class OperatorPlan:
    map_order: int
    round_number: int
    team_id: UUID
    action_type: str
    operator_id: str
    sequence_index: int


@dataclass
class VetoPlan:
    action_type: str
    map_id: str
    actor_team_id: UUID
    sequence_index: int
    action_id: str


@dataclass
class PackagePlan:
    package: ParsedPackage
    match: Match
    snapshot: SourceSnapshot | None
    rounds: list[RoundPlan]
    maps: list[MapPlan]
    operators: list[OperatorPlan]
    vetoes: list[VetoPlan]
    veto_decider: str | None
    warnings: list[str]


def _normalize_header(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", value.strip().casefold()).strip("_")
    return normalized


def _normalize_row(row: dict[str, str | None]) -> dict[str, str]:
    return {
        _normalize_header(str(key)): str(value or "").strip()
        for key, value in row.items()
        if key is not None
    }


def _first(row: dict[str, str], *keys: str) -> str:
    for key in keys:
        value = row.get(key, "").strip()
        if value:
            return value
    return ""


def _table_kind(name: str) -> str:
    stem = name.strip().casefold()
    if stem == "round_players.csv" or "operator" in stem or stem.endswith("bans.csv"):
        return "operators"
    if stem == "player_summary.csv" or "summary" in stem:
        return "player_summary"
    if "round" in stem:
        return "rounds"
    if "veto" in stem or "pick_ban" in stem or stem.startswith("bp"):
        return "veto"
    if "map" in stem:
        return "maps"
    if "kill" in stem or "death" in stem:
        return "kills"
    return "unknown"


def _match_id_from_filename(filename: str) -> str:
    match = re.search(r"r6tv[_-](\d+)", filename, flags=re.IGNORECASE)
    if match:
        return match.group(1)
    match = re.search(r"(?:match[_-]?)?(\d{3,})\.zip$", filename, flags=re.IGNORECASE)
    return match.group(1) if match else ""


def _read_csv(name: str, content: bytes) -> CsvTable:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise R6tvImportError(f"{name}: csv_must_use_utf8") from exc
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise R6tvImportError(f"{name}: csv_has_no_header")
    headers = [_normalize_header(header) for header in reader.fieldnames]
    rows = [
        _normalize_row(row)
        for row in reader
        if any(str(value or "").strip() for value in row.values())
    ]
    return CsvTable(
        name=name,
        kind=_table_kind(name),
        headers=headers,
        rows=rows,
    )


def parse_uploaded_zip(filename: str, content: bytes) -> ParsedPackage:
    if len(content) > MAX_ZIP_BYTES:
        raise R6tvImportError(f"{filename}: zip_exceeds_12mb")
    if not zipfile.is_zipfile(io.BytesIO(content)):
        raise R6tvImportError(f"{filename}: invalid_zip")
    tables: list[CsvTable] = []
    metadata: dict[str, Any] = {}
    warnings: list[str] = []
    uncompressed_total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            members = [member for member in archive.infolist() if not member.is_dir()]
            if len(members) > MAX_ZIP_MEMBERS:
                raise R6tvImportError(f"{filename}: too_many_zip_members")
            for member in members:
                normalized_name = member.filename.replace("\\", "/").lstrip("/")
                base_name = normalized_name.rsplit("/", 1)[-1]
                if normalized_name.startswith("__MACOSX/") or base_name.startswith("."):
                    continue
                if normalized_name.casefold().startswith("excel-semicolon/"):
                    warnings.append(f"ignored_excel_copy:{normalized_name}")
                    continue
                if member.file_size > MAX_MEMBER_BYTES:
                    raise R6tvImportError(f"{filename}:{base_name}: member_exceeds_10mb")
                uncompressed_total += member.file_size
                if uncompressed_total > MAX_UNCOMPRESSED_BYTES:
                    raise R6tvImportError(f"{filename}: uncompressed_content_exceeds_48mb")
                suffix = base_name.casefold().rsplit(".", 1)[-1] if "." in base_name else ""
                if suffix == "csv":
                    table = _read_csv(base_name, archive.read(member))
                    tables.append(table)
                    if table.kind == "unknown":
                        warnings.append(f"ignored_unknown_csv:{base_name}")
                elif suffix == "json":
                    try:
                        candidate = json.loads(archive.read(member).decode("utf-8-sig"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        raise R6tvImportError(f"{filename}:{base_name}: invalid_json") from exc
                    if isinstance(candidate, dict):
                        metadata.update(candidate)
                else:
                    warnings.append(f"ignored_non_csv:{base_name}")
    except zipfile.BadZipFile as exc:
        raise R6tvImportError(f"{filename}: invalid_zip") from exc

    if not tables:
        raise R6tvImportError(f"{filename}: no_csv_files")
    metadata_match_id = str(
        metadata.get("external_match_id")
        or metadata.get("match_id")
        or metadata.get("id")
        or ""
    ).strip()
    row_match_id = ""
    for table in tables:
        for row in table.rows[:3]:
            row_match_id = _first(row, "match_id", "match", "game_match_id")
            if row_match_id:
                break
        if row_match_id:
            break
    external_match_id = metadata_match_id or row_match_id or _match_id_from_filename(filename)
    if not external_match_id:
        raise R6tvImportError(f"{filename}: external_match_id_not_found")
    if not any(table.kind == "rounds" for table in tables):
        raise R6tvImportError(f"{filename}: rounds_csv_not_found")
    return ParsedPackage(
        filename=filename,
        content_sha256=hashlib.sha256(content).hexdigest(),
        external_match_id=external_match_id,
        tables=tables,
        metadata=metadata,
        warnings=warnings,
    )


def _team_by_value(value: str, match: Match, teams: dict[UUID, Team]) -> UUID | None:
    normalized = value.strip().casefold()
    if not normalized:
        return None
    for team in teams.values():
        candidates = {
            team.name.casefold(),
            team.short_name.casefold(),
            *(alias.casefold() for alias in team.aliases),
        }
        if normalized in candidates:
            return team.id
    return None


def _team_by_index(value: str, match: Match) -> UUID | None:
    if value not in {"0", "1"}:
        return None
    return match.team_a_id if value == "0" else match.team_b_id


def _resolve_team(
    row: dict[str, str],
    *,
    value_keys: tuple[str, ...],
    index_keys: tuple[str, ...],
    match: Match,
    teams: dict[UUID, Team],
) -> UUID | None:
    return _team_by_value(_first(row, *value_keys), match, teams) or _team_by_index(
        _first(row, *index_keys), match
    )


def _map_id(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", value.strip().casefold()).strip("-")
    if not normalized:
        raise R6tvImportError("map_name_is_empty")
    return normalized


def _integer(value: str, code: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise R6tvImportError(code) from exc


def _build_package_plan(
    db: Session,
    package: ParsedPackage,
    *,
    competition_id: UUID,
) -> PackagePlan:
    match = db.scalar(
        select(Match).where(
            Match.competition_id == competition_id,
            func.lower(Match.external_ref).in_(
                [
                    f"r6tv:{package.external_match_id}".casefold(),
                    f"r6tv/{package.external_match_id}".casefold(),
                    package.external_match_id.casefold(),
                ]
            ),
        )
    )
    if match is None:
        raise R6tvImportError(
            f"match_not_found: set external_ref=r6tv:{package.external_match_id} "
            "before importing"
        )
    pool = db.get(MapPoolVersion, match.map_pool_version_id)
    if pool is None:
        raise R6tvImportError("match_map_pool_not_found")
    teams = {
        team.id: team
        for team in db.scalars(
            select(Team).where(Team.id.in_([match.team_a_id, match.team_b_id]))
        ).all()
    }
    if len(teams) != 2:
        raise R6tvImportError("match_teams_not_found")

    rounds_table = next(table for table in package.tables if table.kind == "rounds")
    rounds: list[RoundPlan] = []
    map_scores: dict[int, dict[UUID, int]] = {}
    map_names: dict[int, str] = {}
    seen_rounds: set[tuple[int, int]] = set()
    for row_index, row in enumerate(rounds_table.rows):
        map_order = _integer(
            _first(
                row,
                "map_order",
                "map_no",
                "game",
                "game_number",
                "map_number",
            )
            or "1",
            f"rounds_row_{row_index}: map_order_required",
        )
        map_name = _first(row, "map", "map_name", "map_id")
        if not map_name:
            raise R6tvImportError(f"rounds_row_{row_index}: map_name_required")
        map_identifier = _map_id(map_name)
        if map_identifier not in {_map_id(item) for item in pool.maps}:
            raise R6tvImportError(
                f"rounds_row_{row_index}: map_not_in_bound_pool:{map_identifier}"
            )
        round_number = _integer(
            _first(
                row,
                "round_number",
                "round_no",
                "round",
                "round_num",
                "round_index",
            ),
            f"rounds_row_{row_index}: round_number_required",
        )
        key = (map_order, round_number)
        if key in seen_rounds:
            raise R6tvImportError(
                f"rounds_row_{row_index}: duplicate_round:{map_order}:{round_number}"
            )
        seen_rounds.add(key)
        winner = _resolve_team(
            row,
            value_keys=("winner_team", "winning_team", "winner", "round_winner"),
            index_keys=("winner_team_index", "winning_team_index", "winner_index"),
            match=match,
            teams=teams,
        )
        attacker = _resolve_team(
            row,
            value_keys=(
                "attacking_team",
                "attacker_team",
                "attack_team",
                "team_atk",
                "attacker",
            ),
            index_keys=("attacking_team_index", "attacker_team_index", "attack_team_index"),
            match=match,
            teams=teams,
        )
        defender = _resolve_team(
            row,
            value_keys=(
                "defending_team",
                "defender_team",
                "defence_team",
                "team_def",
                "defender",
            ),
            index_keys=("defending_team_index", "defender_team_index", "defence_team_index"),
            match=match,
            teams=teams,
        )
        if winner is None:
            raise R6tvImportError(f"rounds_row_{row_index}: winner_team_required")
        if attacker is None:
            raise R6tvImportError(f"rounds_row_{row_index}: attacking_team_required")
        if defender is None:
            defender = (
                match.team_b_id if attacker == match.team_a_id else match.team_a_id
            )
        if defender == attacker:
            raise R6tvImportError(f"rounds_row_{row_index}: attacking_defending_conflict")
        map_scores.setdefault(map_order, {match.team_a_id: 0, match.team_b_id: 0})
        score_a = map_scores[map_order][match.team_a_id]
        score_b = map_scores[map_order][match.team_b_id]
        rounds.append(
            RoundPlan(
                map_order=map_order,
                map_id=map_identifier,
                round_number=round_number,
                half=max(
                    1,
                    _integer(
                        _first(row, "half", "half_number")
                        or ("1" if round_number <= 6 else "2"),
                        f"rounds_row_{row_index}: invalid_half",
                    ),
                ),
                attacking_team_id=attacker,
                defending_team_id=defender,
                winner_team_id=winner,
                outcome=_first(row, "outcome", "result", "win_type", "win_condition")
                or "recorded_round_win",
                score_a_before=score_a,
                score_b_before=score_b,
                site=_first(row, "site", "bomb_site", "objective", "plant_site") or None,
            )
        )
        map_scores[map_order][winner] += 1
        map_names[map_order] = map_identifier

    maps: list[MapPlan] = []
    for map_order in sorted(map_names):
        scores = map_scores[map_order]
        team_a_rounds = scores[match.team_a_id]
        team_b_rounds = scores[match.team_b_id]
        if team_a_rounds == team_b_rounds:
            raise R6tvImportError(f"map_order_{map_order}: tied_round_score")
        maps.append(
            MapPlan(
                map_order=map_order,
                map_id=map_names[map_order],
                team_a_rounds=team_a_rounds,
                team_b_rounds=team_b_rounds,
                winner_team_id=(
                    match.team_a_id if team_a_rounds > team_b_rounds else match.team_b_id
                ),
            )
        )

    existing_maps = {
        item.map_order: item
        for item in db.scalars(
            select(MapResult).where(MapResult.match_id == match.id)
        ).all()
    }
    for map_plan in maps:
        existing = existing_maps.get(map_plan.map_order)
        if existing is not None and (
            existing.map_id != map_plan.map_id
            or existing.team_a_rounds != map_plan.team_a_rounds
            or existing.team_b_rounds != map_plan.team_b_rounds
            or existing.winner_team_id != map_plan.winner_team_id
        ):
            raise R6tvImportError(
                f"map_order_{map_plan.map_order}: existing_map_result_conflict"
            )
    for round_plan in rounds:
        existing_round = db.scalar(
            select(Round)
            .join(MapResult, Round.map_result_id == MapResult.id)
            .where(
                MapResult.match_id == match.id,
                MapResult.map_order == round_plan.map_order,
                Round.round_number == round_plan.round_number,
            )
        )
        if existing_round is not None and (
            existing_round.attacking_team_id != round_plan.attacking_team_id
            or existing_round.defending_team_id != round_plan.defending_team_id
            or existing_round.winner_team_id != round_plan.winner_team_id
        ):
            raise R6tvImportError(
                f"map_{round_plan.map_order}_round_{round_plan.round_number}: "
                "existing_round_conflict"
            )

    operators: list[OperatorPlan] = []
    operator_warnings: list[str] = []
    operator_tables = [table for table in package.tables if table.kind == "operators"]
    operator_sequence = 0
    for table in operator_tables:
        for row_index, row in enumerate(table.rows):
            map_order_text = _first(
                row,
                "map_order",
                "map_no",
                "game",
                "game_number",
                "map_number",
            )
            if not map_order_text and len(map_names) == 1:
                map_order_text = str(next(iter(map_names)))
            if not map_order_text:
                raise R6tvImportError(
                    f"{table.name}_row_{row_index}: map_order_required_for_operator"
                )
            map_order = _integer(
                map_order_text,
                f"{table.name}_row_{row_index}: invalid_map_order",
            )
            round_number = _integer(
                _first(
                    row,
                    "round_number",
                    "round_no",
                    "round",
                    "round_num",
                    "round_index",
                ),
                f"{table.name}_row_{row_index}: round_number_required",
            )
            team_id = _resolve_team(
                row,
                value_keys=("team", "team_name", "team_short_name"),
                index_keys=("team_index", "side_team_index"),
                match=match,
                teams=teams,
            )
            operator_id = _first(
                row,
                "operator",
                "operator_name",
                "operator_id",
                "asset",
            )
            if team_id is None:
                raise R6tvImportError(
                    f"{table.name}_row_{row_index}: operator_team_required"
                )
            if not operator_id:
                operator_warnings.append(
                    f"{table.name}_row_{row_index}: operator_unavailable"
                )
                continue
            action_type = (
                _first(row, "action_type", "action", "type", "ban_type") or "pick"
            ).casefold()
            if action_type not in {"pick", "ban"}:
                raise R6tvImportError(
                    f"{table.name}_row_{row_index}: operator_action_must_be_pick_or_ban"
                )
            operators.append(
                OperatorPlan(
                    map_order=map_order,
                    round_number=round_number,
                    team_id=team_id,
                    action_type=action_type,
                    operator_id=_map_id(operator_id),
                    sequence_index=operator_sequence,
                )
            )
            operator_sequence += 1

    vetoes: list[VetoPlan] = []
    veto_decider: str | None = None
    veto_tables = [item for item in package.tables if item.kind == "veto"]
    for table in veto_tables:
        for row_index, row in enumerate(table.rows):
            action_type = _first(row, "action_type", "action", "type").casefold()
            map_name = _first(row, "map", "map_name", "target", "map_id")
            if not action_type or not map_name:
                raise R6tvImportError(
                    f"{table.name}_row_{row_index}: veto_action_and_map_required"
                )
            map_identifier = _map_id(map_name)
            if action_type in {"decider", "auto_decider"}:
                veto_decider = map_identifier
                continue
            if action_type not in {"ban", "pick", "ban_map", "pick_map"}:
                raise R6tvImportError(
                    f"{table.name}_row_{row_index}: unsupported_veto_action:{action_type}"
                )
            actor = _resolve_team(
                row,
                value_keys=("team", "team_name", "team_short_name", "actor"),
                index_keys=("team_index", "actor_team_index"),
                match=match,
                teams=teams,
            )
            if actor is None:
                raise R6tvImportError(
                    f"{table.name}_row_{row_index}: veto_actor_required"
                )
            normalized_action = {
                "ban": "ban_map",
                "pick": "pick_map",
            }.get(action_type, action_type)
            sequence_index = _integer(
                _first(row, "sequence_index", "sequence", "order") or str(row_index + 1),
                f"{table.name}_row_{row_index}: invalid_sequence",
            )
            vetoes.append(
                VetoPlan(
                    action_type=normalized_action,
                    map_id=map_identifier,
                    actor_team_id=actor,
                    sequence_index=sequence_index,
                    action_id=stable_hash(
                        {
                            "match": str(match.id),
                            "sequence": sequence_index,
                            "actor": str(actor),
                            "action": normalized_action,
                            "map": map_identifier,
                        }
                    ),
                )
            )

    warnings = [*package.warnings, *operator_warnings]
    if not operator_tables:
        warnings.append("operator_bp_file_not_present")
    if not veto_tables:
        warnings.append("map_veto_file_not_present")
    return PackagePlan(
        package=package,
        match=match,
        snapshot=db.get(SourceSnapshot, match.data_snapshot_id)
        if match.data_snapshot_id
        else None,
        rounds=rounds,
        maps=maps,
        operators=operators,
        vetoes=vetoes,
        veto_decider=veto_decider,
        warnings=warnings,
    )


def _existing_counts(db: Session, plan: PackagePlan) -> tuple[int, int]:
    existing = 0
    new = 0
    for item in plan.rounds:
        round_exists = db.scalar(
            select(Round.id)
            .join(MapResult, Round.map_result_id == MapResult.id)
            .where(
                MapResult.match_id == plan.match.id,
                MapResult.map_order == item.map_order,
                Round.round_number == item.round_number,
            )
        )
        if round_exists:
            existing += 1
        else:
            new += 1
    return existing, new + len(plan.operators) + len(plan.vetoes)


def _result_from_job(job: IngestJob, *, replay: bool = False) -> dict[str, Any]:
    details = job.details_json or {}
    return {
        "job_id": job.id,
        "status": job.status,
        "idempotent_replay": replay,
        "success_count": job.success_count,
        "failure_count": job.failure_count,
        "new_count": details.get("new_count", 0),
        "update_count": details.get("update_count", 0),
        "conflict_count": details.get("conflict_count", 0),
        "ignored_count": details.get("ignored_count", 0),
        "error_count": details.get("error_count", 0),
        "rows": details.get("packages", []),
        "snapshot_id": job.source_snapshot_id,
        "manual_only": True,
        "liquipedia_configured": get_settings().liquipedia_configured,
        "cleanup": {
            "raw_files_persisted": False,
            "temporary_extraction_created": False,
            "upload_handles_closed": True,
            "policy": details.get(
                "cleanup_policy",
                "memory_only_and_upload_handle_closed",
            ),
        },
    }


def _apply_plan(
    db: Session,
    *,
    plan: PackagePlan,
    snapshot: SourceSnapshot,
    now: datetime,
) -> tuple[int, int]:
    created = 0
    ignored = 0
    map_results: dict[int, MapResult] = {
        row.map_order: row
        for row in db.scalars(
            select(MapResult).where(MapResult.match_id == plan.match.id)
        ).all()
    }
    for map_plan in plan.maps:
        map_result = map_results.get(map_plan.map_order)
        if map_result is None:
            map_result = MapResult(
                match_id=plan.match.id,
                map_id=map_plan.map_id,
                map_order=map_plan.map_order,
                team_a_rounds=map_plan.team_a_rounds,
                team_b_rounds=map_plan.team_b_rounds,
                winner_team_id=map_plan.winner_team_id,
                side_assignments={},
                review_status="verified",
                source_snapshot_id=snapshot.id,
            )
            db.add(map_result)
            db.flush()
            map_results[map_plan.map_order] = map_result
            created += 1
        else:
            ignored += 1

    rounds_by_key: dict[tuple[int, int], Round] = {}
    for round_plan in plan.rounds:
        existing = db.scalar(
            select(Round).where(
                Round.map_result_id == map_results[round_plan.map_order].id,
                Round.round_number == round_plan.round_number,
            )
        )
        if existing is not None:
            rounds_by_key[(round_plan.map_order, round_plan.round_number)] = existing
            ignored += 1
            continue
        notes = [f"site={round_plan.site}"] if round_plan.site else []
        notes.append(f"source_file={plan.package.filename}")
        round_row = Round(
            map_result_id=map_results[round_plan.map_order].id,
            round_number=round_plan.round_number,
            half=round_plan.half,
            attacking_team_id=round_plan.attacking_team_id,
            defending_team_id=round_plan.defending_team_id,
            winner_team_id=round_plan.winner_team_id,
            outcome=round_plan.outcome,
            score_a_before=round_plan.score_a_before,
            score_b_before=round_plan.score_b_before,
            as_of_time=now,
            notes="; ".join(notes),
        )
        db.add(round_row)
        db.flush()
        rounds_by_key[(round_plan.map_order, round_plan.round_number)] = round_row
        created += 1

    for operator in plan.operators:
        round_row = rounds_by_key.get((operator.map_order, operator.round_number))
        if round_row is None:
            ignored += 1
            continue
        existing = db.scalar(
            select(OperatorBan).where(
                OperatorBan.round_id == round_row.id,
                OperatorBan.sequence_index == operator.sequence_index,
            )
        )
        if existing is not None:
            ignored += 1
            continue
        db.add(
            OperatorBan(
                round_id=round_row.id,
                team_id=operator.team_id,
                action_type=operator.action_type,
                operator_id=operator.operator_id,
                sequence_index=operator.sequence_index,
                rules_source="r6tv_manual_csv_zip",
            )
        )
        created += 1

    if plan.vetoes or plan.veto_decider:
        veto_state = db.scalar(
            select(VetoState).where(
                VetoState.match_id == plan.match.id,
                VetoState.sequence_index == 0,
            )
        )
        veto_payload = {
            "source": "r6tv_manual_csv_zip",
            "decider": plan.veto_decider,
            "actions": [
                {
                    "sequence_index": action.sequence_index,
                    "actor_team_id": str(action.actor_team_id),
                    "action_type": action.action_type,
                    "map_id": action.map_id,
                }
                for action in plan.vetoes
            ],
        }
        if veto_state is None:
            veto_state = VetoState(
                match_id=plan.match.id,
                data_snapshot_id=snapshot.id,
                rules_version=plan.match.rules_version,
                sequence_index=0,
                state_json=veto_payload,
                state_hash=stable_hash(veto_payload),
                completed=True,
            )
            db.add(veto_state)
            db.flush()
            created += 1
        else:
            veto_state.state_json = veto_payload
            veto_state.state_hash = stable_hash(veto_payload)
            ignored += 1
        for action in plan.vetoes:
            existing_action = db.scalar(
                select(VetoAction).where(VetoAction.action_id == action.action_id)
            )
            if existing_action is not None:
                ignored += 1
                continue
            db.add(
                VetoAction(
                    veto_state_id=veto_state.id,
                    actor_team_id=action.actor_team_id,
                    action_type=action.action_type,
                    target=action.map_id,
                    action_id=action.action_id,
                    action_json={
                        "map_id": action.map_id,
                        "source": "r6tv_manual_csv_zip",
                    },
                    sequence_index=action.sequence_index,
                    legal=True,
                    reason_code="analyst_attested_export",
                )
            )
            created += 1
    return created, ignored


def import_r6tv_zip_batch(
    db: Session,
    *,
    competition_id: UUID,
    uploads: list[tuple[str, bytes]],
    actor: User,
    commit: bool,
    rights_attested: bool,
) -> dict[str, Any]:
    if not uploads:
        raise R6tvImportError("at_least_one_zip_required")
    if len(uploads) > 50:
        raise R6tvImportError("maximum_50_zip_files_per_batch")
    content_hashes = [hashlib.sha256(content).hexdigest() for _, content in uploads]
    if len(content_hashes) != len(set(content_hashes)):
        raise R6tvImportError("duplicate_zip_in_batch")
    if commit and not rights_attested:
        raise R6tvImportError("rights_attestation_required_for_commit")
    competition = db.get(Competition, competition_id)
    if competition is None:
        raise LookupError("competition_not_found")

    combined_hash = stable_hash(
        {
            "competition_id": str(competition_id),
            "files": [
                {
                    "name": filename,
                    "sha256": content_hash,
                }
                for (filename, _content), content_hash in zip(
                    uploads,
                    content_hashes,
                    strict=True,
                )
            ],
        }
    )
    idempotency_key = (
        f"r6tv-zip-batch:{competition_id}:{combined_hash}:{str(commit).lower()}"
    )
    existing_job = db.scalar(
        select(IngestJob).where(IngestJob.idempotency_key == idempotency_key)
    )
    if existing_job is not None:
        return _result_from_job(existing_job, replay=True)

    now = datetime.now(UTC)
    job = IngestJob(
        channel="r6tv_manual_csv_zip",
        job_type="r6tv_zip_batch_import",
        idempotency_key=idempotency_key,
        status="queued",
        input_hash=combined_hash,
        created_by=actor.id,
        started_at=now,
        details_json={
            "provider": "r6tv",
            "import_mode": "analyst_supplied_csv_zip",
            "outbound_network_requests": 0,
            "raw_files_persisted": False,
            "temporary_extraction_created": False,
            "cleanup_policy": "memory_only_and_upload_handle_closed",
            "competition_id": str(competition.id),
            "commit_requested": commit,
        },
    )
    db.add(job)
    db.flush()

    plans: list[PackagePlan] = []
    package_rows: list[dict[str, Any]] = []
    failures = 0
    ignored = 0
    planned_new = 0
    for filename, content in uploads:
        try:
            package = parse_uploaded_zip(filename, content)
            plan = _build_package_plan(db, package, competition_id=competition.id)
            existing, new = _existing_counts(db, plan)
            ignored += existing
            planned_new += new
            plans.append(plan)
            package_rows.append(
                {
                    "package": filename,
                    "result": "ready",
                    "external_match_id": package.external_match_id,
                    "match_id": str(plan.match.id),
                    "counts": {
                        "maps": len(plan.maps),
                        "rounds": len(plan.rounds),
                        "operator_events": len(plan.operators),
                        "veto_actions": len(plan.vetoes),
                        "veto_decider": plan.veto_decider,
                    },
                    "warnings": plan.warnings,
                }
            )
        except (R6tvImportError, KeyError, TypeError) as exc:
            failures += 1
            package_rows.append(
                {
                    "package": filename,
                    "result": "error",
                    "code": str(exc),
                    "cleanup": "memory_released",
                }
            )

    if not commit or failures:
        job.status = "failed" if failures and not plans else "partial" if failures else "succeeded"
        job.finished_at = datetime.now(UTC)
        job.success_count = len(plans)
        job.failure_count = failures
        job.details_json = {
            **job.details_json,
            "packages": package_rows,
            "new_count": planned_new,
            "update_count": 0,
            "conflict_count": failures,
            "ignored_count": ignored,
            "error_count": failures,
            "preview_only": not commit,
            "business_write_applied": False,
        }
        append_audit_event(
            db,
            actor=actor,
            actor_name=actor.display_name,
            actor_role=actor.role,
            action="r6tv_zip_batch_commit" if commit else "r6tv_zip_batch_preview",
            object_type="ingest_job",
            object_id=job.id,
            result=job.status,
            reason="r6tv_analyst_supplied_export",
            after_value={
                "packages": len(plans),
                "failures": failures,
                "raw_files_persisted": False,
            },
            object_hash=combined_hash,
        )
        db.commit()
        return _result_from_job(job)

    snapshot = SourceSnapshot(
        source_type="r6tv_csv_zip_batch",
        source_url=None,
        retrieved_at=now,
        source_revision=f"r6tv-batch-{combined_hash[:12]}",
        content_hash=combined_hash,
        parser_version=R6TV_PARSER_VERSION,
        as_of_time=now,
        payload_json={
            "provider": "r6tv",
            "import_mode": "analyst_supplied_csv_zip",
            "rights_attested": rights_attested,
            "outbound_network_requests": 0,
            "raw_files_persisted": False,
            "packages": package_rows,
        },
        status="verified",
        license_status="analyst_attested_export",
        immutable=True,
        published_by=actor.id,
        published_at=now,
    )
    db.add(snapshot)
    db.flush()
    created = 0
    committed_ignored = 0
    for plan in plans:
        plan_created, plan_ignored = _apply_plan(
            db,
            plan=plan,
            snapshot=snapshot,
            now=now,
        )
        created += plan_created
        committed_ignored += plan_ignored
    for row in package_rows:
        row["result"] = "created"
    job.status = "succeeded"
    job.finished_at = datetime.now(UTC)
    job.success_count = len(plans)
    job.failure_count = 0
    job.source_snapshot_id = snapshot.id
    job.details_json = {
        **job.details_json,
        "packages": package_rows,
        "new_count": created,
        "update_count": 0,
        "conflict_count": 0,
        "ignored_count": committed_ignored,
        "error_count": 0,
        "preview_only": False,
        "business_write_applied": True,
        "snapshot_id": str(snapshot.id),
    }
    append_audit_event(
        db,
        actor=actor,
        actor_name=actor.display_name,
        actor_role=actor.role,
        action="r6tv_zip_batch_commit",
        object_type="source_snapshot",
        object_id=snapshot.id,
        result="success",
        reason="r6tv_analyst_supplied_export",
        after_value={
            "packages": len(plans),
            "created_records": created,
            "ignored_records": committed_ignored,
            "raw_files_persisted": False,
        },
        object_hash=combined_hash,
    )
    db.commit()
    return _result_from_job(job)
