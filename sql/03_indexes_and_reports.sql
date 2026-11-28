-- Indeksy wydajnościowe oraz zestaw zapytań raportowych z funkcją okna (OVER).

CREATE INDEX IF NOT EXISTS idx_egzemplarze_produkt_stan_miasto
    ON egzemplarze (produkt_id, stan, miasto_id);

CREATE INDEX IF NOT EXISTS idx_rezerwacje_klient_data
    ON rezerwacje (klient_id, data_od DESC);

CREATE INDEX IF NOT EXISTS idx_rezerwacje_zalegle
    ON rezerwacje (data_do)
    WHERE zwrocono_at IS NULL AND status IN ('potwierdzona', 'aktywna');

CREATE INDEX IF NOT EXISTS idx_platnosci_oplacone_data
    ON platnosci (oplacono_at)
    WHERE status = 'oplacona';

-- ============================================================================
-- Przykłady zapytań pod analizę planu wykonania (EXPLAIN ANALYZE):
-- 1) Historia rezerwacji klienta (korzysta z idx_rezerwacje_klient_data):
--    EXPLAIN (ANALYZE, BUFFERS)
--    SELECT rezerwacja_id, egzemplarz_id, data_od, data_do, status
--    FROM rezerwacje WHERE klient_id = 1 ORDER BY data_od DESC;
--
-- 2) Klienci z zaległymi zwrotami (korzysta z częściowego idx_rezerwacje_zalegle):
--    EXPLAIN (ANALYZE, BUFFERS)
--    SELECT rezerwacja_id, klient_id, egzemplarz_id, data_do
--    FROM rezerwacje
--    WHERE zwrocono_at IS NULL AND status IN ('potwierdzona', 'aktywna') AND data_do < CURRENT_DATE;
-- ============================================================================

-- Raport 1: Przychód miesięczny + przychód narastająco i różnica m/m (funkcje okna OVER)
SELECT to_char(date_trunc('month', oplacono_at), 'YYYY-MM') AS miesiac,
       COUNT(*) AS liczba_platnosci,
       ROUND(SUM(kwota), 2) AS przychod,
       ROUND(COALESCE(SUM(kwota) FILTER (WHERE rezerwacja_id IS NOT NULL), 0), 2) AS przychod_wypozyczenia,
       ROUND(COALESCE(SUM(kwota) FILTER (WHERE zamowienie_id IS NOT NULL), 0), 2) AS przychod_sprzedaz,
       ROUND(SUM(SUM(kwota)) OVER (ORDER BY date_trunc('month', oplacono_at)), 2) AS przychod_narastajaco,
       ROUND(
           SUM(kwota) - LAG(SUM(kwota)) OVER (ORDER BY date_trunc('month', oplacono_at)),
           2
       ) AS zmiana_miesiac_do_miesiaca
FROM platnosci
WHERE status = 'oplacona'
GROUP BY date_trunc('month', oplacono_at)
ORDER BY date_trunc('month', oplacono_at);

-- Raport 2: Najczęściej wypożyczany sprzęt z rankingiem (DENSE_RANK() OVER)
SELECT p.produkt_id,
       p.nazwa,
       COUNT(r.rezerwacja_id) AS liczba_wypozyczen,
       COALESCE(SUM(r.data_do - r.data_od), 0) AS laczna_liczba_dni,
       DENSE_RANK() OVER (ORDER BY COUNT(r.rezerwacja_id) DESC) AS pozycja_rankingu
FROM produkty p
JOIN egzemplarze e ON e.produkt_id = p.produkt_id
JOIN rezerwacje r ON r.egzemplarz_id = e.egzemplarz_id
WHERE r.status <> 'anulowana'
GROUP BY p.produkt_id, p.nazwa
ORDER BY liczba_wypozyczen DESC, laczna_liczba_dni DESC, p.produkt_id ASC
LIMIT 10;

-- Raport 3: Wykorzystanie egzemplarzy (% dni wypożyczenia w wybranym miesiącu)
WITH zakres AS (
    SELECT make_date(2026, 7, 1) AS m_start,
           (make_date(2026, 7, 1) + INTERVAL '1 month')::date AS m_end
),
dni_miesiaca AS (
    SELECT m_start, m_end, (m_end - m_start) AS liczba_dni_miesiaca FROM zakres
)
SELECT e.egzemplarz_id,
       e.numer_seryjny,
       p.nazwa AS produkt_nazwa,
       m.nazwa AS miasto,
       COALESCE(SUM(
           GREATEST(0, LEAST(r.data_do, d.m_end) - GREATEST(r.data_od, d.m_start))
       ), 0) AS dni_wypozyczenia,
       d.liczba_dni_miesiaca,
       ROUND(
           COALESCE(SUM(
               GREATEST(0, LEAST(r.data_do, d.m_end) - GREATEST(r.data_od, d.m_start))
           ), 0) * 100.0 / d.liczba_dni_miesiaca,
           2
       ) AS procent_wykorzystania
FROM egzemplarze e
JOIN produkty p ON p.produkt_id = e.produkt_id
JOIN miasta m ON m.miasto_id = e.miasto_id
CROSS JOIN dni_miesiaca d
LEFT JOIN rezerwacje r ON r.egzemplarz_id = e.egzemplarz_id
    AND r.status <> 'anulowana'
    AND r.data_od < d.m_end
    AND r.data_do > d.m_start
WHERE e.stan = 'sprawny'
GROUP BY e.egzemplarz_id, e.numer_seryjny, p.nazwa, m.nazwa, d.liczba_dni_miesiaca
ORDER BY procent_wykorzystania DESC, e.egzemplarz_id ASC
LIMIT 20;

-- Raport 4: Klienci z zaległymi zwrotami
SELECT k.klient_id,
       k.imie || ' ' || k.nazwisko AS klient,
       k.email,
       k.telefon,
       r.rezerwacja_id,
       p.nazwa AS produkt_nazwa,
       e.numer_seryjny,
       r.data_do::text AS termin_zwrotu,
       (CURRENT_DATE - r.data_do) AS dni_spoznienia
FROM rezerwacje r
JOIN klienci k ON k.klient_id = r.klient_id
JOIN egzemplarze e ON e.egzemplarz_id = r.egzemplarz_id
JOIN produkty p ON p.produkt_id = e.produkt_id
WHERE r.zwrocono_at IS NULL
  AND r.status IN ('potwierdzona', 'aktywna')
  AND r.data_do < CURRENT_DATE
ORDER BY dni_spoznienia DESC, r.rezerwacja_id ASC;
