from time import perf_counter
from uuid import uuid4

import pytest

from app.domain.bp_rules import RuleError, apply_action, enumerate_tree, legal_actions, start_state
from app.ml.map_model import expected_calibration_error, predict_map_probability
from app.ml.offline_rl import (
    check_offline_rl_eligibility,
    ips_policy_value,
    mask_action_scores,
)
from app.ml.tactic_model import (
    TacticTrainingRecord,
    fit_tactic_retriever,
    predict_tactics,
    team_lineup_candidates,
)
from app.ml.veto_model import VetoActionExample, predict_legal_actions, train_veto_baseline


def test_bp_state_machine_enumerates_complete_legal_tree() -> None:
    state = start_state(
        match_id=uuid4(),
        team_a_id=uuid4(),
        team_b_id=uuid4(),
        map_pool=["a", "b", "c", "d", "e", "f", "g"],
        rules_version="BO3-v2.1-alpha",
    )
    leaves = enumerate_tree(state)
    assert len(leaves) == 20_160
    assert all(leaf.completed for leaf in leaves)
    assert all(not leaf.remaining_maps for leaf in leaves)
    assert all(len(leaf.selected_maps) == 3 for leaf in leaves)


def test_nine_map_bo3_starts_unlocked_and_completes_without_prefilled_actions() -> None:
    state = start_state(
        match_id=uuid4(),
        team_a_id=uuid4(),
        team_b_id=uuid4(),
        map_pool=[f"map-{index}" for index in range(9)],
        rules_version="BO3-v2.2-nine-map",
    )
    assert state.sequence_index == 0
    assert len(state.remaining_maps) == 9
    assert not state.selected_maps
    assert len(legal_actions(state)) == 9
    while not state.completed:
        state = apply_action(state, legal_actions(state)[0])
    assert len(state.selected_maps) == 3
    assert not state.remaining_maps


def test_bp_rejects_illegal_action() -> None:
    state = start_state(
        match_id=uuid4(),
        team_a_id=uuid4(),
        team_b_id=uuid4(),
        map_pool=["a", "b", "c", "d", "e", "f", "g"],
        rules_version="BO3-v2.1-alpha",
    )
    action = legal_actions(state)[0]
    invalid = action | {"target": "not-in-pool", "action_id": "forged"}
    with pytest.raises(RuleError, match="illegal_action"):
        apply_action(state, invalid)


def test_bp_legal_update_p95_is_below_five_seconds() -> None:
    state = start_state(
        match_id=uuid4(),
        team_a_id=uuid4(),
        team_b_id=uuid4(),
        map_pool=["a", "b", "c", "d", "e", "f", "g"],
        rules_version="BO3-v2.1-alpha",
    )
    samples = []
    for _ in range(200):
        start = perf_counter()
        actions = legal_actions(state)
        apply_action(state, actions[0])
        samples.append(perf_counter() - start)
    samples.sort()
    p95 = samples[int(len(samples) * 0.95) - 1]
    assert p95 < 5.0


def test_map_probability_interval_and_fallback_status() -> None:
    estimate = predict_map_probability(
        wins=10,
        trials=20,
        side_map_base_rate=0.5,
        target_rating=0.62,
        opponent_rating=0.48,
    )
    assert 0 < estimate.lower_90 < estimate.mean < estimate.upper_90 < 1
    assert estimate.prediction_status == "fallback"
    assert "sample_below_30_round_fallback_threshold" in estimate.warnings
    assert expected_calibration_error([0.1, 0.9], [0, 1]) < 0.11


def test_veto_model_probabilities_are_normalized_on_legal_actions() -> None:
    examples = []
    for index in range(30):
        candidates = [
            {
                "target": map_id,
                "actor_rating": 0.55,
                "opponent_rating": 0.48,
                "rating_diff": 0.07,
                "sequence_index": index % 8,
                "remaining_count": 5,
                "map_global_rate": 0.1 + map_index * 0.1,
                "actor_map_rate": 0.15 + map_index * 0.08,
                "is_pick_step": map_index % 2,
            }
            for map_index, map_id in enumerate(("a", "b", "c", "d", "e"))
        ]
        examples.append(
            VetoActionExample(
                state_id=f"state-{index}",
                legal_candidates=candidates,
                chosen_target=candidates[index % len(candidates)]["target"],
            )
        )
    artifact = train_veto_baseline(examples, seed=7)
    predictions = predict_legal_actions(artifact, examples[0].legal_candidates)
    assert abs(sum(item.probability for item in predictions) - 1.0) < 1e-8
    assert "f" not in {item.target for item in predictions}


def test_tactic_retrieval_is_lineup_permutation_invariant() -> None:
    records = [
        TacticTrainingRecord(
            tactic_id=f"t{i}",
            team_id="team-a",
            tactic_type=("split", "rotate", "retake")[i % 3],
            lineup=lineup,
            tags=["2F", "smoke"],
            evidence=f"evidence-{i}",
        )
        for i, lineup in enumerate(
            [
                ["Lion", "Dokkaebi", "Sens", "Ace", "Hibana"],
                ["Hibana", "Ace", "Sens", "Dokkaebi", "Lion"],
                ["Castle", "Mute", "Azami", "Mira", "Valkyrie"],
                ["Mute", "Castle", "Valkyrie", "Azami", "Mira"],
                ["Sledge", "Buck", "Iana", "Nomad", "Capitao"],
                ["Iana", "Sledge", "Nomad", "Capitao", "Buck"],
            ]
        )
    ]
    artifact = fit_tactic_retriever(records)
    a = predict_tactics(
        artifact,
        team_id="team-a",
        lineup=["Lion", "Dokkaebi", "Sens", "Ace", "Hibana"],
        tags=["2F", "smoke"],
    )
    b = predict_tactics(
        artifact,
        team_id="team-a",
        lineup=["Hibana", "Ace", "Sens", "Dokkaebi", "Lion"],
        tags=["smoke", "2F"],
    )
    assert a == b
    assert a[0]["scope"] == "team"
    candidates = team_lineup_candidates(
        artifact,
        team_id="team-a",
        exclude_lineup=["Lion", "Dokkaebi", "Sens", "Ace", "Hibana"],
    )
    assert candidates
    assert len(candidates[0]["lineup"]) == 5


def test_offline_rl_thresholds_masking_and_ips() -> None:
    blocked = check_offline_rl_eligibility(
        transition_count=999,
        reviewed_tactic_count=99,
    )
    assert blocked.eligible is False
    probabilities = mask_action_scores([2.0, 1.0, 100.0], [True, True, False])
    assert probabilities[-1] == 0
    assert abs(sum(probabilities) - 1) < 1e-9
    estimate = ips_policy_value(
        rewards=[1.0, 0.0, 1.0],
        behavior_probabilities=[0.4, 0.4, 0.5],
        target_probabilities=[0.5, 0.2, 0.5],
    )
    assert "lower_95" in estimate and "upper_95" in estimate
