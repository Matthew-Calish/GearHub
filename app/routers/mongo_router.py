"""Router MongoDB (miejsce na endpointy wyszukiwarki katalogu i agregacji)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.db import AppContainer, get_container

router = APIRouter(prefix="/api/mongo", tags=["MongoDB"])


@router.get("/status")
def mongo_status(container: AppContainer = Depends(get_container)) -> dict[str, Any]:
    return {
        "mongo_ok": container.mongo.ping(),
        "unsynced_reviews": container.mongo.get_unsynced_reviews_count(),
    }
