"""Skrypt zakładający schemat $jsonSchema, indeksy i ładujący spójne dane do MongoDB."""

from __future__ import annotations

import argparse
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pymongo import MongoClient, ReplaceOne

from data.common_data import generate_dataset
from mongo.schema_and_indexes import apply_mongo_schema_and_indexes

ROOT_DIR = Path(__file__).resolve().parent.parent
_ALT_COLORS: list[str] = ["czarny", "niebieski", "czerwony", "szary", "zielony", "grafitowy"]


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _mongo_uri_and_db() -> tuple[str, str]:
    db = os.getenv("MONGO_DB", "gearhub")
    explicit_uri = os.getenv("MONGO_URI")
    if explicit_uri:
        return explicit_uri, db

    host = os.getenv("MONGO_HOST", "localhost")
    port = os.getenv("MONGO_PORT", "27017")
    user = os.getenv("MONGO_USER", "gearhub")
    password = os.getenv("MONGO_PASSWORD", "gearhub_secret")
    if user and password:
        return f"mongodb://{user}:{password}@{host}:{port}/{db}?authSource=admin", db
    return f"mongodb://{host}:{port}/{db}", db


def _build_mongo_product_doc(prod: dict[str, Any]) -> dict[str, Any]:
    pid = int(prod["produkt_id"])
    warianty = [dict(w) for w in prod["warianty"]]
    zdjecia = list(prod["zdjecia"])

    # Dla produktów głównych dodajemy drugi wariant kolorystyczny i drugie zdjęcie,
    # nie naruszając deterministycznego stanu RNG w common_data.py.
    if not prod["czy_akcesorium"] and warianty:
        base_variant = warianty[0]
        alt_color = next((c for c in _ALT_COLORS if c != base_variant["kolor"]), "grafitowy")
        warianty.append({"rozmiar": base_variant["rozmiar"], "kolor": alt_color})
        zdjecia.append(f"https://cdn.gearhub.local/img/{pid}_2.jpg")

    return {
        "sql_id": pid,
        "nazwa": prod["nazwa"],
        "kategoria_kod": prod["kategoria_kod"],
        "czy_akcesorium": bool(prod["czy_akcesorium"]),
        "opis": prod["opis"],
        "parametry": dict(prod["parametry"]),
        "warianty": warianty,
        "zdjecia": zdjecia,
    }


def _bulk_upsert(collection: Any, ops: list[ReplaceOne], batch_size: int = 2500) -> None:
    for start in range(0, len(ops), batch_size):
        chunk = ops[start : start + batch_size]
        if chunk:
            collection.bulk_write(chunk, ordered=False)


def collect_counts(db: Any) -> dict[str, int]:
    return {
        "produkty": int(db.produkty.count_documents({})),
        "opinie": int(db.opinie.count_documents({})),
        "zdarzenia": int(db.zdarzenia.count_documents({})),
    }


def seed_mongo(clear_existing: bool = False) -> dict[str, int]:
    _load_dotenv(ROOT_DIR / ".env")
    uri, db_name = _mongo_uri_and_db()
    dataset = generate_dataset()

    with MongoClient(uri, serverSelectionTimeoutMS=5000) as client:
        db = client[db_name]

        if clear_existing:
            db.produkty.delete_many({})
            db.opinie.delete_many({})
            db.zdarzenia.delete_many({})

        apply_mongo_schema_and_indexes(db)

        product_ops = [
            ReplaceOne(
                {"sql_id": int(p["produkt_id"])},
                _build_mongo_product_doc(p),
                upsert=True,
            )
            for p in dataset["produkty"]
        ]
        _bulk_upsert(db.produkty, product_ops)

        review_ops = [
            ReplaceOne(
                {"opinia_id": op["opinia_id"]},
                {
                    "opinia_id": op["opinia_id"],
                    "klient_id": int(op["klient_id"]),
                    "produkt_id": int(op["produkt_id"]),
                    "ocena": int(op["ocena"]),
                    "tresc": op["tresc"],
                    "data": str(op["data"]),
                    "synced_neo4j": bool(op.get("synced_neo4j", True)),
                },
                upsert=True,
            )
            for op in dataset["opinie"]
        ]
        _bulk_upsert(db.opinie, review_ops)

        event_ops: list[ReplaceOne] = []
        for idx, ev in enumerate(dataset["zdarzenia"], start=1):
            ts = ev["timestamp"]
            if isinstance(ts, str):
                ts = datetime.fromisoformat(ts)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            doc: dict[str, Any] = {
                "seed_id": idx,
                "klient_id": int(ev["klient_id"]),
                "typ": ev["typ"],
                "timestamp": ts,
            }
            if ev.get("produkt_id") is not None:
                doc["produkt_id"] = int(ev["produkt_id"])
            if ev.get("kategoria_kod") is not None:
                doc["kategoria_kod"] = ev["kategoria_kod"]
            if ev.get("fraza") is not None:
                doc["fraza"] = ev["fraza"]
            event_ops.append(ReplaceOne({"seed_id": idx}, doc, upsert=True))
        _bulk_upsert(db.zdarzenia, event_ops)

        return collect_counts(db)


def main() -> None:
    parser = argparse.ArgumentParser(description="Zasilenie MongoDB schematem, indeksami i danymi GearHub.")
    parser.add_argument("--clear", action="store_true", help="Wyczyść kolekcje przed załadowaniem danych.")
    args = parser.parse_args()

    counts = seed_mongo(clear_existing=args.clear)
    print("Stan bazy MongoDB:")
    for key, val in counts.items():
        print(f"  {key}: {val}")


if __name__ == "__main__":
    main()
