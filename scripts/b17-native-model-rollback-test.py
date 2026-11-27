from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.models import ModelRelease, ModelRun, User
from app.security import hash_password
from app.services.model_registry import rollback_model


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify model rollback on PostgreSQL.")
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    engine = create_engine(args.database_url)
    try:
        with Session(engine) as db:
            actor = User(
                username=f"rollback-verifier-{uuid4().hex[:8]}",
                display_name="B17 Rollback Verifier",
                role="analyst",
                password_hash=hash_password("Rollback!2026"),
            )
            db.add(actor)
            db.flush()
            current = ModelRun(
                model_type="map_probability",
                version=f"rollback-current-{uuid4()}",
                algorithm="beta-binomial",
                status="production",
                metrics_json={"formal_release_gate_met": True},
                model_card_json={"summary": "B17 PostgreSQL rollback probe"},
            )
            target = ModelRun(
                model_type="map_probability",
                version=f"rollback-target-{uuid4()}",
                algorithm="beta-binomial",
                status="rolled_back",
                metrics_json={"formal_release_gate_met": True},
                model_card_json={"summary": "B17 PostgreSQL rollback target"},
            )
            db.add_all([current, target])
            db.flush()
            db.add_all(
                [
                    ModelRelease(
                        model_type="map_probability",
                        model_run_id=current.id,
                        previous_model_run_id=target.id,
                        stage="production",
                        is_production_pointer=True,
                        approver_id=actor.id,
                        reason="rollback verification setup",
                        evidence_json={"test": True},
                    ),
                    ModelRelease(
                        model_type="map_probability",
                        model_run_id=target.id,
                        stage="production",
                        is_production_pointer=False,
                        approver_id=actor.id,
                        reason="prior production history",
                        evidence_json={"test": True},
                    ),
                ]
            )
            db.commit()

            release = rollback_model(
                db,
                model_type="map_probability",
                target_model_run_id=target.id,
                reason="B17 deployed PostgreSQL rollback verification",
                actor=actor,
            )
            db.refresh(current)
            db.refresh(target)
            pointer_count = db.scalar(
                select(func.count())
                .select_from(ModelRelease)
                .where(
                    ModelRelease.model_type == "map_probability",
                    ModelRelease.is_production_pointer.is_(True),
                )
            )
            report = {
                "generated_at": datetime.now(UTC).isoformat(),
                "database_engine": "postgresql",
                "current_model_status": current.status,
                "target_model_status": target.status,
                "production_pointer_count": pointer_count,
                "rollback_previous_model_run_id": str(release.previous_model_run_id),
                "target_model_run_id": str(target.id),
                "passed": (
                    current.status == "rolled_back"
                    and target.status == "production"
                    and pointer_count == 1
                    and release.previous_model_run_id == current.id
                ),
            }
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(
                json.dumps(report, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            if not report["passed"]:
                raise RuntimeError(json.dumps(report, ensure_ascii=False, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
