"""Serwis PostgreSQL: obsługa tabeli outbox_events, słownika miast oraz kontrakt zapytań SQL."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Any

import psycopg
from psycopg.errors import (
    CheckViolation,
    ExclusionViolation,
    ForeignKeyViolation,
    InvalidParameterValue,
    RaiseException,
    UndefinedColumn,
    UndefinedTable,
)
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
                                AND r.data_od < %s::date
                                AND r.data_do > %s::date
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
                and r["data_od"] < data_do
                and r["data_do"] > data_od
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
                            AND r.data_od < %s::date
                            AND r.data_do > %s::date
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
            and r["data_od"] < data_do
            and r["data_do"] > data_od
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

    def create_rental(
        self,
        klient_id: int,
        egzemplarz_id: int,
        data_od: str,
        data_do: str,
        metoda: str = "karta",
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT utworz_rezerwacje(%s, %s, %s::date, %s::date, %s) AS rezerwacja_id",
                (klient_id, egzemplarz_id, data_od, data_do, metoda),
            ).fetchone()
            assert row is not None
            rid = int(row["rezerwacja_id"])
            details = conn.execute(
                """
                SELECT rezerwacja_id, klient_id, egzemplarz_id, produkt_id, produkt_nazwa,
                       data_od::text AS data_od, data_do::text AS data_do,
                       liczba_dni, status, kwota::float AS kwota, metoda
                FROM vw_pelne_rezerwacje
                WHERE rezerwacja_id = %s
                """,
                (rid,),
            ).fetchone()
            conn.commit()
        assert details is not None
        return dict(details)

    def place_order(
        self,
        klient_id: int,
        egzemplarz_ids: list[int],
        metoda: str = "karta",
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT zloz_zamowienie(%s, %s::int[], %s) AS zamowienie_id",
                (klient_id, egzemplarz_ids, metoda),
            ).fetchone()
            assert row is not None
            zid = int(row["zamowienie_id"])
            details = conn.execute(
                """
                SELECT z.zamowienie_id, z.klient_id, z.data_zamowienia::text AS data_zamowienia,
                       z.status, pl.kwota::float AS kwota, pl.metoda,
                       array_agg(pz.egzemplarz_id ORDER BY pz.pozycja_id) AS egzemplarze
                FROM zamowienia z
                JOIN platnosci pl ON pl.zamowienie_id = z.zamowienie_id
                JOIN pozycje_zamowien pz ON pz.zamowienie_id = z.zamowienie_id
                WHERE z.zamowienie_id = %s
                GROUP BY z.zamowienie_id, z.klient_id, z.data_zamowienia, z.status, pl.kwota, pl.metoda
                """,
                (zid,),
            ).fetchone()
            conn.commit()
        assert details is not None
        return dict(details)

    def list_units_view(
        self,
        miasto_id: int | None = None,
        produkt_id: int | None = None,
        stan: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT egzemplarz_id, numer_seryjny, stan, produkt_id, produkt_nazwa,
                       czy_akcesorium, cena_doba::float AS cena_doba,
                       cena_zakupu::float AS cena_zakupu, miasto_id, miasto_nazwa
                FROM vw_dostepnosc_egzemplarzy
                WHERE (%s::int IS NULL OR miasto_id = %s::int)
                  AND (%s::int IS NULL OR produkt_id = %s::int)
                  AND (%s::text IS NULL OR stan = %s::text)
                ORDER BY egzemplarz_id ASC
                LIMIT %s
                """,
                (miasto_id, miasto_id, produkt_id, produkt_id, stan, stan, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_clients(
        self,
        miasto_id: int | None = None,
        szukaj: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Zwraca listę klientów wraz z adresem i miastem z PostgreSQL."""
        pattern = f"%{szukaj.strip()}%" if szukaj and szukaj.strip() else None
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT k.klient_id,
                       k.imie,
                       k.nazwisko,
                       k.email,
                       k.telefon,
                       a.ulica,
                       a.kod_pocztowy,
                       a.miasto_id,
                       m.nazwa AS miasto_nazwa
                FROM klienci k
                LEFT JOIN adresy a ON a.klient_id = k.klient_id
                LEFT JOIN miasta m ON m.miasto_id = a.miasto_id
                WHERE (%s::int IS NULL OR a.miasto_id = %s::int)
                  AND (
                      %s::text IS NULL
                      OR (k.imie || ' ' || k.nazwisko) ILIKE %s::text
                      OR k.email ILIKE %s::text
                  )
                ORDER BY k.klient_id ASC
                LIMIT %s OFFSET %s
                """,
                (miasto_id, miasto_id, pattern, pattern, pattern, limit, offset),
            ).fetchall()
        return [dict(r) for r in rows]

    def report_monthly_revenue(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT to_char(date_trunc('month', oplacono_at), 'YYYY-MM') AS miesiac,
                       COUNT(*)::int AS liczba_platnosci,
                       ROUND(SUM(kwota), 2)::float AS przychod,
                       ROUND(COALESCE(SUM(kwota) FILTER (WHERE rezerwacja_id IS NOT NULL), 0), 2)::float AS przychod_wypozyczenia,
                       ROUND(COALESCE(SUM(kwota) FILTER (WHERE zamowienie_id IS NOT NULL), 0), 2)::float AS przychod_sprzedaz,
                       ROUND(SUM(SUM(kwota)) OVER (ORDER BY date_trunc('month', oplacono_at)), 2)::float AS przychod_narastajaco,
                       ROUND(
                           SUM(kwota) - LAG(SUM(kwota)) OVER (ORDER BY date_trunc('month', oplacono_at)),
                           2
                       )::float AS zmiana_miesiac_do_miesiaca
                FROM platnosci
                WHERE status = 'oplacona'
                GROUP BY date_trunc('month', oplacono_at)
                ORDER BY date_trunc('month', oplacono_at)
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def report_most_rented_products(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT p.produkt_id,
                       p.nazwa,
                       COUNT(r.rezerwacja_id)::int AS liczba_wypozyczen,
                       COALESCE(SUM(r.data_do - r.data_od), 0)::int AS laczna_liczba_dni,
                       DENSE_RANK() OVER (ORDER BY COUNT(r.rezerwacja_id) DESC)::int AS pozycja_rankingu
                FROM produkty p
                JOIN egzemplarze e ON e.produkt_id = p.produkt_id
                JOIN rezerwacje r ON r.egzemplarz_id = e.egzemplarz_id
                WHERE r.status <> 'anulowana'
                GROUP BY p.produkt_id, p.nazwa
                ORDER BY liczba_wypozyczen DESC, laczna_liczba_dni DESC, p.produkt_id ASC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def report_unit_utilization(
        self, rok: int, miesiac: int, limit: int = 30
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                WITH zakres AS (
                    SELECT make_date(%s, %s, 1) AS m_start,
                           (make_date(%s, %s, 1) + INTERVAL '1 month')::date AS m_end
                ),
                dni_miesiaca AS (
                    SELECT m_start, m_end, (m_end - m_start)::int AS liczba_dni_miesiaca FROM zakres
                )
                SELECT e.egzemplarz_id,
                       e.numer_seryjny,
                       p.nazwa AS produkt_nazwa,
                       m.nazwa AS miasto,
                       COALESCE(SUM(
                           GREATEST(0, LEAST(r.data_do, d.m_end) - GREATEST(r.data_od, d.m_start))
                       ), 0)::int AS dni_wypozyczenia,
                       d.liczba_dni_miesiaca,
                       ROUND(
                           COALESCE(SUM(
                               GREATEST(0, LEAST(r.data_do, d.m_end) - GREATEST(r.data_od, d.m_start))
                           ), 0) * 100.0 / d.liczba_dni_miesiaca,
                           2
                       )::float AS procent_wykorzystania
                FROM egzemplarze e
                JOIN produkty p ON p.produkt_id = e.produkt_id
                JOIN miasta m ON m.miasto_id = e.miasto_id
                CROSS JOIN dni_miesiaca d
                LEFT JOIN rezerwacje r ON r.egzemplarz_id = e.egzemplarz_id
                    AND r.status <> 'anulowana'
                    AND r.data_od < d.m_end
                    AND r.data_do > d.m_start
                WHERE e.stan = 'sprawny'
                GROUP BY e.egzemplarz_id, e.numer_seryjny, p.nazwa, m.nazwa, d.liczba_dni_miesiaca
                ORDER BY procent_wykorzystania DESC, e.egzemplarz_id ASC
                LIMIT %s
                """,
                (rok, miesiac, rok, miesiac, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def report_overdue_returns(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT k.klient_id,
                       k.imie || ' ' || k.nazwisko AS klient,
                       k.email,
                       k.telefon,
                       r.rezerwacja_id,
                       p.nazwa AS produkt_nazwa,
                       e.numer_seryjny,
                       r.data_do::text AS termin_zwrotu,
                       (CURRENT_DATE - r.data_do)::int AS dni_spoznienia
                FROM rezerwacje r
                JOIN klienci k ON k.klient_id = r.klient_id
                JOIN egzemplarze e ON e.egzemplarz_id = r.egzemplarz_id
                JOIN produkty p ON p.produkt_id = e.produkt_id
                WHERE r.zwrocono_at IS NULL
                  AND r.status IN ('potwierdzona', 'aktywna')
                  AND r.data_do < CURRENT_DATE
                ORDER BY dni_spoznienia DESC, r.rezerwacja_id ASC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def explain_index_queries(self, klient_id: int = 1) -> dict[str, list[str]]:
        with self._connect() as conn:
            plan_history = conn.execute(
                """
                EXPLAIN (ANALYZE, BUFFERS)
                SELECT rezerwacja_id, egzemplarz_id, data_od, data_do, status
                FROM rezerwacje
                WHERE klient_id = %s
                ORDER BY data_od DESC
                """,
                (klient_id,),
            ).fetchall()
            plan_overdue = conn.execute(
                """
                EXPLAIN (ANALYZE, BUFFERS)
                SELECT rezerwacja_id, klient_id, egzemplarz_id, data_do
                FROM rezerwacje
                WHERE zwrocono_at IS NULL
                  AND status IN ('potwierdzona', 'aktywna')
                  AND data_do < CURRENT_DATE
                """
            ).fetchall()
        return {
            "historia_klienta": [r["QUERY PLAN"] for r in plan_history],
            "zalegle_zwroty": [r["QUERY PLAN"] for r in plan_overdue],
        }


def create_sql_service(settings: Settings | None = None) -> SqlService:
    cfg = settings or get_settings()
    return SqlService(dsn=cfg.postgres_dsn, use_mock_fallback=cfg.use_mock_fallback)
