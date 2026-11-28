"""Serwis łączący dane z PostgreSQL, MongoDB i Neo4j dla 3 funkcji przekrojowych."""

from __future__ import annotations

from typing import Any

from app.services.mongo_service import MongoService
from app.services.neo4j_service import Neo4jService
from app.services.sql_service import SqlService


class IntegrationService:
    """Realizuje funkcje przekrojowe korzystające jednocześnie z wielu baz danych."""

    def __init__(
        self,
        sql_service: SqlService,
        mongo_service: MongoService,
        neo4j_service: Neo4jService,
    ) -> None:
        self.sql = sql_service
        self.mongo = mongo_service
        self.neo4j = neo4j_service

    def get_product_card(
        self,
        produkt_id: int,
        data_od: str | None = None,
        data_do: str | None = None,
        klient_id: int | None = None,
    ) -> dict[str, Any] | None:
        mongo_data = self.mongo.get_product_catalog_and_reviews(produkt_id)
        sql_data = self.sql.get_product_pricing_and_availability(produkt_id, data_od, data_do)
        if mongo_data is None and sql_data is None:
            return None

        if klient_id is not None and mongo_data is not None:
            try:
                self.mongo.log_activity_event(
                    klient_id=klient_id,
                    typ="wyswietlenie",
                    produkt_id=produkt_id,
                    kategoria_kod=mongo_data["katalog"].get("kategoria_kod"),
                )
            except Exception:
                pass

        pasujace_akcesoria = self.neo4j.recommend_cart_accessories([produkt_id], limit=6)
        kupili_tez = self.neo4j.recommend_also_bought(produkt_id, klient_id=klient_id, limit=5)
        wypozyczyli_tez = self.neo4j.recommend_also_rented(produkt_id, klient_id=klient_id, limit=5)

        return {
            "produkt_id": produkt_id,
            "katalog_mongodb": mongo_data,
            "cennik_i_dostepnosc_sql": sql_data,
            "rekomendacje_neo4j": {
                "pasujace_akcesoria": pasujace_akcesoria,
                "kupili_tez": kupili_tez,
                "wypozyczyli_tez": wypozyczyli_tez,
            },
        }

    def find_nearest_available_equipment(
        self,
        produkt_id: int,
        data_od: str,
        data_do: str,
        klient_id: int | None = None,
        start_miasto_id: int | None = None,
    ) -> dict[str, Any]:
        available_by_city = self.sql.get_available_cities_for_product(produkt_id, data_od, data_do)
        if not available_by_city:
            return {
                "produkt_id": produkt_id,
                "data_od": data_od,
                "data_do": data_do,
                "najblizsza_wypozyczalnia": None,
                "dostepne_wypozyczalnie": [],
            }

        routes = self.neo4j.find_nearest_cities(
            klient_id=klient_id,
            start_miasto_id=start_miasto_id,
            dostepne_miasta_ids=list(available_by_city.keys()),
            limit=8,
        )
        enriched = [
            {
                **route,
                "wolne_egzemplarze": available_by_city.get(route["miasto_id"], 0),
            }
            for route in routes
        ]
        return {
            "produkt_id": produkt_id,
            "data_od": data_od,
            "data_do": data_do,
            "najblizsza_wypozyczalnia": enriched[0] if enriched else None,
            "dostepne_wypozyczalnie": enriched,
        }

    def get_client_profile(self, klient_id: int) -> dict[str, Any] | None:
        sql_history = self.sql.get_client_history(klient_id)
        if sql_history is None:
            return None

        recent_views = self.mongo.get_client_recent_views(klient_id, limit=10)
        rekomendacje = self.neo4j.recommend_for_client_profile(klient_id, limit=6)
        podobni_klienci = self.neo4j.find_similar_clients(klient_id, limit=5)

        return {
            "klient_id": klient_id,
            "dane_i_historia_sql": sql_history,
            "ostatnio_ogladane_mongodb": recent_views,
            "rekomendacje_neo4j": rekomendacje,
            "podobni_klienci_neo4j": podobni_klienci,
        }
