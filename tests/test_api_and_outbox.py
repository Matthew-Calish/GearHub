"""Testy integracyjne API FastAPI, 3 funkcji przekrojowych oraz synchronizacji Outbox."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.main import create_app
from app.services.neo4j_service import create_neo4j_service
from app.services.outbox_worker import OUTBOX_WORKER_LOCK_ID, OutboxWorker


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = create_app(enable_worker=False)
    with TestClient(app) as tc:
        yield tc


def test_health_all_databases_up(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["databases"] == {"postgres": "up", "mongo": "up", "neo4j": "up"}


def test_graph_endpoints(client: TestClient) -> None:
    assert client.get("/api/graph/products/1/also-rented?klient_id=1").status_code == 200
    assert client.get("/api/graph/products/1/also-bought").status_code == 200
    assert client.get("/api/graph/cart/accessories?produkt_id=1").status_code == 200
    assert len(client.get("/api/graph/clients/1/similar").json()) == 5
    assert client.get("/api/graph/cities/nearest?start_miasto_id=1&dostepne_miasto_id=8").json()[0]["dystans_km"] == 620
    assert len(client.get("/api/graph/analytics/pagerank?limit=5").json()) == 5


def test_cross_db_product_card_and_client_profile(client: TestClient) -> None:
    card_resp = client.get("/api/products/1/card?klient_id=1&data_od=2026-07-01&data_do=2026-07-03")
    assert card_resp.status_code == 200
    card = card_resp.json()
    assert card["produkt_id"] == 1
    assert card["katalog_mongodb"]["katalog"]["sql_id"] == 1
    assert card["cennik_i_dostepnosc_sql"]["produkt_id"] == 1
    assert "kupili_tez" in card["rekomendacje_neo4j"]

    profile_resp = client.get("/api/clients/1/profile")
    assert profile_resp.status_code == 200
    profile = profile_resp.json()
    assert profile["klient_id"] == 1
    assert len(profile["rekomendacje_neo4j"]) > 0
    assert any(
        ev["produkt_id"] == 1 for ev in profile["ostatnio_ogladane_mongodb"]["zdarzenia"]
    )

    # Sprzątanie wygenerowanego zdarzenia wyświetlenia w MongoDB
    container = client.app.state.container
    container.mongo.db.zdarzenia.delete_many(
        {
            "klient_id": 1,
            "produkt_id": 1,
            "outbox_event_id": {"$exists": False},
            "seed_id": {"$exists": False},
        }
    )


def test_cross_db_nearest_equipment(client: TestClient) -> None:
    resp = client.get("/api/products/25/nearest?klient_id=1&data_od=2026-07-01&data_do=2026-07-04")
    assert resp.status_code == 200
    body = resp.json()
    assert body["produkt_id"] == 25
    assert body["najblizsza_wypozyczalnia"] is not None
    assert body["najblizsza_wypozyczalnia"]["wolne_egzemplarze"] >= 1


def test_outbox_sync_and_neo4j_outage_recovery(client: TestClient) -> None:
    container = client.app.state.container
    test_rez_id = 888001
    test_kid = 1
    test_pid = 1
    created_event_ids: list[int] = []
    created_opinia_ids: list[str] = []
    lock_conn = container.sql._connect()

    try:
        lock_conn.execute("SELECT pg_advisory_lock(%s)", (OUTBOX_WORKER_LOCK_ID,))
        # 1. Zdarzenie z symulowaną awarią Neo4j: MongoDB synchronizuje się, Neo4j zostaje w kolejce
        r_resp = client.post(
            "/api/sync/demo/rental",
            json={
                "klient_id": test_kid,
                "produkt_id": test_pid,
                "data": "2026-07-10",
                "liczba_dni": 4,
                "rezerwacja_id": test_rez_id,
            },
        )
        assert r_resp.status_code == 201
        ev_id = r_resp.json()["event_id"]
        created_event_ids.append(ev_id)

        broken_neo4j = create_neo4j_service(Settings(neo4j_uri="bolt://127.0.0.1:17687"))
        try:
            broken_worker = OutboxWorker(container.sql, container.mongo, broken_neo4j)
            fail_summary = broken_worker.sync_once()
            assert fail_summary["neo4j_outbox_synced"] == 0
            assert fail_summary["mongo_outbox_synced"] >= 1
            assert len(fail_summary["errors"]) >= 1
        finally:
            broken_neo4j.close()

        # W SQL rekord nadal czeka na Neo4j, a w MongoDB już jest zapisany
        with container.sql._connect() as conn:
            row = conn.execute(
                "SELECT synced_neo4j, synced_mongo FROM outbox_events WHERE event_id = %s",
                (ev_id,),
            ).fetchone()
        assert row is not None
        assert row["synced_neo4j"] is False
        assert row["synced_mongo"] is True

        # 2. Dodanie nowej opinii w MongoDB (synced_neo4j = false)
        rev_resp = client.post(
            "/api/sync/demo/review",
            json={
                "klient_id": test_kid,
                "produkt_id": test_pid,
                "ocena": 5,
                "tresc": "Testowa opinia z synchronizacją Outbox.",
                "data": "2026-07-11",
            },
        )
        assert rev_resp.status_code == 201
        opinia_id = rev_resp.json()["opinia"]["opinia_id"]
        created_opinia_ids.append(opinia_id)

        # 3. Neo4j wraca online: ręczne wyzwolenie workera przywraca pełną spójność
        ok_resp = client.post("/api/sync/trigger")
        assert ok_resp.status_code == 200
        ok_summary = ok_resp.json()
        assert ok_summary["neo4j_outbox_synced"] >= 1
        assert ok_summary["neo4j_reviews_synced"] >= 1
        assert ok_summary["errors"] == []

        # Weryfikacja relacji w Neo4j oraz logu w MongoDB
        rel_check = container.neo4j.driver.execute_query(
            """
            MATCH (k:Klient {klient_id: $kid})-[r:WYPOZYCZYL {rezerwacja_id: $rid}]->(p:Produkt {produkt_id: $pid})
            MATCH (k)-[o:OCENIL {opinia_id: $oid}]->(p)
            RETURN count(r) AS rez, count(o) AS oc
            """,
            kid=test_kid,
            pid=test_pid,
            rid=test_rez_id,
            oid=opinia_id,
        ).records[0]
        assert rel_check["rez"] == 1
        assert rel_check["oc"] == 1

        # Ponowny upsert do MongoDB pod tym samym outbox_event_id nie tworzy duplikatu
        container.mongo.upsert_outbox_event_log(
            ev_id,
            {"klient_id": test_kid, "produkt_id": test_pid, "typ": "rezerwacja"},
        )
        assert container.mongo.db.zdarzenia.count_documents({"outbox_event_id": ev_id}) == 1
    finally:
        if created_event_ids:
            with container.sql._connect() as conn:
                conn.execute(
                    "DELETE FROM outbox_events WHERE event_id = ANY(%s)",
                    (created_event_ids,),
                )
                conn.commit()
            container.mongo.db.zdarzenia.delete_many(
                {"outbox_event_id": {"$in": created_event_ids}}
            )
        if created_opinia_ids:
            container.mongo.db.opinie.delete_many(
                {"opinia_id": {"$in": created_opinia_ids}}
            )
        container.neo4j.driver.execute_query(
            """
            OPTIONAL MATCH ()-[r:WYPOZYCZYL {rezerwacja_id: $rid}]->()
            DELETE r
            WITH 1 AS _
            OPTIONAL MATCH ()-[o:OCENIL]->()
            WHERE o.opinia_id IN $oids
            DELETE o
            """,
            rid=test_rez_id,
            oids=created_opinia_ids,
        )
        try:
            lock_conn.execute("SELECT pg_advisory_unlock(%s)", (OUTBOX_WORKER_LOCK_ID,))
        except Exception:
            pass
        lock_conn.close()
