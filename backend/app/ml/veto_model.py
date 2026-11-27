from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

FEATURE_NAMES = [
    "actor_rating",
    "opponent_rating",
    "rating_diff",
    "sequence_index",
    "remaining_count",
    "map_global_rate",
    "actor_map_rate",
    "is_pick_step",
]


@dataclass
class VetoActionExample:
    state_id: str
    legal_candidates: list[dict[str, Any]]
    chosen_target: str


@dataclass
class VetoPrediction:
    target: str
    probability: float


@dataclass
class VetoModelArtifact:
    pipeline: Pipeline
    training_states: int
    validation_states: int
    validation_log_loss: float
    baseline_log_loss: float
    feature_names: list[str]


def _matrix(examples: list[VetoActionExample]) -> tuple[np.ndarray, np.ndarray]:
    rows: list[list[float]] = []
    labels: list[int] = []
    for example in examples:
        for candidate in example.legal_candidates:
            rows.append([float(candidate[name]) for name in FEATURE_NAMES])
            labels.append(1 if candidate["target"] == example.chosen_target else 0)
    return np.asarray(rows, dtype=float), np.asarray(labels, dtype=int)


def train_veto_baseline(
    examples: list[VetoActionExample],
    *,
    seed: int = 42017,
) -> VetoModelArtifact:
    if len(examples) < 8:
        raise ValueError("veto_baseline_requires_at_least_8_states")
    state_ids = sorted({example.state_id for example in examples})
    rng = np.random.default_rng(seed)
    rng.shuffle(state_ids)
    split = max(4, int(len(state_ids) * 0.8))
    train_ids = set(state_ids[:split])
    validation_ids = set(state_ids[split:])
    train = [example for example in examples if example.state_id in train_ids]
    validation = [example for example in examples if example.state_id in validation_ids]
    if not validation:
        validation = train[-2:]
        train = train[:-2]

    x_train, y_train = _matrix(train)
    x_validation, y_validation = _matrix(validation)
    if len(set(y_train.tolist())) < 2:
        raise ValueError("veto_training_requires_positive_and_negative_actions")

    pipeline = Pipeline(
        [
            ("scale", StandardScaler()),
            (
                "model",
                LogisticRegression(
                    C=1.0,
                    class_weight="balanced",
                    max_iter=1000,
                    random_state=seed,
                ),
            ),
        ]
    )
    pipeline.fit(x_train, y_train)
    validation_probabilities = pipeline.predict_proba(x_validation)[:, 1]
    candidate_log_loss = float(log_loss(y_validation, validation_probabilities))

    unconditional_rate = float(np.mean(y_train))
    baseline_probabilities = np.full_like(y_validation, max(0.001, unconditional_rate))
    baseline_log_loss = float(log_loss(y_validation, baseline_probabilities))
    return VetoModelArtifact(
        pipeline=pipeline,
        training_states=len(train),
        validation_states=len(validation),
        validation_log_loss=candidate_log_loss,
        baseline_log_loss=baseline_log_loss,
        feature_names=FEATURE_NAMES,
    )


def predict_legal_actions(
    artifact: VetoModelArtifact,
    candidates: list[dict[str, Any]],
) -> list[VetoPrediction]:
    if not candidates:
        return []
    matrix = np.asarray(
        [[float(candidate[name]) for name in artifact.feature_names] for candidate in candidates]
    )
    raw = artifact.pipeline.predict_proba(matrix)[:, 1]
    raw = np.clip(raw, 1e-9, None)
    normalized = raw / raw.sum()
    output = [
        VetoPrediction(target=str(candidate["target"]), probability=float(probability))
        for candidate, probability in zip(candidates, normalized, strict=True)
    ]
    return sorted(output, key=lambda item: item.probability, reverse=True)
