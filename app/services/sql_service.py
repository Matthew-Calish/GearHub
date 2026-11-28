"""Serwis PostgreSQL: obsługa tabeli outbox_events, słownika miast oraz kontrakt zapytań SQL."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Any

import psycopg
from psycopg.errors import UndefinedColumn, UndefinedTable
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.config import Settings, get_settings
from data.common_data import generate_dataset


@lru_cache(maxsize=1)
def get_fallback_dataset() -> dict[str, Any]:
    return generate_dataset()


class SqlService:
    """Warstwa dostępu do PostgreSQL z obsługą Transactional Outbox i trybem fallback."""

    def __init__(self, dsn: str, use_mock_fallback: bool = True) -> None:
        self.dsn = dsn
        self.use_mock_fallback = use_mock_fallback

    def _connect(self) -> psycopg.Connection[dict[str, Any]]:
        return psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=3)

    def ping(self) -> bool:
        with self._connect() as conn:
            conn.execute("SELECT 1")
        return True

    def ensure_cities_seeded(self, miasta: list[dict[str, Any]]) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO miasta (miasto_id, nazwa)
                    VALUES (%s, %s)
                    ON CONFLICT (miasto_id) DO NOTHING
                    """,
                    [(m["miasto_id"], m["nazwa"]) for m in miasta],
                )
            conn.commit()

    def enqueue_outbox_event(
        self, event_type: str, aggregate_id: str, payload: dict[str, Any]
    ) -> int:
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO outbox_events (event_type, aggregate_id, payload)
                VALUES (%s, %s, %s)
                RETURNING event_id
                """,
                (event_type, aggregate_id, Jsonb(payload)),
            ).fetchone()
            conn.commit()
        assert row is not None
        return int(row["event_id"])

    def fetch_pending_outbox_neo4j(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT event_id, event_type, aggregate_id, payload, created_at
                FROM outbox_events
                WHERE synced_neo4j = FALSE
                ORDER BY event_id ASC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def fetch_pending_outbox_mongo(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT event_id, event_type, aggregate_id, payload, created_at
                FROM outbox_events
                WHERE synced_mongo = FALSE
                ORDER BY event_id ASC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_outbox_synced_neo4j(self, event_ids: list[int]) -> None:
        if not event_ids:
            return
        with self._connect() as conn:
            conn.execute(
                "UPDATE outbox_events SET synced_neo4j = TRUE WHERE event_id = ANY(%s)",
                (event_ids,),
            )
            conn.commit()

    def mark_outbox_synced_mongo(self, event_ids: list[int]) -> None:
        if not event_ids:
            return
        with self._connect() as conn:
            conn.execute(
                "UPDATE outbox_events SET synced_mongo = TRUE WHERE event_id = ANY(%s)",
                (event_ids,),
            )
            conn.commit()

    def get_outbox_stats(self) -> dict[str, int]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT count(*) AS total,
                       count(*) FILTER (WHERE synced_neo4j = FALSE) AS pending_neo4j,
                       count(*) FILTER (WHERE synced_mongo = FALSE) AS pending_mongo
                FROM outbox_events
                """
            ).fetchone()
        assert row is not None
        return {
            "total": int(row["total"]),
            "pending_neo4j": int(row["pending_neo4j"]),
            "pending_mongo": int(row["pending_mongo"]),
        }

    def get_product_pricing_and_availability(
        self, produkt_id: int, data_od: str | None = None, data_do: str | None = None
    ) -> dict[str, Any] | None:
        try:
            with self._connect() as conn:
                prod = conn.execute(
                    "SELECT * FROM produkty WHERE produkt_id = %s",
                    (produkt_id,),
                ).fetchone()
                if prod is None:
                    return None

                if data_od and data_do:
                    avail = conn.execute(
                        """
                        SELECT count(*) AS wolne,
                               coalesce(array_agg(DISTINCT e.miasto_id) FILTER (WHERE e.miasto_id IS NOT NULL), '{}') AS miasta_ids
                        FROM egzemplarze e
                        WHERE e.produkt_id = %s
                          AND e.stan = 'sprawny'
                          AND NOT EXISTS (
                              SELECT 1 FROM rezerwacje r
                              WHERE r.egzemplarz_id = e.egzemplarz_id
                                AND r.status <> 'anulowana'
                                AND r.data_od <= %s::date
                                AND r.data_do >= %s::date
                          )
                        """,
                        (produkt_id, data_do, data_od),
                    ).fetchone()
                else:
                    avail = conn.execute(
                        """
                        SELECT count(*) AS wolne,
                               coalesce(array_agg(DISTINCT e.miasto_id) FILTER (WHERE e.miasto_id IS NOT NULL), '{}') AS miasta_ids
                        FROM egzemplarze e
                        WHERE e.produkt_id = %s AND e.stan = 'sprawny'
                        """,
                        (produkt_id,),
                    ).fetchone()

                wolne = int(avail["wolne"]) if avail else 0
                cena_doba = float(prod.get("cena_doba") or prod.get("cena") or 0.0)
                cena_zakupu = float(prod.get("cena_zakupu") or prod.get("cena") or 0.0)
                return {
                    "produkt_id": int(prod["produkt_id"]),
                    "nazwa": prod["nazwa"],
                    "cena_doba": cena_doba,
                    "cena_zakupu": cena_zakupu,
                    "dostepne_egzemplarze": wolne,
                    "dostepny": wolne > 0,
                    "miasta_dostepne": [int(m) for m in (avail["miasta_ids"] if avail else [])],
                    "zrodlo": "postgresql",
                }
        except (UndefinedTable, UndefinedColumn):
            if not self.use_mock_fallback:
                raise

        ds = get_fallback_dataset()
        prod = next((p for p in ds["produkty"] if p["produkt_id"] == produkt_id), None)
        if prod is None:
            return None

        busy_units: set[int] = set()
        if data_od and data_do:
            busy_units = {
                r["egzemplarz_id"]
                for r in ds["rezerwacje"]
                if r["produkt_id"] == produkt_id
                and r["status"] != "anulowana"
                and r["data_od"] <= data_do
                and r["data_do"] >= data_od
            }

        free_units = [
            u
            for u in ds["egzemplarze"]
            if u["produkt_id"] == produkt_id
            and u["stan"] == "sprawny"
            and u["egzemplarz_id"] not in busy_units
        ]
        return {
            "produkt_id": prod["produkt_id"],
            "nazwa": prod["nazwa"],
            "cena_doba": prod["cena_doba"],
            "cena_zakupu": prod["cena_zakupu"],
            "dostepne_egzemplarze": len(free_units),
            "dostepny": len(free_units) > 0,
            "miasta_dostepne": sorted({u["miasto_id"] for u in free_units}),
            "zrodlo": "fallback_dataset",
        }

    def get_available_cities_for_product(
        self, produkt_id: int, data_od: str, data_do: str
    ) -> dict[int, int]:
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT e.miasto_id, count(*) AS wolne_sztuki
                    FROM egzemplarze e
                    WHERE e.produkt_id = %s
                      AND e.stan = 'sprawny'
                      AND NOT EXISTS (
                          SELECT 1 FROM rezerwacje r
                          WHERE r.egzemplarz_id = e.egzemplarz_id
                            AND r.status <> 'anulowana'
                            AND r.data_od <= %s::date
                            AND r.data_do >= %s::date
                      )
                    GROUP BY e.miasto_id
                    """,
                    (produkt_id, data_do, data_od),
                ).fetchall()
            return {int(r["miasto_id"]): int(r["wolne_sztuki"]) for r in rows}
        except (UndefinedTable, UndefinedColumn):
            if not self.use_mock_fallback:
                raise

        ds = get_fallback_dataset()
        busy_units = {
            r["egzemplarz_id"]
            for r in ds["rezerwacje"]
            if r["produkt_id"] == produkt_id
            and r["status"] != "anulowana"
            and r["data_od"] <= data_do
            and r["data_do"] >= data_od
        }
        counts: dict[int, int] = {}
        for unit in ds["egzemplarze"]:
            if (
                unit["produkt_id"] == produkt_id
                and unit["stan"] == "sprawny"
                and unit["egzemplarz_id"] not in busy_units
            ):
                mid = int(unit["miasto_id"])
                counts[mid] = counts.get(mid, 0) + 1
        return counts

    def get_client_history(self, klient_id: int, limit: int = 20) -> dict[str, Any] | None:
        try:
            with self._connect() as conn:
                client = conn.execute(
                    """
                    SELECT k.klient_id, k.imie, k.nazwisko, k.email, a.miasto_id
                    FROM klienci k
                    LEFT JOIN adresy a ON a.klient_id = k.klient_id
                    WHERE k.klient_id = %s
                    """,
                    (klient_id,),
                ).fetchone()
                if client is None:
                    return None

                rezerwacje = conn.execute(
                    """
                    SELECT r.rezerwacja_id, e.produkt_id, p.nazwa, r.data_od::text AS data_od,
                           r.data_do::text AS data_do, r.status
                    FROM rezerwacje r
                    JOIN egzemplarze e ON e.egzemplarz_id = r.egzemplarz_id
                    JOIN produkty p ON p.produkt_id = e.produkt_id
                    WHERE r.klient_id = %s
                    ORDER BY r.data_od DESC
                    LIMIT %s
                    """,
                    (klient_id, limit),
                ).fetchall()

                zamowienia = conn.execute(
                    """
                    SELECT z.zamowienie_id, e.produkt_id, p.nazwa, z.data_zamowienia::text AS data,
                           pz.ilosc, pz.cena_jednostkowa
                    FROM zamowienia z
                    JOIN pozycje_zamowien pz ON pz.zamowienie_id = z.zamowienie_id
                    JOIN egzemplarze e ON e.egzemplarz_id = pz.egzemplarz_id
                    JOIN produkty p ON p.produkt_id = e.produkt_id
                    WHERE z.klient_id = %s
                    ORDER BY z.data_zamowienia DESC
                    LIMIT %s
                    """,
                    (klient_id, limit),
                ).fetchall()

            return {
                "klient": dict(client),
                "rezerwacje": [dict(r) for r in rezerwacje],
                "zamowienia": [dict(z) for z in zamowienia],
                "zrodlo": "postgresql",
            }
        except (UndefinedTable, UndefinedColumn):
            if not self.use_mock_fallback:
                raise

        ds = get_fallback_dataset()
        client = next((c for c in ds["klienci"] if c["klient_id"] == klient_id), None)
        if client is None:
            return None

        prod_map = {p["produkt_id"]: p for p in ds["produkty"]}
        rezerwacje = sorted(
            (r for r in ds["rezerwacje"] if r["klient_id"] == klient_id),
            key=lambda x: x["data_od"],
            reverse=True,
        )[:limit]
        zamowienia = sorted(
            (z for z in ds["zamowienia"] if z["klient_id"] == klient_id),
            key=lambda x: x["data"],
            reverse=True,
        )[:limit]

        return {
            "klient": {
                "klient_id": client["klient_id"],
                "imie": client["imie"],
                "nazwisko": client["nazwisko"],
                "email": client["email"],
                "miasto_id": client["miasto_id"],
            },
            "rezerwacje": [
                {
                    "rezerwacja_id": r["rezerwacja_id"],
                    "produkt_id": r["produkt_id"],
                    "nazwa": prod_map[r["produkt_id"]]["nazwa"],
                    "data_od": r["data_od"],
                    "data_do": r["data_do"],
                    "liczba_dni": r["liczba_dni"],
                    "status": r["status"],
                }
                for r in rezerwacje
            ],
            "zamowienia": [
                {
                    "zamowienie_id": z["zamowienie_id"],
                    "produkt_id": z["produkt_id"],
                    "nazwa": prod_map[z["produkt_id"]]["nazwa"],
                    "data": z["data"],
                    "ilosc": z["ilosc"],
                }
                for z in zamowienia
            ],
            "zrodlo": "fallback_dataset",
        }


def create_sql_service(settings: Settings | None = None) -> SqlService:
    cfg = settings or get_settings()
    return SqlService(dsn=cfg.postgres_dsn, use_mock_fallback=cfg.use_mock_fallback)
