"""Router MongoDB: wyszukiwarka katalogu, walidacja schematu oraz agregacje."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from pymongo.errors import DuplicateKeyError, WriteError

from app.db import AppContainer, get_container

router = APIRouter(prefix="/api/mongo", tags=["MongoDB"])


@router.get("/status")
def mongo_status(container: AppContainer = Depends(get_container)) -> dict[str, Any]:
    return {
        "mongo_ok": container.mongo.ping(),
        "unsynced_reviews": container.mongo.get_unsynced_reviews_count(),
        "collections": container.mongo.get_collection_stats(),
    }


@router.get("/products/search")
def search_catalog_products(
    q: str | None = Query(default=None, description="Fraza wyszukiwania pełnotekstowego ($text)"),
    kategoria_kod: str | None = Query(
        default=None, description="Kategoria (rowery, narty, namioty, kajaki, akcesoria)"
    ),
    czy_akcesorium: bool | None = Query(default=None),
    rama: str | None = Query(default=None, description="Rozmiar ramy roweru (S, M, L, XL)"),
    rozmiar_kol: str | None = Query(default=None, description="Rozmiar kół (27.5, 28, 29)"),
    hamulce: str | None = Query(default=None, description="Typ hamulców (np. tarczowe)"),
    przerzutki: str | None = Query(default=None, description="Napęd / przerzutki"),
    dlugosc_cm: int | None = Query(default=None, ge=1),
    min_dlugosc_cm: int | None = Query(default=None, ge=1),
    max_dlugosc_cm: int | None = Query(default=None, ge=1),
    twardosc: str | None = Query(default=None),
    wiazania: str | None = Query(default=None),
    liczba_osob: int | None = Query(default=None, ge=1),
    min_wodoodpornosc_mm: int | None = Query(default=None, ge=0),
    konstrukcja: str | None = Query(default=None),
    liczba_miejsc: int | None = Query(default=None, ge=1),
    material: str | None = Query(default=None),
    min_ladownosc_kg: int | None = Query(default=None, ge=1),
    max_waga_kg: float | None = Query(default=None, gt=0),
    kolor: str | None = Query(default=None, description="Kolor wariantu w tablicy warianty"),
    limit: int = Query(default=20, ge=1, le=100),
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    items = container.mongo.search_products(
        q=q,
        kategoria_kod=kategoria_kod,
        czy_akcesorium=czy_akcesorium,
        rama=rama,
        rozmiar_kol=rozmiar_kol,
        hamulce=hamulce,
        przerzutki=przerzutki,
        dlugosc_cm=dlugosc_cm,
        min_dlugosc_cm=min_dlugosc_cm,
        max_dlugosc_cm=max_dlugosc_cm,
        twardosc=twardosc,
        wiazania=wiazania,
        liczba_osob=liczba_osob,
        min_wodoodpornosc_mm=min_wodoodpornosc_mm,
        konstrukcja=konstrukcja,
        liczba_miejsc=liczba_miejsc,
        material=material,
        min_ladownosc_kg=min_ladownosc_kg,
        max_waga_kg=max_waga_kg,
        kolor=kolor,
        limit=limit,
    )
    return {"count": len(items), "items": items}


@router.get("/products/{sql_id}")
def get_mongo_product(
    sql_id: int,
    reviews_limit: int = Query(default=10, ge=1, le=50),
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    data = container.mongo.get_product_catalog_and_reviews(
        produkt_id=sql_id, reviews_limit=reviews_limit
    )
    if data is None:
        raise HTTPException(status_code=404, detail=f"Produkt {sql_id} nie istnieje w katalogu.")
    return data


@router.post("/products", status_code=status.HTTP_201_CREATED)
def create_mongo_product(
    payload: dict[str, Any] = Body(...),
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    """Dodaje dokument produktu, delegując walidację reguł do $jsonSchema w MongoDB."""
    try:
        created = container.mongo.create_catalog_product(payload)
        return {"status": "created", "produkt": created}
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=409,
            detail=f"Produkt o tym sql_id już istnieje w MongoDB: {exc}",
        ) from exc
    except WriteError as exc:
        if exc.code == 121:
            raise HTTPException(
                status_code=422,
                detail=f"Błąd walidacji $jsonSchema w MongoDB: {exc.details}",
            ) from exc
        raise HTTPException(status_code=400, detail=f"Błąd zapisu MongoDB: {exc}") from exc


@router.get("/analytics/ratings")
def analytics_product_ratings(
    kategoria_kod: str | None = Query(default=None),
    min_reviews: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.mongo.get_product_ratings_ranking(
        kategoria_kod=kategoria_kod,
        min_reviews=min_reviews,
        limit=limit,
    )


@router.get("/analytics/funnel")
def analytics_category_funnel(
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.mongo.get_category_conversion_funnel()


@router.get("/analytics/top-phrases")
def analytics_top_phrases(
    days: int = Query(default=7, ge=1, le=90),
    limit: int = Query(default=10, ge=1, le=50),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.mongo.get_top_weekly_search_phrases(days=days, limit=limit)


@router.get("/analytics/facets")
def analytics_catalog_facets(
    kategoria_kod: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.mongo.get_catalog_facets(kategoria_kod=kategoria_kod)
