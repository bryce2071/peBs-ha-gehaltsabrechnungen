"""Gehaltsabrechnungen und Lohnsteuerbescheinigungen lesen – aus dem Text, den Paperless gespeichert hat.

Reine Logik ohne Home Assistant (testbar mit ``python -m pytest tests``).

Paperless legt den Text so ab, dass Spalten mit Leerzeichen erhalten bleiben. Jeder Wert wird auf zwei Wegen gesucht:

1. **Zeile:** Bezeichnung und Betrag stehen in derselben Zeile („Gesamt-Brutto ......... 4.321,00“).
2. **Spalten:** Eine Kopfzeile mit Bezeichnungen und ohne Beträge, darunter die Beträge an derselben Stelle
   („Steuer-Brutto   Lohnsteuer   Kirchensteuer“ / „4.321,00   512,25   41,00“). Eine Zeile darunter, die mit „Jahr“
   oder „kumuliert“ beginnt, liefert die Jahreswerte.

Gefunden wird nur, was eindeutig ist; was fehlt, bleibt leer (die Karte zeigt es, korrigieren geht von Hand).
Steuer-ID, Sozialversicherungsnummer, Bankverbindung und Namen werden nie gelesen.
"""

from __future__ import annotations

from datetime import date
import hashlib
import re
from typing import Any

from .const import FELDER, MAX_MELDUNGEN, SV_GRUENDE, TYPEN_ABRECHNUNG, TYPEN_ABRECHNUNG_GENAU, TYPEN_LSTB

# ---------------------------------------------------------------- Zahlen

# 1.234,56 · 1234,56 · -12,34 · 12,34- (Abzüge bei manchen Programmen) – keine Prozente, keine 4 Nachkommastellen
_BETRAG = re.compile(
    r"(?<![\d.,])(?P<vz>-)?(?P<ganz>\d{1,3}(?:\.\d{3})+|\d{1,7}),(?P<ct>\d{2})(?![\d,])(?P<nach>-)?(?!\s?%)"
)
# Lohnsteuerbescheinigung: Euro und Cent oft in zwei Spalten („45.678 90“) am Zeilenende
_EURO_CENT_ENDE = re.compile(r"(?<![\d.,])(?P<ganz>\d{1,3}(?:\.\d{3})+|\d{1,7})[ \t]+(?P<ct>\d{2})\s*$")


# Texterkennung: „9.999.99 EUR“, „9,999,99 EUR“, „999.99 EUR“ → richtig geschrieben (gleiche Länge, Spalten bleiben)
_OCR_TAUSEND = re.compile(r"(?<![\d.,])(\d{1,3})[.,](\d{3})[.,](\d{2})(?=\s*(?:EUR|€))")
_OCR_PUNKT = re.compile(r"(?<![\d.,])(\d{1,3})\.(\d{2})(?=\s*(?:EUR|€))")


def _glaetten(zeile: str) -> str:
    zeile = _OCR_TAUSEND.sub(lambda m: f"{m.group(1)}.{m.group(2)},{m.group(3)}", zeile)
    return _OCR_PUNKT.sub(lambda m: f"{m.group(1)},{m.group(2)}", zeile)


def _wert(m: re.Match[str]) -> float:
    zahl = float(m.group("ganz").replace(".", "") + "." + m.group("ct"))
    return -zahl if (m.groupdict().get("vz") or m.groupdict().get("nach")) else zahl


def betraege(zeile: str) -> list[tuple[int, int, float]]:
    """Alle Beträge einer Zeile als (Anfang, Ende, Wert)."""
    return [(m.start(), m.end(), _wert(m)) for m in _BETRAG.finditer(zeile)]


def zahl_lesen(text: Any) -> float | None:
    """Zahl aus einer Eingabe: „1.234,56“, „1234,56“, „1234.56“, „-12“ – sonst None."""
    if isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        return round(float(text), 2) if text == text and abs(text) < 1e9 else None  # noqa: PLR0124 (NaN)
    s = str(text or "").strip().replace("€", "").replace("EUR", "").replace(" ", "").replace("\u00a0", "")
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        x = float(s)
    except ValueError:
        return None
    return round(x, 2) if abs(x) < 1e9 else None


# ---------------------------------------------------------------- Bezeichnungen

_U = r"(?:ü|ue)"
_A = r"(?:ä|ae)"
_BR = r"b[rn]?[uvi]?[t1l]{1,2}[uw]?[o0aiw]"  # Brutto, auch „Bnito“, „Bntwo“, „Brutia“ (Texterkennung)
# Je Feld: Muster der Bezeichnung (Groß-/Kleinschreibung egal). „^“ = Anfang der Zeile.
_MUSTER_TEXT: dict[str, str] = {
    "brutto": (
        r"gesamt[\s-]*brutto|gesam[ti1l]{0,2}[\s-]*" + _BR + r"|brutto[\s-]*gesamt|gesamt[\s-]*bez" + _U + r"ge|"
        r"brutto[\s-]*verdienst|"
        r"brutto[\s-]*bez" + _U + r"ge|brutto[\s-]*entgelt|summe[\s-]*(?:der[\s-]*)?brutto|gesamtverdienst|"
        r"^\s*brutto(?:lohn|gehalt)?\b(?![\s-]*[a-zäöü])"
    ),
    "steuer_brutto": (
        r"st[eo][uv]er[\s-]*" + _BR + r"|steuerpfl(?:ichtiges|\.)?[\s-]*brutto|\blst\.?[\s-]*brutto|lohnsteuer[\s-]*brutto|"
        r"\bst\.?[\s-]brutto|steuerbrutto"
    ),
    "lohnsteuer": (
        r"\blohnsteuer\b(?![\s-]*(?:brutto|klasse|kl\b|tage|bescheinigung|pausch|frei|abzugs|-?id\b|identi|"
        r"jahres|anmeld|merkmal|faktor))|\blst\b(?!\.?[\s-]*(?:brutto|kl|tage|pausch|-?id\b))|\blohnst\.(?!\s*brutto)"
    ),
    "soli": r"solidarit" + _A + r"tszuschl\w*\.?|soli[\s-]*zuschlag|\bsoli\b|\bsolz\b",
    "kirchensteuer": (
        r"kirchensteuer\b(?![\s-]*(?:merkmal|brutto|pflicht|satz|abzugs))|\bkist\b(?![\s-]*(?:merkmal|satz))|"
        r"\bkirchenst\b\.?"
    ),
    "kv": (
        r"\bkv[\s-]*(?:beitrag|beitr\b\.?|an[\s-]*anteil|anteil)|krankenvers(?:icherung)?(?:s?beitrag)?\b"
        r"(?![\s-]*(?:brutto|nummer|nr\b|pflicht|frei|zuschu))|\bkv\b(?![\s-]*(?:brutto|pflicht|nr\b|nummer|tage|frei|"
        r"zusatz|zuschu|satz|ag\b|-?ag-|arbeitgeber))"
    ),
    "rv": (
        r"\brv[\s-]*(?:beitrag|beitr\b\.?|an[\s-]*anteil|anteil)|rentenvers(?:icherung)?(?:s?beitrag)?\b"
        r"(?![\s-]*(?:brutto|nummer|nr\b|pflicht|frei))|\brv\b(?![\s-]*(?:brutto|pflicht|nr\b|nummer|tage|frei|ag\b|"
        r"-?ag-|arbeitgeber))"
    ),
    "av": (
        r"\bav[\s-]*(?:beitrag|beitr\b\.?|an[\s-]*anteil|anteil)|arbeitslosenvers(?:icherung)?(?:s?beitrag)?\b"
        r"(?![\s-]*(?:brutto|pflicht|frei))|\bav\b(?![\s-]*(?:brutto|pflicht|tage|frei|ag\b|-?ag-|arbeitgeber))|"
        r"\balv\b(?![\s-]*brutto)"
    ),
    "pv": (
        r"\bpv[\s-]*(?:beitrag|beitr\b\.?|an[\s-]*anteil|anteil)|pflegevers(?:icherung)?(?:s?beitrag)?\b"
        r"(?![\s-]*(?:brutto|pflicht|frei|zuschu))|\bpv\b(?![\s-]*(?:brutto|pflicht|tage|frei|zuschu|ag\b|-?ag-|"
        r"arbeitgeber))"
    ),
    "netto": (
        r"(?<!brutto-)(?<!brutto )(?<!brutto/)netto[\s-]*(?:verdienst|bez" + _U + r"ge(?![\s/-]*netto)|entge[il1|]t|lohn|"
        r"gehalt|betrag)|gesamt[\s-]*netto|"
        r"netto[\s-]*gesamt|"
        r"^\s*netto\b(?![\s-]*[a-zäöü])"
    ),
    "auszahlung": (
        r"auszahlung\w{0,3}be\w{0,3}ag|auszahlbetrag|auszahlung\b(?![\s-]*(?:sdatum|stermin|datum|am\b|erfolgt|an\b|"
        r"auf\b))|"
        + _U + r"berweisung(?:sbetrag)?\b(?![\s-]*(?:sdatum|datum|auf\b|an\b|erfolgt))|\bzahlbetrag\b|"
        r"netto[\s-]*auszahlung|auszuzahlen(?:der)?(?:\s+betrag)?"
    ),
}
_MUSTER = {f: re.compile(m, re.IGNORECASE) for f, m in _MUSTER_TEXT.items()}
_NEUTRAL = re.compile(
    r"\b[kprsa]v[\s-]*" + _BR + r"|\bsv[\s-]*rechtl\w*\.?[\s-]*abz\w*|st[eo][uv]er[\s-]*rechtl\w*\.?[\s-]*abz\w*|"
    r"\bvwl[\s-]*gesamt|summe\s+netto\s*be[\s/-]*abz\w*|netto[\s-]*bez\w*\s*/\s*netto[\s-]*abz\w*|"
    r"\bsv[\s-]*abz\w*|gesetzl\w*\.?\s+abz\w*", re.IGNORECASE)
# Zwischen Bezeichnung und Betrag darf nur Füllwerk stehen (höchstens ein Wort bis drei Buchstaben, z. B. „rk“)
_FUELL = re.compile(r"^[\s.:=_€|*()/-]*(?:(?:[A-Za-zÄÖÜäöü]{1,3}|EUR)\.?[\s.:=_€|*()/-]*)?$")
_JAHRESWERTE = re.compile(r"jahreswerte|kumulierte\s+werte|jahressummen", re.IGNORECASE)
_NEUE_ABRECHNUNG = re.compile(r"abrechnung\s+der|brutto[\s-]*netto[\s-]*bez|(?:gehalts|lohn)\w*abrechnung\s",
                              re.IGNORECASE)
# Davor darf nicht stehen (Zuschuss des Arbeitgebers, Arbeitgeberanteil, pauschale Steuer, Jahreswerte in einer Zeile)
# (höchstens zwei Zeichen Abstand – weiter weg ist es eine andere Spalte)
_DAVOR_NICHT = re.compile(r"(?:zuschu(?:ss|ß)|arbeitgeber|\bag[\s-]*anteil|\bag\b|pausch\w*|privat\w*)[\s.-]{0,2}"
                          r"(?:zur|zum|f(?:ü|ue)r|an|der|die)?[\s.-]{0,2}$", re.IGNORECASE)
_JAHR_ZEILE = re.compile(r"^\W*(?:jahr|kumul|jahres|lfd\.?\s*jahr|seit\s+jan)", re.IGNORECASE)
_JAHR_WORT = re.compile(r"\bjahr\b|kumul|jahreswert|jahressum|jahresbetr", re.IGNORECASE)


def _bezeichnungen(zeile: str) -> list[tuple[str, int, int]]:
    """Gefundene Bezeichnungen einer Zeile als (Feld, Anfang, Ende), ohne Überlappungen (die längere gewinnt)."""
    treffer: list[tuple[str, int, int]] = []
    for feld, muster in _MUSTER.items():
        for m in muster.finditer(zeile):
            if m.end() <= m.start():
                continue
            if _DAVOR_NICHT.search(zeile[max(0, m.start() - 28):m.start()]):
                continue
            anfang = m.start() + (len(m.group(0)) - len(m.group(0).lstrip()))
            treffer.append((feld, anfang, m.end()))
    for m in _NEUTRAL.finditer(zeile):
        treffer.append(("", m.start(), m.end()))
    treffer.sort(key=lambda t: (t[1], -(t[2] - t[1])))
    aus: list[tuple[str, int, int]] = []
    ende = -1
    for t in treffer:
        if t[1] >= ende:
            aus.append(t)
            ende = t[2]
    return aus


def _zeilen(text: str) -> list[str]:
    return [_glaetten(z.expandtabs(8).rstrip()) for z in str(text or "").replace("\r", "").split("\n")]


# ---------------------------------------------------------------- Monat

MONATE = {
    "januar": 1, "jänner": 1, "jaenner": 1, "jan": 1, "februar": 2, "feb": 2, "märz": 3, "maerz": 3, "mär": 3,
    "mrz": 3, "april": 4, "apr": 4, "mai": 5, "juni": 6, "jun": 6, "juli": 7, "jul": 7, "august": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9, "oktober": 10, "okt": 10, "november": 11, "nov": 11, "dezember": 12, "dez": 12,
}
_MNAME = (r"(?P<mname>januar|j(?:ä|ae)nner|februar|m(?:ä|ae)rz|april|mai|juni|juli|august|september|oktober|november|"
          r"dezember|jan|feb|m(?:ä|ae)r|mrz|apr|jun|jul|aug|sept|sep|okt|nov|dez)\.?")
_STICH = (r"(?:abrechnungs?monat|abrechnungszeitraum|abrechnungsperiode|lohnzahlungszeitraum|abr\.?[\s-]*monat|"
          r"abrechnung|monat|periode|zeitraum|(?:gehalts|lohn|entgelt|verdienst|bez" + _U + r"ge)(?:ab)?rechnung|"
          r"(?:bez" + _U + r"ge|besoldungs|verdienst)mitteilung|bez" + _U + r"ge)"
          r"(?:\s+(?:f" + _U + r"r|vom|des|im)(?:\s+(?:den\s+)?monat)?)?")
_MON_STICH_NAME = re.compile(_STICH + r"\s*[:.]?\s*" + _MNAME + r"[\s/.-]*(?P<jahr>\d{4})\b", re.IGNORECASE)
_MON_STICH_ZAHL = re.compile(_STICH + r"\s*[:.]?\s*(?P<monat>\d{1,2})\s*[./-]\s*(?P<jahr>\d{4}|\d{2})(?![\d.])",
                             re.IGNORECASE)
_MON_ZEITRAUM = re.compile(
    r"(?:zeitraum|periode|vom)\s*[:.]?\s*(?P<t>\d{1,2})\.(?P<monat>\d{1,2})\.(?P<jahr>\d{4})\s*(?:-|–|bis)\s*"
    r"\d{1,2}\.\d{1,2}\.\d{4}", re.IGNORECASE)
_MON_NAME = re.compile(r"(?<![a-zäöü])" + _MNAME + r"[\s/._-]*(?P<jahr>\d{4})(?!\d)", re.IGNORECASE)
# Dateinamen: Jahr vor dem Monatsnamen („Lohnabrechnung_2025_Mai_…“, „2025 Mai“) – ab 1.3.1
_MON_JAHR_NAME = re.compile(r"(?<!\d)(?P<jahr>(?:19|20)\d{2})[\s/._-]+" + _MNAME + r"(?![a-zäöü])", re.IGNORECASE)
_MON_ISO = re.compile(r"(?<!\d)(?P<jahr>(?:19|20)\d{2})[-_./](?P<monat>0[1-9]|1[0-2])(?!\d)")
_MON_ZAHL = re.compile(r"(?<![\d.])(?P<monat>0?[1-9]|1[0-2])[/.-](?P<jahr>(?:19|20)\d{2})(?![\d.])")
_KORREKTUR = re.compile(r"korrektur|r" + _U + r"ckrechnung|nachberechnung|berichtig|storno", re.IGNORECASE)
_SONDER = re.compile(r"sonderzahlung|einmalzahlung|urlaubsgeld|weihnachtsgeld|jahressonderzahlung|pr" + _A
                     + r"mie|\bbonus\b|tantieme|abfindung|gratifikation", re.IGNORECASE)


def _monat_name(name: str) -> int:
    n = name.lower().rstrip(".").replace("ä", "ae")
    for k, v in MONATE.items():
        if k.replace("ä", "ae") == n:
            return v
    return 0


def _monat(jahr: Any, monat: Any, heute: date | None = None) -> str:
    try:
        j = int(jahr)
        m = int(monat)
    except (TypeError, ValueError):
        return ""
    if j < 100:
        j += 2000
    obergrenze = (heute or date.today()).year + 1
    if not (1990 <= j <= obergrenze and 1 <= m <= 12):
        return ""
    return f"{j:04d}-{m:02d}"


def monat_finden(text: str, titel: str = "", datum: str = "", heute: date | None = None) -> tuple[str, str]:
    """Abrechnungsmonat → („JJJJ-MM“, Quelle): text (mit Stichwort), titel, allgemein (erster Monat mit Jahr oben im
    Text) oder datum (Datum des Dokuments in Paperless – unsicher). Leer, wenn nichts passt."""
    zeilen = _zeilen(text)
    oben = "\n".join(zeilen[:60])
    for muster in (_MON_STICH_NAME, _MON_ZEITRAUM, _MON_STICH_ZAHL):
        for m in muster.finditer(oben):
            g = m.groupdict()
            monat = _monat_name(g["mname"]) if g.get("mname") else g.get("monat")
            wert = _monat(g.get("jahr"), monat, heute)
            if wert:
                return wert, "text"
    t = str(titel or "")
    for muster in (_MON_NAME, _MON_JAHR_NAME, _MON_ISO, _MON_ZAHL):
        # jeden Treffer prüfen: in „…_Mai_4711_…“ ist 4711 kein Jahr, danach kommt „2025_Mai“
        for m in muster.finditer(t):
            g = m.groupdict()
            wert = _monat(g.get("jahr"), _monat_name(g["mname"]) if g.get("mname") else g.get("monat"), heute)
            if wert:
                return wert, "titel"
    for z in zeilen[:30]:
        m = _MON_NAME.search(z)
        if m:
            wert = _monat(m.group("jahr"), _monat_name(m.group("mname")), heute)
            if wert:
                return wert, "allgemein"
    d = str(datum or "")[:10]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        wert = _monat(d[:4], d[5:7], heute)
        if wert:
            return wert, "datum"
    return "", ""


def art_finden(text: str, titel: str = "") -> str:
    """regulaer, korrektur oder sonder – nur aus Titel und Kopf der Abrechnung (Posten wie „Urlaubsgeld“ in einer
    normalen Monatsabrechnung zählen nicht)."""
    kopf = [z for z in _zeilen(text)[:25] if re.search(r"abrechnung|bez" + _U + r"ge|verdienst", z, re.IGNORECASE)]
    probe = " ".join([str(titel or ""), *kopf])
    if _KORREKTUR.search(probe):
        return "korrektur"
    if _SONDER.search(str(titel or "")) or any(_SONDER.search(z) and re.search(r"abrechnung", z, re.IGNORECASE)
                                                and len(betraege(z)) == 0 for z in kopf):
        return "sonder"
    return "regulaer"


# ---------------------------------------------------------------- Gehaltsabrechnung

def _zeile_holen(zeilen: list[str]) -> tuple[dict[str, float], dict[str, float]]:
    """Weg 1: Bezeichnung und Betrag in derselben Zeile – erster Treffer von oben. Dazwischen nur Füllwerk (Punkte,
    Doppelpunkt, ein kurzes Wort wie „rk“), sonst gehört der Betrag zu etwas anderem. Stehen nach der Bezeichnung zwei
    Beträge und gibt es darüber eine Spalte „Jahr“/„kumuliert“, ist der letzte der Jahreswert."""
    werte: dict[str, float] = {}
    jahr: dict[str, float] = {}
    for i, zeile in enumerate(zeilen):
        treffer = _bezeichnungen(zeile)
        if not any(t[0] for t in treffer):
            continue
        bt = betraege(zeile)
        if not bt:
            continue
        for nr, (feld, _anfang, ende) in enumerate(treffer):
            if not feld or feld in werte:
                continue
            naechste = treffer[nr + 1][1] if nr + 1 < len(treffer) else len(zeile) + 1
            danach = [b for b in bt if b[0] >= ende and b[0] < naechste]
            if not danach or not _FUELL.match(zeile[ende:danach[0][0]]):
                continue
            if _JAHR_ZEILE.match(zeile) or _JAHR_WORT.search(zeile[:max(0, treffer[0][1])]):
                jahr.setdefault(feld, danach[-1][2])
                continue
            werte[feld] = danach[0][2]
            if len(danach) >= 2 and any(_JAHR_WORT.search(z) for z in zeilen[max(0, i - 8):i]):
                jahr.setdefault(feld, danach[-1][2])
    return werte, jahr


def _zuordnen(koepfe: list[tuple[str, int, int]], bt: list[tuple[int, int, float]]) -> dict[str, float]:
    """Beträge den Spalten nach ihrer Stelle zuordnen: kleinster Abstand der Mitten, jede Spalte und jeder Betrag nur
    einmal (für Text mit erhaltenen Spalten)."""
    paare = []
    for k_nr, (_f, a, e) in enumerate(koepfe):
        km = (a + e) / 2
        for b_nr, (ba, be, _w) in enumerate(bt):
            bm = (ba + be) / 2
            ueberlapp = ba <= e + 1 and be >= a - 1
            grenze = max(e - a, be - ba) / 2 + 4
            abstand = abs(km - bm)
            if ueberlapp or abstand <= grenze:
                paare.append((abstand, k_nr, b_nr))
    paare.sort()
    aus: dict[str, float] = {}
    k_frei = set(range(len(koepfe)))
    b_frei = set(range(len(bt)))
    for _d, k_nr, b_nr in paare:
        if k_nr in k_frei and b_nr in b_frei:
            k_frei.discard(k_nr)
            b_frei.discard(b_nr)
            if koepfe[k_nr][0]:
                aus.setdefault(koepfe[k_nr][0], bt[b_nr][2])
    return aus


def _spaltig(*zeilen: str) -> bool:
    """Text mit erhaltenen Spalten (mehrere Leerzeichen zwischen den Einträgen)?"""
    return all(re.search(r"\S {2,}\S", z) for z in zeilen)


def _wertzeile(koepfe: list[tuple[str, int, int]], kopf: str, z: str) -> dict[str, float]:
    """Beträge einer Wertezeile den Spalten der Kopfzeile zuordnen: eine Spalte → der erste Betrag; gleich viele
    Beträge wie Spalten → der Reihe nach; sonst nur bei erhaltenen Spalten nach der Stelle."""
    bt = betraege(z)
    if len(koepfe) == 1:
        return {koepfe[0][0]: bt[0][2]} if koepfe[0][0] else {}
    if len(bt) == len(koepfe):
        return {k[0]: b[2] for k, b in zip(koepfe, bt, strict=True) if k[0]}
    if _spaltig(kopf, z):
        return _zuordnen(koepfe, bt)
    return {}


def _spalten_holen(zeilen: list[str]) -> tuple[dict[str, float], dict[str, float]]:
    """Weg 2: Kopfzeile mit Bezeichnungen (ohne Beträge – höchstens einer ganz rechts aus einer Nachbarspalte), die
    Beträge in der nächsten Zeile darunter. Eine folgende Zeile mit „Jahr“/„kumuliert“ und alles im Abschnitt
    „Jahreswerte“ sind Jahreswerte; Zeilen mit „Σ“ zählen nicht."""
    werte: dict[str, float] = {}
    jahr: dict[str, float] = {}
    jahr_bereich = False
    for i, zeile in enumerate(zeilen):
        if _NEUE_ABRECHNUNG.search(zeile):
            jahr_bereich = False  # neue Seite bzw. zweite Textebene derselben Abrechnung
            continue  # die Überschrift selbst ist keine Kopfzeile
        if _JAHRESWERTE.search(zeile):
            jahr_bereich = True
        koepfe = _bezeichnungen(zeile)
        if not any(k[0] for k in koepfe):
            continue
        bt = betraege(zeile)
        if bt and (len(bt) > 1 or bt[0][0] < koepfe[-1][2] or len(koepfe) < 2):
            continue  # keine Kopfzeile (ein Betrag rechts daneben nur bei mehreren Spalten – sonst Weg 1)
        if len({k[0] for k in koepfe}) == 1:
            koepfe = koepfe[:1]  # dieselbe Bezeichnung doppelt (doppelte Textebene) → eine Spalte
        monat_gelesen = False
        for j in range(i + 1, min(i + 5, len(zeilen))):
            z = zeilen[j]
            if not z.strip():
                continue
            if _NEUE_ABRECHNUNG.search(z):
                break  # dort beginnt die nächste Seite bzw. Textebene
            b = betraege(z)
            vor = z[:b[0][0]] if b else z
            if any(k for k in _bezeichnungen(vor)):
                break  # nächste Kopfzeile oder Text mit eigener Bezeichnung
            if not b:
                if monat_gelesen:
                    break
                continue  # z. B. Überschrift „Steuer / Sozialversicherung“ ohne Betrag
            if vor.lstrip().startswith("Σ"):
                continue
            ausdruecklich = bool(_JAHR_ZEILE.match(z) or _JAHR_WORT.search(vor))
            ist_jahr = jahr_bereich or ausdruecklich
            if monat_gelesen and not ist_jahr:
                break
            for feld, wert in _wertzeile(koepfe, zeile, z).items():
                # Netto und Auszahlung stehen auch unter „Jahreswerte“ für den Monat (nur „Jahr“-Zeilen sind Jahreswerte)
                ziel = jahr if ist_jahr and (ausdruecklich or feld not in ("netto", "auszahlung")) else werte
                ziel.setdefault(feld, wert)
            if ist_jahr:
                break
            monat_gelesen = True
    return werte, jahr


_PNR = re.compile(r"pers(?:onal)?\.?[\s-]*(?:nr|nummer)\.?\s*[:.]?\s*(\d{2,10})\b|personalnummer\s*[:.]?\s*(\d{2,10})\b",
                  re.IGNORECASE)


# Zeilen, in denen ein Vorname nicht den Empfänger meint (Personalabteilung, Geschäftsführung …)
_FREMDER_NAME = re.compile(r"ansprechpartner|sachbearbeit|bearbeiter|gesch[äa]e?ftsf[üu]e?hr|vorstand|aufsichtsrat|kontakt|"
                           r"r[üu]e?ckfragen|abteilung|telefon|\btel\b|e-?mail|@|unterschrift|gez\.", re.IGNORECASE)


def personen_im_text(text: str, titel: str, namen: list[str]) -> list[str]:
    """Ab 1.24.0: Wer aus dem Haushalt steht auf dem Dokument? Gesucht wird der Vorname der Personen aus Home
    Assistant als ganzes Wort (nicht in „Peter-Muster-Straße“), ohne Zeilen mit Ansprechpartnern; der Titel in
    Paperless zählt mit."""
    zeilen = [z for z in [str(titel or "").replace("_", " "), *str(text or "").splitlines()]
              if z.strip() and not _FREMDER_NAME.search(z)]
    aus = []
    for name in namen:
        vorname = (name.split() or [""])[0]
        if len(vorname) < 3:
            continue
        muster = re.compile(rf"(?<![\w-]){re.escape(vorname)}(?![\w-])", re.IGNORECASE)
        if any(muster.search(z) for z in zeilen):
            aus.append(name)
    return aus


def personalnummer(text: str) -> tuple[str, str]:
    """Personalnummer – nur als Kennzeichen (Prüfsumme) und die letzten zwei Ziffern, nie die Nummer selbst."""
    m = _PNR.search("\n".join(_zeilen(text)[:60]))
    if not m:
        return "", ""
    nummer = (m.group(1) or m.group(2) or "").lstrip("0") or "0"
    return hashlib.sha256(f"pebs-pnr:{nummer}".encode()).hexdigest()[:8], nummer[-2:]


def _auszahlung_kandidaten(zeilen: list[str]) -> list[float]:
    """Alle Beträge rund um „Auszahlungsbetrag“ (dieselbe Zeile danach und die drei Zeilen darunter) – beim Abgleich
    mit dem Konto zählt der, der genau zu einer Gutschrift passt."""
    aus: list[float] = []
    for i, zeile in enumerate(zeilen):
        treffer = [t for t in _bezeichnungen(zeile) if t[0] == "auszahlung"]
        if not treffer:
            continue
        kandidaten = [b[2] for b in betraege(zeile) if b[0] >= treffer[0][2]]
        for z in zeilen[i + 1:i + 4]:
            if _NEUE_ABRECHNUNG.search(z):
                break
            kandidaten += [b[2] for b in betraege(z)]
        for k in kandidaten:
            if k > 0 and k not in aus:
                aus.append(k)
    return aus[:12]


def abrechnung_lesen(text: str, titel: str = "", datum: str = "", heute: date | None = None) -> dict[str, Any]:
    """Werte einer Gehaltsabrechnung: werte (Monat), jahr (Jahreswerte, soweit gedruckt), quelle je Feld (zeile oder
    spalte), monat mit monat_quelle, art (regulaer, korrektur, sonder) und leer (kein Text – z. B. Scan ohne
    Texterkennung)."""
    zeilen = _zeilen(text)
    leer = not any(z.strip() for z in zeilen)
    z_werte, z_jahr = _zeile_holen(zeilen)
    s_werte, s_jahr = _spalten_holen(zeilen)
    werte: dict[str, float] = {}
    quelle: dict[str, str] = {}
    for feld in FELDER:
        if feld in z_werte:
            werte[feld], quelle[feld] = z_werte[feld], "zeile"
        elif feld in s_werte:
            werte[feld], quelle[feld] = s_werte[feld], "spalte"
    jahr = {f: v for f, v in {**s_jahr, **z_jahr}.items() if f in FELDER}
    # Abzüge ohne Vorzeichen (manche Programme drucken sie mit Minus)
    for feld in ("lohnsteuer", "soli", "kirchensteuer", "kv", "rv", "av", "pv"):
        if feld in werte:
            werte[feld] = abs(werte[feld])
        if feld in jahr:
            jahr[feld] = abs(jahr[feld])
    _plausibel(werte, quelle)
    monat, monat_quelle = monat_finden(text, titel, datum, heute)
    pnr, pnr_ende = personalnummer(text)
    return {"werte": werte, "jahr": jahr, "quelle": quelle, "monat": monat, "monat_quelle": monat_quelle,
            "art": art_finden(text, titel), "leer": leer, "kandidaten": _auszahlung_kandidaten(zeilen),
            "pnr": pnr, "pnr_ende": pnr_ende}


def _plausibel(werte: dict[str, float], quelle: dict[str, str]) -> None:
    """Offensichtlich Falsches verwerfen: Abzüge größer als das Brutto, Netto größer als das Brutto."""
    brutto = werte.get("brutto") or werte.get("steuer_brutto")
    if not brutto or brutto <= 0:
        return
    for feld in ("lohnsteuer", "soli", "kirchensteuer", "kv", "rv", "av", "pv"):
        if feld in werte and werte[feld] > brutto:
            werte.pop(feld)
            quelle.pop(feld, None)
    for feld in ("netto", "auszahlung"):
        if feld in werte and werte[feld] > brutto * 1.5:
            werte.pop(feld)
            quelle.pop(feld, None)
    # Auszahlung weit weg vom Netto: wohl aus der Nachbarspalte gelesen – lieber keine (der Kontoabgleich holt sie)
    netto = werte.get("netto")
    if netto and "auszahlung" in werte and not 0.3 * netto <= werte["auszahlung"] <= 1.25 * netto:
        werte.pop("auszahlung")
        quelle.pop("auszahlung", None)


# ---------------------------------------------------------------- Lohnsteuerbescheinigung

_LSTB_MUSTER = {
    "brutto": re.compile(r"bruttoarbeitslohn", re.IGNORECASE),
    "lohnsteuer": re.compile(r"einbehaltene\s+lohnsteuer\s+von\s+3\b", re.IGNORECASE),
    "soli": re.compile(r"einbehaltener\s+solidarit\w*\s+von\s+3\b", re.IGNORECASE),
    "kirchensteuer": re.compile(r"einbehaltene\s+kirchensteuer\s+des\s+arbeitnehmers\s+von\s+3\b", re.IGNORECASE),
    "kirchensteuer_ehegatte": re.compile(r"einbehaltene\s+kirchensteuer\s+des\s+ehegatten", re.IGNORECASE),
    "rv": re.compile(r"arbeitnehmer[\s-]*(?:anteil)?[\s-]*(?:a\)\s*)?zur\s+gesetzlichen\s+rentenvers|"
                     r"^\s*23\.?\s.*rentenvers", re.IGNORECASE),
    "kv": re.compile(r"arbeitnehmerbeitr" + _A + r"ge\s+zur\s+gesetzlichen\s+krankenvers", re.IGNORECASE),
    "pv": re.compile(r"arbeitnehmerbeitr" + _A + r"ge\s+zur\s+sozialen\s+pflegevers", re.IGNORECASE),
    "av": re.compile(r"arbeitnehmerbeitr" + _A + r"ge\s+zur\s+arbeitslosenvers", re.IGNORECASE),
}
_LSTB_ZEITRAUM = re.compile(r"(?:bescheinigungszeitraum|zeitraum|vom)\D{0,40}?(?P<t1>\d{1,2})\.(?P<m1>\d{1,2})\.?"
                            r"(?P<j1>\d{4})?\s*(?:-|–|bis)\s*(?P<t2>\d{1,2})\.(?P<m2>\d{1,2})\.(?P<j2>\d{4})",
                            re.IGNORECASE)
_LSTB_JAHR = re.compile(r"lohnsteuerbescheinigung\D{0,20}?(?P<jahr>(?:19|20)\d{2})\b|"
                        r"\bf" + _U + r"r\s+(?:das\s+(?:kalender)?jahr\s+)?(?P<jahr2>(?:19|20)\d{2})\b", re.IGNORECASE)
_NEUE_NUMMER = re.compile(r"^\s*\d{1,2}[a-c]?\.\s")


def _lstb_betrag(zeile: str) -> float | None:
    b = betraege(zeile)
    if b:
        return abs(b[-1][2])
    m = _EURO_CENT_ENDE.search(zeile)
    if m:
        return float(m.group("ganz").replace(".", "") + "." + m.group("ct"))
    return None


def lstb_lesen(text: str, titel: str = "", datum: str = "", heute: date | None = None) -> dict[str, Any]:
    """Werte einer Lohnsteuerbescheinigung (Zeilen 3–7, 23a, 25–27 des amtlichen Musters) und das Jahr."""
    zeilen = _zeilen(text)
    werte: dict[str, float] = {}
    for feld, muster in _LSTB_MUSTER.items():
        for i, zeile in enumerate(zeilen):
            m = muster.search(zeile)
            if not m:
                # über zwei Zeilen umbrochen
                if i + 1 < len(zeilen) and muster.search(zeile + " " + zeilen[i + 1].strip()) \
                        and not muster.search(zeilen[i + 1]):
                    wert = _lstb_betrag(zeilen[i + 1]) or _lstb_betrag(zeile)
                    if wert is not None:
                        werte.setdefault(feld, wert)
                        break
                continue
            wert = _lstb_betrag(zeile[m.end():])
            if wert is None and i + 1 < len(zeilen) and not _NEUE_NUMMER.match(zeilen[i + 1]):
                wert = _lstb_betrag(zeilen[i + 1])
            if wert is not None:
                werte.setdefault(feld, wert)
                break
    if "kirchensteuer_ehegatte" in werte:
        werte["kirchensteuer"] = round(werte.get("kirchensteuer", 0.0) + werte.pop("kirchensteuer_ehegatte"), 2)
    jahr, quelle, von, bis = _lstb_jahr(zeilen, titel, datum, heute)
    return {"werte": werte, "jahr": jahr, "jahr_quelle": quelle, "von": von, "bis": bis,
            "leer": not any(z.strip() for z in zeilen)}


def _lstb_jahr(zeilen: list[str], titel: str, datum: str, heute: date | None) -> tuple[int | None, str, str, str]:
    grenze = (heute or date.today()).year
    text = "\n".join(zeilen[:80])
    m = _LSTB_ZEITRAUM.search(text)
    if m:
        j = int(m.group("j2"))
        if 1990 <= j <= grenze:
            von = f"{int(m.group('m1')):02d}-{int(m.group('t1')):02d}"
            bis = f"{int(m.group('m2')):02d}-{int(m.group('t2')):02d}"
            return j, "text", von, bis
    for quelle_text, name in ((titel or "", "titel"), (text, "text")):
        for m2 in _LSTB_JAHR.finditer(quelle_text):
            j = int(m2.group("jahr") or m2.group("jahr2"))
            if 1990 <= j <= grenze:
                return j, name, "", ""
        if name == "titel":
            m3 = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", quelle_text)
            if m3 and 1990 <= int(m3.group(1)) <= grenze:
                return int(m3.group(1)), "titel", "", ""
    d = str(datum or "")[:4]
    if d.isdigit() and 1990 < int(d) <= grenze + 1:
        return int(d) - 1, "datum", "", ""  # meist im Februar des Folgejahres ausgestellt
    return None, "", "", ""


# ---------------------------------------------------------------- Meldebescheinigung zur Sozialversicherung (1.12.0)

_SV_KOPF = re.compile(r"meldebescheinigung\s+zur\s+so[zs]\w*versicherung", re.IGNORECASE)
_SV_STORNO = re.compile(r"\w+rung:?\s+einer\s+bereits", re.IGNORECASE)  # leerer Formularteil für Stornierungen
_SV_GRUND = re.compile(r"(?<!\d)(?P<code>\d{2})\s*=\s*(?P<text>[^\n]*meldung)", re.IGNORECASE)
_SV_GRUND_NR = re.compile(r"grund\s+der\s+abgabe\D{0,40}?(?<!\d)(?P<code>\d{2})(?![\d.])", re.IGNORECASE)
_SV_TAG = r"\d{1,2}\.\s?\d{1,2}\.\s?\d{4}(?!\d)"
_SV_ZEITRAUM = re.compile(r"zeitraum\s+(?:von|ab)\s+(?P<von>" + _SV_TAG + r")(?:\s+bis\s+(?P<bis>" + _SV_TAG + r"))?",
                          re.IGNORECASE)
_SV_BEREICH = re.compile(r"personengruppe(.*?)beitragsgruppen", re.IGNORECASE | re.DOTALL)
_SV_ENTGELT = re.compile(r"(?:meldeentgelt[ \t]*:?|rentenberechnung)[ \t:|\[_]*"
                         r"(?P<ganz>\d{1,3}(?:\.\d{3})+|\d{1,7})(?:,\d{2})?(?![\d.])", re.IGNORECASE)
_SV_KASSE = re.compile(r"einzugsstelle[ \t]*:[ \t]*(?:\d{6,9}[ \t]*=[ \t]*)?(?P<name>[A-Za-zÄÖÜäöü][^\n,|]{1,60})",
                       re.IGNORECASE)
# „Datum:“ mit großem D – nicht Geburtsdatum oder Druckdatum
_SV_GESENDET = re.compile(r"(?:Sendedatum|(?<![A-Za-zäöü])Datum)[ \t]*:[ \t]*(?P<tag>" + _SV_TAG + ")")
_SV_FIRMA = re.compile(r"^[ \t]*arbeitgeber[ \t]*:[ \t]*\d{6,9}[ \t]*=[ \t]*(?P<name>[^\n]{2,90})", re.IGNORECASE | re.MULTILINE)
_SV_RECHTSFORM = re.compile(r"\b(?:GmbH|mbH|KGaA|KG|OHG|AG|SE|UG|eG|e\.\s?V\.?|e\.\s?K\.?)(?![\w.-])")


def _tag(roh: Any, heute: date) -> str:
    """„01.02.2025“ → „2025-02-01“; Unmögliches und (Lesefehler) Zukünftiges → leer."""
    teile = re.findall(r"\d+", str(roh or ""))
    try:
        t = date(int(teile[2]), int(teile[1]), int(teile[0]))
    except (IndexError, ValueError):
        return ""
    return t.isoformat() if 1950 <= t.year and t <= heute else ""


def _sv_firma(teil: str) -> str:
    m = _SV_FIRMA.search(teil)
    if m:
        return re.sub(r",?\s*Firma\s*$", "", m.group("name")).strip(" ,")[:80]
    for z in teil.split("\n")[1:25]:
        z = re.split(r"\d{2}\s*=", z)[0].strip(" ,|_?")
        if _SV_RECHTSFORM.search(z):
            return z[:80]
    return ""


def _sv_zeitraum(kopf: str, grund: str, heute: date) -> tuple[str, str]:
    m = _SV_ZEITRAUM.search(kopf)
    if m:
        return _tag(m.group("von"), heute), _tag(m.group("bis"), heute)
    b = _SV_BEREICH.search(kopf)
    tage = sorted({t for x in re.findall(r"(?<!\d)" + _SV_TAG, b.group(1)) if (t := _tag(x, heute))}) if b else []
    if not tage:
        return "", ""
    if len(tage) == 1:  # nur ein Tag lesbar: bei einer Anmeldung der Beginn, sonst das Ende
        return (tage[0], "") if grund[:1] == "1" else ("", tage[0])
    return tage[0], tage[-1]


def sv_lesen(text: str, heute: date | None = None) -> dict[str, Any]:
    """Meldebescheinigung zur Sozialversicherung (§ 28a SGB IV / § 25 DEÜV): je Meldung Grund der Abgabe, Zeitraum,
    gemeldetes Entgelt (volle Euro), Einzugsstelle, Datum und Arbeitgeber. Ein Dokument kann mehrere Meldungen
    enthalten (z. B. Abmeldung und Jahresmeldung). Versicherungsnummer, Geburtsdatum und Name werden nicht gelesen."""
    heute = heute or date.today()
    ganz = "\n".join(_zeilen(text))
    stellen = [m.start() for m in _SV_KOPF.finditer(ganz)] or [0]
    meldungen: list[dict[str, Any]] = []
    for a, e in zip(stellen, [*stellen[1:], len(ganz)], strict=True):
        teil = ganz[a:e]
        storno = _SV_STORNO.search(teil)
        kopf = teil[:storno.start()] if storno else teil
        g = _SV_GRUND.search(kopf) or _SV_GRUND_NR.search(kopf)
        grund = g.group("code") if g and g.group("code") in SV_GRUENDE else ""
        if not grund and g and "jahresmeldung" in (g.groupdict().get("text") or "").lower():
            grund = "50"  # Schlüssel falsch gelesen, das Wort daneben ist eindeutig
        von, bis = _sv_zeitraum(kopf, grund, heute)
        m = _SV_ENTGELT.search(kopf)
        entgelt = float(m.group("ganz").replace(".", "")) if m else None
        if not (grund or von or bis or entgelt is not None):
            continue  # Folgeseite oder nichts lesbar
        kasse, gesendet = _SV_KASSE.search(teil), _SV_GESENDET.search(kopf)
        meldungen.append({"grund": grund, "von": von, "bis": bis, "entgelt": entgelt,
                          "kasse": kasse.group("name").strip() if kasse else "",
                          "gesendet": _tag(gesendet.group("tag"), heute) if gesendet else "", "firma": _sv_firma(teil)})
    return {"meldungen": meldungen[:MAX_MELDUNGEN], "leer": not ganz.strip()}


# ---------------------------------------------------------------- Art des Dokuments

# „Meldebescheinigung“ allein kann auch vom Einwohnermeldeamt sein – es braucht die Sozialversicherung dazu
_SV_WORT = r"(?:sozialvers\w*|\bsv\b)"
_SV_MELD = r"(?:meldebescheinigung|jahresmeldung|sv-meldung)"
_SV_ART = re.compile(_SV_WORT + r".*" + _SV_MELD + "|" + _SV_MELD + r".*" + _SV_WORT
                     + r"|meldung\s+zur\s+sozialvers|sozialversicherungsmeldung")

def norm(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def typ_art(name: Any, weitere: list[str] | None = None, weitere_lstb: list[str] | None = None) -> str:
    """„lstb“, „sv“ (Meldebescheinigung, ab 1.12.0), „abrechnung“ oder „“ nach dem Namen des Dokumenttyps in Paperless."""
    n = norm(name)
    if not n:
        return ""
    if any(norm(x) == n for x in weitere_lstb or []) or any(w in n for w in TYPEN_LSTB):
        return "lstb"
    if _SV_ART.search(n):
        return "sv"
    if any(norm(x) == n for x in weitere or []) or any(w in n for w in TYPEN_ABRECHNUNG) \
            or n in TYPEN_ABRECHNUNG_GENAU:
        return "abrechnung"
    return ""


def titel_art(titel: Any) -> str:
    t = norm(titel)
    if any(w in t for w in TYPEN_LSTB):
        return "lstb"
    if _SV_ART.search(t):
        return "sv"
    if any(w in t for w in TYPEN_ABRECHNUNG):
        return "abrechnung"
    return ""


# ---------------------------------------------------------------- Diagnose

_SCHLUESSEL = re.compile(
    r"brutto|netto|steuer|soli|kist|kirchen|\bkv\b|\brv\b|\bav\b|\bpv\b|kranken|renten|arbeitslos|pflege|beitr|"
    r"auszahl|" + _U + r"berweis|zahlbetrag|abz" + _U + r"ge|gesamt|jahr|kumul|monat|abrechnung|zeitraum|periode",
    re.IGNORECASE)
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,8}", re.IGNORECASE)


_ERLAUBT = {
    "lfd", "laufend", "laufender", "gesetzliche", "gesetzl", "summe", "betrag", "beträge", "anteil", "an", "ag",
    "eur", "euro", "verdienst", "entgelt", "lohn", "gehalt", "zuschlag", "steuerfrei", "pflichtig", "sv", "st", "lst",
    "kv", "rv", "av", "pv", "alv", "vwl", "bav", "umlage", "zusatzbeitrag", "sachbezug", "abzug", "abzüge", "bezüge",
    "einbehalten", "kirchensteuer", "zur", "zum", "der", "die", "und", "für", "von", "bis", "ev", "rk", "rv-an",
    "kv-an", "pv-an", "av-an", "bezeichnung", "menge", "faktor", "prozent", "std", "stunden", "tage", "lohnart",
    # Monate, Korrektur und Sonderzahlung, Wörter der Lohnsteuerbescheinigung, übliche Kopfwörter
    "januar", "februar", "märz", "maerz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november",
    "dezember", "jan", "feb", "mär", "apr", "jun", "jul", "aug", "sep", "okt", "nov", "dez", "korrektur",
    "rückrechnung", "rueckrechnung", "nachberechnung", "berichtigung", "storno", "sonderzahlung", "einmalzahlung",
    "urlaubsgeld", "weihnachtsgeld", "einbehaltene", "einbehaltener", "bescheinigungszeitraum", "arbeitnehmer",
    "arbeitnehmer-", "arbeitgeber", "arbeitgeber-", "zuschuss", "anteil/-zuschuss", "steuerfreie",
    "sachbezüge", "versorgungsbezüge", "zeile", "anzahl", "ct", "a)", "b)", "c)", "vom", "gesetzlichen", "sozialen",
    "privaten", "ohne", "einschl", "des", "ehegatten", "lebenspartners", "ehegatten/lebenspartners", "nur", "bei",
    "konfessionsverschiedener", "ehe", "ausdruck", "elektronischen", "steuerklasse", "stkl", "kinderfreibetrag",
    "kinderfreibeträge", "konfession", "kk", "beitragssatz", "satz", "auszahlung", "netto-bezüge",
    "brutto-bezüge", "gesamt", "persönliche", "be-/abzüge", "netto", "brutto",
}


def maskiert(text: str, max_zeilen: int = 80) -> list[str]:
    """Aufbau einer Abrechnung ohne Inhalt – für die Diagnose: nur Zeilen mit Stichwörtern; Ziffern werden 9, andere
    Wörter als die bekannten Bezeichnungen werden x (Namen, Adressen, Firmen), IBAN fällt weg. So lassen sich
    Bezeichnungen und Spalten prüfen, ohne Beträge oder Namen zu sehen."""
    aus = []
    for z in _zeilen(text):
        if not (_SCHLUESSEL.search(z) or betraege(z)):
            continue
        z = _IBAN.sub("[IBAN]", z)
        teile = []
        for wort in re.split(r"(\s+)", z):
            if not wort or wort.isspace():
                teile.append(wort)
            elif re.search(r"[A-Za-zÄÖÜäöüß]", wort) and not (
                    _SCHLUESSEL.search(wort) or wort.lower().strip(".:-/()*,") in _ERLAUBT):
                teile.append(re.sub(r"[A-Za-zÄÖÜäöüß]", "x", re.sub(r"\d", "9", wort)))
            else:
                teile.append(re.sub(r"\d", "9", wort))
        aus.append("".join(teile)[:200])
        if len(aus) >= max_zeilen:
            break
    return aus
