import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Literal, cast
from uuid import UUID

Side = Literal["A", "B"]
ActionType = Literal["BAN_MAP", "PICK_MAP", "SELECT_SIDE", "AUTO_DECIDER"]


class RuleError(ValueError):
    """Raised when an unknown rule or illegal BP action is requested."""


@dataclass(frozen=True)
class RuleStep:
    actor: Side | Literal["AUTO"]
    action: ActionType


@dataclass(frozen=True)
class RuleConfig:
    version: str
    best_of: int
    steps: tuple[RuleStep, ...]
    test_fixture: bool = True


@dataclass
class BPState:
    match_id: UUID
    team_a_id: UUID
    team_b_id: UUID
    rules_version: str
    sequence_index: int
    remaining_maps: list[str]
    selected_maps: list[str]
    map_side_assignments: dict[str, Side]
    side_chooser: Side | None
    actor: Side | None
    completed: bool
    ot_side_chooser: Side | None = None
    history: list[dict] = field(default_factory=list)

    @property
    def state_hash(self) -> str:
        payload = asdict(self)
        payload["match_id"] = str(payload["match_id"])
        payload["team_a_id"] = str(payload["team_a_id"])
        payload["team_b_id"] = str(payload["team_b_id"])
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        payload = asdict(self)
        payload["match_id"] = str(payload["match_id"])
        payload["team_a_id"] = str(payload["team_a_id"])
        payload["team_b_id"] = str(payload["team_b_id"])
        payload["state_hash"] = self.state_hash
        return payload


BO3_SYNTHETIC_V1 = RuleConfig(
    version="BO3-v2.1-alpha",
    best_of=3,
    steps=(
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("A", "PICK_MAP"),
        RuleStep("B", "SELECT_SIDE"),
        RuleStep("B", "PICK_MAP"),
        RuleStep("A", "SELECT_SIDE"),
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("AUTO", "AUTO_DECIDER"),
    ),
)

BO1_SYNTHETIC_V1 = RuleConfig(
    version="BO1-v2.1-alpha",
    best_of=1,
    steps=(
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("AUTO", "AUTO_DECIDER"),
    ),
)

BO5_SYNTHETIC_V1 = RuleConfig(
    version="BO5-v2.1-alpha",
    best_of=5,
    steps=(
        RuleStep("A", "PICK_MAP"),
        RuleStep("B", "SELECT_SIDE"),
        RuleStep("B", "PICK_MAP"),
        RuleStep("A", "SELECT_SIDE"),
        RuleStep("A", "PICK_MAP"),
        RuleStep("B", "SELECT_SIDE"),
        RuleStep("B", "PICK_MAP"),
        RuleStep("A", "SELECT_SIDE"),
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("AUTO", "AUTO_DECIDER"),
    ),
)

BO3_NINE_MAP_V1 = RuleConfig(
    version="BO3-v2.2-nine-map",
    best_of=3,
    steps=(
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("A", "PICK_MAP"),
        RuleStep("B", "SELECT_SIDE"),
        RuleStep("B", "PICK_MAP"),
        RuleStep("A", "SELECT_SIDE"),
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("AUTO", "AUTO_DECIDER"),
    ),
)

BO1_NINE_MAP_V1 = RuleConfig(
    version="BO1-v2.2-nine-map",
    best_of=1,
    steps=(
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("AUTO", "AUTO_DECIDER"),
    ),
)

BO5_NINE_MAP_V1 = RuleConfig(
    version="BO5-v2.2-nine-map",
    best_of=5,
    steps=(
        RuleStep("A", "PICK_MAP"),
        RuleStep("B", "SELECT_SIDE"),
        RuleStep("B", "PICK_MAP"),
        RuleStep("A", "SELECT_SIDE"),
        RuleStep("A", "PICK_MAP"),
        RuleStep("B", "SELECT_SIDE"),
        RuleStep("B", "PICK_MAP"),
        RuleStep("A", "SELECT_SIDE"),
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("A", "BAN_MAP"),
        RuleStep("B", "BAN_MAP"),
        RuleStep("AUTO", "AUTO_DECIDER"),
    ),
)

RULESETS: dict[str, RuleConfig] = {
    BO3_SYNTHETIC_V1.version: BO3_SYNTHETIC_V1,
    BO1_SYNTHETIC_V1.version: BO1_SYNTHETIC_V1,
    BO5_SYNTHETIC_V1.version: BO5_SYNTHETIC_V1,
    BO3_NINE_MAP_V1.version: BO3_NINE_MAP_V1,
    BO1_NINE_MAP_V1.version: BO1_NINE_MAP_V1,
    BO5_NINE_MAP_V1.version: BO5_NINE_MAP_V1,
}


def get_ruleset(version: str) -> RuleConfig:
    try:
        return RULESETS[version]
    except KeyError as exc:
        raise RuleError(f"unknown_rules_version:{version}") from exc


def start_state(
    *,
    match_id: UUID,
    team_a_id: UUID,
    team_b_id: UUID,
    map_pool: list[str],
    rules_version: str,
) -> BPState:
    if len(set(map_pool)) != len(map_pool):
        raise RuleError("map_pool_contains_duplicates")
    config = get_ruleset(rules_version)
    required_map_count = 9 if "nine-map" in rules_version else 7
    if len(map_pool) != required_map_count:
        raise RuleError(f"{rules_version}_requires_{required_map_count}_maps")
    first_actor = config.steps[0].actor
    return BPState(
        match_id=match_id,
        team_a_id=team_a_id,
        team_b_id=team_b_id,
        rules_version=rules_version,
        sequence_index=0,
        remaining_maps=list(map_pool),
        selected_maps=[],
        map_side_assignments={},
        side_chooser=actor_to_side(first_actor),
        actor=actor_to_side(first_actor),
        completed=False,
        history=[],
    )


def actor_to_side(actor: str) -> Side | None:
    return cast(Side, actor) if actor in {"A", "B"} else None


def _current_step(state: BPState) -> RuleStep | None:
    config = get_ruleset(state.rules_version)
    if state.completed or state.sequence_index >= len(config.steps):
        return None
    return config.steps[state.sequence_index]


def legal_actions(state: BPState) -> list[dict]:
    step = _current_step(state)
    if step is None:
        return []
    if step.action in {"BAN_MAP", "PICK_MAP"}:
        return [
            {
                "action_id": f"{state.sequence_index}:{step.action}:{map_id}",
                "action_type": step.action,
                "actor": step.actor,
                "actor_team_id": str(state.team_a_id if step.actor == "A" else state.team_b_id),
                "target": map_id,
                "effects": [f"remove:{map_id}"],
            }
            for map_id in state.remaining_maps
        ]
    if step.action == "SELECT_SIDE":
        if not state.selected_maps:
            raise RuleError("select_side_without_selected_map")
        selected = state.selected_maps[-1]
        return [
            {
                "action_id": f"{state.sequence_index}:SELECT_SIDE:{selected}:{side}",
                "action_type": "SELECT_SIDE",
                "actor": step.actor,
                "actor_team_id": str(state.team_a_id if step.actor == "A" else state.team_b_id),
                "target": selected,
                "side": side,
                "effects": [f"side:{selected}={side}"],
            }
            for side in ("A", "B")
        ]
    if step.action == "AUTO_DECIDER":
        if len(state.remaining_maps) != 1:
            raise RuleError("auto_decider_requires_one_remaining_map")
        target = state.remaining_maps[0]
        return [
            {
                "action_id": f"{state.sequence_index}:AUTO_DECIDER:{target}",
                "action_type": "AUTO_DECIDER",
                "actor": "AUTO",
                "actor_team_id": None,
                "target": target,
                "effects": [f"decider:{target}"],
            }
        ]
    raise RuleError(f"unknown_action_type:{step.action}")


def apply_action(state: BPState, action: dict) -> BPState:
    legal = legal_actions(state)
    if not any(candidate["action_id"] == action.get("action_id") for candidate in legal):
        raise RuleError("illegal_action")

    next_state = BPState(**asdict(state))
    step = _current_step(state)
    assert step is not None
    target = action["target"]

    if step.action == "BAN_MAP":
        next_state.remaining_maps.remove(target)
    elif step.action == "PICK_MAP":
        next_state.remaining_maps.remove(target)
        next_state.selected_maps.append(target)
    elif step.action == "SELECT_SIDE":
        next_state.map_side_assignments[target] = action["side"]
    elif step.action == "AUTO_DECIDER":
        next_state.remaining_maps.remove(target)
        next_state.selected_maps.append(target)

    next_state.history.append(
        {
            "sequence_index": state.sequence_index,
            "actor": step.actor,
            "action_type": step.action,
            **action,
        }
    )
    next_state.sequence_index += 1
    config = get_ruleset(state.rules_version)
    if next_state.sequence_index >= len(config.steps):
        next_state.completed = True
        next_state.actor = None
        next_state.side_chooser = None
    else:
        next_step = config.steps[next_state.sequence_index]
        next_state.actor = None if next_step.actor == "AUTO" else next_step.actor
        next_state.side_chooser = actor_to_side(next_step.actor)
    return next_state


def enumerate_tree(
    state: BPState,
    *,
    max_leaves: int = 25_000,
) -> list[BPState]:
    leaves: list[BPState] = []

    def walk(current: BPState) -> None:
        if len(leaves) > max_leaves:
            raise RuleError("tree_leaf_limit_exceeded")
        actions = legal_actions(current)
        if not actions:
            leaves.append(current)
            return
        for action in actions:
            walk(apply_action(current, action))

    walk(state)
    return leaves


def summarize_tree(
    state: BPState,
    *,
    max_leaves: int = 250_000,
) -> dict:
    leaf_count = 0
    selected_map_counts: dict[int, int] = {}
    all_completed = True

    def walk(current: BPState) -> None:
        nonlocal leaf_count, all_completed
        if leaf_count > max_leaves:
            raise RuleError("tree_leaf_limit_exceeded")
        actions = legal_actions(current)
        if not actions:
            leaf_count += 1
            all_completed = all_completed and current.completed
            selected_map_counts[len(current.selected_maps)] = (
                selected_map_counts.get(len(current.selected_maps), 0) + 1
            )
            return
        for action in actions:
            walk(apply_action(current, action))

    walk(state)
    return {
        "leaf_count": leaf_count,
        "all_completed": all_completed,
        "selected_map_count_distribution": selected_map_counts,
        "state_hash_algorithm": "sha256",
    }
