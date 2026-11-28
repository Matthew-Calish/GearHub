"""Potoki agregacji MongoDB dla GearHub ($group, $unwind, $lookup, $facet, $bucket)."""

from __future__ import annotations

from datetime import datetime
from typing import Any


def build_product_ratings_pipeline(
    kategoria_kod: str | None = None,
    min_reviews: int = 1,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Agregacja 1: średnia ocena i liczba opinii na produkt (złączone z kolekcją produkty)."""
    pipeline: list[dict[str, Any]] = [
        {
            "$group": {
                "_id": "$produkt_id",
                "liczba_opinii": {"$sum": 1},
                "srednia_ocena": {"$avg": "$ocena"},
                "min_ocena": {"$min": "$ocena"},
                "max_ocena": {"$max": "$ocena"},
            }
        },
        {"$match": {"liczba_opinii": {"$gte": min_reviews}}},
        {
            "$lookup": {
                "from": "produkty",
                "localField": "_id",
                "foreignField": "sql_id",
                "as": "produkt",
            }
        },
        {"$unwind": "$produkt"},
    ]
    if kategoria_kod:
        pipeline.append({"$match": {"produkt.kategoria_kod": kategoria_kod}})
    pipeline.extend(
        [
            {
                "$project": {
                    "_id": 0,
                    "produkt_id": "$_id",
                    "nazwa": "$produkt.nazwa",
                    "kategoria_kod": "$produkt.kategoria_kod",
                    "liczba_opinii": 1,
                    "srednia_ocena": {"$round": ["$srednia_ocena", 2]},
                    "min_ocena": 1,
                    "max_ocena": 1,
                }
            },
            {"$sort": {"srednia_ocena": -1, "liczba_opinii": -1, "produkt_id": 1}},
            {"$limit": limit},
        ]
    )
    return pipeline


def build_category_funnel_pipeline() -> list[dict[str, Any]]:
    """Agregacja 2: lejek konwersji wyświetlenie -> dodanie do koszyka dla kategorii."""
    return [
        {
            "$match": {
                "typ": {"$in": ["wyswietlenie", "dodanie_do_koszyka"]},
                "kategoria_kod": {"$ne": None},
            }
        },
        {
            "$group": {
                "_id": "$kategoria_kod",
                "wyswietlenia": {
                    "$sum": {"$cond": [{"$eq": ["$typ", "wyswietlenie"]}, 1, 0]}
                },
                "dodania_do_koszyka": {
                    "$sum": {"$cond": [{"$eq": ["$typ", "dodanie_do_koszyka"]}, 1, 0]}
                },
                "klienci_wyswietlajacy": {
                    "$addToSet": {
                        "$cond": [
                            {"$eq": ["$typ", "wyswietlenie"]},
                            "$klient_id",
                            "$$REMOVE",
                        ]
                    }
                },
                "klienci_koszyk": {
                    "$addToSet": {
                        "$cond": [
                            {"$eq": ["$typ", "dodanie_do_koszyka"]},
                            "$klient_id",
                            "$$REMOVE",
                        ]
                    }
                },
            }
        },
        {
            "$project": {
                "_id": 0,
                "kategoria_kod": "$_id",
                "wyswietlenia": 1,
                "dodania_do_koszyka": 1,
                "unikalni_klienci_wyswietlenia": {"$size": "$klienci_wyswietlajacy"},
                "unikalni_klienci_koszyk": {"$size": "$klienci_koszyk"},
                "konwersja_zdarzen_procent": {
                    "$cond": [
                        {"$gt": ["$wyswietlenia", 0]},
                        {
                            "$round": [
                                {
                                    "$multiply": [
                                        {"$divide": ["$dodania_do_koszyka", "$wyswietlenia"]},
                                        100,
                                    ]
                                },
                                2,
                            ]
                        },
                        0.0,
                    ]
                },
            }
        },
        {"$sort": {"konwersja_zdarzen_procent": -1, "wyswietlenia": -1}},
    ]


def build_top_weekly_phrases_pipeline(
    since_utc: datetime,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Agregacja 3: najpopularniejsze wyszukiwane frazy w zadanym oknie czasowym."""
    return [
        {
            "$match": {
                "typ": "wyszukiwanie",
                "timestamp": {"$gte": since_utc},
                "fraza": {"$type": "string", "$ne": ""},
            }
        },
        {
            "$group": {
                "_id": {"$toLower": "$fraza"},
                "liczba_wyszukiwan": {"$sum": 1},
                "klienci": {"$addToSet": "$klient_id"},
                "ostatnie_wyszukiwanie": {"$max": "$timestamp"},
            }
        },
        {
            "$project": {
                "_id": 0,
                "fraza": "$_id",
                "liczba_wyszukiwan": 1,
                "unikalni_klienci": {"$size": "$klienci"},
                "ostatnie_wyszukiwanie": 1,
            }
        },
        {"$sort": {"liczba_wyszukiwan": -1, "fraza": 1}},
        {"$limit": limit},
    ]


def build_catalog_facets_pipeline(
    kategoria_kod: str | None = None,
) -> list[dict[str, Any]]:
    """Agregacja 4: fasetowa analiza wariantów i przedziałów ocen ($lookup, $unwind, $facet, $bucket)."""
    pipeline: list[dict[str, Any]] = []
    if kategoria_kod:
        pipeline.append({"$match": {"kategoria_kod": kategoria_kod}})
    pipeline.extend(
        [
            {
                "$lookup": {
                    "from": "opinie",
                    "localField": "sql_id",
                    "foreignField": "produkt_id",
                    "as": "opinie_doc",
                }
            },
            {
                "$addFields": {
                    "liczba_opinii": {"$size": "$opinie_doc"},
                    "srednia_ocena": {
                        "$ifNull": [{"$round": [{"$avg": "$opinie_doc.ocena"}, 2]}, 0.0]
                    },
                }
            },
            {
                "$facet": {
                    "warianty_wg_koloru": [
                        {"$unwind": "$warianty"},
                        {
                            "$group": {
                                "_id": "$warianty.kolor",
                                "liczba_wariantow": {"$sum": 1},
                                "produkty": {"$addToSet": "$sql_id"},
                            }
                        },
                        {
                            "$project": {
                                "_id": 0,
                                "kolor": "$_id",
                                "liczba_wariantow": 1,
                                "liczba_produktow": {"$size": "$produkty"},
                            }
                        },
                        {"$sort": {"liczba_wariantow": -1, "kolor": 1}},
                    ],
                    "warianty_wg_rozmiaru": [
                        {"$unwind": "$warianty"},
                        {
                            "$group": {
                                "_id": "$warianty.rozmiar",
                                "liczba_wariantow": {"$sum": 1},
                            }
                        },
                        {
                            "$project": {
                                "_id": 0,
                                "rozmiar": "$_id",
                                "liczba_wariantow": 1,
                            }
                        },
                        {"$sort": {"liczba_wariantow": -1, "rozmiar": 1}},
                    ],
                    "rozklad_ocen_bucket": [
                        {
                            "$bucket": {
                                "groupBy": "$srednia_ocena",
                                "boundaries": [0.0, 2.5, 3.5, 4.2, 5.01],
                                "default": "poza_zakresem",
                                "output": {
                                    "liczba_produktow": {"$sum": 1},
                                    "srednia_liczba_opinii": {"$avg": "$liczba_opinii"},
                                },
                            }
                        },
                        {
                            "$project": {
                                "_id": 1,
                                "liczba_produktow": 1,
                                "srednia_liczba_opinii": {"$round": ["$srednia_liczba_opinii", 2]},
                            }
                        },
                    ],
                    "podsumowanie_kategorii": [
                        {
                            "$group": {
                                "_id": "$kategoria_kod",
                                "liczba_produktow": {"$sum": 1},
                                "srednia_ocena_kategorii": {"$avg": "$srednia_ocena"},
                            }
                        },
                        {
                            "$project": {
                                "_id": 0,
                                "kategoria_kod": "$_id",
                                "liczba_produktow": 1,
                                "srednia_ocena_kategorii": {
                                    "$round": ["$srednia_ocena_kategorii", 2]
                                },
                            }
                        },
                        {"$sort": {"liczba_produktow": -1, "kategoria_kod": 1}},
                    ],
                }
            },
        ]
    )
    return pipeline
