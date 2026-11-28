"""Asynchroniczny worker synchronizujący zdarzenia z SQL Outbox oraz opinie z MongoDB do Neo4j."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from app.services.mongo_service import MongoService
from app.services.neo4j_service import Neo4jService
from app.services.sql_service import SqlService

logger = logging.getLogger(__name__)
OUTBOX_WORKER_LOCK_ID = 774411


class OutboxWorker:
    """Przetwarza kolejkę outbox_events (SQL -> Neo4j, MongoDB) oraz nowe opinie (MongoDB -> Neo4j)."""

    def __init__(
        self,
        sql_service: SqlService,
        mongo_service: MongoService,
        neo4j_service: Neo4jService,
    ) -> None:
        self.sql = sql_service
        self.mongo = mongo_service
        self.neo4j = neo4j_service

    def _dispatch_to_neo4j(self, event_type: str, payload: dict[str, Any]) -> None:
        if event_type == "KLIENT_ZAPISANY":
            self.neo4j.upsert_client(
                klient_id=int(payload["klient_id"]),
                imie=str(payload["imie"]),
                nazwisko=str(payload["nazwisko"]),
                miasto_id=int(payload["miasto_id"]) if payload.get("miasto_id") is not None else None,
            )
        elif event_type == "PRODUKT_ZAPISANY":
            self.neo4j.upsert_product(
                produkt_id=int(payload["produkt_id"]),
                nazwa=str(payload["nazwa"]),
                kategoria_kod=str(payload["kategoria_kod"]),
                czy_akcesorium=bool(payload.get("czy_akcesorium", False)),
            )
        elif event_type == "REZERWACJA_UTWORZONA":
            self.neo4j.upsert_rental(
                rezerwacja_id=int(payload["rezerwacja_id"]),
                klient_id=int(payload["klient_id"]),
                produkt_id=int(payload["produkt_id"]),
                data=str(payload["data"]),
                liczba_dni=int(payload["liczba_dni"]),
            )
        elif event_type == "ZAMOWIENIE_UTWORZONE":
            self.neo4j.upsert_purchase(
                zamowienie_id=int(payload["zamowienie_id"]),
                klient_id=int(payload["klient_id"]),
                produkt_id=int(payload["produkt_id"]),
                data=str(payload["data"]),
                ilosc=int(payload.get("ilosc", 1)),
            )

    def sync_once(self) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "neo4j_outbox_synced": 0,
            "mongo_outbox_synced": 0,
            "neo4j_reviews_synced": 0,
            "errors": [],
        }

        # 1. SQL Outbox -> Neo4j
        try:
            pending_neo4j = self.sql.fetch_pending_outbox_neo4j()
            succeeded_neo4j: list[int] = []
            for ev in pending_neo4j:
                try:
                    self._dispatch_to_neo4j(ev["event_type"], ev["payload"])
                    succeeded_neo4j.append(int(ev["event_id"]))
                except Exception as exc:
                    logger.warning("Błąd synchronizacji outbox->Neo4j dla event_id=%s: %s", ev["event_id"], exc)
                    summary["errors"].append(f"neo4j_outbox({ev['event_id']}): {exc}")
                    break
            self.sql.mark_outbox_synced_neo4j(succeeded_neo4j)
            summary["neo4j_outbox_synced"] = len(succeeded_neo4j)
        except Exception as exc:
            logger.warning("Błąd odczytu outbox dla Neo4j: %s", exc)
            summary["errors"].append(f"sql_fetch_neo4j: {exc}")

        # 2. SQL Outbox -> MongoDB (niezależnie od ewentualnej awarii Neo4j)
        try:
            pending_mongo = self.sql.fetch_pending_outbox_mongo()
            succeeded_mongo: list[int] = []
            for ev in pending_mongo:
                try:
                    ev_id = int(ev["event_id"])
                    ev_type = ev["event_type"]
                    payload = ev["payload"]
                    if ev_type in ("REZERWACJA_UTWORZONA", "ZAMOWIENIE_UTWORZONE"):
                        typ = "rezerwacja" if ev_type == "REZERWACJA_UTWORZONA" else "zamowienie"
                        ts = ev.get("created_at") or datetime.now(timezone.utc)
                        self.mongo.upsert_outbox_event_log(
                            outbox_event_id=ev_id,
                            event_doc={
                                "klient_id": int(payload["klient_id"]),
                                "produkt_id": int(payload["produkt_id"]),
                                "typ": typ,
                                "timestamp": ts,
                            },
                        )
                    succeeded_mongo.append(ev_id)
                except Exception as exc:
                    logger.warning("Błąd synchronizacji outbox->MongoDB dla event_id=%s: %s", ev["event_id"], exc)
                    summary["errors"].append(f"mongo_outbox({ev['event_id']}): {exc}")
                    break
            self.sql.mark_outbox_synced_mongo(succeeded_mongo)
            summary["mongo_outbox_synced"] = len(succeeded_mongo)
        except Exception as exc:
            logger.warning("Błąd odczytu outbox dla MongoDB: %s", exc)
            summary["errors"].append(f"sql_fetch_mongo: {exc}")

        # 3. MongoDB opinie (synced_neo4j = false) -> Neo4j :OCENIL
        try:
            unsynced_reviews = self.mongo.fetch_unsynced_reviews()
            succeeded_reviews: list[str] = []
            for rev in unsynced_reviews:
                try:
                    self.neo4j.upsert_review(
                        opinia_id=str(rev["opinia_id"]),
                        klient_id=int(rev["klient_id"]),
                        produkt_id=int(rev["produkt_id"]),
                        ocena=int(rev["ocena"]),
                        data=str(rev["data"]),
                    )
                    succeeded_reviews.append(str(rev["opinia_id"]))
                except Exception as exc:
                    logger.warning("Błąd synchronizacji opinia->Neo4j (%s): %s", rev.get("opinia_id"), exc)
                    summary["errors"].append(f"neo4j_review({rev.get('opinia_id')}): {exc}")
                    break
            self.mongo.mark_reviews_synced_neo4j(succeeded_reviews)
            summary["neo4j_reviews_synced"] = len(succeeded_reviews)
        except Exception as exc:
            logger.warning("Błąd odczytu opinii z MongoDB: %s", exc)
            summary["errors"].append(f"mongo_fetch_reviews: {exc}")

        return summary

    def _sync_once_if_unlocked(self) -> dict[str, Any] | None:
        lock_conn = None
        try:
            lock_conn = self.sql._connect()
            row = lock_conn.execute(
                "SELECT pg_try_advisory_lock(%s) AS acquired",
                (OUTBOX_WORKER_LOCK_ID,),
            ).fetchone()
            if not (row and row["acquired"]):
                return None
            try:
                return self.sync_once()
            finally:
                try:
                    lock_conn.execute(
                        "SELECT pg_advisory_unlock(%s)",
                        (OUTBOX_WORKER_LOCK_ID,),
                    )
                except Exception:
                    pass
        except Exception:
            # Gdy PostgreSQL jest niedostępny, nie blokuj synchronizacji Mongo -> Neo4j
            return self.sync_once()
        finally:
            if lock_conn is not None:
                try:
                    lock_conn.close()
                except Exception:
                    pass

    async def run_forever(self, stop_event: asyncio.Event, interval_seconds: int = 3) -> None:
        while not stop_event.is_set():
            await asyncio.to_thread(self._sync_once_if_unlocked)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
            except TimeoutError:
                continue
