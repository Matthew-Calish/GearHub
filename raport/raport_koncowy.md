# GearHub — platforma wypożyczalni i sprzedaży sprzętu sportowego w architekturze polyglot persistence (PostgreSQL, MongoDB, Neo4j)

**Kierunek:** Informatyka (II stopień) · **Przedmiot:** Bazy danych · **Rok akademicki:** 2026/2027

| Lp. | Członek zespołu | Zakres odpowiedzialności |
|---|---|---|
| 1 | *Patryk Kusper* | Baza relacyjna PostgreSQL (schemat 3NF, ograniczenie `EXCLUDE`, transakcje ACID, wyzwalacze, raporty z `OVER`, indeksy `EXPLAIN`) |
| 2 | *Mateusz Kalisz* | Baza dokumentowa MongoDB (kolekcje, walidacja `$jsonSchema`, indeksy złożone/tekstowy/TTL, wyszukiwarka i 4 potoki agregacji) |
| 3 | *Kamil Chlebiej* | Baza grafowa Neo4j (model grafu, zapytania Cypher, algorytm PageRank GDS), aplikacja FastAPI oraz synchronizacja Outbox |

Link do repo: https://github.com/Matthew-Calish/GearHub

---

## 1. Cel projektu, architektura systemu i podział danych

Celem projektu było zaprojektowanie i wdrożenie w pełni działającej platformy wypożyczalni oraz sklepu ze sprzętem sportowym **GearHub**, opartej na trzech współpracujących silnikach bazodanowych: **PostgreSQL 16**, **MongoDB 7** i **Neo4j 5**. System realizuje wzorzec *polyglot persistence* — każdy rodzaj danych spoczywa w bazie, której model danych i gwarancje najlepiej odpowiadają wymaganiom biznesowym.

### 1.1. Podział odpowiedzialności między bazy

| Baza danych | Przechowywane dane | Uzasadnienie wyboru silnika |
|---|---|---|
| **PostgreSQL 16** (baza relacyjna) | `miasta`, `klienci`, `adresy`, podstawowe dane `produkty` (ceny), `egzemplarze`, `rezerwacje`, `zamowienia`, `pozycje_zamowien`, `platnosci`, `outbox_events` | Gwarancje **ACID**, ścisła kontrola integralności referencyjnej (`FK`, `CHECK`, `UNIQUE`), atomowe transakcje sprzedażowe i deklaratywna blokada kolizji terminów (`EXCLUDE USING gist`) — pojedynczy egzemplarz sprzętu nie może zostać wypożyczony ani sprzedany dwukrotnie w tym samym czasie. |
| **MongoDB 7** (baza dokumentowa) | Pełny katalog `produkty` (parametry specyficzne dla kategorii, tablice `warianty` i `zdjecia`), `opinie` (oceny 1–5, treść), dziennik `zdarzenia` | Zmienna struktura parametrów technicznych (np. rower ma rozmiar ramy i przerzutki, a namiot liczbę osób i wodoodporność w mm) bez tabel EAV ani setek kolumn `NULL`; wbudowana walidacja `$jsonSchema`, wyszukiwanie pełnotekstowe (`$text`), automatyczne wygaszanie logów indeksem **TTL (90 dni)** oraz rozbudowane agregacje. |
| **Neo4j 5** (baza grafowa + GDS) | Węzły `Klient`, `Produkt`, `Kategoria`, `Miasto` oraz relacje `WYPOZYCZYL`, `KUPIL`, `OCENIL`, `NALEZY_DO`, `PASUJE_DO`, `MIESZKA_W`, `POLACZENIE` | Wydajne przechodzenie po wielu poziomach powiązań bez kosztownych złączeń `JOIN`: rekomendacje współwystępowania, kompatybilność akcesoriów do 2 kroków (`PASUJE_DO*1..2`), podobieństwo klientów, najkrótsza trasa między wypożyczalniami oraz analiza ważności produktów algorytmem **PageRank**. |

### 1.2. Architektura uruchomieniowa i wspólne identyfikatory

Cały stos aplikacyjny uruchamiany jest w kontenerach **Docker Compose**: `gearhub-postgres` (`postgres:16-alpine`), `gearhub-mongo` (`mongo:7`), `gearhub-neo4j` (`neo4j:5-community` z wtyczkami `apoc` i `graph-data-science`) oraz `gearhub-api` (`Python 3.13`, **FastAPI**, asynchroniczny `OutboxWorker`). Aplikacja komunikuje się bezpośrednio ze wszystkimi trzema bazami, natomiast jedynym źródłem prawdy o pieniądzach, płatnościach i dostępności fizycznych egzemplarzy pozostaje PostgreSQL.

[DIAGRAM_ARCHITEKTURY]

Spójność odniesień między trzema różnymi modelami danych zapewnia kontrakt wspólnych identyfikatorów:
- `klient_id` (`INT`) — klucz główny w SQL `klienci`, referencja w dokumentach MongoDB `opinie`/`zdarzenia` oraz właściwość węzła `:Klient` w Neo4j.
- `produkt_id` (`INT`) — klucz główny w SQL `produkty`, pole `sql_id` w kolekcji MongoDB `produkty` oraz właściwość węzła `:Produkt` w Neo4j.
- `miasto_id` (`INT`) i `kategoria_kod` (`rowery`, `narty`, `namioty`, `kajaki`, `akcesoria`) — słowniki wspólne dla relacji i zapytań międzybazowych.

### 1.3. Generator spójnych danych testowych (`data/common_data.py`)

Wszystkie trzy bazy zasilane są jednym deterministycznym generatorem (`generate_dataset(seed=42)`, polska lokalizacja `Faker("pl_PL")`) uruchamianym przez idempotentne skrypty `data.seed_sql`, `data.seed_mongo` i `data.seed_neo4j`. Zestaw danych spełnia z zapasem wymagania projektowe:

| Obiekt / kolekcja / relacja | Liczba rekordów | Wymaganie minimalne |
|---|---|---|
| Klienci (`klienci` / `:Klient`) | **220** (z adresami w 8 miastach) | >= 200 klientów |
| Produkty (`produkty` / `:Produkt`) | **110** (76 głównych w 4 kategoriach + 34 akcesoria) | >= 100 produktów |
| Egzemplarze fizyczne (`egzemplarze` w SQL) | **1 042** (342 sprawne + 700 sprzedanych) | — |
| Transakcje (rezerwacje + zamówienia) | **2 200** (1 500 bezkolizyjnych rezerwacji + 700 zamówień) | >= 2 000 |
| Opinie klientów (`opinie` / `:OCENIL`) | **900** | — |
| Zdarzenia aktywności (`zdarzenia` w MongoDB) | **10 500** (z ostatnich 60 dni, ~40% z ostatnich 7 dni) | >= 10 000 |
| Relacje kompatybilności i trasy w Neo4j | **94** krawędzie `PASUJE_DO` (w tym 56 łańcuchów 2-krok.) i **12** tras `POLACZENIE` | — |

---

## 2. Baza relacyjna PostgreSQL — transakcje, integralność, indeksy i raporty

### 2.1. Model danych w 3NF i więzy integralności

Schemat bazy relacyjnej (`sql/00_common_contract.sql`, `sql/01_schema.sql`) został znormalizowany do trzeciej postaci normalnej (**3NF**). Tabele przechowują wyłącznie atrybuty zależne od klucza głównego: słownik `miasta` wydzielono z `adresy` i `egzemplarze`, a rozliczenia finansowe zgrupowano w `platnosci` z więzem wykluczającego wyboru:
`CHECK ((rezerwacja_id IS NOT NULL AND zamowienie_id IS NULL) OR (rezerwacja_id IS NULL AND zamowienie_id IS NOT NULL))`.

[DIAGRAM_SQL]

Kluczowe ograniczenia integralności w warstwie schematu:
- Klucze unikalne: `klienci.email`, `miasta.nazwa`, `produkty.nazwa`, `egzemplarze.numer_seryjny`, `pozycje_zamowien.egzemplarz_id` (ta sama fizyczna sztuka nie może znaleźć się w dwóch pozycjach sprzedaży), `adresy.klient_id` (relacja 1:1).
- Ograniczenia dziedzinowe `CHECK`: dodatnie ceny i kwoty (`cena_doba > 0`, `cena_zakupu > 0`, `kwota > 0`), poprawne daty (`data_do > data_od`), słowniki stanów (`stan IN ('sprawny', 'w_serwisie', 'sprzedany', 'wycofany')`, metody i statusy płatności).

### 2.2. Blokada nakładających się terminów (`EXCLUDE`) i transakcje ACID

Aby sama baza danych uniemożliwiała podwójne wypożyczenie tego samego egzemplarza w pokrywających się dniach, wykorzystano rozszerzenie `btree_gist` oraz indeksowane ograniczenie `EXCLUDE`:

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE rezerwacje ADD CONSTRAINT rezerwacje_brak_kolizji
    EXCLUDE USING gist (
        egzemplarz_id WITH =,
        daterange(data_od, data_do, '[)') WITH &&
    )
    WHERE (status <> 'anulowana');
```

Zastosowanie przedziału półotwartego `[)` oznacza, że zwrot sprzętu w dniu `2026-07-04` pozwala na kolejne wypożyczenie tej samej sztuki już od `2026-07-04`, natomiast próba rezerwacji w nakładającym się zakresie jest natychmiast odrzucana błędem `ExclusionViolation` (HTTP `409 Conflict` w API).

Dodatkowo wyzwalacz `trg_sprawdz_egzemplarz_przed_rezerwacja` (`BEFORE INSERT ON rezerwacje`) blokuje wypożyczenie egzemplarza będącego w serwisie lub sprzedanego. Operacje biznesowe realizowane są atomowo przez funkcje składowane w `sql/02_functions_triggers_views.sql`:
- `utworz_rezerwacje(...)` — blokuje wiersz egzemplarza (`FOR UPDATE OF e`), wstawia rezerwację oraz opłatę w jednej transakcji.
- `zloz_zamowienie(p_klient_id, p_egzemplarz_ids[], p_metoda)` — zakłada nagłówek zamówienia, w pętli blokuje każdą sztukę (`FOR UPDATE OF e`), weryfikuje stan `'sprawny'` i brak przyszłych rezerwacji, dopisuje rekord do `pozycje_zamowien`, zmienia stan egzemplarza na `'sprzedany'` i na końcu rejestruje płatność. Wyjątek rzucony na drugiej czy kolejnej sztuce automatycznie wycofuje (`ROLLBACK`) całe zamówienie wraz ze wcześniejszymi zmianami stanu egzemplarzy.
- Widoki `vw_dostepnosc_egzemplarzy` oraz `vw_pelne_rezerwacje` upraszczają odczyt stanu floty i pełnej historii wypożyczeń w endpointach API.

### 2.3. Indeksy uzasadnione planem wykonania (`EXPLAIN ANALYZE`)

W pliku `sql/03_indexes_and_reports.sql` zdefiniowano 4 indeksy wydajnościowe (`idx_egzemplarze_produkt_stan_miasto`, `idx_rezerwacje_klient_data`, częściowy `idx_rezerwacje_zalegle`, częściowy `idx_platnosci_oplacone_data`). Dwa kluczowe zapytania zweryfikowano rzeczywistym planem wykonania na zasianej bazie (`1500` rezerwacji, `ANALYZE` wykonane po seedzie):

**1) Historia rezerwacji klienta** (`WHERE klient_id = 1 ORDER BY data_od DESC`) — korzysta ze złożonego indeksu `idx_rezerwacje_klient_data (klient_id, data_od DESC)`:

```text
Sort  (cost=15.13..15.15 rows=5 width=26) (actual time=0.154..0.155 rows=5 loops=1)
  Sort Key: data_od DESC
  Sort Method: quicksort  Memory: 25kB
  -> Bitmap Heap Scan on rezerwacje  (cost=4.32..15.08 rows=5 width=26) (actual time=0.066..0.084 rows=5 loops=1)
       Recheck Cond: (klient_id = '1'::smallint)
       Heap Blocks: exact=5
       -> Bitmap Index Scan on idx_rezerwacje_klient_data  (cost=0.00..4.31 rows=5 width=0) (actual time=0.047..0.048 rows=5)
Execution Time: 0.261 ms
```

**2) Klienci z zaległymi zwrotami** (`WHERE zwrocono_at IS NULL AND status IN ('potwierdzona', 'aktywna') AND data_do < CURRENT_DATE`) — korzysta z małego **indeksu częściowego** `idx_rezerwacje_zalegle (data_do) WHERE zwrocono_at IS NULL AND status IN ('potwierdzona', 'aktywna')`, indeksującego wyłącznie niezwrócone pozycje:

```text
Index Scan using idx_rezerwacje_zalegle on rezerwacje  (cost=0.14..8.15 rows=1 width=16) (actual time=0.032..0.047 rows=12)
  Index Cond: (data_do < CURRENT_DATE)
  Buffers: shared hit=11
Execution Time: 0.071 ms
```

W obu przypadkach optymalizator unika pełnego sekwencyjnego skanowania tabeli (`Seq Scan`), ograniczając odczyt do kilku stron bufora i uzyskując czas wykonania poniżej `0,3 ms`.

### 2.4. Zestaw zapytań raportowych i rzeczywiste wyniki

#### Raport 1: Przychód miesięczny z funkcjami okna (`SUM(...) OVER` i `LAG(...) OVER`)

```sql
SELECT to_char(date_trunc('month', oplacono_at), 'YYYY-MM') AS miesiac,
       COUNT(*) AS liczba_platnosci,
       ROUND(SUM(kwota), 2) AS przychod,
       ROUND(COALESCE(SUM(kwota) FILTER (WHERE rezerwacja_id IS NOT NULL), 0), 2) AS przychod_wypozyczenia,
       ROUND(COALESCE(SUM(kwota) FILTER (WHERE zamowienie_id IS NOT NULL), 0), 2) AS przychod_sprzedaz,
       ROUND(SUM(SUM(kwota)) OVER (ORDER BY date_trunc('month', oplacono_at)), 2) AS przychod_narastajaco,
       ROUND(SUM(kwota) - LAG(SUM(kwota)) OVER (ORDER BY date_trunc('month', oplacono_at)), 2) AS zmiana_m_m
FROM platnosci
WHERE status = 'oplacona'
GROUP BY date_trunc('month', oplacono_at)
ORDER BY date_trunc('month', oplacono_at);
```

| Miesiąc | Płatności | Przychód (zł) | Wypożyczenia (zł) | Sprzedaż (zł) | Narastająco (zł) | Zmiana m/m (zł) |
|---|---|---|---|---|---|---|
| `2025-12` | 118 | 48 543,00 | 48 543,00 | 0,00 | 48 543,00 | *(brak)* |
| `2026-01` | 593 | 230 294,89 | 230 294,89 | 0,00 | 278 837,89 | +181 751,89 |
| `2026-02` | 481 | 177 589,81 | 161 957,52 | 15 632,29 | 456 427,70 | -52 705,08 |
| `2026-09` | 79 | 29 738,99 | 0,00 | 29 738,99 | 795 535,33 | +2 194,58 |
| `2026-10` | 63 | 24 654,99 | 0,00 | 24 654,99 | 820 190,32 | -5 084,00 |
| `2026-11` | 59 | 20 144,28 | 0,00 | 20 144,28 | 840 334,60 | -4 510,71 |

#### Raport 2: Najczęściej wypożyczany sprzęt (`DENSE_RANK() OVER`) — top 5

| Pozycja (`DENSE_RANK`) | ID | Nazwa produktu | Wypożyczenia | Łącznie dni |
|---|---|---|---|---|
| 1 | 36 | Narty biegowe Powder 300 | 34 | 134 |
| 1 | 26 | Narty skiturowe Peak 100 | 34 | 110 |
| 2 | 30 | Narty skiturowe Glacier 200 | 30 | 123 |
| 3 | 71 | Kajak turystyczny RiverRun 300 | 29 | 130 |
| 3 | 62 | Kajak pneumatyczny WaveRider 100 | 29 | 128 |

#### Raport 3 i 4: Wykorzystanie egzemplarzy (11.2026) oraz klienci z zaległymi zwrotami

- **Wykorzystanie egzemplarzy** (wyliczane funkcją `GREATEST(0, LEAST(r.data_do, m_end) - GREATEST(r.data_od, m_start))`): dla `2026-11` najwyższe obłożenie osiągnęły m.in. egzemplarze `GH-001-01` (`Rower górski TrailPro 100`, Łódź — `30/30` dni, `100,0%`) oraz `GH-002-01` (`Rower trekkingowy VeloMax 100`, Katowice — `100,0%`).
- **Zaległe zwroty** (`12` nieoddanych rezerwacji oznaczonych przy zasilaniu):

| Klient | Egzemplarz i produkt | Termin zwrotu | Dni spóźnienia |
|---|---|---|---|
| Cezary Berek | `GH-015-03` · Rower szosowy Cross 200 | `2026-05-27` | 185 |
| Piotr Bukowiec | `GH-030-01` · Narty skiturowe Glacier 200 | `2026-05-29` | 183 |
| Ewa Kabza | `GH-052-02` · Namiot rodzinny StormShield 300 | `2026-05-29` | 183 |
| Kazimierz Paśnik | `GH-027-02` · Narty freeride Frost 100 | `2026-05-30` | 182 |

---

## 3. Baza dokumentowa MongoDB — katalog, walidacja, indeksy i agregacje

### 3.1. Kolekcje i zróżnicowane struktury dokumentów

W bazie MongoDB (`gearhub`) utrzymywane są 3 kolekcje: `produkty` (110 dokumentów), `opinie` (900 dokumentów) oraz `zdarzenia` (10 500 dokumentów). Kolekcja `produkty` obsługuje 5 kategorii o odmiennych zestawach parametrów w zagnieżdżonym obiekcie `parametry` (rowery: `rama`, `rozmiar_kol`, `przerzutki`, `hamulce`, `waga_kg`; narty: `dlugosc_cm`, `promien_skretu_m`, `twardosc`, `wiazania`; namioty: `liczba_osob`, `waga_kg`, `wodoodpornosc_mm`, `konstrukcja`; kajaki: `liczba_miejsc`, `dlugosc_cm`, `material`, `ladownosc_kg`; akcesoria: `przeznaczenie` / `kompatybilne_z`, `waga_g`) oraz zagnieżdżone tablice `warianty` i `zdjecia`:

```json
{
  "sql_id": 1,
  "nazwa": "Rower górski TrailPro 100",
  "kategoria_kod": "rowery",
  "czy_akcesorium": false,
  "opis": "Rower górski TrailPro 100 - sprawdzony sprzęt z kategorii rowery.",
  "parametry": { "rama": "M", "rozmiar_kol": "29", "przerzutki": "Shimano Deore 1x12", "hamulce": "tarczowe hydrauliczne", "waga_kg": 13.4 },
  "warianty": [ { "rozmiar": "M", "kolor": "czarny" }, { "rozmiar": "M", "kolor": "niebieski" } ],
  "zdjecia": [ "https://cdn.gearhub.local/img/1_1.jpg", "https://cdn.gearhub.local/img/1_2.jpg" ]
}
```

Dla kontrastu produkt z kategorii `namioty` przechowuje zupełnie inne atrybuty w obiekcie `parametry`:

```json
{
  "sql_id": 39,
  "nazwa": "Namiot wyprawowy BaseCamp 100",
  "kategoria_kod": "namioty",
  "czy_akcesorium": false,
  "opis": "Namiot wyprawowy BaseCamp 100 - sprawdzony sprzęt z kategorii namioty.",
  "parametry": { "liczba_osob": 3, "waga_kg": 3.2, "wodoodpornosc_mm": 5000, "konstrukcja": "igloo" },
  "warianty": [ { "rozmiar": "L", "kolor": "zielony" }, { "rozmiar": "L", "kolor": "czarny" } ],
  "zdjecia": [ "https://cdn.gearhub.local/img/39_1.jpg", "https://cdn.gearhub.local/img/39_2.jpg" ]
}
```

### 3.2. Uzasadnienie decyzji: zagnieżdżanie vs referencje

- **Zagnieżdżono wewnątrz `produkty`** (`parametry`, `warianty`, `zdjecia`): liczba wariantów i zdjęć na produkt jest mała i ograniczona (1–4 elementy), a cykl życia tych danych jest ściśle związany z kartą produktu. Pobranie pełnego opisu zamyka się w pojedynczym odczycie dokumentu bez `$lookup`.
- **Zastosowano referencje**:
  - `sql_id` (`produkty`) łączy opis katalogowy z cenami i stanem fizycznych sztuk w PostgreSQL (ochrona transakcyjna ACID).
  - Kolekcja `opinie` odwołuje się przez `produkt_id` i `klient_id`, ponieważ liczba recenzji rośnie w sposób nieograniczony (zagnieżdżanie groziłoby przekroczeniem limitu 16 MB dokumentu oraz częstą relokacją na dysku), a każdy rekord posiada niezależny cykl zapisu i flagę `synced_neo4j` dla workera Outbox.
  - Kolekcja `zdarzenia` przechowuje logi wyświetleń, wyszukiwań i dodań do koszyka jako osobne lekkie dokumenty o dużym wolumenie zapisów (`insert_one`), co pozwala automatycznie usuwać stare wpisy przez indeks TTL na poziomie dokumentu.

### 3.3. Walidacja `$jsonSchema` i indeksy (złożony, tekstowy, TTL 90 dni)

Na kolekcji `produkty` aktywowano natywny walidator `$jsonSchema` (`validationLevel: "strict"`, `validationAction: "error"`, definicja w `mongo/schema_and_indexes.py` oraz `mongo/01_schema_and_indexes.js`), wymuszający wspólne pola wymagane dla każdej kategorii: `sql_id` (int >= 1), `nazwa`, `kategoria_kod` (`enum`), `czy_akcesorium` (`bool`), `opis`, niepusty obiekt `parametry`, min. 1 obiekt `{rozmiar, kolor}` w tablicy `warianty` oraz min. 1 element w `zdjecia`. Błędny dokument jest odrzucany przez MongoDB błędem zapisu o kodzie `121` (HTTP `422` w API).

| Kolekcja | Nazwa indeksu | Pola i typ | Przeznaczenie |
|---|---|---|---|
| `produkty` | `idx_produkty_sql_id_unique` | `{sql_id: 1}` (`unique`) | Złączenie z PostgreSQL i brak duplikatów |
| `produkty` | `idx_produkty_kategoria_akcesorium` | `{kategoria_kod: 1, czy_akcesorium: 1}` (**złożony**) | Filtrowanie katalogu i akcesoriów |
| `produkty` | `idx_produkty_text` | `{nazwa: "text", opis: "text", kategoria_kod: "text"}` (`default_language: "none"`) | Wyszukiwarka pełnotekstowa po nazwie i opisie bez błędnej angielskiej stemizacji polskich wyrazów |
| `opinie` | `idx_opinie_produkt_data` | `{produkt_id: 1, data: -1}` (**złożony**) | Najnowsze opinie na karcie produktu |
| `zdarzenia` | `idx_zdarzenia_ttl_90d` | `{timestamp: 1}`, `expireAfterSeconds: 7776000` (**TTL 90 dni**) | Automatyczne wygaszanie logów starszych niż 90 dni (pole `timestamp` zapisywane jako `BSON Date`) |
| `zdarzenia` | `idx_zdarzenia_kategoria_typ_ts` | `{kategoria_kod: 1, typ: 1, timestamp: -1}` (**złożony**) | Lejek konwersji i profil klienta |

Plany zapytań `explain()` w MongoDB potwierdzają wykorzystanie `IXSCAN` dla `idx_produkty_kategoria_akcesorium`, `idx_zdarzenia_kategoria_typ_ts` oraz skanu tekstowego `idx_produkty_text`.

### 3.4. Wyszukiwarka katalogu i 4 potoki agregacji

Endpoint `GET /api/mongo/products/search` łączy wyszukiwanie `$text` (parametr `q`) z filtrowaniem po polach w zagnieżdżonym obiekcie `parametry.*` oraz wariantach `warianty.kolor`. Przykładowe zapytanie z wymagań — **„rowery z ramą M i hamulcami tarczowymi”** (`?kategoria_kod=rowery&rama=M&hamulce=tarczowe`):

```json
[
  { "sql_id": 3, "nazwa": "Rower gravelowy Alpine 100", "parametry": { "rama": "M", "rozmiar_kol": "29", "przerzutki": "SRAM GX Eagle", "hamulce": "tarczowe mechaniczne", "waga_kg": 12.4 } },
  { "sql_id": 8, "nazwa": "Rower gravelowy Enduro 100", "parametry": { "rama": "M", "rozmiar_kol": "29", "przerzutki": "Shimano XT 2x11", "hamulce": "tarczowe hydrauliczne", "waga_kg": 17.4 } },
  { "sql_id": 16, "nazwa": "Rower górski Enduro 200", "parametry": { "rama": "M", "rozmiar_kol": "29", "przerzutki": "Shimano Deore 1x12", "hamulce": "tarczowe mechaniczne", "waga_kg": 20.4 } }
]
```

Zaimplementowane **4 potoki agregacji** (`mongo/aggregations.py` i `mongo/02_aggregations.js`) wykorzystują wszystkie wymagane operatory (`$group`, `$unwind`, `$lookup`, `$facet` i `$bucket`):

- **Potok 1 — Średnia ocena i liczba opinii na produkt** (`opinie` -> `$group` -> `$lookup` do `produkty` -> `$unwind` -> `$project`): top wyniki to `#35 Narty freeride CarveX 300` (śr. `4,75` z `8` opinii), `#48 Namiot rodzinny Horizon 200` (`4,67` / `3`), `#8 Rower gravelowy Enduro 100` (`4,60` / `5`) oraz `#26 Narty skiturowe Peak 100` (`4,42` / `12`).
- **Potok 2 — Lejek „wyświetlenie → koszyk” dla kategorii** (`zdarzenia` -> `$match` -> `$group` z warunkowym zliczaniem `$cond` i `$addToSet` unikalnych klientów):

| Kategoria | Wyświetlenia | Dodania do koszyka | Unikalni klienci (wyśw. / koszyk) | Konwersja zdarzeń |
|---|---|---|---|---|
| `akcesoria` | 1 876 | 712 | 220 / 209 | **37,95%** |
| `rowery` | 1 123 | 375 | 218 / 172 | **33,39%** |
| `narty` | 983 | 284 | 217 / 162 | **28,89%** |
| `namioty` | 1 150 | 275 | 218 / 153 | **23,91%** |
| `kajaki` | 965 | 191 | 220 / 127 | **19,79%** |

- **Potok 3 — Najpopularniejsze wyszukiwane frazy w tygodniu** (`zdarzenia`, `typ = "wyszukiwanie"`, okno 7 dni, `$group` po `$toLower: "$fraza"`): top 5 to (1) `"hamulce tarczowe"` — **95** wyszukań (80 klientów), (2) `"rower elektryczny"` — **93** (75 kl.), (3) `"rower górski rama m"` — **93** (71 kl.), (4) `"namiot 3 osobowy wodoodporny"` — **90** (73 kl.), (5) `"narty skiturowe"` — **85** (66 kl.).
- **Potok 4 — Fasetowa analiza wariantów i przedziałów ocen** (`produkty` -> `$lookup` do `opinie` -> `$facet` łączący `$unwind: "$warianty"` + `$group` oraz `$bucket` na przedziałach `[0.0, 2.5, 3.5, 4.2, 5.01]`):
  - Warianty wg koloru (`$unwind` + `$group`): `czarny` (88), `niebieski` (58), `zielony` (18), `szary` (9), `pomarańczowy` (7), `czerwony` (6).
  - Przedziały średnich ocen (`$bucket`): `[2.5, 3.5)` → **12** produktów (śr. 8,25 opinii), `[3.5, 4.2)` → **67** produktów (śr. 8,51 opinii), `[4.2, 5.01)` → **31** produktów (śr. 7,45 opinii).

---

## 4. Baza grafowa Neo4j — rekomendacje, ścieżki i Graph Data Science

Model grafowy (`neo4j/constraints.cypher`) zawiera węzły `:Klient`, `:Produkt`, `:Kategoria`, `:Miasto` z ograniczeniami `CREATE CONSTRAINT ... IS UNIQUE` na ich identyfikatorach. Zasilanie z `data/seed_neo4j.py` oraz synchronizacja przyrostowa używają instrukcji `MERGE`, co gwarantuje pełną idempotentność zapisu.

[DIAGRAM_NEO4J]

Zrealizowano **8 zapytań Cypher** (`neo4j/queries.cypher`), wykorzystujących agregacje, `WITH`, `OPTIONAL MATCH`, ścieżki zmiennej długości, `reduce` oraz **GDS PageRank**:

- **Q1 — „Klienci, którzy wypożyczyli X, wypożyczyli też…”** (z odfiltrowaniem produktów już posiadanych/wypożyczonych przez pytającego klienta `klient_id = 1`, `produkt_id = 1`):

```cypher
MATCH (target:Produkt {produkt_id: $produkt_id})<-[:WYPOZYCZYL]-(inny:Klient)-[:WYPOZYCZYL]->(rek:Produkt)
WHERE rek.produkt_id <> target.produkt_id
  AND ($klient_id IS NULL OR (inny.klient_id <> $klient_id AND NOT EXISTS {
      MATCH (:Klient {klient_id: $klient_id})-[:WYPOZYCZYL|KUPIL]->(rek)
  }))
WITH rek, count(DISTINCT inny) AS wspolni_klienci
OPTIONAL MATCH (:Klient)-[oc:OCENIL]->(rek)
RETURN rek.produkt_id AS produkt_id, rek.nazwa AS nazwa, wspolni_klienci,
       coalesce(round(avg(oc.ocena), 2), 0.0) AS srednia_ocena
ORDER BY wspolni_klienci DESC, srednia_ocena DESC, produkt_id ASC LIMIT $limit;
```

Rzeczywisty wynik (`produkt_id=1`, `klient_id=1`): `#7 Rower trekkingowy Cross 100` (4 wspólnych klientów, śr. `3,82`), `#12 Rower trekkingowy Summit 200` (3, śr. `4,0`), `#63 Kajak turystyczny Lagoon 100` (3, śr. `4,0`), `#18 Rower gravelowy VeloMax 300` (3, śr. `3,75`).

- **Q3 — Rekomendacja akcesoriów do koszyka do 2 kroków (`[:PASUJE_DO*1..2]`)** dla `koszyk_ids = [1]`:
  - Krok 1: `#78 Bagażnik tylny TourRack` → ścieżka `[Bagażnik tylny TourRack -> Rower górski TrailPro 100]` (ocena `3,78`).
  - Krok 2 (pośredni): `#98 Torba na bagażnik TopCase` → `[Torba na bagażnik TopCase -> Bagażnik tylny TourRack -> Rower górski TrailPro 100]` (`4,00`) oraz `#97 Sakwa wodoodporna 25L` → ten sam łańcuch (`3,78`).

- **Q4 — 5 najbardziej podobnych klientów** dla `klient_id = 1` (miara `2 * wspolne_wypozyczenia + zblizone_oceny` przy `abs(o1 - o2) <= 1`):
  `#77 Przemysław Jas` (Katowice, wynik `6`), `#121 Ernest Korek` (Kraków, `6`), `#153 Radosław Maron` (Kraków, `6`), `#197 Jerzy Bieniak` (Poznań, 2 wsp. wyp. + 2 zbliżone oceny = `6`), `#73 Jerzy Kazimierczyk` (Łódź, `5`).

- **Q5 — Najbliższa wypożyczalnia według sumy kilometrów** (`(start)-[:POLACZENIE*0..8]-(cel)` bez cykli i `reduce(dystans = 0, r IN relationships(path) | dystans + r.km)`):
  Dla startu w Krakowie (`miasto_id = 1`) trasa do Gdańska zwraca **`620 km`** w 3 skokach (`Kraków -> Katowice -> Łódź -> Gdańsk`: `80 + 200 + 340 = 620`), trafnie odrzucając krótszą pod względem liczby krawędzi, lecz dłuższą drogowo trasę 2-skokową przez Warszawę (`295 + 340 = 635 km`).

- **Q8 — Algorytm Graph Data Science `gds.pageRank.stream`**:
  Na rzutowanym grafie nieskierowanym aktywności klientów oraz skierowanych relacji kompatybilności `PASUJE_DO` czołówkę rankingu centralności tworzą: `#36 Narty biegowe Powder 300` (`2.3556`), `#26 Narty skiturowe Peak 100` (`2.2595`), `#58 Namiot trekkingowy StormShield 400` (`2.2230`), `#4 Rower elektryczny Summit 100` (`2.2104`) i `#62 Kajak pneumatyczny WaveRider 100` (`2.1837`).

---

## 5. Integracja trzech baz, synchronizacja Outbox i funkcje przekrojowe

### 5.1. Mechanizm synchronizacji: Transactional Outbox

W projekcie zastosowano wzorzec **Transactional Outbox** (`app/services/outbox_worker.py`). Wyzwalacze `AFTER INSERT` w PostgreSQL (`trg_outbox_rezerwacja`, `trg_outbox_pozycja_zamowienia`, `trg_outbox_klient_adres`) zapisują zdarzenia domenowe do tabeli `outbox_events (synced_neo4j, synced_mongo)` **w tej samej transakcji ACID**, co rezerwacja, pozycja zamówienia czy adres klienta. Nowe recenzje dodawane w MongoDB otrzymują flagę `synced_neo4j: false`.

Asynchroniczny `OutboxWorker` działa w tle co 3 s (z wyłączną blokadą doradczą PostgreSQL `pg_try_advisory_lock(774411)` zapobiegającą wyścigom) i przenosi oczekujące rekordy z `outbox_events` do Neo4j i MongoDB oraz z `opinie` do Neo4j.

> **Co się stanie, gdy zapis do SQL się uda, a do Neo4j nie — i jak system wraca do spójności?**
> 1. Transakcja w PostgreSQL kończy się sukcesem (`COMMIT`): rezerwacja/zamówienie oraz płatność są bezpiecznie utrwalone wraz ze zdarzeniem w `outbox_events` (`synced_neo4j = FALSE`, `synced_mongo = FALSE`). Awaria Neo4j nie blokuje sprzedaży ani wypożyczeń.
> 2. Strumień do MongoDB działa niezależnie: `OutboxWorker` przenosi log do kolekcji `zdarzenia` (z unikalnym `outbox_event_id`, ustawiając `synced_mongo = TRUE`), natomiast przy próbie połączenia z Neo4j przechwytuje wyjątek i pozostawia `synced_neo4j = FALSE` na kolejnych cyklach. W tym oknie rekomendacje w Neo4j pozostają w modelu *eventual consistency*.
> 3. Po przywróceniu dostępności Neo4j kolejny cykl workera (lub ręczne `POST /api/sync/trigger`) pobiera zaległe rekordy z `outbox_events` (po indeksie częściowym `idx_outbox_pending_neo4j`) oraz niezsynchronizowane opinie z MongoDB i wykonuje idempotentne operacje `MERGE`. Nawet powtórne wykonanie komunikatu po błędzie sieciowym nie tworzy duplikatów relacji ani dokumentów. Scenariusz ten jest automatycznie weryfikowany testem `test_outbox_sync_and_neo4j_outage_recovery`.

### 5.2. Trzy funkcje przekrojowe (FastAPI)

| Funkcja przekrojowa i endpoint | Rola PostgreSQL | Rola MongoDB | Rola Neo4j |
|---|---|---|---|
| **1. Strona produktu** · `GET /api/products/{id}/card` | Cennik (`cena_doba`, `cena_zakupu`) i dostępność sztuk wg miast (`vw_dostepnosc_egzemplarzy`) | Pełny opis, `parametry`, `warianty`, `zdjecia`, średnia i lista opinii + zapis logu wyświetlenia | Kompatybilne akcesoria (`PASUJE_DO*1..2`) oraz rekomendacje „kupili też” |
| **2. Najbliższy dostępny sprzęt** · `GET /api/products/{id}/nearest` | Wyznaczenie miast posiadających sprawny egzemplarz wolny w zadanym `daterange` `[data_od, data_do)` | *(opcjonalnie nazwa z karty produktu)* | Wyliczenie najkrótszych tras `POLACZENIE` od miasta klienta do wskazanych wypożyczalni |
| **3. Profil klienta** · `GET /api/clients/{id}/profile` | Dane klienta i jego historia rezerwacji oraz zamówień | Ostatnio przeglądane produkty i koszyk z `zdarzenia` | Personalizowane rekomendacje sprzętu na podstawie podobnych klientów |

Przykładowy wynik funkcji 2 (`GET /api/products/25/nearest?klient_id=1&data_od=2026-07-01&data_do=2026-07-04` dla produktu narciarskiego): PostgreSQL zwraca miasta z wolną sztuką (m.in. Wrocław, Katowice, Kraków, Zakopane), a Neo4j wylicza dla klienta #1 (zamieszkałego we Wrocławiu) najbliższą wypożyczalnię we **Wrocławiu** (`dystans_km: 0`, `wolne_egzemplarze: 1`), a w dalszej kolejności **Katowice** (`195 km`), **Kraków** (`275 km`) i **Zakopane** (`383 km`).

---

## 6. Weryfikacja testami, wnioski projektowe i wykorzystanie AI

### 6.1. Testy automatyczne (`pytest`)

W katalogu `tests/` utrzymywane są 4 moduły testów integracyjnych uruchamiane na żywych kontenerach (`docker compose exec api pytest -v` — **26/26 testów `PASSED`**):
- `test_sql_module.py` (5 testów): blokada `EXCLUDE` przy nakładających się dniach i dopuszczenie rezerwacji stycznej w dniu zwrotu, wycofanie całej transakcji `zloz_zamowienie` przy błędnej drugiej pozycji, weryfikacja wyzwalaczy Outbox oraz wykonywalności `03_indexes_and_reports.sql`.
- `test_mongo_module.py` (5 testów): weryfikacja 110 produktów w 5 kategoriach, walidacji `$jsonSchema` (kod `121` / HTTP `422`), indeksów (złożony, tekstowy, TTL `7776000 s` na typie `datetime`), wyszukiwarki katalogu i wszystkich 4 agregacji.
- `test_neo4j_queries.py` (11 testów): poprawność rekomendacji Q1–Q7, łańcuchów 2-krokowych `PASUJE_DO`, najkrótszej trasy, PageRank GDS oraz skryptu `queries.cypher`.
- `test_api_and_outbox.py` (5 testów): `/health` wszystkich 3 baz, 3 endpointy przekrojowe bez fallbacku oraz pełna symulacja awarii Neo4j i powrotu do spójności przez `OutboxWorker`.

### 6.2. Wnioski — co było łatwe, a co trudne w każdej z baz

- **PostgreSQL:** Bardzo naturalne i pewne egzekwowanie spójności finansowej oraz analityki za pomocą funkcji okna (`OVER`, `LAG`, `DENSE_RANK`). Najwięcej uwagi wymagało poprawne zaprojektowanie ograniczenia `EXCLUDE USING gist` (wymagającego `btree_gist` oraz półotwartych przedziałów `[)`) oraz uniknięcie wyścigów przy współbieżnym dostępie dzięki `FOR UPDATE` i blokadzie doradczej `pg_try_advisory_lock`.
- **MongoDB:** Bardzo wygodne modelowanie zróżnicowanych parametrów dla 5 kategorii bez migracji kolumn i nadmiarowych `JOIN`-ów. Trudniejsze okazały się niuanse typów i operatorów: indeks TTL wymaga ścisłego typu `BSON Date` (napis ISO nie uruchamia usuwania), wyszukiwarka polskojęzyczna potrzebuje `default_language: "none"` zamiast domyślnego stemmera angielskiego, a w potoku `$bucket`/`$group` operator `$round` musi zostać przeniesiony do osobnego etapu `$project`.
- **Neo4j:** Wyjątkowo zwięzły i czytelny zapis zapytań wielokrokowych (`[:PASUJE_DO*1..2]`) oraz podobieństwa użytkowników względem równoważnych zapytań rekurencyjnych w SQL. Wyzwaniem było eliminowanie cykli w ścieżkach o zmiennej długości (`single(x IN nodes(path) WHERE x = m)`), obsługa `NULL` przy sortowaniu ocen (`coalesce`) oraz zagwarantowanie idempotentności synchronizacji przez unikalne klucze w `MERGE`.

### 6.3. Informacja o wykorzystaniu narzędzi AI

Podczas realizacji projektu narzędzia AI były wykorzystywane jako wsparcie przy generowaniu szkieletu konfiguracji Docker Compose i struktury aplikacji FastAPI, budowie deterministycznego generatora danych testowych w `Faker`, opracowaniu testów jednostkowo-integracyjnych oraz redakcji i formatowaniu dokumentacji. Wszystkie skrypty DDL/DML, potoki agregacji MongoDB, zapytania Cypher oraz plany wykonania `EXPLAIN` zostały uruchomione na działających bazach danych, zweryfikowane pod kątem poprawności biznesowej i opanowane przez zespół.
