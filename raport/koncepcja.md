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

TODO: przykładowe dokumenty JSON dla kolekcji `produkty`, `opinie` oraz `zdarzenia`.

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
