from dataclasses import dataclass
from typing import Any, cast

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer


@dataclass
class TacticTrainingRecord:
    tactic_id: str
    team_id: str
    tactic_type: str
    lineup: list[str]
    tags: list[str]
    evidence: str


@dataclass
class TacticRetrieverArtifact:
    vectorizer: TfidfVectorizer
    matrix: Any
    records: list[TacticTrainingRecord]
    training_rows: int


def _text(record: TacticTrainingRecord) -> str:
    lineup = " ".join(sorted(operator.casefold().strip() for operator in record.lineup))
    tags = " ".join(sorted(tag.casefold().strip() for tag in record.tags))
    return f"{lineup} {tags}"


def fit_tactic_retriever(records: list[TacticTrainingRecord]) -> TacticRetrieverArtifact:
    if len(records) < 5:
        raise ValueError("tactic_retriever_requires_at_least_5_reviewed_records")
    corpus = [_text(record) for record in records]
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=1)
    matrix = vectorizer.fit_transform(corpus)
    return TacticRetrieverArtifact(
        vectorizer=vectorizer,
        matrix=matrix,
        records=records,
        training_rows=len(records),
    )


def predict_tactics(
    artifact: TacticRetrieverArtifact,
    *,
    team_id: str,
    lineup: list[str],
    tags: list[str],
    top_k: int = 3,
) -> list[dict[str, Any]]:
    query = TacticTrainingRecord(
        tactic_id="query",
        team_id=team_id,
        tactic_type="",
        lineup=lineup,
        tags=tags,
        evidence="",
    )
    query_matrix = cast(Any, artifact.vectorizer.transform([_text(query)]))
    team_indices = [
        index for index, record in enumerate(artifact.records) if record.team_id == team_id
    ]
    scope = "team" if len(team_indices) >= 5 else "global_fallback"
    eligible_indices = (
        team_indices if len(team_indices) >= 5 else list(range(len(artifact.records)))
    )
    similarities = (artifact.matrix[eligible_indices] @ query_matrix.T).toarray().ravel()
    ranked_indices = np.argsort(similarities)[::-1][:5]
    scores: dict[str, float] = {}
    evidence: dict[str, list[dict[str, Any]]] = {}
    for ranked_index in ranked_indices:
        record = artifact.records[eligible_indices[int(ranked_index)]]
        similarity = max(0.0, float(similarities[int(ranked_index)]))
        scores[record.tactic_type] = scores.get(record.tactic_type, 0.0) + similarity
        evidence.setdefault(record.tactic_type, []).append(
            {
                "tactic_id": record.tactic_id,
                "team_id": record.team_id,
                "similarity": round(similarity, 4),
                "evidence": record.evidence,
            }
        )
    total = sum(scores.values())
    if total <= 0:
        return []
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)[:top_k]
    return [
        {
            "tactic_type": tactic_type,
            "probability": round(score / total, 4),
            "evidence": evidence[tactic_type][:3],
            "scope": scope,
        }
        for tactic_type, score in ranked
    ]


def team_lineup_candidates(
    artifact: TacticRetrieverArtifact,
    *,
    team_id: str,
    exclude_lineup: list[str] | None = None,
    top_k: int = 3,
) -> list[dict[str, Any]]:
    excluded = frozenset(operator.casefold() for operator in (exclude_lineup or []))
    counts: dict[tuple[str, ...], int] = {}
    evidence: dict[tuple[str, ...], list[str]] = {}
    for record in artifact.records:
        if record.team_id != team_id:
            continue
        canonical = tuple(sorted(operator.casefold() for operator in record.lineup))
        if len(canonical) != 5 or set(canonical) == excluded:
            continue
        counts[canonical] = counts.get(canonical, 0) + 1
        evidence.setdefault(canonical, []).append(record.tactic_id)
    if not counts:
        return []
    total = sum(counts.values())
    ranked = sorted(counts.items(), key=lambda item: item[1], reverse=True)[:top_k]
    return [
        {
            "lineup": list(lineup),
            "probability": round(count / total, 4),
            "supporting_tactic_ids": evidence[lineup][:5],
            "scope": "team",
        }
        for lineup, count in ranked
    ]
