"""Skrypt zasilający bazę grafową Neo4j spójnymi danymi testowymi (idempotentnie przez MERGE)."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from neo4j import Driver, GraphDatabase

from data.common_data import generate_dataset

ROOT_DIR = Path(__file__).resolve().parent.parent
CONSTRAINTS_PATH = ROOT_DIR / "neo4j" / "constraints.cypher"


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _split_cypher_statements(script: str) -> list[str]:
    cleaned_lines = [
        line for line in script.splitlines() if not line.strip().startswith("//")
    ]
    cleaned = "\n".join(cleaned_lines)
    return [stmt.strip() for stmt in cleaned.split(";") if stmt.strip()]


def _run_batches(driver: Driver, query: str, rows: list[dict[str, Any]], batch_size: int = 500) -> None:
    for start in range(0, len(rows), batch_size):
        chunk = rows[start : start + batch_size]
        driver.execute_query(query, rows=chunk)


def apply_constraints(driver: Driver) -> None:
    script = CONSTRAINTS_PATH.read_text(encoding="utf-8")
    for stmt in _split_cypher_statements(script):
        driver.execute_query(stmt)


def seed_neo4j(clear_existing: bool = False) -> dict[str, int]:
    _load_dotenv(ROOT_DIR / ".env")
    uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD", "gearhub_secret")

    dataset = generate_dataset()
    driver = GraphDatabase.driver(uri, auth=(user, password))

    try:
        driver.verify_connectivity()
        if clear_existing:
            driver.execute_query("MATCH (n) DETACH DELETE n")

        apply_constraints(driver)

        # 1. Miasta i połączenia między miastami
        _run_batches(
            driver,
            """
            UNWIND $rows AS row
            MERGE (m:Miasto {miasto_id: row.miasto_id})
            SET m.nazwa = row.nazwa
            """,
            dataset["miasta"],
        )
        _run_batches(
            driver,
            """
            UNWIND $rows AS row
            MATCH (m1:Miasto {miasto_id: row.od_id})
            MATCH (m2:Miasto {miasto_id: row.do_id})
            MERGE (m1)-[r:POLACZENIE]->(m2)
            SET r.km = row.km
            """,
            dataset["polaczenia_miast"],
        )

        # 2. Kategorie i produkty
        _run_batches(
            driver,
            """
            UNWIND $rows AS row
            MERGE (kat:Kategoria {kategoria_kod: row.kategoria_kod})
            SET kat.nazwa = row.nazwa
            """,
            dataset["kategorie"],
        )
        _run_batches(
            driver,
            """
            UNWIND $rows AS row
            MERGE (p:Produkt {produkt_id: row.produkt_id})
            SET p.nazwa = row.nazwa,
                p.czy_akcesorium = row.czy_akcesorium
            WITH p, row
            MATCH (kat:Kategoria {kategoria_kod: row.kategoria_kod})
            MERGE (p)-[:NALEZY_DO]->(kat)
            """,
            dataset["produkty"],
        )

        # 3. Kompatybilność akcesoriów (PASUJE_DO: akcesorium -> produkt/akcesorium)
        _run_batches(
            driver,
            """
            UNWIND $rows AS row
            MATCH (akc:Produkt {produkt_id: row.akcesorium_id})
            MATCH (cel:Produkt {produkt_id: row.cel_id})
            MERGE (akc)-[r:PASUJE_DO]->(cel)
            SET r.typ_kompatybilnosci = row.typ_kompatybilnosci
            """,
            dataset["kompatybilnosci"],
        )

        # 4. Klienci i miasto zamieszkania
        _run_batches(
            driver,
            """
            UNWIND $rows AS row
            MERGE (k:Klient {klient_id: row.klient_id})
            SET k.imie = row.imie,
                k.nazwisko = row.nazwisko
            WITH k, row
            MATCH (m:Miasto {miasto_id: row.miasto_id})
            MERGE (k)-[:MIESZKA_W]->(m)
            """,
            dataset["klienci"],
        )

        # 5. Relacje wypożyczeń, zakupów i ocen (idempotentne dzięki unikalnym ID relacji)
        _run_batches(
            driver,
            """
            UNWIND $rows AS row
            MATCH (k:Klient {klient_id: row.klient_id})
            MATCH (p:Produkt {produkt_id: row.produkt_id})
            MERGE (k)-[r:WYPOZYCZYL {rezerwacja_id: row.rezerwacja_id}]->(p)
            SET r.data = date(row.data),
                r.liczba_dni = row.liczba_dni
            """,
            dataset["rezerwacje"],
        )
        _run_batches(
            driver,
            """
            UNWIND $rows AS row
            MATCH (k:Klient {klient_id: row.klient_id})
            MATCH (p:Produkt {produkt_id: row.produkt_id})
            MERGE (k)-[r:KUPIL {zamowienie_id: row.zamowienie_id}]->(p)
            SET r.data = date(row.data),
                r.ilosc = row.ilosc
            """,
            dataset["zamowienia"],
        )
        _run_batches(
            driver,
            """
            UNWIND $rows AS row
            MATCH (k:Klient {klient_id: row.klient_id})
            MATCH (p:Produkt {produkt_id: row.produkt_id})
            MERGE (k)-[r:OCENIL {opinia_id: row.opinia_id}]->(p)
            SET r.ocena = row.ocena,
                r.data = date(row.data)
            """,
            dataset["opinie"],
        )

        return collect_counts(driver)
    finally:
        driver.close()


def collect_counts(driver: Driver) -> dict[str, int]:
    counts: dict[str, int] = {}
    node_res = driver.execute_query(
        """
        MATCH (n)
        UNWIND labels(n) AS label
        RETURN label, count(*) AS cnt
        ORDER BY label
        """
    )
    for rec in node_res.records:
        counts[f"node:{rec['label']}"] = rec["cnt"]

    rel_res = driver.execute_query(
        """
        MATCH ()-[r]->()
        RETURN type(r) AS rel_type, count(*) AS cnt
        ORDER BY rel_type
        """
    )
    for rec in rel_res.records:
        counts[f"rel:{rec['rel_type']}"] = rec["cnt"]
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Zasilenie Neo4j danymi testowymi GearHub.")
    parser.add_argument("--clear", action="store_true", help="Wyczyść istniejący graf przed załadowaniem.")
    args = parser.parse_args()

    counts = seed_neo4j(clear_existing=args.clear)
    print("Stan grafu Neo4j:")
    for key, val in counts.items():
        print(f"  {key}: {val}")


if __name__ == "__main__":
    main()
