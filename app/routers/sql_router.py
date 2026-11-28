"""Router PostgreSQL: transakcje, widoki, raporty analityczne i plany EXPLAIN."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg.errors import (
    CheckViolation,
    ExclusionViolation,
    ForeignKeyViolation,
    InvalidParameterValue,
    RaiseException,
)
from pydantic import BaseModel, Field

from app.db import AppContainer, get_container

router = APIRouter(prefix="/api/sql", tags=["PostgreSQL"])


class CreateRentalRequest(BaseModel):
    klient_id: int = Field(..., ge=1)
    egzemplarz_id: int = Field(..., ge=1)
    data_od: date
    data_do: date
    metoda: str = Field(default="karta")


class CreateOrderRequest(BaseModel):
    klient_id: int = Field(..., ge=1)
    egzemplarz_ids: list[int] = Field(..., min_length=1)
    metoda: str = Field(default="karta")


@router.get("/status")
def sql_status(container: AppContainer = Depends(get_container)) -> dict[str, Any]:
    return {
        "postgres_ok": container.sql.ping(),
        "outbox": container.sql.get_outbox_stats(),
    }


@router.get("/units")
def list_units(
    miasto_id: int | None = Query(default=None),
    produkt_id: int | None = Query(default=None),
    stan: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.sql.list_units_view(
        miasto_id=miasto_id, produkt_id=produkt_id, stan=stan, limit=limit
    )


@router.get("/clients")
def list_clients(
    miasto_id: int | None = Query(default=None, ge=1),
    szukaj: str | None = Query(default=None, description="Fragment imienia, nazwiska lub adresu e-mail"),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.sql.list_clients(
        miasto_id=miasto_id, szukaj=szukaj, limit=limit, offset=offset
    )


@router.post("/rentals", status_code=201)
def create_rental(
    body: CreateRentalRequest,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    if body.data_do <= body.data_od:
        raise HTTPException(
            status_code=400, detail="data_do musi być późniejsza niż data_od."
        )
    try:
        return container.sql.create_rental(
            klient_id=body.klient_id,
            egzemplarz_id=body.egzemplarz_id,
            data_od=body.data_od.isoformat(),
            data_do=body.data_do.isoformat(),
            metoda=body.metoda,
        )
    except ExclusionViolation as exc:
        raise HTTPException(
            status_code=409,
            detail="Kolizja terminów: ten egzemplarz jest już zarezerwowany w wybranym okresie.",
        ) from exc
    except RaiseException as exc:
        raise HTTPException(status_code=409, detail=str(exc).splitlines()[0]) from exc
    except (CheckViolation, ForeignKeyViolation, InvalidParameterValue) as exc:
        raise HTTPException(status_code=400, detail=str(exc).splitlines()[0]) from exc


@router.post("/orders", status_code=201)
def place_order(
    body: CreateOrderRequest,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    try:
        return container.sql.place_order(
            klient_id=body.klient_id,
            egzemplarz_ids=body.egzemplarz_ids,
            metoda=body.metoda,
        )
    except RaiseException as exc:
        raise HTTPException(status_code=409, detail=str(exc).splitlines()[0]) from exc
    except (CheckViolation, ForeignKeyViolation, InvalidParameterValue) as exc:
        raise HTTPException(status_code=400, detail=str(exc).splitlines()[0]) from exc


@router.get("/reports/monthly-revenue")
def monthly_revenue(
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.sql.report_monthly_revenue()


@router.get("/reports/top-rented")
def top_rented_products(
    limit: int = Query(default=10, ge=1, le=50),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.sql.report_most_rented_products(limit=limit)


@router.get("/reports/utilization")
def unit_utilization(
    rok: int = Query(default=2026, ge=2020, le=2035),
    miesiac: int = Query(default=7, ge=1, le=12),
    limit: int = Query(default=30, ge=1, le=200),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.sql.report_unit_utilization(rok=rok, miesiac=miesiac, limit=limit)


@router.get("/reports/overdue-returns")
def overdue_returns(
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.sql.report_overdue_returns()


@router.get("/explain")
def explain_queries(
    klient_id: int = Query(default=1, ge=1),
    container: AppContainer = Depends(get_container),
) -> dict[str, list[str]]:
    return container.sql.explain_index_queries(klient_id=klient_id)
