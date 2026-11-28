"""Serwis MongoDB: katalog produktów, opinie, logi zdarzeń, wyszukiwarka i agregacje."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from pymongo import ASCENDING, MongoClient

from app.config import Settings, get_settings
from app.services.sql_service import get_fallback_dataset
from mongo.aggregations import (
    build_catalog_facets_pipeline,
    build_category_funnel_pipeline,
    build_product_ratings_pipeline,
    build_top_weekly_phrases_pipeline,
)


class MongoService:
    """Warstwa dostępu do MongoDB z obsługą zdarzeń Outbox i trybem fallback."""

    def __init__(self, uri: str, db_name: str, use_mock_fallback: bool = True) -> None:
        self.client: MongoClient[dict[str, Any]] = MongoClient(uri, serverSelectionTimeoutMS=3000)
        self.db = self.client[db_name]
        self.use_mock_fallback = use_mock_fallback

    def close(self) -> None:
        self.client.close()

    def ping(self) -> bool:
        res = self.client.admin.command("ping")
        return bool(res.get("ok"))

    def get_collection_stats(self) -> dict[str, int]:
        return {
            "produkty": int(self.db.produkty.count_documents({})),
            "opinie": int(self.db.opinie.count_documents({})),
            "zdarzenia": int(self.db.zdarzenia.count_documents({})),
        }

    def upsert_outbox_event_log(self, outbox_event_id: int, event_doc: dict[str, Any]) -> None:
        ts = event_doc.get("timestamp")
        if isinstance(ts, str):
            ts = datetime.fromisoformat(ts)
        if isinstance(ts, datetime) and ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        doc = {
            **event_doc,
            "timestamp": ts or datetime.now(timezone.utc),
            "outbox_event_id": outbox_event_id,
        }
        self.db.zdarzenia.update_one(
            {"outbox_event_id": outbox_event_id},
            {"$setOnInsert": doc},
            upsert=True,
        )

    def log_activity_event(
        self,
        klient_id: int,
        typ: str,
        produkt_id: int | None = None,
        kategoria_kod: str | None = None,
        fraza: str | None = None,
    ) -> None:
        doc: dict[str, Any] = {
            "klient_id": klient_id,
            "typ": typ,
            "timestamp": datetime.now(timezone.utc),
        }
        if produkt_id is not None:
            doc["produkt_id"] = produkt_id
        if kategoria_kod is not None:
            doc["kategoria_kod"] = kategoria_kod
        if fraza is not None:
            doc["fraza"] = fraza
        self.db.zdarzenia.insert_one(doc)

    def add_review(
        self,
        klient_id: int,
        produkt_id: int,
        ocena: int,
        tresc: str,
        data: str | None = None,
    ) -> dict[str, Any]:
        doc = {
            "opinia_id": f"op_{uuid4().hex[:10]}",
            "klient_id": klient_id,
            "produkt_id": produkt_id,
            "ocena": ocena,
            "tresc": tresc,
            "data": data or datetime.now(timezone.utc).date().isoformat(),
            "synced_neo4j": False,
        }
        self.db.opinie.insert_one(dict(doc))
        return doc

    def fetch_unsynced_reviews(self, limit: int = 100) -> list[dict[str, Any]]:
        cursor = self.db.opinie.find({"synced_neo4j": False}, {"_id": 0}).limit(limit)
        return list(cursor)

    def mark_reviews_synced_neo4j(self, opinia_ids: list[str]) -> None:
        if not opinia_ids:
            return
        self.db.opinie.update_many(
            {"opinia_id": {"$in": opinia_ids}},
            {"$set": {"synced_neo4j": True}},
        )

    def get_unsynced_reviews_count(self) -> int:
        return int(self.db.opinie.count_documents({"synced_neo4j": False}))

    def create_catalog_product(self, doc: dict[str, Any]) -> dict[str, Any]:
        payload = dict(doc)
        payload.pop("_id", None)
        self.db.produkty.insert_one(payload)
        payload.pop("_id", None)
        return payload

    def delete_catalog_product(self, sql_id: int) -> bool:
        res = self.db.produkty.delete_one({"sql_id": sql_id})
        return res.deleted_count > 0

    def get_product_catalog_and_reviews(
        self, produkt_id: int, reviews_limit: int = 10
    ) -> dict[str, Any] | None:
        prod_doc = self.db.produkty.find_one({"sql_id": produkt_id}, {"_id": 0})
        zrodlo_katalog = "mongodb"

        if prod_doc is None:
            if not self.use_mock_fallback:
                return None
            ds = get_fallback_dataset()
            fallback_prod = next((p for p in ds["produkty"] if p["produkt_id"] == produkt_id), None)
            if fallback_prod is None:
                return None
            zrodlo_katalog = "fallback_dataset"
            prod_doc = {
                "sql_id": fallback_prod["produkt_id"],
                "nazwa": fallback_prod["nazwa"],
                "kategoria_kod": fallback_prod["kategoria_kod"],
                "czy_akcesorium": fallback_prod["czy_akcesorium"],
                "opis": fallback_prod["opis"],
                "parametry": fallback_prod["parametry"],
                "warianty": fallback_prod["warianty"],
                "zdjecia": fallback_prod["zdjecia"],
            }

        live_reviews = list(
            self.db.opinie.find({"produkt_id": produkt_id}, {"_id": 0})
            .sort("data", -1)
            .limit(reviews_limit)
        )
        zrodlo_opinie = "mongodb"
        opinie = live_reviews

        if opinie:
            agg = list(
                self.db.opinie.aggregate(
                    [
                        {"$match": {"produkt_id": produkt_id}},
                        {
                            "$group": {
                                "_id": "$produkt_id",
                                "liczba_opinii": {"$sum": 1},
                                "srednia_ocena": {"$avg": "$ocena"},
                            }
                        },
                    ]
                )
            )
            liczba_opinii = int(agg[0]["liczba_opinii"]) if agg else len(opinie)
            avg_rating = round(float(agg[0]["srednia_ocena"]), 2) if agg else 0.0
        elif self.use_mock_fallback:
            ds = get_fallback_dataset()
            all_fallback_reviews = sorted(
                (o for o in ds["opinie"] if o["produkt_id"] == produkt_id),
                key=lambda x: x["data"],
                reverse=True,
            )
            opinie = all_fallback_reviews[:reviews_limit]
            zrodlo_opinie = "fallback_dataset"
            liczba_opinii = len(all_fallback_reviews)
            avg_rating = (
                round(sum(o["ocena"] for o in all_fallback_reviews) / liczba_opinii, 2)
                if liczba_opinii
                else 0.0
            )
        else:
            liczba_opinii = 0
            avg_rating = 0.0

        return {
            "katalog": prod_doc,
            "opinie": opinie,
            "liczba_opinii": liczba_opinii,
            "srednia_ocena": avg_rating,
            "zrodlo_katalog": zrodlo_katalog,
            "zrodlo_opinie": zrodlo_opinie,
        }

    def search_products(
        self,
        *,
        q: str | None = None,
        kategoria_kod: str | None = None,
        czy_akcesorium: bool | None = None,
        rama: str | None = None,
        rozmiar_kol: str | None = None,
        hamulce: str | None = None,
        przerzutki: str | None = None,
        dlugosc_cm: int | None = None,
        min_dlugosc_cm: int | None = None,
        max_dlugosc_cm: int | None = None,
        twardosc: str | None = None,
        wiazania: str | None = None,
        liczba_osob: int | None = None,
        min_wodoodpornosc_mm: int | None = None,
        konstrukcja: str | None = None,
        liczba_miejsc: int | None = None,
        material: str | None = None,
        min_ladownosc_kg: int | None = None,
        max_waga_kg: float | None = None,
        kolor: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        query: dict[str, Any] = {}
        use_text_search = bool(q and q.strip())
        if use_text_search:
            query["$text"] = {"$search": q.strip()}  # type: ignore[union-attr]
        if kategoria_kod:
            query["kategoria_kod"] = kategoria_kod.strip()
        if czy_akcesorium is not None:
            query["czy_akcesorium"] = czy_akcesorium
        if rama:
            query["parametry.rama"] = {"$regex": f"^{re.escape(rama.strip())}$", "$options": "i"}
        if rozmiar_kol:
            query["parametry.rozmiar_kol"] = rozmiar_kol.strip()

        partial_text_params = {
            "hamulce": hamulce,
            "przerzutki": przerzutki,
            "twardosc": twardosc,
            "wiazania": wiazania,
            "konstrukcja": konstrukcja,
            "material": material,
        }
        for field, val in partial_text_params.items():
            if val and val.strip():
                query[f"parametry.{field}"] = {"$regex": re.escape(val.strip()), "$options": "i"}

        if dlugosc_cm is not None:
            query["parametry.dlugosc_cm"] = dlugosc_cm
        elif min_dlugosc_cm is not None or max_dlugosc_cm is not None:
            dl_range: dict[str, int] = {}
            if min_dlugosc_cm is not None:
                dl_range["$gte"] = min_dlugosc_cm
            if max_dlugosc_cm is not None:
                dl_range["$lte"] = max_dlugosc_cm
            query["parametry.dlugosc_cm"] = dl_range

        if liczba_osob is not None:
            query["parametry.liczba_osob"] = liczba_osob
        if min_wodoodpornosc_mm is not None:
            query["parametry.wodoodpornosc_mm"] = {"$gte": min_wodoodpornosc_mm}
        if liczba_miejsc is not None:
            query["parametry.liczba_miejsc"] = liczba_miejsc
        if min_ladownosc_kg is not None:
            query["parametry.ladownosc_kg"] = {"$gte": min_ladownosc_kg}
        if max_waga_kg is not None:
            query["parametry.waga_kg"] = {"$lte": max_waga_kg}
        if kolor and kolor.strip():
            query["warianty.kolor"] = {"$regex": f"^{re.escape(kolor.strip())}$", "$options": "i"}

        projection: dict[str, Any] = {"_id": 0}
        if use_text_search:
            projection["score"] = {"$meta": "textScore"}
            cursor = self.db.produkty.find(query, projection).sort(
                [("score", {"$meta": "textScore"}), ("sql_id", ASCENDING)]
            )
        else:
            cursor = self.db.produkty.find(query, projection).sort("sql_id", ASCENDING)
        return list(cursor.limit(limit))

    def get_product_ratings_ranking(
        self,
        kategoria_kod: str | None = None,
        min_reviews: int = 1,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        pipeline = build_product_ratings_pipeline(
            kategoria_kod=kategoria_kod,
            min_reviews=min_reviews,
            limit=limit,
        )
        return list(self.db.opinie.aggregate(pipeline))

    def get_category_conversion_funnel(self) -> list[dict[str, Any]]:
        pipeline = build_category_funnel_pipeline()
        return list(self.db.zdarzenia.aggregate(pipeline))

    def get_top_weekly_search_phrases(
        self,
        days: int = 7,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        since_utc = datetime.now(timezone.utc) - timedelta(days=days)
        pipeline = build_top_weekly_phrases_pipeline(since_utc=since_utc, limit=limit)
        rows = list(self.db.zdarzenia.aggregate(pipeline))
        for row in rows:
            ts = row.get("ostatnie_wyszukiwanie")
            if isinstance(ts, datetime):
                row["ostatnie_wyszukiwanie"] = ts.isoformat()
        return rows

    def get_catalog_facets(self, kategoria_kod: str | None = None) -> dict[str, Any]:
        pipeline = build_catalog_facets_pipeline(kategoria_kod=kategoria_kod)
        rows = list(self.db.produkty.aggregate(pipeline))
        if not rows:
            return {
                "warianty_wg_koloru": [],
                "warianty_wg_rozmiaru": [],
                "rozklad_ocen_bucket": [],
                "podsumowanie_kategorii": [],
            }
        return rows[0]

    def get_client_recent_views(self, klient_id: int, limit: int = 10) -> dict[str, Any]:
        live_events = list(
            self.db.zdarzenia.find(
                {"klient_id": klient_id, "typ": {"$in": ["wyswietlenie", "dodanie_do_koszyka"]}},
                {"_id": 0},
            )
            .sort("timestamp", -1)
            .limit(limit)
        )
        zrodlo = "mongodb"
        events = live_events

        ds = get_fallback_dataset()
        if not events and self.use_mock_fallback:
            events = sorted(
                (
                    e
                    for e in ds["zdarzenia"]
                    if e["klient_id"] == klient_id
                    and e["typ"] in ("wyswietlenie", "dodanie_do_koszyka")
                ),
                key=lambda x: x["timestamp"],
                reverse=True,
            )[:limit]
            zrodlo = "fallback_dataset"

        prod_names = {p["produkt_id"]: p["nazwa"] for p in ds["produkty"]}
        event_pids = sorted({int(ev["produkt_id"]) for ev in events if ev.get("produkt_id") is not None})
        if event_pids:
            for doc in self.db.produkty.find(
                {"sql_id": {"$in": event_pids}}, {"_id": 0, "sql_id": 1, "nazwa": 1}
            ):
                if "sql_id" in doc and "nazwa" in doc:
                    prod_names[int(doc["sql_id"])] = doc["nazwa"]

        wynik: list[dict[str, Any]] = []
        for ev in events:
            ts = ev.get("timestamp")
            ts_str = ts.isoformat() if isinstance(ts, datetime) else str(ts)
            pid = ev.get("produkt_id")
            wynik.append(
                {
                    "produkt_id": pid,
                    "nazwa": prod_names.get(pid, f"Produkt #{pid}") if pid is not None else None,
                    "kategoria_kod": ev.get("kategoria_kod"),
                    "typ": ev.get("typ"),
                    "timestamp": ts_str,
                }
            )
        return {"zdarzenia": wynik, "zrodlo": zrodlo}


def create_mongo_service(settings: Settings | None = None) -> MongoService:
    cfg = settings or get_settings()
    return MongoService(
        uri=cfg.effective_mongo_uri,
        db_name=cfg.mongo_db,
        use_mock_fallback=cfg.use_mock_fallback,
    )
