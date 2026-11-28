"""Serwis MongoDB: obsługa kolekcji produkty, opinie, zdarzenia oraz synchronizacja opinii."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pymongo import MongoClient

from app.config import Settings, get_settings
from app.services.sql_service import get_fallback_dataset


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

    def upsert_outbox_event_log(self, outbox_event_id: int, event_doc: dict[str, Any]) -> None:
        doc = {**event_doc, "outbox_event_id": outbox_event_id}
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

        if not opinie and self.use_mock_fallback:
            ds = get_fallback_dataset()
            opinie = sorted(
                (o for o in ds["opinie"] if o["produkt_id"] == produkt_id),
                key=lambda x: x["data"],
                reverse=True,
            )[:reviews_limit]
            zrodlo_opinie = "fallback_dataset"

        avg_rating = (
            round(sum(o["ocena"] for o in opinie) / len(opinie), 2) if opinie else 0.0
        )

        return {
            "katalog": prod_doc,
            "opinie": opinie,
            "liczba_opinii": len(opinie),
            "srednia_ocena": avg_rating,
            "zrodlo_katalog": zrodlo_katalog,
            "zrodlo_opinie": zrodlo_opinie,
        }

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
