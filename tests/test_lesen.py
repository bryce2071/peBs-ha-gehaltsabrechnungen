"""Auslesen: Beträge, Spalten, Monat, Art, Lohnsteuerbescheinigung, Diagnose ohne Inhalt."""

from datetime import date

import beispiele as b
import pytest
from conftest import PAKET  # noqa: F401 – richtet die Pfade ein

from custom_components.pebs_gehaltsabrechnungen import lesen

HEUTE = date(2026, 12, 17)


@pytest.mark.parametrize(("text", "wert"), [
    ("Betrag 1.234,56", 1234.56), ("1234,56", 1234.56), ("Abzug -40,00", -40.0), ("Abzug 40,00-", -40.0),
    ("KV-Satz 14,60 %", None), ("Faktor 1,0000", None), ("Datum 31.01.2026", None),
])
def test_betraege(text, wert):
    bt = lesen.betraege(text)
    assert (bt[0][2] if bt else None) == wert


@pytest.mark.parametrize(("eingabe", "wert"), [
    ("1.234,56", 1234.56), ("1234.56", 1234.56), ("1234,5", 1234.5), ("-12", -12.0), ("", None), ("abc", None),
    (12, 12.0), (True, None),
])
def test_zahl_lesen(eingabe, wert):
    assert lesen.zahl_lesen(eingabe) == wert


def test_spalten_mit_jahreswerten():
    r = lesen.abrechnung_lesen(b.SPALTEN_JANUAR, "Scan 0001", "2026-01-28", HEUTE)
    w = r["werte"]
    assert r["monat"] == "2026-01" and r["monat_quelle"] == "text"
    assert w["brutto"] == 4590.0 and w["steuer_brutto"] == 4590.0
    assert (w["lohnsteuer"], w["kirchensteuer"], w["soli"]) == (612.33, 48.99, 0.0)
    assert (w["kv"], w["rv"], w["av"], w["pv"]) == (391.30, 426.87, 59.67, 82.62)
    assert w["netto"] == 2968.22 and w["auszahlung"] == 2578.22
    assert r["jahr"]["lohnsteuer"] == 612.33 and r["jahr"]["pv"] == 82.62
    assert r["quelle"]["lohnsteuer"] == "spalte" and r["quelle"]["brutto"] == "zeile"
    assert r["art"] == "regulaer" and not r["leer"]


def test_liste_ohne_arbeitgeberzuschuss():
    r = lesen.abrechnung_lesen(b.LISTE_FEBRUAR, "Gehaltsabrechnung", "", HEUTE)
    w = r["werte"]
    assert r["monat"] == "2026-02" and r["monat_quelle"] == "text"
    assert w["brutto"] == 4050.0 and w["lohnsteuer"] == 520.41 and w["kirchensteuer"] == 41.63
    assert w["kv"] == 331.10  # nicht der Zuschuss des Arbeitgebers
    assert (w["pv"], w["rv"], w["av"]) == (72.90, 376.65, 52.65)
    assert w["netto"] == 2654.66 and w["auszahlung"] == 2654.66
    assert "steuer_brutto" not in w


def test_monat_und_jahr_in_einer_zeile():
    r = lesen.abrechnung_lesen(b.BEZUEGE_MAERZ, "", "", HEUTE)
    w = r["werte"]
    assert r["monat"] == "2026-03"
    assert w["steuer_brutto"] == 5123.45 and w["lohnsteuer"] == 987.65 and w["kirchensteuer"] == 79.01
    assert r["jahr"]["steuer_brutto"] == 15370.35 and r["jahr"]["lohnsteuer"] == 2962.95
    assert w["netto"] == 4056.79 and w["auszahlung"] == 3856.79
    assert "kv" not in w and "brutto" not in w


def test_monat_aus_titel_und_datum():
    assert lesen.abrechnung_lesen(b.OHNE_MONAT, "Gehaltsabrechnung 2026-04", "2026-05-02", HEUTE)["monat"] == "2026-04"
    r = lesen.abrechnung_lesen(b.OHNE_MONAT, "Gehalt", "2026-05-29", HEUTE)
    assert (r["monat"], r["monat_quelle"]) == ("2026-05", "datum")
    assert lesen.monat_finden("Abrechnungszeitraum 01.06.2026 - 30.06.2026", heute=HEUTE) == ("2026-06", "text")
    assert lesen.monat_finden("Abrechnung Monat 07/26", heute=HEUTE) == ("2026-07", "text")
    assert lesen.monat_finden("Lohnabrechnung Juli 2031", heute=HEUTE) == ("", "")  # zu weit in der Zukunft


def test_monat_aus_dateinamen():
    """Ab 1.3.1: Jahr vor dem Monatsnamen und Unterstriche wie in Dateinamen – vor dem Datum aus Paperless."""
    for titel in ("Abrechnung_2025_Mai_4711_Musterfirma", "Lohnabrechnung 2025 Mai",
                  "Entgelt-2025-Mai-Musterfirma", "Abrechnung_Mai_2025", "Mai.2025 Musterfirma"):
        r = lesen.abrechnung_lesen(b.OHNE_MONAT, titel, "2025-06-03", HEUTE)
        assert (r["monat"], r["monat_quelle"]) == ("2025-05", "titel"), titel
    # kein Monat: Wörter, die mit einem Monatsnamen anfangen, und Nummern sind keine Jahre
    r = lesen.abrechnung_lesen(b.OHNE_MONAT, "Abrechnung_2025_Maier_4711", "2025-06-03", HEUTE)
    assert (r["monat"], r["monat_quelle"]) == ("2025-06", "datum")


def test_art():
    assert lesen.art_finden(b.OHNE_MONAT, b.KORREKTUR_TITEL) == "korrektur"
    assert lesen.art_finden(b.OHNE_MONAT, "Abrechnung Weihnachtsgeld 2026") == "sonder"
    # Urlaubsgeld als Posten einer normalen Abrechnung ist keine Sonderzahlung
    assert lesen.art_finden("Gehaltsabrechnung Juni 2026\nUrlaubsgeld    800,00\n", "Gehaltsabrechnung") == "regulaer"


def test_lohnsteuerbescheinigung_euro_cent_spalten():
    r = lesen.lstb_lesen(b.LSTB_2025, "", "2026-02-10", HEUTE)
    w = r["werte"]
    assert r["jahr"] == 2025 and r["jahr_quelle"] == "text" and (r["von"], r["bis"]) == ("01-01", "12-31")
    assert w["brutto"] == 55080.0 and w["lohnsteuer"] == 7347.96 and w["soli"] == 0.0
    assert w["kirchensteuer"] == 587.88
    assert w["rv"] == 5122.44 and w["kv"] == 4695.60 and w["pv"] == 991.44 and w["av"] == 716.04


def test_lohnsteuerbescheinigung_komma():
    r = lesen.lstb_lesen(b.LSTB_KOMMA, "", "", HEUTE)
    assert r["jahr"] == 2025 and r["werte"]["brutto"] == 48600.0 and r["werte"]["kirchensteuer"] == 499.56
    assert lesen.lstb_lesen("Text ohne Jahr", "Lohnsteuerbescheinigung 2024", "", HEUTE)["jahr"] == 2024
    assert lesen.lstb_lesen("Text ohne Jahr", "Beleg", "2026-02-15", HEUTE)["jahr"] == 2025


@pytest.mark.parametrize(("name", "art"), [
    ("Gehaltsabrechnung", "abrechnung"), ("Lohn- und Gehaltsabrechnung", "abrechnung"), ("Gehalt", "abrechnung"),
    ("Lohnsteuerbescheinigung", "lstb"), ("Gehaltsumwandlung", ""), ("Rechnung", ""), ("Lohn", "abrechnung"),
])
def test_typ_art(name, art):
    assert lesen.typ_art(name) == art


def test_eigene_typen():
    assert lesen.typ_art("Firma Monatszettel", ["firma monatszettel"]) == "abrechnung"
    assert lesen.typ_art("Jahresmeldung", [], ["Jahresmeldung"]) == "lstb"


def test_maskiert_ohne_zahlen_und_namen():
    zeilen = lesen.maskiert(b.SPALTEN_JANUAR)
    text = "\n".join(zeilen)
    assert "Mustermann" not in text and "Musterfirma" not in text and "DE12" not in text
    assert not any(c in text for c in "12345678")
    assert "Lohnsteuer" in text and "Gesamt-Brutto" in text and "9.999,99" in text


def test_formular_scan_mit_lesefehlern():
    r = lesen.abrechnung_lesen(b.FORMULAR_SCAN, "Lohnabrechnung", "2026-01-28", HEUTE)
    w = r["werte"]
    assert r["monat"] == "2026-01" and r["monat_quelle"] == "text" and r["art"] == "regulaer"
    assert w["brutto"] == 4040.0 and w["steuer_brutto"] == 4000.0
    assert (w["lohnsteuer"], w["kirchensteuer"], w["soli"]) == (512.25, 40.98, 0.0)
    assert (w["kv"], w["pv"], w["rv"], w["av"]) == (345.42, 72.72, 375.72, 52.52)
    assert w["netto"] == 2640.39 and w["auszahlung"] == 2595.39
    assert r["jahr"]["brutto"] == 4040.0 and r["jahr"]["lohnsteuer"] == 512.25 and r["jahr"]["soli"] == 0.0


def test_lesefehler_bei_betraegen():
    assert [b[2] for b in lesen.betraege(lesen._glaetten("9.999.99 EUR 1,234,56 EUR 999.99 EUR 9.999 EUR"))] == [
        9999.99, 1234.56, 999.99]


AUSZAHLUNG_DARUNTER = """Musterfirma GmbH · Musterweg 1 · 12345 Musterstadt
Pers.-Nr. 004711          Abrechnung der Brutto/Netto-Bezüge für März 2026
Gesamt-Brutto                          4.000,00
Netto-Verdienst                        2.700,00
Auszahlungsbetrag
                                       2.650,40
Überweisung an Sparkasse Musterstadt
"""


def test_personalnummer_nur_als_kennzeichen():
    kennung, ende = lesen.personalnummer(AUSZAHLUNG_DARUNTER)
    assert len(kennung) == 8 and ende == "11" and "4711" not in kennung
    # führende Nullen und Schreibweise ändern nichts
    assert lesen.personalnummer("Personalnummer: 4711\nGehaltsabrechnung März 2026")[0] == kennung
    assert lesen.personalnummer("Personal-Nr. 4712")[0] != kennung
    assert lesen.personalnummer("Gehaltsabrechnung März 2026\nPersonengruppe 101") == ("", "")


def test_betraege_rund_um_den_auszahlungsbetrag():
    r = lesen.abrechnung_lesen(AUSZAHLUNG_DARUNTER, "", "2026-03-28", HEUTE)
    assert 2650.4 in r["kandidaten"] and r["monat"] == "2026-03" and r["pnr_ende"] == "11"


def test_auszahlung_weit_weg_vom_netto_faellt_weg():
    werte = {"brutto": 4000.0, "netto": 2700.0, "auszahlung": 350.0}
    quelle = {k: "spalte" for k in werte}
    lesen._plausibel(werte, quelle)
    assert "auszahlung" not in werte and "auszahlung" not in quelle
    werte = {"brutto": 4000.0, "netto": 2700.0, "auszahlung": 2650.4}
    lesen._plausibel(werte, {k: "zeile" for k in werte})
    assert werte["auszahlung"] == 2650.4
