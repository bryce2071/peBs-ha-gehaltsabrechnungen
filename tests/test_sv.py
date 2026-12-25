"""Meldebescheinigungen zur Sozialversicherung (ab 1.12.0): erkennen, lesen, Liste, Korrektur."""

import asyncio
from datetime import date

import beispiele as b
import pytest
from conftest import abrechnung
from test_kern import Paperless, _dienst, _einrichten, _meta

from custom_components.pebs_gehaltsabrechnungen import lesen, logik

HEUTE = date(2026, 12, 20)


def _sv(pid: int, text: str, ag: str = "Arbeitgeber", datum: str = "2025-01-21") -> dict:
    return {"id": pid, "titel": "Meldebescheinigung Sozialversicherung", "datum": datum, "korrespondent": ag,
            "typ": "Sozialversicherung Meldebescheinigung", "doc_art": "sv", "url": f"http://p.invalid/{pid}",
            **lesen.sv_lesen(text, HEUTE)}


@pytest.mark.parametrize(("name", "art"), [
    ("Sozialversicherung Meldebescheinigung", "sv"), ("Meldebescheinigung zur Sozialversicherung", "sv"),
    ("SV-Meldebescheinigung 2023 (Jahresmeldung)", "sv"), ("Jahresmeldung Sozialversicherung 2024", "sv"),
    ("Meldebescheinigung", ""), ("Meldebescheinigung Einwohnermeldeamt", ""), ("Jahresmeldung Strom", ""),
    ("Lohnsteuerbescheinigung", "lstb"), ("Lohnsteuerkarte 1999", "lstb"), ("Sozialversicherungsausweis", ""),
])
def test_art(name, art):
    assert lesen.typ_art(name) == art and lesen.titel_art(name) == art


def test_lesen_jahresmeldung():
    assert lesen.sv_lesen(b.SV_JAHR, HEUTE)["meldungen"] == [{
        "grund": "50", "von": "2024-01-01", "bis": "2024-12-31", "entgelt": 30000.0, "kasse": "Musterkasse",
        "gesendet": "2025-01-20", "firma": "Musterfirma GmbH & Co. KG"}]


def test_lesen_zwei_meldungen_in_einem_dokument():
    r = lesen.sv_lesen(b.SV_ZWEI, HEUTE)["meldungen"]
    assert [(m["grund"], m["von"], m["bis"], m["entgelt"]) for m in r] == [
        ("30", "2022-01-01", "2022-01-25", 200.0), ("50", "2021-05-10", "2021-12-31", 4000.0)]
    assert all(m["kasse"] == "Beispielkasse" and m["firma"] == "Beispiel-Hof Muster KG"
               and m["gesendet"] == "2022-02-11" for m in r)


def test_lesen_schlechter_scan_raet_nicht():
    r = lesen.sv_lesen(b.SV_SCAN, HEUTE)["meldungen"]
    assert [(m["grund"], m["von"], m["bis"]) for m in r] == [("30", "", "2020-01-22"), ("50", "2019-04-09", "2019-12-31")]
    assert lesen.sv_lesen("", HEUTE) == {"meldungen": [], "leer": True}


def test_liste_doppelte_arbeitgeber_und_nichts_bei_den_monaten():
    sp = logik.speicher_sauber({})
    abr = [abrechnung(1, "2026-10"), abrechnung(2, "2026-11"), abrechnung(3, "2026-11", ag="Beispielhof")]
    ohne = logik.auswerten(abr, sp, None, HEUTE)
    erg = logik.auswerten([*abr, _sv(10, b.SV_JAHR), _sv(11, b.SV_JAHR, datum="2025-06-10"), _sv(12, b.SV_ZWEI),
                           _sv(13, "")], sp, None, HEUTE)
    for k in ("arbeitgeber", "zeilen", "summen", "jahre", "offen", "entscheidungen", "lesen_anfragen"):
        assert erg[k] == ohne[k], k
    leer, *rest = [m for m in erg["sv"] if m["leer"]] + [m for m in erg["sv"] if not m["leer"]]
    assert leer["fehlt"] == ["Grund", "Beginn", "Ende", "Entgelt"]
    assert [(m["bis"], m["name"], len(m["dokumente"])) for m in rest] == [
        ("2024-12-31", "Musterfirma GmbH", 2), ("2022-01-25", "Beispielhof", 1), ("2021-12-31", "Beispielhof", 1)]
    assert not any(m["fehlt"] for m in rest)


def test_korrektur_je_meldung():
    sp = logik.speicher_sauber({})
    doc = _sv(12, b.SV_SCAN)
    offen = [m for m in logik.auswerten([doc], sp, None, HEUTE)["sv"] if m["fehlt"]]
    assert [m["fehlt"] for m in offen] == [["Beginn"]]
    assert not logik.korrektur_setzen(sp, {"paperless_id": 12, "meldung": {"nr": 0, "von": "quatsch"}}, "x")["ok"]
    assert not logik.korrektur_setzen(sp, {"paperless_id": 12, "meldung": {"nr": 99}}, "x")["ok"]
    assert logik.korrektur_setzen(sp, {"paperless_id": 12, "meldung": {"nr": 0, "von": "2020-01-01", "entgelt": "1.100"}},
                                  "x")["ok"]
    sp = logik.speicher_sauber(sp)  # übersteht den Neustart
    m = next(m for m in logik.auswerten([doc], sp, None, HEUTE)["sv"] if m["id"] == "12:0")
    assert (m["von"], m["entgelt"], m["fehlt"], m["dokumente"][0]["hand"]) == ("2020-01-01", 1100.0, [], True)
    logik.korrektur_setzen(sp, {"paperless_id": 12, "meldung": {"nr": 0, "von": "", "entgelt": ""}}, "x")
    assert sp["korrekturen"] == {}


def test_kern_liest_meldebescheinigung(hass, monkeypatch):
    pl = Paperless()
    pl.docs[4] = _meta(4, "Meldebescheinigung Sozialversicherung", art="sv",
                       typ="Sozialversicherung Meldebescheinigung")
    pl.texte[4] = b.SV_JAHR
    pl.einbauen(monkeypatch)

    async def ablauf() -> None:
        await _einrichten(hass)
        await _dienst(hass, "aktualisieren")
        d = await _dienst(hass, "daten")
        assert d["paperless"]["meldebescheinigungen"] == 1 and [m["grund"] for m in d["sv"]] == ["50"]
        dg = await _dienst(hass, "diagnose")
        assert dg["meldungen"] == 1 and dg["meldungen_unvollstaendig"] == 0
        await hass.warten()

    asyncio.run(ablauf())
