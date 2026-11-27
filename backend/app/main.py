import logging
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import (
    audit,
    auth,
    catalog,
    feedback,
    health,
    imports,
    ingest,
    models,
    predictions,
    reviews,
    rules,
    tactics,
    users,
)
from app.config import get_settings
from app.database import SessionLocal, engine
from app.deps import CurrentUser
from app.models import Base, User
from app.observability import record_http_request
from app.schemas import UserRead
from app.seed import ensure_root_user, seed_demo_data

settings = get_settings()
logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info(
        "application_startup database_url=%s environment=%s",
        settings.database_url,
        settings.environment,
    )
    if settings.environment in {"development", "test"} and settings.auto_create_schema:
        Base.metadata.create_all(bind=engine)
    if settings.seed_demo_data and settings.environment in {"development", "test"}:
        with SessionLocal() as db:
            seed_demo_data(db)
    with SessionLocal() as db:
        ensure_root_user(db)
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.2.0-alpha.1",
    description=(
        "R6-MAPBP v1.2 alpha backend. Liquipedia API is optional; R6TV data is "
        "imported from analyst-supplied ZIP exports without outbound scraping."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    if request.url.path == "/api/v1/imports/r6tv/zip-batch":
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                request_bytes = int(content_length)
            except ValueError:
                request_bytes = 0
            if request_bytes > 110 * 1024 * 1024:
                return JSONResponse(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    content={"detail": {"code": "request_body_exceeds_110mb"}},
                )
    request_id = request.headers.get("X-Request-ID", str(uuid4()))
    request.state.request_id = request_id
    started = perf_counter()
    response = await call_next(request)
    record_http_request(
        status_code=response.status_code,
        duration_seconds=perf_counter() - started,
    )
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error(
        "database_unavailable request_id=%s path=%s",
        getattr(request.state, "request_id", None),
        request.url.path,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"error": {"code": "database_unavailable", "message": "数据库写入或读取失败"}},
    )


@app.get("/", tags=["元信息"])
def root() -> dict:
    return {
        "name": settings.app_name,
        "version": "1.2.0-alpha.1",
        "environment": settings.environment,
        "docs": "/docs",
        "liquipedia_mode": settings.liquipedia_mode,
        "liquipedia_api_url_configured": settings.liquipedia_configured,
        "r6tv_mode": settings.r6tv_mode,
        "r6tv_api_url_configured": settings.r6tv_api_configured,
    }


@app.get("/api/v1/capabilities", tags=["元信息"])
def capabilities() -> dict:
    return {
        "roles": ["admin", "analyst", "guest"],
        "manual_import": True,
        "liquipedia_api": False,
        "liquipedia_api_configured": settings.liquipedia_configured,
        "liquipedia_api_placeholder_available": True,
        "liquipedia_mode": settings.liquipedia_mode,
        "r6tv_api": False,
        "r6tv_api_configured": settings.r6tv_api_configured,
        "r6tv_mode": settings.r6tv_mode,
        "r6tv_import": ["manual_csv_zip_batch"],
        "r6tv_outbound_scraping": False,
        "prediction_stages": ["pre_match", "post_ban", "post_lineup"],
        "model_families": ["map_probability", "veto", "tactic"],
        "offline_only": True,
    }


@app.get("/api/v1/me", response_model=UserRead, tags=["身份"])
def api_me(current_user: CurrentUser) -> User:
    return current_user


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(ingest.router)
app.include_router(catalog.router)
app.include_router(imports.router)
app.include_router(tactics.router)
app.include_router(predictions.router)
app.include_router(rules.router)
app.include_router(reviews.router)
app.include_router(users.router)
app.include_router(feedback.router)
app.include_router(models.router)
app.include_router(audit.router)


@app.get("/api/v1/_debug/user-count", include_in_schema=False)
def debug_user_count() -> dict:
    if settings.environment not in {"development", "test"}:
        return {"disabled": True}
    with SessionLocal() as db:
        count = len(db.scalars(select(User)).all())
    return {"users": count}
