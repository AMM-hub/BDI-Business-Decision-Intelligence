"""FastAPI application entrypoint for Business Decision Intelligence (BDI)."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.analytics.db import close_pool, get_conn
from backend.app.api.routes import router
from backend.app.governance import ensure_default_governance_seeds


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        with get_conn() as conn:
            ensure_default_governance_seeds(conn)
            conn.commit()
    except Exception:
        # Leave startup non-fatal during unit tests or offline imports.
        pass
    yield
    close_pool()


app = FastAPI(
    title="Business Decision Intelligence (BDI) API",
    version="3.3.0",
    description="Evidence-grounded, 10-department root-cause investigation and executive governance API backed by PostgreSQL 16.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3003",
        "http://127.0.0.1:3003",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
