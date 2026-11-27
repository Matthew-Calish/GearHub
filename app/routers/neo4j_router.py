"""Endpointy API dla zapytań grafowych Neo4j."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.db import AppContainer, get_container

router = APIRouter(prefix="/api/graph", tags=["Neo4j (Rekomendacje i Trasy)"])


@router.get("/products/{produkt_id}/also-rented")
def also_rented(
    produkt_id: int,
    klient_id: int | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=50),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.neo4j.recommend_also_rented(
        produkt_id=produkt_id, klient_id=klient_id, limit=limit
    )


@router.get("/products/{produkt_id}/also-bought")
def also_bought(
    produkt_id: int,
    klient_id: int | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=50),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.neo4j.recommend_also_bought(
        produkt_id=produkt_id, klient_id=klient_id, limit=limit
    )


@router.get("/cart/accessories")
def cart_accessories(
    produkt_id: list[int] = Query(..., description="Lista ID produktów w koszyku"),
    limit: int = Query(default=10, ge=1, le=50),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.neo4j.recommend_cart_accessories(koszyk_ids=produkt_id, limit=limit)


@router.get("/clients/{klient_id}/similar")
def similar_clients(
    klient_id: int,
    limit: int = Query(default=5, ge=1, le=20),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.neo4j.find_similar_clients(klient_id=klient_id, limit=limit)


@router.get("/clients/{klient_id}/recommendations")
def client_recommendations(
    klient_id: int,
    limit: int = Query(default=6, ge=1, le=30),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.neo4j.recommend_for_client_profile(klient_id=klient_id, limit=limit)


@router.get("/cities/nearest")
def nearest_cities(
    klient_id: int | None = Query(default=None),
    start_miasto_id: int | None = Query(default=None),
    dostepne_miasto_id: list[int] | None = Query(default=None),
    limit: int = Query(default=8, ge=1, le=20),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    if klient_id is None and start_miasto_id is None:
        raise HTTPException(
            status_code=400, detail="Podaj parametr klient_id lub start_miasto_id."
        )
    return container.neo4j.find_nearest_cities(
        klient_id=klient_id,
        start_miasto_id=start_miasto_id,
        dostepne_miasta_ids=dostepne_miasto_id,
        limit=limit,
    )


@router.get("/analytics/regional-categories")
def regional_categories(
    limit: int = Query(default=20, ge=1, le=100),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.neo4j.get_regional_category_stats(limit=limit)


@router.get("/analytics/pagerank")
def product_pagerank(
    limit: int = Query(default=10, ge=1, le=50),
    container: AppContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.neo4j.get_product_pagerank(limit=limit)
