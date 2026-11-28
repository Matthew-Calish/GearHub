# GearHub - Koncepcja systemu (Etap 1)

## Skład zespołu i temat

- **Temat:** GearHub - platforma wypożyczalni i sprzedaży sprzętu sportowego zbudowana na trzech bazach danych.
- **Zespół:**
  1. TODO (baza relacyjna PostgreSQL)
  2. TODO (baza dokumentowa MongoDB)
  3. TODO (baza grafowa Neo4j, integracja w Pythonie)

## Podział danych między bazy

| Baza danych | Odpowiada za | Dlaczego ta baza |
|---|---|---|
| PostgreSQL (SQL) | klienci, adresy, miasta, podstawowe dane produktów (id, nazwa, cena), egzemplarze sprzętu (numer seryjny, stan, lokalizacja), rezerwacje, zamówienia, pozycje zamówień, płatności, tabela `outbox_events` | Transakcje ACID i ograniczenia integralności (klucze obce, `CHECK`, `EXCLUDE` blokujące nakładające się terminy rezerwacji). Jest źródłem prawdy o płatnościach i dostępności sprzętu. |
| MongoDB | pełny katalog produktów (parametry zależne od kategorii, warianty, zdjęcia), opinie (ocena 1-5, treść), dziennik zdarzeń (wyświetlenia, wyszukiwania, koszyk) | Zmienna struktura dokumentów między kategoriami (np. rower vs namiot), walidacja `$jsonSchema` dla pól wspólnych, indeks tekstowy i TTL (90 dni) dla logów oraz agregacje. |
| Neo4j | węzły `Klient`, `Produkt`, `Kategoria`, `Miasto` oraz relacje `WYPOZYCZYL`, `KUPIL`, `OCENIL`, `NALEZY_DO`, `PASUJE_DO`, `MIESZKA_W`, `POLACZENIE` | Zapytania po wielu poziomach relacji i ścieżki w grafie bez kosztownych złączeń `JOIN`: rekomendacje, dopasowanie akcesoriów do 2 kroków, podobieństwo klientów oraz najkrótsze trasy między wypożyczalniami. |

## Szkice modeli danych

### Baza relacyjna (PostgreSQL)

```mermaid
erDiagram
    MIASTA ||--o{ ADRESY : "lokalizuje"
    MIASTA ||--o{ EGZEMPLARZE : "przechowuje"
    KLIENCI ||--|| ADRESY : "posiada"
    KLIENCI ||--o{ REZERWACJE : "sklada"
    KLIENCI ||--o{ ZAMOWIENIA : "sklada"
    PRODUKTY ||--o{ EGZEMPLARZE : "ma_sztuki"
    EGZEMPLARZE ||--o{ REZERWACJE : "rezerwuje"
    EGZEMPLARZE ||--o| POZYCJE_ZAMOWIEN : "sprzedaje"
    ZAMOWIENIA ||--|{ POZYCJE_ZAMOWIEN : "zawiera"
    REZERWACJE ||--o| PLATNOSCI : "oplacona"
    ZAMOWIENIA ||--o| PLATNOSCI : "oplacone"

    MIASTA {
        int miasto_id PK
        varchar nazwa UK
    }
    KLIENCI {
        int klient_id PK
        varchar imie
        varchar nazwisko
        varchar email UK
        varchar telefon
    }
    ADRESY {
        int adres_id PK
        int klient_id FK
        varchar ulica
        varchar kod_pocztowy
        int miasto_id FK
    }
    PRODUKTY {
        int produkt_id PK
        varchar nazwa UK
        numeric cena_doba
        numeric cena_zakupu
        boolean czy_akcesorium
    }
    EGZEMPLARZE {
        int egzemplarz_id PK
        int produkt_id FK
        int miasto_id FK
        varchar numer_seryjny UK
        varchar stan
    }
    REZERWACJE {
        int rezerwacja_id PK
        int egzemplarz_id FK
        int klient_id FK
        date data_od
        date data_do
        varchar status
        date zwrocono_at
    }
    ZAMOWIENIA {
        int zamowienie_id PK
        int klient_id FK
        date data_zamowienia
        varchar status
    }
    POZYCJE_ZAMOWIEN {
        int pozycja_id PK
        int zamowienie_id FK
        int egzemplarz_id FK
        int ilosc
        numeric cena_jednostkowa
    }
    PLATNOSCI {
        int platnosc_id PK
        int rezerwacja_id FK
        int zamowienie_id FK
        numeric kwota
        varchar metoda
        varchar status
    }
    OUTBOX_EVENTS {
        bigint event_id PK
        varchar event_type
        varchar aggregate_id
        jsonb payload
        boolean synced_neo4j
        boolean synced_mongo
    }
```

### MongoDB

Przykładowe dokumenty JSON dla 3 kolekcji (różne parametry w obrębie `produkty`, wspólne pola pilnowane przez `$jsonSchema`):

```json
// Kolekcja: produkty (kategoria: rowery)
{
  "sql_id": 1,
  "nazwa": "Rower górski TrailPro 100",
  "kategoria_kod": "rowery",
  "czy_akcesorium": false,
  "opis": "Rower górski TrailPro 100 - sprawdzony sprzęt z kategorii rowery.",
  "parametry": {
    "rama": "M",
    "rozmiar_kol": "29",
    "przerzutki": "Shimano Deore 1x12",
    "hamulce": "tarczowe hydrauliczne",
    "waga_kg": 13.4
  },
  "warianty": [
    { "rozmiar": "M", "kolor": "czarny" },
    { "rozmiar": "M", "kolor": "niebieski" }
  ],
  "zdjecia": [
    "https://cdn.gearhub.local/img/1_1.jpg",
    "https://cdn.gearhub.local/img/1_2.jpg"
  ]
}
```

```json
// Kolekcja: produkty (kategoria: namioty — zupełnie inne pola w "parametry")
{
  "sql_id": 39,
  "nazwa": "Namiot wyprawowy BaseCamp 100",
  "kategoria_kod": "namioty",
  "czy_akcesorium": false,
  "opis": "Namiot wyprawowy BaseCamp 100 - sprawdzony sprzęt z kategorii namioty.",
  "parametry": {
    "liczba_osob": 3,
    "waga_kg": 3.2,
    "wodoodpornosc_mm": 5000,
    "konstrukcja": "igloo"
  },
  "warianty": [
    { "rozmiar": "L", "kolor": "zielony" },
    { "rozmiar": "L", "kolor": "czarny" }
  ],
  "zdjecia": [
    "https://cdn.gearhub.local/img/39_1.jpg",
    "https://cdn.gearhub.local/img/39_2.jpg"
  ]
}
```

```json
// Kolekcja: opinie
{
  "opinia_id": "op_0001",
  "klient_id": 12,
  "produkt_id": 1,
  "ocena": 5,
  "tresc": "Świetny sprzęt, sprawdził się w trudnych warunkach bez żadnego problemu.",
  "data": "2026-10-14",
  "synced_neo4j": true
}
```

```json
// Kolekcja: zdarzenia (pole timestamp jako BSON Date pod indeks TTL 90 dni)
{
  "klient_id": 12,
  "typ": "dodanie_do_koszyka",
  "timestamp": { "$date": "2026-11-22T15:30:00Z" },
  "produkt_id": 1,
  "kategoria_kod": "rowery"
}
```

#### Zagnieżdżanie a referencje — uzasadnienie projektowe

- **Co zagnieżdżono w `produkty`**: obiekt `parametry` oraz tablice `warianty` i `zdjecia`. Są to dane o małej i ograniczonej liczebności (kilka elementów na produkt) oraz wspólnym cyklu życia z opisem produktu. Karta produktu pobiera cały opis jednym odczytem dokumentu bez złączeń `$lookup`.
- **Co wydzielono przez referencje**:
  - `sql_id` (w `produkty`) wskazuje na `produkty.produkt_id` w PostgreSQL, gdzie spoczywają ceny oraz sztuki fizyczne wymagające transakcji ACID.
  - Kolekcja `opinie` odwołuje się do `produkt_id` i `klient_id`: recenzje narastają w czasie bez górnego limitu (zagnieżdżanie groziłoby przekroczeniem limitu 16 MB dokumentu oraz częstą realokacją dokumentu produktu), a dodatkowo przechowują flagę `synced_neo4j` dla workera Outbox.
  - Kolekcja `zdarzenia` przechowuje logi wyświetleń, wyszukiwań i koszyka jako osobne lekkie dokumenty z referencjami `klient_id` i `produkt_id`: strumień zdarzeń ma duży wolumen zapisów (`insert_one`), a wydzielenie pozwala zastosować indeks TTL (`expireAfterSeconds = 7776000`) automatycznie usuwający wpisy starsze niż 90 dni.

### Neo4j (schemat grafu)

```mermaid
graph LR
    K["Klient (klient_id, imie, nazwisko)"]
    P["Produkt (produkt_id, nazwa, czy_akcesorium)"]
    KAT["Kategoria (kategoria_kod, nazwa)"]
    M["Miasto (miasto_id, nazwa)"]

    K -->|"WYPOZYCZYL {rezerwacja_id, data, liczba_dni}"| P
    K -->|"KUPIL {zamowienie_id, data, ilosc}"| P
    K -->|"OCENIL {opinia_id, ocena, data}"| P
    K -->|"MIESZKA_W"| M
    P -->|"NALEZY_DO"| KAT
    P -->|"PASUJE_DO {typ_kompatybilnosci}"| P
    M -->|"POLACZENIE {km}"| M
```

Założenia modelu grafu:
- Węzły posiadają ograniczenia unikalności (`CREATE CONSTRAINT ... IS UNIQUE`) na polach `Klient.klient_id`, `Produkt.produkt_id`, `Kategoria.kategoria_kod` oraz `Miasto.miasto_id`.
- Zapisy w grafie wykonywane są przez `MERGE`, dzięki czemu ponowne ładowanie lub ponowienie synchronizacji nie tworzy duplikatów.
- Relacja `PASUJE_DO` ma kierunek od akcesorium do produktu (np. `Sakwa -> Bagażnik -> Rower`), co pozwala wyszukiwać kompatybilne akcesoria pośrednio do 2 kroków.
- Relacja `POLACZENIE` przechowuje odległość w kilometrach (`km`) i służy do wyznaczania najkrótszej trasy do wypożyczalni z wolnym sprzętem.
