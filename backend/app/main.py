"""FastAPI application entrypoint for Business Decision Intelligence (BDI)."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.analytics.db import close_pool
from backend.app.api.routes import router


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    close_pool()


app = FastAPI(
    title="Business Decision Intelligence (BDI) API",
    version="1.0.0",
    description="Evidence-grounded, cross-department root-cause investigation API backed by PostgreSQL 16.",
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
