-- Tabele bazowe dla integracji SQL <-> Neo4j / MongoDB.
-- Skrypt wykonuje się jako pierwszy (prefiks 00_) i nie zależy od pozostałych tabel.

-- Słownik miast wypożyczalni (łączony z adresy.miasto_id oraz egzemplarze.miasto_id)
CREATE TABLE IF NOT EXISTS miasta (
    miasto_id SERIAL PRIMARY KEY,
    nazwa VARCHAR(100) NOT NULL UNIQUE
);

-- Tabela skrzynki nadawczej (Transactional Outbox) do synchronizacji po COMMIT
-- Obsługiwane event_type:
--   KLIENT_ZAPISANY      -> {"klient_id": 1, "imie": "...", "nazwisko": "...", "miasto_id": 2}
--   PRODUKT_ZAPISANY     -> {"produkt_id": 10, "nazwa": "...", "kategoria_kod": "rowery", "czy_akcesorium": false}
--   REZERWACJA_UTWORZONA -> {"rezerwacja_id": 100, "klient_id": 1, "produkt_id": 10, "data": "2026-06-01", "liczba_dni": 3}
--   ZAMOWIENIE_UTWORZONE -> {"zamowienie_id": 200, "klient_id": 1, "produkt_id": 10, "data": "2026-06-01", "ilosc": 1}
CREATE TABLE IF NOT EXISTS outbox_events (
    event_id BIGSERIAL PRIMARY KEY,
    event_type VARCHAR(50) NOT NULL,
    aggregate_id VARCHAR(64) NOT NULL,
    payload JSONB NOT NULL,
    synced_neo4j BOOLEAN NOT NULL DEFAULT FALSE,
    synced_mongo BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_outbox_pending_neo4j
    ON outbox_events (created_at)
    WHERE synced_neo4j = FALSE;

CREATE INDEX IF NOT EXISTS idx_outbox_pending_mongo
    ON outbox_events (created_at)
    WHERE synced_mongo = FALSE;
