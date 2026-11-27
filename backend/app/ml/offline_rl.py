import math
from dataclasses import dataclass

import numpy as np


@dataclass
class OfflineRLEligibility:
    eligible: bool
    required_transitions: int
    available_transitions: int
    required_reviewed_tactics: int
    available_reviewed_tactics: int
    reasons: list[str]


def check_offline_rl_eligibility(
    *,
    transition_count: int,
    reviewed_tactic_count: int,
) -> OfflineRLEligibility:
    reasons: list[str] = []
    if transition_count < 1000:
        reasons.append("transition_count_below_1000")
    if reviewed_tactic_count < 100:
        reasons.append("reviewed_tactic_count_below_100")
    return OfflineRLEligibility(
        eligible=not reasons,
        required_transitions=1000,
        available_transitions=transition_count,
        required_reviewed_tactics=100,
        available_reviewed_tactics=reviewed_tactic_count,
        reasons=reasons,
    )


def mask_action_scores(
    scores: list[float],
    legal_mask: list[bool],
) -> list[float]:
    if len(scores) != len(legal_mask):
        raise ValueError("scores and legal_mask must have equal length")
    masked = np.asarray(
        [
            score if legal else float("-inf")
            for score, legal in zip(scores, legal_mask, strict=True)
        ],
        dtype=float,
    )
    if not np.isfinite(masked).any():
        raise ValueError("no_legal_action")
    shifted = masked - np.max(masked)
    exponentials = np.where(np.isfinite(shifted), np.exp(shifted), 0.0)
    return (exponentials / exponentials.sum()).tolist()


def ips_policy_value(
    *,
    rewards: list[float],
    behavior_probabilities: list[float],
    target_probabilities: list[float],
    max_weight: float = 10.0,
) -> dict[str, float]:
    if not rewards or not (
        len(rewards) == len(behavior_probabilities) == len(target_probabilities)
    ):
        raise ValueError("rewards and probabilities must have equal non-zero length")
    weights = []
    for target, behavior in zip(target_probabilities, behavior_probabilities, strict=True):
        if behavior <= 0 or target <= 0:
            raise ValueError("policy probabilities must be positive")
        weights.append(min(target / behavior, max_weight))
    weight_array = np.asarray(weights, dtype=float)
    reward_array = np.asarray(rewards, dtype=float)
    estimate = float(np.mean(weight_array * reward_array))
    effective_sample = float(weight_array.sum() ** 2 / max((weight_array**2).sum(), 1e-12))
    # A conservative interval for the alpha prototype, not a production causal estimate.
    half_width = (
        1.96 * float(np.std(weight_array * reward_array, ddof=1)) / math.sqrt(max(len(rewards), 1))
    )
    return {
        "mean": estimate,
        "lower_95": estimate - half_width,
        "upper_95": estimate + half_width,
        "effective_sample_size": effective_sample,
        "max_weight": float(weight_array.max()),
    }
