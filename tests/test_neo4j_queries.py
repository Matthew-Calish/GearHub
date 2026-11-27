"""Testy integracyjne zapytań Cypher i zapisów MERGE na uruchomionym Neo4j."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.neo4j_service import Neo4jService, create_neo4j_service


@pytest.fixture(scope="module")
def neo4j_svc() -> Neo4jService:
    svc = create_neo4j_service()
    svc.ping()
    yield svc
    svc.close()


def test_also_rented_excludes_client_history(neo4j_svc: Neo4jService) -> None:
    klient_id = 1
    owned_res = neo4j_svc.driver.execute_query(
        "MATCH (:Klient {klient_id: $kid})-[:WYPOZYCZYL|KUPIL]->(p:Produkt) RETURN collect(DISTINCT p.produkt_id) AS ids",
        kid=klient_id,
    )
    owned_ids = set(owned_res.records[0]["ids"])

    recs = neo4j_svc.recommend_also_rented(produkt_id=1, klient_id=klient_id, limit=5)
    assert len(recs) > 0
    assert all(r["produkt_id"] not in owned_ids for r in recs)
    assert all(isinstance(r["srednia_ocena"], float) for r in recs)
    counts = [r["wspolni_klienci"] for r in recs]
    assert counts == sorted(counts, reverse=True)


def test_also_bought_with_and_without_client(neo4j_svc: Neo4jService) -> None:
    anon_recs = neo4j_svc.recommend_also_bought(produkt_id=1, klient_id=None, limit=5)
    auth_recs = neo4j_svc.recommend_also_bought(produkt_id=1, klient_id=1, limit=5)
    assert len(anon_recs) > 0
    assert len(auth_recs) > 0
    assert all(isinstance(r["srednia_ocena"], float) for r in anon_recs)


def test_cart_accessories_supports_two_hops(neo4j_svc: Neo4jService) -> None:
    # Produkt 1..20 to rowery; szukamy akcesorium bezpośrednio lub pośrednio (2 kroki) pasującego do roweru
    bike_row = neo4j_svc.driver.execute_query(
        """
        MATCH (akc2:Produkt {czy_akcesorium: true})-[:PASUJE_DO*2]->(bike:Produkt {czy_akcesorium: false})
        RETURN bike.produkt_id AS bike_id
        LIMIT 1
        """
    ).records[0]
    bike_id = bike_row["bike_id"]

    recs = neo4j_svc.recommend_cart_accessories(koszyk_ids=[bike_id], limit=15)
    assert len(recs) > 0
    assert all(r["produkt_id"] != bike_id for r in recs)
    assert all(isinstance(r["srednia_ocena"], float) for r in recs)
    hops = {r["min_kroki"] for r in recs}
    assert 1 in hops and 2 in hops


def test_similar_clients_top_5(neo4j_svc: Neo4jService) -> None:
    similar = neo4j_svc.find_similar_clients(klient_id=1, limit=5)
    assert len(similar) == 5
    assert all(c["klient_id"] != 1 for c in similar)
    scores = [c["wynik_podobienstwa"] for c in similar]
    assert scores == sorted(scores, reverse=True)


def test_similar_clients_by_ratings_only(neo4j_svc: Neo4jService) -> None:
    test_kid = 999002
    try:
        sample = neo4j_svc.driver.execute_query(
            "MATCH (:Klient)-[r:OCENIL]->(p:Produkt) RETURN p.produkt_id AS pid, r.ocena AS ocena LIMIT 1"
        ).records[0]
        neo4j_svc.upsert_client(test_kid, "Oceniajacy", "Tylko", miasto_id=1)
        neo4j_svc.upsert_review("op_test_999002", test_kid, sample["pid"], sample["ocena"], "2026-06-05")

        similar = neo4j_svc.find_similar_clients(klient_id=test_kid, limit=5)
        assert len(similar) > 0
        assert all(c["wspolne_wypozyczenia"] == 0 and c["zblizone_oceny"] >= 1 for c in similar)
    finally:
        neo4j_svc.driver.execute_query("OPTIONAL MATCH (k:Klient {klient_id: $kid}) DETACH DELETE k", kid=test_kid)


def test_nearest_cities_weighted_path(neo4j_svc: Neo4jService) -> None:
    routes = neo4j_svc.find_nearest_cities(start_miasto_id=1, dostepne_miasta_ids=[8], limit=5)
    assert len(routes) == 1
    assert routes[0]["miasto"] == "Gdańsk"
    assert routes[0]["dystans_km"] == 620
    assert routes[0]["trasa"] == ["Kraków", "Katowice", "Łódź", "Gdańsk"]

    by_client = neo4j_svc.find_nearest_cities(klient_id=1, limit=8)
    assert len(by_client) == 8
    assert by_client[0]["dystans_km"] == 0


def test_client_profile_recommendations_and_fallback(neo4j_svc: Neo4jService) -> None:
    recs = neo4j_svc.recommend_for_client_profile(klient_id=1, limit=6)
    assert len(recs) == 6
    assert all(isinstance(r["srednia_ocena"], float) for r in recs)

    fallback_recs = neo4j_svc.recommend_for_client_profile(klient_id=999999, limit=6)
    assert len(fallback_recs) == 6
    assert all(isinstance(r["srednia_ocena"], float) for r in fallback_recs)


def test_regional_category_stats(neo4j_svc: Neo4jService) -> None:
    stats = neo4j_svc.get_regional_category_stats(limit=10)
    assert len(stats) > 0
    assert all(row["liczba_wypozyczen"] > 0 and row["srednia_liczba_dni"] >= 1 for row in stats)


def test_pagerank_gds_and_cleanup(neo4j_svc: Neo4jService) -> None:
    top = neo4j_svc.get_product_pagerank(limit=5)
    assert len(top) == 5
    scores = [r["pagerank"] for r in top]
    assert scores == sorted(scores, reverse=True)

    active_graphs = neo4j_svc.driver.execute_query("CALL gds.graph.list() YIELD graphName RETURN graphName").records
    assert [r["graphName"] for r in active_graphs if r["graphName"].startswith("gearhub_pr_")] == []


def test_idempotent_upserts(neo4j_svc: Neo4jService) -> None:
    test_kid = 999001
    test_pid = 999001
    test_rid = 999001
    test_zid = 999001
    test_oid = "op_test_999001"

    try:
        for _ in range(2):
            neo4j_svc.upsert_client(test_kid, "Test", "Klient", miasto_id=1)
            neo4j_svc.upsert_product(test_pid, "Test Rower", "rowery", czy_akcesorium=False)
            neo4j_svc.upsert_rental(test_rid, test_kid, test_pid, "2026-06-01", 3)
            neo4j_svc.upsert_purchase(test_zid, test_kid, test_pid, "2026-06-02", 1)
            neo4j_svc.upsert_review(test_oid, test_kid, test_pid, 5, "2026-06-03")

        # Aktualizacja miasta i kategorii nie powinna zostawić zdublowanych relacji MIESZKA_W / NALEZY_DO
        neo4j_svc.upsert_client(test_kid, "Test", "Klient", miasto_id=6)
        neo4j_svc.upsert_product(test_pid, "Test Rower", "akcesoria", czy_akcesorium=True)

        counts = neo4j_svc.driver.execute_query(
            """
            MATCH (k:Klient {klient_id: $kid})
            MATCH (p:Produkt {produkt_id: $pid})
            OPTIONAL MATCH (k)-[r1:WYPOZYCZYL {rezerwacja_id: $rid}]->(p)
            OPTIONAL MATCH (k)-[r2:KUPIL {zamowienie_id: $zid}]->(p)
            OPTIONAL MATCH (k)-[r3:OCENIL {opinia_id: $oid}]->(p)
            OPTIONAL MATCH (k)-[:MIESZKA_W]->(m:Miasto)
            OPTIONAL MATCH (p)-[:NALEZY_DO]->(kat:Kategoria)
            RETURN count(DISTINCT k) AS klienci,
                   count(DISTINCT r1) AS wypozyczenia,
                   count(DISTINCT r2) AS zakupy,
                   count(DISTINCT r3) AS oceny,
                   collect(DISTINCT m.miasto_id) AS miasta,
                   collect(DISTINCT kat.kategoria_kod) AS kategorie
            """,
            kid=test_kid,
            pid=test_pid,
            rid=test_rid,
            zid=test_zid,
            oid=test_oid,
        ).records[0]

        assert counts["klienci"] == 1
        assert counts["wypozyczenia"] == 1
        assert counts["zakupy"] == 1
        assert counts["oceny"] == 1
        assert counts["miasta"] == [6]
        assert counts["kategorie"] == ["akcesoria"]
    finally:
        neo4j_svc.driver.execute_query(
            """
            OPTIONAL MATCH (k:Klient {klient_id: $kid})
            OPTIONAL MATCH (p:Produkt {produkt_id: $pid})
            DETACH DELETE k, p
            """,
            kid=test_kid,
            pid=test_pid,
        )


def test_queries_cypher_file_executes_cleanly(neo4j_svc: Neo4jService) -> None:
    queries_path = Path(__file__).resolve().parents[1] / "neo4j" / "queries.cypher"
    raw = queries_path.read_text(encoding="utf-8")
    cleaned = "\n".join(line for line in raw.splitlines() if not line.strip().startswith("//"))
    statements = [s.strip() for s in cleaned.split(";") if s.strip()]
    assert len(statements) == 10  # Q1..Q7 + 3 instrukcje GDS (project, stream, drop)

    params = {
        "produkt_id": 1,
        "klient_id": 1,
        "koszyk_ids": [1, 21],
        "start_miasto_id": 1,
        "dostepne_miasta_ids": [4, 6, 8],
        "limit": 5,
    }
    try:
        for stmt in statements:
            neo4j_svc.driver.execute_query(stmt, **params)
    finally:
        neo4j_svc.driver.execute_query("CALL gds.graph.drop('gearhub_pagerank', false) YIELD graphName")
