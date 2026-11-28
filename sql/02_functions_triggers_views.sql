-- Funkcje składowane, wyzwalacze i widoki dla PostgreSQL (idempotentne).

-- 1. Wyzwalacz walidujący stan techniczny egzemplarza przed utworzeniem rezerwacji
CREATE OR REPLACE FUNCTION fn_sprawdz_stan_egzemplarza_rezerwacja()
RETURNS TRIGGER AS $$
DECLARE
    v_stan VARCHAR(20);
BEGIN
    SELECT stan INTO v_stan
    FROM egzemplarze
    WHERE egzemplarz_id = NEW.egzemplarz_id;

    IF v_stan IS NULL THEN
        RAISE EXCEPTION 'Nie znaleziono egzemplarza %', NEW.egzemplarz_id;
    END IF;

    IF NEW.status <> 'anulowana' AND v_stan <> 'sprawny' THEN
        RAISE EXCEPTION 'Egzemplarz % nie jest dostępny do wypożyczenia (stan: %)', NEW.egzemplarz_id, v_stan;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_sprawdz_egzemplarz_przed_rezerwacja ON rezerwacje;
CREATE TRIGGER trg_sprawdz_egzemplarz_przed_rezerwacja
BEFORE INSERT ON rezerwacje
FOR EACH ROW
EXECUTE FUNCTION fn_sprawdz_stan_egzemplarza_rezerwacja();

-- 2. Wyzwalacze skrzynki nadawczej (Transactional Outbox -> Neo4j i MongoDB)
CREATE OR REPLACE FUNCTION fn_outbox_rezerwacja()
RETURNS TRIGGER AS $$
DECLARE
    v_produkt_id INT;
    v_liczba_dni INT;
BEGIN
    SELECT e.produkt_id INTO v_produkt_id
    FROM egzemplarze e
    WHERE e.egzemplarz_id = NEW.egzemplarz_id;

    v_liczba_dni := GREATEST(1, (NEW.data_do - NEW.data_od));

    INSERT INTO outbox_events (event_type, aggregate_id, payload)
    VALUES (
        'REZERWACJA_UTWORZONA',
        NEW.rezerwacja_id::TEXT,
        jsonb_build_object(
            'rezerwacja_id', NEW.rezerwacja_id,
            'klient_id', NEW.klient_id,
            'produkt_id', v_produkt_id,
            'data', NEW.data_od::TEXT,
            'liczba_dni', v_liczba_dni
        )
    );
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_outbox_rezerwacja ON rezerwacje;
CREATE TRIGGER trg_outbox_rezerwacja
AFTER INSERT ON rezerwacje
FOR EACH ROW
EXECUTE FUNCTION fn_outbox_rezerwacja();

CREATE OR REPLACE FUNCTION fn_outbox_pozycja_zamowienia()
RETURNS TRIGGER AS $$
DECLARE
    v_klient_id INT;
    v_data DATE;
    v_produkt_id INT;
    v_ilosc_produktu INT;
BEGIN
    SELECT z.klient_id, z.data_zamowienia INTO v_klient_id, v_data
    FROM zamowienia z
    WHERE z.zamowienie_id = NEW.zamowienie_id;

    SELECT e.produkt_id INTO v_produkt_id
    FROM egzemplarze e
    WHERE e.egzemplarz_id = NEW.egzemplarz_id;

    SELECT COALESCE(SUM(pz.ilosc), 1) INTO v_ilosc_produktu
    FROM pozycje_zamowien pz
    JOIN egzemplarze e2 ON e2.egzemplarz_id = pz.egzemplarz_id
    WHERE pz.zamowienie_id = NEW.zamowienie_id
      AND e2.produkt_id = v_produkt_id;

    INSERT INTO outbox_events (event_type, aggregate_id, payload)
    VALUES (
        'ZAMOWIENIE_UTWORZONE',
        NEW.zamowienie_id::TEXT || '-' || NEW.pozycja_id::TEXT,
        jsonb_build_object(
            'zamowienie_id', NEW.zamowienie_id,
            'klient_id', v_klient_id,
            'produkt_id', v_produkt_id,
            'data', v_data::TEXT,
            'ilosc', v_ilosc_produktu
        )
    );
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_outbox_pozycja_zamowienia ON pozycje_zamowien;
CREATE TRIGGER trg_outbox_pozycja_zamowienia
AFTER INSERT ON pozycje_zamowien
FOR EACH ROW
EXECUTE FUNCTION fn_outbox_pozycja_zamowienia();

CREATE OR REPLACE FUNCTION fn_outbox_klient_adres()
RETURNS TRIGGER AS $$
DECLARE
    v_imie VARCHAR(80);
    v_nazwisko VARCHAR(80);
BEGIN
    SELECT k.imie, k.nazwisko INTO v_imie, v_nazwisko
    FROM klienci k
    WHERE k.klient_id = NEW.klient_id;

    INSERT INTO outbox_events (event_type, aggregate_id, payload)
    VALUES (
        'KLIENT_ZAPISANY',
        NEW.klient_id::TEXT,
        jsonb_build_object(
            'klient_id', NEW.klient_id,
            'imie', v_imie,
            'nazwisko', v_nazwisko,
            'miasto_id', NEW.miasto_id
        )
    );
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_outbox_klient_adres ON adresy;
CREATE TRIGGER trg_outbox_klient_adres
AFTER INSERT OR UPDATE ON adresy
FOR EACH ROW
EXECUTE FUNCTION fn_outbox_klient_adres();

-- 3. Funkcja składowana: utworzenie rezerwacji z płatnością w jednej transakcji
CREATE OR REPLACE FUNCTION utworz_rezerwacje(
    p_klient_id INT,
    p_egzemplarz_id INT,
    p_data_od DATE,
    p_data_do DATE,
    p_metoda VARCHAR DEFAULT 'karta'
) RETURNS INT AS $$
DECLARE
    v_rezerwacja_id INT;
    v_cena_doba NUMERIC(10, 2);
    v_kwota NUMERIC(10, 2);
BEGIN
    IF p_data_do <= p_data_od THEN
        RAISE EXCEPTION 'Data zwrotu (%) musi być późniejsza niż data odbioru (%)', p_data_do, p_data_od;
    END IF;

    SELECT p.cena_doba INTO v_cena_doba
    FROM egzemplarze e
    JOIN produkty p ON p.produkt_id = e.produkt_id
    WHERE e.egzemplarz_id = p_egzemplarz_id
    FOR UPDATE OF e;

    IF v_cena_doba IS NULL THEN
        RAISE EXCEPTION 'Egzemplarz % nie istnieje', p_egzemplarz_id;
    END IF;

    INSERT INTO rezerwacje (egzemplarz_id, klient_id, data_od, data_do, status)
    VALUES (p_egzemplarz_id, p_klient_id, p_data_od, p_data_do, 'potwierdzona')
    RETURNING rezerwacja_id INTO v_rezerwacja_id;

    v_kwota := (p_data_do - p_data_od) * v_cena_doba;

    INSERT INTO platnosci (rezerwacja_id, kwota, metoda, status, oplacono_at)
    VALUES (v_rezerwacja_id, v_kwota, p_metoda, 'oplacona', NOW());

    RETURN v_rezerwacja_id;
END;
$$ LANGUAGE plpgsql;

-- 4. Funkcja składowana: atomowe złożenie zamówienia (zamówienie, pozycje, stan egzemplarza, płatność)
CREATE OR REPLACE FUNCTION zloz_zamowienie(
    p_klient_id INT,
    p_egzemplarz_ids INT[],
    p_metoda VARCHAR DEFAULT 'karta'
) RETURNS INT AS $$
DECLARE
    v_zamowienie_id INT;
    v_eid INT;
    v_stan VARCHAR(20);
    v_cena NUMERIC(10, 2);
    v_suma NUMERIC(10, 2) := 0;
BEGIN
    IF p_egzemplarz_ids IS NULL OR array_length(p_egzemplarz_ids, 1) IS NULL THEN
        RAISE EXCEPTION 'Lista egzemplarzy do zamówienia nie może być pusta';
    END IF;

    INSERT INTO zamowienia (klient_id, data_zamowienia, status)
    VALUES (p_klient_id, CURRENT_DATE, 'oplacone')
    RETURNING zamowienie_id INTO v_zamowienie_id;

    FOREACH v_eid IN ARRAY p_egzemplarz_ids LOOP
        SELECT e.stan, p.cena_zakupu INTO v_stan, v_cena
        FROM egzemplarze e
        JOIN produkty p ON p.produkt_id = e.produkt_id
        WHERE e.egzemplarz_id = v_eid
        FOR UPDATE OF e;

        IF v_stan IS NULL THEN
            RAISE EXCEPTION 'Egzemplarz % nie istnieje', v_eid;
        END IF;

        IF v_stan <> 'sprawny' THEN
            RAISE EXCEPTION 'Egzemplarz % nie może zostać sprzedany (aktualny stan: %)', v_eid, v_stan;
        END IF;

        IF EXISTS (
            SELECT 1 FROM rezerwacje r
            WHERE r.egzemplarz_id = v_eid
              AND r.status <> 'anulowana'
              AND r.data_do > CURRENT_DATE
        ) THEN
            RAISE EXCEPTION 'Egzemplarz % ma aktywną lub przyszłą rezerwację', v_eid;
        END IF;

        INSERT INTO pozycje_zamowien (zamowienie_id, egzemplarz_id, ilosc, cena_jednostkowa)
        VALUES (v_zamowienie_id, v_eid, 1, v_cena);

        UPDATE egzemplarze
        SET stan = 'sprzedany'
        WHERE egzemplarz_id = v_eid;

        v_suma := v_suma + v_cena;
    END LOOP;

    INSERT INTO platnosci (zamowienie_id, kwota, metoda, status, oplacono_at)
    VALUES (v_zamowienie_id, v_suma, p_metoda, 'oplacona', NOW());

    RETURN v_zamowienie_id;
END;
$$ LANGUAGE plpgsql;

-- 5. Widoki raportowo-operacyjne
CREATE OR REPLACE VIEW vw_dostepnosc_egzemplarzy AS
SELECT e.egzemplarz_id,
       e.numer_seryjny,
       e.stan,
       p.produkt_id,
       p.nazwa AS produkt_nazwa,
       p.czy_akcesorium,
       p.cena_doba,
       p.cena_zakupu,
       m.miasto_id,
       m.nazwa AS miasto_nazwa
FROM egzemplarze e
JOIN produkty p ON p.produkt_id = e.produkt_id
JOIN miasta m ON m.miasto_id = e.miasto_id;

CREATE OR REPLACE VIEW vw_pelne_rezerwacje AS
SELECT r.rezerwacja_id,
       r.data_od,
       r.data_do,
       (r.data_do - r.data_od) AS liczba_dni,
       r.status,
       r.zwrocono_at,
       k.klient_id,
       k.imie || ' ' || k.nazwisko AS klient,
       k.email,
       p.produkt_id,
       p.nazwa AS produkt_nazwa,
       e.egzemplarz_id,
       e.numer_seryjny,
       m.nazwa AS miasto_egzemplarza,
       pl.kwota,
       pl.metoda
FROM rezerwacje r
JOIN klienci k ON k.klient_id = r.klient_id
JOIN egzemplarze e ON e.egzemplarz_id = r.egzemplarz_id
JOIN produkty p ON p.produkt_id = e.produkt_id
JOIN miasta m ON m.miasto_id = e.miasto_id
LEFT JOIN platnosci pl ON pl.rezerwacja_id = r.rezerwacja_id;
