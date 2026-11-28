"""Skrypt tworzący schemat SQL i ładujący spójne dane testowe do PostgreSQL."""

from __future__ import annotations

import argparse
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import psycopg

from data.common_data import generate_dataset

ROOT_DIR = Path(__file__).resolve().parent.parent
SQL_DIR = ROOT_DIR / "sql"


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _postgres_dsn() -> str:
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "gearhub")
    user = os.getenv("POSTGRES_USER", "gearhub")
    password = os.getenv("POSTGRES_PASSWORD", "gearhub_secret")
    return f"postgresql://{user}:{password}@{host}:{port}/{db}"


def apply_sql_scripts(conn: psycopg.Connection[Any]) -> None:
    for filename in (
        "00_common_contract.sql",
        "01_schema.sql",
        "02_functions_triggers_views.sql",
    ):
        script = (SQL_DIR / filename).read_text(encoding="utf-8")
        conn.execute(script)

    # Z pliku 03_ wykonujemy wyłącznie definicje indeksów
    idx_script = (SQL_DIR / "03_indexes_and_reports.sql").read_text(encoding="utf-8")
    for stmt in idx_script.split(";"):
        if "CREATE INDEX" in stmt:
            conn.execute(stmt + ";")


def _reset_sequences(conn: psycopg.Connection[Any]) -> None:
    seq_targets = [
        ("miasta", "miasto_id"),
        ("klienci", "klient_id"),
        ("adresy", "adres_id"),
        ("produkty", "produkt_id"),
        ("egzemplarze", "egzemplarz_id"),
        ("rezerwacje", "rezerwacja_id"),
        ("zamowienia", "zamowienie_id"),
        ("pozycje_zamowien", "pozycja_id"),
        ("platnosci", "platnosc_id"),
    ]
    for table, pk in seq_targets:
        conn.execute(
            f"SELECT setval(pg_get_serial_sequence('{table}', '{pk}'), COALESCE((SELECT MAX({pk}) FROM {table}), 1), TRUE)"
        )


def collect_counts(conn: psycopg.Connection[Any]) -> dict[str, int]:
    tables = [
        "miasta",
        "klienci",
        "adresy",
        "produkty",
        "egzemplarze",
        "rezerwacje",
        "zamowienia",
        "pozycje_zamowien",
        "platnosci",
        "outbox_events",
    ]
    counts: dict[str, int] = {}
    for table in tables:
        row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        counts[table] = int(row[0]) if row else 0
    return counts


def seed_sql(clear_existing: bool = False) -> dict[str, int]:
    _load_dotenv(ROOT_DIR / ".env")
    dataset = generate_dataset()
    today_iso = datetime.now(timezone.utc).date().isoformat()
    metody = ["karta", "blik", "przelew", "gotowka"]
    prod_map = {p["produkt_id"]: p for p in dataset["produkty"]}

    with psycopg.connect(_postgres_dsn(), connect_timeout=5) as conn:
        apply_sql_scripts(conn)

        if clear_existing:
            conn.execute(
                """
                TRUNCATE TABLE
                    platnosci, pozycje_zamowien, zamowienia, rezerwacje,
                    egzemplarze, produkty, adresy, klienci, miasta, outbox_events
                RESTART IDENTITY CASCADE
                """
            )

        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO miasta (miasto_id, nazwa) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                [(m["miasto_id"], m["nazwa"]) for m in dataset["miasta"]],
            )
            cur.executemany(
                """
                INSERT INTO klienci (klient_id, imie, nazwisko, email, telefon)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                [
                    (k["klient_id"], k["imie"], k["nazwisko"], k["email"], k["telefon"])
                    for k in dataset["klienci"]
                ],
            )
            cur.executemany(
                """
                INSERT INTO adresy (klient_id, ulica, kod_pocztowy, miasto_id)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                [
                    (k["klient_id"], k["ulica"], k["kod_pocztowy"], k["miasto_id"])
                    for k in dataset["klienci"]
                ],
            )
            cur.executemany(
                """
                INSERT INTO produkty (produkt_id, nazwa, cena_doba, cena_zakupu, czy_akcesorium)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                [
                    (p["produkt_id"], p["nazwa"], p["cena_doba"], p["cena_zakupu"], p["czy_akcesorium"])
                    for p in dataset["produkty"]
                ],
            )
            cur.executemany(
                """
                INSERT INTO egzemplarze (egzemplarz_id, produkt_id, miasto_id, numer_seryjny, stan)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                [
                    (e["egzemplarz_id"], e["produkt_id"], e["miasto_id"], e["numer_seryjny"], e["stan"])
                    for e in dataset["egzemplarze"]
                ],
            )

            # Wybieramy max 12 zakończonych terminowo rezerwacji i oznaczamy jako zaległe zwroty
            overdue_ids = {
                r["rezerwacja_id"]
                for r in sorted(
                    (r for r in dataset["rezerwacje"] if r["data_do"] < today_iso),
                    key=lambda x: x["data_do"],
                    reverse=True,
                )[:12]
            }
            rez_rows: list[tuple[Any, ...]] = []
            pay_rez_rows: list[tuple[Any, ...]] = []
            for idx, r in enumerate(dataset["rezerwacje"]):
                rid = r["rezerwacja_id"]
                if rid in overdue_ids:
                    status = "aktywna"
                    zwrocono_at = None
                elif r["data_do"] < today_iso:
                    status = "zakonczona"
                    zwrocono_at = r["data_do"]
                else:
                    status = "potwierdzona"
                    zwrocono_at = None
                rez_rows.append(
                    (rid, r["egzemplarz_id"], r["klient_id"], r["data_od"], r["data_do"], status, zwrocono_at)
                )
                kwota = round(r["liczba_dni"] * prod_map[r["produkt_id"]]["cena_doba"], 2)
                pay_rez_rows.append((rid, kwota, metody[idx % len(metody)], "oplacona", r["data_od"]))

            cur.executemany(
                """
                INSERT INTO rezerwacje (rezerwacja_id, egzemplarz_id, klient_id, data_od, data_do, status, zwrocono_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                rez_rows,
            )

            # Zamówienia + pozycje (tymczasowo wyłączamy wyzwalacz sprawdzający stan przy bulk seedzie)
            cur.executemany(
                """
                INSERT INTO zamowienia (zamowienie_id, klient_id, data_zamowienia, status)
                VALUES (%s, %s, %s, 'oplacone')
                ON CONFLICT DO NOTHING
                """,
                [(z["zamowienie_id"], z["klient_id"], z["data"]) for z in dataset["zamowienia"]],
            )
            cur.executemany(
                """
                INSERT INTO pozycje_zamowien (zamowienie_id, egzemplarz_id, ilosc, cena_jednostkowa)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                [
                    (z["zamowienie_id"], z["egzemplarz_id"], z["ilosc"], prod_map[z["produkt_id"]]["cena_zakupu"])
                    for z in dataset["zamowienia"]
                ],
            )

            pay_ord_rows = [
                (
                    z["zamowienie_id"],
                    prod_map[z["produkt_id"]]["cena_zakupu"],
                    metody[(idx + 1) % len(metody)],
                    "oplacona",
                    z["data"],
                )
                for idx, z in enumerate(dataset["zamowienia"])
            ]
            cur.executemany(
                """
                INSERT INTO platnosci (rezerwacja_id, kwota, metoda, status, oplacono_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                pay_rez_rows,
            )
            cur.executemany(
                """
                INSERT INTO platnosci (zamowienie_id, kwota, metoda, status, oplacono_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                pay_ord_rows,
            )

        # Wpisy wygenerowane przez wyzwalacze podczas seedowania są już załadowane przez seed_neo4j
        conn.execute(
            """
            UPDATE outbox_events
            SET synced_neo4j = TRUE,
                synced_mongo = TRUE
            WHERE synced_neo4j = FALSE OR synced_mongo = FALSE
            """
        )
        _reset_sequences(conn)
        conn.commit()
        conn.execute("ANALYZE")
        conn.commit()
        return collect_counts(conn)


def main() -> None:
    parser = argparse.ArgumentParser(description="Zasilenie PostgreSQL schematem i danymi GearHub.")
    parser.add_argument("--clear", action="store_true", help="Wyczyść istniejące dane przed załadowaniem.")
    args = parser.parse_args()

    counts = seed_sql(clear_existing=args.clear)
    print("Stan bazy PostgreSQL:")
    for key, val in counts.items():
        print(f"  {key}: {val}")


if __name__ == "__main__":
    main()
