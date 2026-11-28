-- Schemat relacyjny GearHub w 3NF (PostgreSQL 16).
-- Rozszerzenie wymagane przez ograniczenie EXCLUDE łączące INT i DATERANGE.
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE IF NOT EXISTS klienci (
    klient_id SERIAL PRIMARY KEY,
    imie VARCHAR(80) NOT NULL,
    nazwisko VARCHAR(80) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE CHECK (position('@' IN email) > 1),
    telefon VARCHAR(40) NOT NULL,
    utworzono_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS adresy (
    adres_id SERIAL PRIMARY KEY,
    klient_id INT NOT NULL UNIQUE REFERENCES klienci(klient_id) ON DELETE CASCADE,
    ulica VARCHAR(150) NOT NULL,
    kod_pocztowy VARCHAR(15) NOT NULL,
    miasto_id INT NOT NULL REFERENCES miasta(miasto_id)
);

CREATE TABLE IF NOT EXISTS produkty (
    produkt_id SERIAL PRIMARY KEY,
    nazwa VARCHAR(160) NOT NULL UNIQUE,
    cena_doba NUMERIC(10, 2) NOT NULL CHECK (cena_doba > 0),
    cena_zakupu NUMERIC(10, 2) NOT NULL CHECK (cena_zakupu > 0),
    czy_akcesorium BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS egzemplarze (
    egzemplarz_id SERIAL PRIMARY KEY,
    produkt_id INT NOT NULL REFERENCES produkty(produkt_id),
    miasto_id INT NOT NULL REFERENCES miasta(miasto_id),
    numer_seryjny VARCHAR(60) NOT NULL UNIQUE,
    stan VARCHAR(20) NOT NULL DEFAULT 'sprawny'
        CHECK (stan IN ('sprawny', 'w_serwisie', 'sprzedany', 'wycofany'))
);

CREATE TABLE IF NOT EXISTS rezerwacje (
    rezerwacja_id SERIAL PRIMARY KEY,
    egzemplarz_id INT NOT NULL REFERENCES egzemplarze(egzemplarz_id),
    klient_id INT NOT NULL REFERENCES klienci(klient_id),
    data_od DATE NOT NULL,
    data_do DATE NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'potwierdzona'
        CHECK (status IN ('oczekujaca', 'potwierdzona', 'aktywna', 'zakonczona', 'anulowana')),
    zwrocono_at DATE,
    CHECK (data_do > data_od),
    -- Baza sama blokuje nakładające się rezerwacje tego samego egzemplarza
    CONSTRAINT rezerwacje_brak_kolizji
        EXCLUDE USING gist (
            egzemplarz_id WITH =,
            daterange(data_od, data_do, '[)') WITH &&
        )
        WHERE (status <> 'anulowana')
);

CREATE TABLE IF NOT EXISTS zamowienia (
    zamowienie_id SERIAL PRIMARY KEY,
    klient_id INT NOT NULL REFERENCES klienci(klient_id),
    data_zamowienia DATE NOT NULL DEFAULT CURRENT_DATE,
    status VARCHAR(20) NOT NULL DEFAULT 'oplacone'
        CHECK (status IN ('nowe', 'oplacone', 'zrealizowane', 'anulowane'))
);

CREATE TABLE IF NOT EXISTS pozycje_zamowien (
    pozycja_id SERIAL PRIMARY KEY,
    zamowienie_id INT NOT NULL REFERENCES zamowienia(zamowienie_id) ON DELETE CASCADE,
    egzemplarz_id INT NOT NULL UNIQUE REFERENCES egzemplarze(egzemplarz_id),
    ilosc INT NOT NULL DEFAULT 1 CHECK (ilosc = 1),
    cena_jednostkowa NUMERIC(10, 2) NOT NULL CHECK (cena_jednostkowa > 0)
);

CREATE TABLE IF NOT EXISTS platnosci (
    platnosc_id SERIAL PRIMARY KEY,
    rezerwacja_id INT UNIQUE REFERENCES rezerwacje(rezerwacja_id) ON DELETE CASCADE,
    zamowienie_id INT UNIQUE REFERENCES zamowienia(zamowienie_id) ON DELETE CASCADE,
    kwota NUMERIC(10, 2) NOT NULL CHECK (kwota > 0),
    metoda VARCHAR(20) NOT NULL CHECK (metoda IN ('karta', 'blik', 'przelew', 'gotowka')),
    status VARCHAR(20) NOT NULL DEFAULT 'oplacona'
        CHECK (status IN ('oczekujaca', 'oplacona', 'odrzucona', 'zwrocona')),
    oplacono_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (
        (rezerwacja_id IS NOT NULL AND zamowienie_id IS NULL)
        OR (rezerwacja_id IS NULL AND zamowienie_id IS NOT NULL)
    )
);
