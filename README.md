# GearHub

Platforma wypożyczalni i sprzedaży sprzętu sportowego w **Pythonie (FastAPI)** na trzech bazach: **PostgreSQL**, **MongoDB** i **Neo4j**.
Całość działa w **Dockerze** — wystarczy włączony **Docker Desktop** (nie musisz ręcznie instalować Pythona ani baz).

---

## 1. Uruchamianie i wyłączanie projektu

Otwórz terminal w folderze `GearHub/`.

### 1.1. Pierwsze uruchomienie (robisz raz po pobraniu projektu)
```bash
docker compose up -d --build
docker compose exec api python -m data.seed_sql
docker compose exec api python -m data.seed_mongo
docker compose exec api python -m data.seed_neo4j
```
- Pierwsza komenda pobiera obrazy baz, buduje serwer Pythona i uruchamia wszystko w tle (za pierwszym razem trwa ok. 1–3 min).
- Druga komenda tworzy tabele PostgreSQL (3NF, `EXCLUDE`, wyzwalacze, widoki, indeksy) i ładuje dane testowe.
- Trzecia komenda zakłada walidację `$jsonSchema`, indeksy (w tym złożony, tekstowy i TTL 90 dni) oraz ładuje kolekcje MongoDB (`produkty`, `opinie`, `zdarzenia`).
- Czwarta komenda ładuje te same spójne dane do Neo4j (220 klientów, 110 produktów, trasy między miastami, wypożyczenia).

### 1.2. Kolejne uruchomienia 
Zbudowany serwer i dane siedzą już na dysku, więc wystarczy **jedna komenda**:
```bash
docker compose up -d
```

### 1.3. Wyłączanie projektu (`stop` vs `down` vs `down -v`)

| Komenda | Co robi z kontenerami | Co robi z danymi w bazach | Kiedy używać |
|---|---|---|---|
| `docker compose stop` | Zatrzymuje (pauza) | **Zostają** | Gdy kończysz pracę na dziś (najszybszy powrót przez `docker compose up -d`) |
| `docker compose down` | Zatrzymuje i usuwa kontenery oraz sieć | **Zostają** w wolumenach | Gdy chcesz zwolnić zasoby po pracy (powrót przez `docker compose up -d`) |
| `docker compose down -v` | Usuwa kontenery, sieć **i wolumeny** | **KASUJE WSZYSTKO** | **Tylko** po zmianach w `sql/*.sql`, gdy chcesz zbudować bazy od zera (potem znów `up -d`, `seed_sql`, `seed_mongo` i `seed_neo4j`) |

---

## 2. Jak z tego korzystać (w przeglądarce)

### A. Panel API — Swagger UI (`http://localhost:8000/docs`)
Kliknij wybrany endpoint → **Try it out** → wpisz parametry → **Execute**.

| Endpoint | Przykładowe parametry / co zwraca |
|---|---|
| `GET /health` | Bez parametrów — sprawdza, czy `postgres`, `mongo` i `neo4j` działają |
| `GET /api/products/1/card` | Opcjonalnie `klient_id=1` — opis i opinie (MongoDB) + cena/dostępność (SQL) + rekomendacje (Neo4j) |
| `GET /api/products/25/nearest` | Wpisz np. `klient_id=1`, `data_od=2026-07-01`, `data_do=2026-07-04` — najbliższa wypożyczalnia z wolnym sprzętem |
| `GET /api/clients/1/profile` | Bez dodatkowych pól — historia (SQL) + ostatnio oglądane (MongoDB) + rekomendacje (Neo4j) |
| `POST /api/sql/rentals`, `POST /api/sql/orders` | Transakcyjne wypożyczenie (z blokadą nakładających się terminów `EXCLUDE`) i zakup (ACID) |
| `GET /api/sql/reports/monthly-revenue` | Raporty SQL (przychód miesięczny z `OVER`, top sprzęt, wykorzystanie %, zaległe zwroty) |
| `GET /api/mongo/products/search` | Wyszukiwarka katalogu MongoDB (np. `kategoria_kod=rowery`, `rama=M`, `hamulce=tarczowe`, tekst `q`) |
| `GET /api/mongo/analytics/funnel` | Agregacje MongoDB: lejek konwersji kategorii (`/funnel`), oceny (`/ratings`), frazy (`/top-phrases`), warianty (`/facets`) |
| `GET /api/sync/status` | Pokazuje kolejkę Outbox (ile zmian czeka na zapis z SQL/MongoDB do Neo4j) |

### B. Podgląd grafu Neo4j (`http://localhost:7474`)
W ekranie logowania upewnij się, że **Connect URL** to `bolt://localhost:7687`, wpisz login `neo4j` i hasło `gearhub_secret`, kliknij **Connect** i wklej na górze np.:
```cypher
MATCH (m1:Miasto)-[r:POLACZENIE]->(m2:Miasto) RETURN m1, r, m2
```

---

## 3. Codzienna praca z kodem — co i kiedy wpisać

| Sytuacja | Komenda | Co dokładnie robi |
|---|---|---|
| Edytowałeś plik `.py` w `app/` | *(nic nie wpisujesz)* | Serwer ma włączony `--reload` i sam przeładuje zmiany w 1–2 sekundy |
| Chcesz sprawdzić, czy wszystko działa | `docker compose ps` | Pokazuje listę kontenerów (powinny mieć status `Up` / `healthy`) |
| Chcesz uruchomić testy automatyczne | `docker compose exec api pytest -v` | Odpala wewnątrz kontenera komplet testów (SQL, MongoDB, Neo4j, API i Outbox) |
| Coś nie działa / wyskoczył błąd 500 | `docker compose logs -f api` | Pokazuje na żywo logi Pythona (`Ctrl+C` wychodzi z podglądu) |
| Dopisałeś paczkę w `requirements.txt` | `docker compose up -d --build` | Przebudowuje obraz serwera `api` z nowymi bibliotekami |

<details>
<summary>Opcjonalnie: lokalne środowisko Pythona (.venv) pod edytor (VS Code / PyCharm)</summary>

Windows (PowerShell):
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
Linux / macOS:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```
Jeśli uruchamiasz `uvicorn app.main:app --reload` lokalnie zamiast kontenera `api`, postaw wcześniej same bazy: `docker compose up -d postgres mongo neo4j`.
</details>

---

## 4. Porty, loginy i adresy połączeń

Do podpięcia zewnętrznych narzędzi (DBeaver, pgAdmin, MongoDB Compass):

| Usługa | Adres / Port | Login / Hasło | Connection string |
|---|---|---|---|
| **FastAPI (Swagger UI)** | `http://localhost:8000/docs` | - | - |
| **PostgreSQL 16** | `localhost:5432` (baza `gearhub`) | `gearhub` / `gearhub_secret` | `postgresql://gearhub:gearhub_secret@localhost:5432/gearhub` |
| **MongoDB 7** | `localhost:27017` (baza `gearhub`) | `gearhub` / `gearhub_secret` | `mongodb://gearhub:gearhub_secret@localhost:27017/gearhub?authSource=admin` |
| **Neo4j 5 (Browser)** | `http://localhost:7474` | `neo4j` / `gearhub_secret` | - |
| **Neo4j 5 (Bolt)** | `bolt://localhost:7687` | `neo4j` / `gearhub_secret` | `bolt://localhost:7687` |

> W MongoDB zawsze zostawiaj `?authSource=admin` na końcu adresu — bez tego pojawi się błąd `AuthenticationFailed`.

---

## 5. Co jest w którym folderze

- `app/` — serwer FastAPI (`routers/` = endpointy HTTP, `services/` = logika baz i synchronizacja `outbox_worker.py`).
- `sql/` — skrypty PostgreSQL (`00_common_contract.sql`, `01_schema.sql`, `02_functions_triggers_views.sql`, `03_indexes_and_reports.sql`).
- `mongo/` — skrypty MongoDB (walidacja `$jsonSchema`, indeksy, agregacje).
- `neo4j/` — skrypty Cypher (`constraints.cypher`, `queries.cypher`). **Nie dodawaj tu `__init__.py`**, bo zepsuje import biblioteki `neo4j`.
- `data/` — wspólny generator danych `common_data.py` (Faker) oraz skrypty zasilające `seed_sql.py`, `seed_mongo.py` i `seed_neo4j.py`.
- `tests/` — testy automatyczne `pytest`.
- `raport/` — dokumentacja i prezentacja: `koncepcja.md`, `raport_koncowy.md` + `raport_koncowy.pdf` (`build_pdf.py`), `prezentacja.html` + `prezentacja.pdf` (`build_presentation.py`) oraz `scenariusz_obrony.md`.
- `.env.example` — opcjonalny szablon zmiennych (skopiuj do `.env` tylko wtedy, gdy chcesz zmienić domyślne porty, hasła albo podpiąć bazy w chmurze).

---

## 6. Krótkie zasady integracji dla zespołu

- **Wspólne ID**: `klient_id` (`INT`), `produkt_id` (`INT`, w MongoDB `produkty` jako `sql_id`), `miasto_id` (`INT`), `kategoria_kod` (`rowery`, `narty`, `namioty`, `kajaki`, `akcesoria`).
- **Dla osoby od SQL**:
  - `adresy` i `egzemplarze` łączą się z tabelą `miasta(miasto_id)`.
  - Akcesoria też muszą mieć sztuki w `egzemplarze`, żeby przeszły przez zamówienie.
  - Zapis do `outbox_events` pobiera `produkt_id` przez `JOIN egzemplarze` (`REZERWACJA_UTWORZONA`, `ZAMOWIENIE_UTWORZONE`, `KLIENT_ZAPISANY`, `PRODUKT_ZAPISANY`).
- **Dla osoby od MongoDB**:
  - Dokumenty w `opinie` mają `opinia_id` i `synced_neo4j: false` (worker przenosi je potem do Neo4j).
  - Daty w generatorze `zdarzenia` muszą być z ostatnich 60 dni (pod indeks TTL 90 dni).
