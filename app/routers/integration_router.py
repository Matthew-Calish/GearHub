"""Endpointy przekrojowe (SQL + MongoDB + Neo4j) oraz sterowanie synchronizacją Outbox."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.db import AppContainer, get_container

router = APIRouter(prefix="/api", tags=["Integracja i Outbox"])


class DemoRentalRequest(BaseModel):
    klient_id: int = Field(..., ge=1)
    produkt_id: int = Field(..., ge=1)
    data: date = Field(default_factory=date.today)
    liczba_dni: int = Field(default=3, ge=1, le=60)
    rezerwacja_id: int | None = Field(default=None, ge=1)


class DemoReviewRequest(BaseModel):
    klient_id: int = Field(..., ge=1)
    produkt_id: int = Field(..., ge=1)
    ocena: int = Field(..., ge=1, le=5)
    tresc: str = Field(..., min_length=3, max_length=500)
    data: date | None = None


@router.get("/products/{produkt_id}/card")
def product_card(
    produkt_id: int,
    data_od: date | None = Query(default=None, description="Format YYYY-MM-DD"),
    data_do: date | None = Query(default=None, description="Format YYYY-MM-DD"),
    klient_id: int | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    if data_od and data_do and data_od > data_do:
        raise HTTPException(
            status_code=400, detail="data_od nie może być późniejsza niż data_do."
        )
    card = container.integration.get_product_card(
        produkt_id=produkt_id,
        data_od=data_od.isoformat() if data_od else None,
        data_do=data_do.isoformat() if data_do else None,
        klient_id=klient_id,
    )
    if card is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono produktu.")
    return card


@router.get("/products/{produkt_id}/nearest")
def nearest_available_equipment(
    produkt_id: int,
    data_od: date = Query(..., description="Data początkowa YYYY-MM-DD"),
    data_do: date = Query(..., description="Data końcowa YYYY-MM-DD"),
    klient_id: int | None = Query(default=None),
    start_miasto_id: int | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    if data_od > data_do:
        raise HTTPException(
            status_code=400, detail="data_od nie może być późniejsza niż data_do."
        )
    if klient_id is None and start_miasto_id is None:
        raise HTTPException(
            status_code=400, detail="Podaj parametr klient_id lub start_miasto_id."
        )
    return container.integration.find_nearest_available_equipment(
        produkt_id=produkt_id,
        data_od=data_od.isoformat(),
        data_do=data_do.isoformat(),
        klient_id=klient_id,
        start_miasto_id=start_miasto_id,
    )


@router.get("/clients/{klient_id}/profile")
def client_profile(
    klient_id: int,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    profile = container.integration.get_client_profile(klient_id=klient_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono klienta.")
    return profile


@router.get("/sync/status")
def sync_status(container: AppContainer = Depends(get_container)) -> dict[str, Any]:
    return {
        "outbox_sql": container.sql.get_outbox_stats(),
        "unsynced_reviews_mongo": container.mongo.get_unsynced_reviews_count(),
    }


@router.post("/sync/trigger")
def trigger_sync(container: AppContainer = Depends(get_container)) -> dict[str, Any]:
    return container.outbox_worker.sync_once()


@router.post("/sync/demo/rental", status_code=201)
def demo_enqueue_rental(
    body: DemoRentalRequest,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    rid = body.rezerwacja_id or (int(datetime.now(timezone.utc).timestamp() * 1000) % 1_000_000 + 100_000)
    event_id = container.sql.enqueue_outbox_event(
        event_type="REZERWACJA_UTWORZONA",
        aggregate_id=str(rid),
        payload={
            "rezerwacja_id": rid,
            "klient_id": body.klient_id,
            "produkt_id": body.produkt_id,
            "data": body.data.isoformat(),
            "liczba_dni": body.liczba_dni,
        },
    )
    return {
        "event_id": event_id,
        "rezerwacja_id": rid,
        "status": "queued_in_sql_outbox",
    }


@router.post("/sync/demo/review", status_code=201)
def demo_create_review(
    body: DemoReviewRequest,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    doc = container.mongo.add_review(
        klient_id=body.klient_id,
        produkt_id=body.produkt_id,
        ocena=body.ocena,
        tresc=body.tresc,
        data=body.data.isoformat() if body.data else None,
    )
    return {
        "opinia": doc,
        "status": "saved_with_synced_neo4j_false",
    }
