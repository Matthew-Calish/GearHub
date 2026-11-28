"""Definicja walidacji $jsonSchema oraz indeksów MongoDB dla GearHub."""

from __future__ import annotations

from typing import Any

from pymongo import ASCENDING, DESCENDING, TEXT
from pymongo.database import Database
from pymongo.errors import CollectionInvalid

ZDARZENIA_TTL_SECONDS = 90 * 24 * 3600  # 7 776 000 s (90 dni)

PRODUKTY_JSON_SCHEMA: dict[str, Any] = {
    "bsonType": "object",
    "required": [
        "sql_id",
        "nazwa",
        "kategoria_kod",
        "czy_akcesorium",
        "opis",
        "parametry",
        "warianty",
        "zdjecia",
    ],
    "properties": {
        "sql_id": {"bsonType": ["int", "long"], "minimum": 1},
        "nazwa": {"bsonType": "string", "minLength": 2},
        "kategoria_kod": {
            "enum": ["rowery", "narty", "namioty", "kajaki", "akcesoria"]
        },
        "czy_akcesorium": {"bsonType": "bool"},
        "opis": {"bsonType": "string", "minLength": 5},
        "parametry": {"bsonType": "object", "minProperties": 1},
        "warianty": {
            "bsonType": "array",
            "minItems": 1,
            "items": {
                "bsonType": "object",
                "required": ["rozmiar", "kolor"],
                "properties": {
                    "rozmiar": {"bsonType": "string", "minLength": 1},
                    "kolor": {"bsonType": "string", "minLength": 1},
                },
            },
        },
        "zdjecia": {
            "bsonType": "array",
            "minItems": 1,
            "items": {"bsonType": "string", "minLength": 1},
        },
    },
}


def _ensure_collection_with_validator(
    db: Database[Any],
    name: str,
    validator: dict[str, Any] | None = None,
) -> None:
    existing = set(db.list_collection_names())
    if name not in existing:
        try:
            if validator is not None:
                db.create_collection(
                    name,
                    validator=validator,
                    validationLevel="strict",
                    validationAction="error",
                )
            else:
                db.create_collection(name)
            return
        except CollectionInvalid:
            pass

    if validator is not None:
        db.command(
            {
                "collMod": name,
                "validator": validator,
                "validationLevel": "strict",
                "validationAction": "error",
            }
        )


def apply_mongo_schema_and_indexes(db: Database[Any]) -> dict[str, list[str]]:
    """Idempotentnie zakłada walidację $jsonSchema oraz indeksy na 3 kolekcjach."""
    _ensure_collection_with_validator(
        db,
        "produkty",
        validator={"$jsonSchema": PRODUKTY_JSON_SCHEMA},
    )
    _ensure_collection_with_validator(db, "opinie")
    _ensure_collection_with_validator(db, "zdarzenia")

    idx_produkty = [
        db.produkty.create_index(
            [("sql_id", ASCENDING)],
            name="idx_produkty_sql_id_unique",
            unique=True,
        ),
        db.produkty.create_index(
            [("kategoria_kod", ASCENDING), ("czy_akcesorium", ASCENDING)],
            name="idx_produkty_kategoria_akcesorium",
        ),
        db.produkty.create_index(
            [("nazwa", TEXT), ("opis", TEXT), ("kategoria_kod", TEXT)],
            name="idx_produkty_text",
            default_language="none",
            weights={"nazwa": 10, "kategoria_kod": 5, "opis": 2},
        ),
    ]

    idx_opinie = [
        db.opinie.create_index(
            [("opinia_id", ASCENDING)],
            name="idx_opinie_id_unique",
            unique=True,
        ),
        db.opinie.create_index(
            [("produkt_id", ASCENDING), ("data", DESCENDING)],
            name="idx_opinie_produkt_data",
        ),
        db.opinie.create_index(
            [("synced_neo4j", ASCENDING)],
            name="idx_opinie_synced_neo4j",
        ),
    ]

    idx_zdarzenia = [
        db.zdarzenia.create_index(
            [("timestamp", ASCENDING)],
            name="idx_zdarzenia_ttl_90d",
            expireAfterSeconds=ZDARZENIA_TTL_SECONDS,
        ),
        db.zdarzenia.create_index(
            [("kategoria_kod", ASCENDING), ("typ", ASCENDING), ("timestamp", DESCENDING)],
            name="idx_zdarzenia_kategoria_typ_ts",
        ),
        db.zdarzenia.create_index(
            [("typ", ASCENDING), ("timestamp", DESCENDING)],
            name="idx_zdarzenia_typ_ts",
        ),
        db.zdarzenia.create_index(
            [("klient_id", ASCENDING), ("timestamp", DESCENDING)],
            name="idx_zdarzenia_klient_ts",
        ),
        db.zdarzenia.create_index(
            [("outbox_event_id", ASCENDING)],
            name="idx_zdarzenia_outbox_unique",
            unique=True,
            partialFilterExpression={"outbox_event_id": {"$exists": True}},
        ),
        db.zdarzenia.create_index(
            [("seed_id", ASCENDING)],
            name="idx_zdarzenia_seed_unique",
            unique=True,
            partialFilterExpression={"seed_id": {"$exists": True}},
        ),
    ]

    return {
        "produkty": idx_produkty,
        "opinie": idx_opinie,
        "zdarzenia": idx_zdarzenia,
    }
