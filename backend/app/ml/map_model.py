import math
from dataclasses import asdict, dataclass

from scipy.stats import beta


@dataclass
class MapProbabilityEstimate:
    mean: float
    lower_90: float
    upper_90: float
    effective_sample_size: float
    p_advantage_positive: float
    prediction_status: str
    warnings: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def _logit(value: float) -> float:
    value = min(max(value, 1e-5), 1 - 1e-5)
    return math.log(value / (1 - value))


def _sigmoid(value: float) -> float:
    return 1 / (1 + math.exp(-value))


def predict_map_probability(
    *,
    wins: int,
    trials: int,
    side_map_base_rate: float,
    target_rating: float,
    opponent_rating: float,
    prior_strength: float = 24.0,
    min_high_confidence_sample: int = 80,
    min_fallback_sample: int = 30,
) -> MapProbabilityEstimate:
    """Beta-Binomial baseline for a team-map-side condition.

    The prior mean is the league map/side base rate adjusted by the observed
    team rating differential. This is deliberately a baseline, not a claim of
    causal BP value.
    """
    if wins < 0 or trials < 0 or wins > trials:
        raise ValueError("invalid win/trial counts")
    if not 0 < side_map_base_rate < 1:
        raise ValueError("side_map_base_rate must be between 0 and 1")

    rating_diff = max(-1.0, min(1.0, target_rating - opponent_rating))
    prior_mean = _sigmoid(_logit(side_map_base_rate) + 2.2 * rating_diff)
    prior_mean = min(max(prior_mean, 0.02), 0.98)
    alpha = wins + prior_mean * prior_strength
    beta_param = (trials - wins) + (1 - prior_mean) * prior_strength
    posterior = beta(alpha, beta_param)
    mean = float(posterior.mean())
    lower = float(posterior.ppf(0.05))
    upper = float(posterior.ppf(0.95))

    warnings: list[str] = []
    if trials == 0:
        status = "fallback"
        warnings.append("no_observed_rounds_for_condition")
    elif trials < min_fallback_sample:
        status = "fallback"
        warnings.append("sample_below_30_round_fallback_threshold")
    elif trials < min_high_confidence_sample:
        status = "low_confidence"
        warnings.append("sample_below_80_round_high_confidence_threshold")
    else:
        status = "ok"

    if upper - lower > 0.28:
        warnings.append("wide_90_percent_interval")
    return MapProbabilityEstimate(
        mean=mean,
        lower_90=max(0.0, lower),
        upper_90=min(1.0, upper),
        effective_sample_size=float(trials + prior_strength),
        p_advantage_positive=float(1 - posterior.cdf(0.5)),
        prediction_status=status,
        warnings=warnings,
    )


def rating_from_rounds(wins: int, trials: int, prior_strength: float = 50.0) -> float:
    """Smoothed observable rating used only by the baseline adapter."""
    return (wins + prior_strength * 0.5) / (trials + prior_strength)


def brier_score(probabilities: list[float], outcomes: list[int]) -> float:
    if len(probabilities) != len(outcomes) or not probabilities:
        raise ValueError("probabilities and outcomes must have equal non-zero length")
    return sum(
        (probability - outcome) ** 2
        for probability, outcome in zip(probabilities, outcomes, strict=True)
    ) / len(probabilities)


def expected_calibration_error(
    probabilities: list[float],
    outcomes: list[int],
    bins: int = 10,
) -> float:
    if len(probabilities) != len(outcomes) or not probabilities:
        raise ValueError("probabilities and outcomes must have equal non-zero length")
    total = len(probabilities)
    error = 0.0
    for index in range(bins):
        lower = index / bins
        upper = (index + 1) / bins
        members = [
            (probability, outcome)
            for probability, outcome in zip(probabilities, outcomes, strict=True)
            if lower <= probability < upper or (index == bins - 1 and probability == 1.0)
        ]
        if not members:
            continue
        confidence = sum(item[0] for item in members) / len(members)
        accuracy = sum(item[1] for item in members) / len(members)
        error += (len(members) / total) * abs(confidence - accuracy)
    return error
