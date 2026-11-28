"""Generator prezentacji 16:9 (samowystarczalny HTML + PDF) dla projektu GearHub."""

from __future__ import annotations

import html
import re
import subprocess
import sys
from pathlib import Path

RAPORT_DIR = Path(__file__).resolve().parent
if str(RAPORT_DIR) not in sys.path:
    sys.path.insert(0, str(RAPORT_DIR))

from build_pdf import SVG_ARCHITEKTURA, SVG_NEO4J, SVG_SQL, _find_browser

DEFAULT_REPORT_MD = RAPORT_DIR / "raport_koncowy.md"
DEFAULT_HTML = RAPORT_DIR / "prezentacja.html"
DEFAULT_PDF = RAPORT_DIR / "prezentacja.pdf"


def _load_team_rows(md_path: Path) -> list[tuple[str, str, str]]:
    """Wczytuje skład zespołu z tabeli na górze raport_koncowy.md."""
    fallback = [
        ("1", "[Imię i nazwisko — do uzupełnienia]", "PostgreSQL (3NF, EXCLUDE, ACID, raporty OVER, EXPLAIN)"),
        ("2", "[Imię i nazwisko — do uzupełnienia]", "MongoDB ($jsonSchema, indeksy TTL/text, wyszukiwarka, 4 agregacje)"),
        ("3", "[Imię i nazwisko — do uzupełnienia]", "Neo4j (Cypher, GDS PageRank), FastAPI i synchronizacja Outbox"),
    ]
    if not md_path.exists():
        return fallback
    rows: list[tuple[str, str, str]] = []
    in_table = False
    for line in md_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("| Lp."):
            in_table = True
            continue
        if in_table:
            if not stripped.startswith("|"):
                break
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if len(cells) >= 3 and set(cells[0]) > {"-"} and cells[0].isdigit():
                name = cells[1].strip("*_")
                rows.append((cells[0], name, cells[2]))
    return rows or fallback


def _svg_inline(wrapper_html: str, css_class: str = "svg-fit") -> str:
    match = re.search(r"(<svg[\s\S]*?</svg>)", wrapper_html)
    if not match:
        return ""
    return f'<div class="{css_class}">{match.group(1)}</div>'


def _team_table_html(team_rows: list[tuple[str, str, str]]) -> str:
    body_rows = "".join(
        f"<tr><td class='tc'>{html.escape(lp)}</td><td><strong>{html.escape(name)}</strong></td>"
        f"<td>{html.escape(role)}</td></tr>"
        for lp, name, role in team_rows
    )
    return (
        "<table class='team-table'>"
        "<thead><tr><th class='tc'>Lp.</th><th>Członek zespołu</th><th>Zakres odpowiedzialności</th></tr></thead>"
        f"<tbody>{body_rows}</tbody>"
        "</table>"
    )


def build_slides_data(team_rows: list[tuple[str, str, str]]) -> list[dict[str, str]]:
    arch_svg = _svg_inline(SVG_ARCHITEKTURA, "svg-fit svg-arch")
    sql_svg = _svg_inline(SVG_SQL, "svg-fit svg-sql")
    neo_svg = _svg_inline(SVG_NEO4J, "svg-fit svg-neo")

    return [
        {
            "kicker": "Politechnika Krakowska · Informatyka II st. · Bazy danych",
            "title": "GearHub — platforma wypożyczalni i sprzedaży sprzętu",
            "subtitle": "Architektura polyglot persistence: PostgreSQL 16 + MongoDB 7 + Neo4j 5 + FastAPI",
            "notes": "Przywitanie (~45 s): przedstawiamy temat GearHub — wypożyczalnia i sklep ze sprzętem sportowym. Podkreślamy, że to jeden zintegrowany system w Dockerze, a nie trzy osobne skrypty.",
            "body": f"""
            <div class="hero-pills">
              <span class="pill pill-sql">PostgreSQL 16 · ACID / EXCLUDE</span>
              <span class="pill pill-mongo">MongoDB 7 · $jsonSchema / TTL / Agregacje</span>
              <span class="pill pill-neo">Neo4j 5 + GDS · Cypher / PageRank</span>
              <span class="pill pill-api">Python 3.13 · FastAPI · Outbox</span>
            </div>
            <div class="hero-box">
              <div class="hero-lead">Jedna aplikacja łącząca transakcyjne wypożyczenia i sprzedaż (SQL), elastyczny katalog z logami zdarzeń (MongoDB) oraz rekomendacje i logistykę tras (Neo4j).</div>
              {_team_table_html(team_rows)}
            </div>
            <div class="footer-note">Uruchomienie jednym poleceniem: <code>docker compose up -d --build</code> · Panel API: <code>http://localhost:8000/docs</code></div>
            """,
        },
        {
            "kicker": "1. Koncepcja systemu",
            "title": "Dlaczego trzy różne silniki bazodanowe?",
            "subtitle": "Każda baza przechowuje dane najlepiej dopasowane do jej modelu i gwarancji",
            "notes": "Slajd 2 (~1 min): wyjaśniamy wybór polyglot persistence. Najważniejsze zdanie: tylko SQL decyduje o pieniądzach i dostępności sztuk fizycznych.",
            "body": """
            <div class="grid-3">
              <div class="card card-sql">
                <h3>PostgreSQL 16 <span class="badge badge-sql">Źródło prawdy</span></h3>
                <ul>
                  <li><strong>Zakres:</strong> klienci, adresy, miasta, ceny produktów, fizyczne egzemplarze, rezerwacje, zamówienia, płatności, <code>outbox_events</code>.</li>
                  <li><strong>Dlaczego:</strong> ścisłe 3NF, transakcje ACID, wyzwalacze, blokady <code>FOR UPDATE</code>.</li>
                  <li><strong>Kluczowa gwarancja:</strong> deklaratywna blokada kolizji terminów (<code>EXCLUDE USING gist</code>).</li>
                </ul>
              </div>
              <div class="card card-mongo">
                <h3>MongoDB 7 <span class="badge badge-mongo">Katalog i logi</span></h3>
                <ul>
                  <li><strong>Zakres:</strong> pełny opis 110 produktów (5 kategorii), 900 opinii, 10 500 zdarzeń aktywności.</li>
                  <li><strong>Dlaczego:</strong> rower ma <em>ramę i przerzutki</em>, namiot <em>wodoodporność i liczbę osób</em> — bez tabel EAV i pustych kolumn <code>NULL</code>.</li>
                  <li><strong>Kluczowe mechanizmy:</strong> <code>$jsonSchema</code>, indeks <code>$text</code>, TTL 90 dni i 4 agregacje.</li>
                </ul>
              </div>
              <div class="card card-neo">
                <h3>Neo4j 5 + GDS <span class="badge badge-neo">Graf relacji</span></h3>
                <ul>
                  <li><strong>Zakres:</strong> węzły <code>Klient</code>, <code>Produkt</code>, <code>Kategoria</code>, <code>Miasto</code> i krawędzie historii oraz sieci dróg.</li>
                  <li><strong>Dlaczego:</strong> wieloskokowe rekomendacje i trasy w czasie liniowym względem lokalnego sąsiedztwa — bez kaskady <code>JOIN</code>.</li>
                  <li><strong>Kluczowe mechanizmy:</strong> <code>PASUJE_DO*1..2</code>, trasy <code>reduce(km)</code>, PageRank GDS.</li>
                </ul>
              </div>
            </div>
            <div class="strip-bar">
              <strong>Kontrakt wspólnych identyfikatorów:</strong>
              <code>klient_id (INT)</code> ·
              <code>produkt_id / sql_id (INT)</code> ·
              <code>miasto_id (INT)</code> ·
              <code>kategoria_kod ∈ {rowery, narty, namioty, kajaki, akcesoria}</code>
            </div>
            """,
        },
        {
            "kicker": "2. Architektura i dane testowe",
            "title": "Architektura kontenerowa i spójny zbiór danych",
            "subtitle": "4 kontenery Docker Compose zasilane deterministycznym generatorem Faker (seed = 42)",
            "notes": "Slajd 3 (~1 min): omawiamy przepływ — FastAPI rozmawia ze wszystkimi trzema bazami, a po COMMIT wyzwalacz SQL wrzuca zdarzenie do outbox_events, skąd OutboxWorker przenosi je do MongoDB i Neo4j.",
            "body": f"""
            <div class="grid-arch">
              <div class="card">{arch_svg}</div>
              <div class="kpi-col">
                <div class="kpi"><div class="kpi-val">220</div><div class="kpi-lbl">Klientów w 8 miastach (wym. ≥ 200)</div></div>
                <div class="kpi"><div class="kpi-val">110</div><div class="kpi-lbl">Produktów w 5 kategoriach (wym. ≥ 100)</div></div>
                <div class="kpi"><div class="kpi-val">1 042</div><div class="kpi-lbl">Fizycznych egzemplarzy (342 sprawne)</div></div>
                <div class="kpi"><div class="kpi-val">2 200</div><div class="kpi-lbl">Transakcji: 1 500 wypożyczeń + 700 zamówień</div></div>
                <div class="kpi"><div class="kpi-val">10 500</div><div class="kpi-lbl">Zdarzeń w MongoDB + 900 opinii klientów</div></div>
              </div>
            </div>
            """,
        },
        {
            "kicker": "3. Baza relacyjna PostgreSQL",
            "title": "Schemat 3NF, blokada kolizji EXCLUDE i transakcje ACID",
            "subtitle": "Integralność terminów wypożyczeń oraz atomowość zakupów egzekwowana przez samą bazę",
            "notes": "Slajd 4 (~1,5 min): podkreślamy przedział półotwarty [) — zwrot 04.07 pozwala wypożyczyć tego samego dnia, ale nakładający termin daje natychmiastowe ExclusionViolation (409). W zloz_zamowienie błąd na drugiej sztuce wycofuje całą transakcję.",
            "body": f"""
            <div class="grid-2-uneven">
              <div class="card card-sql">
                <h3>Model 3NF + <code>outbox_events</code></h3>
                {sql_svg}
                <ul class="compact-list">
                  <li><code>platnosci</code> z więzem <code>CHECK (rezerwacja XOR zamowienie)</code>.</li>
                  <li><code>pozycje_zamowien.egzemplarz_id UNIQUE</code> — brak podwójnej sprzedaży.</li>
                  <li>Widoki: <code>vw_dostepnosc_egzemplarzy</code> i <code>vw_pelne_rezerwacje</code>.</li>
                </ul>
              </div>
              <div class="col-stack">
                <div class="card card-sql">
                  <h3>Blokada nakładających się terminów (<code>btree_gist</code>)</h3>
                  <pre><code>ALTER TABLE rezerwacje ADD CONSTRAINT rezerwacje_brak_kolizji
  EXCLUDE USING gist (
    egzemplarz_id WITH =,
    daterange(data_od, data_do, '[)') WITH &amp;&amp;
  ) WHERE (status &lt;&gt; 'anulowana');</code></pre>
                  <p class="small-note">Przedział <code>[)</code> dopuszcza odbiór nowego klienta w dniu zwrotu poprzedniego, a wyzwalacz <code>BEFORE INSERT</code> pilnuje stanu <code>'sprawny'</code>.</p>
                </div>
                <div class="card">
                  <h3>Atomowe zakupy — funkcja <code>zloz_zamowienie(...)</code></h3>
                  <p class="small-note">Jedna transakcja ACID: nagłówek w <code>zamowienia</code> → pętla z blokadą <code>FOR UPDATE OF e</code> i walidacją braku przyszłych rezerwacji → zapis <code>pozycje_zamowien</code> → zmiana stanu na <code>'sprzedany'</code> → zapis w <code>platnosci</code>. Błąd na dowolnej pozycji wykonuje pełny <code>ROLLBACK</code>.</p>
                </div>
              </div>
            </div>
            """,
        },
        {
            "kicker": "4. Baza relacyjna PostgreSQL — wydajność i analityka",
            "title": "Indeksy uzasadnione planem EXPLAIN i raporty OVER",
            "subtitle": "Eliminacja Seq Scan na kluczowych zapytaniach oraz funkcje okna do raportowania",
            "notes": "Slajd 5 (~1 min): oba plany EXPLAIN pochodzą z działającego PostgreSQL 16 (po ANALYZE). Warto wskazać indeks częściowy idx_rezerwacje_zalegle (0,071 ms) oraz funkcje okna SUM(...) OVER i DENSE_RANK() OVER.",
            "body": """
            <div class="grid-2">
              <div class="card card-sql">
                <h3>Rzeczywiste plany <code>EXPLAIN (ANALYZE, BUFFERS)</code></h3>
                <p class="small-note"><strong>1) Historia klienta</strong> — indeks złożony <code>idx_rezerwacje_klient_data</code>:</p>
                <pre><code>-&gt; Bitmap Heap Scan on rezerwacje (actual time=0.066..0.084 rows=5)
   -&gt; Bitmap Index Scan on idx_rezerwacje_klient_data (rows=5)
Execution Time: 0.261 ms</code></pre>
                <p class="small-note"><strong>2) Zaległe zwroty</strong> — mały indeks częściowy <code>idx_rezerwacje_zalegle</code>:</p>
                <pre><code>Index Scan using idx_rezerwacje_zalegle on rezerwacje
  Index Cond: (data_do &lt; CURRENT_DATE) · rows=12 · buffers=11
Execution Time: 0.071 ms</code></pre>
                <p class="small-note">Ponadto raporty: wykorzystanie % dni egzemplarzy w miesiącu (100% dla <code>GH-001-01</code> w 11.2026) i lista 12 zaległych zwrotów.</p>
              </div>
              <div class="col-stack">
                <div class="card">
                  <h3>Przychód miesięczny (<code>SUM(...) OVER</code> i <code>LAG(...) OVER</code>)</h3>
                  <table class="mini-table">
                    <thead><tr><th>Miesiąc</th><th>Przychód</th><th>Narastająco</th><th>Zmiana m/m</th></tr></thead>
                    <tbody>
                      <tr><td>2025-12</td><td>48 543,00 zł</td><td>48 543,00 zł</td><td>—</td></tr>
                      <tr><td>2026-01</td><td>230 294,89 zł</td><td>278 837,89 zł</td><td>+181 751,89 zł</td></tr>
                      <tr><td>2026-02</td><td>177 589,81 zł</td><td>456 427,70 zł</td><td>-52 705,08 zł</td></tr>
                      <tr><td>2026-11</td><td>20 144,28 zł</td><td><strong>840 334,60 zł</strong></td><td>-4 510,71 zł</td></tr>
                    </tbody>
                  </table>
                </div>
                <div class="card">
                  <h3>Najczęściej wypożyczany sprzęt (<code>DENSE_RANK() OVER</code>)</h3>
                  <table class="mini-table">
                    <thead><tr><th>Poz.</th><th>Produkt</th><th>Wypoż.</th><th>Dni</th></tr></thead>
                    <tbody>
                      <tr><td>1</td><td>Narty biegowe Powder 300 (#36)</td><td>34</td><td>134</td></tr>
                      <tr><td>1</td><td>Narty skiturowe Peak 100 (#26)</td><td>34</td><td>110</td></tr>
                      <tr><td>2</td><td>Narty skiturowe Glacier 200 (#30)</td><td>30</td><td>123</td></tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
            """,
        },
        {
            "kicker": "5. Baza dokumentowa MongoDB",
            "title": "Elastyczny katalog produktów, $jsonSchema i decyzje modelowania",
            "subtitle": "5 kategorii o różnych parametrach, ścisła walidacja pól wspólnych i świadome użycie referencji",
            "notes": "Slajd 6 (~1,5 min): pokazujemy różnicę między rowerem a namiotem oraz odpowiadamy z góry na wymaganie raportowe: co zagnieżdżono (parametry, warianty, zdjęcia) i dlaczego opinie oraz zdarzenia są w osobnych kolekcjach.",
            "body": """
            <div class="grid-2">
              <div class="card card-mongo">
                <h3>Różne parametry w <code>produkty</code> + walidacja <code>$jsonSchema</code></h3>
                <pre><code>// Rower (sql_id: 1) — rama, koła, przerzutki, hamulce
"parametry": { "rama": "M", "rozmiar_kol": "29", "hamulce": "tarczowe hydrauliczne" },
"warianty":  [ { "rozmiar": "M", "kolor": "czarny" }, { "rozmiar": "M", "kolor": "niebieski" } ]

// Namiot (sql_id: 39) — zupełnie inne klucze bez migracji schematu
"parametry": { "liczba_osob": 3, "waga_kg": 3.2, "wodoodpornosc_mm": 5000, "konstrukcja": "igloo" }</code></pre>
                <p class="small-note">Walidator <code>$jsonSchema</code> (<code>strict / error</code>) pilnuje pól wspólnych (<code>sql_id</code>, <code>kategoria_kod enum</code>, niepuste <code>parametry</code>, <code>warianty</code>, <code>zdjecia</code>) — błędny dokument wraca jako kod <code>121</code> (HTTP <code>422</code>).</p>
              </div>
              <div class="card">
                <h3>Zagnieżdżanie (embedding) vs referencje</h3>
                <ul class="compact-list">
                  <li><strong>Zagnieżdżone w <code>produkty</code>:</strong> obiekt <code>parametry</code>, tablice <code>warianty</code> i <code>zdjecia</code> — relacja 1:kilka, wspólny cykl życia, cała karta produktu pobierana jednym <code>find_one</code>.</li>
                  <li><strong>Referencja <code>sql_id</code> → PostgreSQL:</strong> ceny i fizyczne sztuki zostają pod kontrolą transakcji ACID.</li>
                  <li><strong>Osobna kolekcja <code>opinie</code>:</strong> nieograniczony przyrost w czasie (ochrona przed limitem 16 MB i częstą relokacją dokumentu) + własna flaga <code>synced_neo4j</code>.</li>
                  <li><strong>Osobna kolekcja <code>zdarzenia</code>:</strong> wysoki wolumen zapisów <code>insert_one</code> i możliwość wygaszania pojedynczych zdarzeń przez indeks TTL.</li>
                </ul>
              </div>
            </div>
            """,
        },
        {
            "kicker": "6. Baza dokumentowa MongoDB — wyszukiwanie i analityka",
            "title": "Indeksy (TTL 90 dni, $text), wyszukiwarka i 4 agregacje",
            "subtitle": "Potoki wykorzystujące $group, $lookup, $unwind, $facet oraz $bucket na 10 500 zdarzeniach",
            "notes": "Slajd 7 (~1 min): wspominamy dwie praktyczne pułapki rozwiązane podczas implementacji: timestamp jako prawdziwy BSON Date pod TTL, default_language='none' w indeksie tekstowym oraz $round dopiero po $group/$bucket w etapie $project.",
            "body": """
            <div class="grid-2">
              <div class="col-stack">
                <div class="card card-mongo">
                  <h3>Indeksy i wyszukiwarka parametrów kategorii</h3>
                  <ul class="compact-list">
                    <li><strong>Złożone:</strong> <code>(kategoria_kod, czy_akcesorium)</code>, <code>(produkt_id, data)</code>, <code>(kategoria_kod, typ, timestamp)</code>.</li>
                    <li><strong>Tekstowy (<code>$text</code>):</strong> <code>default_language: "none"</code> dla polskich nazw bez błędnego angielskiego stemmingu.</li>
                    <li><strong>TTL 90 dni:</strong> <code>expireAfterSeconds: 7776000</code> na polu <code>timestamp</code> (typ <code>BSON Date</code>).</li>
                  </ul>
                  <pre><code>GET /api/mongo/products/search?kategoria_kod=rowery&amp;rama=M&amp;hamulce=tarczowe
→ #3 Rower gravelowy Alpine 100 | #8 Enduro 100 | #16 Rower górski Enduro 200</code></pre>
                </div>
                <div class="card">
                  <h3>Agregacja 1, 3 i 4 (<code>$lookup</code>, <code>$unwind</code>, <code>$facet</code>, <code>$bucket</code>)</h3>
                  <ul class="compact-list">
                    <li><strong>Oceny produktów:</strong> #35 CarveX 300 (śr. <strong>4,75</strong> / 8 opinii), #48 Horizon 200 (<strong>4,67</strong> / 3).</li>
                    <li><strong>Top frazy tygodnia (7 dni):</strong> <em>hamulce tarczowe</em> (95), <em>rower elektryczny</em> (93), <em>rower górski rama m</em> (93).</li>
                    <li><strong>Koszyki ocen (<code>$bucket</code>):</strong> [2.5–3.5) → 12, [3.5–4.2) → 67, [4.2–5.01) → 31 prod.; kolory (<code>$unwind</code>): czarny (88), niebieski (58).</li>
                  </ul>
                </div>
              </div>
              <div class="card card-mongo">
                <h3>Agregacja 2: Lejek konwersji <code>wyświetlenie → koszyk</code></h3>
                <table class="mini-table">
                  <thead><tr><th>Kategoria</th><th>Wyśw.</th><th>Koszyk</th><th>Klienci</th><th>Konwersja</th></tr></thead>
                  <tbody>
                    <tr><td><code>akcesoria</code></td><td>1 876</td><td>712</td><td>220 / 209</td><td><strong>37,95%</strong></td></tr>
                    <tr><td><code>rowery</code></td><td>1 123</td><td>375</td><td>218 / 172</td><td><strong>33,39%</strong></td></tr>
                    <tr><td><code>narty</code></td><td>983</td><td>284</td><td>217 / 162</td><td><strong>28,89%</strong></td></tr>
                    <tr><td><code>namioty</code></td><td>1 150</td><td>275</td><td>218 / 153</td><td><strong>23,91%</strong></td></tr>
                    <tr><td><code>kajaki</code></td><td>965</td><td>191</td><td>220 / 127</td><td><strong>19,79%</strong></td></tr>
                  </tbody>
                </table>
                <div class="funnel-bars">
                  <div class="f-row"><span>akcesoria</span><div class="f-track"><div class="f-fill" style="width:95%">37,95%</div></div></div>
                  <div class="f-row"><span>rowery</span><div class="f-track"><div class="f-fill" style="width:84%">33,39%</div></div></div>
                  <div class="f-row"><span>narty</span><div class="f-track"><div class="f-fill" style="width:72%">28,89%</div></div></div>
                  <div class="f-row"><span>namioty</span><div class="f-track"><div class="f-fill" style="width:60%">23,91%</div></div></div>
                  <div class="f-row"><span>kajaki</span><div class="f-track"><div class="f-fill" style="width:50%">19,79%</div></div></div>
                </div>
              </div>
            </div>
            """,
        },
        {
            "kicker": "7. Baza grafowa Neo4j",
            "title": "Model grafowy, rekomendacje i akcesoria do 2 kroków",
            "subtitle": "Ograniczenia unikalności, idempotentne MERGE oraz 8 zapytań Cypher bez złączeń JOIN",
            "notes": "Slajd 8 (~1 min): wskazujemy kierunek relacji PASUJE_DO (od akcesorium do produktu nadrzędnego), dzięki któremu [:PASUJE_DO*1..2] znajduje zarówno bagażnik bezpośrednio do roweru (1 krok), jak i sakwy/torbę na ten bagażnik (2 kroki).",
            "body": """
            <div class="grid-2-uneven">
              <div class="card card-neo">
                <h3>Schemat grafu i ograniczenia</h3>
                __NEO_SVG__
                <ul class="compact-list">
                  <li>4 ograniczenia <code>CREATE CONSTRAINT ... IS UNIQUE</code> na ID węzłów.</li>
                  <li>Każdy zapis z generatora i workera używa <code>MERGE</code> (brak duplikatów).</li>
                </ul>
              </div>
              <div class="col-stack">
                <div class="card card-neo">
                  <h3>Q1: „Klienci, którzy wypożyczyli X, wypożyczyli też…”</h3>
                  <pre><code>MATCH (t:Produkt {produkt_id:$pid})&lt;-[:WYPOZYCZYL]-(inny)-[:WYPOZYCZYL]-&gt;(rek)
WHERE rek.produkt_id &lt;&gt; t.produkt_id
  AND NOT EXISTS { MATCH (:Klient {klient_id:$kid})-[:WYPOZYCZYL|KUPIL]-&gt;(rek) }
RETURN rek.nazwa, count(DISTINCT inny) AS wspolni ORDER BY wspolni DESC LIMIT 5</code></pre>
                  <p class="small-note">Dla roweru #1 i klienta #1: #7 Cross 100 (4 wspólnych), #12 Summit 200 (3).</p>
                </div>
                <div class="card">
                  <h3>Q3: Akcesoria do koszyka <code>[:PASUJE_DO*1..2]</code> (dla produktu #1)</h3>
                  <ul class="compact-list">
                    <li><strong>1 krok:</strong> #78 <em>Bagażnik tylny TourRack</em> → Rower górski TrailPro 100.</li>
                    <li><strong>2 kroki:</strong> #98 <em>Torba TopCase</em> i #97 <em>Sakwa 25L</em> → Bagażnik TourRack → TrailPro 100.</li>
                  </ul>
                </div>
              </div>
            </div>
            """.replace("__NEO_SVG__", neo_svg),
        },
        {
            "kicker": "8. Baza grafowa Neo4j — ścieżki, podobieństwo i GDS",
            "title": "Podobieństwo klientów, najkrótsze trasy i GDS PageRank",
            "subtitle": "Wykorzystanie reduce() po wagach krawędzi w km oraz algorytmu centralności Graph Data Science",
            "notes": "Slajd 9 (~1 min): świetny przykład ze ścieżkami Kraków -> Gdańsk: po liczbie skoków wygrywałaby Warszawa (2 krawędzie = 635 km), ale reduce(km) wygrywa drogą 3-skokową przez Katowice i Łódź (620 km).",
            "body": """
            <div class="grid-3">
              <div class="card card-neo">
                <h3>Q4: 5 podobnych klientów</h3>
                <p class="small-note">Miara: <code>2 × wspólne_wypoż + zbliżone_oceny (|Δ|≤1)</code> dla klienta #1:</p>
                <table class="mini-table">
                  <thead><tr><th>Klient</th><th>Miasto</th><th>Wynik</th></tr></thead>
                  <tbody>
                    <tr><td>#77 Przemysław Jas</td><td>Katowice</td><td>6</td></tr>
                    <tr><td>#121 Ernest Korek</td><td>Kraków</td><td>6</td></tr>
                    <tr><td>#153 Radosław Maron</td><td>Kraków</td><td>6</td></tr>
                    <tr><td>#197 Jerzy Bieniak</td><td>Poznań</td><td>6</td></tr>
                    <tr><td>#73 Jerzy Kazimierczyk</td><td>Łódź</td><td>5</td></tr>
                  </tbody>
                </table>
              </div>
              <div class="card card-neo">
                <h3>Q5: Najkrótsza trasa (<code>reduce</code>)</h3>
                <p class="small-note">Trasa Kraków (#1) → Gdańsk (#8) bez powtarzania miast w ścieżce:</p>
                <div class="route-box">
                  <div class="route-win">✓ <strong>620 km</strong> (3 skoki):<br>Kraków → Katowice (80) → Łódź (200) → Gdańsk (340)</div>
                  <div class="route-alt">✗ 635 km (2 skoki):<br>Kraków → Warszawa (295) → Gdańsk (340)</div>
                </div>
                <p class="small-note">Zapytanie optymalizuje sumę kilometrów, nie liczbę przystanków.</p>
              </div>
              <div class="card card-neo">
                <h3>Q8: GDS <code>gds.pageRank.stream</code></h3>
                <p class="small-note">Ranking najważniejszych węzłów <code>:Produkt</code> (krawędzie wypożyczeń, zakupów i <code>PASUJE_DO</code>):</p>
                <table class="mini-table">
                  <thead><tr><th>Produkt</th><th>Score</th></tr></thead>
                  <tbody>
                    <tr><td>#36 Narty Powder 300</td><td><strong>2.3556</strong></td></tr>
                    <tr><td>#26 Narty Peak 100</td><td><strong>2.2595</strong></td></tr>
                    <tr><td>#58 Namiot StormShield 400</td><td><strong>2.2230</strong></td></tr>
                    <tr><td>#4 Rower Summit 100</td><td><strong>2.2104</strong></td></tr>
                    <tr><td>#62 Kajak WaveRider 100</td><td><strong>2.1837</strong></td></tr>
                  </tbody>
                </table>
              </div>
            </div>
            """,
        },
        {
            "kicker": "9. Integracja i niezawodność",
            "title": "Transactional Outbox — spójność przy awarii Neo4j",
            "subtitle": "Odpowiedź na kluczowe pytanie architektoniczne: co się dzieje, gdy SQL zapisze transakcję, a Neo4j nie odpowiada?",
            "notes": "Slajd 10 (~1,5 min): najważniejszy slajd integracyjny. Pokazujemy 4 kroki — brak blokowania sprzedaży w SQL, niezależny zapis do MongoDB i powrót Neo4j do spójności przez idempotentny MERGE.",
            "body": """
            <div class="outbox-flow">
              <div class="flow-step step-1">
                <div class="step-num">1</div>
                <h4>Atomowy <code>COMMIT</code> w PostgreSQL</h4>
                <p>Rezerwacja lub zamówienie zapisuje się razem z wpisem w <code>outbox_events</code> (wyzwalacz <code>AFTER INSERT</code>: <code>synced_neo4j = FALSE</code>, <code>synced_mongo = FALSE</code>). Sprzedaż działa mimo awarii Neo4j.</p>
              </div>
              <div class="flow-step step-2">
                <div class="step-num">2</div>
                <h4>Niezależny zapis do MongoDB</h4>
                <p><code>OutboxWorker</code> (z blokadą <code>pg_try_advisory_lock</code>) dopisuje log do <code>zdarzenia</code> i ustawia <code>synced_mongo = TRUE</code> — nie przerywa przez niedostępność Neo4j.</p>
              </div>
              <div class="flow-step step-3">
                <div class="step-num">3</div>
                <h4>Kontrolowane zatrzymanie dla Neo4j</h4>
                <p>Wyjątek połączenia zostaje obsłużony, rekord czeka w kolejce z <code>synced_neo4j = FALSE</code> (stan przejściowy: <em>eventual consistency</em>). Opinie w MongoDB czekają z flagą <code>synced_neo4j: false</code>.</p>
              </div>
              <div class="flow-step step-4">
                <div class="step-num">4</div>
                <h4>Powrót do spójności po naprawie</h4>
                <p>Kolejny cykl workera (co 3 s lub <code>POST /api/sync/trigger</code>) wykonuje idempotentny Cypher <code>MERGE</code> — ponowne wykonanie nie tworzy duplikatów relacji.</p>
              </div>
            </div>
            <div class="strip-bar">
              <strong>Weryfikacja automatyczna:</strong> test <code>test_outbox_sync_and_neo4j_outage_recovery</code> symuluje awarię portu Bolt Neo4j, sprawdza <code>synced_mongo=True / synced_neo4j=False</code>, a następnie odzyskanie spójności.
            </div>
            """,
        },
        {
            "kicker": "10. Trzy funkcje przekrojowe i demonstracja",
            "title": "Wszystkie trzy bazy jako jeden system (+ plan pokazu na żywo)",
            "subtitle": "Każda funkcja łączy dane z co najmniej dwóch silników w jednym żądaniu HTTP",
            "notes": "Slajd 11 (~1 min przed przejściem do live demo): omawiamy 3 funkcje przekrojowe i zapowiadamy przejście do Swagger UI oraz Neo4j Browser zgodnie ze scenariuszem.",
            "body": """
            <div class="grid-2-uneven">
              <div class="card">
                <h3>3 funkcje przekrojowe (FastAPI)</h3>
                <table class="mini-table">
                  <thead><tr><th>Funkcja / Endpoint</th><th>SQL</th><th>MongoDB</th><th>Neo4j</th></tr></thead>
                  <tbody>
                    <tr><td><strong>1. Strona produktu</strong><br><code>/api/products/1/card</code></td><td>ceny + wolne sztuki w miastach</td><td>opis, parametry, opinie + log wyświetlenia</td><td>akcesoria <code>*1..2</code> + „kupili też”</td></tr>
                    <tr><td><strong>2. Najbliższy sprzęt</strong><br><code>/api/products/25/nearest</code></td><td>miasta z wolną sztuką w terminie</td><td><em>(opcjonalnie)</em></td><td>najkrótsza trasa km od miasta klienta</td></tr>
                    <tr><td><strong>3. Profil klienta</strong><br><code>/api/clients/1/profile</code></td><td>historia rezerwacji i zamówień</td><td>ostatnio oglądane i koszyk</td><td>rekomendacje z grafu</td></tr>
                  </tbody>
                </table>
                <div class="pill-row">
                  <span class="pill pill-mongo">26 / 26 testów pytest PASSED na żywych kontenerach</span>
                </div>
              </div>
              <div class="card card-api">
                <h3>Plan demonstracji na żywo (~5 min)</h3>
                <ol class="compact-list">
                  <li><code>GET /api/products/1/card</code> oraz <code>/nearest</code> — dane z 3 baz naraz.</li>
                  <li><code>POST /api/sql/rentals</code> — blokada kolizji terminu (<strong>409</strong>) vs dzień zwrotu (<strong>201</strong>).</li>
                  <li><code>GET /api/mongo/products/search</code> (rowery rama M, tarczowe) + błąd <code>$jsonSchema</code> (<strong>422</strong>).</li>
                  <li>Neo4j Browser <code>:7474</code> — podgląd sieci miast oraz <code>PASUJE_DO*1..2</code>.</li>
                  <li><code>POST /api/sync/demo/review</code> + <code>/api/sync/trigger</code> — synchronizacja opinii do Neo4j.</li>
                </ol>
              </div>
            </div>
            """,
        },
        {
            "kicker": "11. Wnioski z realizacji projektu",
            "title": "Co było łatwe, a co trudne w każdej z baz?",
            "subtitle": "Doświadczenia inżynierskie zebrane podczas projektowania i testowania stosu GearHub",
            "notes": "Slajd 12 (~1 min): podsumowanie wymagane także w raporcie — pokazujemy, że rozumiemy nie tylko składnię, ale i praktyczne pułapki każdego z trzech silników.",
            "body": """
            <div class="grid-3">
              <div class="card card-sql">
                <h3>PostgreSQL 16</h3>
                <p class="tag-good">Łatwe / Mocne strony</p>
                <ul class="compact-list">
                  <li>Ochrona finansowa ACID, klucze obce i <code>CHECK</code>.</li>
                  <li>Czytelne raporty z funkcjami okna (<code>OVER</code>, <code>LAG</code>, <code>DENSE_RANK</code>).</li>
                </ul>
                <p class="tag-hard">Trudniejsze / Pułapki</p>
                <ul class="compact-list">
                  <li>Konfiguracja <code>btree_gist</code> i przedziału <code>[)</code> w <code>EXCLUDE</code>.</li>
                  <li>Synchronizacja współbieżnego workera (<code>pg_try_advisory_lock</code>) z testami.</li>
                </ul>
              </div>
              <div class="card card-mongo">
                <h3>MongoDB 7</h3>
                <p class="tag-good">Łatwe / Mocne strony</p>
                <ul class="compact-list">
                  <li>Katalog 5 różnych kategorii bez migracji kolumn.</li>
                  <li>Szybki odczyt zagnieżdżonych wariantów i zdjęć.</li>
                </ul>
                <p class="tag-hard">Trudniejsze / Pułapki</p>
                <ul class="compact-list">
                  <li>TTL działa wyłącznie dla prawdziwego typu <code>BSON Date</code>.</li>
                  <li>Indeks <code>$text</code> dla j. polskiego wymaga <code>default_language: "none"</code>.</li>
                  <li><code>$round</code> po akumulatorze <code>$avg</code> wymaga osobnego etapu <code>$project</code>.</li>
                </ul>
              </div>
              <div class="card card-neo">
                <h3>Neo4j 5</h3>
                <p class="tag-good">Łatwe / Mocne strony</p>
                <ul class="compact-list">
                  <li>Zwięzłe zapytania wielokrokowe (<code>[:PASUJE_DO*1..2]</code>).</li>
                  <li>Gotowy algorytm PageRank z biblioteki GDS.</li>
                </ul>
                <p class="tag-hard">Trudniejsze / Pułapki</p>
                <ul class="compact-list">
                  <li>Eliminowanie cykli w ścieżkach o zmiennej długości.</li>
                  <li>Obsługa wartości <code>NULL</code> przy sortowaniu średnich ocen (<code>coalesce</code>).</li>
                  <li>Idempotentność synchronizacji (<code>MERGE</code> + unikalne ID relacji).</li>
                </ul>
              </div>
            </div>
            <div class="strip-bar">
              <strong>Narzędzia AI:</strong> wsparcie przy szkielecie Docker/FastAPI, generatorze <code>Faker</code> i testach; wszystkie zapytania i plany <code>EXPLAIN</code> zweryfikowane na żywych kontenerach. <strong>Dziękujemy za uwagę — czas na pokaz na żywo!</strong>
            </div>
            """,
        },
    ]


def build_html(slides: list[dict[str, str]]) -> str:
    total = len(slides)
    sections: list[str] = []
    notes_json_items: list[str] = []

    for idx, slide in enumerate(slides, start=1):
        notes_json_items.append(slide["notes"])
        is_first = " is-active" if idx == 1 else ""
        sections.append(
            f"""
            <section class="slide{is_first}" data-index="{idx - 1}" data-notes="{html.escape(slide['notes'])}">
              <header class="slide-header">
                <div class="kicker">{html.escape(slide['kicker'])}</div>
                <h1>{html.escape(slide['title'])}</h1>
                <div class="subtitle">{html.escape(slide['subtitle'])}</div>
              </header>
              <div class="slide-body">
                {slide['body']}
              </div>
              <footer class="slide-footer">
                <span>GearHub — PostgreSQL · MongoDB · Neo4j</span>
                <span>Slajd {idx} / {total}</span>
              </footer>
            </section>
            """
        )

    slides_html = "\n".join(sections)

    return f"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="UTF-8">
<title>GearHub — Prezentacja projektu</title>
<style>
  @page {{
    size: 1280px 720px;
    margin: 0;
  }}
  * {{
    box-sizing: border-box;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  html, body {{
    margin: 0;
    padding: 0;
    font-family: "Segoe UI", "Liberation Sans", Arial, sans-serif;
    color: #0f172a;
    background: #0f172a;
  }}
  .deck {{
    width: 100%;
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
  }}
  section.slide {{
    width: 1280px;
    height: 720px;
    background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
    padding: 28px 44px 42px 44px;
    position: relative;
    display: none;
    flex-direction: column;
    overflow: hidden;
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45);
  }}
  section.slide.is-active {{
    display: flex;
  }}
  .slide-header {{
    border-bottom: 2px solid #e2e8f0;
    padding-bottom: 10px;
    margin-bottom: 14px;
    flex-shrink: 0;
  }}
  .kicker {{
    font-size: 13px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #1d4ed8;
    margin-bottom: 4px;
  }}
  .slide-header h1 {{
    font-size: 28px;
    line-height: 1.18;
    margin: 0;
    color: #0f172a;
  }}
  .subtitle {{
    font-size: 14.5px;
    color: #475569;
    margin-top: 4px;
  }}
  .slide-body {{
    flex: 1;
    display: flex;
    flex-direction: column;
    justify-content: flex-start;
    gap: 12px;
    overflow: hidden;
  }}
  .slide-footer {{
    position: absolute;
    left: 44px;
    right: 44px;
    bottom: 12px;
    display: flex;
    justify-content: space-between;
    font-size: 12px;
    color: #64748b;
    border-top: 1px solid #e2e8f0;
    padding-top: 6px;
  }}

  /* Karty i siatki */
  .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; align-items: stretch; }}
  .grid-2-uneven {{ display: grid; grid-template-columns: 1.05fr 0.95fr; gap: 16px; align-items: stretch; }}
  .grid-3 {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; align-items: stretch; }}
  .grid-arch {{ display: grid; grid-template-columns: 1.48fr 0.52fr; gap: 16px; align-items: stretch; }}
  .col-stack {{ display: flex; flex-direction: column; gap: 12px; }}

  .card {{
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 10px;
    padding: 13px 15px;
    box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
  }}
  .card h3 {{
    margin: 0 0 8px 0;
    font-size: 16px;
    color: #0f172a;
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px;
  }}
  .card-sql {{ border-top: 4px solid #2563eb; }}
  .card-mongo {{ border-top: 4px solid #059669; }}
  .card-neo {{ border-top: 4px solid #ea580c; }}
  .card-api {{ border-top: 4px solid #0284c7; }}

  .badge {{
    margin-left: auto;
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 999px;
    font-weight: 700;
  }}
  .badge-sql {{ background: #dbeafe; color: #1e40af; }}
  .badge-mongo {{ background: #d1fae5; color: #065f46; }}
  .badge-neo {{ background: #ffedd5; color: #9a3412; }}

  .hero-pills, .pill-row {{ display: flex; flex-wrap: wrap; gap: 10px; margin-top: 4px; }}
  .pill {{
    font-size: 13.5px;
    font-weight: 700;
    padding: 6px 13px;
    border-radius: 999px;
  }}
  .pill-sql {{ background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; }}
  .pill-mongo {{ background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; }}
  .pill-neo {{ background: #fff7ed; color: #c2410c; border: 1px solid #fed7aa; }}
  .pill-api {{ background: #f0f9ff; color: #0369a1; border: 1px solid #bae6fd; }}

  .hero-box {{
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-left: 5px solid #1d4ed8;
    border-radius: 10px;
    padding: 18px 22px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .hero-lead {{ font-size: 17px; line-height: 1.45; color: #1e293b; }}
  .footer-note {{ font-size: 14px; color: #334155; background: #f1f5f9; padding: 9px 14px; border-radius: 8px; }}

  ul, ol {{ margin: 4px 0; padding-left: 20px; }}
  li {{ margin-bottom: 6px; font-size: 14px; line-height: 1.38; }}
  .compact-list li {{ margin-bottom: 4px; font-size: 13px; line-height: 1.34; }}
  .small-note {{ font-size: 13px; line-height: 1.38; margin: 4px 0; color: #334155; }}

  code {{
    font-family: "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 12.2px;
    background: #f1f5f9;
    padding: 1px 5px;
    border-radius: 4px;
    color: #0f172a;
  }}
  pre {{
    background: #0f172a;
    color: #e2e8f0;
    border-radius: 7px;
    padding: 9px 12px;
    margin: 5px 0;
    font-family: "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 11.4px;
    line-height: 1.35;
    white-space: pre-wrap;
    word-break: break-word;
  }}
  pre code {{ background: transparent; color: inherit; padding: 0; font-size: inherit; }}

  table {{ width: 100%; border-collapse: collapse; }}
  .team-table th, .team-table td {{
    border: 1px solid #cbd5e1;
    padding: 8px 11px;
    font-size: 14px;
    text-align: left;
  }}
  .team-table th {{ background: #f1f5f9; }}
  .tc {{ text-align: center !important; width: 46px; }}

  .mini-table th, .mini-table td {{
    border: 1px solid #cbd5e1;
    padding: 5px 7px;
    font-size: 12.2px;
    text-align: left;
    vertical-align: top;
  }}
  .mini-table th {{ background: #f1f5f9; font-weight: 700; }}
  .mini-table tr:nth-child(even) td {{ background: #f8fafc; }}

  .strip-bar {{
    background: #eff6ff;
    border: 1px solid #bfdbfe;
    border-radius: 8px;
    padding: 10px 14px;
    font-size: 13.5px;
    color: #1e3a8a;
  }}

  .kpi-col {{ display: flex; flex-direction: column; gap: 9px; justify-content: space-between; }}
  .kpi {{
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-left: 4px solid #0284c7;
    border-radius: 8px;
    padding: 9px 12px;
  }}
  .kpi-val {{ font-size: 22px; font-weight: 800; color: #0f172a; line-height: 1.1; }}
  .kpi-lbl {{ font-size: 12px; color: #475569; margin-top: 2px; }}

  .svg-fit svg {{ width: 100%; height: auto; display: block; }}
  .svg-arch svg {{ max-height: 465px; margin: 0 auto; }}
  .svg-sql svg {{ max-height: 300px; margin: 0 auto 6px auto; }}
  .svg-neo svg {{ max-height: 315px; margin: 0 auto 6px auto; }}

  .funnel-bars {{ margin-top: 12px; display: flex; flex-direction: column; gap: 7px; }}
  .f-row {{ display: grid; grid-template-columns: 78px 1fr; align-items: center; gap: 8px; font-size: 12px; font-weight: 700; }}
  .f-track {{ background: #e2e8f0; border-radius: 6px; height: 22px; overflow: hidden; }}
  .f-fill {{ background: linear-gradient(90deg, #10b981, #059669); color: #fff; font-size: 11.5px; line-height: 22px; padding-left: 8px; border-radius: 6px; }}

  .route-box {{ display: flex; flex-direction: column; gap: 8px; margin: 8px 0; }}
  .route-win {{ background: #ecfdf5; border: 1px solid #6ee7b7; border-radius: 6px; padding: 8px 10px; font-size: 12.5px; color: #065f46; }}
  .route-alt {{ background: #fef2f2; border: 1px solid #fecaca; border-radius: 6px; padding: 8px 10px; font-size: 12.5px; color: #991b1b; }}

  .outbox-flow {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-top: 6px; }}
  .flow-step {{
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 10px;
    padding: 14px 13px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .flow-step h4 {{ margin: 0; font-size: 14.5px; color: #0f172a; }}
  .flow-step p {{ margin: 0; font-size: 13px; line-height: 1.4; color: #334155; }}
  .step-num {{
    width: 30px; height: 30px; border-radius: 50%;
    color: #fff; font-weight: 800; font-size: 15px;
    display: flex; align-items: center; justify-content: center;
  }}
  .step-1 {{ border-top: 4px solid #2563eb; }} .step-1 .step-num {{ background: #2563eb; }}
  .step-2 {{ border-top: 4px solid #059669; }} .step-2 .step-num {{ background: #059669; }}
  .step-3 {{ border-top: 4px solid #d97706; }} .step-3 .step-num {{ background: #d97706; }}
  .step-4 {{ border-top: 4px solid #0f766e; }} .step-4 .step-num {{ background: #0f766e; }}

  .tag-good, .tag-hard {{
    display: inline-block; font-size: 11.5px; font-weight: 700;
    padding: 2px 8px; border-radius: 4px; margin: 4px 0 3px 0;
  }}
  .tag-good {{ background: #dcfce7; color: #166534; }}
  .tag-hard {{ background: #fee2e2; color: #991b1b; }}

  /* Nawigacja i notatki tylko na ekranie */
  .controls {{
    position: fixed;
    right: 18px;
    bottom: 14px;
    background: rgba(15, 23, 42, 0.85);
    color: #f8fafc;
    border-radius: 999px;
    padding: 6px 12px;
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 12px;
    z-index: 30;
    backdrop-filter: blur(6px);
  }}
  .controls button {{
    background: #1e293b;
    color: #f8fafc;
    border: 1px solid #475569;
    border-radius: 6px;
    padding: 4px 9px;
    cursor: pointer;
    font-size: 12px;
  }}
  .controls button:hover {{ background: #334155; }}
  .notes-drawer {{
    position: fixed;
    left: 20px;
    bottom: 14px;
    max-width: 660px;
    background: rgba(15, 23, 42, 0.92);
    color: #f8fafc;
    border: 1px solid #475569;
    border-radius: 10px;
    padding: 10px 14px;
    font-size: 13px;
    line-height: 1.4;
    display: none;
    z-index: 30;
  }}
  .notes-drawer.open {{ display: block; }}

  @media print {{
    html, body {{ background: #ffffff; }}
    .deck {{ display: block; min-height: auto; overflow: visible; }}
    section.slide {{
      display: flex !important;
      transform: none !important;
      box-shadow: none;
      margin: 0;
      page-break-after: always;
      break-after: page;
    }}
    section.slide:last-of-type {{
      page-break-after: auto;
      break-after: auto;
    }}
    .controls, .notes-drawer {{ display: none !important; }}
  }}
</style>
</head>
<body>
<main class="deck" id="deck">
{slides_html}
</main>

<div class="notes-drawer" id="notesDrawer"></div>
<div class="controls" aria-label="Sterowanie prezentacją">
  <button type="button" id="prevBtn">← Poprzedni</button>
  <span id="counter">1 / {total}</span>
  <button type="button" id="nextBtn">Następny →</button>
  <button type="button" id="notesBtn" title="Skrót N">Notatki (N)</button>
  <button type="button" id="fsBtn" title="Skrót F">Pełny ekran (F)</button>
</div>

<script>
(() => {{
  const slides = Array.from(document.querySelectorAll("section.slide"));
  const counter = document.getElementById("counter");
  const notesDrawer = document.getElementById("notesDrawer");
  let current = 0;

  function fitActive() {{
    const scale = Math.min(window.innerWidth / 1280, window.innerHeight / 720);
    slides.forEach((s) => {{ s.style.transform = `scale(${{scale}})`; }});
  }}

  function show(index) {{
    current = Math.max(0, Math.min(slides.length - 1, index));
    slides.forEach((s, i) => s.classList.toggle("is-active", i === current));
    counter.textContent = `${{current + 1}} / ${{slides.length}}`;
    notesDrawer.textContent = slides[current].dataset.notes || "";
  }}

  document.getElementById("prevBtn").addEventListener("click", () => show(current - 1));
  document.getElementById("nextBtn").addEventListener("click", () => show(current + 1));
  document.getElementById("notesBtn").addEventListener("click", () => notesDrawer.classList.toggle("open"));
  document.getElementById("fsBtn").addEventListener("click", () => {{
    if (!document.fullscreenElement) document.documentElement.requestFullscreen();
    else document.exitFullscreen();
  }});

  window.addEventListener("keydown", (e) => {{
    if (["ArrowRight", "PageDown", " "].includes(e.key)) {{ e.preventDefault(); show(current + 1); }}
    else if (["ArrowLeft", "PageUp"].includes(e.key)) {{ e.preventDefault(); show(current - 1); }}
    else if (e.key === "Home") show(0);
    else if (e.key === "End") show(slides.length - 1);
    else if (e.key.toLowerCase() === "n") notesDrawer.classList.toggle("open");
    else if (e.key.toLowerCase() === "f") document.getElementById("fsBtn").click();
  }});

  window.addEventListener("resize", fitActive);
  fitActive();
  show(0);
}})();
</script>
</body>
</html>
"""


def build_presentation(
    report_md: Path = DEFAULT_REPORT_MD,
    html_out: Path = DEFAULT_HTML,
    pdf_out: Path = DEFAULT_PDF,
) -> tuple[Path, Path]:
    team_rows = _load_team_rows(report_md)
    slides = build_slides_data(team_rows)
    html_text = build_html(slides)
    html_out.write_text(html_text, encoding="utf-8")

    browser = _find_browser()
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf_out.resolve()}",
        html_out.resolve().as_uri(),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return html_out, pdf_out


if __name__ == "__main__":
    html_file, pdf_file = build_presentation()
    print(f"Wygenerowano prezentację HTML: {html_file}")
    print(f"Wygenerowano prezentację PDF:  {pdf_file}")
