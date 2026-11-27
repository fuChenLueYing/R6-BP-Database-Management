from uuid import uuid4

from fastapi import APIRouter, HTTPException

from app.deps import CurrentUser
from app.domain.bp_rules import (
    RULESETS,
    RuleError,
    get_ruleset,
    start_state,
    summarize_tree,
)
from app.schemas import RuleTreeRequest, RuleTreeResult

router = APIRouter(prefix="/api/v1/rules", tags=["规则引擎"])


@router.get("", response_model=list[dict])
def list_rulesets(_: CurrentUser) -> list[dict]:
    return [
        {
            "version": config.version,
            "best_of": config.best_of,
            "test_fixture": config.test_fixture,
            "step_count": len(config.steps),
        }
        for config in RULESETS.values()
    ]


@router.get("/{version}", response_model=dict)
def get_rule(version: str, _: CurrentUser) -> dict:
    try:
        config = get_ruleset(version)
    except RuleError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc)}) from exc
    return {
        "version": config.version,
        "best_of": config.best_of,
        "test_fixture": config.test_fixture,
        "steps": [{"actor": step.actor, "action": step.action} for step in config.steps],
    }


@router.post("/{version}/tree", response_model=RuleTreeResult)
def inspect_tree(
    version: str,
    request: RuleTreeRequest,
    _: CurrentUser,
) -> RuleTreeResult:
    try:
        config = get_ruleset(version)
        state = start_state(
            match_id=uuid4(),
            team_a_id=request.team_a_id,
            team_b_id=request.team_b_id,
            map_pool=request.map_pool,
            rules_version=version,
        )
        summary = summarize_tree(state)
    except RuleError as exc:
        raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc
    return RuleTreeResult(
        rules_version=version,
        best_of=config.best_of,
        test_fixture=config.test_fixture,
        steps=[{"actor": step.actor, "action": step.action} for step in config.steps],
        **summary,
    )
