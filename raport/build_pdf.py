"""Generator raportu PDF z pliku Markdown przy użyciu Chrome/Edge headless."""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

RAPORT_DIR = Path(__file__).resolve().parent
DEFAULT_MD = RAPORT_DIR / "raport_koncowy.md"
DEFAULT_PDF = RAPORT_DIR / "raport_koncowy.pdf"


SVG_ARCHITEKTURA = """
<div class="diagram-box">
<svg viewBox="0 0 820 332" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Architektura GearHub">
  <defs>
    <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#334155"/>
    </marker>
    <marker id="arrow-dashed" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#0f766e"/>
    </marker>
  </defs>

  <rect x="265" y="10" width="290" height="46" rx="8" fill="#f1f5f9" stroke="#475569" stroke-width="1.5"/>
  <text x="410" y="30" text-anchor="middle" font-size="13" font-weight="700" fill="#0f172a">Klient HTTP / Swagger UI / testy pytest</text>
  <text x="410" y="46" text-anchor="middle" font-size="11" fill="#475569">http://localhost:8000/docs</text>

  <rect x="180" y="84" width="460" height="58" rx="8" fill="#e0f2fe" stroke="#0284c7" stroke-width="1.8"/>
  <text x="410" y="107" text-anchor="middle" font-size="14" font-weight="700" fill="#0c4a6e">Warstwa aplikacji — FastAPI (Python 3.13)</text>
  <text x="410" y="125" text-anchor="middle" font-size="10.8" fill="#0369a1">Routery SQL / Mongo / Graph + 3 funkcje przekrojowe + OutboxWorker (co 3 s)</text>

  <line x1="410" y1="56" x2="410" y2="82" stroke="#334155" stroke-width="1.6" marker-end="url(#arrow)"/>

  <rect x="20" y="182" width="240" height="114" rx="8" fill="#eff6ff" stroke="#2563eb" stroke-width="1.8"/>
  <text x="140" y="204" text-anchor="middle" font-size="13" font-weight="700" fill="#1e3a8a">PostgreSQL 16 (źródło prawdy)</text>
  <text x="140" y="223" text-anchor="middle" font-size="11" fill="#1e40af">klienci, adresy, miasta, produkty, egzemplarze</text>
  <text x="140" y="239" text-anchor="middle" font-size="11" fill="#1e40af">rezerwacje (EXCLUDE), zamówienia (ACID)</text>
  <text x="140" y="255" text-anchor="middle" font-size="11" fill="#1e40af">płatności, widoki, raporty OVER</text>
  <rect x="38" y="264" width="204" height="23" rx="4" fill="#dbeafe" stroke="#3b82f6" stroke-width="1"/>
  <text x="140" y="279" text-anchor="middle" font-size="10.5" font-weight="700" fill="#1e3a8a">outbox_events (wyzwalacze AFTER INSERT)</text>

  <rect x="290" y="182" width="240" height="114" rx="8" fill="#ecfdf5" stroke="#059669" stroke-width="1.8"/>
  <text x="410" y="204" text-anchor="middle" font-size="13" font-weight="700" fill="#064e3b">MongoDB 7 (katalog i logi)</text>
  <text x="410" y="223" text-anchor="middle" font-size="11" fill="#065f46">produkty ($jsonSchema, $text, parametry)</text>
  <text x="410" y="239" text-anchor="middle" font-size="11" fill="#065f46">opinie (ocena 1-5, synced_neo4j)</text>
  <text x="410" y="255" text-anchor="middle" font-size="11" fill="#065f46">zdarzenia (BSON Date + TTL 90 dni)</text>
  <text x="410" y="274" text-anchor="middle" font-size="10.5" font-weight="600" fill="#047857">wyszukiwarka + 4 potoki agregacji</text>

  <rect x="560" y="182" width="240" height="114" rx="8" fill="#fff7ed" stroke="#ea580c" stroke-width="1.8"/>
  <text x="680" y="204" text-anchor="middle" font-size="13" font-weight="700" fill="#7c2d12">Neo4j 5 + APOC / GDS</text>
  <text x="680" y="223" text-anchor="middle" font-size="11" fill="#9a3412">Klient, Produkt, Kategoria, Miasto</text>
  <text x="680" y="239" text-anchor="middle" font-size="11" fill="#9a3412">WYPOZYCZYL, KUPIL, OCENIL</text>
  <text x="680" y="255" text-anchor="middle" font-size="11" fill="#9a3412">PASUJE_DO*1..2, POLACZENIE (km)</text>
  <text x="680" y="274" text-anchor="middle" font-size="10.5" font-weight="600" fill="#c2410c">rekomendacje, ścieżki, PageRank</text>

  <line x1="280" y1="142" x2="150" y2="180" stroke="#334155" stroke-width="1.6" marker-end="url(#arrow)"/>
  <line x1="410" y1="142" x2="410" y2="180" stroke="#334155" stroke-width="1.6" marker-end="url(#arrow)"/>
  <line x1="540" y1="142" x2="670" y2="180" stroke="#334155" stroke-width="1.6" marker-end="url(#arrow)"/>

  <path d="M 242 280 C 265 292, 275 292, 298 278" fill="none" stroke="#0f766e" stroke-width="1.5" stroke-dasharray="4,3" marker-end="url(#arrow-dashed)"/>
  <path d="M 520 260 C 538 260, 544 260, 558 260" fill="none" stroke="#0f766e" stroke-width="1.5" stroke-dasharray="4,3" marker-end="url(#arrow-dashed)"/>
  <path d="M 140 296 C 280 310, 540 310, 680 296" fill="none" stroke="#0f766e" stroke-width="1.5" stroke-dasharray="4,3" marker-end="url(#arrow-dashed)"/>
  <text x="410" y="324" text-anchor="middle" font-size="10.5" font-weight="600" fill="#0f766e">Asynchroniczna synchronizacja po COMMIT (Transactional Outbox + flaga synced_neo4j)</text>
</svg>
<div class="diagram-caption">Rys. 1. Architektura polyglot persistence systemu GearHub oraz przepływ synchronizacji Outbox.</div>
</div>
"""


SVG_SQL = """
<div class="diagram-box">
<svg viewBox="0 0 820 275" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Schemat relacyjny PostgreSQL">
  <defs>
    <marker id="fk" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569"/>
    </marker>
  </defs>

  <rect x="20" y="18" width="150" height="62" rx="6" fill="#f8fafc" stroke="#3b82f6" stroke-width="1.5"/>
  <text x="95" y="37" text-anchor="middle" font-size="12" font-weight="700" fill="#1e3a8a">miasta</text>
  <text x="95" y="54" text-anchor="middle" font-size="10.5" fill="#334155">PK miasto_id</text>
  <text x="95" y="69" text-anchor="middle" font-size="10.5" fill="#334155">UK nazwa</text>

  <rect x="20" y="106" width="150" height="72" rx="6" fill="#f8fafc" stroke="#3b82f6" stroke-width="1.5"/>
  <text x="95" y="125" text-anchor="middle" font-size="12" font-weight="700" fill="#1e3a8a">adresy</text>
  <text x="95" y="142" text-anchor="middle" font-size="10.5" fill="#334155">PK adres_id</text>
  <text x="95" y="157" text-anchor="middle" font-size="10.5" fill="#334155">UK/FK klient_id, miasto_id</text>
  <text x="95" y="171" text-anchor="middle" font-size="10" fill="#64748b">ulica, kod_pocztowy</text>

  <rect x="20" y="198" width="150" height="66" rx="6" fill="#f8fafc" stroke="#3b82f6" stroke-width="1.5"/>
  <text x="95" y="217" text-anchor="middle" font-size="12" font-weight="700" fill="#1e3a8a">klienci</text>
  <text x="95" y="234" text-anchor="middle" font-size="10.5" fill="#334155">PK klient_id</text>
  <text x="95" y="249" text-anchor="middle" font-size="10" fill="#64748b">imie, nazwisko, email (UK)</text>

  <rect x="230" y="18" width="170" height="72" rx="6" fill="#f8fafc" stroke="#3b82f6" stroke-width="1.5"/>
  <text x="315" y="37" text-anchor="middle" font-size="12" font-weight="700" fill="#1e3a8a">egzemplarze</text>
  <text x="315" y="54" text-anchor="middle" font-size="10.5" fill="#334155">PK egzemplarz_id</text>
  <text x="315" y="69" text-anchor="middle" font-size="10.5" fill="#334155">FK produkt_id, miasto_id</text>
  <text x="315" y="83" text-anchor="middle" font-size="10" fill="#64748b">numer_seryjny (UK), stan</text>

  <rect x="460" y="18" width="160" height="72" rx="6" fill="#f8fafc" stroke="#3b82f6" stroke-width="1.5"/>
  <text x="540" y="37" text-anchor="middle" font-size="12" font-weight="700" fill="#1e3a8a">produkty</text>
  <text x="540" y="54" text-anchor="middle" font-size="10.5" fill="#334155">PK produkt_id</text>
  <text x="540" y="69" text-anchor="middle" font-size="10" fill="#64748b">nazwa (UK), cena_doba</text>
  <text x="540" y="83" text-anchor="middle" font-size="10" fill="#64748b">cena_zakupu, czy_akcesorium</text>

  <rect x="225" y="114" width="185" height="80" rx="6" fill="#eff6ff" stroke="#1d4ed8" stroke-width="1.8"/>
  <text x="317" y="133" text-anchor="middle" font-size="12" font-weight="700" fill="#1e3a8a">rezerwacje</text>
  <text x="317" y="150" text-anchor="middle" font-size="10.5" fill="#334155">PK rezerwacja_id</text>
  <text x="317" y="165" text-anchor="middle" font-size="10.5" fill="#334155">FK egzemplarz_id, klient_id</text>
  <text x="317" y="182" text-anchor="middle" font-size="10" font-weight="700" fill="#b91c1c">EXCLUDE gist (egz, daterange)</text>

  <rect x="455" y="114" width="175" height="68" rx="6" fill="#f8fafc" stroke="#3b82f6" stroke-width="1.5"/>
  <text x="542" y="133" text-anchor="middle" font-size="12" font-weight="700" fill="#1e3a8a">pozycje_zamowien</text>
  <text x="542" y="150" text-anchor="middle" font-size="10.5" fill="#334155">PK pozycja_id</text>
  <text x="542" y="165" text-anchor="middle" font-size="10.5" fill="#334155">FK zamowienie_id, UK egzemplarz_id</text>

  <rect x="455" y="202" width="175" height="62" rx="6" fill="#f8fafc" stroke="#3b82f6" stroke-width="1.5"/>
  <text x="542" y="221" text-anchor="middle" font-size="12" font-weight="700" fill="#1e3a8a">zamowienia</text>
  <text x="542" y="238" text-anchor="middle" font-size="10.5" fill="#334155">PK zamowienie_id, FK klient_id</text>
  <text x="542" y="253" text-anchor="middle" font-size="10" fill="#64748b">data_zamowienia, status</text>

  <rect x="225" y="206" width="185" height="58" rx="6" fill="#f8fafc" stroke="#3b82f6" stroke-width="1.5"/>
  <text x="317" y="224" text-anchor="middle" font-size="12" font-weight="700" fill="#1e3a8a">platnosci</text>
  <text x="317" y="240" text-anchor="middle" font-size="10" fill="#334155">PK platnosc_id, kwota, metoda</text>
  <text x="317" y="254" text-anchor="middle" font-size="10" fill="#b91c1c">CHECK (rezerwacja XOR zamowienie)</text>

  <rect x="655" y="114" width="150" height="80" rx="6" fill="#f0fdfa" stroke="#0f766e" stroke-width="1.6"/>
  <text x="730" y="133" text-anchor="middle" font-size="12" font-weight="700" fill="#115e59">outbox_events</text>
  <text x="730" y="150" text-anchor="middle" font-size="10.5" fill="#334155">PK event_id</text>
  <text x="730" y="165" text-anchor="middle" font-size="10" fill="#334155">event_type, payload JSONB</text>
  <text x="730" y="181" text-anchor="middle" font-size="10" fill="#0f766e">synced_neo4j, synced_mongo</text>

  <line x1="95" y1="106" x2="95" y2="82" stroke="#475569" stroke-width="1.3" marker-end="url(#fk)"/>
  <line x1="95" y1="180" x2="95" y2="196" stroke="#475569" stroke-width="1.3" marker-end="url(#fk)"/>
  <line x1="230" y1="49" x2="172" y2="49" stroke="#475569" stroke-width="1.3" marker-end="url(#fk)"/>
  <line x1="400" y1="54" x2="458" y2="54" stroke="#475569" stroke-width="1.3" marker-end="url(#fk)"/>
  <line x1="315" y1="114" x2="315" y2="92" stroke="#475569" stroke-width="1.3" marker-end="url(#fk)"/>
  <line x1="225" y1="165" x2="172" y2="215" stroke="#475569" stroke-width="1.3" marker-end="url(#fk)"/>
  <line x1="455" y1="233" x2="172" y2="233" stroke="#475569" stroke-width="1.3" marker-end="url(#fk)"/>
  <line x1="542" y1="182" x2="542" y2="200" stroke="#475569" stroke-width="1.3" marker-end="url(#fk)"/>
  <line x1="470" y1="114" x2="402" y2="82" stroke="#475569" stroke-width="1.3" marker-end="url(#fk)"/>
  <line x1="317" y1="206" x2="317" y2="196" stroke="#475569" stroke-width="1.3" marker-end="url(#fk)"/>
  <line x1="410" y1="235" x2="453" y2="235" stroke="#475569" stroke-width="1.3" marker-end="url(#fk)"/>
</svg>
<div class="diagram-caption">Rys. 2. Schemat relacyjny bazy PostgreSQL (3NF) z ograniczeniem EXCLUDE oraz tabelą outbox_events.</div>
</div>
"""


SVG_NEO4J = """
<div class="diagram-box">
<svg viewBox="0 0 820 235" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Model grafu Neo4j">
  <defs>
    <marker id="rel" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569"/>
    </marker>
  </defs>

  <circle cx="115" cy="115" r="46" fill="#fef3c7" stroke="#d97706" stroke-width="2"/>
  <text x="115" y="110" text-anchor="middle" font-size="13" font-weight="700" fill="#78350f">:Klient</text>
  <text x="115" y="126" text-anchor="middle" font-size="10" fill="#92400e">klient_id (UK)</text>

  <circle cx="430" cy="115" r="50" fill="#dbeafe" stroke="#2563eb" stroke-width="2"/>
  <text x="430" y="109" text-anchor="middle" font-size="13" font-weight="700" fill="#1e3a8a">:Produkt</text>
  <text x="430" y="125" text-anchor="middle" font-size="10" fill="#1e40af">produkt_id (UK)</text>
  <text x="430" y="138" text-anchor="middle" font-size="9.5" fill="#1e40af">czy_akcesorium</text>

  <circle cx="705" cy="65" r="44" fill="#dcfce7" stroke="#16a34a" stroke-width="2"/>
  <text x="705" y="61" text-anchor="middle" font-size="12.5" font-weight="700" fill="#14532d">:Kategoria</text>
  <text x="705" y="77" text-anchor="middle" font-size="10" fill="#166534">kategoria_kod</text>

  <circle cx="115" cy="200" r="30" fill="#f3e8ff" stroke="#9333ea" stroke-width="2"/>
  <text x="115" y="198" text-anchor="middle" font-size="12" font-weight="700" fill="#581c87">:Miasto</text>
  <text x="115" y="212" text-anchor="middle" font-size="9.5" fill="#6b21a8">miasto_id</text>

  <line x1="158" y1="95" x2="380" y2="95" stroke="#475569" stroke-width="1.5" marker-end="url(#rel)"/>
  <text x="270" y="88" text-anchor="middle" font-size="10.5" font-weight="600" fill="#0f172a">WYPOZYCZYL {rezerwacja_id, data, liczba_dni}</text>

  <line x1="161" y1="115" x2="378" y2="115" stroke="#475569" stroke-width="1.5" marker-end="url(#rel)"/>
  <text x="270" y="130" text-anchor="middle" font-size="10.5" font-weight="600" fill="#0f172a">KUPIL {zamowienie_id, data, ilosc}</text>

  <line x1="158" y1="138" x2="382" y2="138" stroke="#475569" stroke-width="1.5" marker-end="url(#rel)"/>
  <text x="270" y="155" text-anchor="middle" font-size="10.5" font-weight="600" fill="#0f172a">OCENIL {opinia_id, ocena, data}</text>

  <line x1="115" y1="161" x2="115" y2="168" stroke="#475569" stroke-width="1.5" marker-end="url(#rel)"/>
  <text x="180" y="176" text-anchor="middle" font-size="10.5" font-weight="600" fill="#581c87">MIESZKA_W</text>

  <path d="M 145 202 C 235 225, 285 182, 147 195" fill="none" stroke="#7e22ce" stroke-width="1.5" marker-end="url(#rel)"/>
  <text x="260" y="216" text-anchor="middle" font-size="10.5" font-weight="600" fill="#581c87">POLACZENIE {km}</text>

  <line x1="480" y1="102" x2="659" y2="72" stroke="#475569" stroke-width="1.5" marker-end="url(#rel)"/>
  <text x="572" y="76" text-anchor="middle" font-size="10.5" font-weight="600" fill="#166534">NALEZY_DO</text>

  <path d="M 455 70 C 495 10, 365 10, 405 70" fill="none" stroke="#ea580c" stroke-width="1.6" marker-end="url(#rel)"/>
  <text x="430" y="19" text-anchor="middle" font-size="10.5" font-weight="700" fill="#c2410c">PASUJE_DO {typ_kompatybilnosci} (do 2 kroków)</text>
</svg>
<div class="diagram-caption">Rys. 3. Model grafowy bazy Neo4j wraz z kierunkami relacji i kluczowymi właściwościami.</div>
</div>
"""


DIAGRAMS = {
    "[DIAGRAM_ARCHITEKTURY]": SVG_ARCHITEKTURA,
    "[DIAGRAM_SQL]": SVG_SQL,
    "[DIAGRAM_NEO4J]": SVG_NEO4J,
}


def _render_inline(text: str) -> str:
    tokens: list[str] = []

    def _stash_code(match: re.Match[str]) -> str:
        idx = len(tokens)
        tokens.append(f"<code>{match.group(1)}</code>")
        return f"\x00CODE{idx}\x00"

    escaped = html.escape(text)
    escaped = re.sub(r"`([^`]+)`", _stash_code, escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)
    for idx, code_html in enumerate(tokens):
        escaped = escaped.replace(f"\x00CODE{idx}\x00", code_html)
    return escaped


def _is_table_sep(line: str) -> bool:
    stripped = line.strip()
    if not stripped.startswith("|"):
        return False
    cells = [c.strip() for c in stripped.strip("|").split("|")]
    return all(bool(c) and set(c) <= {"-", ":"} for c in cells)


def _split_table_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def markdown_to_html(md_text: str) -> str:
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0

    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()

        if not stripped:
            i += 1
            continue

        if stripped in DIAGRAMS:
            out.append(DIAGRAMS[stripped])
            i += 1
            continue

        if stripped == "---":
            out.append("<hr>")
            i += 1
            continue

        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            i += 1
            code_lines: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            lang_attr = f' class="lang-{html.escape(lang)}"' if lang else ""
            out.append(
                f"<pre><code{lang_attr}>{html.escape(chr(10).join(code_lines))}</code></pre>"
            )
            continue

        heading_match = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if heading_match:
            level = len(heading_match.group(1))
            cls = ' class="chapter"' if level == 2 else ""
            out.append(f"<h{level}{cls}>{_render_inline(heading_match.group(2))}</h{level}>")
            i += 1
            continue

        if (
            stripped.startswith("|")
            and i + 1 < len(lines)
            and _is_table_sep(lines[i + 1])
        ):
            headers = _split_table_row(stripped)
            i += 2
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_split_table_row(lines[i]))
                i += 1
            th_html = "".join(f"<th>{_render_inline(h)}</th>" for h in headers)
            tr_html = "".join(
                "<tr>" + "".join(f"<td>{_render_inline(c)}</td>" for c in row) + "</tr>"
                for row in rows
            )
            out.append(f"<table><thead><tr>{th_html}</tr></thead><tbody>{tr_html}</tbody></table>")
            continue

        if stripped.startswith(">"):
            quote_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote_lines.append(lines[i].strip()[1:].strip())
                i += 1
            out.append(f"<blockquote>{_render_inline(' '.join(quote_lines))}</blockquote>")
            continue

        if re.match(r"^[-*]\s+", stripped):
            items: list[str] = []
            while i < len(lines) and re.match(r"^[-*]\s+", lines[i].strip()):
                items.append(re.sub(r"^[-*]\s+", "", lines[i].strip(), count=1))
                i += 1
            li_html = "".join(f"<li>{_render_inline(item)}</li>" for item in items)
            out.append(f"<ul>{li_html}</ul>")
            continue

        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip(), count=1))
                i += 1
            li_html = "".join(f"<li>{_render_inline(item)}</li>" for item in items)
            out.append(f"<ol>{li_html}</ol>")
            continue

        para_lines: list[str] = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if (
                not nxt
                or nxt in DIAGRAMS
                or nxt == "---"
                or nxt.startswith("```")
                or nxt.startswith("#")
                or nxt.startswith(">")
                or nxt.startswith("|")
                or re.match(r"^[-*]\s+", nxt)
                or re.match(r"^\d+\.\s+", nxt)
            ):
                break
            para_lines.append(nxt)
            i += 1
        out.append(f"<p>{_render_inline(' '.join(para_lines))}</p>")

    return "\n".join(out)


def build_html_document(md_text: str) -> str:
    body = markdown_to_html(md_text)
    return f"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="UTF-8">
<title>GearHub — Raport końcowy projektu</title>
<style>
  @page {{
    size: A4;
    margin: 15mm 15mm 17mm 15mm;
    @bottom-left {{
      content: "GearHub — Polyglot Persistence (PostgreSQL · MongoDB · Neo4j)";
      font-family: "Segoe UI", Arial, sans-serif;
      font-size: 8pt;
      color: #64748b;
    }}
    @bottom-right {{
      content: "Strona " counter(page) " z " counter(pages);
      font-family: "Segoe UI", Arial, sans-serif;
      font-size: 8pt;
      color: #64748b;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Segoe UI", "Liberation Sans", Arial, sans-serif;
    font-size: 9.4pt;
    line-height: 1.44;
    color: #0f172a;
    margin: 0;
  }}
  h1 {{
    font-size: 18pt;
    line-height: 1.22;
    color: #0f172a;
    border-bottom: 2.5px solid #1d4ed8;
    padding-bottom: 6px;
    margin: 0 0 10px 0;
  }}
  h2.chapter {{
    font-size: 13pt;
    color: #1e3a8a;
    border-bottom: 1px solid #cbd5e1;
    padding-bottom: 3px;
    margin: 16px 0 8px 0;
    page-break-after: avoid;
    break-after: avoid;
  }}
  h3 {{
    font-size: 10.6pt;
    color: #0f172a;
    margin: 11px 0 5px 0;
    page-break-after: avoid;
    break-after: avoid;
  }}
  h4 {{
    font-size: 9.8pt;
    color: #334155;
    margin: 8px 0 4px 0;
    page-break-after: avoid;
    break-after: avoid;
  }}
  p {{ margin: 0 0 6px 0; text-align: justify; }}
  ul, ol {{ margin: 4px 0 8px 0; padding-left: 18px; }}
  li {{ margin-bottom: 3px; }}
  hr {{ border: none; border-top: 1px solid #e2e8f0; margin: 10px 0; }}
  blockquote {{
    margin: 7px 0;
    padding: 7px 11px;
    background: #eff6ff;
    border-left: 3.5px solid #2563eb;
    color: #1e293b;
    font-size: 9.1pt;
    break-inside: avoid;
  }}
  code {{
    font-family: "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 8.4pt;
    background: #f1f5f9;
    padding: 1px 4px;
    border-radius: 3px;
    color: #0f172a;
  }}
  pre {{
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-left: 3px solid #475569;
    border-radius: 4px;
    padding: 7px 9px;
    margin: 5px 0 8px 0;
    font-family: "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 7.7pt;
    line-height: 1.32;
    white-space: pre-wrap;
    word-break: break-word;
    break-inside: avoid;
  }}
  pre code {{ background: transparent; padding: 0; font-size: inherit; }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 6px 0 9px 0;
    font-size: 8.5pt;
    break-inside: avoid;
  }}
  th, td {{
    border: 1px solid #cbd5e1;
    padding: 4px 6px;
    text-align: left;
    vertical-align: top;
  }}
  th {{
    background: #f1f5f9;
    color: #0f172a;
    font-weight: 700;
  }}
  tr:nth-child(even) td {{ background: #fafafa; }}
  .diagram-box {{
    margin: 8px 0 10px 0;
    text-align: center;
    break-inside: avoid;
  }}
  .diagram-box svg {{
    width: 100%;
    max-width: 720px;
    height: auto;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    background: #ffffff;
    padding: 4px;
  }}
  .diagram-caption {{
    font-size: 8.2pt;
    color: #475569;
    margin-top: 3px;
    font-style: italic;
  }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def _find_browser() -> str:
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    for name in ("google-chrome", "chromium", "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    raise FileNotFoundError("Nie znaleziono przeglądarki Chrome ani Edge do wygenerowania PDF.")


def build_pdf(md_path: Path = DEFAULT_MD, pdf_path: Path = DEFAULT_PDF) -> Path:
    md_text = md_path.read_text(encoding="utf-8")
    html_text = build_html_document(md_text)
    browser = _find_browser()

    with tempfile.TemporaryDirectory() as tmp_dir:
        html_file = Path(tmp_dir) / "raport.html"
        html_file.write_text(html_text, encoding="utf-8")
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path.resolve()}",
            html_file.resolve().as_uri(),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return pdf_path


if __name__ == "__main__":
    output = build_pdf()
    print(f"Wygenerowano: {output}")
