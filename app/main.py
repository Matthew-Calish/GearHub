"""Główny punkt wejścia aplikacji FastAPI dla platformy GearHub."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

from app.config import Settings, get_settings
from app.db import build_container
from app.routers import integration_router, mongo_router, neo4j_router, sql_router
from data.common_data import MIASTA

logger = logging.getLogger(__name__)




def create_app(
    enable_worker: bool = True, settings: Settings | None = None
) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        container = build_container(cfg)
        app_instance.state.container = container

        try:
            container.sql.ensure_cities_seeded(MIASTA)
        except Exception as exc:
            logger.warning("Nie udało się zasilić słownika miast w SQL przy starcie: %s", exc)

        stop_event = asyncio.Event()
        worker_task: asyncio.Task[None] | None = None
        if enable_worker:
            worker_task = asyncio.create_task(
                container.outbox_worker.run_forever(
                    stop_event, interval_seconds=cfg.outbox_poll_interval_seconds
                )
            )

        try:
            yield
        finally:
            stop_event.set()
            if worker_task is not None:
                await worker_task
            container.close()

    app_instance = FastAPI(
        title="GearHub API",
        description="Platforma wypożyczalni i sprzedaży sprzętu sportowego (PostgreSQL + MongoDB + Neo4j)",
        version="0.1.0",
        lifespan=lifespan,
    )

    app_instance.include_router(integration_router.router)
    app_instance.include_router(neo4j_router.router)
    app_instance.include_router(sql_router.router)
    app_instance.include_router(mongo_router.router)

    @app_instance.get("/health", tags=["System"])
    def health() -> dict[str, Any]:
        container = app_instance.state.container
        checks: dict[str, str] = {}
        for name, fn in (
            ("postgres", container.sql.ping),
            ("mongo", container.mongo.ping),
            ("neo4j", container.neo4j.ping),
        ):
            try:
                fn()
                checks[name] = "up"
            except Exception as exc:
                checks[name] = f"down ({exc.__class__.__name__})"
        overall = "ok" if all(v == "up" for v in checks.values()) else "degraded"
        return {"status": overall, "databases": checks}

    return app_instance


app = create_app()
