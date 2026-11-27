"""Router PostgreSQL (miejsce na endpointy transakcyjne i raportowe SQL)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.db import AppContainer, get_container

router = APIRouter(prefix="/api/sql", tags=["PostgreSQL"])


@router.get("/status")
def sql_status(container: AppContainer = Depends(get_container)) -> dict[str, Any]:
    return {
        "postgres_ok": container.sql.ping(),
        "outbox": container.sql.get_outbox_stats(),
    }
