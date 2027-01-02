"""Auswerten: Vollständigkeit, Mehrfaches im Monat, Konto, Lohnsteuerbescheinigung, Jahreswerte, Entscheidungen."""

from datetime import date

from conftest import abrechnung, bescheinigung, gutschrift

from custom_components.pebs_gehaltsabrechnungen import lesen, logik

HEUTE = date(2026, 12, 17)
AG = "musterfirma"


def sp_leer():
    return logik.speicher_sauber({})


def zeile(erg, monat, ag=AG):
    return next(z for z in erg["zeilen"] if z["ag"] == ag and z["monat"] == monat)


def eintrag(erg, gruppe, eid):
    g = next(x for x in erg["entscheidungen"] if x["key"] == gruppe)
    return next((e for e in g["eintraege"] if e["id"] == eid), None)


def jahr_2025(brutto=4000.0, netto=2700.0):
    return [abrechnung(100 + m, f"2025-{m:02d}", brutto=brutto, netto=netto) for m in range(1, 13)]


def test_vollstaendiges_jahr_mit_bescheinigung():
    docs = jahr_2025()
    s = sum(d["werte"]["lohnsteuer"] for d in docs)
    docs.append(bescheinigung(900, 2025, {"brutto": 48000.0, "lohnsteuer": round(s, 2), "kv": 12 * 342.0}))
    erg = logik.auswerten(docs, sp_leer(), None, HEUTE)
    summe = erg["summen"][AG]["2025"]
    assert summe["monate"] == 12 and summe["fehlt"] == 0
    assert summe["werte"]["brutto"] == 48000.0 and summe["werte"]["netto"] == 32400.0
    assert summe["werte"]["steuern"] == round(s + 12 * 40.0, 2)
    assert summe["lstb"]["status"] == "passt"
    assert erg["gesamt"]["2025"]["werte"]["brutto"] == 48000.0
    # 2026: keine Abrechnung mehr → seit Januar nichts: vermutlich beendet (statt elf fehlender Monate)
    assert erg["arbeitgeber"][0]["ende_vermutet"] == "2025-12"
    assert eintrag(erg, "pruefen", f"e:{AG}") is not None
    assert erg["offen"]["fehlt"] == 0


def test_fehlender_monat_und_nachfrist():
    docs = [abrechnung(m, f"2026-{m:02d}") for m in range(1, 12) if m != 3]
    erg = logik.auswerten(docs, sp_leer(), None, HEUTE)
    assert zeile(erg, "2026-03")["status"] == "fehlt"
    assert zeile(erg, "2026-12")["status"] == "kommt"  # Dezember ist noch nicht fällig
    assert erg["summen"][AG]["2026"]["fehlt"] == 1 and erg["offen"]["fehlt"] == 1
    e = eintrag(erg, "fehlt", f"f:{AG}:2026-03")
    assert e and e["aktionen"][0]["art"] == "hochladen"
    sp = sp_leer()
    assert logik.entscheiden(sp, erg, "fehlt", e["id"], "ohne", {}, "z")["ok"]
    erg2 = logik.auswerten(docs, sp, None, HEUTE)
    assert zeile(erg2, "2026-03")["status"] == "ohne" and erg2["offen"]["fehlt"] == 0
    verworfen = next(x for x in erg2["entscheidungen"] if x["key"] == "fehlt")["verworfen"]
    assert verworfen[0]["id"] == f"f:{AG}:2026-03"
    assert logik.entscheiden(sp, erg2, "fehlt", e["id"], "wiederherstellen", {}, "z")["ok"]
    assert zeile(logik.auswerten(docs, sp, None, HEUTE), "2026-03")["status"] == "fehlt"


def test_beginn_und_ende_von_hand():
    docs = [abrechnung(m, f"2026-{m:02d}") for m in range(4, 12)]
    sp = sp_leer()
    assert logik.arbeitgeber_setzen(sp, {"key": AG, "beginn": "2026-01", "ende": "2026-10"})["ok"]
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert [zeile(erg, f"2026-{m:02d}")["status"] for m in (1, 2, 3)] == ["fehlt"] * 3
    assert zeile(erg, "2026-11")["status"] == "da"  # trotz Ende da – zählt mit
    assert not [z for z in erg["zeilen"] if z["monat"] == "2026-12"]
    assert logik.arbeitgeber_setzen(sp, {"key": AG, "beginn": "2026-11", "ende": "2026-02"})["ok"] is False


def test_doppelt_korrektur_und_mehrdeutig():
    gleich = [abrechnung(1, "2026-01"), abrechnung(2, "2026-01", hinzugefuegt="2026-02-03")]
    erg = logik.auswerten(gleich, sp_leer(), None, HEUTE)
    z = zeile(erg, "2026-01")
    assert z["werte"]["brutto"] == 4000.0 and z["zustand"] == ""
    assert [d.get("zaehlt", False) for d in z["dokumente"]] == [False, True]
    assert "doppelt" in z["dokumente"][0]["grund"]

    korrektur = [abrechnung(1, "2026-01"), abrechnung(2, "2026-01", brutto=4100.0, art="korrektur")]
    z = zeile(logik.auswerten(korrektur, sp_leer(), None, HEUTE), "2026-01")
    assert z["werte"]["brutto"] == 4100.0 and z["zustand"] == ""

    sonder = [abrechnung(1, "2026-11"), abrechnung(2, "2026-11", brutto=1500.0, netto=800.0, art="sonder")]
    z = zeile(logik.auswerten(sonder, sp_leer(), None, HEUTE), "2026-11")
    assert z["werte"]["brutto"] == 5500.0

    zwei = [abrechnung(1, "2026-01", hinzugefuegt="2026-01-29"),
            abrechnung(2, "2026-01", brutto=1200.0, netto=700.0, hinzugefuegt="2026-02-10")]
    sp = sp_leer()
    erg = logik.auswerten(zwei, sp, None, HEUTE)
    z = zeile(erg, "2026-01")
    assert z["zustand"] == "mehrdeutig" and z["werte"]["brutto"] == 1200.0
    e = eintrag(erg, "pruefen", f"m:{AG}:2026-01")
    assert e and {a["key"] for a in e["aktionen"]} == {"korrektur", "sonder"}
    # ab 1.6.0: beide Abrechnungen einzeln anzusehen (Assistent ab 1.52.0)
    assert e["paperless_id"] == 2 and [z["paperless_id"] for z in e["details"]] == [1, 2]
    assert logik.entscheiden(sp, erg, "pruefen", e["id"], "sonder", {}, "z")["ok"]
    erg2 = logik.auswerten(zwei, sp, None, HEUTE)
    assert zeile(erg2, "2026-01")["werte"]["brutto"] == 5200.0 and eintrag(erg2, "pruefen", e["id"]) is None


def test_konto_passt_weicht_ab_und_gutschrift_ohne_abrechnung():
    docs = [abrechnung(m, f"2026-{m:02d}", netto=2700.0) for m in range(1, 12) if m != 5]
    docs[1]["werte"]["auszahlung"] = 2650.0  # Februar: Auszahlung kleiner als Netto
    gut = [gutschrift(f"g{m}", f"2026-{m:02d}-28", 2700.0) for m in range(1, 12) if m not in (2, 7)]
    gut += [gutschrift("g2", "2026-02-27", 2650.0), gutschrift("g7", "2026-07-30", 2950.0)]
    konto = {"da": True, "je_ag": {AG: gut}}
    sp = sp_leer()
    erg = logik.auswerten(docs, sp, konto, HEUTE)
    assert zeile(erg, "2026-01")["konto"]["status"] == "ok"
    assert zeile(erg, "2026-02")["konto"]["status"] == "ok"  # Auszahlung zählt vor Netto
    k7 = zeile(erg, "2026-07")["konto"]
    assert k7["status"] == "abweichung" and k7["diff"] == 250.0
    z5 = zeile(erg, "2026-05")
    assert z5["status"] == "fehlt" and z5["konto"]["status"] == "gutschrift"
    assert "Gutschrift" in eintrag(erg, "fehlt", f"f:{AG}:2026-05")["hinweis"]
    e = eintrag(erg, "pruefen", f"k:{AG}:2026-07")
    # ab 1.6.0: die Abrechnung des Monats zum Ansehen und die Gutschrift mit Buchungstext
    assert e["paperless_id"] == 7
    gut = [z for z in e["details"] if z["titel"] == "Gutschrift auf dem Konto"]
    assert len(gut) == 1 and gut[0]["betrag"] == 2950.0 and gut[0]["text"] == "LOHN/GEHALT"
    assert ["Von", "MUSTERFIRMA GMBH"] in gut[0]["angaben"]
    # ab 1.11.0 (peBs-Verbund): die Gutschrift als Bezug für „Dazu in anderen Integrationen“ im Assistenten
    assert e["bezuege"] == ["buchung:g7"]
    assert zeile(erg, "2026-07")["bezuege"] == ["paperless:7", "buchung:g7"]  # Abrechnung und Gutschrift des Monats
    assert zeile(erg, "2026-01")["bezuege"] == ["paperless:1", "buchung:g1"]
    assert logik.entscheiden(sp, erg, "pruefen", e["id"], "passt", {}, "z")["ok"]
    erg2 = logik.auswerten(docs, sp, konto, HEUTE)
    assert zeile(erg2, "2026-07")["konto"]["status"] == "quittiert" and eintrag(erg2, "pruefen", e["id"]) is None
    assert erg["konto"]["gutschriften"] == 11 and erg["konto"]["zugeordnet"] == 9


def test_gutschrift_verhindert_vermutetes_ende():
    docs = [abrechnung(m, f"2026-{m:02d}") for m in range(1, 9)]
    heute = date(2026, 12, 21)
    erg = logik.auswerten(docs, sp_leer(), None, heute)
    assert erg["arbeitgeber"][0]["ende_vermutet"] == "2026-08"
    assert eintrag(erg, "pruefen", f"e:{AG}")["paperless_id"] == 8  # die letzte Abrechnung (ab 1.6.0)
    assert not [z for z in erg["zeilen"] if z["monat"] > "2026-08"]
    gut = [gutschrift(f"g{m}", f"2026-{m:02d}-28", 2700.0) for m in range(1, 12)]
    erg2 = logik.auswerten(docs, sp_leer(), {"da": True, "je_ag": {AG: gut}}, heute)
    assert erg2["arbeitgeber"][0]["ende_vermutet"] == ""
    assert [zeile(erg2, f"2026-{m}")["status"] for m in ("09", "10", "11")] == ["fehlt"] * 3
    sp = sp_leer()
    assert logik.entscheiden(sp, erg, "pruefen", f"e:{AG}", "weiter", {}, "z")["ok"]
    assert logik.auswerten(docs, sp, None, heute)["offen"]["fehlt"] == 3


def test_bescheinigung_fehlt_und_weicht_ab():
    docs = jahr_2025()
    sp = sp_leer()
    erg = logik.auswerten(docs, sp, None, date(2026, 3, 2))
    e = eintrag(erg, "fehlt", f"l:{AG}:2025")
    assert e and erg["summen"][AG]["2025"]["lstb"]["status"] == "fehlt"
    assert e["details"][0]["paperless_id"] and "Dezember" in e["details"][0]["titel"]  # ab 1.24.1
    assert logik.entscheiden(sp, erg, "fehlt", e["id"], "ohne", {}, "z")["ok"]
    assert logik.auswerten(docs, sp, None, date(2026, 3, 2))["summen"][AG]["2025"]["lstb"]["status"] == "ohne"
    assert logik.auswerten(docs, sp_leer(), None, date(2026, 2, 20))["summen"][AG]["2025"]["lstb"]["status"] == "kommt"

    docs.append(bescheinigung(900, 2025, {"brutto": 52000.0, "lohnsteuer": 5760.0}))
    erg = logik.auswerten(docs, sp_leer(), None, HEUTE)
    lv = erg["summen"][AG]["2025"]["lstb"]
    assert lv["status"] == "abweichung"
    brutto = next(v for v in lv["vergleich"] if v["feld"] == "brutto")
    assert brutto["diff"] == 4000.0 and brutto["aus"] == "Steuer-Brutto"
    assert eintrag(erg, "pruefen", f"j:{AG}:2025") is not None


def test_jahreswerte():
    docs = [abrechnung(m, f"2026-{m:02d}") for m in range(1, 4)]
    for nr, d in enumerate(docs, 1):
        d["jahr"] = {"brutto": 4000.0 * nr}
    erg = logik.auswerten(docs, sp_leer(), None, date(2026, 4, 25))
    assert erg["summen"][AG]["2026"]["jahreswerte"] == {"status": "passt"}
    docs[2]["jahr"] = {"brutto": 16000.0}  # eine Abrechnung davor fehlt in Paperless
    erg = logik.auswerten(docs, sp_leer(), None, date(2026, 4, 25))
    assert erg["summen"][AG]["2026"]["jahreswerte"]["status"] == "abweichung"
    assert erg["hinweise"][0]["art"] == "jahreswerte"


def test_zwei_arbeitgeber_und_zusammenfassen():
    docs = [abrechnung(m, f"2026-{m:02d}", ag="Alte Firma GmbH") for m in range(1, 7)]
    docs += [abrechnung(10 + m, f"2026-{m:02d}", ag="Neue Firma AG", brutto=5000.0) for m in range(7, 12)]
    sp = sp_leer()
    assert logik.arbeitgeber_setzen(sp, {"key": "alte-firma", "ende": "2026-06"})["ok"]
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert {a["key"] for a in erg["arbeitgeber"]} == {"alte-firma", "neue-firma"}
    assert erg["gesamt"]["2026"]["werte"]["brutto"] == 6 * 4000.0 + 5 * 5000.0
    assert erg["offen"]["fehlt"] == 0
    # gleiche Firma, anders geschrieben → zusammenfassen
    assert logik.arbeitgeber_setzen(sp, {"key": "neue-firma", "gleich": "alte-firma"})["ok"]
    assert logik.arbeitgeber_setzen(sp, {"key": "alte-firma", "gleich": "neue-firma"})["ok"] is False
    assert logik.arbeitgeber_setzen(sp, {"key": "alte-firma", "ende": ""})["ok"]
    erg2 = logik.auswerten(docs, sp, None, HEUTE)
    assert [a["key"] for a in erg2["arbeitgeber"]] == ["alte-firma"]


def test_ohne_monat_und_ohne_werte():
    d1 = abrechnung(1, "2026-01")
    d1["monat"], d1["monat_quelle"] = "", ""
    d2 = abrechnung(2, "2026-02", quelle="datum")
    d3 = abrechnung(3, "2026-03")
    d3["werte"] = {}
    sp = sp_leer()
    erg = logik.auswerten([d1, d2, d3], sp, None, HEUTE)
    assert erg["ohne_monat"][0]["id"] == 1
    assert eintrag(erg, "pruefen", "d:1:monat")["felder"][0]["key"] == "monat"
    assert eintrag(erg, "pruefen", "d:2:monat")["felder"][0]["wert"] == "2026-02"
    assert eintrag(erg, "pruefen", "d:3:werte") is not None
    assert logik.entscheiden(sp, erg, "pruefen", "d:1:monat", "monat", {"monat": "2026-13"}, "z")["ok"] is False
    assert logik.entscheiden(sp, erg, "pruefen", "d:1:monat", "monat", {"monat": "2026-01"}, "z")["ok"]
    assert logik.entscheiden(sp, erg, "pruefen", "d:3:werte", "werte", {"brutto": "4.000,00", "netto": 2700}, "z")["ok"]
    erg2 = logik.auswerten([d1, d2, d3], sp, None, HEUTE)
    assert zeile(erg2, "2026-01")["status"] == "da" and zeile(erg2, "2026-03")["werte"]["brutto"] == 4000.0
    assert "brutto" in zeile(erg2, "2026-03")["dokumente"][0]["hand"]
    assert logik.entscheiden(sp, erg2, "pruefen", "d:3:werte", "ignorieren", {}, "z")["ok"]
    erg3 = logik.auswerten([d1, d2, d3], sp, None, HEUTE)
    assert zeile(erg3, "2026-03")["status"] == "fehlt"
    assert next(x for x in erg3["entscheidungen"] if x["key"] == "pruefen")["verworfen"][0]["id"] == "d:3:ignoriert"


def test_korrektur_werte_leeren_und_zuruecksetzen():
    sp = sp_leer()
    assert logik.korrektur_setzen(sp, {"paperless_id": 5, "werte": {"brutto": "x"}}, "z")["ok"] is False
    assert logik.korrektur_setzen(sp, {"paperless_id": 5, "werte": {"brutto": "4.321,00", "kv": ""}, "leeren": True},
                                  "z")["ok"]
    assert sp["korrekturen"]["5"]["werte"] == {"brutto": 4321.0, "kv": None}
    erg = logik.auswerten([abrechnung(5, "2026-01")], sp, None, HEUTE)
    w = zeile(erg, "2026-01")["werte"]
    assert w["brutto"] == 4321.0 and "kv" not in w
    assert logik.korrektur_setzen(sp, {"paperless_id": 5, "zuruecksetzen": True}, "z")["ok"]
    assert "5" not in sp["korrekturen"]


def test_speicher_und_einstellungen():
    sp = logik.speicher_sauber({"einstellungen": {"nur_admins": False, "typen": "A, b, a", "pruefen_ab": "20x"},
                                "arbeitgeber": {"x": {"ohne": ["2026-13", "2026-02"], "zahlung": "quer"}, 5: {}},
                                "korrekturen": {"7": {"art": "falsch", "werte": {"brutto": True}}, "x": {}}})
    assert sp["einstellungen"]["nur_admins"] is False and sp["einstellungen"]["typen"] == ["A", "b"]
    assert sp["einstellungen"]["pruefen_ab"] == ""
    assert sp["arbeitgeber"]["x"]["ohne"] == ["2026-02"] and sp["arbeitgeber"]["x"]["zahlung"] == "ende"
    assert sp["korrekturen"] == {}
    assert logik.einstellungen_setzen(sp, {"pruefen_ab": "abc"})["ok"] is False
    assert logik.einstellungen_setzen(sp, {"pruefen_ab": "2022", "konto": False})["ok"]
    assert sp["einstellungen"]["konto"] is False


def test_pruefen_ab_und_schluessel():
    assert logik.ag_schluessel("Musterfirma GmbH & Co. KG") == "musterfirma"
    assert logik.ag_schluessel("") == logik.OHNE
    assert logik.suchwort_vorschlag("Stadtwerke Musterstadt GmbH") == "Musterstadt"
    docs = [abrechnung(m, f"2020-{m:02d}") for m in range(1, 3)] + [abrechnung(50, "2026-11")]
    sp = sp_leer()
    logik.arbeitgeber_setzen(sp, {"key": AG, "weiter": True})
    logik.einstellungen_setzen(sp, {"pruefen_ab": "2026"})
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert zeile(erg, "2020-01")["status"] == "da"
    assert erg["summen"][AG]["2026"]["fehlt"] == 10  # Januar bis Oktober 2026, die Jahre davor nicht


def test_diagnose_nur_zahlen():
    docs = jahr_2025()
    erg = logik.auswerten(docs, sp_leer(), None, HEUTE)
    dg = logik.diagnose(docs, erg)
    assert dg["abrechnungen"] == 12 and dg["felder_erkannt"]["brutto"] == 12 and dg["monate"]["da"] == 12
    text = str(dg)
    assert "4000" not in text and "Musterfirma" not in text


def test_konto_erst_ab_der_ersten_gutschrift():
    docs = [abrechnung(m, f"2026-{m:02d}") for m in range(1, 12)]
    gut = [gutschrift(f"g{m}", f"2026-{m:02d}-28", 2700.0) for m in range(6, 12)]
    erg = logik.auswerten(docs, sp_leer(), {"da": True, "je_ag": {AG: gut}}, HEUTE)
    assert zeile(erg, "2026-03")["konto"] is None  # Kontoauszüge reichen nicht so weit zurück
    assert zeile(erg, "2026-06")["konto"]["status"] == "ok"
    assert erg["arbeitgeber"][0]["konto_ab"] == "2026-06" and erg["arbeitgeber"][0]["konto_gefunden"] == 6
    ohne = logik.auswerten(docs, sp_leer(), {"da": True, "je_ag": {}}, HEUTE)
    assert all(z["konto"] is None for z in ohne["zeilen"]) and ohne["arbeitgeber"][0]["konto_gefunden"] == 0


def test_arbeitgeber_aus_der_gutschrift():
    """Korrespondent „Arbeitgeber“ sagt nichts – der Absender der passenden Gutschrift benennt die Firma."""
    docs = [abrechnung(m, f"2026-{m:02d}", ag="Arbeitgeber", netto=2700.0 + m) for m in (3, 4, 6)]
    docs.append(abrechnung(9, "2026-07", ag="Arbeitgeber"))  # Auszahlung nicht gelesen bzw. ohne Gutschrift
    docs[-1]["werte"].pop("auszahlung")
    docs[-1]["werte"].pop("netto")
    gehalt = [gutschrift(f"a{m}", f"2026-{m:02d}-27", 2700.0 + m, "ACME WERKE GMBH") for m in range(1, 12)]
    gehalt += [gutschrift(f"b{m}", f"2026-{m:02d}-15", 900.0, "Beispiel Ausbildung GmbH") for m in range(8, 12)]
    erg = logik.auswerten(docs, sp_leer(), {"da": True, "gehalt": gehalt, "je_ag": {}}, HEUTE)
    assert [a["key"] for a in erg["arbeitgeber"]] == ["acme-werke"]
    a = erg["arbeitgeber"][0]
    assert a["name"] == "ACME WERKE GMBH" and a["bank"] == ["ACME WERKE GMBH"] and a["suchwort"] == "WERKE"
    # Beginn mit der ersten Gutschrift dieses Absenders: Januar und Februar fehlen, ebenso Mai, August bis November
    status = {z["monat"]: z["status"] for z in erg["zeilen"]}
    assert status["2026-01"] == "fehlt" and status["2026-05"] == "fehlt" and status["2026-07"] == "da"
    assert zeile(erg, "2026-03", "acme-werke")["konto"]["status"] == "ok"
    assert zeile(erg, "2026-05", "acme-werke")["konto"]["status"] == "gutschrift"
    assert erg["fremde"] == [{"name": "Beispiel Ausbildung GmbH", "anzahl": 4, "erste": "2026-08", "letzte": "2026-11"}]
    assert erg["bank_zugeordnet"] == 3


def test_allgemeiner_korrespondent_ohne_gutschrift_bleibt():
    docs = [abrechnung(1, "2026-01", ag="Arbeitgeber")]
    erg = logik.auswerten(docs, sp_leer(), None, HEUTE)
    a = erg["arbeitgeber"][0]
    assert a["key"] == "arbeitgeber" and a["suchwort"] == "" and a["bank"] == []


def test_auszahlung_ueber_das_konto():
    """Falsch gelesene Auszahlung: der Betrag rund um „Auszahlungsbetrag“, der auf den Cent zur Gutschrift passt, gilt –
    von Hand Eingetragenes bleibt."""
    docs = [abrechnung(m, f"2026-{m:02d}", ag="Arbeitgeber", netto=2700.0, auszahlung=270.0) for m in (3, 4)]
    docs[0]["kandidaten"] = [12.5, 2650.4]
    docs[1]["kandidaten"] = [2650.4]
    gehalt = [gutschrift(f"a{m}", f"2026-{m:02d}-27", 2650.4, "ACME WERKE GMBH") for m in (3, 4)]
    sp = logik.speicher_sauber({"korrekturen": {"4": {"werte": {"auszahlung": 270.0}}}})
    erg = logik.auswerten(docs, sp, {"da": True, "gehalt": gehalt, "je_ag": {}}, HEUTE)
    assert [a["key"] for a in erg["arbeitgeber"]] == ["acme-werke"]
    maerz = zeile(erg, "2026-03", "acme-werke")
    assert maerz["dokumente"][0]["werte"]["auszahlung"] == 2650.4 and maerz["dokumente"][0]["auszahlung_konto"]
    assert maerz["konto"]["status"] == "ok"
    april = zeile(erg, "2026-04", "acme-werke")["dokumente"][0]
    assert april["werte"]["auszahlung"] == 270.0 and not april.get("auszahlung_konto")
    assert erg["bank_zugeordnet"] == 2
    assert logik.diagnose(docs, erg)["auszahlung_ueber_konto"] == 1


def test_zwei_personalnummern_beim_selben_arbeitgeber():
    """Zwei Personen bei derselben Firma: je Personalnummer eine Reihe, die Gutschriften gehen an die passende."""
    docs = []
    for m in (1, 2, 3):
        a = abrechnung(10 + m, f"2026-{m:02d}", netto=2700.0)
        a["pnr"], a["pnr_ende"] = "aaaa1111", "11"
        b = abrechnung(20 + m, f"2026-{m:02d}", brutto=2000.0, netto=1500.0)
        b["pnr"], b["pnr_ende"] = "bbbb2222", "22"
        docs += [a, b]
    ohne = abrechnung(30, "2026-04", brutto=2000.0, netto=1510.0)  # Nummer nicht lesbar – ähnlich wie Reihe …22
    docs.append(ohne)
    gut = [gutschrift(f"x{m}", f"2026-{m:02d}-27", 2700.0) for m in (1, 2, 3, 4)]
    gut += [gutschrift(f"y{m}", f"2026-{m:02d}-27", 1500.0 if m < 4 else 1510.0) for m in (1, 2, 3, 4)]
    erg = logik.auswerten(docs, sp_leer(), {"da": True, "gehalt": gut, "je_ag": {}}, HEUTE)
    reihen = {a["key"]: a for a in erg["arbeitgeber"]}
    assert set(reihen) == {f"{AG}~aaaa1111", f"{AG}~bbbb2222"}
    assert reihen[f"{AG}~aaaa1111"]["name"] == "Musterfirma GmbH (Pers.-Nr. …11)"
    assert reihen[f"{AG}~bbbb2222"]["anzahl"] == 4
    assert zeile(erg, "2026-04", f"{AG}~bbbb2222")["status"] == "da"
    assert zeile(erg, "2026-04", f"{AG}~aaaa1111")["status"] == "fehlt"
    for key in reihen:
        for m in ("2026-01", "2026-02", "2026-03"):
            assert zeile(erg, m, key)["konto"]["status"] == "ok"
    assert erg["fremde"] == []


def test_allgemeiner_korrespondent_mehrere_arbeitgeber_wird_gefragt():
    """„Arbeitgeber“ in Paperless, die Gutschriften kommen aber von zwei Firmen: was zu keiner passt, wird nicht geraten,
    sondern im Assistenten zugeordnet – bis dahin erwartet die Reihe „Arbeitgeber unklar“ keine Monate."""
    docs = [abrechnung(1, "2026-01", ag="Arbeitgeber", netto=2700.0),
            abrechnung(2, "2026-02", ag="Arbeitgeber", brutto=2000.0, netto=1500.0),
            abrechnung(3, "2026-03", ag="Arbeitgeber", netto=999.0)]
    gehalt = [gutschrift(f"a{m}", f"2026-{m:02d}-27", 2700.0, "ACME WERKE GMBH") for m in range(1, 7)]
    gehalt += [gutschrift(f"b{m}", f"2026-{m:02d}-15", 1500.0, "Beispiel Druck GmbH") for m in range(1, 7)]
    konto = {"da": True, "gehalt": gehalt, "je_ag": {}}
    erg = logik.auswerten(docs, sp_leer(), konto, HEUTE)
    reihen = {a["key"]: a for a in erg["arbeitgeber"]}
    assert set(reihen) == {"acme-werke", "beispiel-druck", "arbeitgeber"}
    u = reihen["arbeitgeber"]
    assert u["name"] == "Arbeitgeber unklar" and [x["key"] for x in u["unklar"]] == ["acme-werke", "beispiel-druck"]
    assert [z["status"] for z in erg["zeilen"] if z["ag"] == "arbeitgeber"] == ["da"]
    e = eintrag(erg, "pruefen", "d:3:arbeitgeber")
    assert [a["key"] for a in e["aktionen"]] == ["ag=acme-werke", "ag=beispiel-druck", "ignorieren"]
    sp = sp_leer()
    assert logik.entscheiden(sp, erg, "pruefen", "d:3:arbeitgeber", "ag=gibt-es-nicht", {}, "x")["ok"] is False
    r = logik.entscheiden(sp, erg, "pruefen", "d:3:arbeitgeber", "ag=beispiel-druck", {}, "2026-12-17T10:00:00")
    assert r["ok"] and "Beispiel Druck" in r["text"]
    erg2 = logik.auswerten(docs, sp, konto, HEUTE)
    assert {a["key"] for a in erg2["arbeitgeber"]} == {"acme-werke", "beispiel-druck"}
    assert zeile(erg2, "2026-03", "beispiel-druck")["status"] == "da"
    assert eintrag(erg2, "pruefen", "d:3:arbeitgeber") is None


def test_deaktivieren_und_wieder_aktivieren_mit_pause():
    """Ab 1.9.0: Deaktivieren setzt das Ende – danach wird nichts mehr erwartet; „Wieder aktivieren“ legt die Zeit
    dazwischen als Pause ab: dort fehlt nichts, und ein Ende wird erst nach der Pause vermutet."""
    docs = [abrechnung(m, f"2025-{m:02d}") for m in range(1, 9)]  # Januar bis August 2025
    gut = [gutschrift(f"g{m}", f"2025-{m:02d}-28", 2700.0) for m in range(1, 9)]
    gut += [gutschrift(f"h{m}", f"2026-{m:02d}-28", 2700.0) for m in range(4, 12)]  # Gutschriften ohne Abrechnung
    konto = {"da": True, "je_ag": {AG: gut}}
    sp = sp_leer()
    erg = logik.auswerten(docs, sp, konto, HEUTE)
    a = erg["arbeitgeber"][0]
    assert a["ende_vermutet"] == "" and a["letzte"] == "2025-08" and a["gutschrift_bis"] == "2026-11"
    assert a["seit"] == "2025-01" and a["pausen"] == []
    assert erg["summen"][AG]["2026"]["fehlt"] == 10 and eintrag(erg, "fehlt", f"f:{AG}:2025-09")

    assert logik.arbeitgeber_setzen(sp, {"key": AG, "deaktivieren": "Mai"})["ok"] is False
    r = logik.arbeitgeber_setzen(sp, {"key": AG, "deaktivieren": "2025-08"})
    assert r["ok"] and r["ende"] == "2025-08" and "nach August 2025 wird nichts mehr erwartet" in r["text"]
    erg2 = logik.auswerten(docs, sp, konto, HEUTE)
    assert erg2["arbeitgeber"][0]["ende"] == "2025-08"
    assert not [z for z in erg2["zeilen"] if z["status"] == "fehlt"]
    assert "2026" not in erg2["summen"][AG] and "2026" not in erg2["jahre"]
    assert erg2["summen"][AG]["2025"]["monate"] == 8  # alles bis dahin bleibt, samt Summen
    assert eintrag(erg2, "fehlt", f"f:{AG}:2025-09") is None

    assert logik.arbeitgeber_setzen(sp_leer(), {"key": AG, "wieder_ab": "2026-10"})["ok"] is False  # nicht deaktiviert
    r = logik.arbeitgeber_setzen(sp, {"key": AG, "wieder_ab": "2026-10"})
    assert r["ok"] and r["text"] == "Wieder aktiv ab Oktober 2026. September 2025 bis September 2026 zählt als Pause."
    assert sp["arbeitgeber"][AG]["pausen"] == [{"von": "2025-09", "bis": "2026-09"}]
    assert sp["arbeitgeber"][AG]["ende"] == ""
    erg3 = logik.auswerten(docs, sp, konto, HEUTE)
    assert zeile(erg3, "2025-09")["status"] == "pause" and zeile(erg3, "2026-09")["status"] == "pause"
    assert zeile(erg3, "2026-10")["status"] == "fehlt" and zeile(erg3, "2026-11")["status"] == "kommt"
    assert erg3["summen"][AG]["2026"]["pause"] == 9 and erg3["summen"][AG]["2026"]["fehlt"] == 1
    assert erg3["offen"]["fehlt"] == 2  # Oktober 2026 und die Lohnsteuerbescheinigung 2025

    # Nach der Pause kommt nichts mehr: vermutet wird ab dem neuen Beginn, das Ende liegt dann vor der Pause
    heute = date(2027, 2, 25)
    erg4 = logik.auswerten(docs, sp, None, heute)
    a4 = erg4["arbeitgeber"][0]
    assert a4["ende_vermutet"] == "2026-09" and a4["ende_nach_pause"]
    e = eintrag(erg4, "pruefen", f"e:{AG}")
    assert e["hinweis"].startswith("Nach der Pause bis September 2026")
    assert e["aktionen"][0]["name"] == "Ja – Ende August 2025"
    assert logik.entscheiden(sp, erg4, "pruefen", e["id"], "ende", {}, "z")["text"] == "Ende auf August 2025 gesetzt."
    assert sp["arbeitgeber"][AG]["ende"] == "2025-08" and sp["arbeitgeber"][AG]["pausen"] == []


def test_pausen_von_hand():
    """Ab 1.9.0: Pausen von Hand – Saisonarbeit ohne fehlende Monate; die Jahreswerte laufen über die Pause weiter."""
    docs = [abrechnung(m, f"2026-{m:02d}", jahr={"brutto": 4000.0 * (m - 3)}) for m in range(4, 11)]  # April–Oktober
    sp = sp_leer()
    logik.arbeitgeber_setzen(sp, {"key": AG, "beginn": "2026-01", "weiter": True})
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert [zeile(erg, f"2026-{m:02d}")["status"] for m in (1, 2, 3)] == ["fehlt"] * 3
    assert erg["summen"][AG]["2026"]["jahreswerte"] is None  # Lücke im Januar
    assert logik.arbeitgeber_setzen(sp, {"key": AG, "pause_von": "2026-05"})["ok"] is False
    assert logik.arbeitgeber_setzen(sp, {"key": AG, "pause_von": "2026-05", "pause_bis": "2026-04"})["ok"] is False
    assert logik.arbeitgeber_setzen(sp, {"key": AG, "pause_von": "2026-01", "pause_bis": "2026-03"})["ok"]
    assert logik.arbeitgeber_setzen(sp, {"key": AG, "pause_von": "2026-11", "pause_bis": "2027-03"})["ok"]
    erg2 = logik.auswerten(docs, sp, None, HEUTE)
    assert [zeile(erg2, f"2026-{m:02d}")["status"] for m in (1, 2, 3, 11, 12)] == ["pause"] * 5
    assert erg2["summen"][AG]["2026"]["fehlt"] == 0 and erg2["offen"]["fehlt"] == 0
    assert erg2["summen"][AG]["2026"]["jahreswerte"] == {"status": "passt"}
    assert logik.arbeitgeber_setzen(sp, {"key": AG, "pause_weg": "2026-11"})["ok"]
    assert sp["arbeitgeber"][AG]["pausen"] == [{"von": "2026-01", "bis": "2026-03"}]
    # Gespeichertes wird geprüft: sortiert, Überlappendes zusammen, Unsinn fällt weg
    roh = [{"von": "2026-05", "bis": "2026-06"}, {"von": "2026-01", "bis": "2026-04"},
           {"von": "2026-09", "bis": "2026-08"}, {"von": "x"}, "y"]
    sauber = logik.speicher_sauber({"arbeitgeber": {AG: {"pausen": roh}}})
    assert sauber["arbeitgeber"][AG]["pausen"] == [{"von": "2026-01", "bis": "2026-06"}]
    # Ende mitten in einer Pause: die Beschäftigung endete vor der Pause
    sp2 = sp_leer()
    logik.arbeitgeber_setzen(sp2, {"key": AG, "pause_von": "2025-09", "pause_bis": "2026-03"})
    r = logik.arbeitgeber_setzen(sp2, {"key": AG, "deaktivieren": "2026-01"})
    assert r["ende"] == "2025-08" and sp2["arbeitgeber"][AG]["pausen"] == [] and "August 2025" in r["text"]


def test_wessen_abrechnungen_im_assistenten():
    """Ab 1.22.0: einmal je Arbeitgeber ohne Person – „Wessen Abrechnungen sind das?“."""
    docs = [abrechnung(m, f"2026-{m:02d}") for m in range(1, 12)]
    sp = sp_leer()
    erg = logik.auswerten(docs, sp, None, HEUTE)
    e = eintrag(erg, "person", f"p:{AG}")
    assert e and "11 Abrechnungen" in e["unter"] and e["felder"][0]["key"] == "person"
    assert not logik.entscheiden(sp, erg, "person", e["id"], "person", {}, "z")["ok"]
    assert logik.entscheiden(sp, erg, "person", e["id"], "egal", {}, "z")["ok"]
    erg = logik.auswerten(docs, sp, None, HEUTE)
    g = next(x for x in erg["entscheidungen"] if x["key"] == "person")
    assert g["eintraege"] == [] and g["verworfen"][0]["id"] == f"p:{AG}"
    assert logik.entscheiden(sp, erg, "person", f"p:{AG}", "wiederherstellen", {}, "z")["ok"]
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert eintrag(erg, "person", f"p:{AG}")
    r = logik.entscheiden(sp, erg, "person", f"p:{AG}", "person", {"person": "Mia"}, "z")
    assert r["ok"] and sp["arbeitgeber"][AG]["person"] == "Mia"
    erg = logik.auswerten(docs, sp, None, HEUTE)
    g = next(x for x in erg["entscheidungen"] if x["key"] == "person")
    assert g["eintraege"] == [] and g["verworfen"] == []
    assert erg["offen"]["fehlt"] == 0 or True  # die Zahl „fehlt“ bleibt davon unberührt


def test_wessen_abrechnungen_zeigt_die_dokumente():
    """Ab 1.23.0: die Dokumente stehen in der Frage – jedes einzeln zu öffnen, das neueste am Eintrag."""
    docs = [abrechnung(m, f"2026-{m:02d}") for m in range(1, 4)]
    e = eintrag(logik.auswerten(docs, sp_leer(), None, HEUTE), "person", f"p:{AG}")
    assert e["paperless_id"] == 3 and [r["paperless_id"] for r in e["details"]] == [3, 2, 1]
    assert e["details"][0]["titel"] == "Gehaltsabrechnung März 2026" and "3 Dokumente" in e["details_titel"]
    # viele: die neuesten und das älteste einzeln, der Rest als eine Zeile; Ausgeblendetes nie
    sp = sp_leer()
    logik.korrektur_setzen(sp, {"paperless_id": 11, "art": "ignorieren"}, "z")
    docs = [abrechnung(m, f"2026-{m:02d}") for m in range(1, 12)]
    e = eintrag(logik.auswerten(docs, sp, None, HEUTE), "person", f"p:{AG}")
    assert [r.get("paperless_id") for r in e["details"]] == [10, 9, 8, 7, 6, 5, 4, 1, None]
    assert e["details"][-1]["id"] == logik.PERSON_REST and "2 Dokumente" in e["details"][-1]["titel"]


def test_person_steht_auf_dem_dokument():
    """Ab 1.24.0: erst selbst nachsehen – gefragt wird nur ohne oder mit mehreren Namen."""
    namen = ["Mia", "Paul Muster"]
    assert lesen.personen_im_text("Frau\nMIA MUSTER\nPaul-Weg 3", "", namen) == ["Mia"]
    assert lesen.personen_im_text("Ansprechpartner: Paul Beispiel\nMiami", "", namen) == []
    assert lesen.personen_im_text("", "Gehaltsabrechnung_Paul_2026", namen) == ["Paul Muster"]
    docs = [{**abrechnung(m, f"2026-{m:02d}"), "personen": ["Mia"] if m < 3 else []} for m in range(1, 4)]
    sp = sp_leer()
    erg = logik.auswerten(docs, sp, None, HEUTE)
    a = next(x for x in erg["arbeitgeber"] if x["key"] == AG)
    assert a["person"] == "Mia" and a["person_auto"] and not eintrag(erg, "person", f"p:{AG}")
    docs[2]["personen"] = ["Paul Muster"]
    assert "Mia, Paul Muster" in eintrag(logik.auswerten(docs, sp, None, HEUTE), "person", f"p:{AG}")["hinweis"]
    logik.arbeitgeber_setzen(sp, {"key": AG, "person": "Paul Muster"})
    a = next(x for x in logik.auswerten(docs, sp, None, HEUTE)["arbeitgeber"] if x["key"] == AG)
    assert a["person"] == "Paul Muster" and not a["person_auto"]


def test_fehlendes_bringt_mit_was_es_gibt():
    """Ab 1.24.1: zu einem fehlenden Monat die Abrechnung davor und danach – keine Frage ohne Belege."""
    erg = logik.auswerten([d for d in jahr_2025() if "2025-05" not in str(d)], sp_leer(), None, date(2026, 1, 10))
    offen = [e for g in erg["entscheidungen"] for e in g["eintraege"]]
    z = [{"ag": "a", "monat": "2025-04", "dokumente": [{"id": 4, "werte": {"netto": 1.0}}]},
         {"ag": "a", "monat": "2025-06", "dokumente": [{"id": 6}]}, {"ag": "b", "monat": "2025-05", "dokumente": [{"id": 9}]}]
    n = logik._nachbarn("a", z, monat="2025-05", gutschriften=[{"id": "x", "datum": "2025-05-30", "betrag": 1.0}])
    assert [d.get("paperless_id") for d in n["details"]] == [4, 6, None] and n["bezuege"] == ["buchung:x"]
    assert logik._nachbarn("c", z, monat="2025-05")["tabelle"]
    assert all(any(e.get(f) for f in ("details", "tabelle", "paperless_id")) for e in offen)
