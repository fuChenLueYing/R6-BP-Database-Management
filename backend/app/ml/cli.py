import argparse
import json
from uuid import UUID

from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.ml.training import train_baselines
from app.models import SourceSnapshot, User


def main() -> None:
    parser = argparse.ArgumentParser(description="Train R6-MAPBP offline baselines")
    parser.add_argument("--snapshot-id", type=UUID, default=None)
    parser.add_argument("--rules-version", default="BO3-v2.1-alpha")
    parser.add_argument("--seed", type=int, default=42017)
    args = parser.parse_args()

    with SessionLocal() as db:
        analyst = db.scalar(select(User).where(User.username == "analyst"))
        if analyst is None:
            raise SystemExit("Run app.seed first; analyst fixture user is missing")
        snapshot = (
            db.get(SourceSnapshot, args.snapshot_id)
            if args.snapshot_id
            else db.scalar(
                select(SourceSnapshot)
                .where(SourceSnapshot.status.in_(["verified", "published"]))
                .order_by(SourceSnapshot.as_of_time.desc())
                .limit(1)
            )
        )
        if snapshot is None:
            raise SystemExit("No verified source snapshot is available")
        model_runs, warnings = train_baselines(
            db,
            snapshot_id=snapshot.id,
            rules_version=args.rules_version,
            actor=analyst,
            seed=args.seed,
        )
        print(
            json.dumps(
                {
                    "environment": get_settings().environment,
                    "snapshot_id": str(snapshot.id),
                    "models": [
                        {
                            "id": str(model.id),
                            "type": model.model_type,
                            "version": model.version,
                            "status": model.status,
                            "metrics": model.metrics_json,
                            "artifact_uri": model.artifact_uri,
                        }
                        for model in model_runs
                    ],
                    "warnings": warnings,
                },
                ensure_ascii=False,
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
