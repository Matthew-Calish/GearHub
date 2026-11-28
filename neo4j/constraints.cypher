// Ograniczenia unikalności wymagane w modelu grafowym Neo4j
CREATE CONSTRAINT klient_id_unique IF NOT EXISTS
FOR (k:Klient) REQUIRE k.klient_id IS UNIQUE;

CREATE CONSTRAINT produkt_id_unique IF NOT EXISTS
FOR (p:Produkt) REQUIRE p.produkt_id IS UNIQUE;

CREATE CONSTRAINT kategoria_kod_unique IF NOT EXISTS
FOR (kat:Kategoria) REQUIRE kat.kategoria_kod IS UNIQUE;

CREATE CONSTRAINT miasto_id_unique IF NOT EXISTS
FOR (m:Miasto) REQUIRE m.miasto_id IS UNIQUE;

// Indeks wspomagający filtrowanie akcesoriów przy rekomendacjach koszykowych
CREATE INDEX produkt_akcesorium_idx IF NOT EXISTS
FOR (p:Produkt) ON (p.czy_akcesorium);
