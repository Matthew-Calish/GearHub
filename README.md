# GearHub

Platforma wypożyczalni i sprzedaży sprzętu sportowego zbudowana w Pythonie (FastAPI) na trzech bazach danych: **PostgreSQL**, **MongoDB** i **Neo4j**.

## Uruchomienie środowiska

1. Skopiuj plik `.env.example` jako `.env` (w PowerShell):
   ```powershell
   Copy-Item .env.example .env
   ```

2. Postaw kontenery z bazami w Dockerze:
   ```powershell
   docker compose up -d
   docker compose ps
   ```
   Skrypty w `sql/` uruchamiają się automatycznie tylko przy pierwszym starcie na pustym wolumenie `pg_data`. Po zmianach w plikach `sql/*.sql` trzeba zresetować wolumeny:
   ```powershell
   docker compose down -v
   docker compose up -d
   ```

3. Utwórz środowisko Pythona i zainstaluj zależności:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

4. Zasilenie baz spójnymi danymi testowymi (`data/common_data.py` generuje deterministyczny zestaw: 220 klientów, 110 produktów, 330+ egzemplarzy, 2200 rezerwacji/zamówień bez kolizji terminów oraz 10 500 zdarzeń):
   ```powershell
   python -m data.seed_neo4j
   ```
   Funkcja `generate_dataset()` w `data/common_data.py` może być użyta analogicznie przez skrypty `seed_sql.py` i `seed_mongo.py`.

5. Uruchomienie serwera FastAPI (lokalnie lub przez Docker `docker compose up -d --build`):
   ```powershell
   uvicorn app.main:app --reload
   ```
   Dokumentacja interaktywna Swagger UI dostępna jest pod adresem `http://localhost:8000/docs`.
   Główne endpointy integracyjne:
   - `GET /health` - status połączeń z PostgreSQL, MongoDB i Neo4j
   - `GET /api/products/{id}/card` - strona produktu (MongoDB + SQL + Neo4j)
   - `GET /api/products/{id}/nearest` - najbliższa wypożyczalnia ze sprzętem (Neo4j + SQL)
   - `GET /api/clients/{id}/profile` - profil klienta (SQL + MongoDB + Neo4j)
   - `GET /api/sync/status`, `POST /api/sync/trigger`, `POST /api/sync/demo/rental`, `POST /api/sync/demo/review` - podgląd i testowanie synchronizacji Outbox

6. Uruchomienie testów (wymaga działających kontenerów i załadowanych danych Neo4j):
   ```powershell
   pytest -v
   ```

### Porty i dane dostępowe

| Usługa | Adres / Port | Login / Hasło | Connection string |
|---|---|---|---|
| PostgreSQL 16 | `localhost:5432` (baza `gearhub`) | `gearhub` / `gearhub_secret` | `postgresql://gearhub:gearhub_secret@localhost:5432/gearhub` |
| MongoDB 7 | `localhost:27017` (baza `gearhub`) | `gearhub` / `gearhub_secret` | `mongodb://gearhub:gearhub_secret@localhost:27017/gearhub?authSource=admin` |
| Neo4j 5 (Browser) | `http://localhost:7474` | `neo4j` / `gearhub_secret` | - |
| Neo4j 5 (Bolt) | `bolt://localhost:7687` | `neo4j` / `gearhub_secret` | `bolt://localhost:7687` |

Uwaga: kontener `mongo:7` tworzy użytkownika głównego w bazie `admin`, dlatego `MONGO_URI` musi zawierać `?authSource=admin` (bez tego pojawi się błąd `AuthenticationFailed`).

## Struktura repozytorium

- `docker-compose.yml` - definicja kontenerów PostgreSQL 16, MongoDB 7 oraz Neo4j 5 (z wtyczkami APOC i GDS).
- `.env.example` - domyślne zmienne środowiskowe do lokalnego uruchomienia.
- `requirements.txt` - zależności Pythona (`fastapi`, `uvicorn`, `pydantic-settings`, `neo4j`, `psycopg[binary]`, `pymongo`, `faker`, `pytest`, `httpx`).
- `sql/` - skrypty PostgreSQL. Plik `00_common_contract.sql` tworzy słownik `miasta` i tabelę `outbox_events`. Kolejne skrypty warto nazywać z prefiksem `01_...`, `02_...`, żeby wykonywały się po `00_common_contract.sql`.
- `mongo/` - definicje kolekcji, walidacji `$jsonSchema`, indeksów i agregacji MongoDB.
- `neo4j/` - skrypty Cypher (`constraints.cypher`, `queries.cypher`). Nie należy tu tworzyć pliku `__init__.py`, ponieważ przesłoniłby pakiet `neo4j` instalowany z `pip`.
- `data/` - wspólny generator danych testowych (Faker) dla wszystkich trzech baz.
- `app/services/` i `app/routers/` - logika biznesowa i endpointy podzielone na moduły `sql_*`, `mongo_*`, `neo4j_*` oraz `outbox_worker` i `integration_*`.
- `raport/` - materiały do raportu z projektu (`koncepcja.md`).
- `tests/` - testy jednostkowe i integracyjne.

## Ustalenia integracyjne między bazami

### 1. Wspólne identyfikatory
- **Klient:** `klient_id` (`INT` z PostgreSQL) w SQL, w `opinie`/`zdarzenia` w MongoDB oraz na węźle `(:Klient {klient_id})` w Neo4j.
- **Produkt:** `produkt_id` (`INT` z PostgreSQL) w SQL, jako `sql_id` w kolekcji `produkty` (oraz `produkt_id` w `opinie`/`zdarzenia`) w MongoDB i `(:Produkt {produkt_id})` w Neo4j.
- **Kategoria:** wspólny kod tekstowy `kategoria_kod` w MongoDB i `(:Kategoria {kategoria_kod})` w Neo4j z listy: `rowery`, `narty`, `namioty`, `kajaki`, `akcesoria`.
- **Miasto:** `miasto_id` (`INT`) z tabeli `miasta` w SQL oraz `(:Miasto {miasto_id})` w Neo4j.

### 2. Wymagania w schemacie SQL i MongoDB pod integrację
- W SQL tabele `adresy` oraz `egzemplarze` powinny mieć klucz obcy `miasto_id REFERENCES miasta(miasto_id)` (potrzebne do wyznaczania najbliższej wypożyczalni z wolnym sprzętem).
- Produkty z kategorii `akcesoria` również powinny mieć rekordy w tabeli `egzemplarze`, aby przechodziły przez wspólną transakcję zamówienia.
- W MongoDB kolekcja `opinie` powinna zawierać pole `opinia_id` oraz flagę `synced_neo4j: false` (worker synchronizuje na jej podstawie relacje `:OCENIL` do Neo4j).
- W MongoDB kolekcja `zdarzenia` używa indeksu TTL (np. 90 dni), więc generator danych testowych powinien losować daty z ostatnich 60 dni (z większą liczbą wpisów z ostatnich 7 dni pod zapytania tygodniowe). Wpisy trafiające z Outboxa używają `outbox_event_id` do idempotentnego zapisu (`upsert`).

### 3. Skrzynka nadawcza (`outbox_events`)
Tabela `outbox_events` (utworzona w `sql/00_common_contract.sql`) służy do synchronizacji zmian po zatwierdzeniu transakcji w SQL. Ponieważ `rezerwacje` i `pozycje_zamowien` wskazują na `egzemplarz_id`, zapis do `outbox_events` pobiera `produkt_id` przez `JOIN egzemplarze`.

Oczekiwane typy zdarzeń (`event_type`) i formaty `payload` (`JSONB`):
- `KLIENT_ZAPISANY`: `{"klient_id": 1, "imie": "Jan", "nazwisko": "Kowalski", "miasto_id": 2}`
- `PRODUKT_ZAPISANY`: `{"produkt_id": 10, "nazwa": "Rower Trail", "kategoria_kod": "rowery", "czy_akcesorium": false}`
- `REZERWACJA_UTWORZONA`: `{"rezerwacja_id": 100, "klient_id": 1, "produkt_id": 10, "data": "2026-06-01", "liczba_dni": 3}`
- `ZAMOWIENIE_UTWORZONE`: `{"zamowienie_id": 200, "klient_id": 1, "produkt_id": 10, "data": "2026-06-01", "ilosc": 1}`
