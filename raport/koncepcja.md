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

TODO: diagram ERD (tabele `miasta`, `adresy`, `klienci`, `produkty`, `egzemplarze`, `rezerwacje`, `zamowienia`, `pozycje_zamowien`, `platnosci`, `outbox_events`).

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
