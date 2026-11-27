from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select, text

from app.config import get_settings
from app.deps import DbSession
from app.models import Prediction, User
from app.observability import metrics_snapshot, prometheus_metrics

router = APIRouter(tags=["运行状态"])


@router.get("/healthz")
def healthz() -> dict:
    return {"status": "ok", "service": get_settings().app_name}


@router.get("/readyz")
def readyz(db: DbSession) -> dict:
    db.execute(text("SELECT 1"))
    user_count = db.scalar(select(func.count()).select_from(User)) or 0
    settings = get_settings()
    return {
        "status": "ready" if user_count else "seeded_but_uninitialized",
        "database": "ok",
        "users": user_count,
        "liquipedia_mode": settings.liquipedia_mode,
        "liquipedia_configured": settings.liquipedia_configured,
        "r6tv_mode": settings.r6tv_mode,
        "r6tv_configured": settings.r6tv_api_configured,
        "r6tv_outbound_scraping": False,
    }


@router.get("/metrics")
def metrics(db: DbSession) -> dict:
    prediction_count = db.scalar(select(func.count()).select_from(Prediction)) or 0
    request_metrics = metrics_snapshot()
    return {
        "predictions_total": prediction_count,
        "service_up": 1,
        "liquipedia_external_calls_total": 0,
        **request_metrics,
    }


@router.get("/metrics/prometheus", response_class=PlainTextResponse)
def prometheus(db: DbSession) -> PlainTextResponse:
    prediction_count = db.scalar(select(func.count()).select_from(Prediction)) or 0
    settings = get_settings()
    payload = prometheus_metrics(
        service_name=settings.app_name,
        environment=settings.environment,
        version="1.2.0-alpha.1",
        prediction_rows=prediction_count,
    )
    return PlainTextResponse(
        payload,
        media_type="text/plain; version=0.0.4",
    )
