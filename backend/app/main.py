import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

# Console-script and reload workers can start with the virtual-environment Scripts
# directory instead of the backend directory on sys.path.
BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.api.v1 import chat, documents, feedback, health, hitl, ws_chat
from app.core.config import get_settings
from app.core.middleware import RequestIdMiddleware, SecurityHeadersMiddleware
from app.db.checkpointer import close_checkpointer, init_checkpointer

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.checkpointer = await init_checkpointer()
    try:
        yield
    finally:
        await close_checkpointer()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # Allow React dev server (Vite default port 5173)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router, prefix=settings.api_v1_prefix)
    app.include_router(chat.router, prefix=settings.api_v1_prefix)
    app.include_router(documents.router, prefix=settings.api_v1_prefix)
    app.include_router(feedback.router, prefix=settings.api_v1_prefix)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.include_router(ws_chat.router, prefix=settings.api_v1_prefix)
    app.include_router(hitl.router, prefix=settings.api_v1_prefix)
    Instrumentator().instrument(app).expose(app, endpoint="/metrics")
    return app


app = create_app()