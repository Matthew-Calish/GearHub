# GearHub — scenariusz prezentacji i obrony (10–15 minut)

Zasada z instrukcji projektowej: każda osoba z zespołu musi umieć wyjaśnić każdą część systemu oraz na żywo zmodyfikować wybrane zapytania. Poniżej gotowy plan wystąpienia oraz komendy do pokazu.

---

## 1. Podział czasu (ok. 12–13 minut)

1. **Minuty 0:00–2:30 (Osoba 1 — Koncepcja + PostgreSQL):** slajdy 1–5 (dlaczego *polyglot persistence*, schemat 3NF, `EXCLUDE`, transakcja `zloz_zamowienie`, plany `EXPLAIN` i raporty `OVER`).
2. **Minuty 2:30–4:30 (Osoba 2 — MongoDB):** slajdy 6–7 (zmienne `parametry`, uzasadnienie zagnieżdżania vs referencji, `$jsonSchema`, TTL 90 dni, `$text`, 4 agregacje).
3. **Minuty 4:30–7:00 (Osoba 3 — Neo4j + Integracja Outbox):** slajdy 8–12 (model grafowy, `PASUJE_DO*1..2`, `reduce(km)`, GDS PageRank, odpowiedź na awarię Neo4j w Outbox, wnioski).
4. **Minuty 7:00–12:30 (Wspólny pokaz na żywo):** uruchomiony Swagger UI (`http://localhost:8000/docs`) + Neo4j Browser (`http://localhost:7474`).

> Wskazówka: slajdy otworzysz bezpośrednio w przeglądarce z pliku `raport/prezentacja.html` (klawisz `F` = pełny ekran, `N` = podgląd krótkich notatek prelegenta) albo w PDF `raport/prezentacja.pdf`.

---

## 2. Checklista 5-minutowego pokazu na żywo

Przed zajęciami sprawdź, czy kontenery stoją: `docker compose up -d` i `GET /health` zwraca `ok`.

### Krok 1: Funkcje przekrojowe w Swagger UI (`http://localhost:8000/docs`)
1. **`GET /api/products/1/card`** (`klient_id=1`, `data_od=2026-07-01`, `data_do=2026-07-04`) — pokaż w jednym JSON-ie opis i opinie z MongoDB (`zrodlo_katalog: "mongodb"`), wolne sztuki i ceny z SQL oraz akcesoria i „kupili też” z Neo4j.
2. **`GET /api/products/25/nearest`** (`klient_id=1`, `data_od=2026-07-01`, `data_do=2026-07-04`) — pokaż współpracę SQL (wolne egzemplarze w terminie) i Neo4j (ranking miast po kilometrach).

### Krok 2: Blokada kolizji `EXCLUDE` w PostgreSQL
1. Wywołaj **`POST /api/sql/rentals`**:
   ```json
   { "klient_id": 1, "egzemplarz_id": 1, "data_od": "2027-08-10", "data_do": "2027-08-14", "metoda": "karta" }
   ```
   → wynik **`201 Created`**.
2. Spróbuj zarezerwować **ten sam egzemplarz** na nakładający się termin `"2027-08-12"` – `"2027-08-15"` → baza natychmiast zwraca **`409 Conflict`** (więz `rezerwacje_brak_kolizji`).
3. Zarezerwuj na termin styczny w dniu zwrotu `"2027-08-14"` – `"2027-08-16"` → **`201 Created`** (przedział `[)` działa).

### Krok 3: Wyszukiwarka i `$jsonSchema` w MongoDB
1. **`GET /api/mongo/products/search?kategoria_kod=rowery&rama=M&hamulce=tarczowe`** — pokaż filtrowanie po polach zależnych od kategorii.
2. **`POST /api/mongo/products`** z niepoprawną kategorią (np. `"kategoria_kod": "deskorolki"`, bez `"zdjecia"`) → MongoDB odrzuca zapis z błędem walidacji **`422 Unprocessable Entity`** (kod `121`).
3. **`GET /api/mongo/analytics/funnel`** oraz **`/facets`** — pokaż wyniki lejka i `$bucket` / `$unwind`.

### Krok 4: Podgląd grafu w Neo4j Browser (`http://localhost:7474`)
Wklej i uruchom jedno zapytanie pokazujące łańcuchy dwukrokowe kompatybilności akcesoriów:
```cypher
MATCH path = (akc:Produkt {czy_akcesorium: true})-[:PASUJE_DO*1..2]->(p:Produkt {produkt_id: 1})
RETURN path
```

### Krok 5: Synchronizacja Outbox na żywo
1. Wywołaj **`POST /api/sync/demo/review`** (`klient_id=1`, `produkt_id=1`, `ocena=5`, `tresc="Świetny rower na obronę"`).
2. Wywołaj **`GET /api/sync/status`** — pokaż `unsynced_reviews_mongo` przed wywołaniem workera (lub po 3 s odśwież i pokaż `0`, a w Neo4j Browser sprawdź relację `:OCENIL`).

---

## 3. Przykładowe modyfikacje zapytań na żywo (pytania prowadzącego)

- **PostgreSQL (`docker compose exec postgres psql -U gearhub -d gearhub`):**
  - *„Pokaż przychód miesięczny tylko dla płatności BLIK”* → w Raporcie 1 dopisz w `WHERE` warunek `AND metoda = 'blik'`.
  - *„Posortuj ranking wypożyczeń osobno w podziale na akcesoria i sprzęt główny”* → zmień okno na `DENSE_RANK() OVER (PARTITION BY p.czy_akcesorium ORDER BY COUNT(r.rezerwacja_id) DESC)`.
- **MongoDB (`docker compose exec mongo mongosh "mongodb://gearhub:gearhub_secret@localhost:27017/gearhub?authSource=admin"`):**
  - *„Zawęź lejek konwersji tylko do zdarzeń z ostatnich 7 dni”* → w pierwszym `$match` dopisz `timestamp: { $gte: new Date(Date.now() - 7*86400*1000) }`.
  - *„Rozbij warianty w `$facet` nie po kolorze, tylko po rozmiarze”* → w `$group` zmień `_id: "$warianty.kolor"` na `_id: "$warianty.rozmiar"`.
- **Neo4j (`http://localhost:7474`):**
  - *„Pokaż w rekomendacjach Q1 także produkty z oceną >= 4.0”* → po `WITH rek, ...` i agregacji `avg(oc.ocena) AS sr` dopisz `WITH rek, wspolni_klienci, sr WHERE sr >= 4.0`.
  - *„Znajdź najkrótszą trasę bez przejazdu przez Katowice (`miasto_id = 2`)”* → w predykacie `WHERE` przy ścieżce Q5 dopisz `AND NONE(m IN nodes(path) WHERE m.miasto_id = 2)`.
