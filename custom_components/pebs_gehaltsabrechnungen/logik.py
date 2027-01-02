"""Auswerten ohne Home Assistant: Arbeitgeber, Monate, Vollständigkeit, Jahressummen, Abgleich mit Konto und
Lohnsteuerbescheinigung, Entscheidungen für den peBs Assistenten.

Eingang sind die gelesenen Dokumente (Paperless-Angaben plus Ergebnis aus ``lesen``), der Speicher (Einstellungen,
Arbeitgeber, Korrekturen) und – wenn da – Gutschriften aus peBs Kontoauszüge je Arbeitgeber.

Regeln (auch im README und in der Erklärung der Karte):
- Je Arbeitgeber und Monat zählt die Monatsabrechnung. Eine Korrektur ersetzt den Monat (die neueste gilt), eine
  Sonderzahlung zählt dazu. Zwei gleiche Abrechnungen zählen einmal; zwei verschiedene ohne Kennzeichnung kommen zur
  Entscheidung in den Assistenten (bis dahin zählt die neuere).
- Erwartet wird jeder Monat vom Beginn (Einstellung, sonst die erste Abrechnung oder die erste Gehaltsgutschrift) bis
  zum Ende (Einstellung) bzw. bis heute. Ein Monat fehlt erst NACHFRIST_TAGE nach seinem Ende. Kommt seit
  ENDE_NACH_MONATEN fälligen Monaten weder Abrechnung noch Gutschrift, gilt der Arbeitgeber als vermutlich beendet
  (Rückfrage im Assistenten statt vieler fehlender Monate).
- Deaktivieren (ab 1.9.0) setzt das Ende; „Wieder aktivieren“ nimmt es zurück und legt die Zeit dazwischen als Pause
  ab. In Pausen wird nichts erwartet (Status „pause“), sie zählen auch beim vermuteten Ende nicht mit.
- Konto: Gutschrift mit genau dem Auszahlungsbetrag (sonst Netto) im Zeitfenster des Monats → passt; der übliche
  Abstand zwischen Monat und Gutschrift wird aus den passenden gelernt.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
import re
import statistics
from typing import Any

from .const import (
    ARTEN,
    ENDE_NACH_MONATEN,
    KARTE_TYP,
    FELD_NAMEN,
    FELDER,
    LSTB_AB_TAG,
    LSTB_FELDER,
    LSTB_NAMEN,
    MAX_ARBEITGEBER,
    MAX_KORREKTUREN,
    MAX_MELDUNGEN,
    MAX_PAUSEN,
    MAX_TEXT,
    MAX_TYPEN,
    NACHFRIST_TAGE,
    STEUER_FELDER,
    SV_FELDER,
    SV_GRUENDE,
    TOLERANZ_EUR,
)

_MONAT = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MONATE_L = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November",
            "Dezember")
OHNE = "ohne"  # Schlüssel für Abrechnungen ohne Korrespondent in Paperless
# Korrespondenten, die keinen Arbeitgeber benennen – dann entscheidet die passende Gutschrift im Konto
ALLGEMEIN = {"arbeitgeber", "lohnabrechnung", "gehaltsabrechnung", "lohn", "gehalt", "personalabteilung", "lohnbuero",
             "lohnbuero-extern", "abrechnung", "firma", "unbekannt", "entgeltabrechnung", "personal", "hr", OHNE}
RECHTSFORMEN = {"gmbh", "mbh", "ag", "kg", "ohg", "se", "co", "kgaa", "ug", "ev", "e", "v", "gbr", "eg", "partg",
                "holding", "gruppe", "group", "deutschland", "germany", "und", "the", "der", "die", "das", "haftungs",
                "beschränkt", "beschraenkt", "gesellschaft", "&", "ltd", "inc", "gmbh&co"}


# ---------------------------------------------------------------- kleine Hilfen

def r2(x: float) -> float:
    return round(float(x) + 0.0, 2)


def txt(wert: Any, laenge: int = MAX_TEXT) -> str:
    return re.sub(r"\s+", " ", str(wert or "")).strip()[:laenge]


def monat_ok(m: Any) -> str:
    s = str(m or "").strip()[:7]
    return s if _MONAT.match(s) else ""


def monat_plus(m: str, n: int) -> str:
    j, mo = int(m[:4]), int(m[5:7]) - 1 + n
    return f"{j + mo // 12:04d}-{mo % 12 + 1:02d}"


def monate_zwischen(von: str, bis: str, grenze: int = 600) -> list[str]:
    aus: list[str] = []
    m = von
    while m and bis and m <= bis and len(aus) < grenze:
        aus.append(m)
        m = monat_plus(m, 1)
    return aus


def monatsende(m: str) -> date:
    j, mo = int(m[:4]), int(m[5:7])
    return date(j, mo, calendar.monthrange(j, mo)[1])


def faellig(m: str, heute: date) -> bool:
    """Darf die Abrechnung dieses Monats schon da sein?"""
    return heute >= monatsende(m) + timedelta(days=NACHFRIST_TAGE)


def monat_name(m: str) -> str:
    return f"{MONATE_L[int(m[5:7]) - 1]} {m[:4]}" if monat_ok(m) else m


def _datum(s: Any) -> date | None:
    try:
        return date.fromisoformat(str(s or "")[:10])
    except ValueError:
        return None


def _euro(x: float | None) -> str:
    if x is None:
        return "–"
    s = f"{abs(x):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{'−' if x < 0 else ''}{s} €"


def ag_schluessel(name: Any) -> str:
    """Kennung eines Arbeitgebers aus dem Namen (Schreibweise und Rechtsform egal)."""
    n = str(name or "").lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    woerter = [w for w in re.split(r"[^a-z0-9]+", n) if w and w not in RECHTSFORMEN]
    return "-".join(woerter)[:60] or OHNE


def suchwort_vorschlag(name: Any) -> str:
    """Wort, mit dem die Gutschriften im Konto gesucht werden: das längste Wort des Namens ohne Rechtsform."""
    woerter = [w for w in re.split(r"[^A-Za-zÄÖÜäöüß0-9]+", str(name or ""))
               if len(w) >= 3 and w.lower() not in RECHTSFORMEN]
    return max(woerter, key=len) if woerter else ""


# ---------------------------------------------------------------- Speicher

def speicher_sauber(roh: Any) -> dict[str, Any]:
    """Gespeichertes prüfen und ergänzen – Unbekanntes fällt weg."""
    sp = roh if isinstance(roh, dict) else {}
    e = sp.get("einstellungen") if isinstance(sp.get("einstellungen"), dict) else {}
    aus: dict[str, Any] = {
        "einstellungen": {
            "nur_admins": bool(e.get("nur_admins", True)),
            "konto": bool(e.get("konto", True)),
            "typen": _liste(e.get("typen")),
            "typen_lstb": _liste(e.get("typen_lstb")),
            "pruefen_ab": str(e.get("pruefen_ab") or "")[:4] if str(e.get("pruefen_ab") or "")[:4].isdigit() else "",
            "claude_lesen": bool(e.get("claude_lesen", True)),
        },
        "arbeitgeber": {},
        "korrekturen": {},
        "gelesen": {},
        "lesen": {},
    }
    for key, a in list((sp.get("arbeitgeber") or {}).items())[:MAX_ARBEITGEBER * 3]:
        if isinstance(a, dict) and isinstance(key, str) and key:
            aus["arbeitgeber"][key[:60]] = _ag_sauber(a)
    for pid, k in list((sp.get("korrekturen") or {}).items())[:MAX_KORREKTUREN]:
        if isinstance(k, dict) and str(pid).isdigit():
            kk = _korrektur_sauber(k)
            if kk:
                aus["korrekturen"][str(pid)] = kk
    for pid, g in (sp.get("gelesen") or {}).items():
        if isinstance(g, dict) and str(pid).isdigit():
            aus["gelesen"][str(pid)] = g
    for pid, l in list((sp.get("lesen") or {}).items())[:MAX_KORREKTUREN]:
        if isinstance(l, dict) and str(pid).isdigit():
            ll = _lesen_sauber(l)
            if ll:
                aus["lesen"][str(pid)] = ll
    return aus


def _liste(wert: Any) -> list[str]:
    if isinstance(wert, str):
        wert = wert.split(",")
    if not isinstance(wert, list):
        return []
    aus: list[str] = []
    for x in wert:
        t = txt(x, 60)
        if t and t.lower() not in [a.lower() for a in aus]:
            aus.append(t)
    return aus[:MAX_TYPEN]


def _ag_sauber(a: dict[str, Any]) -> dict[str, Any]:
    zahlung = a.get("zahlung") if a.get("zahlung") in ("ende", "voraus") else "ende"
    return {
        "name": txt(a.get("name"), 80), "person": txt(a.get("person"), 40), "beginn": monat_ok(a.get("beginn")),
        "ende": monat_ok(a.get("ende")), "aus": bool(a.get("aus")), "suchwort": txt(a.get("suchwort"), 40),
        "zahlung": zahlung, "gleich": txt(a.get("gleich"), 60), "weiter": bool(a.get("weiter")),
        "person_egal": bool(a.get("person_egal")),  # ab 1.22.0: „Wessen Abrechnungen?“ nicht mehr fragen
        "ohne": sorted({m for m in (monat_ok(x) for x in a.get("ohne") or []) if m})[-300:],
        "ohne_lstb": sorted({int(j) for j in a.get("ohne_lstb") or [] if str(j).isdigit()})[-50:],
        "konto_ok": sorted({m for m in (monat_ok(x) for x in a.get("konto_ok") or []) if m})[-300:],
        "lstb_ok": sorted({int(j) for j in a.get("lstb_ok") or [] if str(j).isdigit()})[-50:],
        "monate_ok": sorted({m for m in (monat_ok(x) for x in a.get("monate_ok") or []) if m})[-300:],
        "pausen": _pausen_sauber(a.get("pausen")),
    }


def _pausen_sauber(roh: Any) -> list[dict[str, str]]:
    """Pausen eines Arbeitgebers (ab 1.9.0): Monate von–bis (beide einschließlich), in denen nichts erwartet wird –
    entstehen beim „Wieder aktivieren“ aus der Zeit zwischen Ende und neuem Beginn oder von Hand im Zahnrad.
    Sortiert; Überlappende und Aneinandergrenzende werden eine Pause."""
    pausen = sorted(({"von": monat_ok(p.get("von")), "bis": monat_ok(p.get("bis"))}
                     for p in (roh if isinstance(roh, list) else []) if isinstance(p, dict)),
                    key=lambda p: p["von"])
    aus: list[dict[str, str]] = []
    for p in pausen:
        if not p["von"] or not p["bis"] or p["bis"] < p["von"]:
            continue
        if aus and p["von"] <= monat_plus(aus[-1]["bis"], 1):
            aus[-1]["bis"] = max(aus[-1]["bis"], p["bis"])
        else:
            aus.append(p)
    return aus[-MAX_PAUSEN:]


def in_pause(m: str, pausen: list[dict[str, str]]) -> bool:
    return any(p["von"] <= m <= p["bis"] for p in pausen)


def _ende_mit_pausen(ende: str, pausen: list[dict[str, str]]) -> tuple[str, list[dict[str, str]]]:
    """Ende und Pausen zusammenführen (ab 1.9.0): Pausen nach dem Ende fallen weg; reicht eine Pause bis ans Ende,
    endete die Beschäftigung schon vor der Pause."""
    if not ende:
        return ende, pausen
    rest = [dict(p) for p in pausen if p["von"] <= ende]
    while rest and rest[-1]["bis"] >= ende:
        ende = monat_plus(rest.pop()["von"], -1)
    return ende, rest


def _meldung_sauber(m: Any) -> dict[str, Any]:
    """Von Hand eingetragene Angaben einer Meldung zur Sozialversicherung (ab 1.12.0)."""
    if not isinstance(m, dict):
        return {}
    aus: dict[str, Any] = {}
    if str(m.get("grund") or "") in SV_GRUENDE:
        aus["grund"] = str(m["grund"])
    for f in ("von", "bis"):
        if t := _datum(m.get(f)):
            aus[f] = t.isoformat()
    x = m.get("entgelt")
    if isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x < 1e8:
        aus["entgelt"] = r2(x)
    return aus


def _korrektur_sauber(k: dict[str, Any]) -> dict[str, Any]:
    aus: dict[str, Any] = {}
    if monat_ok(k.get("monat")):
        aus["monat"] = monat_ok(k.get("monat"))
    if k.get("art") in ARTEN:
        aus["art"] = k["art"]
    if txt(k.get("arbeitgeber"), 60):
        aus["arbeitgeber"] = txt(k.get("arbeitgeber"), 60)
    if str(k.get("jahr") or "").isdigit():
        aus["jahr"] = int(k["jahr"])
    if k.get("ohne_werte") is True:  # ab 1.7.0: „Ignorieren“ – zählt ohne Beträge, keine Frage mehr
        aus["ohne_werte"] = True
    werte = {}
    for f, v in (k.get("werte") or {}).items():
        if f in FELDER:
            if v is None:
                werte[f] = None
            elif isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e8:
                werte[f] = r2(v)
    if werte:
        aus["werte"] = werte
    meldungen = {str(nr): m for nr, roh in (k.get("meldungen") or {}).items()
                 if str(nr).isdigit() and int(nr) < MAX_MELDUNGEN and (m := _meldung_sauber(roh))}
    if meldungen:  # ab 1.12.0: Meldebescheinigung, je Meldung (Nummer im Dokument)
        aus["meldungen"] = meldungen
    if k.get("geaendert"):
        aus["geaendert"] = txt(k.get("geaendert"), 32)
    return aus


def ag_eintrag(sp: dict[str, Any], key: str) -> dict[str, Any]:
    return sp["arbeitgeber"].get(key) or _ag_sauber({})


def ag_aufloesen(sp: dict[str, Any], key: str) -> str:
    """„zusammengefasst mit“ folgen (höchstens fünf Schritte, keine Kreise)."""
    gesehen = {key}
    for _ in range(5):
        weiter = (sp["arbeitgeber"].get(key) or {}).get("gleich") or ""
        if not weiter or weiter in gesehen:
            break
        gesehen.add(weiter)
        key = weiter
    return key


# ---------------------------------------------------------------- Dokumente aufbereiten

def _wirksam(dok: dict[str, Any], sp: dict[str, Any]) -> dict[str, Any]:
    """Gelesenes plus Korrekturen von Hand → wirksames Dokument."""
    k = sp["korrekturen"].get(str(dok["id"])) or {}
    d = dict(dok)
    werte = dict(dok.get("werte") or {})
    hand: list[str] = []
    for f, v in (k.get("werte") or {}).items():
        hand.append(f)
        if v is None:
            werte.pop(f, None)
        else:
            werte[f] = v
    d["werte"] = werte
    d["hand"] = hand
    if k.get("monat"):
        d["monat"], d["monat_quelle"] = k["monat"], "hand"
    if k.get("art"):
        d["art"] = k["art"]
        d["art_hand"] = True
    if k.get("jahr") and dok.get("doc_art") == "lstb":
        d["jahr"], d["jahr_quelle"] = k["jahr"], "hand"
    d["ohne_werte"] = bool(k.get("ohne_werte"))
    d["ag_hand"] = k.get("arbeitgeber") or ""
    d["ag_roh"] = ag_schluessel(dok.get("korrespondent"))
    d["ag"] = ag_aufloesen(sp, d["ag_hand"] or d["ag_roh"])
    return d


def _partei(g: dict[str, Any]) -> str:
    return ag_schluessel(g.get("gegenpartei"))


def _bank_zuordnen(docs: list[dict[str, Any]], gutschriften: list[dict[str, Any]]) -> None:
    """Wer hat das Gehalt überwiesen? Gutschrift mit genau der Auszahlung rund um den Monat – kommt sie eindeutig von
    einem Absender, steht er als bank_partei/bank_name an der Abrechnung. Geprüft werden die gelesene Auszahlung, die
    Beträge rund um „Auszahlungsbetrag“ (kandidaten) und das Netto; passt einer davon, gilt er als Auszahlung (von Hand
    Eingetragenes bleibt)."""
    for d in docs:
        if d.get("doc_art") != "abrechnung" or d.get("art") == "ignorieren" or not monat_ok(d.get("monat")):
            continue
        w = d.get("werte") or {}
        kandidaten: list[float] = []
        for x in [w.get("auszahlung"), *(d.get("kandidaten") or []), w.get("netto")]:
            if isinstance(x, (int, float)) and x > 0 and x not in kandidaten:
                kandidaten.append(float(x))
        if not kandidaten:
            continue
        m = d["monat"]
        von = date(int(m[:4]), int(m[5:7]), 1) - timedelta(days=20)
        bis = monatsende(m) + timedelta(days=20)
        im_fenster = [g for g in gutschriften if (gd := _datum(g.get("datum"))) and von <= gd <= bis
                      and _partei(g) != OHNE]
        for ziel in kandidaten:
            treffer = [g for g in im_fenster if abs(abs(float(g.get("betrag") or 0)) - ziel) <= 0.01]
            parteien = {_partei(g) for g in treffer}
            if len(parteien) != 1:
                continue
            d["bank_partei"] = parteien.pop()
            d["bank_name"] = txt(max(treffer, key=lambda g: g["datum"]).get("gegenpartei"), 80)
            if "auszahlung" not in (d.get("hand") or []) and w.get("auszahlung") != ziel:
                d["werte"] = {**w, "auszahlung": ziel}
                d["auszahlung_konto"] = True
            break


def _arbeitgeber_festlegen(docs: list[dict[str, Any]], sp: dict[str, Any]) -> None:
    """Endgültiger Arbeitgeber je Dokument: von Hand → Korrespondent (wenn er einen Arbeitgeber benennt) → Absender der
    passenden Gutschrift. Haben alle zugeordneten Abrechnungen eines allgemeinen Korrespondenten („Arbeitgeber“)
    denselben Absender, gehören auch die übrigen dazu."""
    je_roh: dict[str, set[str]] = {}
    for d in docs:
        if not d.get("ag_hand") and d["ag_roh"] in ALLGEMEIN and d.get("bank_partei"):
            je_roh.setdefault(d["ag_roh"], set()).add(d["bank_partei"])
    for d in docs:
        if d.get("ag_hand"):
            key, name = d["ag_hand"], ""
        elif d["ag_roh"] not in ALLGEMEIN:
            key, name = d["ag_roh"], d.get("korrespondent") or ""
        elif d.get("bank_partei"):
            key, name = d["bank_partei"], d.get("bank_name") or ""
        elif len(je_roh.get(d["ag_roh"], ())) == 1:
            key, name = next(iter(je_roh[d["ag_roh"]])), ""
        else:
            key, name = d["ag_roh"], d.get("korrespondent") or ""
            # Allgemeiner Korrespondent, die passenden Gutschriften kommen aber von mehreren Arbeitgebern: nicht raten,
            # sondern fragen (Assistent „Zu entscheiden“) – bis dahin werden für diese Reihe keine Monate erwartet
            if len(je_roh.get(d["ag_roh"], ())) > 1 and d.get("art") != "ignorieren":
                d["ag_unklar"] = sorted({ag_aufloesen(sp, p) for p in je_roh[d["ag_roh"]]})
        d["ag_basis"], d["ag_name"] = key, name
    # Mehrere Personalnummern beim selben Arbeitgeber (z. B. zwei Personen im Haushalt): je Nummer eine eigene Reihe.
    # Abrechnungen ohne lesbare Nummer kommen zur Nummer mit der ähnlichsten üblichen Auszahlung.
    je_nummer: dict[str, dict[str, dict[str, Any]]] = {}
    for d in docs:
        if d.get("pnr") and d.get("doc_art") == "abrechnung" and not d.get("ag_hand"):
            e = je_nummer.setdefault(d["ag_basis"], {}).setdefault(d["pnr"], {"betraege": [], "ende": ""})
            e["ende"] = e["ende"] or d.get("pnr_ende") or ""
            if b := _betrag_fuer_konto(d.get("werte") or {}):
                e["betraege"].append(b)
    for d in docs:
        key, nummern, pnr = d["ag_basis"], je_nummer.get(d["ag_basis"]) or {}, d.get("pnr") or ""
        if len(nummern) > 1 and not d.get("ag_hand"):
            if pnr not in nummern and d.get("doc_art") == "abrechnung" and (b := _betrag_fuer_konto(d.get("werte") or {})):
                ueblich = {n: statistics.median(e["betraege"]) for n, e in nummern.items() if e["betraege"]}
                pnr = min(ueblich, key=lambda n: abs(ueblich[n] - b)) if ueblich else ""
            if pnr in nummern:
                basis = d["ag_name"] or d.get("korrespondent") or key
                key = f"{key}~{pnr}"
                d["ag_name"] = f"{basis} (Pers.-Nr. …{nummern[pnr]['ende'] or '?'})"
        d["ag"] = ag_aufloesen(sp, key)


def _betrag_fuer_konto(werte: dict[str, float]) -> float | None:
    for f in ("auszahlung", "netto"):
        if isinstance(werte.get(f), (int, float)):
            return float(werte[f])
    return None


def _gleich(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Zwei Abrechnungen mit denselben Beträgen (doppelt abgelegt)?"""
    wa, wb = a.get("werte") or {}, b.get("werte") or {}
    felder = [f for f in ("brutto", "steuer_brutto", "netto", "auszahlung", "lohnsteuer") if f in wa and f in wb]
    return bool(felder) and all(abs(wa[f] - wb[f]) < 0.005 for f in felder)


def _reihenfolge(d: dict[str, Any]) -> tuple[str, str, int]:
    return (str(d.get("datum") or ""), str(d.get("hinzugefuegt") or ""), int(d["id"]))


def _monat_zaehlen(docs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    """Welche Abrechnungen eines Monats zählen? Setzt je Dokument zaehlt/grund; zurück: gezählte, Zustand
    („“ = klar, „mehrdeutig“ = zwei verschiedene ohne Kennzeichnung)."""
    for d in docs:
        d["zaehlt"], d["grund"] = False, ""
    aktiv = [d for d in docs if d.get("art") != "ignorieren"]
    for d in docs:
        if d.get("art") == "ignorieren":
            d["grund"] = "zählt nicht (von dir so gesetzt)"
    sonder = [d for d in aktiv if d.get("art") == "sonder"]
    korr = sorted((d for d in aktiv if d.get("art") == "korrektur"), key=_reihenfolge)
    regulaer = sorted((d for d in aktiv if d.get("art") not in ("sonder", "korrektur")), key=_reihenfolge)
    zustand = ""
    gezaehlt: list[dict[str, Any]] = []
    if korr:
        basis = korr[-1]
        for d in regulaer + korr[:-1]:
            d["grund"] = "ersetzt durch die Korrektur"
    elif regulaer:
        basis = regulaer[-1]
        rest = regulaer[:-1]
        for d in rest:
            if _gleich(d, basis):
                d["grund"] = "doppelt – zählt einmal"
            else:
                d["grund"] = "zählt nicht – neuere Abrechnung im selben Monat (zur Entscheidung im Assistenten)"
                zustand = "mehrdeutig"
    else:
        basis = None
    if basis is not None:
        basis["zaehlt"] = True
        gezaehlt.append(basis)
    for d in sonder:
        d["zaehlt"] = True
        d["grund"] = "Sonderzahlung – zählt dazu"
        gezaehlt.append(d)
    return gezaehlt, zustand


def _summe(docs: list[dict[str, Any]]) -> dict[str, float]:
    s: dict[str, float] = {}
    for d in docs:
        for f, v in (d.get("werte") or {}).items():
            if f in FELDER and isinstance(v, (int, float)):
                s[f] = r2(s.get(f, 0.0) + v)
    return s


def _abgeleitet(w: dict[str, float]) -> dict[str, float]:
    aus = dict(w)
    if any(f in w for f in STEUER_FELDER):
        aus["steuern"] = r2(sum(w.get(f, 0.0) for f in STEUER_FELDER))
    if any(f in w for f in SV_FELDER):
        aus["sozial"] = r2(sum(w.get(f, 0.0) for f in SV_FELDER))
    return aus


# ---------------------------------------------------------------- Konto

def _fenster(m: str, zahlung: str) -> tuple[date, date]:
    anfang = date(int(m[:4]), int(m[5:7]), 1)
    if zahlung == "voraus":
        return anfang - timedelta(days=20), anfang + timedelta(days=20)
    return anfang + timedelta(days=12), monatsende(m) + timedelta(days=20)


def _konto_abgleichen(zeilen: dict[str, dict[str, Any]], gutschriften: list[dict[str, Any]], zahlung: str,
                      konto_ok: list[str]) -> dict[str, Any]:
    """Gutschriften den Monaten eines Arbeitgebers zuordnen (zeilen: Monat → Zeile mit gezählten Dokumenten)."""
    frei = sorted((g for g in gutschriften if _datum(g.get("datum")) and isinstance(g.get("betrag"), (int, float))),
                  key=lambda g: g["datum"])
    benutzt: set[str] = set()
    versatz: list[int] = []
    # 1. genau passende Beträge im Zeitfenster
    for m, z in sorted(zeilen.items()):
        von, bis = _fenster(m, zahlung)
        for d in z["gezaehlt"]:
            ziel = _betrag_fuer_konto(d.get("werte") or {})
            if ziel is None:
                continue
            for g in frei:
                gd = _datum(g["datum"])
                if g["id"] in benutzt or not (von <= gd <= bis) or abs(abs(g["betrag"]) - ziel) > 0.01:
                    continue
                benutzt.add(g["id"])
                d["konto"] = {"status": "ok", "datum": g["datum"][:10], "betrag": r2(abs(g["betrag"])), "id": g["id"]}
                versatz.append((gd - date(int(m[:4]), int(m[5:7]), 1)).days)
                break
    # 2. übrige Gutschriften einem Monat zuordnen – mit dem gelernten üblichen Abstand
    if versatz:
        ueblich = int(statistics.median(versatz))
    else:
        ueblich = -12 if zahlung == "voraus" else 27
    rest: dict[str, list[dict[str, Any]]] = {}
    for g in frei:
        if g["id"] in benutzt:
            continue
        gd = _datum(g["datum"])
        bezug = gd - timedelta(days=ueblich) + timedelta(days=14)  # Mitte des Monats, zu dem sie gehört
        rest.setdefault(f"{bezug.year:04d}-{bezug.month:02d}", []).append(g)
    return {"rest": rest, "ueblich": ueblich, "gefunden": len(frei), "zugeordnet": len(benutzt)}


# ---------------------------------------------------------------- Auswerten

def auswerten(dokumente: list[dict[str, Any]], sp: dict[str, Any], konto: dict[str, Any] | None,
              heute: date) -> dict[str, Any]:
    """Alles für Karte, Sensor und Assistent."""
    konto = konto or {}
    einst = sp["einstellungen"]
    jetzt_m = f"{heute.year:04d}-{heute.month:02d}"
    wirksam = [_wirksam(d, sp) for d in dokumente]
    # Gutschriften: alle Gehaltseingänge (Kategorie im Konto) und die Treffer der Suchwörter
    gehalt: dict[str, dict[str, Any]] = {}
    for g in [*(konto.get("gehalt") or []), *[x for liste in (konto.get("je_ag") or {}).values() for x in liste]]:
        if isinstance(g, dict) and g.get("id") and _datum(g.get("datum")) and isinstance(g.get("betrag"), (int, float)):
            gehalt[str(g["id"])] = g
    _bank_zuordnen(wirksam, list(gehalt.values()))
    _arbeitgeber_festlegen(wirksam, sp)
    # Meldebescheinigungen (ab 1.12.0) stehen in einer eigenen Liste – sie zählen nicht bei Monaten und Arbeitgebern
    sv_docs = [d for d in wirksam if d.get("doc_art") == "sv"]
    wirksam = [d for d in wirksam if d.get("doc_art") != "sv"]
    abrechnungen = [d for d in wirksam if d.get("doc_art") == "abrechnung"]
    bescheinigungen = [d for d in wirksam if d.get("doc_art") == "lstb"]
    ohne_monat = [d for d in abrechnungen if not monat_ok(d.get("monat"))]

    # Arbeitgeber: Name aus Paperless (der häufigste), Einstellungen aus dem Speicher
    namen: dict[str, dict[str, int]] = {}
    parteien: dict[str, set[str]] = {}
    for d in wirksam:
        name = d.get("ag_name") or d.get("korrespondent") or ""
        if name:
            namen.setdefault(d["ag"], {})
            namen[d["ag"]][name] = namen[d["ag"]].get(name, 0) + 1
        if d.get("bank_partei"):
            parteien.setdefault(d["ag"], set()).add(d["bank_partei"])
    keys = sorted({d["ag"] for d in wirksam})
    # Zahlt ein Absender mehrere Reihen (zwei Personalnummern), gehört jede Gutschrift zur Reihe mit der ähnlichsten
    # Auszahlung
    serien: dict[str, list[str]] = {}
    for key, ps in parteien.items():
        for p in ps:
            serien.setdefault(p, []).append(key)
    median_aus: dict[str, float] = {}
    for key in keys:
        betraege = [b for d in abrechnungen if d["ag"] == key and (b := _betrag_fuer_konto(d.get("werte") or {}))]
        if betraege:
            median_aus[key] = statistics.median(betraege)
    arbeitgeber: list[dict[str, Any]] = []
    zeilen: list[dict[str, Any]] = []
    summen: dict[str, dict[str, Any]] = {}
    hinweise: list[dict[str, Any]] = []
    konto_stat = {"da": bool(konto.get("da")), "gutschriften": 0, "zugeordnet": 0, "abweichung": 0}

    for key in keys:
        e = ag_eintrag(sp, key)
        paperless_name = max(namen.get(key, {}).items(), key=lambda x: x[1])[0] if namen.get(key) else ""
        name = e["name"] or paperless_name or ("Ohne Arbeitgeber" if key == OHNE else key)
        bank = sorted(parteien.get(key, set()))
        bank_namen = sorted({txt(g.get("gegenpartei"), 80) for g in gehalt.values() if _partei(g) in bank})
        docs = [d for d in abrechnungen if d["ag"] == key and monat_ok(d.get("monat"))]
        lstb = [d for d in bescheinigungen if d["ag"] == key]
        unklar = sorted({k for d in [*docs, *lstb] for k in d.get("ag_unklar") or [] if k != key})
        info: dict[str, Any] = {
            "key": key, "name": name, "paperless_name": paperless_name, "person": e["person"], "aus": e["aus"],
            "person_egal": e["person_egal"],
            **_person_erkannt(e["person"], [*docs, *lstb]),  # ab 1.24.0: erst selbst nachsehen, dann fragen
            "beginn": e["beginn"], "ende": e["ende"], "zahlung": e["zahlung"], "gleich": e["gleich"],
            "suchwort": e["suchwort"] or ("" if ag_schluessel(paperless_name or name) in ALLGEMEIN
                                          else suchwort_vorschlag(paperless_name or name)),
            "bank": bank_namen,
            "suchwort_eigen": bool(e["suchwort"]), "weiter": e["weiter"], "anzahl": len(docs), "lstb": len(lstb),
            "ohne": e["ohne"], "ende_vermutet": "", "erste": "", "letzte": "",
            # ab 1.9.0: Pausen, tatsächlicher Beginn (auch aus der ersten Gutschrift), letzter Monat mit Gutschrift
            "pausen": e["pausen"], "seit": "", "gutschrift_bis": "",
        }
        pausen = e["pausen"]
        je_monat: dict[str, list[dict[str, Any]]] = {}
        for d in docs:
            je_monat.setdefault(d["monat"], []).append(d)
        monat_zeile: dict[str, dict[str, Any]] = {}
        for m, liste in je_monat.items():
            gezaehlt, zustand = _monat_zaehlen(liste)
            monat_zeile[m] = {"gezaehlt": gezaehlt, "docs": liste, "zustand": zustand}
        # Konto
        eigene = {str(g["id"]) for g in (konto.get("je_ag") or {}).get(key) or [] if isinstance(g, dict) and g.get("id")}
        gutschriften = [g for gid, g in gehalt.items()
                        if gid in eigene or (_partei(g) in bank and _reihe_fuer(g, serien, median_aus) == key)]
        k_erg = _konto_abgleichen(monat_zeile, gutschriften, e["zahlung"], e["konto_ok"]) if gutschriften \
            else {"rest": {}, "ueblich": None, "gefunden": 0, "zugeordnet": 0}
        konto_stat["gutschriften"] += k_erg["gefunden"]
        konto_stat["zugeordnet"] += k_erg["zugeordnet"]
        # Vor der ersten Gutschrift gibt es nichts zu vergleichen (Kontoauszüge reichen oft nicht so weit zurück)
        konto_ab = min((str(g["datum"])[:7] for g in gutschriften if g.get("datum")), default="")
        info["konto_gefunden"], info["konto_ab"] = k_erg["gefunden"], konto_ab
        # typische Auszahlung (für „sieht nach Gehalt aus“)
        typisch = [b for b in (_betrag_fuer_konto(z["gezaehlt"][0].get("werte") or {})
                               for z in monat_zeile.values() if z["gezaehlt"]) if b]
        median = statistics.median(typisch) if typisch else None

        def gehaltsartig(g: dict[str, Any], median: float | None = median) -> bool:
            return median is None or 0.5 * median <= abs(g["betrag"]) <= 1.6 * median

        rest = {m: [g for g in gs if gehaltsartig(g)] for m, gs in k_erg["rest"].items()}
        rest = {m: gs for m, gs in rest.items() if gs}
        # Zeitraum
        doc_monate = sorted(monat_zeile)
        info["erste"], info["letzte"] = (doc_monate[0], doc_monate[-1]) if doc_monate else ("", "")
        # Beginn: eingestellt, sonst die erste Abrechnung – oder die erste Gutschrift des Absenders, von dem die
        # Abrechnungen nachweislich bezahlt wurden (Gutschriften über das Suchwort allein zählen dafür nicht)
        start = e["beginn"] or (doc_monate[0] if doc_monate else "")
        if not e["beginn"] and bank:
            erste_bank = min((str(g["datum"])[:7] for g in gutschriften if _partei(g) in bank), default="")
            if erste_bank and (not start or erste_bank < start):
                start = erste_bank
        info["seit"] = start
        if einst["pruefen_ab"] and start and start < f"{einst['pruefen_ab']}-01" and not e["beginn"]:
            start = f"{einst['pruefen_ab']}-01"
        ende = e["ende"]
        if not ende and doc_monate and not e["weiter"]:
            # Nach einer Pause (ab 1.9.0) zählt erst die Zeit danach – Pausenmonate nie
            anker = max([doc_monate[-1], *(p["bis"] for p in pausen if p["bis"] < jetzt_m)])
            spaeter_gutschrift = any(m > anker for m in rest)
            faellige = [m for m in monate_zwischen(monat_plus(anker, 1), jetzt_m)
                        if faellig(m, heute) and not in_pause(m, pausen)]
            if len(faellige) >= ENDE_NACH_MONATEN and not spaeter_gutschrift:
                info["ende_vermutet"] = anker
                info["ende_nach_pause"] = anker != doc_monate[-1]
        bis = ende or info["ende_vermutet"] or jetzt_m
        if doc_monate:
            bis = max(bis, doc_monate[-1])
        alle_monate = sorted(set(monate_zwischen(start, bis)) | set(doc_monate)) if start else list(doc_monate)
        if unklar:
            info["unklar"], info["name"], info["ende_vermutet"] = unklar, e["name"] or "Arbeitgeber unklar", ""
            alle_monate = [m for m in doc_monate if monat_zeile[m]["gezaehlt"]]
        # Zeilen
        fehlt = 0
        jahre_ag: set[str] = set()
        for m in alle_monate:
            z = monat_zeile.get(m) or {"gezaehlt": [], "docs": [], "zustand": ""}
            werte = _summe(z["gezaehlt"])
            if z["gezaehlt"]:
                status = "da"
            elif m in e["ohne"]:
                status = "ohne"
            elif start and m < start:
                status = "vorher"
            elif ende and m > ende:
                status = "nachher"
            elif in_pause(m, pausen):
                status = "pause"
            elif not faellig(m, heute):
                status = "kommt"
            else:
                status = "fehlt"
                fehlt += 1
            konto_info = _konto_zeile(z["gezaehlt"], rest.get(m) or [], m in e["konto_ok"]) \
                if konto_ab and m >= monat_plus(konto_ab, -1) else None
            if konto_info and konto_info.get("status") == "abweichung":
                konto_stat["abweichung"] += 1
            zeilen.append({
                "ag": key, "monat": m, "status": status, "zustand": z["zustand"], "werte": _abgeleitet(werte),
                "konto": konto_info,
                "dokumente": [_dok_kurz(d) for d in sorted(z["docs"], key=_reihenfolge)],
                "bezuege": _zeile_bezuege(z["docs"], konto_info),
            })
            if status != "pause":  # ein Jahr nur aus Pause taucht nicht auf
                jahre_ag.add(m[:4])
            if (konto_info or {}).get("status") in ("ok", "quittiert", "abweichung", "teil", "gutschrift"):
                info["gutschrift_bis"] = max(info["gutschrift_bis"], m)
        info["fehlt"] = fehlt
        # Jahressummen, Lohnsteuerbescheinigung, Jahreswerte
        jahre = sorted(jahre_ag | {str(d.get("jahr")) for d in lstb if d.get("jahr")})
        summen[key] = {}
        for j in jahre:
            zj = [z for z in zeilen if z["ag"] == key and z["monat"][:4] == j]
            gez = [d for m in sorted(monat_zeile) if m[:4] == j for d in monat_zeile[m]["gezaehlt"]]
            s = _abgeleitet(_summe(gez))
            eintrag: dict[str, Any] = {
                "werte": s, "monate": sum(1 for z in zj if z["status"] == "da"),
                "fehlt": sum(1 for z in zj if z["status"] == "fehlt"), "kommt": sum(1 for z in zj if z["status"] == "kommt"),
                "ohne": sum(1 for z in zj if z["status"] == "ohne"),
                "pause": sum(1 for z in zj if z["status"] == "pause"),
                "sonder": sum(1 for d in gez if d.get("art") == "sonder"),
            }
            eintrag["lstb"] = _lstb_vergleich(int(j), lstb, s, e, heute, bool(gez))
            if unklar and eintrag["lstb"].get("status") in ("fehlt", "kommt"):
                eintrag["lstb"] = {"status": "keine"}
            eintrag["jahreswerte"] = _jahreswerte_pruefen(j, monat_zeile, e, start)
            summen[key][j] = eintrag
        arbeitgeber.append(info)

    # Bei „Arbeitgeber unklar“: die in Frage kommenden Arbeitgeber mit Namen
    namen_je_key = {a["key"]: a["name"] for a in arbeitgeber}
    for a in arbeitgeber:
        if a.get("unklar"):
            a["unklar"] = [{"key": k, "name": namen_je_key[k]} for k in a["unklar"] if k in namen_je_key]

    # Summen über alle (nicht ausgeblendeten) Arbeitgeber
    gesamt: dict[str, dict[str, Any]] = {}
    for a in arbeitgeber:
        if a["aus"]:
            continue
        for j, s in summen.get(a["key"], {}).items():
            g = gesamt.setdefault(j, {"werte": {}, "monate": 0, "fehlt": 0, "kommt": 0, "arbeitgeber": 0})
            for f, v in s["werte"].items():
                g["werte"][f] = r2(g["werte"].get(f, 0.0) + v)
            for k in ("monate", "fehlt", "kommt"):
                g[k] += s[k]
            g["arbeitgeber"] += 1
    verbunden = {p for ps in parteien.values() for p in ps}
    fremd: dict[str, list[dict[str, Any]]] = {}
    for g in konto.get("gehalt") or []:
        if isinstance(g, dict) and g.get("datum") and _partei(g) not in verbunden and _partei(g) != OHNE:
            fremd.setdefault(_partei(g), []).append(g)
    fremde = sorted(({"name": txt(max(gs, key=lambda g: g["datum"]).get("gegenpartei"), 80), "anzahl": len(gs),
                      "erste": min(g["datum"] for g in gs)[:7], "letzte": max(g["datum"] for g in gs)[:7]}
                     for gs in fremd.values()), key=lambda x: x["letzte"], reverse=True)
    lesen_sp = sp.get("lesen") or {}
    offen = _offene(arbeitgeber, zeilen, summen, ohne_monat, wirksam, heute, lesen_sp, einst)
    hinweise.extend(offen["hinweise"])
    jahre_alle = sorted({z["monat"][:4] for z in zeilen if z["status"] != "pause"} | set(gesamt), reverse=True)
    return {
        "arbeitgeber": arbeitgeber, "zeilen": zeilen, "summen": summen, "gesamt": gesamt, "jahre": jahre_alle,
        "ohne_monat": [_dok_kurz(d) for d in sorted(ohne_monat, key=_reihenfolge)],
        "lstb": [_lstb_kurz(d) for d in sorted(bescheinigungen, key=lambda d: (d.get("jahr") or 0, d["id"]))],
        "sv": sv_liste(sv_docs, arbeitgeber, sp),
        "hinweise": hinweise, "offen": {"fehlt": offen["fehlt"], "pruefen": offen["pruefen"]},
        "entscheidungen": offen["entscheidungen"], "konto": konto_stat, "fremde": fremde,
        "bank_zugeordnet": sum(1 for d in abrechnungen if d.get("bank_partei")),
        "dokumente": len(abrechnungen), "bescheinigungen": len(bescheinigungen),
        "lesen_anfragen": lesen_anfragen(wirksam, lesen_sp, einst),
        "lesen": lesen_uebersicht(lesen_sp, offen["vorschlaege"], offen["konto_wartet"]),
    }


def _sv_arbeitgeber(d: dict[str, Any], firma: str, arbeitgeber: list[dict[str, Any]]) -> tuple[str, str]:
    """Arbeitgeber einer Meldung → (Kennung, Name). Der Name auf der Meldung zählt vor dem Korrespondenten in
    Paperless (der heißt oft nur „Arbeitgeber“); Schreibweisen wie „Beispiel-Hof“ und „Beispielhof“ gelten als gleich."""
    bekannt = {a["key"]: a["name"] for a in arbeitgeber if not a.get("unklar") and a["key"] != OHNE}
    eng = ag_schluessel(firma).replace("-", "")
    if firma:
        treffer = [k for k in bekannt if len(b := k.split("~")[0].replace("-", "")) >= 4 and eng.startswith(b)]
        if treffer:
            key = d["ag"] if d["ag"] in treffer else treffer[0]
            return key, bekannt[key]
        return ag_schluessel(firma), firma
    if d["ag"] in bekannt:
        return d["ag"], bekannt[d["ag"]]
    return d["ag"], d.get("korrespondent") or "Ohne Arbeitgeber"


def sv_liste(docs: list[dict[str, Any]], arbeitgeber: list[dict[str, Any]], sp: dict[str, Any]) -> list[dict[str, Any]]:
    """Alle Meldungen zur Sozialversicherung, neueste zuerst (ab 1.12.0). Dieselbe Meldung in mehreren Dokumenten
    (gleicher Arbeitgeber, Grund, Zeitraum und Entgelt) steht einmal da, mit allen Dokumenten."""
    aus: dict[tuple[Any, ...], dict[str, Any]] = {}
    for d in sorted(docs, key=lambda d: (str(d.get("datum") or ""), int(d["id"]))):
        if (sp["korrekturen"].get(str(d["id"])) or {}).get("art") == "ignorieren":
            continue  # im peBs Assistenten zurückgenommen (ab 1.15.0)
        hand = (sp["korrekturen"].get(str(d["id"])) or {}).get("meldungen") or {}
        for nr, gelesen in enumerate(d.get("meldungen") or [{}]):  # nichts gelesen: eine leere Zeile zum Eintragen
            m = {**gelesen, **(hand.get(str(nr)) or {})}
            key, name = _sv_arbeitgeber(d, m.get("firma") or "", arbeitgeber)
            grund, von, bis, entgelt = m.get("grund") or "", m.get("von") or "", m.get("bis") or "", m.get("entgelt")
            fehlt = [n for n, da in (("Grund", grund), ("Beginn", von), ("Ende", bis or grund[:1] == "1"),
                                     ("Entgelt", entgelt is not None or grund[:1] == "1")) if not da]
            dok = {"id": d["id"], "nr": nr, "titel": d.get("titel") or "", "datum": d.get("datum") or "",
                   "url": d.get("url") or "", "hand": str(nr) in hand}
            gleich = (key, grund, von, bis, entgelt) if not fehlt else (d["id"], nr)
            if gleich in aus:
                aus[gleich]["dokumente"].append(dok)
                continue
            aus[gleich] = {"id": f"{d['id']}:{nr}", "ag": key, "name": name, "grund": grund,
                           "grund_name": SV_GRUENDE.get(grund, ""), "von": von, "bis": bis, "entgelt": entgelt,
                           "kasse": m.get("kasse") or "", "gesendet": m.get("gesendet") or "", "fehlt": fehlt,
                           "leer": bool(d.get("leer")), "dokumente": [dok]}
    return sorted(aus.values(), key=lambda x: (x["bis"] or x["von"] or x["dokumente"][0]["datum"], x["von"], x["grund"]),
                  reverse=True)


def _reihe_fuer(g: dict[str, Any], serien: dict[str, list[str]], median_aus: dict[str, float]) -> str:
    """Zu welcher Reihe gehört eine Gutschrift? Bei nur einer Reihe des Absenders zu dieser, sonst zur Reihe mit der
    ähnlichsten üblichen Auszahlung."""
    reihen = serien.get(_partei(g)) or []
    if len(reihen) <= 1:
        return reihen[0] if reihen else ""
    betrag = abs(float(g.get("betrag") or 0))
    return min(reihen, key=lambda k: abs(betrag - median_aus[k]) / median_aus[k] if k in median_aus else 9e9)


def _konto_zeile(gezaehlt: list[dict[str, Any]], rest: list[dict[str, Any]], quittiert: bool) -> dict[str, Any] | None:
    if gezaehlt:
        passend = [d["konto"] for d in gezaehlt if d.get("konto")]
        ziel = r2(sum(b for b in (_betrag_fuer_konto(d.get("werte") or {}) for d in gezaehlt) if b is not None))
        if len(passend) == len(gezaehlt):
            return {"status": "ok", "datum": passend[0]["datum"], "betrag": r2(sum(p["betrag"] for p in passend))}
        if rest:
            offen = r2(sum(b for b in (_betrag_fuer_konto(d.get("werte") or {}) for d in gezaehlt if not d.get("konto"))
                           if b is not None))
            betrag = r2(sum(abs(g["betrag"]) for g in rest))
            return {"status": "quittiert" if quittiert else "abweichung", "datum": rest[0]["datum"][:10],
                    "betrag": betrag, "erwartet": offen, "diff": r2(betrag - offen),
                    # ab 1.6.0: die Gutschriften selbst – im Assistenten mit Buchungstext unter dem Eintrag
                    "buchungen": [{k: g.get(k) for k in ("id", "datum", "betrag", "gegenpartei", "zweck", "konto")
                                   if g.get(k) not in (None, "")} for g in rest][:5]}
        if passend:
            return {"status": "teil", "datum": passend[0]["datum"], "betrag": r2(sum(p["betrag"] for p in passend)),
                    "erwartet": ziel}
        return {"status": "keine", "erwartet": ziel}
    if rest:
        return {"status": "gutschrift", "datum": rest[0]["datum"][:10], "betrag": r2(sum(abs(g["betrag"]) for g in rest))}
    return None


def _zeile_bezuege(docs: list[dict[str, Any]], konto_info: dict[str, Any] | None) -> list[str]:
    """Ab 1.11.0 (peBs-Verbund): Abrechnungen (``paperless:``) und Gutschriften (``buchung:``) eines Monats – für
    „Dazu in anderen Integrationen“ unter dem aufgeklappten Monat."""
    bez = [f"paperless:{d['id']}" for d in docs if d.get("id") and d.get("art") != "ignorieren"]
    bez += [f"buchung:{d['konto']['id']}" for d in docs if isinstance(d.get("konto"), dict) and d["konto"].get("id")]
    bez += [f"buchung:{b['id']}" for b in (konto_info or {}).get("buchungen") or [] if b.get("id")]
    return list(dict.fromkeys(bez))[:12]


def dokument_orte(erg: dict[str, Any], bezuege: Any) -> list[dict[str, Any]]:
    """Ab 1.14.0 (peBs-Verbund, Dienst ``verbund_dokumente``): in welcher Liste ein Dokument hier steht – nur Bereich und
    Monat bzw. Jahr, keine Beträge und keine Arbeitgeber."""
    gesucht = {str(b).partition(":")[2]: str(b) for b in (bezuege if isinstance(bezuege, list) else [])
               if str(b).startswith("paperless:")}
    aus: list[dict[str, Any]] = []

    def dazu(pid: Any, art: str, titel: str, sprung: str, text: str = "") -> None:
        if str(pid) in gesucht:
            aus.append({"art": art, "id": f"{pid}:{sprung}", "titel": titel, "text": text, "bezug": gesucht[str(pid)],
                        "link": {"karte": KARTE_TYP, "parameter": {"pebs_gehalt": sprung}}})

    if not gesucht:
        return aus
    for z in erg.get("zeilen") or []:
        for d in z.get("dokumente") or []:
            dazu(d.get("id"), "abrechnung", f"Gehaltsabrechnungen · {monat_name(z['monat'])}", z["monat"],
                 "zählt nicht" if d.get("art") == "ignorieren" else "")
    for d in erg.get("ohne_monat") or []:
        dazu(d.get("id"), "abrechnung", "Gehaltsabrechnungen · Monat nicht erkannt", "", "bitte den Monat eintragen")
    for d in erg.get("lstb") or []:
        dazu(d.get("id"), "lstb", f"Lohnsteuerbescheinigungen · {d.get('jahr') or 'Jahr nicht erkannt'}", f"lstb-{d.get('id')}")
    for m in erg.get("sv") or []:
        jahr = str(m.get("bis") or m.get("von") or "")[:4]
        for d in m.get("dokumente") or []:
            dazu(d.get("id"), "sv", " · ".join(x for x in ("Meldungen zur Sozialversicherung", jahr,
                                                           m.get("grund_name")) if x), f"sv-{m['id']}")
    return aus


LESEN_HINWEIS = ("Es ist eine Gehalts- bzw. Lohnabrechnung, eine Lohnsteuerbescheinigung oder eine Meldung zur "
                 "Sozialversicherung. Setz paperless.dokumenttyp auf den vorhandenen dazu passenden Typ (daran erkennt "
                 "peBs Gehaltsabrechnungen das Dokument), wenn es keinen gibt „Gehaltsabrechnung“ bzw. "
                 "„Lohnsteuerbescheinigung“ bzw. „Meldebescheinigung zur Sozialversicherung“.")


def dokument_korrektur(sp: dict[str, Any], erg: dict[str, Any], d: dict[str, Any], zeit: str) -> tuple[dict[str, Any], bool]:
    """Ab 1.15.0, Dienst ``verbund_korrektur`` (Vertrag in docs/verbund.md des peBs Assistenten): stand, weg (zählt hier
    nicht), zurueck – für genau ein Paperless-Dokument → (Antwort, geändert)."""
    pid = str(d.get("paperless_id") or "")
    aktion = str(d.get("aktion") or "stand")
    k = sp["korrekturen"].get(pid) or {}
    weg = k.get("art") == "ignorieren"
    da = bool(pid) and (weg or bool(dokument_orte(erg, [f"paperless:{pid}"])))
    if aktion == "stand":
        return {"ok": True, "annehmen": "lesen", "lesen_hinweis": LESEN_HINWEIS, "posten": [{
            "id": pid, "titel": "Gehaltsunterlage", "weg": weg, "text": "zählt nicht mit" if weg else "",
            "weg_text": "Keine Gehaltsunterlage"}] if da else []}, False
    if not da:
        return {"ok": False, "fehler": "Dieses Dokument kennt peBs Gehaltsabrechnungen nicht."}, False
    if aktion not in ("weg", "zurueck"):
        return {"ok": False, "fehler": f"Unbekannte Aktion „{aktion}“."}, False
    r = korrektur_setzen(sp, {"paperless_id": pid, "art": "ignorieren" if aktion == "weg" else ""}, zeit)
    if r.get("ok"):
        r["text"] = "Zählt in den Gehaltsabrechnungen nicht mehr." if aktion == "weg" else \
            "Zählt in den Gehaltsabrechnungen wieder."
    return r, bool(r.get("ok"))


def _dok_kurz(d: dict[str, Any]) -> dict[str, Any]:
    return {k: d.get(k) for k in ("id", "titel", "datum", "url", "art", "zaehlt", "grund", "werte", "jahr",
                                   "monat", "monat_quelle", "quelle", "hand", "leer", "konto", "korrespondent",
                                   "art_hand", "bank_name", "ag_hand", "auszahlung_konto", "ohne_werte")
            if d.get(k) not in (None, "", [], {})}


def _lstb_kurz(d: dict[str, Any]) -> dict[str, Any]:
    return {k: d.get(k) for k in ("id", "titel", "datum", "url", "jahr", "jahr_quelle", "werte", "ag", "art",
                                   "korrespondent", "leer", "doc_art", "hand") if d.get(k) not in (None, "", [], {})}


def _lstb_vergleich(jahr: int, lstb: list[dict[str, Any]], summe: dict[str, float], e: dict[str, Any], heute: date,
                    hat_abrechnungen: bool) -> dict[str, Any]:
    passende = sorted((d for d in lstb if d.get("jahr") == jahr and d.get("art") != "ignorieren"),
                      key=_reihenfolge)
    if not passende:
        erwartet = heute >= date(jahr + 1, *LSTB_AB_TAG)
        if not hat_abrechnungen or jahr in e["ohne_lstb"]:
            return {"status": "ohne" if jahr in e["ohne_lstb"] else "keine"}
        return {"status": "fehlt" if erwartet else "kommt"}
    d = passende[-1]
    w = d.get("werte") or {}
    if not hat_abrechnungen:
        return {"status": "nur_bescheinigung", "id": d["id"], "url": d.get("url"), "titel": d.get("titel"),
                "vergleich": [{"feld": f, "name": LSTB_NAMEN[f], "bescheinigung": w[f], "summe": None, "diff": None,
                               "abweichung": False, "aus": FELD_NAMEN[f]} for f in LSTB_FELDER if f in w]}
    vergleich = []
    abweichung = False
    for f in LSTB_FELDER:
        if f not in w:
            continue
        quelle_feld = "steuer_brutto" if f == "brutto" and "steuer_brutto" in summe else f
        s = summe.get(quelle_feld)
        diff = r2(w[f] - s) if s is not None else None
        weicht = diff is not None and abs(diff) > TOLERANZ_EUR
        abweichung = abweichung or weicht
        vergleich.append({"feld": f, "name": LSTB_NAMEN[f], "bescheinigung": w[f], "summe": s, "diff": diff,
                          "abweichung": weicht, "aus": FELD_NAMEN[quelle_feld]})
    status = "leer" if not vergleich else ("abweichung" if abweichung else "passt")
    if status == "abweichung" and jahr in e["lstb_ok"]:
        status = "gesehen"
    return {"status": status, "id": d["id"], "url": d.get("url"), "titel": d.get("titel"), "vergleich": vergleich}


def _jahreswerte_pruefen(jahr: str, monat_zeile: dict[str, dict[str, Any]], e: dict[str, Any], start: str
                         ) -> dict[str, Any] | None:
    """Kumulierte Jahreswerte auf den Abrechnungen mit der Summe der Monate vergleichen – nur, wenn alle Monate ab
    Januar (bzw. ab Beginn der Beschäftigung) da sind."""
    erster = f"{jahr}-01"
    if start and start > erster:
        if not (e["beginn"] and e["beginn"][:4] == jahr):
            return None
        erster = start
    summe: dict[str, float] = {}
    for m in monate_zwischen(erster, f"{jahr}-12"):
        z = monat_zeile.get(m)
        if not z or not z["gezaehlt"]:
            if in_pause(m, e.get("pausen") or []):
                continue  # Pause (ab 1.9.0): kein Gehalt – die Jahreswerte laufen ohne diesen Monat weiter
            if any(mm > m and mm[:4] == jahr for mm in monat_zeile):
                return None  # Lücke vor späteren Monaten: das meldet schon „fehlt“
            break
        for d in z["gezaehlt"]:
            for f, v in (d.get("werte") or {}).items():
                summe[f] = r2(summe.get(f, 0.0) + v)
        for d in z["gezaehlt"]:
            j = d.get("jahr") or {}
            abw = [f for f in ("steuer_brutto", "brutto", "lohnsteuer", "kirchensteuer", "soli", "kv", "rv", "av", "pv")
                   if isinstance(j.get(f), (int, float)) and f in summe and abs(j[f] - summe[f]) > TOLERANZ_EUR]
            if abw and m not in e["monate_ok"]:
                return {"status": "abweichung", "monat": m, "felder": [FELD_NAMEN[f] for f in abw],
                        "dokument": d["id"]}
    return {"status": "passt"} if summe else None


# ---------------------------------------------------------------- Hinweise und Entscheidungen

HOCHLADEN = {"key": "hochladen", "name": "Hochladen", "icon": "mdi:file-upload-outline", "art": "hochladen",
             "haupt": True}


def _abrechnungen_felder(dokumente: list[dict[str, Any]], gutschriften: list[dict[str, Any]] | None = None, *,
                         mit_details: bool = True) -> dict[str, Any]:
    """Ab 1.6.0: Was der peBs Assistent unter einem Eintrag zeigt – die (neueste) Abrechnung des Monats als
    `paperless_id` („Dokument anzeigen“), bei mehreren jede in einer Zeile der Details (ab Assistent 1.52.0 je Zeile
    anzuzeigen), dazu Gutschriften auf dem Konto mit ihrem Buchungstext."""
    docs = [d for d in dokumente if d.get("art") != "ignorieren" and d.get("id")]
    aus: dict[str, Any] = {"paperless_id": docs[-1]["id"]} if docs else {}
    zeilen: list[dict[str, Any]] = []
    if mit_details and (len(docs) > 1 or gutschriften):
        for d in docs:
            w = d.get("werte") or {}
            zeilen.append({"id": f"dok:{d['id']}", "datum": str(d.get("datum") or "")[:10],
                           "titel": d.get("titel") or "Gehaltsabrechnung", "paperless_id": d["id"],
                           "angaben": [[FELD_NAMEN[f], _euro(w[f])] for f in ("brutto", "netto", "auszahlung")
                                       if isinstance(w.get(f), (int, float))]})
    for g in gutschriften or []:
        zeilen.append({"id": f"gut:{g.get('datum')}:{g.get('betrag')}", "datum": str(g.get("datum") or "")[:10],
                       "titel": "Gutschrift auf dem Konto", "betrag": g.get("betrag"), "text": g.get("zweck") or "",
                       "angaben": [["Von", g.get("gegenpartei") or ""], ["Konto", g.get("konto") or ""]]})
    # ab 1.11.0 (peBs-Verbund): Bezüge für „Dazu in anderen Integrationen“ im peBs Assistenten (ab 1.73.0) – die
    # Gutschriften auf dem Konto (zugeordnete und abweichende); das Dokument kennt der Assistent über paperless_id
    bez = [f"buchung:{x['id']}" for x in [(d.get("konto") or {}) for d in docs] + list(gutschriften or [])
           if isinstance(x, dict) and x.get("id")]
    if bez:
        aus["bezuege"] = list(dict.fromkeys(bez))[:12]
    if zeilen:
        aus["details"] = zeilen
        aus["details_titel"] = " und ".join(x for x in (
            f"{len(docs)} Abrechnungen" if len(docs) > 1 else "",
            ("Gutschrift" if len(gutschriften or []) == 1 else f"{len(gutschriften or [])} Gutschriften")
            if gutschriften else "") if x) or "Details"
    return aus


def _nachbarn(ag: str, zeilen: list[dict[str, Any]], *, monat: str = "", jahr: str = "",
              gutschriften: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Ab 1.24.1: Was es zu etwas Fehlendem gibt (Regel vom 2.1.2027: Jede Frage bringt alles zum Beantworten mit) – bei einem
    Monat die Abrechnung davor und danach und die Gutschrift, bei einer Jahresbescheinigung alle Abrechnungen des Jahres."""
    mit = []
    for z in sorted((z for z in zeilen if z["ag"] == ag), key=lambda z: z["monat"]):
        docs = [d for d in z.get("dokumente") or [] if d.get("art") != "ignorieren" and d.get("id")]
        if docs:
            mit.append((z["monat"], docs))
    if jahr:
        mit = [x for x in mit if x[0][:4] == str(jahr)][::-1]
    else:
        mit = [*[x for x in mit if x[0] < monat][-1:], *[x for x in mit if x[0] > monat][:1]]
    zeilen_d = [{"id": f"dok:{d['id']}", "datum": str(d.get("datum") or "")[:10], "titel": f"Gehaltsabrechnung {monat_name(m)}",
                 "text": d.get("titel") or "", "paperless_id": d["id"],
                 "angaben": [[FELD_NAMEN[f], _euro((d.get("werte") or {})[f])] for f in ("brutto", "netto", "auszahlung")
                             if isinstance((d.get("werte") or {}).get(f), (int, float))]} for m, docs in mit for d in docs]
    gut = _abrechnungen_felder([], gutschriften or [])
    alle = [*zeilen_d, *(gut.get("details") or [])]
    if not alle:
        return {"tabelle_titel": "Was bekannt ist", "tabelle": [
            {"name": "Abrechnungen dazu", "wert": "keine vorhanden"}, {"name": "Gutschrift auf dem Konto", "wert": "keine gefunden"}]}
    teile = [f"Abrechnungen {jahr}" if jahr else "Abrechnung davor und danach" if len(mit) > 1 else "Nächste vorhandene Abrechnung"
             if mit else "", "Gutschrift auf dem Konto" if gut.get("details") else ""]
    return {"details": alle, "details_titel": " und ".join(x for x in teile if x),
            **({"bezuege": gut["bezuege"]} if gut.get("bezuege") else {})}


LEER_GRUND = "Kein Text in Paperless (Scan ohne Texterkennung oder PDF mit Passwort?)."


def _loeschen_knopf(d: dict[str, Any], monat: bool = True) -> list[dict[str, Any]]:
    """Ab 1.7.0: „Dokument überall löschen“ – über peBs Assistent (ab 1.54.0, Dienst ueberall_loeschen). Die Karte des
    Assistenten fragt vorher nach (frage); erst nach „Ja“ kommt assistent_entscheiden mit aktion loeschen."""
    folge = " Fehlt der Monat danach, steht er unter „Fehlende Gehaltsabrechnungen“." if monat else ""
    return [{"key": "loeschen", "name": "Dokument überall löschen", "icon": "mdi:delete-outline",
             "frage": f"„{_was(d)}“ überall löschen? Das Dokument kommt in Paperless in den Papierkorb (dort "
                      "wiederherstellbar) und verschwindet im peBs Assistenten samt der Datei, die er in Synology Drive "
                      f"abgelegt hat.{folge}"}]


def _konto_mit_vorschlag(z: dict[str, Any], k: dict[str, Any], wirk: dict[str, dict[str, Any]],
                         lesen: dict[str, Any], heute: date) -> dict[str, Any] | None:
    """Ab 1.11.1: Die Gutschrift eines Monats weicht ab, und ein offener Vorschlag von Claude („Von Claude gelesen“)
    ändert bei einer Abrechnung ohne passende Gutschrift den Betrag, der mit dem Konto verglichen wird (Auszahlung,
    sonst Netto)? Dann war meist nur falsch gelesen: „Gutschrift weicht ab“ wartet, bis der Vorschlag entschieden ist,
    und der Vorschlag sagt, ob Claudes Wert zur Gutschrift passt. Zurück: der Abgleich mit Claudes Werten oder None."""
    for dk in z.get("dokumente") or []:
        d = wirk.get(str(dk.get("id")))
        if not d or not d.get("zaehlt") or d.get("konto"):
            continue
        stand = lesen.get(str(d["id"])) or {}
        if not _vorschlag_offen(stand):
            continue
        w = d.get("werte") or {}
        neu_w = {**w, **{f["key"]: f["wert"] for f in vorschlag_felder(d, stand, heute)
                         if f["key"] in FELDER and isinstance(f.get("wert"), (int, float))}}
        alt, neu = _betrag_fuer_konto(w), _betrag_fuer_konto(neu_w)
        if neu is None or (alt is not None and abs(neu - alt) < 0.005):
            continue
        erwartet = r2(float(k.get("erwartet") or 0) - (alt or 0) + neu)
        return {"pid": str(d["id"]), "monat": z["monat"], "datum": k["datum"], "betrag": k["betrag"],
                "bisher": alt, "bisher_feld": "auszahlung" if isinstance(w.get("auszahlung"), (int, float)) else "netto",
                "feld": "auszahlung" if isinstance(neu_w.get("auszahlung"), (int, float)) else "netto",
                "erwartet": erwartet, "diff": r2(k["betrag"] - erwartet), "passt": abs(k["betrag"] - erwartet) <= 0.01,
                "bezuege": [f"buchung:{b['id']}" for b in k.get("buchungen") or [] if b.get("id")]}
    return None


def _konto_vorschlag_text(kv: dict[str, Any]) -> str:
    """Ab 1.11.1: Zeile „Konto:“ unter „Von Claude gelesen“ – passt Claudes Wert zur Gutschrift, die bisher abwich?"""
    m = monat_name(kv["monat"])
    gut = f"Die Gutschrift vom {_datum_de(kv['datum'])} über {_euro(kv['betrag'])}"
    if kv["passt"]:
        bisher = (f"{_euro(kv['bisher'])} als {FELD_NAMEN[kv['bisher_feld']]} gelesen war" if kv.get("bisher") is not None
                  else "kein Betrag gelesen war")
        return (f"Konto: {gut} passt genau zu Claudes {FELD_NAMEN[kv['feld']]}. „Gutschrift {m} weicht ab“ kam nur "
                f"daher, dass bisher {bisher} – mit „Übernehmen“ ist das erledigt.")
    return (f"Konto: {gut} weicht auch von Claudes Werten ab (laut Claude {_euro(kv['erwartet'])}, "
            f"{'+' if kv['diff'] > 0 else ''}{_euro(kv['diff'])}). Nach „Übernehmen“ oder „Verwerfen“ steht "
            f"„Gutschrift {m} weicht ab“ wieder zur Entscheidung.")


def _offene(arbeitgeber: list[dict[str, Any]], zeilen: list[dict[str, Any]], summen: dict[str, Any],
            ohne_monat: list[dict[str, Any]], wirksam: list[dict[str, Any]], heute: date,
            lesen: dict[str, Any] | None = None, einst: dict[str, Any] | None = None) -> dict[str, Any]:
    lesen = lesen or {}
    da = bool((einst or {}).get("lesen_da", True))  # peBs Assistent mit „Werte lesen“ ist da (ab 1.4.0)
    loeschen_da = bool((einst or {}).get("loeschen_da"))  # peBs Assistent kann überall löschen (ab 1.54.0)
    namen = {a["key"]: a["name"] for a in arbeitgeber}
    aus = {a["key"] for a in arbeitgeber if a["aus"]}
    fehlt: list[dict[str, Any]] = []
    pruefen: list[dict[str, Any]] = []
    verworfen_f: list[dict[str, Any]] = []
    verworfen_p: list[dict[str, Any]] = []
    hinweise: list[dict[str, Any]] = []
    wirk = {str(d.get("id")): d for d in wirksam}
    konto_vorschlag: dict[str, dict[str, Any]] = {}  # ab 1.11.1: Paperless-Kennung → Abgleich mit Claudes Werten
    konto_wartet = {"passt": 0, "weicht": 0}  # ab 1.11.1: Anzahlen für Karte und Diagnose
    for z in sorted(zeilen, key=lambda z: z["monat"], reverse=True):
        if z["ag"] in aus:
            continue
        name = namen.get(z["ag"], z["ag"])
        m = z["monat"]
        if z["status"] == "fehlt":
            k = z.get("konto") or {}
            gut = f"Laut Konto kam am {_datum_de(k['datum'])} eine Gutschrift über {_euro(k['betrag'])}." \
                if k.get("status") == "gutschrift" else ""
            fehlt.append({"id": f"f:{z['ag']}:{m}", "datum": monatsende(m).isoformat(),
                          "titel": f"Gehaltsabrechnung {monat_name(m)}", "unter": f"{name} · fehlt",
                          **_nachbarn(z["ag"], zeilen, monat=m, gutschriften=k.get("buchungen") or []),
                          "hinweis": " ".join(x for x in (gut, "Hochladen – oder sagen, dass es für diesen Monat keine "
                                                              "gibt (z. B. Elternzeit, unbezahlter Urlaub).") if x),
                          "aktionen": [HOCHLADEN,
                                       {"key": "ohne", "name": "Gibt es nicht", "icon": "mdi:calendar-remove-outline"},
                                       {"key": "ende", "name": "Beschäftigung endete vorher",
                                        "icon": "mdi:briefcase-off-outline",
                                        "frage": f"Ende bei {name} auf {monat_name(monat_plus(m, -1))} setzen? Spätere "
                                                 "Monate werden dann nicht mehr erwartet."}]})
        elif z["status"] == "ohne":
            verworfen_f.append({"id": f"f:{z['ag']}:{m}", "datum": monatsende(m).isoformat(),
                                "titel": f"Gehaltsabrechnung {monat_name(m)}", "unter": f"{name} · gibt es nicht",
                                "aktionen": [{"key": "wiederherstellen", "name": "Doch erwarten", "icon": "mdi:restore",
                                              "haupt": True}]})
        if z.get("zustand") == "mehrdeutig":
            docs = [d for d in z["dokumente"] if d.get("art") != "ignorieren"]
            pruefen.append({"id": f"m:{z['ag']}:{m}", "datum": monatsende(m).isoformat(),
                            "titel": f"{len(docs)} Abrechnungen für {monat_name(m)}", "unter": name,
                            **_abrechnungen_felder(docs),
                            "hinweis": "Die Beträge sind verschieden. Ist die neuere eine Korrektur (ersetzt die "
                                       "ältere) oder eine Sonderzahlung (zählt dazu)? Bis dahin zählt nur die neuere.",
                            "aktionen": [{"key": "korrektur", "name": "Neuere ersetzt die ältere",
                                          "icon": "mdi:file-replace-outline", "haupt": True},
                                         {"key": "sonder", "name": "Beide zählen (Sonderzahlung)",
                                          "icon": "mdi:file-plus-outline"}]})
        k = z.get("konto") or {}
        # ab 1.11.1: Ändert ein offener Vorschlag von Claude den verglichenen Betrag, wartet „weicht ab“ auf ihn
        kv = _konto_mit_vorschlag(z, k, wirk, lesen, heute) if k.get("status") == "abweichung" else None
        if kv:
            konto_vorschlag[kv["pid"]] = kv
        elif k.get("status") == "abweichung":
            pruefen.append({"id": f"k:{z['ag']}:{m}", "datum": k["datum"], "titel": f"Gutschrift {monat_name(m)} weicht ab",
                            "unter": name, "betrag": k["betrag"],
                            **_abrechnungen_felder(z["dokumente"], k.get("buchungen") or []),
                            "hinweis": f"Auf dem Konto {_euro(k['betrag'])}, laut Abrechnung {_euro(k.get('erwartet'))} "
                                       f"({'+' if (k.get('diff') or 0) > 0 else ''}{_euro(k.get('diff'))}). Passt das so "
                                       "(z. B. Vorschuss, Pfändung, Erstattung), oder stimmt eine Abrechnung nicht?",
                            "aktionen": [{"key": "passt", "name": "Passt so", "icon": "mdi:check", "haupt": True}]})
    for a in arbeitgeber:
        if a["aus"]:
            continue
        if a.get("ende_vermutet"):
            m = a["ende_vermutet"]
            letzte = next((z for z in zeilen if z["ag"] == a["key"] and z["monat"] == m), None)
            # nach einer Pause (ab 1.9.0): endete die Beschäftigung schon vor der Pause
            wirksam_ende = _ende_mit_pausen(m, a.get("pausen") or [])[0]
            bisher = (f"Nach der Pause bis {monat_name(m)} kam weder eine Abrechnung noch eine Gutschrift."
                      if a.get("ende_nach_pause") else
                      f"Die letzte Abrechnung ist von {monat_name(m)}; danach kam auch keine Gutschrift.")
            pruefen.append({"id": f"e:{a['key']}", "datum": monatsende(m).isoformat(),
                            "titel": f"{a['name']}: seit {monat_name(monat_plus(m, 1))} keine Abrechnung",
                            "unter": "Beschäftigung beendet?",
                            **_abrechnungen_felder(letzte["dokumente"] if letzte else [], mit_details=False),
                            "hinweis": f"{bisher} Ist die Beschäftigung beendet? Sonst fehlen die Monate seitdem.",
                            "aktionen": [{"key": "ende", "name": f"Ja – Ende {monat_name(wirksam_ende)}",
                                          "icon": "mdi:briefcase-off-outline", "haupt": True},
                                         {"key": "weiter", "name": "Nein, läuft weiter", "icon": "mdi:briefcase-outline"}]})
        for j, s in sorted((summen.get(a["key"]) or {}).items(), reverse=True):
            lv = s.get("lstb") or {}
            if lv.get("status") == "fehlt":
                fehlt.append({"id": f"l:{a['key']}:{j}", "datum": f"{int(j) + 1}-02-28",
                              "titel": f"Lohnsteuerbescheinigung {j}", "unter": f"{a['name']} · fehlt",
                              **_nachbarn(a["key"], zeilen, jahr=str(j)),
                              "hinweis": "Kommt bis Ende Februar vom Arbeitgeber (Ausdruck der elektronischen "
                                         "Lohnsteuerbescheinigung). Damit lassen sich die Jahressummen prüfen.",
                              "aktionen": [HOCHLADEN, {"key": "ohne", "name": "Gibt es nicht",
                                                       "icon": "mdi:file-remove-outline"}]})
            elif lv.get("status") == "ohne":
                verworfen_f.append({"id": f"l:{a['key']}:{j}", "titel": f"Lohnsteuerbescheinigung {j}",
                                    "unter": f"{a['name']} · gibt es nicht",
                                    "aktionen": [{"key": "wiederherstellen", "name": "Doch erwarten",
                                                  "icon": "mdi:restore", "haupt": True}]})
            elif lv.get("status") == "abweichung":
                felder = [v["name"] for v in lv.get("vergleich") or [] if v["abweichung"]]
                pruefen.append({"id": f"j:{a['key']}:{j}", "datum": f"{int(j) + 1}-02-28",
                                "titel": f"Lohnsteuerbescheinigung {j} passt nicht zur Summe", "unter": a["name"],
                                "paperless_id": lv.get("id"),
                                "hinweis": f"Abweichung bei: {', '.join(felder)}. Meist fehlt eine Abrechnung, eine "
                                           "Korrektur ist nicht da oder ein Wert wurde falsch gelesen – im Tab „Gehalt“ "
                                           "stehen die Zahlen nebeneinander.",
                                "aktionen": [{"key": "passt", "name": "Gesehen", "icon": "mdi:eye-check-outline",
                                              "haupt": True}]})
            jw = s.get("jahreswerte") or {}
            if jw.get("status") == "abweichung":
                hinweise.append({"art": "jahreswerte", "ag": a["key"], "jahr": j, "monat": jw["monat"],
                                 "text": f"{a['name']}: Die Jahreswerte auf der Abrechnung {monat_name(jw['monat'])} "
                                         f"({', '.join(jw['felder'])}) passen nicht zur Summe der Monate – fehlt davor "
                                         "eine Abrechnung, oder wurde ein Monat korrigiert?"})
    for d in ohne_monat:
        if d.get("art") == "ignorieren":
            continue
        pruefen.append({"id": f"d:{d['id']}:monat", "datum": str(d.get("datum") or "")[:10] or None,
                        "titel": f"Monat fehlt: {d.get('titel') or 'Gehaltsabrechnung'}", "unter": "Abrechnungsmonat?",
                        "paperless_id": d["id"],
                        **({"hinweis": LEER_GRUND} if d.get("leer") else {}),
                        "felder": [{"key": "monat", "name": "Abrechnungsmonat (JJJJ-MM)", "typ": "text", "pflicht": True,
                                    "wert": ""}],
                        "aktionen": [{"key": "monat", "name": "Monat speichern", "icon": "mdi:calendar-check",
                                      "formular": True, "haupt": True},
                                     {"key": "ignorieren", "name": "Keine Gehaltsabrechnung",
                                      "icon": "mdi:file-hidden"},
                                     # nicht lesbar (ab 1.7.0): auch hier überall löschen
                                     *(_loeschen_knopf(d, monat=False) if loeschen_da and d.get("leer") else [])]})
    for d in wirksam:
        if d.get("doc_art") != "abrechnung" or d.get("art") == "ignorieren" or not monat_ok(d.get("monat")):
            if d.get("art") == "ignorieren" and d.get("art_hand"):
                verworfen_p.append({"id": f"d:{d['id']}:ignoriert", "titel": d.get("titel") or "Dokument",
                                    "unter": "zählt nicht", "paperless_id": d["id"],
                                    "aktionen": [{"key": "wiederherstellen", "name": "Wieder zählen",
                                                  "icon": "mdi:restore", "haupt": True}]})
            continue
        w = d.get("werte") or {}
        if d.get("monat_quelle") == "datum":
            pruefen.append({"id": f"d:{d['id']}:monat", "datum": str(d.get("datum") or "")[:10] or None,
                            "titel": f"Monat geschätzt: {monat_name(d['monat'])}", "unter": d.get("titel") or "",
                            "paperless_id": d["id"],
                            "hinweis": "Im Text stand kein Abrechnungsmonat – genommen ist das Datum aus Paperless.",
                            "felder": [{"key": "monat", "name": "Abrechnungsmonat (JJJJ-MM)", "typ": "text",
                                        "pflicht": True, "wert": d["monat"]}],
                            "aktionen": [{"key": "monat", "name": "Monat speichern", "icon": "mdi:calendar-check",
                                          "formular": True, "haupt": True}]})
        stand = lesen.get(str(d["id"])) or {}
        if not any(f in w for f in ("brutto", "steuer_brutto", "netto", "auszahlung")) and not _vorschlag_offen(stand):
            if d.get("ohne_werte"):  # ab 1.7.0: „Ignorieren“ – zählt ohne Beträge, steht nur noch unter „Verworfen“
                verworfen_p.append({"id": f"d:{d['id']}:werte", "datum": str(d.get("datum") or "")[:10] or None,
                                    "titel": f"Beträge nicht lesbar: {monat_name(d['monat'])}",
                                    "unter": "ignoriert – zählt ohne Beträge", "paperless_id": d["id"],
                                    "aktionen": [{"key": "wieder_fragen", "name": "Wieder fragen", "icon": "mdi:restore",
                                                  "haupt": True}]})
                continue
            grund = LEER_GRUND if d.get("leer") else "Die Beträge ließen sich nicht lesen – bitte eintragen."
            pruefen.append({"id": f"d:{d['id']}:werte", "datum": str(d.get("datum") or "")[:10] or None,
                            "titel": f"Beträge nicht lesbar: {monat_name(d['monat'])}", "unter": namen.get(d["ag"], ""),
                            "paperless_id": d["id"],
                            "hinweis": " ".join(x for x in (grund, _lesen_hinweis(stand)) if x),
                            "felder": [{"key": f, "name": FELD_NAMEN[f], "typ": "zahl", "einheit": "€", "schritt": 0.01,
                                        "pflicht": f == "brutto"} for f in ("brutto", "netto", "auszahlung")],
                            "aktionen": [{"key": "werte", "name": "Speichern", "icon": "mdi:content-save-outline",
                                          "formular": True, "haupt": True},
                                         *_lesen_knopf(stand, da),
                                         {"key": "ohne_werte", "name": "Ignorieren (ohne Beträge)",
                                          "icon": "mdi:eye-off-outline"},
                                         {"key": "ignorieren", "name": "Keine Gehaltsabrechnung",
                                          "icon": "mdi:file-hidden"},
                                         *(_loeschen_knopf(d) if loeschen_da else [])]})
    for d in wirksam:
        kandidaten = [k for k in d.get("ag_unklar") or [] if k in namen and k != d.get("ag")]
        if not kandidaten or d.get("art") == "ignorieren":
            continue
        lstb = d.get("doc_art") == "lstb"
        was = (f"Lohnsteuerbescheinigung {d.get('jahr') or ''}".strip() if lstb else
               f"Gehaltsabrechnung {monat_name(d['monat'])}" if monat_ok(d.get("monat")) else d.get("titel") or "Dokument")
        pruefen.append({"id": f"d:{d['id']}:arbeitgeber", "datum": str(d.get("datum") or "")[:10] or None,
                        "titel": f"Arbeitgeber? {was}", "unter": d.get("titel") or "", "paperless_id": d["id"],
                        "hinweis": "In Paperless steht nur ein allgemeiner Korrespondent, und die Gehaltseingänge im "
                                   "Konto kommen von mehreren Arbeitgebern – zu welchem gehört das Dokument?",
                        "aktionen": [*({"key": f"ag={k}", "name": namen[k], "icon": "mdi:office-building-outline"}
                                       for k in kandidaten),
                                     {"key": "ignorieren", "icon": "mdi:file-hidden",
                                      "name": "Keine Lohnsteuerbescheinigung" if lstb else "Keine Gehaltsabrechnung"}]})
    # Von Claude gelesen (ab 1.4.0): Vorschlag mit den Werten, die fehlen oder anders gelesen waren
    vorschlaege = 0
    for d in wirksam:
        stand = lesen.get(str(d["id"])) or {}
        if not _vorschlag_offen(stand) or d.get("art") == "ignorieren" or \
                d.get("doc_art") not in ("abrechnung", "lstb"):
            continue
        felder = vorschlag_felder(d, stand, heute)
        if not felder:
            continue
        vorschlaege += 1
        eintrag = _vorschlag_eintrag(d, stand, felder, namen)
        if kv := konto_vorschlag.get(str(d["id"])):  # ab 1.11.1: passt Claudes Wert zur abweichenden Gutschrift?
            eintrag["hinweis"] += "\n" + _konto_vorschlag_text(kv)
            if kv["bezuege"]:
                eintrag["bezuege"] = kv["bezuege"]
            konto_wartet["passt" if kv["passt"] else "weicht"] += 1
        pruefen.append(eintrag)
    for d in wirksam:
        if d.get("doc_art") == "lstb" and not d.get("jahr") and d.get("art") != "ignorieren":
            pruefen.append({"id": f"d:{d['id']}:jahr", "titel": f"Jahr fehlt: {d.get('titel') or 'Bescheinigung'}",
                            "unter": "Lohnsteuerbescheinigung", "paperless_id": d["id"],
                            "felder": [{"key": "jahr", "name": "Jahr", "typ": "zahl", "pflicht": True,
                                        "min": 1990, "max": heute.year, "schritt": 1}],
                            "aktionen": [{"key": "jahr", "name": "Speichern", "icon": "mdi:calendar-check",
                                          "formular": True, "haupt": True}]})
    gruppen = [
        {"key": "fehlt", "titel": "Fehlende Gehaltsabrechnungen", "icon": "mdi:file-alert-outline",
         "text": "Monate ohne Gehaltsabrechnung (von Beginn bis heute je Arbeitgeber, mit Nachfrist nach Monatsende) und "
                 "fehlende Lohnsteuerbescheinigungen. „Hochladen“ legt die Datei hier im Assistenten ab – nach der "
                 "Texterkennung zählt sie im Tab „Gehalt“ mit.",
         "leer": "Alle Gehaltsabrechnungen sind da.", "eintraege": fehlt, "verworfen": verworfen_f},
        {"key": "pruefen", "titel": "Gehaltsabrechnungen prüfen", "icon": "mdi:file-search-outline",
         "text": "Was sich beim Einlesen nicht sicher klären ließ: zwei Abrechnungen in einem Monat, geschätzter Monat, "
                 "nicht lesbare Beträge, Gutschrift weicht ab, Lohnsteuerbescheinigung passt nicht zur Summe. „Dokument "
                 "anzeigen“ zeigt die Abrechnung bzw. Bescheinigung im Eintrag – bei einer abweichenden Gutschrift die "
                 "Abrechnung des Monats, darunter die Gutschrift mit ihrem Buchungstext; bei zwei Abrechnungen in einem "
                 "Monat jede in ihrer Zeile.\n"
                 "„Von Claude gelesen“: Claude hat einen Scan angesehen. Im Eintrag steht als kleine Tabelle alles, "
                 "was Claude gelesen hat, rechts daneben, was bisher galt – fett, was neu oder anders ist, grau, was "
                 "bleibt (gleich gelesen, von Hand eingetragen oder steht nicht drauf), orange mit ⚠, wo Claude "
                 "unsicher war. Mit „Dokument anzeigen“ vergleichen. „Übernehmen“ speichert die fetten Werte (zurück "
                 "in der Karte mit „Wie gelesen“), „Ändern“ öffnet sie als Felder zum Korrigieren und Speichern, "
                 "„Neu lesen lassen“ schickt den Scan noch einmal an Claude, „Verwerfen“ lässt alles, wie es ist. "
                 "Weicht die Gutschrift des Monats ab und ändert der Vorschlag den verglichenen Betrag (Auszahlung, "
                 "sonst Netto), steht „Gutschrift weicht ab“ erst nach der Entscheidung wieder da – meist war nur "
                 "falsch gelesen; unter „Konto:“ steht im Vorschlag, ob Claudes Wert zur Gutschrift passt.\n"
                 "„Beträge nicht lesbar“ – „Speichern“: Brutto, Netto und Auszahlung selbst eintragen. „Ignorieren "
                 "(ohne Beträge)“: Der Monat zählt als da, nur fehlen seine Beträge in den Summen; die Frage kommt "
                 "nicht wieder (zurückholen unter „Verworfen“ mit „Wieder fragen“). „Keine Gehaltsabrechnung“: Das "
                 "Dokument zählt gar nicht.\n"
                 "„Dokument überall löschen“ (bei nicht lesbaren Dokumenten): Nach einer Rückfrage kommt es in "
                 "Paperless in den Papierkorb (dort wiederherstellbar) und verschwindet im peBs Assistenten samt der "
                 "Datei, die er in Synology Drive abgelegt hat. Fehlt der Monat danach, steht er unter „Fehlende "
                 "Gehaltsabrechnungen“ – dort lässt sich eine lesbare Fassung hochladen.\n"
                 "Ein PDF mit Passwort können weder Paperless noch Claude lesen. Ist das Passwort im peBs Assistenten "
                 "hinterlegt (Einstellungen → „PDFs mit Passwort“, ab Assistent 1.57.0), entsperrt er neue "
                 "Abrechnungen beim Hochladen selbst; bei einer schon abgelegten steht unter „Dokument anzeigen“ "
                 "„Entsperren und neu einlesen“ – die Fassung ohne Passwort ersetzt die alte, danach werden die "
                 "Beträge gelesen. Sonst: Beträge selbst eintragen (im neuen Fenster fragt der Browser meist nach dem "
                 "Passwort) oder ignorieren.",
         "leer": "Nichts zu prüfen.", "eintraege": pruefen, "verworfen": verworfen_p},
    ]
    gruppen.append(person_gruppe(arbeitgeber, wirksam))  # ab 1.22.0, mit den Dokumenten ab 1.23.0
    return {"fehlt": len(fehlt), "pruefen": len(pruefen), "entscheidungen": gruppen, "hinweise": hinweise,
            "vorschlaege": vorschlaege, "konto_wartet": konto_wartet}


def _person_erkannt(hand: str, docs: list[dict[str, Any]]) -> dict[str, Any]:
    """Ab 1.24.0 (Nutzer, 2.1.2027: „wenn da der Name drauf steht, warum fragst du mich da und guckst nicht selbst?“):
    Steht auf den Dokumenten eines Arbeitgebers genau eine Person aus dem Haushalt, gilt sie ohne Frage. Von Hand
    Eingetragenes geht vor. Mehrere Namen → `person_namen` für die Frage."""
    if hand:
        return {"person": hand, "person_auto": False, "person_namen": []}
    namen = sorted({n for d in docs if d.get("art") != "ignorieren" for n in d.get("personen") or []}, key=str.casefold)
    if len(namen) == 1:
        return {"person": namen[0], "person_auto": True, "person_namen": namen}
    return {"person": "", "person_auto": False, "person_namen": namen}


PERSON_GRUPPE = "person"
PERSON_REST = "rest"  # Zeile „Weitere N Dokumente“ – der Kern ergänzt den Sprung in den Tab „Gehalt“
PERSON_ZEILEN = 8  # so viele Dokumente stehen einzeln im Eintrag


def _person_dokumente(key: str, wirksam: list[dict[str, Any]]) -> dict[str, Any]:
    """Ab 1.23.0: die Dokumente zur Frage „Wessen Abrechnungen sind das?“ – jedes mit eigener `paperless_id`
    („Dokument anzeigen“ je Zeile), das neueste auch am Eintrag (steht mit offenem Formular über dem Feld). Sind es
    mehr als PERSON_ZEILEN, die neuesten und das älteste, der Rest als eine Zeile."""
    docs: list[tuple[str, str, dict[str, Any]]] = []
    for d in wirksam:
        if d.get("ag") != key or d.get("art") == "ignorieren" or not d.get("id"):
            continue
        if d.get("doc_art") == "abrechnung" and monat_ok(d.get("monat")):
            docs.append((d["monat"], f"Gehaltsabrechnung {monat_name(d['monat'])}", d))
        elif d.get("doc_art") == "lstb":
            jahr = d.get("jahr")
            docs.append((f"{jahr}-13" if jahr else "", f"Lohnsteuerbescheinigung {jahr or '(Jahr unklar)'}", d))
    if not docs:
        return {}
    docs.sort(key=lambda x: (x[0], str(x[2].get("datum") or ""), int(x[2]["id"])), reverse=True)
    gezeigt = docs if len(docs) <= PERSON_ZEILEN else [*docs[:PERSON_ZEILEN - 1], docs[-1]]
    zeilen: list[dict[str, Any]] = []
    for _, titel, d in gezeigt:
        w = d.get("werte") or {}
        zeilen.append({"id": f"dok:{d['id']}", "datum": str(d.get("datum") or "")[:10], "titel": titel,
                       "text": d.get("titel") or "", "paperless_id": d["id"],
                       "angaben": [[FELD_NAMEN[f], _euro(w[f])] for f in ("brutto", "netto", "auszahlung")
                                   if isinstance(w.get(f), (int, float))]})
    rest = len(docs) - len(gezeigt)
    if rest:
        zeilen.append({"id": PERSON_REST, "titel": f"Weitere {rest} Dokumente dazwischen" if rest != 1
                       else "Ein weiteres Dokument dazwischen",
                       "text": "Oben stehen die neuesten und das älteste; alle stehen im Tab „Gehalt“."})
    titel = "1 Dokument" if len(docs) == 1 else f"{len(docs)} Dokumente – neueste zuerst"
    return {"paperless_id": docs[0][2]["id"], "details": zeilen, "details_titel": titel}


def person_gruppe(arbeitgeber: list[dict[str, Any]], wirksam: list[dict[str, Any]]) -> dict[str, Any]:
    """Ab 1.22.0 (Wunsch des Nutzers vom 1.1.2027: „Für wen?“ überall im Persönlichen Assistenten, wo es Sinn macht):
    einmal je Arbeitgeber (bzw. je Reihe bei zwei Personalnummern) „Wessen Abrechnungen sind das?“ – solange im
    Zahnrad keine Person eingetragen ist. Nur Arbeitgeber mit Dokumenten, nicht ausgeblendete. Ab 1.23.0 stehen die
    Dokumente selbst im Eintrag (`_person_dokumente`) – ohne sie ließ sich die Frage nicht beantworten."""
    eintraege, verworfen = [], []
    for a in arbeitgeber:
        if a.get("person") or a.get("aus") or not (a.get("anzahl") or a.get("lstb")):
            continue
        teile = []
        if a.get("anzahl"):
            teile.append(f"{a['anzahl']} Abrechnung{'en' if a['anzahl'] != 1 else ''}")
        if a.get("lstb"):
            teile.append(f"{a['lstb']} Lohnsteuerbescheinigung{'en' if a['lstb'] != 1 else ''}")
        if a.get("person_egal"):
            verworfen.append({"id": f"p:{a['key']}", "titel": a["name"], "unter": "Person bleibt offen",
                              "aktionen": [{"key": "wiederherstellen", "name": "Wieder fragen", "icon": "mdi:restore"}]})
            continue
        eintraege.append({
            "id": f"p:{a['key']}", "titel": f"{a['name']}: Wessen Abrechnungen sind das?", "unter": " · ".join(teile),
            **_person_dokumente(a["key"], wirksam),
            "hinweis": (f"Auf den Dokumenten stehen mehrere Namen aus dem Haushalt: {', '.join(a['person_namen'])}. "
                        "Wem gehören sie?" if a.get("person_namen") else
                        "Auf keinem der Dokumente ließ sich ein Name aus dem Haushalt lesen (meist ein Scan ohne "
                        "erkannten Text) – deshalb die Frage.")
                       + " Die Person steht danach in der Karte am Arbeitgeber.",
            "felder": [{"key": "person", "name": "Person", "typ": "text", "pflicht": True, "wert": "",
                        "hinweis": "Vorname genügt"}],
            "aktionen": [{"key": "person", "name": "Person eintragen …", "icon": "mdi:account-check-outline",
                          "formular": True, "haupt": True},
                         {"key": "egal", "name": "Nicht mehr fragen", "icon": "mdi:close"}]})
    return {"key": PERSON_GRUPPE, "titel": "Gehalt: Wessen Abrechnungen sind das?", "icon": "mdi:account-question-outline",
            "text": "Den Namen liest peBs Gehaltsabrechnungen selbst von den Dokumenten und trägt die Person ein. Gefragt wird "
                    "nur, wenn keiner oder mehrere zu finden sind – einmal je Arbeitgeber (bei "
                    "zwei Personalnummern je Reihe).\nDarunter stehen die Dokumente, um die es geht: „Dokument "
                    "anzeigen“ öffnet jedes in seiner Zeile; mit „Person eintragen …“ steht das neueste gleich offen über dem "
                    "Feld.\n„Person eintragen …“ speichert sie am Arbeitgeber; ändern "
                    "lässt sie sich jederzeit in der Karte im Zahnrad des Arbeitgebers. „Nicht mehr fragen“ lässt "
                    "die Person offen (zurückholen unter „Verworfen“ mit „Wieder fragen“).",
            "leer": "Bei allen Arbeitgebern ist die Person eingetragen.", "eintraege": eintraege, "verworfen": verworfen}


def person_entscheiden(sp: dict[str, Any], eid: str, aktion: str, werte: dict[str, Any]) -> dict[str, Any]:
    key = str(eid or "")[2:] if str(eid or "").startswith("p:") else ""
    if not key:
        return {"ok": False, "fehler": "Diesen Eintrag gibt es nicht (mehr)."}
    if aktion == "person":
        person = txt((werte or {}).get("person"), 40)
        if not person:
            return {"ok": False, "fehler": "Bitte die Person eintragen."}
        r = arbeitgeber_setzen(sp, {"key": key, "person": person, "person_egal": False})
        return {"ok": True, "text": f"Eingetragen: {person}."} if r.get("ok") else r
    if aktion in ("egal", "wiederherstellen"):
        r = arbeitgeber_setzen(sp, {"key": key, "person_egal": aktion == "egal"})
        if not r.get("ok"):
            return r
        return {"ok": True, "text": "Wird nicht mehr gefragt." if aktion == "egal" else "Wird wieder gefragt."}
    return {"ok": False, "fehler": "Unbekannte Aktion (person, egal, wiederherstellen)."}


def _datum_de(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}" if len(iso or "") >= 10 else iso


# ---------------------------------------------------------------- Ändern

def korrektur_setzen(sp: dict[str, Any], d: dict[str, Any], zeit: str) -> dict[str, Any]:
    pid = str(d.get("paperless_id") or d.get("id") or "")
    if not pid.isdigit():
        return {"ok": False, "fehler": "Welches Dokument? (paperless_id fehlt)"}
    if d.get("zuruecksetzen"):
        sp["korrekturen"].pop(pid, None)
        return {"ok": True, "text": "Korrekturen entfernt – es gilt wieder, was gelesen wurde."}
    k = dict(sp["korrekturen"].get(pid) or {})
    if "monat" in d:
        m = monat_ok(d.get("monat"))
        if d.get("monat") and not m:
            return {"ok": False, "fehler": "Monat bitte als JJJJ-MM, z. B. 2026-03."}
        if m:
            k["monat"] = m
        else:
            k.pop("monat", None)
    if "art" in d:
        if d.get("art") and d["art"] not in ARTEN:
            return {"ok": False, "fehler": "Unbekannte Art."}
        if d.get("art"):
            k["art"] = d["art"]
        else:
            k.pop("art", None)
    if "arbeitgeber" in d:
        a = txt(d.get("arbeitgeber"), 60)
        if a:
            k["arbeitgeber"] = a
        else:
            k.pop("arbeitgeber", None)
    if "jahr" in d:
        if str(d.get("jahr") or "").isdigit():
            k["jahr"] = int(d["jahr"])
        else:
            k.pop("jahr", None)
    if "ohne_werte" in d:
        if d.get("ohne_werte") is True or str(d.get("ohne_werte")).lower() in ("true", "1", "ja"):
            k["ohne_werte"] = True
        else:
            k.pop("ohne_werte", None)
    if isinstance(d.get("werte"), dict):
        from .lesen import zahl_lesen  # noqa: PLC0415 – vermeidet einen Kreis beim Laden

        werte = dict(k.get("werte") or {})
        for f, v in d["werte"].items():
            if f not in FELDER:
                continue
            if v in ("", None) and d.get("leeren"):
                werte[f] = None
            elif v in ("", None):
                werte.pop(f, None)
            else:
                z = zahl_lesen(v)
                if z is None:
                    return {"ok": False, "fehler": f"{FELD_NAMEN[f]}: bitte eine Zahl, z. B. 1.234,56."}
                werte[f] = z
        if werte:
            k["werte"] = werte
        else:
            k.pop("werte", None)
    if isinstance(d.get("meldung"), dict):  # Meldebescheinigung (ab 1.12.0): Angaben einer Meldung, leer = wie gelesen
        from .lesen import zahl_lesen  # noqa: PLC0415 – vermeidet einen Kreis beim Laden

        roh = d["meldung"]
        nr = str(roh.get("nr") if roh.get("nr") is not None else 0)
        if not nr.isdigit() or int(nr) >= MAX_MELDUNGEN:
            return {"ok": False, "fehler": "Unbekannte Meldung."}
        neu = dict((k.get("meldungen") or {}).get(nr) or {})
        for f in ("grund", "von", "bis", "entgelt"):
            if f not in roh:
                continue
            v = roh[f]
            if v in ("", None):
                neu.pop(f, None)
                continue
            if f == "entgelt":
                if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", str(v).strip()):  # „38.500“: Tausenderpunkt, keine Cent
                    v = str(v).replace(".", "")
                v = zahl_lesen(v)
                if v is None or v < 0:
                    return {"ok": False, "fehler": "Entgelt: bitte eine Zahl, z. B. 38.500."}
            elif f == "grund" and str(v) not in SV_GRUENDE:
                return {"ok": False, "fehler": "Unbekannter Grund der Abgabe."}
            elif f in ("von", "bis") and not _datum(v):
                return {"ok": False, "fehler": "Datum bitte als JJJJ-MM-TT."}
            neu[f] = v
        if neu.get("von") and neu.get("bis") and str(neu["bis"]) < str(neu["von"]):
            return {"ok": False, "fehler": "Das Ende liegt vor dem Beginn."}
        k["meldungen"] = {**(k.get("meldungen") or {}), nr: neu}
    # nur „geändert“ übrig (alles zurückgenommen) → keine Korrektur mehr
    sauber = _korrektur_sauber({x: v for x, v in k.items() if x != "geaendert"})
    k = {**sauber, "geaendert": zeit} if sauber else {}
    if k:
        if len(sp["korrekturen"]) >= MAX_KORREKTUREN and pid not in sp["korrekturen"]:
            return {"ok": False, "fehler": "Zu viele Korrekturen gespeichert."}
        sp["korrekturen"][pid] = k
    else:
        sp["korrekturen"].pop(pid, None)
    return {"ok": True, "text": "Gespeichert."}


def arbeitgeber_setzen(sp: dict[str, Any], d: dict[str, Any]) -> dict[str, Any]:
    key = txt(d.get("key") or d.get("arbeitgeber"), 60)
    if not key:
        return {"ok": False, "fehler": "Welcher Arbeitgeber? (key fehlt)"}
    if key not in sp["arbeitgeber"] and len(sp["arbeitgeber"]) >= MAX_ARBEITGEBER * 3:
        return {"ok": False, "fehler": "Zu viele Arbeitgeber gespeichert."}
    e = dict(ag_eintrag(sp, key))
    for feld in ("name", "person", "suchwort", "gleich"):
        if feld in d:
            e[feld] = txt(d.get(feld), 80 if feld == "name" else 60)
    if e.get("gleich") == key:
        e["gleich"] = ""
    weiter, schritte = e.get("gleich") or "", 0
    while weiter and schritte < 10:
        if weiter == key:
            return {"ok": False, "fehler": "Zusammenfassen geht nicht im Kreis."}
        weiter = (sp["arbeitgeber"].get(weiter) or {}).get("gleich") or ""
        schritte += 1
    for feld in ("beginn", "ende"):
        if feld in d:
            m = monat_ok(d.get(feld))
            if d.get(feld) and not m:
                return {"ok": False, "fehler": f"{feld.capitalize()} bitte als JJJJ-MM, z. B. 2019-04."}
            e[feld] = m
    text = "Gespeichert."
    # Deaktivieren / wieder aktivieren / Pausen (ab 1.9.0)
    if "deaktivieren" in d:
        m = monat_ok(d.get("deaktivieren"))
        if not m:
            return {"ok": False, "fehler": "Letzter Monat bitte als JJJJ-MM, z. B. 2026-08."}
        e["ende"], e["weiter"] = m, False
        text = "deaktiviert"
    if "wieder_ab" in d:
        m = monat_ok(d.get("wieder_ab"))
        if not m:
            return {"ok": False, "fehler": "Ab wann bitte als JJJJ-MM, z. B. 2027-04."}
        if not e["ende"]:
            return {"ok": False, "fehler": "Der Arbeitgeber ist nicht deaktiviert."}
        von, bis = monat_plus(e["ende"], 1), monat_plus(m, -1)
        text = f"Wieder aktiv ab {monat_name(m)}."
        if von <= bis:
            e["pausen"] = [*e["pausen"], {"von": von, "bis": bis}]
            text += f" {_zeitraum_name(von, bis)} zählt als Pause."
        e["ende"], e["weiter"] = "", False
    if d.get("pause_von") or d.get("pause_bis"):
        von, bis = monat_ok(d.get("pause_von")), monat_ok(d.get("pause_bis"))
        if not von or not bis:
            return {"ok": False, "fehler": "Pause bitte mit „von“ und „bis“ als JJJJ-MM, z. B. 2026-01 bis 2026-03."}
        if bis < von:
            return {"ok": False, "fehler": "Die Pause endet vor ihrem Beginn."}
        e["pausen"] = [*e["pausen"], {"von": von, "bis": bis}]
    if monat_ok(d.get("pause_weg")):
        e["pausen"] = [p for p in e["pausen"] if p["von"] != monat_ok(d["pause_weg"])]
    e["pausen"] = _pausen_sauber(e["pausen"])
    e["ende"], e["pausen"] = _ende_mit_pausen(e["ende"], e["pausen"])
    if e["beginn"] and e["ende"] and e["ende"] < e["beginn"]:
        return {"ok": False, "fehler": "Das Ende liegt vor dem Beginn."}
    if text == "deaktiviert":
        text = f"Deaktiviert – nach {monat_name(e['ende'])} wird nichts mehr erwartet."
    if "zahlung" in d:
        e["zahlung"] = "voraus" if d.get("zahlung") == "voraus" else "ende"
    for feld in ("aus", "weiter", "person_egal"):
        if feld in d:
            e[feld] = bool(d.get(feld))
    for liste, feld in (("ohne", "ohne_dazu"), ("konto_ok", "konto_ok_dazu"), ("monate_ok", "monate_ok_dazu")):
        if monat_ok(d.get(feld)):
            e[liste] = sorted(set(e[liste]) | {monat_ok(d[feld])})
    if monat_ok(d.get("ohne_weg")):
        e["ohne"] = [m for m in e["ohne"] if m != monat_ok(d["ohne_weg"])]
    for liste, feld in (("ohne_lstb", "ohne_lstb_dazu"), ("lstb_ok", "lstb_ok_dazu")):
        if str(d.get(feld) or "").isdigit():
            e[liste] = sorted(set(e[liste]) | {int(d[feld])})
    if str(d.get("ohne_lstb_weg") or "").isdigit():
        e["ohne_lstb"] = [j for j in e["ohne_lstb"] if j != int(d["ohne_lstb_weg"])]
    sp["arbeitgeber"][key] = _ag_sauber(e)
    return {"ok": True, "text": text, "ende": e["ende"]}


def _zeitraum_name(von: str, bis: str) -> str:
    if von == bis:
        return monat_name(von)
    if von[:4] == bis[:4]:
        return f"{MONATE_L[int(von[5:7]) - 1]} bis {monat_name(bis)}"
    return f"{monat_name(von)} bis {monat_name(bis)}"


def einstellungen_setzen(sp: dict[str, Any], d: dict[str, Any]) -> dict[str, Any]:
    e = sp["einstellungen"]
    for feld in ("nur_admins", "konto", "claude_lesen"):
        if feld in d:
            e[feld] = bool(d.get(feld))
    for feld in ("typen", "typen_lstb"):
        if feld in d:
            e[feld] = _liste(d.get(feld))
    if "pruefen_ab" in d:
        j = str(d.get("pruefen_ab") or "").strip()[:4]
        if j and not (j.isdigit() and 1990 <= int(j) <= 2100):
            return {"ok": False, "fehler": "„Prüfen ab“ bitte als Jahr, z. B. 2020 – oder leer."}
        e["pruefen_ab"] = j
    return {"ok": True, "text": "Gespeichert.", "einstellungen": e}


def entscheiden(sp: dict[str, Any], erg: dict[str, Any], gruppe: str, eid: str, aktion: str, werte: dict[str, Any],
                zeit: str) -> dict[str, Any]:
    """Antwort auf einen Knopf unter „Zu entscheiden“ im peBs Assistenten."""
    teile = str(eid or "").split(":")
    art = teile[0] if teile else ""
    if gruppe == PERSON_GRUPPE:  # ab 1.22.0
        return person_entscheiden(sp, eid, aktion, werte)
    if gruppe not in ("fehlt", "pruefen"):
        return {"ok": False, "fehler": "Unbekannte Gruppe."}
    if art == "f" and len(teile) == 3 and monat_ok(teile[2]):
        key, m = teile[1], teile[2]
        if aktion == "ohne":
            arbeitgeber_setzen(sp, {"key": key, "ohne_dazu": m})
            return {"ok": True, "text": f"{monat_name(m)} wird nicht mehr erwartet."}
        if aktion == "wiederherstellen":
            arbeitgeber_setzen(sp, {"key": key, "ohne_weg": m})
            return {"ok": True, "text": f"{monat_name(m)} wird wieder erwartet."}
        if aktion == "ende":
            ende = monat_plus(m, -1)
            beginn = ag_eintrag(sp, key)["beginn"]
            if beginn and ende < beginn:
                return {"ok": False, "fehler": "Das Ende läge vor dem Beginn – bitte in der Karte einstellen."}
            r = arbeitgeber_setzen(sp, {"key": key, "ende": ende, "weiter": False})
            if not r.get("ok"):
                return r
            return {"ok": True, "text": f"Ende auf {monat_name(r.get('ende') or ende)} gesetzt."}
        return {"ok": False, "fehler": "Unbekannte Aktion."}
    if art == "l" and len(teile) == 3 and teile[2].isdigit():
        key, j = teile[1], teile[2]
        if aktion == "ohne":
            arbeitgeber_setzen(sp, {"key": key, "ohne_lstb_dazu": j})
            return {"ok": True, "text": f"Lohnsteuerbescheinigung {j} wird nicht mehr erwartet."}
        if aktion == "wiederherstellen":
            arbeitgeber_setzen(sp, {"key": key, "ohne_lstb_weg": j})
            return {"ok": True, "text": f"Lohnsteuerbescheinigung {j} wird wieder erwartet."}
        return {"ok": False, "fehler": "Unbekannte Aktion."}
    if art == "j" and len(teile) == 3 and teile[2].isdigit() and aktion == "passt":
        arbeitgeber_setzen(sp, {"key": teile[1], "lstb_ok_dazu": teile[2]})
        return {"ok": True, "text": "Als gesehen markiert."}
    if art == "k" and len(teile) == 3 and monat_ok(teile[2]) and aktion == "passt":
        arbeitgeber_setzen(sp, {"key": teile[1], "konto_ok_dazu": teile[2]})
        return {"ok": True, "text": "Gutschrift passt – gemerkt."}
    if art == "e" and len(teile) == 2:
        a = next((x for x in erg.get("arbeitgeber") or [] if x["key"] == teile[1]), None)
        if aktion == "ende":
            if not a or not a.get("ende_vermutet"):
                return {"ok": False, "fehler": "Dazu gibt es nichts mehr zu entscheiden."}
            r = arbeitgeber_setzen(sp, {"key": teile[1], "ende": a["ende_vermutet"], "weiter": False})
            if not r.get("ok"):
                return r
            return {"ok": True, "text": f"Ende auf {monat_name(r.get('ende') or a['ende_vermutet'])} gesetzt."}
        if aktion == "weiter":
            arbeitgeber_setzen(sp, {"key": teile[1], "weiter": True})
            return {"ok": True, "text": "Läuft weiter – fehlende Monate stehen jetzt unter „Fehlende Gehaltsabrechnungen“."}
        return {"ok": False, "fehler": "Unbekannte Aktion."}
    if art == "m" and len(teile) == 3 and monat_ok(teile[2]):
        z = next((x for x in erg.get("zeilen") or [] if x["ag"] == teile[1] and x["monat"] == teile[2]), None)
        docs = [d for d in (z or {}).get("dokumente") or [] if d.get("art") != "ignorieren"]
        if len(docs) < 2:
            return {"ok": False, "fehler": "Dazu gibt es nichts mehr zu entscheiden."}
        neueste, aeltere = docs[-1], docs[:-1]
        if aktion == "korrektur":
            korrektur_setzen(sp, {"paperless_id": neueste["id"], "art": "korrektur"}, zeit)
            return {"ok": True, "text": "Die neuere ersetzt die ältere."}
        if aktion == "sonder":
            for d in docs[1:]:
                korrektur_setzen(sp, {"paperless_id": d["id"], "art": "sonder"}, zeit)
            korrektur_setzen(sp, {"paperless_id": aeltere[0]["id"], "art": "regulaer"}, zeit)
            return {"ok": True, "text": "Beide zählen."}
        return {"ok": False, "fehler": "Unbekannte Aktion."}
    if art == "d" and len(teile) == 3 and teile[1].isdigit():
        pid = teile[1]
        if aktion == "monat":
            m = monat_ok((werte or {}).get("monat"))
            if not m:
                return {"ok": False, "fehler": "Monat bitte als JJJJ-MM, z. B. 2026-03."}
            return {**korrektur_setzen(sp, {"paperless_id": pid, "monat": m}, zeit), "text": f"{monat_name(m)} gespeichert."}
        if aktion == "jahr":
            j = str((werte or {}).get("jahr") or "").split(".")[0]
            if not j.isdigit():
                return {"ok": False, "fehler": "Jahr bitte als Zahl, z. B. 2025."}
            return korrektur_setzen(sp, {"paperless_id": pid, "jahr": j}, zeit)
        if aktion == "werte":
            werte = werte or {}
            w = {f: werte.get(f) for f in ("brutto", "netto", "auszahlung") if werte.get(f) not in (None, "")}
            if not w:
                return {"ok": False, "fehler": "Bitte mindestens das Brutto eintragen."}
            return korrektur_setzen(sp, {"paperless_id": pid, "werte": w}, zeit)
        if aktion == "neu_lesen":
            sp["lesen"][pid] = {"status": "neu", "zeit": zeit}
            return {"ok": True, "lesen": True,
                    "text": "Claude liest den Scan – der Vorschlag erscheint danach hier unter „Zu entscheiden“."}
        if aktion == "vorschlag_weg":
            st = sp["lesen"].get(pid)
            if not st or not _vorschlag_offen(st):
                return {"ok": False, "fehler": "Dazu gibt es keinen Vorschlag (mehr)."}
            st.update(entscheidung="verworfen", entschieden=zeit)
            return {"ok": True, "text": "Vorschlag verworfen – es gilt, was gelesen bzw. eingetragen ist."}
        if aktion in ("vorschlag", "vorschlag_aendern"):
            # ab 1.8.0: „Übernehmen“ (ohne Formular) speichert die Werte, wie sie im Eintrag stehen; „Ändern“ schickt
            # die Felder des Formulars
            if aktion == "vorschlag" and not werte:
                werte = _angezeigte_werte(erg, eid)
            return _vorschlag_uebernehmen(sp, pid, werte or {}, zeit)
        if aktion == "ignorieren":
            korrektur_setzen(sp, {"paperless_id": pid, "art": "ignorieren"}, zeit)
            return {"ok": True, "text": "Zählt nicht mehr."}
        if aktion == "ohne_werte":  # ab 1.7.0: „Ignorieren (ohne Beträge)“
            r = korrektur_setzen(sp, {"paperless_id": pid, "ohne_werte": True}, zeit)
            return {**r, "text": "Ignoriert – der Monat zählt ohne Beträge, die Frage kommt nicht wieder "
                                 "(zurückholen unter „Verworfen“)."} if r.get("ok", True) else r
        if aktion == "wieder_fragen":
            r = korrektur_setzen(sp, {"paperless_id": pid, "ohne_werte": False}, zeit)
            return {**r, "text": "Wird wieder gefragt."} if r.get("ok", True) else r
        if aktion == "loeschen" and teile[2] in ("werte", "monat"):  # ab 1.7.0: löscht der Kern über den Assistenten
            return {"ok": True, "loeschen": int(pid)}
        if aktion == "wiederherstellen":
            korrektur_setzen(sp, {"paperless_id": pid, "art": ""}, zeit)
            return {"ok": True, "text": "Zählt wieder."}
        if aktion.startswith("ag="):
            ziel = next((a for a in erg.get("arbeitgeber") or [] if a["key"] == aktion[3:] and not a.get("unklar")), None)
            if not ziel:
                return {"ok": False, "fehler": "Diesen Arbeitgeber gibt es nicht (mehr)."}
            r = korrektur_setzen(sp, {"paperless_id": pid, "arbeitgeber": ziel["key"]}, zeit)
            return {**r, "text": f"Zu {ziel['name']} gelegt."} if r.get("ok", True) else r
        return {"ok": False, "fehler": "Unbekannte Aktion."}
    return {"ok": False, "fehler": "Diesen Eintrag gibt es nicht (mehr)."}


# ---------------------------------------------------------------- Claude liest Scans (ab 1.4.0)

LESEN_STATUS = ("neu", "angefragt", "laeuft", "beantwortet", "abgebrochen", "fehler")
LESEN_ENTSCHEIDUNG = ("uebernommen", "verworfen")
_LESEN_FELDER = (*FELDER, "monat", "jahr")

# Was Claude lesen soll – geht mit jedem Auftrag an den Assistenten (werte_lesen › hinweis)
HINWEIS_ABRECHNUNG = (
    "Gehaltsabrechnung (Entgelt-, Lohn- oder Verdienstabrechnung) eines Monats. Lies die Werte dieses "
    "Abrechnungsmonats – nicht die Jahreswerte (kumuliert, laufendes Jahr, Jahressumme) und nie Arbeitgeberanteile. "
    "brutto = Gesamt-Brutto; steuer_brutto = steuerpflichtiges Brutto (Steuer-Brutto); lohnsteuer, soli, "
    "kirchensteuer = einbehaltene Steuern des Monats; kv, rv, av, pv = Arbeitnehmeranteile zur Kranken-, Renten-, "
    "Arbeitslosen- und Pflegeversicherung; netto = Netto-Verdienst (gesetzliches Netto); auszahlung = "
    "Auszahlungsbetrag bzw. Überweisung aufs Konto; monat = Abrechnungsmonat. Steht ein Abzug nicht auf der "
    "Abrechnung (z. B. keine Kirchensteuer): null.")
HINWEIS_LSTB = (
    "Ausdruck der elektronischen Lohnsteuerbescheinigung (amtliches Muster). brutto = Zeile 3 Bruttoarbeitslohn; "
    "lohnsteuer = Zeile 4; soli = Zeile 5; kirchensteuer = Zeile 6 und 7 zusammen; rv = Zeile 23 a "
    "(Arbeitnehmeranteil Rentenversicherung); kv = Zeile 25; pv = Zeile 26; av = Zeile 27; jahr = Jahr des "
    "Bescheinigungszeitraums. Leere Zeile: null.")


def _lesen_sauber(st: dict[str, Any]) -> dict[str, Any]:
    """Stand „Claude liest“ je Dokument prüfen – Unbekanntes fällt weg."""
    status = st.get("status") if st.get("status") in LESEN_STATUS else ""
    if not status:
        return {}
    aus: dict[str, Any] = {"status": status}
    for k in ("auftrag", "angefragt", "beantwortet", "entschieden", "zeit"):
        if txt(st.get(k), 40):
            aus[k] = txt(st.get(k), 40)
    if st.get("entscheidung") in LESEN_ENTSCHEIDUNG:
        aus["entscheidung"] = st["entscheidung"]
    werte: dict[str, Any] = {}
    for f, v in (st.get("werte") or {}).items() if isinstance(st.get("werte"), dict) else []:
        if f not in _LESEN_FELDER:
            continue
        if v is None:
            werte[f] = None
        elif f == "monat":
            if monat_ok(v):
                werte[f] = monat_ok(v)
        elif f == "jahr":
            if str(v).isdigit() and 1990 <= int(v) <= 2100:
                werte[f] = int(v)
        elif isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e8:
            werte[f] = r2(v)
    if werte:
        aus["werte"] = werte
    unsicher = [f for f in st.get("unsicher") or [] if isinstance(f, str) and f in _LESEN_FELDER]
    if unsicher:
        aus["unsicher"] = unsicher[:20]
    for k, n in (("antwort", 600), ("fehler", 300)):
        if txt(st.get(k), n):
            aus[k] = txt(st.get(k), n)
    return aus


def _vorschlag_offen(st: dict[str, Any]) -> bool:
    return st.get("status") == "beantwortet" and not st.get("entscheidung") and bool(st.get("werte"))


def braucht_lesen(d: dict[str, Any]) -> bool:
    """Lohnt es, Claude den Scan lesen zu lassen? (wirksames Dokument; von Hand Eingetragenes bleibt)"""
    if d.get("art") == "ignorieren" or d.get("hand") or d.get("ohne_werte"):
        return False
    w = d.get("werte") or {}
    if d.get("doc_art") == "lstb":
        return not d.get("jahr") or any(f not in w for f in ("brutto", "lohnsteuer")) or \
            not any(f in w for f in SV_FELDER)
    if d.get("doc_art") != "abrechnung":
        return False
    if d.get("leer") or any(f not in w for f in ("brutto", "netto", "auszahlung")):
        return True
    return not any(f in w for f in (*STEUER_FELDER, *SV_FELDER)) or d.get("monat_quelle") == "datum" or \
        not monat_ok(d.get("monat"))


def lesen_felder(doc_art: str) -> list[dict[str, Any]]:
    """Felder für werte_lesen im Assistenten."""
    if doc_art == "lstb":
        return [{"key": "jahr", "name": "Jahr der Bescheinigung", "typ": "jahr"},
                *({"key": f, "name": LSTB_NAMEN[f], "typ": "zahl", "einheit": "€"} for f in LSTB_FELDER)]
    return [{"key": "monat", "name": "Abrechnungsmonat", "typ": "monat"},
            *({"key": f, "name": FELD_NAMEN[f], "typ": "zahl", "einheit": "€"} for f in FELDER)]


def _was(d: dict[str, Any]) -> str:
    if d.get("doc_art") == "lstb":
        return f"Lohnsteuerbescheinigung {d.get('jahr') or ''}".strip()
    return f"Gehaltsabrechnung {monat_name(d['monat'])}" if monat_ok(d.get("monat")) else \
        (txt(d.get("titel"), 80) or "Gehaltsabrechnung")


def lesen_anfragen(wirksam: list[dict[str, Any]], lesen_sp: dict[str, Any], einst: dict[str, Any]
                   ) -> list[dict[str, Any]]:
    """Dokumente, die an Claude gehen: von Hand angestoßene („neu“) – und, wenn eingeschaltet, alle, die sich nicht
    lesen ließen und noch nie bei Claude waren. Neueste zuerst."""
    an = bool(einst.get("claude_lesen", True))
    aus: list[dict[str, Any]] = []
    for d in sorted(wirksam, key=lambda d: (str(d.get("datum") or ""), str(d["id"])), reverse=True):
        if d.get("doc_art") not in ("abrechnung", "lstb"):
            continue
        st = lesen_sp.get(str(d["id"])) or {}
        if st.get("status") != "neu" and (st or not an or not braucht_lesen(d)):
            continue
        was = _was(d)
        aus.append({"pid": int(d["id"]), "schluessel": f"d{d['id']}", "titel": txt(was, 120),
                    "felder": lesen_felder(d["doc_art"]),
                    "hinweis": HINWEIS_LSTB if d.get("doc_art") == "lstb" else HINWEIS_ABRECHNUNG,
                    "kontext": f"{was} – für peBs Gehaltsabrechnungen; die Texterkennung in Paperless konnte die Werte "
                               "nicht sicher lesen."})
    return aus


def lesen_angefragt(sp: dict[str, Any], anfrage: dict[str, Any], antwort: dict[str, Any], zeit: str) -> None:
    sp["lesen"][str(anfrage["pid"])] = {"status": "angefragt", "auftrag": txt(antwort.get("auftrag"), 40),
                                        "angefragt": zeit}


def lesen_stand_uebernehmen(sp: dict[str, Any], eintraege: Any) -> int:
    """Stand aus peBs Assistent (werte_lesen › stand) übernehmen – nur für den Auftrag, der zuletzt von hier kam.
    Antwort: Zahl der geänderten Dokumente."""
    n = 0
    for e in eintraege if isinstance(eintraege, list) else []:
        m = re.fullmatch(r"d(\d{1,12})", str((e or {}).get("schluessel") or "")) if isinstance(e, dict) else None
        if not m:
            continue
        pid = m.group(1)
        alt = sp["lesen"].get(pid)
        if alt is None or alt.get("status") == "neu" or alt.get("auftrag") != e.get("auftrag"):
            continue
        status = {"geplant": "angefragt", "faellig": "angefragt", "laeuft": "laeuft", "beantwortet": "beantwortet",
                  "abgebrochen": "abgebrochen", "fehler": "fehler"}.get(str(e.get("status") or ""))
        if not status:
            continue
        neu = dict(alt, status=status)
        if status == "beantwortet":
            neu.update(werte=e.get("werte") or {}, unsicher=e.get("unsicher") or [], antwort=e.get("antwort") or "",
                       beantwortet=e.get("beantwortet") or "")
        elif status == "fehler":
            neu["fehler"] = e.get("fehler") or ""
        neu = _lesen_sauber(neu)
        if neu != alt:
            sp["lesen"][pid] = neu
            n += 1
    return n


def _lesen_hinweis(st: dict[str, Any]) -> str:
    """Satz für „Beträge nicht lesbar“: was Claude gerade tut bzw. getan hat."""
    status = st.get("status")
    if status in ("neu", "angefragt"):
        return "Claude soll die Werte aus dem Scan lesen – der Vorschlag erscheint dann hier."
    if status == "laeuft":
        return "Claude liest die Werte gerade aus dem Scan – der Vorschlag erscheint dann hier."
    if status == "beantwortet" and st.get("entscheidung") == "verworfen":
        return "Claudes Vorschlag hast du verworfen."
    if status == "beantwortet":
        return "Claude konnte im Scan nichts sicher lesen" + (f" ({st['antwort']})" if st.get("antwort") else "") + "."
    if status in ("fehler", "abgebrochen"):
        return "Claude hat den Scan nicht gelesen" + (f" ({st['fehler']})" if st.get("fehler") else "") + "."
    return ""


def _lesen_knopf(st: dict[str, Any], da: bool) -> list[dict[str, Any]]:
    """„Claude lesen lassen“ – nicht, solange Claude schon dran ist oder ohne peBs Assistent."""
    if not da or st.get("status") in ("neu", "angefragt", "laeuft"):
        return []
    return [{"key": "neu_lesen", "name": "Neu von Claude lesen lassen" if st else "Claude lesen lassen",
             "icon": "mdi:text-recognition"}]


def vorschlag_felder(d: dict[str, Any], st: dict[str, Any], heute: date) -> list[dict[str, Any]]:
    """Felder für „Von Claude gelesen“: nur, was fehlt oder anders gelesen war – vorausgefüllt mit Claudes Wert. Von
    Hand Eingetragenes bleibt außen vor."""
    w = d.get("werte") or {}
    pw = st.get("werte") or {}
    unsicher = set(st.get("unsicher") or [])
    hand = set(d.get("hand") or [])
    lstb = d.get("doc_art") == "lstb"
    aus: list[dict[str, Any]] = []

    def notiz(f: str, bisher: str) -> str:
        return " · ".join(x for x in (bisher, "Claude ist unsicher – bitte genau prüfen" if f in unsicher else "") if x)

    if lstb:
        j = pw.get("jahr")
        if isinstance(j, int) and 1990 <= j <= heute.year and j != d.get("jahr") and d.get("jahr_quelle") != "hand":
            aus.append({"key": "jahr", "name": "Jahr", "typ": "zahl", "schritt": 1, "min": 1990, "max": heute.year,
                        "wert": j, "hinweis": notiz("jahr", f"bisher: {d['jahr']}" if d.get("jahr") else "bisher: keins")})
    else:
        m = monat_ok(pw.get("monat"))
        if m and m != d.get("monat") and d.get("monat_quelle") != "hand":
            bisher = (f"bisher: {monat_name(d['monat'])}{' (geschätzt)' if d.get('monat_quelle') == 'datum' else ''}"
                      if monat_ok(d.get("monat")) else "bisher: keiner")
            aus.append({"key": "monat", "name": "Abrechnungsmonat (JJJJ-MM)", "typ": "text", "wert": m,
                        "hinweis": notiz("monat", bisher)})
    for f in (LSTB_FELDER if lstb else FELDER):
        v = pw.get(f)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or f in hand:
            continue
        alt = w.get(f)
        if isinstance(alt, (int, float)) and abs(alt - v) < 0.005:
            continue
        bisher = f"bisher gelesen: {_euro(alt)}" if isinstance(alt, (int, float)) else "bisher nicht gelesen"
        aus.append({"key": f, "name": LSTB_NAMEN[f] if lstb else FELD_NAMEN[f], "typ": "zahl", "einheit": "€",
                    "schritt": 0.01, "wert": v, "hinweis": notiz(f, bisher)})
    return aus


def _vorschlag_tabelle(d: dict[str, Any], st: dict[str, Any], felder: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Alles, was Claude gelesen hat (ab 1.8.0) – als Tabelle direkt im Eintrag (Feld `tabelle`, ab peBs Assistent
    1.55.0), zum Vergleichen mit dem Dokument. Was „Übernehmen“ speichert (= die Felder), steht normal; was gleich
    gelesen war, von Hand eingetragen ist oder laut Claude nicht auf dem Dokument steht, blass (bleibt, wie es ist)."""
    w = d.get("werte") or {}
    pw = st.get("werte") or {}
    unsicher = set(st.get("unsicher") or [])
    hand = set(d.get("hand") or [])
    neu = {f["key"]: f for f in felder}
    lstb = d.get("doc_art") == "lstb"
    zeilen: list[dict[str, Any]] = []

    def zeile(key: str, name: str, wert: Any, hinweis: str, blass: bool, einheit: str = "") -> None:
        z: dict[str, Any] = {"name": name, "wert": wert, "hinweis": hinweis}
        if einheit:
            z["einheit"] = einheit
        if blass:
            z["blass"] = True
        elif key in unsicher:  # nur, wo „Übernehmen“ etwas ändert
            z["unsicher"] = True
        zeilen.append(z)

    # Abrechnungsmonat bzw. Jahr der Bescheinigung
    if lstb:
        if "jahr" in pw:
            j = pw.get("jahr")
            if "jahr" in neu:
                zeile("jahr", "Jahr", str(j), neu["jahr"]["hinweis"], False)
            elif j is None:
                zeile("jahr", "Jahr", None, "steht laut Claude nicht drauf – bleibt", True)
            elif j == d.get("jahr"):
                zeile("jahr", "Jahr", str(j), "wie bisher", True)
            elif d.get("jahr_quelle") == "hand":
                zeile("jahr", "Jahr", str(j), f"von Hand eingetragen: {d.get('jahr')} – bleibt", True)
            else:
                zeile("jahr", "Jahr", str(j), "kann nicht stimmen (liegt in der Zukunft) – bleibt", True)
    elif "monat" in pw:
        m = monat_ok(pw.get("monat"))
        if "monat" in neu:
            zeile("monat", "Abrechnungsmonat", monat_name(m), neu["monat"]["hinweis"], False)
        elif not m:
            zeile("monat", "Abrechnungsmonat", None, "laut Claude nicht zu erkennen – bleibt", True)
        elif m != d.get("monat") and d.get("monat_quelle") == "hand":
            zeile("monat", "Abrechnungsmonat", monat_name(m),
                  f"von Hand eingetragen: {monat_name(d['monat'])} – bleibt" if monat_ok(d.get("monat")) else
                  "von Hand eingetragen – bleibt", True)
        else:
            zeile("monat", "Abrechnungsmonat", monat_name(m), "wie bisher", True)
    # Beträge in der Reihenfolge der Abrechnung bzw. der Zeilen der Bescheinigung
    for f in (LSTB_FELDER if lstb else FELDER):
        if f not in pw:
            continue
        name = LSTB_NAMEN[f] if lstb else FELD_NAMEN[f]
        v, alt = pw.get(f), w.get(f)
        bisher = isinstance(alt, (int, float)) and not isinstance(alt, bool)
        if f in neu:
            zeile(f, name, v, neu[f]["hinweis"], False, "€")
        elif v is None:
            zeile(f, name, None, "steht laut Claude nicht drauf" + (f" – bisher gelesen: {_euro(alt)}, bleibt" if bisher
                                                                     else ""), True)
        elif f in hand:
            zeile(f, name, v, "wie eingetragen" if bisher and abs(alt - v) < 0.005 else
                  f"von Hand eingetragen: {_euro(alt)} – bleibt" if bisher else "von Hand geleert – bleibt", True, "€")
        else:
            zeile(f, name, v, "wie bisher gelesen", True, "€")
    return zeilen


def _vorschlag_eintrag(d: dict[str, Any], st: dict[str, Any], felder: list[dict[str, Any]],
                       namen: dict[str, str]) -> dict[str, Any]:
    unsicher = any(x["key"] in set(st.get("unsicher") or []) for x in felder)
    teile = ["Claude hat den Scan gelesen – unten steht alles, was Claude gelesen hat. Bitte mit dem Dokument "
             "vergleichen: „Übernehmen“ speichert die fett gedruckten Werte (fehlten bisher oder waren anders gelesen), "
             f"grau Gedrucktes bleibt, wie es ist{'; orange: Claude war unsicher' if unsicher else ''}. Stimmt ein "
             "Wert nicht: „Ändern“."]
    if st.get("antwort"):
        teile.append(f"Claude: {st['antwort']}")
    return {"id": f"d:{d['id']}:vorschlag", "datum": str(d.get("datum") or "")[:10] or None,
            "titel": f"Von Claude gelesen: {_was(d)}", "unter": namen.get(d.get("ag"), "") or txt(d.get("titel"), 80),
            "paperless_id": d["id"], "hinweis": "\n".join(teile), "felder": felder,
            # ab 1.8.0: die Werte gleich im Eintrag (peBs Assistent ab 1.55.0)
            "tabelle": _vorschlag_tabelle(d, st, felder), "tabelle_titel": "Von Claude gelesen",
            "aktionen": [{"key": "vorschlag", "name": "Übernehmen", "icon": "mdi:check-all", "haupt": True},
                         {"key": "vorschlag_aendern", "name": "Ändern", "icon": "mdi:pencil-outline",
                          "formular": True},
                         {"key": "neu_lesen", "name": "Neu lesen lassen", "icon": "mdi:text-recognition"},
                         {"key": "vorschlag_weg", "name": "Verwerfen", "icon": "mdi:close"}]}


def _angezeigte_werte(erg: dict[str, Any], eid: str) -> dict[str, Any]:
    """„Übernehmen“ ohne Formular (ab 1.8.0): die Werte des Vorschlags, wie sie im Eintrag stehen."""
    for g in erg.get("entscheidungen") or []:
        for e in g.get("eintraege") or []:
            if e.get("id") == eid:
                return {f["key"]: f.get("wert") for f in e.get("felder") or [] if f.get("wert") not in (None, "")}
    return {}


def lesen_uebersicht(lesen_sp: dict[str, Any], vorschlaege: int, konto: dict[str, int] | None = None
                     ) -> dict[str, int]:
    """Für Karte und Diagnose – nur Anzahlen. Ab 1.11.1 dazu, bei wie vielen Vorschlägen „Gutschrift weicht ab“
    wartet: Claudes Wert passt zur Gutschrift (konto_passt) bzw. weicht auch so ab (konto_weicht)."""
    z = {"angefragt": 0, "laeuft": 0, "beantwortet": 0, "fehler": 0, "uebernommen": 0, "verworfen": 0}
    for st in lesen_sp.values():
        status = st.get("status")
        if status in ("neu", "angefragt"):
            z["angefragt"] += 1
        elif status == "laeuft":
            z["laeuft"] += 1
        elif status in ("fehler", "abgebrochen"):
            z["fehler"] += 1
        elif status == "beantwortet":
            z["beantwortet"] += 1
            if st.get("entscheidung") in LESEN_ENTSCHEIDUNG:
                z[st["entscheidung"]] += 1
    z["vorschlaege"] = vorschlaege
    z["konto_passt"], z["konto_weicht"] = (konto or {}).get("passt", 0), (konto or {}).get("weicht", 0)
    return z


def _vorschlag_uebernehmen(sp: dict[str, Any], pid: str, werte: dict[str, Any], zeit: str) -> dict[str, Any]:
    """„Übernehmen“ unter „Von Claude gelesen“: die Felder (wie angezeigt oder geändert) als Korrektur speichern."""
    st = sp["lesen"].get(pid)
    if not st or not _vorschlag_offen(st):
        return {"ok": False, "fehler": "Dazu gibt es keinen Vorschlag (mehr)."}
    k: dict[str, Any] = {"paperless_id": pid}
    w = {f: werte.get(f) for f in FELDER if werte.get(f) not in (None, "")}
    if w:
        k["werte"] = w
    if werte.get("monat") not in (None, ""):
        m = monat_ok(str(werte.get("monat")).strip())
        if not m:
            return {"ok": False, "fehler": "Monat bitte als JJJJ-MM, z. B. 2026-03."}
        k["monat"] = m
    jahr = str(werte.get("jahr") or "").split(".")[0].strip()
    if jahr:
        if not (jahr.isdigit() and 1990 <= int(jahr) <= 2100):
            return {"ok": False, "fehler": "Jahr bitte als Zahl, z. B. 2025."}
        k["jahr"] = jahr
    if len(k) == 1:
        return {"ok": False, "fehler": "Nichts zu übernehmen – Werte eintragen oder „Verwerfen“."}
    r = korrektur_setzen(sp, k, zeit)
    if not r.get("ok", True):
        return r
    st.update(entscheidung="uebernommen", entschieden=zeit)
    n = len(w) + ("monat" in k) + ("jahr" in k)
    return {"ok": True, "text": f"Übernommen – {n} {'Wert' if n == 1 else 'Werte'}. Ändern geht jederzeit über "
                                "„Korrigieren“ in der Zeile."}


# ---------------------------------------------------------------- Diagnose (nur Zahlen)

def diagnose(dokumente: list[dict[str, Any]], erg: dict[str, Any]) -> dict[str, Any]:
    abr = [d for d in dokumente if d.get("doc_art") == "abrechnung"]
    lstb = [d for d in dokumente if d.get("doc_art") == "lstb"]
    felder = {f: sum(1 for d in abr if f in (d.get("werte") or {})) for f in FELDER}
    quellen: dict[str, int] = {}
    for d in abr:
        for q in (d.get("quelle") or {}).values():
            quellen[q] = quellen.get(q, 0) + 1
    monat_quelle: dict[str, int] = {}
    for d in abr:
        q = d.get("monat_quelle") or "keiner"
        monat_quelle[q] = monat_quelle.get(q, 0) + 1
    arten: dict[str, int] = {}
    for d in abr:
        arten[d.get("art") or "?"] = arten.get(d.get("art") or "?", 0) + 1
    status: dict[str, int] = {}
    for z in erg.get("zeilen") or []:
        status[z["status"]] = status.get(z["status"], 0) + 1
    lstb_vergleich: dict[str, int] = {}
    for je in (erg.get("summen") or {}).values():
        for s in je.values():
            st = (s.get("lstb") or {}).get("status") or "?"
            lstb_vergleich[st] = lstb_vergleich.get(st, 0) + 1
    return {
        "personen_erkannt": {"dokumente": sum(1 for d in dokumente if d.get("personen")),
                             "arbeitgeber_selbst": sum(1 for a in erg.get("arbeitgeber") or [] if a.get("person_auto")),
                             "arbeitgeber_offen": sum(1 for a in erg.get("arbeitgeber") or [] if not a.get("person"))},
        "abrechnungen": len(abr), "ohne_text": sum(1 for d in abr if d.get("leer")),
        "felder_erkannt": felder, "wege": quellen,
        "mit_jahreswerten": sum(1 for d in abr if d.get("jahr")), "monat_aus": monat_quelle, "arten": arten,
        "bescheinigungen": len(lstb), "bescheinigung_felder": {f: sum(1 for d in lstb if f in (d.get("werte") or {}))
                                                             for f in LSTB_FELDER},
        # ab 1.12.0: Meldebescheinigungen zur Sozialversicherung
        "meldebescheinigungen": sum(1 for d in dokumente if d.get("doc_art") == "sv"),
        "meldungen": len(erg.get("sv") or []),
        "meldungen_unvollstaendig": sum(1 for m in erg.get("sv") or [] if m.get("fehlt")),
        "meldungen_mehrfach_abgelegt": sum(1 for m in erg.get("sv") or [] if len(m.get("dokumente") or []) > 1),
        "meldungen_ohne_firma": sum(1 for d in dokumente if d.get("doc_art") == "sv"
                                    for m in d.get("meldungen") or [] if not m.get("firma")),
        "bescheinigung_ohne_jahr": sum(1 for d in lstb if not d.get("jahr")),
        "arbeitgeber": len(erg.get("arbeitgeber") or []), "monate": status, "konto": erg.get("konto") or {},
        # ab 1.9.0: deaktivierte Arbeitgeber (Ende gesetzt) und Pausen
        "deaktiviert": sum(1 for a in erg.get("arbeitgeber") or [] if a.get("ende")),
        "pausen": sum(len(a.get("pausen") or []) for a in erg.get("arbeitgeber") or []),
        "bank_zugeordnet": erg.get("bank_zugeordnet", 0), "absender_ohne_abrechnung": len(erg.get("fremde") or []),
        "lstb_vergleich": lstb_vergleich, "offen": erg.get("offen") or {},
        "mit_personalnummer": sum(1 for d in abr if d.get("pnr")),
        "personalnummern": len({d["pnr"] for d in abr if d.get("pnr")}),
        "mit_kandidaten": sum(1 for d in abr if d.get("kandidaten")),
        "auszahlung_ueber_konto": sum(1 for z in erg.get("zeilen") or [] for d in z.get("dokumente") or []
                                      if d.get("auszahlung_konto")),
        "claude_liest": erg.get("lesen") or {}, "an_claude": len(erg.get("lesen_anfragen") or []),
    }
