"""Wspólny generator danych testowych dla PostgreSQL, MongoDB i Neo4j."""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone
from typing import Any

from faker import Faker

MIASTA: list[dict[str, Any]] = [
    {"miasto_id": 1, "nazwa": "Kraków"},
    {"miasto_id": 2, "nazwa": "Katowice"},
    {"miasto_id": 3, "nazwa": "Zakopane"},
    {"miasto_id": 4, "nazwa": "Wrocław"},
    {"miasto_id": 5, "nazwa": "Łódź"},
    {"miasto_id": 6, "nazwa": "Warszawa"},
    {"miasto_id": 7, "nazwa": "Poznań"},
    {"miasto_id": 8, "nazwa": "Gdańsk"},
]

POLACZENIA_MIAST: list[dict[str, Any]] = [
    {"od_id": 1, "do_id": 2, "km": 80},   # Kraków - Katowice
    {"od_id": 1, "do_id": 3, "km": 108},  # Kraków - Zakopane
    {"od_id": 1, "do_id": 6, "km": 295},  # Kraków - Warszawa
    {"od_id": 2, "do_id": 4, "km": 195},  # Katowice - Wrocław
    {"od_id": 2, "do_id": 5, "km": 200},  # Katowice - Łódź
    {"od_id": 4, "do_id": 5, "km": 215},  # Wrocław - Łódź
    {"od_id": 4, "do_id": 7, "km": 180},  # Wrocław - Poznań
    {"od_id": 5, "do_id": 6, "km": 135},  # Łódź - Warszawa
    {"od_id": 5, "do_id": 7, "km": 210},  # Łódź - Poznań
    {"od_id": 5, "do_id": 8, "km": 340},  # Łódź - Gdańsk
    {"od_id": 6, "do_id": 8, "km": 340},  # Warszawa - Gdańsk
    {"od_id": 7, "do_id": 8, "km": 305},  # Poznań - Gdańsk
]

KATEGORIE: list[dict[str, str]] = [
    {"kategoria_kod": "rowery", "nazwa": "Rowery"},
    {"kategoria_kod": "narty", "nazwa": "Narty"},
    {"kategoria_kod": "namioty", "nazwa": "Namioty"},
    {"kategoria_kod": "kajaki", "nazwa": "Kajaki"},
    {"kategoria_kod": "akcesoria", "nazwa": "Akcesoria"},
]

_MAIN_SPECS: list[tuple[str, int, list[str], list[str]]] = [
    (
        "rowery",
        20,
        ["Rower górski", "Rower trekkingowy", "Rower gravelowy", "Rower elektryczny", "Rower szosowy"],
        ["TrailPro", "VeloMax", "Alpine", "Summit", "Terra", "Sprint", "Cross", "Enduro"],
    ),
    (
        "narty",
        18,
        ["Narty zjazdowe", "Narty skiturowe", "Narty freeride", "Narty biegowe"],
        ["CarveX", "Powder", "Glacier", "RacePro", "Nordic", "Peak", "Frost"],
    ),
    (
        "namioty",
        20,
        ["Namiot wyprawowy", "Namiot rodzinny", "Namiot ultralekki", "Namiot trekkingowy"],
        ["BaseCamp", "StormShield", "Feather", "Horizon", "Bivouac", "Shelter"],
    ),
    (
        "kajaki",
        18,
        ["Kajak turystyczny", "Kajak górski", "Kajak morski", "Kajak pneumatyczny"],
        ["RiverRun", "Fjord", "Cascade", "WaveRider", "Lagoon", "Rapid"],
    ),
]

# (nazwa, podgrupa_celu, cena_doba, cena_zakupu, typ_kompatybilnosci)
_TIER1_ACCESSORIES: list[tuple[str, str, int, int, str]] = [
    ("Kask rowerowy AeroFit", "rowery", 18, 289, "ochrona"),
    ("Bagażnik tylny TourRack", "rowery", 15, 219, "transport"),
    ("Koszyk na bidon CarbonGrip", "rowery", 6, 79, "hydratacja"),
    ("Zapięcie U-lock SteelGuard", "rowery", 12, 199, "zabezpieczenie"),
    ("Oświetlenie LED NightBeam", "rowery", 10, 159, "oswietlenie"),
    ("Pompka serwisowa AirForce", "rowery", 8, 129, "serwis"),
    ("Kask narciarski AlpineSafe", "narty", 22, 349, "ochrona"),
    ("Gogle narciarskie SnowVision", "narty", 19, 299, "optyka"),
    ("Kije narciarskie AluPeak", "narty", 12, 169, "wsparcie"),
    ("Pokrowiec na narty SkiBag", "narty", 10, 149, "transport"),
    ("Zestaw smarów ColdWax", "narty", 9, 119, "serwis"),
    ("Śpiwór puchowy Arctic -10", "namioty", 28, 549, "nocleg"),
    ("Mata samopompująca ThermoPad", "namioty", 18, 279, "nocleg"),
    ("Latarka czołowa TrailLight", "namioty", 10, 149, "oswietlenie"),
    ("Kuchenka turystyczna MicroStove", "namioty", 14, 199, "biwak"),
    ("Zestaw śledzi aluminiowych", "namioty", 5, 59, "montaz"),
    ("Kamizelka asekuracyjna SafeFloat", "kajaki", 16, 249, "bezpieczenstwo"),
    ("Wiosło aluminiowe HydroBlade", "kajaki", 14, 229, "naped"),
    ("Worek wodoszczelny DryPack 30L", "kajaki", 9, 119, "bagaz"),
    ("Fartuch kajakowy SplashSeal", "kajaki", 15, 259, "ochrona"),
]

# (nazwa, nazwa_celu_tier1, cena_doba, cena_zakupu, typ_kompatybilnosci)
_TIER2_ACCESSORIES: list[tuple[str, str, int, int, str]] = [
    ("Sakwa wodoodporna 25L", "Bagażnik tylny TourRack", 14, 239, "mocowanie_bagaznika"),
    ("Torba na bagażnik TopCase", "Bagażnik tylny TourRack", 12, 189, "mocowanie_bagaznika"),
    ("Bidon termiczny 750ml", "Koszyk na bidon CarbonGrip", 5, 69, "pasuje_do_koszyka"),
    ("Linka przedłużająca do U-locka", "Zapięcie U-lock SteelGuard", 6, 75, "uzupelnienie_zapiecia"),
    ("Uchwyt kierowniczy QuickMount", "Oświetlenie LED NightBeam", 5, 49, "montaz_lampy"),
    ("Szybka fotochromowa do gogli", "Gogle narciarskie SnowVision", 11, 169, "wymienna_szybka"),
    ("Twarde etui na gogle", "Gogle narciarskie SnowVision", 6, 79, "ochrona_optyki"),
    ("Wkładka termiczna do śpiwora", "Śpiwór puchowy Arctic -10", 9, 129, "docieplenie"),
    ("Zestaw naprawczy do maty", "Mata samopompująca ThermoPad", 4, 39, "serwis_maty"),
    ("Akumulator zapasowy Li-Ion", "Latarka czołowa TrailLight", 6, 89, "zasilanie"),
    ("Kartusz gazowy 230g", "Kuchenka turystyczna MicroStove", 7, 35, "paliwo"),
    ("Smycz zabezpieczająca do wiosła", "Wiosło aluminiowe HydroBlade", 5, 59, "zabezpieczenie_wiosla"),
    ("Klamra i pasek do worka DryPack", "Worek wodoszczelny DryPack 30L", 4, 39, "mocowanie_bagazu"),
    ("Kamera sportowa ActionCam 4K", "Kask rowerowy AeroFit", 35, 899, "montaz_kask"),
]

_SEARCH_PHRASES: list[str] = [
    "rower górski rama m",
    "rower elektryczny",
    "narty skiturowe",
    "gogle narciarskie",
    "namiot 3 osobowy wodoodporny",
    "śpiwór puchowy",
    "kajak dwuosobowy",
    "kamizelka asekuracyjna",
    "sakwa na bagażnik",
    "kask rowerowy",
    "hamulce tarczowe",
    "kije narciarskie",
]

_REVIEW_TEXTS_HIGH: list[str] = [
    "Świetny sprzęt, sprawdził się w trudnych warunkach bez żadnego problemu.",
    "Bardzo dobra jakość wykonania, szybki odbiór i czystość na duży plus.",
    "Polecam każdemu, wygodny w użyciu i wart swojej ceny.",
    "Wszystko zgodnie z opisem, na pewno wypożyczę ponownie.",
]

_REVIEW_TEXTS_MID: list[str] = [
    "Solidny sprzęt na weekendowy wyjazd, choć widać lekkie ślady użytkowania.",
    "Działa poprawnie, stosunek ceny do jakości w porządku.",
    "Dobry wybór dla początkujących, spełnił oczekiwania.",
]

_REVIEW_TEXTS_LOW: list[str] = [
    "Sprzęt wymagał drobnej regulacji przed wyjazdem.",
    "Średnie wrażenia, na dłuższe trasy poszukam wyższego modelu.",
]


def _build_main_params(kategoria_kod: str, rng: random.Random) -> dict[str, Any]:
    if kategoria_kod == "rowery":
        return {
            "rama": rng.choice(["S", "M", "L", "XL"]),
            "rozmiar_kol": rng.choice(["27.5", "28", "29"]),
            "przerzutki": rng.choice(["Shimano Deore 1x12", "Shimano XT 2x11", "SRAM GX Eagle"]),
            "hamulce": rng.choice(["tarczowe hydrauliczne", "tarczowe mechaniczne"]),
            "waga_kg": round(rng.uniform(9.5, 22.5), 1),
        }
    if kategoria_kod == "narty":
        return {
            "dlugosc_cm": rng.choice([158, 165, 172, 178, 184]),
            "promien_skretu_m": round(rng.uniform(12.5, 19.5), 1),
            "twardosc": rng.choice(["średnia", "twarda", "miękka"]),
            "wiazania": rng.choice(["GripWalk", "Pin Tech", "Alpine ISO"]),
        }
    if kategoria_kod == "namioty":
        return {
            "liczba_osob": rng.choice([1, 2, 3, 4]),
            "waga_kg": round(rng.uniform(1.4, 6.8), 1),
            "wodoodpornosc_mm": rng.choice([3000, 4000, 5000, 8000]),
            "konstrukcja": rng.choice(["igloo", "tunelowy", "geodezyjny"]),
        }
    return {
        "liczba_miejsc": rng.choice([1, 2]),
        "dlugosc_cm": rng.choice([310, 380, 430, 490]),
        "material": rng.choice(["polietylen HDPE", "kompozyt", "PVC drop-stitch"]),
        "ladownosc_kg": rng.choice([120, 180, 230, 260]),
    }


def _build_products(rng: random.Random) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    produkty: list[dict[str, Any]] = []
    main_by_cat: dict[str, list[int]] = {cat["kategoria_kod"]: [] for cat in KATEGORIE}
    pid = 1

    for kategoria_kod, count, prefixes, models in _MAIN_SPECS:
        for idx in range(count):
            prefix = prefixes[idx % len(prefixes)]
            model = models[idx % len(models)]
            seria = (idx // len(models)) + 1
            nazwa = f"{prefix} {model} {seria * 100}"
            params = _build_main_params(kategoria_kod, rng)
            cena_doba = round(rng.uniform(45, 150), 2)
            cena_zakupu = round(cena_doba * rng.uniform(22, 38), 2)
            produkty.append(
                {
                    "produkt_id": pid,
                    "nazwa": nazwa,
                    "kategoria_kod": kategoria_kod,
                    "czy_akcesorium": False,
                    "cena_doba": cena_doba,
                    "cena_zakupu": cena_zakupu,
                    "opis": f"{nazwa} - sprawdzony sprzęt z kategorii {kategoria_kod}.",
                    "parametry": params,
                    "warianty": [{"rozmiar": rng.choice(["S", "M", "L"]), "kolor": rng.choice(["czarny", "niebieski", "zielony"])}],
                    "zdjecia": [f"https://cdn.gearhub.local/img/{pid}_1.jpg"],
                }
            )
            main_by_cat[kategoria_kod].append(pid)
            pid += 1

    tier1_ids: dict[str, int] = {}
    kompatybilnosci: list[dict[str, Any]] = []

    for nazwa, target_cat, cena_doba, cena_zakupu, typ in _TIER1_ACCESSORIES:
        produkty.append(
            {
                "produkt_id": pid,
                "nazwa": nazwa,
                "kategoria_kod": "akcesoria",
                "czy_akcesorium": True,
                "cena_doba": float(cena_doba),
                "cena_zakupu": float(cena_zakupu),
                "opis": f"{nazwa} - dedykowane akcesorium dla kategorii {target_cat}.",
                "parametry": {"przeznaczenie": target_cat, "waga_g": rng.randint(90, 950)},
                "warianty": [{"rozmiar": "uniwersalny", "kolor": rng.choice(["czarny", "szary", "pomarańczowy"])}],
                "zdjecia": [f"https://cdn.gearhub.local/img/{pid}_1.jpg"],
            }
        )
        tier1_ids[nazwa] = pid
        # Łączymy akcesorium z 4 głównymi produktami danej kategorii
        for cel_id in rng.sample(main_by_cat[target_cat], k=min(4, len(main_by_cat[target_cat]))):
            kompatybilnosci.append(
                {"akcesorium_id": pid, "cel_id": cel_id, "typ_kompatybilnosci": typ}
            )
        pid += 1

    for nazwa, tier1_name, cena_doba, cena_zakupu, typ in _TIER2_ACCESSORIES:
        produkty.append(
            {
                "produkt_id": pid,
                "nazwa": nazwa,
                "kategoria_kod": "akcesoria",
                "czy_akcesorium": True,
                "cena_doba": float(cena_doba),
                "cena_zakupu": float(cena_zakupu),
                "opis": f"{nazwa} - akcesorium współpracujące z {tier1_name}.",
                "parametry": {"kompatybilne_z": tier1_name, "waga_g": rng.randint(50, 600)},
                "warianty": [{"rozmiar": "uniwersalny", "kolor": rng.choice(["czarny", "czerwony"])}],
                "zdjecia": [f"https://cdn.gearhub.local/img/{pid}_1.jpg"],
            }
        )
        kompatybilnosci.append(
            {"akcesorium_id": pid, "cel_id": tier1_ids[tier1_name], "typ_kompatybilnosci": typ}
        )
        pid += 1

    return produkty, kompatybilnosci


def _build_units(produkty: list[dict[str, Any]], rng: random.Random) -> list[dict[str, Any]]:
    egzemplarze: list[dict[str, Any]] = []
    eid = 1
    city_ids = [m["miasto_id"] for m in MIASTA]
    # Specjalistyczne podzbiory miast, aby testy najkrótszej ścieżki zwracały różne dystanse
    mountain_cities = [1, 2, 3, 4]
    water_cities = [4, 5, 6, 7, 8]

    for prod in produkty:
        cat = prod["kategoria_kod"]
        if cat == "narty":
            pool = mountain_cities
        elif cat == "kajaki":
            pool = water_cities
        else:
            pool = city_ids

        n_units = 2 if prod["czy_akcesorium"] else rng.randint(3, 4)
        chosen_cities = rng.sample(pool, k=min(n_units, len(pool)))
        for idx, miasto_id in enumerate(chosen_cities, start=1):
            egzemplarze.append(
                {
                    "egzemplarz_id": eid,
                    "produkt_id": prod["produkt_id"],
                    "numer_seryjny": f"GH-{prod['produkt_id']:03d}-{idx:02d}",
                    "stan": "sprawny",
                    "miasto_id": miasto_id,
                }
            )
            eid += 1
    return egzemplarze


def _build_clients(fake: Faker, rng: random.Random, count: int = 220) -> list[dict[str, Any]]:
    klienci: list[dict[str, Any]] = []
    profiles = ["rowery", "narty", "namioty", "kajaki"]
    city_ids = [m["miasto_id"] for m in MIASTA]

    for kid in range(1, count + 1):
        imie = fake.first_name()
        nazwisko = fake.last_name()
        klienci.append(
            {
                "klient_id": kid,
                "imie": imie,
                "nazwisko": nazwisko,
                "email": f"klient{kid}.{imie.lower()}.{nazwisko.lower()}@example.test".replace(" ", ""),
                "telefon": fake.phone_number(),
                "ulica": fake.street_address(),
                "kod_pocztowy": fake.postcode(),
                "miasto_id": rng.choice(city_ids),
                "preferencja": profiles[(kid - 1) % len(profiles)],
            }
        )
    return klienci


def _build_reservations(
    klienci: list[dict[str, Any]],
    produkty: list[dict[str, Any]],
    egzemplarze: list[dict[str, Any]],
    rng: random.Random,
    base_today: date,
    target_count: int = 1500,
) -> list[dict[str, Any]]:
    prod_map = {p["produkt_id"]: p for p in produkty}
    units_by_cat: dict[str, list[dict[str, Any]]] = {c["kategoria_kod"]: [] for c in KATEGORIE}
    for u in egzemplarze:
        cat = prod_map[u["produkt_id"]]["kategoria_kod"]
        units_by_cat[cat].append(u)

    # Sekwencyjne sloty czasowe dla każdego egzemplarza gwarantują brak kolizji terminów (SQL EXCLUDE)
    next_free_day: dict[int, date] = {
        u["egzemplarz_id"]: base_today - timedelta(days=340) for u in egzemplarze
    }
    main_cats = ["rowery", "narty", "namioty", "kajaki"]
    rezerwacje: list[dict[str, Any]] = []
    rid = 1

    while len(rezerwacje) < target_count:
        klient = rng.choice(klienci)
        if rng.random() < 0.72:
            cat = klient["preferencja"]
        else:
            cat = rng.choice(main_cats)

        unit = rng.choice(units_by_cat[cat])
        eid = unit["egzemplarz_id"]
        start = next_free_day[eid] + timedelta(days=rng.randint(2, 16))
        if start > base_today + timedelta(days=30):
            continue

        liczba_dni = rng.randint(1, 7)
        end = start + timedelta(days=liczba_dni)
        next_free_day[eid] = end + timedelta(days=1)

        rezerwacje.append(
            {
                "rezerwacja_id": rid,
                "klient_id": klient["klient_id"],
                "egzemplarz_id": eid,
                "produkt_id": unit["produkt_id"],
                "data": start.isoformat(),
                "data_od": start.isoformat(),
                "data_do": end.isoformat(),
                "liczba_dni": liczba_dni,
                "status": "zakonczona" if end < base_today else "potwierdzona",
            }
        )
        rid += 1

    return rezerwacje


def _build_orders(
    klienci: list[dict[str, Any]],
    produkty: list[dict[str, Any]],
    egzemplarze: list[dict[str, Any]],
    rng: random.Random,
    base_today: date,
    target_count: int = 700,
) -> list[dict[str, Any]]:
    main_cats = ["rowery", "narty", "namioty", "kajaki"]
    main_by_cat: dict[str, list[dict[str, Any]]] = {c: [] for c in main_cats}
    acc_by_cat: dict[str, list[dict[str, Any]]] = {c: [] for c in main_cats}
    tier1_cat_map = {nazwa: cat for nazwa, cat, *_ in _TIER1_ACCESSORIES}
    all_acc: list[dict[str, Any]] = []

    for prod in produkty:
        if prod["czy_akcesorium"]:
            all_acc.append(prod)
            przezn = prod["parametry"].get("przeznaczenie")
            if not przezn:
                przezn = tier1_cat_map.get(prod["parametry"].get("kompatybilne_z", ""), "")
            if przezn in acc_by_cat:
                acc_by_cat[przezn].append(prod)
        elif prod["kategoria_kod"] in main_by_cat:
            main_by_cat[prod["kategoria_kod"]].append(prod)

    next_eid = max((u["egzemplarz_id"] for u in egzemplarze), default=0) + 1
    zamowienia: list[dict[str, Any]] = []

    for zid in range(1, target_count + 1):
        klient = rng.choice(klienci)
        cat = klient["preferencja"] if rng.random() < 0.75 else rng.choice(main_cats)
        if rng.random() < 0.75 and acc_by_cat[cat]:
            prod = rng.choice(acc_by_cat[cat])
        elif rng.random() < 0.75:
            prod = rng.choice(all_acc)
        else:
            prod = rng.choice(main_by_cat[cat])

        # Dedykowany egzemplarz ze stanem 'sprzedany' zapobiega kolizjom z rezerwacjami w SQL
        sold_unit = {
            "egzemplarz_id": next_eid,
            "produkt_id": prod["produkt_id"],
            "numer_seryjny": f"GH-SALE-{zid:04d}",
            "stan": "sprzedany",
            "miasto_id": klient["miasto_id"],
        }
        egzemplarze.append(sold_unit)
        next_eid += 1

        d = base_today - timedelta(days=rng.randint(1, 300))
        zamowienia.append(
            {
                "zamowienie_id": zid,
                "klient_id": klient["klient_id"],
                "egzemplarz_id": sold_unit["egzemplarz_id"],
                "produkt_id": prod["produkt_id"],
                "data": d.isoformat(),
                "ilosc": 1,
            }
        )
    return zamowienia


def _build_reviews(
    klienci: list[dict[str, Any]],
    produkty: list[dict[str, Any]],
    rezerwacje: list[dict[str, Any]],
    zamowienia: list[dict[str, Any]],
    rng: random.Random,
    base_today: date,
    target_count: int = 900,
) -> list[dict[str, Any]]:
    pairs_seen: set[tuple[int, int]] = set()
    candidates: list[tuple[int, int, str]] = []

    for r in rezerwacje:
        key = (r["klient_id"], r["produkt_id"])
        if key not in pairs_seen:
            pairs_seen.add(key)
            candidates.append((r["klient_id"], r["produkt_id"], r["data"]))

    for z in zamowienia:
        key = (z["klient_id"], z["produkt_id"])
        if key not in pairs_seen:
            pairs_seen.add(key)
            candidates.append((z["klient_id"], z["produkt_id"], z["data"]))

    rng.shuffle(candidates)
    opinie: list[dict[str, Any]] = []

    for idx, (kid, pid, dt_str) in enumerate(candidates[:target_count], start=1):
        ocena = rng.choices([1, 2, 3, 4, 5], weights=[0.04, 0.08, 0.18, 0.35, 0.35])[0]
        if ocena >= 4:
            tresc = rng.choice(_REVIEW_TEXTS_HIGH)
        elif ocena == 3:
            tresc = rng.choice(_REVIEW_TEXTS_MID)
        else:
            tresc = rng.choice(_REVIEW_TEXTS_LOW)

        opinie.append(
            {
                "opinia_id": f"op_{idx:04d}",
                "klient_id": kid,
                "produkt_id": pid,
                "ocena": ocena,
                "tresc": tresc,
                "data": dt_str,
                "synced_neo4j": True,
            }
        )

    # Gdyby par z transakcji było mniej niż target_count, uzupełniamy dodatkowymi ocenami
    while len(opinie) < target_count:
        kid = rng.choice(klienci)["klient_id"]
        pid = rng.choice(produkty)["produkt_id"]
        if (kid, pid) in pairs_seen:
            continue
        pairs_seen.add((kid, pid))
        idx = len(opinie) + 1
        ocena = rng.choices([3, 4, 5], weights=[0.2, 0.4, 0.4])[0]
        opinie.append(
            {
                "opinia_id": f"op_{idx:04d}",
                "klient_id": kid,
                "produkt_id": pid,
                "ocena": ocena,
                "tresc": rng.choice(_REVIEW_TEXTS_HIGH if ocena >= 4 else _REVIEW_TEXTS_MID),
                "data": base_today.isoformat(),
                "synced_neo4j": True,
            }
        )

    return opinie


def _build_events(
    klienci: list[dict[str, Any]],
    produkty: list[dict[str, Any]],
    rng: random.Random,
    now_utc: datetime,
    target_count: int = 10500,
) -> list[dict[str, Any]]:
    conv_rates = {
        "rowery": 0.34,
        "narty": 0.28,
        "namioty": 0.24,
        "kajaki": 0.20,
        "akcesoria": 0.38,
    }
    oldest_allowed = now_utc - timedelta(days=60)
    zdarzenia: list[dict[str, Any]] = []

    while len(zdarzenia) < target_count:
        # 40% z ostatnich 7 dni (agregacje tygodniowe), reszta z ostatnich 60 dni (bezpiecznie pod TTL 90 dni)
        if rng.random() < 0.40:
            delta = timedelta(seconds=rng.randint(60, 7 * 24 * 3600))
        else:
            delta = timedelta(seconds=rng.randint(7 * 24 * 3600, 59 * 24 * 3600))
        ts = now_utc - delta
        klient = rng.choice(klienci)

        if rng.random() < 0.30:
            zdarzenia.append(
                {
                    "klient_id": klient["klient_id"],
                    "typ": "wyszukiwanie",
                    "timestamp": ts,
                    "fraza": rng.choice(_SEARCH_PHRASES),
                }
            )
            continue

        prod = rng.choice(produkty)
        conv_rate = conv_rates.get(prod["kategoria_kod"], 0.25)

        if len(zdarzenia) + 2 <= target_count and rng.random() < conv_rate:
            view_ts = max(oldest_allowed, ts - timedelta(minutes=rng.randint(1, 15)))
            zdarzenia.append(
                {
                    "klient_id": klient["klient_id"],
                    "typ": "wyswietlenie",
                    "timestamp": view_ts,
                    "produkt_id": prod["produkt_id"],
                    "kategoria_kod": prod["kategoria_kod"],
                }
            )
            zdarzenia.append(
                {
                    "klient_id": klient["klient_id"],
                    "typ": "dodanie_do_koszyka",
                    "timestamp": ts,
                    "produkt_id": prod["produkt_id"],
                    "kategoria_kod": prod["kategoria_kod"],
                }
            )
        else:
            zdarzenia.append(
                {
                    "klient_id": klient["klient_id"],
                    "typ": "wyswietlenie",
                    "timestamp": ts,
                    "produkt_id": prod["produkt_id"],
                    "kategoria_kod": prod["kategoria_kod"],
                }
            )

    return zdarzenia


def generate_dataset(seed: int = 42) -> dict[str, Any]:
    """Generuje deterministyczny, spójny zestaw danych testowych dla wszystkich 3 baz."""
    rng = random.Random(seed)
    fake = Faker("pl_PL")
    fake.seed_instance(seed)

    now_utc = datetime.now(timezone.utc)
    base_today = now_utc.date()

    produkty, kompatybilnosci = _build_products(rng)
    egzemplarze = _build_units(produkty, rng)
    klienci = _build_clients(fake, rng, count=220)
    rezerwacje = _build_reservations(klienci, produkty, egzemplarze, rng, base_today, target_count=1500)
    zamowienia = _build_orders(klienci, produkty, egzemplarze, rng, base_today, target_count=700)
    opinie = _build_reviews(klienci, produkty, rezerwacje, zamowienia, rng, base_today, target_count=900)
    zdarzenia = _build_events(klienci, produkty, rng, now_utc, target_count=10500)

    return {
        "miasta": MIASTA,
        "polaczenia_miast": POLACZENIA_MIAST,
        "kategorie": KATEGORIE,
        "produkty": produkty,
        "kompatybilnosci": kompatybilnosci,
        "egzemplarze": egzemplarze,
        "klienci": klienci,
        "rezerwacje": rezerwacje,
        "zamowienia": zamowienia,
        "opinie": opinie,
        "zdarzenia": zdarzenia,
    }


if __name__ == "__main__":
    ds = generate_dataset()
    for key, val in ds.items():
        print(f"{key}: {len(val)}")
