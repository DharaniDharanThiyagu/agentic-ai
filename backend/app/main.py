import sys
from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator
from psycopg_pool import PoolTimeout

# Console-script and reload workers can start with the virtual-environment Scripts
# directory instead of the backend directory on sys.path.
BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.api.v1 import auth, chat, departments, documents, feedback, health, hitl, usage, users, ws_chat
from app.core.config import get_settings
from app.core.middleware import RequestIdMiddleware, SecurityHeadersMiddleware
from app.db.checkpointer import close_checkpointer, init_checkpointer

settings = get_settings()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        app.state.checkpointer = await init_checkpointer()
    except PoolTimeout as exc:
        await close_checkpointer()
        app.state.checkpointer = None
        logger.warning(
            "PostgreSQL checkpointer unavailable; continuing without checkpoints: %s",
            exc,
        )
    try:
        yield
    finally:
        await close_checkpointer()


def create_app() -> FastAPI:
    allowed_origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://agentic-ai.onrender.com",
        "https://agentic-ai-2h4s.onrender.com",
    ]
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # Allow the Vite dev server through localhost and 127.0.0.1.
    # Browsers treat those as distinct origins.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(request: Request, exc: Exception):
        logger.exception("Unhandled application error", exc_info=exc)
        origin = request.headers.get("origin")
        headers = {}
        if origin in allowed_origins:
            headers = {
                "Access-Control-Allow-Origin": origin,
                "Access-Control-Allow-Credentials": "true",
            }
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
            headers=headers,
        )

    app.include_router(health.router, prefix=settings.api_v1_prefix)
    app.include_router(auth.router, prefix=settings.api_v1_prefix)
    app.include_router(users.router, prefix=settings.api_v1_prefix)
    app.include_router(departments.router, prefix=settings.api_v1_prefix)
    app.include_router(chat.router, prefix=settings.api_v1_prefix)
    app.include_router(documents.router, prefix=settings.api_v1_prefix)
    app.include_router(feedback.router, prefix=settings.api_v1_prefix)
    app.include_router(usage.router, prefix=settings.api_v1_prefix)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.include_router(ws_chat.router, prefix=settings.api_v1_prefix)
    app.include_router(hitl.router, prefix=settings.api_v1_prefix)
    Instrumentator().instrument(app).expose(app, endpoint="/metrics")
    return app


app = create_app()