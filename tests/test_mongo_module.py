"""Testy modułu MongoDB: dane, indeksy (TTL/złożone/text), $jsonSchema, wyszukiwarka i agregacje."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import WriteError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import create_app


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = create_app(enable_worker=False)
    with TestClient(app) as tc:
        yield tc


def test_mongo_seeded_collections_and_cross_db_sources(client: TestClient) -> None:
    resp = client.get("/api/mongo/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["mongo_ok"] is True
    assert body["collections"]["produkty"] == 110
    assert body["collections"]["opinie"] >= 900
    assert body["collections"]["zdarzenia"] >= 10500

    # Sprawdzenie różnych zestawów pól w zależności od kategorii oraz struktur zagnieżdżonych
    db = client.app.state.container.mongo.db
    bike = db.produkty.find_one({"kategoria_kod": "rowery"}, {"_id": 0})
    ski = db.produkty.find_one({"kategoria_kod": "narty"}, {"_id": 0})
    tent = db.produkty.find_one({"kategoria_kod": "namioty"}, {"_id": 0})
    kayak = db.produkty.find_one({"kategoria_kod": "kajaki"}, {"_id": 0})
    assert bike and ski and tent and kayak
    assert {"rama", "rozmiar_kol", "przerzutki", "hamulce"}.issubset(bike["parametry"].keys())
    assert {"dlugosc_cm", "promien_skretu_m", "twardosc", "wiazania"}.issubset(ski["parametry"].keys())
    assert {"liczba_osob", "wodoodpornosc_mm", "konstrukcja"}.issubset(tent["parametry"].keys())
    assert {"liczba_miejsc", "dlugosc_cm", "material", "ladownosc_kg"}.issubset(kayak["parametry"].keys())
    assert isinstance(bike["warianty"], list) and len(bike["warianty"]) >= 2
    assert isinstance(bike["zdjecia"], list) and len(bike["zdjecia"]) >= 2

    # Funkcje przekrojowe powinny czytać z żywego MongoDB, nie z fallbacku
    card = client.get("/api/products/1/card?klient_id=1").json()
    assert card["katalog_mongodb"]["zrodlo_katalog"] == "mongodb"
    assert card["katalog_mongodb"]["zrodlo_opinie"] == "mongodb"

    profile = client.get("/api/clients/1/profile").json()
    assert profile["ostatnio_ogladane_mongodb"]["zrodlo"] == "mongodb"

    db.zdarzenia.delete_many(
        {
            "klient_id": 1,
            "produkt_id": 1,
            "outbox_event_id": {"$exists": False},
            "seed_id": {"$exists": False},
        }
    )


def test_mongo_indexes_and_ttl_datetime_types(client: TestClient) -> None:
    db = client.app.state.container.mongo.db

    prod_idx = db.produkty.index_information()
    assert prod_idx["idx_produkty_sql_id_unique"]["unique"] is True
    assert prod_idx["idx_produkty_kategoria_akcesorium"]["key"] == [
        ("kategoria_kod", 1),
        ("czy_akcesorium", 1),
    ]
    assert "textIndexVersion" in prod_idx["idx_produkty_text"]

    opinie_idx = db.opinie.index_information()
    assert opinie_idx["idx_opinie_id_unique"]["unique"] is True
    assert opinie_idx["idx_opinie_produkt_data"]["key"] == [("produkt_id", 1), ("data", -1)]

    zdarzenia_idx = db.zdarzenia.index_information()
    assert zdarzenia_idx["idx_zdarzenia_ttl_90d"]["expireAfterSeconds"] == 90 * 24 * 3600
    assert zdarzenia_idx["idx_zdarzenia_kategoria_typ_ts"]["key"] == [
        ("kategoria_kod", 1),
        ("typ", 1),
        ("timestamp", -1),
    ]

    sample_event = db.zdarzenia.find_one({"seed_id": 1}, {"_id": 0, "timestamp": 1})
    assert sample_event is not None
    assert isinstance(sample_event["timestamp"], datetime)


def test_mongo_json_schema_validation(client: TestClient) -> None:
    db = client.app.state.container.mongo.db
    test_sql_id = 999001
    db.produkty.delete_one({"sql_id": test_sql_id})

    # Błędny dokument: nieznana kategoria i brak pola zdjecia
    invalid_doc = {
        "sql_id": test_sql_id,
        "nazwa": "Niepoprawny sprzęt",
        "kategoria_kod": "deskorolki",
        "czy_akcesorium": False,
        "opis": "Test walidacji schematu w MongoDB",
        "parametry": {"waga_kg": 3.0},
        "warianty": [],
    }
    with pytest.raises(WriteError) as exc_info:
        db.produkty.insert_one(dict(invalid_doc))
    assert exc_info.value.code == 121

    api_bad = client.post("/api/mongo/products", json=invalid_doc)
    assert api_bad.status_code == 422

    # Poprawny dokument przechodzi walidację $jsonSchema i daje się usunąć
    valid_doc = {
        "sql_id": test_sql_id,
        "nazwa": "Rower testowy Validator 100",
        "kategoria_kod": "rowery",
        "czy_akcesorium": False,
        "opis": "Poprawny dokument spełniający reguły $jsonSchema.",
        "parametry": {"rama": "M", "hamulce": "tarczowe hydrauliczne"},
        "warianty": [{"rozmiar": "M", "kolor": "czarny"}],
        "zdjecia": ["https://cdn.gearhub.local/img/999001_1.jpg"],
    }
    try:
        api_ok = client.post("/api/mongo/products", json=valid_doc)
        assert api_ok.status_code == 201
        assert api_ok.json()["produkt"]["sql_id"] == test_sql_id
    finally:
        db.produkty.delete_one({"sql_id": test_sql_id})


def test_mongo_catalog_search_and_category_filters(client: TestClient) -> None:
    # 1. Przykład z wymagań: rowery z ramą M i hamulcami tarczowymi
    bikes_resp = client.get(
        "/api/mongo/products/search?kategoria_kod=rowery&rama=M&hamulce=tarczowe&limit=50"
    )
    assert bikes_resp.status_code == 200
    bikes = bikes_resp.json()
    assert bikes["count"] >= 1
    for item in bikes["items"]:
        assert item["kategoria_kod"] == "rowery"
        assert item["parametry"]["rama"] == "M"
        assert "tarczowe" in item["parametry"]["hamulce"].lower()

    # 2. Filtrowanie po parametrach namiotów
    tents_resp = client.get(
        "/api/mongo/products/search?kategoria_kod=namioty&min_wodoodpornosc_mm=5000&limit=50"
    )
    assert tents_resp.status_code == 200
    tents = tents_resp.json()
    assert tents["count"] >= 1
    for item in tents["items"]:
        assert item["kategoria_kod"] == "namioty"
        assert item["parametry"]["wodoodpornosc_mm"] >= 5000

    # 3. Wyszukiwanie pełnotekstowe ($text)
    text_resp = client.get("/api/mongo/products/search?q=wyprawowy&limit=20")
    assert text_resp.status_code == 200
    text_body = text_resp.json()
    assert text_body["count"] >= 1
    assert any("wyprawowy" in it["nazwa"].lower() for it in text_body["items"])


def test_mongo_four_aggregation_pipelines(client: TestClient) -> None:
    # 1. Średnia ocena i liczba opinii na produkt ($group + $lookup + $unwind)
    ratings_resp = client.get("/api/mongo/analytics/ratings?limit=15")
    assert ratings_resp.status_code == 200
    ratings = ratings_resp.json()
    assert len(ratings) > 0
    assert {"produkt_id", "nazwa", "kategoria_kod", "liczba_opinii", "srednia_ocena"}.issubset(
        ratings[0].keys()
    )

    # 2. Lejek "wyświetlenie -> koszyk" dla kategorii
    funnel_resp = client.get("/api/mongo/analytics/funnel")
    assert funnel_resp.status_code == 200
    funnel = funnel_resp.json()
    assert len(funnel) == 5
    for row in funnel:
        assert row["wyswietlenia"] > 0
        assert row["dodania_do_koszyka"] > 0
        assert 0 < row["konwersja_zdarzen_procent"] <= 100

    # 3. Najpopularniejsze wyszukiwane frazy w tygodniu
    phrases_resp = client.get("/api/mongo/analytics/top-phrases?days=7&limit=10")
    assert phrases_resp.status_code == 200
    phrases = phrases_resp.json()
    assert len(phrases) > 0
    assert phrases[0]["liczba_wyszukiwan"] >= phrases[-1]["liczba_wyszukiwan"]

    # 4. Analiza fasetowa ($lookup + $unwind + $facet + $bucket)
    facets_resp = client.get("/api/mongo/analytics/facets")
    assert facets_resp.status_code == 200
    facets = facets_resp.json()
    assert len(facets["warianty_wg_koloru"]) > 0
    assert len(facets["warianty_wg_rozmiaru"]) > 0
    assert len(facets["rozklad_ocen_bucket"]) > 0
    assert len(facets["podsumowanie_kategorii"]) == 5
