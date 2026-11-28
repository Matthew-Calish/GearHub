"""Serwis obsługi bazy grafowej Neo4j (zapytania rekomendacyjne, ścieżkowe i zapisy MERGE)."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from neo4j import Driver, GraphDatabase

from app.config import Settings, get_settings

_QUERY_ALSO_RENTED = """
MATCH (target:Produkt {produkt_id: $produkt_id})<-[:WYPOZYCZYL]-(inny:Klient)-[:WYPOZYCZYL]->(rek:Produkt)
WHERE rek.produkt_id <> target.produkt_id
  AND ($klient_id IS NULL OR (inny.klient_id <> $klient_id AND NOT EXISTS {
      MATCH (:Klient {klient_id: $klient_id})-[:WYPOZYCZYL|KUPIL]->(rek)
  }))
WITH rek, count(DISTINCT inny) AS wspolni_klienci
OPTIONAL MATCH (rek)-[:NALEZY_DO]->(kat:Kategoria)
OPTIONAL MATCH (:Klient)-[oc:OCENIL]->(rek)
RETURN rek.produkt_id AS produkt_id,
       rek.nazwa AS nazwa,
       rek.czy_akcesorium AS czy_akcesorium,
       kat.kategoria_kod AS kategoria_kod,
       wspolni_klienci,
       coalesce(round(avg(oc.ocena), 2), 0.0) AS srednia_ocena
ORDER BY wspolni_klienci DESC, srednia_ocena DESC, produkt_id ASC
LIMIT $limit
"""

_QUERY_ALSO_BOUGHT = """
MATCH (target:Produkt {produkt_id: $produkt_id})<-[r_src:KUPIL|WYPOZYCZYL]-(inny:Klient)-[:KUPIL]->(rek:Produkt)
WHERE rek.produkt_id <> target.produkt_id
  AND ($klient_id IS NULL OR (inny.klient_id <> $klient_id AND NOT EXISTS {
      MATCH (:Klient {klient_id: $klient_id})-[:WYPOZYCZYL|KUPIL]->(rek)
  }))
WITH rek,
     count(DISTINCT CASE WHEN type(r_src) = 'KUPIL' THEN inny END) AS wspolni_kupujacy,
     count(DISTINCT inny) AS wspolni_klienci
OPTIONAL MATCH (rek)-[:NALEZY_DO]->(kat:Kategoria)
OPTIONAL MATCH (:Klient)-[oc:OCENIL]->(rek)
RETURN rek.produkt_id AS produkt_id,
       rek.nazwa AS nazwa,
       rek.czy_akcesorium AS czy_akcesorium,
       kat.kategoria_kod AS kategoria_kod,
       wspolni_kupujacy,
       wspolni_klienci,
       coalesce(round(avg(oc.ocena), 2), 0.0) AS srednia_ocena
ORDER BY wspolni_kupujacy DESC, wspolni_klienci DESC, produkt_id ASC
LIMIT $limit
"""

_QUERY_CART_ACCESSORIES = """
MATCH path = (akc:Produkt {czy_akcesorium: true})-[:PASUJE_DO*1..2]->(w_koszyku:Produkt)
WHERE w_koszyku.produkt_id IN $koszyk_ids
  AND NOT akc.produkt_id IN $koszyk_ids
WITH akc, path, w_koszyku
ORDER BY length(path) ASC
WITH akc,
     min(length(path)) AS min_kroki,
     count(DISTINCT w_koszyku) AS dopasowane_w_koszyku,
     head(collect([n IN nodes(path) | n.nazwa])) AS sciezka_kompatybilnosci
OPTIONAL MATCH (:Klient)-[oc:OCENIL]->(akc)
RETURN akc.produkt_id AS produkt_id,
       akc.nazwa AS nazwa,
       min_kroki,
       dopasowane_w_koszyku,
       sciezka_kompatybilnosci,
       coalesce(round(avg(oc.ocena), 2), 0.0) AS srednia_ocena
ORDER BY min_kroki ASC, dopasowane_w_koszyku DESC, srednia_ocena DESC, produkt_id ASC
LIMIT $limit
"""

_QUERY_SIMILAR_CLIENTS = """
MATCH (ja:Klient {klient_id: $klient_id}), (inny:Klient)
WHERE inny.klient_id <> ja.klient_id
  AND (
      EXISTS { MATCH (ja)-[:WYPOZYCZYL]->(:Produkt)<-[:WYPOZYCZYL]-(inny) }
      OR EXISTS {
          MATCH (ja)-[o1:OCENIL]->(:Produkt)<-[o2:OCENIL]-(inny)
          WHERE abs(o1.ocena - o2.ocena) <= 1
      }
  )
OPTIONAL MATCH (ja)-[:WYPOZYCZYL]->(p:Produkt)<-[:WYPOZYCZYL]-(inny)
WITH ja, inny, count(DISTINCT p) AS wspolne_wypozyczenia
OPTIONAL MATCH (ja)-[o1:OCENIL]->(op:Produkt)<-[o2:OCENIL]-(inny)
WHERE abs(o1.ocena - o2.ocena) <= 1
WITH inny,
     wspolne_wypozyczenia,
     count(DISTINCT op) AS zblizone_oceny,
     (wspolne_wypozyczenia * 2 + count(DISTINCT op)) AS wynik_podobienstwa
WHERE wynik_podobienstwa > 0
OPTIONAL MATCH (inny)-[:MIESZKA_W]->(m:Miasto)
RETURN inny.klient_id AS klient_id,
       inny.imie + ' ' + inny.nazwisko AS klient,
       m.nazwa AS miasto,
       wspolne_wypozyczenia,
       zblizone_oceny,
       wynik_podobienstwa
ORDER BY wynik_podobienstwa DESC, wspolne_wypozyczenia DESC, klient_id ASC
LIMIT $limit
"""

_QUERY_NEAREST_CITIES = """
MATCH (start:Miasto)
WHERE ($start_miasto_id IS NOT NULL AND start.miasto_id = $start_miasto_id)
   OR ($start_miasto_id IS NULL AND EXISTS {
          MATCH (:Klient {klient_id: $klient_id})-[:MIESZKA_W]->(start)
      })
MATCH path = (start)-[:POLACZENIE*0..8]-(cel:Miasto)
WHERE ($dostepne_miasta_ids IS NULL OR cel.miasto_id IN $dostepne_miasta_ids)
  AND ALL(m IN nodes(path) WHERE single(x IN nodes(path) WHERE x = m))
WITH cel,
     path,
     reduce(dystans = 0, r IN relationships(path) | dystans + r.km) AS suma_km
ORDER BY suma_km ASC, length(path) ASC
WITH cel, head(collect({
    dystans_km: suma_km,
    liczba_skokow: length(path),
    trasa: [m IN nodes(path) | m.nazwa]
})) AS najlepsza
RETURN cel.miasto_id AS miasto_id,
       cel.nazwa AS miasto,
       najlepsza.dystans_km AS dystans_km,
       najlepsza.liczba_skokow AS liczba_skokow,
       najlepsza.trasa AS trasa
ORDER BY dystans_km ASC, liczba_skokow ASC, miasto_id ASC
LIMIT $limit
"""

_QUERY_CLIENT_PROFILE_RECS = """
MATCH (ja:Klient {klient_id: $klient_id})-[:WYPOZYCZYL]->(p:Produkt)<-[:WYPOZYCZYL]-(inny:Klient)
WHERE inny.klient_id <> ja.klient_id
WITH ja, inny, count(DISTINCT p) AS wspolne
ORDER BY wspolne DESC
LIMIT 10
MATCH (inny)-[:WYPOZYCZYL|KUPIL]->(rek:Produkt)
WHERE NOT EXISTS {
    MATCH (ja)-[:WYPOZYCZYL|KUPIL]->(rek)
}
WITH rek, sum(wspolne) AS punkty_dopasowania, count(DISTINCT inny) AS polecajacy_klienci
OPTIONAL MATCH (rek)-[:NALEZY_DO]->(kat:Kategoria)
OPTIONAL MATCH (:Klient)-[oc:OCENIL]->(rek)
RETURN rek.produkt_id AS produkt_id,
       rek.nazwa AS nazwa,
       rek.czy_akcesorium AS czy_akcesorium,
       kat.kategoria_kod AS kategoria_kod,
       punkty_dopasowania,
       polecajacy_klienci,
       coalesce(round(avg(oc.ocena), 2), 0.0) AS srednia_ocena
ORDER BY punkty_dopasowania DESC, srednia_ocena DESC, produkt_id ASC
LIMIT $limit
"""

_QUERY_CLIENT_PROFILE_FALLBACK = """
MATCH (rek:Produkt)
WHERE NOT EXISTS {
    MATCH (:Klient {klient_id: $klient_id})-[:WYPOZYCZYL|KUPIL]->(rek)
}
OPTIONAL MATCH (rek)-[:NALEZY_DO]->(kat:Kategoria)
OPTIONAL MATCH (k:Klient)-[:WYPOZYCZYL|KUPIL]->(rek)
WITH rek, kat, count(DISTINCT k) AS polecajacy_klienci
OPTIONAL MATCH (:Klient)-[oc:OCENIL]->(rek)
RETURN rek.produkt_id AS produkt_id,
       rek.nazwa AS nazwa,
       rek.czy_akcesorium AS czy_akcesorium,
       kat.kategoria_kod AS kategoria_kod,
       0 AS punkty_dopasowania,
       polecajacy_klienci,
       coalesce(round(avg(oc.ocena), 2), 0.0) AS srednia_ocena
ORDER BY polecajacy_klienci DESC, srednia_ocena DESC, produkt_id ASC
LIMIT $limit
"""

_QUERY_REGIONAL_STATS = """
MATCH (m:Miasto)<-[:MIESZKA_W]-(k:Klient)-[r:WYPOZYCZYL]->(p:Produkt)-[:NALEZY_DO]->(kat:Kategoria)
OPTIONAL MATCH (k)-[:WYPOZYCZYL|KUPIL]->(akc:Produkt {czy_akcesorium: true})-[:PASUJE_DO*1..2]->(p)
WITH m, kat, r, p, k, count(DISTINCT akc) AS dobrane_akcesoria
RETURN m.nazwa AS miasto,
       kat.kategoria_kod AS kategoria_kod,
       kat.nazwa AS kategoria,
       count(r) AS liczba_wypozyczen,
       round(avg(r.liczba_dni), 2) AS srednia_liczba_dni,
       sum(r.liczba_dni) AS lacznie_dni,
       sum(CASE WHEN dobrane_akcesoria > 0 THEN 1 ELSE 0 END) AS wypozyczenia_z_akcesorium
ORDER BY liczba_wypozyczen DESC, miasto ASC, kategoria_kod ASC
LIMIT $limit
"""


class Neo4jService:
    """Warstwa dostępu do grafu rekomendacji, kompatybilności i tras w Neo4j."""

    def __init__(self, driver: Driver) -> None:
        self.driver = driver

    def close(self) -> None:
        self.driver.close()

    def __enter__(self) -> Neo4jService:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def ping(self) -> bool:
        self.driver.verify_connectivity()
        return True

    def _run_read(self, query: str, **params: Any) -> list[dict[str, Any]]:
        result = self.driver.execute_query(query, **params)
        return [record.data() for record in result.records]

    def recommend_also_rented(
        self, produkt_id: int, klient_id: int | None = None, limit: int = 5
    ) -> list[dict[str, Any]]:
        return self._run_read(
            _QUERY_ALSO_RENTED, produkt_id=produkt_id, klient_id=klient_id, limit=limit
        )

    def recommend_also_bought(
        self, produkt_id: int, klient_id: int | None = None, limit: int = 5
    ) -> list[dict[str, Any]]:
        return self._run_read(
            _QUERY_ALSO_BOUGHT, produkt_id=produkt_id, klient_id=klient_id, limit=limit
        )

    def recommend_cart_accessories(
        self, koszyk_ids: list[int], limit: int = 10
    ) -> list[dict[str, Any]]:
        if not koszyk_ids:
            return []
        return self._run_read(_QUERY_CART_ACCESSORIES, koszyk_ids=koszyk_ids, limit=limit)

    def find_similar_clients(self, klient_id: int, limit: int = 5) -> list[dict[str, Any]]:
        return self._run_read(_QUERY_SIMILAR_CLIENTS, klient_id=klient_id, limit=limit)

    def find_nearest_cities(
        self,
        klient_id: int | None = None,
        start_miasto_id: int | None = None,
        dostepne_miasta_ids: list[int] | None = None,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        if klient_id is None and start_miasto_id is None:
            raise ValueError("Wymagany jest klient_id lub start_miasto_id.")
        if dostepne_miasta_ids is not None and len(dostepne_miasta_ids) == 0:
            return []
        return self._run_read(
            _QUERY_NEAREST_CITIES,
            klient_id=klient_id,
            start_miasto_id=start_miasto_id,
            dostepne_miasta_ids=dostepne_miasta_ids,
            limit=limit,
        )

    def recommend_for_client_profile(
        self, klient_id: int, limit: int = 6
    ) -> list[dict[str, Any]]:
        rows = self._run_read(_QUERY_CLIENT_PROFILE_RECS, klient_id=klient_id, limit=limit)
        if rows:
            return rows
        return self._run_read(_QUERY_CLIENT_PROFILE_FALLBACK, klient_id=klient_id, limit=limit)

    def get_regional_category_stats(self, limit: int = 20) -> list[dict[str, Any]]:
        return self._run_read(_QUERY_REGIONAL_STATS, limit=limit)

    def get_product_pagerank(self, limit: int = 10) -> list[dict[str, Any]]:
        graph_name = f"gearhub_pr_{uuid4().hex[:8]}"
        self.driver.execute_query(
            """
            CALL gds.graph.project(
                $graph_name,
                ['Klient', 'Produkt'],
                {
                    WYPOZYCZYL: {orientation: 'UNDIRECTED'},
                    KUPIL: {orientation: 'UNDIRECTED'},
                    PASUJE_DO: {orientation: 'NATURAL'}
                }
            )
            """,
            graph_name=graph_name,
        )
        try:
            return self._run_read(
                """
                CALL gds.pageRank.stream($graph_name, {maxIterations: 20, dampingFactor: 0.85})
                YIELD nodeId, score
                WITH gds.util.asNode(nodeId) AS node, score
                WHERE node:Produkt
                OPTIONAL MATCH (node)-[:NALEZY_DO]->(kat:Kategoria)
                RETURN node.produkt_id AS produkt_id,
                       node.nazwa AS nazwa,
                       node.czy_akcesorium AS czy_akcesorium,
                       kat.kategoria_kod AS kategoria_kod,
                       round(score, 4) AS pagerank
                ORDER BY pagerank DESC, produkt_id ASC
                LIMIT $limit
                """,
                graph_name=graph_name,
                limit=limit,
            )
        finally:
            self.driver.execute_query(
                "CALL gds.graph.drop($graph_name, false) YIELD graphName",
                graph_name=graph_name,
            )

    def upsert_client(
        self, klient_id: int, imie: str, nazwisko: str, miasto_id: int | None = None
    ) -> None:
        self.driver.execute_query(
            """
            MERGE (k:Klient {klient_id: $klient_id})
            SET k.imie = $imie,
                k.nazwisko = $nazwisko
            WITH k
            OPTIONAL MATCH (m:Miasto {miasto_id: $miasto_id})
            WITH k, m
            OPTIONAL MATCH (k)-[old_r:MIESZKA_W]->(old_m:Miasto)
            WHERE m IS NOT NULL AND old_m.miasto_id <> m.miasto_id
            DELETE old_r
            WITH DISTINCT k, m
            FOREACH (_ IN CASE WHEN m IS NULL THEN [] ELSE [1] END |
                MERGE (k)-[:MIESZKA_W]->(m)
            )
            """,
            klient_id=klient_id,
            imie=imie,
            nazwisko=nazwisko,
            miasto_id=miasto_id,
        )

    def upsert_product(
        self, produkt_id: int, nazwa: str, kategoria_kod: str, czy_akcesorium: bool = False
    ) -> None:
        self.driver.execute_query(
            """
            MERGE (p:Produkt {produkt_id: $produkt_id})
            SET p.nazwa = $nazwa,
                p.czy_akcesorium = $czy_akcesorium
            WITH p
            OPTIONAL MATCH (p)-[old_r:NALEZY_DO]->(old_kat:Kategoria)
            WHERE old_kat.kategoria_kod <> $kategoria_kod
            DELETE old_r
            WITH DISTINCT p
            MERGE (kat:Kategoria {kategoria_kod: $kategoria_kod})
            ON CREATE SET kat.nazwa = $kategoria_kod
            MERGE (p)-[:NALEZY_DO]->(kat)
            """,
            produkt_id=produkt_id,
            nazwa=nazwa,
            kategoria_kod=kategoria_kod,
            czy_akcesorium=czy_akcesorium,
        )

    def upsert_rental(
        self, rezerwacja_id: int, klient_id: int, produkt_id: int, data: str, liczba_dni: int
    ) -> None:
        self.driver.execute_query(
            """
            MERGE (k:Klient {klient_id: $klient_id})
            MERGE (p:Produkt {produkt_id: $produkt_id})
            MERGE (k)-[r:WYPOZYCZYL {rezerwacja_id: $rezerwacja_id}]->(p)
            SET r.data = date($data),
                r.liczba_dni = $liczba_dni
            """,
            rezerwacja_id=rezerwacja_id,
            klient_id=klient_id,
            produkt_id=produkt_id,
            data=data,
            liczba_dni=liczba_dni,
        )

    def upsert_purchase(
        self, zamowienie_id: int, klient_id: int, produkt_id: int, data: str, ilosc: int = 1
    ) -> None:
        self.driver.execute_query(
            """
            MERGE (k:Klient {klient_id: $klient_id})
            MERGE (p:Produkt {produkt_id: $produkt_id})
            MERGE (k)-[r:KUPIL {zamowienie_id: $zamowienie_id}]->(p)
            SET r.data = date($data),
                r.ilosc = $ilosc
            """,
            zamowienie_id=zamowienie_id,
            klient_id=klient_id,
            produkt_id=produkt_id,
            data=data,
            ilosc=ilosc,
        )

    def upsert_review(
        self, opinia_id: str, klient_id: int, produkt_id: int, ocena: int, data: str
    ) -> None:
        self.driver.execute_query(
            """
            MERGE (k:Klient {klient_id: $klient_id})
            MERGE (p:Produkt {produkt_id: $produkt_id})
            MERGE (k)-[r:OCENIL {opinia_id: $opinia_id}]->(p)
            SET r.ocena = $ocena,
                r.data = date($data)
            """,
            opinia_id=opinia_id,
            klient_id=klient_id,
            produkt_id=produkt_id,
            ocena=ocena,
            data=data,
        )


def create_neo4j_service(settings: Settings | None = None) -> Neo4jService:
    cfg = settings or get_settings()
    driver = GraphDatabase.driver(
        cfg.neo4j_uri,
        auth=(cfg.neo4j_user, cfg.neo4j_password),
        connection_timeout=3.0,
        max_transaction_retry_time=2.0,
    )
    return Neo4jService(driver)
