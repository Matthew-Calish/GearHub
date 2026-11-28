# GearHub

Platforma wypożyczalni i sprzedaży sprzętu sportowego zrealizowana w architekturze **polyglot persistence** w języku **Python (FastAPI)** z wykorzystaniem trzech silników bazodanowych: **PostgreSQL 16**, **MongoDB 7** oraz **Neo4j 5**. Całe środowisko uruchomieniowe działa w kontenerach **Docker Compose** — bez konieczności lokalnej instalacji baz danych czy interpretera Pythona.

> **Spis treści:** [Architektura](#architektura-systemu) · [Wymagania](#wymagania-wstępne) · [Uruchomienie](#uruchomienie-projektu) · [Przegląd API](#przegląd-api-i-interfejsów) · [Testy i praca z kodem](#testy-i-codzienna-praca) · [Połączenia z bazami](#połączenia-z-bazami-danych) · [Struktura repozytorium](#struktura-repozytorium)

---

## Architektura systemu

```text
  Klient HTTP / Swagger UI (:8000/docs)
                  │
                  ▼
       FastAPI + OutboxWorker (Python 3.13)
        ├──► PostgreSQL 16  ──(outbox_events / wyzwalacze)──┐
        ├──► MongoDB 7      ──(opinie: synced_neo4j=false)──┼──► OutboxWorker (co 3 s)
        └──► Neo4j 5 + GDS  ◄───────────────────────────────┘
```

| Baza danych | Zakres danych | Kluczowa rola w systemie |
|---|---|---|
| **PostgreSQL 16** | Klienci, adresy, miasta, cennik, fizyczne egzemplarze, rezerwacje, zamówienia, płatności, `outbox_events` | Jedyne źródło prawdy o finansach i dostępności sprzętu (ACID, schemat 3NF, ograniczenie `EXCLUDE` blokujące nakładające się terminy) |
| **MongoDB 7** | Katalog produktów (parametry specyficzne dla kategorii, warianty, zdjęcia), opinie klientów, logi zdarzeń | Przechowywanie zmiennych struktur dokumentów, walidacja `$jsonSchema`, wyszukiwarka pełnotekstowa, TTL (90 dni) i agregacje |
| **Neo4j 5 + GDS** | Graf relacji `Klient`–`Produkt`–`Kategoria`–`Miasto` (`WYPOZYCZYL`, `KUPIL`, `OCENIL`, `PASUJE_DO`, `POLACZENIE`) | Rekomendacje wieloskokowe (akcesoria do 2 kroków), podobieństwo klientów, najkrótsze trasy między miastami i ranking PageRank |

Spójność pomiędzy silnikami zapewniają wspólne identyfikatory: `klient_id` (`INT`), `produkt_id` (`INT`, w MongoDB zapisywane jako `sql_id`), `miasto_id` (`INT`) oraz `kategoria_kod` (`rowery`, `narty`, `namioty`, `kajaki`, `akcesoria`).

---

## Wymagania wstępne

- **Docker Desktop** (Windows / macOS) lub **Docker Engine + Docker Compose v2** (Linux).
- Wolne porty na hoście: `8000` (API), `5432` (PostgreSQL), `27017` (MongoDB), `7474` i `7687` (Neo4j).

---

## Uruchomienie projektu

Wszystkie poniższe polecenia wykonuj w katalogu `GearHub/`.

### 1. Pierwsze uruchomienie (inicjalizacja kontenerów i danych)

```bash
docker compose up -d --build
docker compose exec api python -m data.seed_sql
docker compose exec api python -m data.seed_mongo
docker compose exec api python -m data.seed_neo4j
```

| Krok | Działanie |
|---|---|
| `docker compose up -d --build` | Pobiera obrazy baz, buduje kontener API i uruchamia wszystkie 4 usługi w tle (pierwsze uruchomienie trwa ok. 1–3 min). |
| `python -m data.seed_sql` | Zakłada schemat PostgreSQL (tabele 3NF, `EXCLUDE`, funkcje ACID, wyzwalacze, widoki, indeksy) i ładuje dane testowe. |
| `python -m data.seed_mongo` | Tworzy walidację `$jsonSchema`, indeksy (złożone, tekstowy `$text`, TTL 90 dni) i zasila kolekcje MongoDB. |
| `python -m data.seed_neo4j` | Ustawia ograniczenia `IS UNIQUE` oraz ładuje węzły i relacje do Neo4j. |

Skrypty zasilające są idempotentne i generują jeden spójny zestaw danych (`data/common_data.py` oparty na `Faker("pl_PL")`): **220** klientów w 8 miastach, **110** produktów w 5 kategoriach, **1 042** egzemplarze, **1 500** rezerwacji, **700** zamówień, **900** opinii oraz **10 500** zdarzeń aktywności.

### 2. Kolejne uruchomienia

Obraz serwera oraz wolumeny baz danych są już zapisane lokalnie, dlatego do wznowienia pracy wystarczy jedno polecenie:

```bash
docker compose up -d
```

### 3. Zatrzymywanie i czyszczenie środowiska

| Polecenie | Kontenery i sieć | Dane w bazach (wolumeny) | Kiedy stosować |
|---|---|---|---|
| `docker compose stop` | Zatrzymane (wstrzymane) | **Zachowane** | Krótka przerwa w pracy — najszybszy ponowny start przez `docker compose up -d` |
| `docker compose down` | Zatrzymane i usunięte | **Zachowane** | Zakończenie pracy i zwolnienie zasobów systemu |
| `docker compose down -v` | Usunięte **razem z wolumenami** | **Usunięte** | Konieczność czystego odbudowania baz od zera (np. po zmianach w `sql/*.sql`); wymaga ponownego `up -d` oraz skryptów `seed_*` |

---

## Przegląd API i interfejsów

### Dokumentacja interaktywna — Swagger UI (`http://localhost:8000/docs`)

Najwygodniejszym sposobem testowania endpointów z poziomu przeglądarki jest Swagger UI (**Wybrany endpoint → Try it out → Execute**):

- **System i funkcje przekrojowe (łączenie 2–3 baz):**
  - `GET /health` — kontrola połączenia z PostgreSQL, MongoDB i Neo4j.
  - `GET /api/products/{produkt_id}/card` (np. `produkt_id=1`, opcjonalnie `klient_id=1`) — opis i opinie (MongoDB) + cennik i wolne sztuki (SQL) + rekomendacje i akcesoria (Neo4j).
  - `GET /api/products/{produkt_id}/nearest` (np. `produkt_id=25`, `klient_id=1`, `data_od=2026-07-01`, `data_do=2026-07-04`) — najbliższa wypożyczalnia z wolnym egzemplarzem w zadanym terminie.
  - `GET /api/clients/{klient_id}/profile` (np. `klient_id=1`) — historia transakcji (SQL), ostatnio oglądane (MongoDB) i rekomendacje (Neo4j).
- **PostgreSQL (`/api/sql/*`):**
  - `GET /api/sql/clients`, `GET /api/sql/units` — lista klientów z adresami oraz dostępność egzemplarzy (obsługa filtrów i paginacji).
  - `POST /api/sql/rentals`, `POST /api/sql/orders` — rezerwacja z bazodanową blokadą kolizji `EXCLUDE` oraz atomowe złożenie zamówienia (ACID).
  - `GET /api/sql/reports/monthly-revenue`, `/top-rented`, `/utilization`, `/overdue-returns`, `/explain` — raporty analityczne (m.in. `OVER`, `LAG`, `DENSE_RANK`) i plany `EXPLAIN (ANALYZE, BUFFERS)`.
- **MongoDB (`/api/mongo/*`):**
  - `GET /api/mongo/products/search` (np. `kategoria_kod=rowery&rama=M&hamulce=tarczowe` lub `q=wyprawowy`) — wyszukiwarka katalogu łącząca `$text` i parametry kategorii.
  - `POST /api/mongo/products` — dodanie dokumentu z walidacją egzekwowaną przez `$jsonSchema` w MongoDB (błąd walidacji zwraca HTTP `422`).
  - `GET /api/mongo/analytics/ratings`, `/funnel`, `/top-phrases`, `/facets` — 4 potoki agregacji (`$group`, `$lookup`, `$unwind`, `$facet`, `$bucket`).
- **Neo4j (`/api/graph/*`) i synchronizacja (`/api/sync/*`):**
  - `GET /api/graph/products/{id}/also-rented`, `/also-bought`, `/cart/accessories`, `/clients/{id}/similar`, `/cities/nearest`, `/analytics/pagerank` — zapytania grafowe Cypher i PageRank GDS.
  - `GET /api/sync/status`, `POST /api/sync/trigger`, `POST /api/sync/demo/review` — podgląd i ręczne wyzwolenie kolejki `OutboxWorker`.

### Neo4j Browser (`http://localhost:7474`)

Przy logowaniu ustaw **Connect URL** na `bolt://localhost:7687` (użytkownik: `neo4j`, hasło: `gearhub_secret`). Przykładowe zapytanie podglądowe:

```cypher
MATCH path = (akc:Produkt {czy_akcesorium: true})-[:PASUJE_DO*1..2]->(p:Produkt {produkt_id: 1})
RETURN path
```

---

## Testy i codzienna praca

| Zadanie | Polecenie | Opis |
|---|---|---|
| Uruchomienie pełnych testów integracyjnych | `docker compose exec api pytest -v` | Wykonuje zestaw testów (`tests/test_*.py`) bezpośrednio na działających bazach danych |
| Sprawdzenie stanu kontenerów | `docker compose ps` | Wyświetla status usług (`Up` / `healthy`) oraz zmapowane porty |
| Podgląd logów serwera API | `docker compose logs -f api` | Strumieniuje logi FastAPI i workera Outbox (`Ctrl+C` kończy podgląd) |
| Zastosowanie zmian w kodzie Pythona | *(automatyczne)* | Kontener `api` działa w trybie `uvicorn --reload` i sam przeładowuje zmiany w katalogach projektu |
| Przebudowa obrazu po zmianie zależności | `docker compose up -d --build` | Wymagane po dodaniu nowych bibliotek do `requirements.txt` lub zmianach w `Dockerfile` |

<details>
<summary>Opcjonalnie: lokalne środowisko Pythona (.venv) pod IDE i skrypty raportowe</summary>

Jeśli chcesz uruchamiać skrypty z hosta (np. generatory PDF w `raport/`) lub mieć podpowiadanie składni w edytorze:

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

```bash
# Linux / macOS
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Aby uruchomić samo API lokalnie (`uvicorn app.main:app --reload`) bez kontenera `api`, postaw wcześniej same bazy: `docker compose up -d postgres mongo neo4j`. Domyślne zmienne środowiskowe można opcjonalnie nadpisać, kopiując `.env.example` do `.env`.

</details>

---

## Połączenia z bazami danych

Parametry do podpięcia zewnętrznych klientów (DBeaver, pgAdmin, MongoDB Compass, `psql`, `mongosh`):

| Usługa | Host i port | Baza / Użytkownik | Hasło | Connection URI |
|---|---|---|---|---|
| **FastAPI (Swagger UI)** | `localhost:8000` | — | — | `http://localhost:8000/docs` |
| **PostgreSQL 16** | `localhost:5432` | `gearhub` / `gearhub` | `gearhub_secret` | `postgresql://gearhub:gearhub_secret@localhost:5432/gearhub` |
| **MongoDB 7** | `localhost:27017` | `gearhub` / `gearhub` | `gearhub_secret` | `mongodb://gearhub:gearhub_secret@localhost:27017/gearhub?authSource=admin` |
| **Neo4j 5 (HTTP / Bolt)** | `7474` / `7687` | `neo4j` | `gearhub_secret` | `bolt://localhost:7687` |

> **Uwaga dotycząca MongoDB:** użytkownik root jest uwierzytelniany w bazie `admin`, dlatego zewnętrzny connection string musi zawierać parametr `?authSource=admin`.

---

## Struktura repozytorium

```text
GearHub/
├── app/
│   ├── routers/             # Endpointy HTTP FastAPI (SQL, MongoDB, Neo4j, integracja)
│   ├── services/            # Logika dostępu do baz oraz asynchroniczny OutboxWorker
│   ├── config.py            # Konfiguracja połączeń (pydantic-settings)
│   ├── db.py                # Kontener zależności aplikacji
│   └── main.py              # Punkt wejścia FastAPI i /health
├── sql/                     # Skrypty PostgreSQL (3NF, EXCLUDE, funkcje, wyzwalacze, widoki, raporty)
├── mongo/                   # Walidacja $jsonSchema, indeksy, potoki agregacji oraz skrypty mongosh
├── neo4j/                   # Ograniczenia IS UNIQUE i zapytania Cypher (bez __init__.py!)
├── data/                    # Generator danych (common_data.py) oraz skrypty seed_sql / seed_mongo / seed_neo4j
├── tests/                   # Testy integracyjne pytest (SQL, MongoDB, Neo4j, API + Outbox)
├── raport/                  # Dokumentacja końcowa, generatory PDF/slajdów i scenariusz pokazu na żywo
├── docker-compose.yml       # Definicja 4 kontenerów i wolumenów trwałych
├── Dockerfile               # Obraz serwera FastAPI
└── requirements.txt         # Zależności Pythona
```

> **Uwaga techniczna:** w katalogu `neo4j/` celowo **nie ma** pliku `__init__.py`, aby nie przesłaniać oficjalnego sterownika Pythona o nazwie `neo4j`.
