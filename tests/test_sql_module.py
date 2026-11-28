"""Testy integracyjne warstwy PostgreSQL: ograniczenie EXCLUDE, transakcje ACID, wyzwalacze Outbox i raporty."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import create_app
from app.services.outbox_worker import OUTBOX_WORKER_LOCK_ID


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = create_app(enable_worker=False)
    with TestClient(app) as tc:
        yield tc


def test_cross_db_uses_real_postgresql(client: TestClient) -> None:
    card = client.get("/api/products/1/card?data_od=2026-07-01&data_do=2026-07-04")
    assert card.status_code == 200
    assert card.json()["cennik_i_dostepnosc_sql"]["zrodlo"] == "postgresql"

    profile = client.get("/api/clients/1/profile")
    assert profile.status_code == 200
    assert profile.json()["dane_i_historia_sql"]["zrodlo"] == "postgresql"


def test_rental_exclude_constraint_and_outbox_trigger(client: TestClient) -> None:
    container = client.app.state.container
    units = client.get("/api/sql/units?stan=sprawny&limit=5").json()
    assert len(units) > 0
    eid = units[0]["egzemplarz_id"]

    lock_conn = container.sql._connect()
    created_rez_ids: list[int] = []
    try:
        lock_conn.execute("SELECT pg_advisory_lock(%s)", (OUTBOX_WORKER_LOCK_ID,))

        # 1. Pierwsza rezerwacja na daleki przyszły termin powinna się powieść
        r1 = client.post(
            "/api/sql/rentals",
            json={
                "klient_id": 1,
                "egzemplarz_id": eid,
                "data_od": "2028-05-10",
                "data_do": "2028-05-14",
                "metoda": "karta",
            },
        )
        assert r1.status_code == 201
        rez_id = r1.json()["rezerwacja_id"]
        created_rez_ids.append(rez_id)

        # Wyzwalacz powinien automatycznie dopisać zdarzenie do outbox_events z produkt_id
        with container.sql._connect() as conn:
            ev = conn.execute(
                """
                SELECT event_type, payload
                FROM outbox_events
                WHERE event_type = 'REZERWACJA_UTWORZONA' AND aggregate_id = %s
                """,
                (str(rez_id),),
            ).fetchone()
        assert ev is not None
        assert ev["payload"]["produkt_id"] == units[0]["produkt_id"]
        assert ev["payload"]["liczba_dni"] == 4

        # 2. Nakładająca się rezerwacja na ten sam egzemplarz musi zostać zablokowana przez EXCLUDE (409)
        r2 = client.post(
            "/api/sql/rentals",
            json={
                "klient_id": 2,
                "egzemplarz_id": eid,
                "data_od": "2028-05-12",
                "data_do": "2028-05-16",
                "metoda": "blik",
            },
        )
        assert r2.status_code == 409
    finally:
        if created_rez_ids:
            with container.sql._connect() as conn:
                conn.execute("DELETE FROM rezerwacje WHERE rezerwacja_id = ANY(%s)", (created_rez_ids,))
                conn.execute(
                    "DELETE FROM outbox_events WHERE event_type = 'REZERWACJA_UTWORZONA' AND aggregate_id = ANY(%s)",
                    ([str(rid) for rid in created_rez_ids],),
                )
                conn.commit()
        try:
            lock_conn.execute("SELECT pg_advisory_unlock(%s)", (OUTBOX_WORKER_LOCK_ID,))
        except Exception:
            pass
        lock_conn.close()


def test_order_acid_transaction_commit_and_rollback(client: TestClient) -> None:
    container = client.app.state.container
    sprawny_units = client.get("/api/sql/units?stan=sprawny&limit=10").json()
    sprzedany_units = client.get("/api/sql/units?stan=sprzedany&limit=2").json()
    # Wybieramy egzemplarz bez przyszłych rezerwacji (akcesorium lub sprzęt testowy)
    with container.sql._connect() as conn:
        free_row = conn.execute(
            """
            SELECT e.egzemplarz_id, e.produkt_id
            FROM egzemplarze e
            WHERE e.stan = 'sprawny'
              AND NOT EXISTS (
                  SELECT 1 FROM rezerwacje r
                  WHERE r.egzemplarz_id = e.egzemplarz_id
                    AND r.status <> 'anulowana'
                    AND r.data_do > CURRENT_DATE
              )
            ORDER BY e.egzemplarz_id DESC
            LIMIT 1
            """
        ).fetchone()
    assert free_row is not None and len(sprzedany_units) > 0 and len(sprawny_units) > 0
    free_eid = int(free_row["egzemplarz_id"])
    sold_eid = int(sprzedany_units[0]["egzemplarz_id"])

    lock_conn = container.sql._connect()
    created_order_ids: list[int] = []
    try:
        lock_conn.execute("SELECT pg_advisory_lock(%s)", (OUTBOX_WORKER_LOCK_ID,))

        # 1. Zamówienie zawierające poprawny i już sprzedany egzemplarz musi wycofać całość (rollback)
        with container.sql._connect() as conn:
            before_orders = conn.execute("SELECT count(*) AS c FROM zamowienia").fetchone()["c"]
        bad = client.post(
            "/api/sql/orders",
            json={"klient_id": 1, "egzemplarz_ids": [free_eid, sold_eid], "metoda": "karta"},
        )
        assert bad.status_code == 409

        with container.sql._connect() as conn:
            after_orders = conn.execute("SELECT count(*) AS c FROM zamowienia").fetchone()["c"]
            unit_state = conn.execute(
                "SELECT stan FROM egzemplarze WHERE egzemplarz_id = %s", (free_eid,)
            ).fetchone()["stan"]
        assert after_orders == before_orders
        assert unit_state == "sprawny"

        # 2. Poprawne zamówienie zmienia stan na 'sprzedany', zapisuje płatność i wpis w Outbox
        ok = client.post(
            "/api/sql/orders",
            json={"klient_id": 1, "egzemplarz_ids": [free_eid], "metoda": "blik"},
        )
        assert ok.status_code == 201
        zid = ok.json()["zamowienie_id"]
        created_order_ids.append(zid)

        with container.sql._connect() as conn:
            unit_state_after = conn.execute(
                "SELECT stan FROM egzemplarze WHERE egzemplarz_id = %s", (free_eid,)
            ).fetchone()["stan"]
            outbox_row = conn.execute(
                """
                SELECT event_type, payload
                FROM outbox_events
                WHERE event_type = 'ZAMOWIENIE_UTWORZONE' AND aggregate_id LIKE %s
                """,
                (f"{zid}-%",),
            ).fetchone()
        assert unit_state_after == "sprzedany"
        assert outbox_row is not None
        assert outbox_row["payload"]["produkt_id"] == int(free_row["produkt_id"])
    finally:
        if created_order_ids:
            with container.sql._connect() as conn:
                conn.execute("DELETE FROM zamowienia WHERE zamowienie_id = ANY(%s)", (created_order_ids,))
                for zid in created_order_ids:
                    conn.execute(
                        "DELETE FROM outbox_events WHERE event_type = 'ZAMOWIENIE_UTWORZONE' AND aggregate_id LIKE %s",
                        (f"{zid}-%",),
                    )
                conn.execute("UPDATE egzemplarze SET stan = 'sprawny' WHERE egzemplarz_id = %s", (free_eid,))
                conn.commit()
        try:
            lock_conn.execute("SELECT pg_advisory_unlock(%s)", (OUTBOX_WORKER_LOCK_ID,))
        except Exception:
            pass
        lock_conn.close()


def test_sql_views_reports_and_explain(client: TestClient) -> None:
    units = client.get("/api/sql/units?limit=10").json()
    assert len(units) == 10

    revenue = client.get("/api/sql/reports/monthly-revenue").json()
    assert len(revenue) > 0
    assert "przychod_narastajaco" in revenue[0]

    top = client.get("/api/sql/reports/top-rented?limit=5").json()
    assert len(top) == 5
    assert "pozycja_rankingu" in top[0]

    util = client.get("/api/sql/reports/utilization?rok=2026&miesiac=7&limit=10").json()
    assert len(util) > 0
    assert all(0 <= row["procent_wykorzystania"] <= 100 for row in util)

    overdue = client.get("/api/sql/reports/overdue-returns").json()
    assert len(overdue) >= 1

    explain = client.get("/api/sql/explain?klient_id=1").json()
    assert len(explain["historia_klienta"]) > 0
    assert len(explain["zalegle_zwroty"]) > 0
    assert "Index" in "\n".join(explain["historia_klienta"])
    assert "Index" in "\n".join(explain["zalegle_zwroty"])


def test_sql_03_reports_script_executes_cleanly(client: TestClient) -> None:
    container = client.app.state.container
    script_path = Path(__file__).resolve().parents[1] / "sql" / "03_indexes_and_reports.sql"
    script = script_path.read_text(encoding="utf-8")
    with container.sql._connect() as conn:
        conn.execute(script)
        conn.commit()


def test_list_clients_endpoint(client: TestClient) -> None:
    resp = client.get("/api/sql/clients?limit=10")
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 10
    assert {"klient_id", "imie", "nazwisko", "email", "miasto_id", "miasto_nazwa"}.issubset(
        rows[0].keys()
    )

    by_city = client.get("/api/sql/clients?miasto_id=1&limit=100")
    assert by_city.status_code == 200
    city_rows = by_city.json()
    assert len(city_rows) > 0
    assert all(r["miasto_id"] == 1 for r in city_rows)

    by_search = client.get("/api/sql/clients?szukaj=klient1.&limit=10")
    assert by_search.status_code == 200
    search_rows = by_search.json()
    assert len(search_rows) >= 1
    assert any(r["klient_id"] == 1 for r in search_rows)

    all_clients = client.get("/api/sql/clients?limit=300")
    assert all_clients.status_code == 200
    assert len(all_clients.json()) >= 220
