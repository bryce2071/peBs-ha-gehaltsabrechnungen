"""Claude liest Scans (ab 1.4.0): Dokumente mit nicht lesbaren Werten gehen an peBs Assistent (werte_lesen), Claudes
Werte kommen als Vorschlag unter „Zu entscheiden“ und zählen erst nach „Übernehmen“. Alle Daten frei erfunden."""

from datetime import date

from conftest import abrechnung, bescheinigung, gutschrift

from custom_components.pebs_gehaltsabrechnungen import logik

HEUTE = date(2026, 12, 17)


def _eintrag(erg, eid):
    g = next(x for x in erg["entscheidungen"] if x["key"] == "pruefen")
    return next((e for e in g["eintraege"] if e["id"] == eid), None)


def _docs():
    gut = abrechnung(101, "2026-01", brutto=4000.0, netto=2700.0)
    scan = abrechnung(102, "2026-02")
    scan["werte"] = {"lohnsteuer": 480.0}  # Texterkennung: fast nichts gelesen
    halb = abrechnung(103, "2026-03")
    for f in ("lohnsteuer", "soli", "kirchensteuer", "kv", "rv", "av", "pv"):
        halb["werte"].pop(f)  # Brutto, Netto, Auszahlung da – aber weder Steuern noch Abzüge
    lstb = bescheinigung(200, 2025, {"brutto": 48000.0})
    return [gut, scan, halb, lstb]


def test_welche_dokumente_an_claude_gehen():
    sp = logik.speicher_sauber({})
    assert sp["einstellungen"]["claude_lesen"] is True and sp["lesen"] == {}
    erg = logik.auswerten(_docs(), sp, None, HEUTE)
    anfragen = erg["lesen_anfragen"]
    assert [a["pid"] for a in anfragen] == [103, 102, 200]  # die neueste zuerst; die gut gelesene nicht
    scan = anfragen[1]
    assert scan["schluessel"] == "d102" and scan["titel"] == "Gehaltsabrechnung Februar 2026"
    assert [f["key"] for f in scan["felder"]][:3] == ["monat", "brutto", "steuer_brutto"] and len(scan["felder"]) == 12
    assert "Jahreswerte" in scan["hinweis"] and "Arbeitgeberanteile" in scan["hinweis"]
    lstb = anfragen[2]
    assert lstb["titel"] == "Lohnsteuerbescheinigung 2025" and lstb["felder"][0] == {
        "key": "jahr", "name": "Jahr der Bescheinigung", "typ": "jahr"}
    assert "Zeile 23 a" in lstb["hinweis"]
    # schon angefragt → nicht noch einmal; von Hand Eingetragenes → nicht; aus → nur „neu“ (Knopf)
    logik.lesen_angefragt(sp, scan, {"ok": True, "auftrag": "q1"}, "2026-12-17T10:00:00+01:00")
    logik.korrektur_setzen(sp, {"paperless_id": "103", "werte": {"lohnsteuer": "500,00"}}, "z")
    assert [a["pid"] for a in logik.auswerten(_docs(), sp, None, HEUTE)["lesen_anfragen"]] == [200]
    sp["einstellungen"]["claude_lesen"] = False
    assert logik.auswerten(_docs(), sp, None, HEUTE)["lesen_anfragen"] == []
    sp["lesen"]["101"] = {"status": "neu", "zeit": "z"}
    assert [a["pid"] for a in logik.auswerten(_docs(), sp, None, HEUTE)["lesen_anfragen"]] == [101]
    assert logik.einstellungen_setzen(sp, {"claude_lesen": True})["einstellungen"]["claude_lesen"] is True


def test_stand_und_vorschlag_unter_zu_entscheiden():
    sp = logik.speicher_sauber({})
    docs = _docs()
    erg = logik.auswerten(docs, sp, None, HEUTE)
    for a in erg["lesen_anfragen"]:
        logik.lesen_angefragt(sp, a, {"ok": True, "auftrag": f"q{a['pid']}"}, "2026-12-17T10:00:00+01:00")
    erg = logik.auswerten(docs, sp, None, HEUTE)
    nicht = _eintrag(erg, "d:102:werte")
    assert "Claude soll die Werte aus dem Scan lesen" in nicht["hinweis"]
    assert "neu_lesen" not in [a["key"] for a in nicht["aktionen"]]  # Claude ist schon dran
    assert erg["lesen"]["angefragt"] == 3 and erg["lesen"]["vorschlaege"] == 0

    stand = [{"schluessel": "d102", "auftrag": "q102", "status": "beantwortet", "beantwortet": "2026-12-17T11:00:00",
              "werte": {"monat": "2026-02", "brutto": 4000.0, "steuer_brutto": 4000.0, "lohnsteuer": 480.0,
                        "soli": None, "kirchensteuer": None, "kv": 342.0, "rv": 372.0, "av": 52.0, "pv": 72.0,
                        "netto": 2682.0, "auszahlung": 2682.0},
              "unsicher": ["pv"], "antwort": "Alles gut lesbar, Pflegeversicherung leicht verschmiert."},
             {"schluessel": "d103", "auftrag": "q-fremd", "status": "beantwortet", "werte": {"brutto": 1.0}},
             {"schluessel": "d200", "auftrag": "q200", "status": "laeuft"}]
    assert logik.lesen_stand_uebernehmen(sp, stand) == 2  # 103: anderer Auftrag – bleibt
    assert logik.lesen_stand_uebernehmen(sp, stand) == 0
    assert sp["lesen"]["102"]["werte"]["soli"] is None and sp["lesen"]["200"]["status"] == "laeuft"
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert _eintrag(erg, "d:102:werte") is None  # der Vorschlag ersetzt „Beträge nicht lesbar“
    v = _eintrag(erg, "d:102:vorschlag")
    assert v["titel"] == "Von Claude gelesen: Gehaltsabrechnung Februar 2026" and v["paperless_id"] == 102
    felder = {f["key"]: f for f in v["felder"]}
    # nur, was fehlte oder anders war: Lohnsteuer war schon gleich gelesen, „steht nicht drauf“ (null) kommt nicht
    assert "lohnsteuer" not in felder and "soli" not in felder and "monat" not in felder
    assert felder["brutto"]["wert"] == 4000.0 and felder["brutto"]["hinweis"] == "bisher nicht gelesen"
    assert felder["pv"]["hinweis"] == "bisher nicht gelesen · Claude ist unsicher – bitte genau prüfen"
    assert "orange: Claude war unsicher" in v["hinweis"] and "\nClaude: Alles gut lesbar" in v["hinweis"]
    # ab 1.8.0: „Übernehmen“ ohne Formular (Hauptknopf), „Ändern“ öffnet die Felder
    assert [a["key"] for a in v["aktionen"]] == ["vorschlag", "vorschlag_aendern", "neu_lesen", "vorschlag_weg"]
    assert v["aktionen"][0].get("haupt") and not v["aktionen"][0].get("formular") and v["aktionen"][1]["formular"]
    # ab 1.8.0: alles, was Claude gelesen hat, als Tabelle im Eintrag – fett (normal) wird übernommen, blass bleibt
    tab = {z["name"]: z for z in v["tabelle"]}
    assert v["tabelle_titel"] == "Von Claude gelesen" and len(v["tabelle"]) == 12  # Monat + 11 Beträge
    assert tab["Abrechnungsmonat"] == {"name": "Abrechnungsmonat", "wert": "Februar 2026", "hinweis": "wie bisher",
                                       "blass": True}
    assert tab["Gesamt-Brutto"] == {"name": "Gesamt-Brutto", "wert": 4000.0, "hinweis": "bisher nicht gelesen",
                                    "einheit": "€"}
    assert tab["Lohnsteuer"]["blass"] and tab["Lohnsteuer"]["hinweis"] == "wie bisher gelesen"
    assert tab["Solidaritätszuschlag"] == {"name": "Solidaritätszuschlag", "wert": None, "blass": True,
                                           "hinweis": "steht laut Claude nicht drauf"}
    assert tab["Pflegeversicherung"]["unsicher"] and not tab["Pflegeversicherung"].get("blass")
    assert [z["name"] for z in v["tabelle"] if not z.get("blass")] == [f["name"] for f in v["felder"]]
    assert erg["lesen"]["vorschlaege"] == 1 and erg["lesen"]["laeuft"] == 1
    # bis zum Übernehmen zählt nur das Gelesene
    assert next(z for z in erg["zeilen"] if z["monat"] == "2026-02")["werte"].get("brutto") is None

    # Ändern (Formular) – mit einem geänderten Wert
    werte = {k: f["wert"] for k, f in felder.items()}
    werte["netto"] = "2.683,00"
    r = logik.entscheiden(sp, erg, "pruefen", "d:102:vorschlag", "vorschlag_aendern", werte, "2026-12-17T12:00:00")
    assert r["ok"] and r["text"].startswith("Übernommen – 8 Werte"), r
    assert sp["korrekturen"]["102"]["werte"]["netto"] == 2683.0
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert _eintrag(erg, "d:102:vorschlag") is None and erg["lesen"]["uebernommen"] == 1
    z = next(z for z in erg["zeilen"] if z["monat"] == "2026-02")
    assert z["werte"]["brutto"] == 4000.0 and z["werte"]["netto"] == 2683.0
    assert not logik.entscheiden(sp, erg, "pruefen", "d:102:vorschlag", "vorschlag", werte, "z")["ok"]


def test_uebernehmen_ohne_formular_nimmt_die_angezeigten_werte():
    """ab 1.8.0: „Übernehmen“ schickt keine Werte – gespeichert wird, was im Eintrag steht."""
    sp = logik.speicher_sauber({})
    docs = _docs()
    erg = logik.auswerten(docs, sp, None, HEUTE)
    scan = next(a for a in erg["lesen_anfragen"] if a["pid"] == 102)
    logik.lesen_angefragt(sp, scan, {"ok": True, "auftrag": "q102"}, "z")
    logik.lesen_stand_uebernehmen(sp, [{"schluessel": "d102", "auftrag": "q102", "status": "beantwortet",
                                        "werte": {"monat": "2026-02", "brutto": 3900.0, "lohnsteuer": 480.0,
                                                  "kirchensteuer": 0.0, "netto": 2650.5, "auszahlung": 2600.0}}])
    erg = logik.auswerten(docs, sp, None, HEUTE)
    v = _eintrag(erg, "d:102:vorschlag")
    assert [f["key"] for f in v["felder"]] == ["brutto", "kirchensteuer", "netto", "auszahlung"]
    r = logik.entscheiden(sp, erg, "pruefen", "d:102:vorschlag", "vorschlag", {}, "2026-12-17T12:00:00")
    assert r["ok"] and r["text"].startswith("Übernommen – 4 Werte"), r
    assert sp["korrekturen"]["102"]["werte"] == {"brutto": 3900.0, "kirchensteuer": 0.0, "netto": 2650.5,
                                                "auszahlung": 2600.0}
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert _eintrag(erg, "d:102:vorschlag") is None
    z = next(z for z in erg["zeilen"] if z["monat"] == "2026-02")
    assert z["werte"]["brutto"] == 3900.0 and z["werte"]["lohnsteuer"] == 480.0
    # „Ändern“ ohne Werte nimmt nichts von selbst
    sp2 = logik.speicher_sauber({})
    logik.lesen_angefragt(sp2, scan, {"ok": True, "auftrag": "q102"}, "z")
    logik.lesen_stand_uebernehmen(sp2, [{"schluessel": "d102", "auftrag": "q102", "status": "beantwortet",
                                         "werte": {"brutto": 3900.0}}])
    erg2 = logik.auswerten(docs, sp2, None, HEUTE)
    assert not logik.entscheiden(sp2, erg2, "pruefen", "d:102:vorschlag", "vorschlag_aendern", {}, "z")["ok"]


def test_tabelle_von_hand_und_bescheinigung():
    """Tabelle: von Hand Eingetragenes bleibt (blass), auch wenn Claude etwas anderes liest; Jahr der Bescheinigung."""
    sp = logik.speicher_sauber({})
    scan = abrechnung(401, "2026-06")
    scan["werte"] = {"brutto": 4000.0}
    lstb = bescheinigung(402, 2025, {"brutto": 48000.0})
    docs = [scan, lstb]
    logik.korrektur_setzen(sp, {"paperless_id": "401", "werte": {"netto": "2.700,00"}, "monat": "2026-05"}, "z")
    sp["lesen"]["401"] = {"status": "neu", "zeit": "z"}  # mit Handwerten nur über den Knopf „Claude lesen lassen“
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert {a["pid"] for a in erg["lesen_anfragen"]} == {401, 402}
    for a in erg["lesen_anfragen"]:
        logik.lesen_angefragt(sp, a, {"ok": True, "auftrag": f"q{a['pid']}"}, "z")
    logik.lesen_stand_uebernehmen(sp, [
        {"schluessel": "d401", "auftrag": "q401", "status": "beantwortet", "unsicher": ["netto", "brutto"],
         "werte": {"monat": "2026-06", "brutto": 4000.0, "netto": 2710.0, "auszahlung": 2710.0}},
        {"schluessel": "d402", "auftrag": "q402", "status": "beantwortet",
         "werte": {"jahr": 2025, "brutto": 48000.0, "lohnsteuer": 5000.0, "soli": None}}])
    erg = logik.auswerten(docs, sp, None, HEUTE)
    tab = {z["name"]: z for z in _eintrag(erg, "d:401:vorschlag")["tabelle"]}
    assert tab["Abrechnungsmonat"]["hinweis"] == "von Hand eingetragen: Mai 2026 – bleibt"
    assert tab["Netto"] == {"name": "Netto", "wert": 2710.0, "einheit": "€", "blass": True,
                            "hinweis": "von Hand eingetragen: 2.700,00 € – bleibt"}  # unsicher nur an Übernommenem
    assert tab["Gesamt-Brutto"]["blass"] and "unsicher" not in tab["Gesamt-Brutto"]
    assert not tab["Auszahlung"].get("blass") and tab["Auszahlung"]["hinweis"] == "bisher nicht gelesen"
    tab = {z["name"]: z for z in _eintrag(erg, "d:402:vorschlag")["tabelle"]}
    assert tab["Jahr"] == {"name": "Jahr", "wert": "2025", "hinweis": "wie bisher", "blass": True}
    assert tab["4. Lohnsteuer"]["wert"] == 5000.0 and not tab["4. Lohnsteuer"].get("blass")
    assert tab["5. Solidaritätszuschlag"]["wert"] is None and tab["5. Solidaritätszuschlag"]["blass"]


def test_monat_jahr_verwerfen_und_neu_lesen():
    sp = logik.speicher_sauber({})
    geschaetzt = abrechnung(301, "2026-05", quelle="datum")  # Monat nur aus dem Datum in Paperless
    lstb = bescheinigung(302, 2024, {})
    lstb["jahr"], lstb["jahr_quelle"] = None, ""
    docs = [geschaetzt, lstb]
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert {a["pid"] for a in erg["lesen_anfragen"]} == {301, 302}
    for a in erg["lesen_anfragen"]:
        logik.lesen_angefragt(sp, a, {"ok": True, "auftrag": f"q{a['pid']}"}, "z")
    logik.lesen_stand_uebernehmen(sp, [
        {"schluessel": "d301", "auftrag": "q301", "status": "beantwortet", "werte": {"monat": "2026-04"}},
        {"schluessel": "d302", "auftrag": "q302", "status": "beantwortet",
         "werte": {"jahr": 2024, "brutto": 30000.0, "lohnsteuer": 3000.0, "rv": 2790.0}}])
    erg = logik.auswerten(docs, sp, None, HEUTE)
    monat = {f["key"]: f for f in _eintrag(erg, "d:301:vorschlag")["felder"]}
    assert list(monat) == ["monat"] and monat["monat"]["wert"] == "2026-04"
    assert monat["monat"]["hinweis"] == "bisher: Mai 2026 (geschätzt)"
    jahr = _eintrag(erg, "d:302:vorschlag")
    assert jahr["titel"] == "Von Claude gelesen: Lohnsteuerbescheinigung" and jahr["felder"][0]["key"] == "jahr"
    assert jahr["felder"][1]["name"] == "3. Bruttoarbeitslohn"
    r = logik.entscheiden(sp, erg, "pruefen", "d:302:vorschlag", "vorschlag",
                          {"jahr": 2024, "brutto": 30000, "lohnsteuer": "3000", "rv": "2.790,00"}, "z")
    assert r["ok"] and sp["korrekturen"]["302"]["jahr"] == 2024
    # verwerfen: Vorschlag weg, der geschätzte Monat bleibt (und wird wie bisher zur Prüfung angeboten)
    assert logik.entscheiden(sp, erg, "pruefen", "d:301:vorschlag", "vorschlag_weg", {}, "z")["ok"]
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert _eintrag(erg, "d:301:vorschlag") is None and _eintrag(erg, "d:301:monat") is not None
    assert erg["lesen"]["verworfen"] == 1 and erg["lesen_anfragen"] == []
    # neu lesen lassen: geht wieder an Claude
    r = logik.entscheiden(sp, erg, "pruefen", "d:301:vorschlag", "neu_lesen", {}, "z")
    assert r["ok"] and r["lesen"]
    assert [a["pid"] for a in logik.auswerten(docs, sp, None, HEUTE)["lesen_anfragen"]] == [301]


def test_knopf_nur_mit_assistent_und_speicher_sauber():
    sp = logik.speicher_sauber({"lesen": {"5": {"status": "beantwortet", "werte": {"brutto": "x", "iban": 1,
                                                                                    "monat": "2026-13", "netto": 12.345},
                                                 "entscheidung": "vielleicht", "unsicher": ["netto", "iban"]},
                                           "x": {"status": "neu"}, "6": {"status": "quatsch"}}})
    assert sp["lesen"] == {"5": {"status": "beantwortet", "werte": {"netto": 12.35}, "unsicher": ["netto"]}}
    scan = abrechnung(102, "2026-02")
    scan["werte"] = {}
    sp = logik.speicher_sauber({})
    erg = logik.auswerten([scan], sp, None, HEUTE)
    assert "neu_lesen" in [a["key"] for a in _eintrag(erg, "d:102:werte")["aktionen"]]
    sp["einstellungen"]["lesen_da"] = False  # ohne peBs Assistent ab 1.48.0 kein Knopf
    erg = logik.auswerten([scan], sp, None, HEUTE)
    assert "neu_lesen" not in [a["key"] for a in _eintrag(erg, "d:102:werte")["aktionen"]]
    assert logik.diagnose([scan], erg)["claude_liest"]["vorschlaege"] == 0


def _verworfen(erg, eid):
    g = next(x for x in erg["entscheidungen"] if x["key"] == "pruefen")
    return next((e for e in g["verworfen"] if e["id"] == eid), None)


def test_ignorieren_und_ueberall_loeschen():
    """Ab 1.7.0: „Beträge nicht lesbar“ – „Ignorieren (ohne Beträge)“ (zählt als da, keine Frage, nicht an Claude,
    zurück mit „Wieder fragen“) und „Dokument überall löschen“ (nur mit peBs Assistent ab 1.54.0, mit Rückfrage)."""
    scan = abrechnung(102, "2026-02")
    scan.update(werte={}, leer=True)
    ohne = abrechnung(103, "2026-03")
    ohne.update(werte={}, leer=True, monat="", monat_quelle="")
    docs = [abrechnung(101, "2026-01"), scan, ohne]
    sp = logik.speicher_sauber({})
    erg = logik.auswerten(docs, sp, None, HEUTE)
    e = _eintrag(erg, "d:102:werte")
    assert [a["key"] for a in e["aktionen"]] == ["werte", "neu_lesen", "ohne_werte", "ignorieren"]
    assert "PDF mit Passwort" in e["hinweis"]
    assert "loeschen" not in [a["key"] for a in _eintrag(erg, "d:103:monat")["aktionen"]]
    sp["einstellungen"]["loeschen_da"] = True  # setzt der Kern, wenn peBs Assistent ueberall_loeschen hat
    erg = logik.auswerten(docs, sp, None, HEUTE)
    loeschen = _eintrag(erg, "d:102:werte")["aktionen"][-1]
    assert loeschen["key"] == "loeschen" and loeschen["name"] == "Dokument überall löschen"
    assert loeschen["frage"].startswith("„Gehaltsabrechnung Februar 2026“ überall löschen?")
    assert "Papierkorb" in loeschen["frage"] and "Fehlende Gehaltsabrechnungen" in loeschen["frage"]
    monat = _eintrag(erg, "d:103:monat")
    assert monat["aktionen"][-1]["key"] == "loeschen" and "Fehlende" not in monat["aktionen"][-1]["frage"]
    assert "überall löschen" in next(g for g in erg["entscheidungen"] if g["key"] == "pruefen")["text"]
    # Löschen erledigt der Kern über den Assistenten – hier nur die Kennung, nichts gespeichert
    assert logik.entscheiden(sp, erg, "pruefen", "d:102:werte", "loeschen", {}, "z") == {"ok": True, "loeschen": 102}
    assert logik.entscheiden(sp, erg, "pruefen", "d:103:monat", "loeschen", {}, "z")["loeschen"] == 103
    assert not logik.entscheiden(sp, erg, "pruefen", "d:102:arbeitgeber", "loeschen", {}, "z")["ok"]
    assert sp["korrekturen"] == {}

    r = logik.entscheiden(sp, erg, "pruefen", "d:102:werte", "ohne_werte", {}, "z")
    assert r["ok"] and "ohne Beträge" in r["text"] and sp["korrekturen"]["102"]["ohne_werte"] is True
    assert logik.speicher_sauber(sp)["korrekturen"]["102"]["ohne_werte"] is True
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert _eintrag(erg, "d:102:werte") is None
    weg = _verworfen(erg, "d:102:werte")
    assert weg["unter"] == "ignoriert – zählt ohne Beträge" and weg["aktionen"][0]["key"] == "wieder_fragen"
    feb = next(z for z in erg["zeilen"] if z["monat"] == "2026-02")
    assert feb["status"] == "da" and feb["dokumente"][0]["ohne_werte"] is True  # zählt als da, nur ohne Beträge
    assert 102 not in [a["pid"] for a in erg["lesen_anfragen"]]  # geht nicht mehr an Claude
    assert logik.entscheiden(sp, erg, "pruefen", "d:102:werte", "wieder_fragen", {}, "z")["ok"]
    assert "102" not in sp["korrekturen"]
    erg = logik.auswerten(docs, sp, None, HEUTE)
    assert _eintrag(erg, "d:102:werte") is not None and _verworfen(erg, "d:102:werte") is None


def test_gutschrift_weicht_ab_wartet_auf_claudes_vorschlag():
    """Ab 1.11.1: Die Texterkennung hat eine falsche Auszahlung gelesen, deshalb „Gutschrift weicht ab“. Ändert Claudes
    Vorschlag den verglichenen Betrag, wartet der Eintrag auf den Vorschlag – und der sagt, ob Claudes Wert passt."""
    docs = [abrechnung(m, f"2026-{m:02d}", netto=2700.0) for m in (1, 2, 4)]
    scan = abrechnung(3, "2026-03")
    scan["werte"] = {"auszahlung": 270.0}  # falsch gelesen, sonst nichts
    docs.append(scan)
    gut = [gutschrift(f"g{m}", f"2026-{m:02d}-28", 2700.0) for m in (1, 2, 4)] + [gutschrift("g3", "2026-03-27", 2650.4)]
    konto = {"da": True, "je_ag": {"musterfirma": gut}}
    kid = "k:musterfirma:2026-03"
    claude = {"monat": "2026-03", "brutto": 4000.0, "steuer_brutto": 4000.0, "lohnsteuer": 480.0, "soli": None,
              "kirchensteuer": None, "kv": 342.0, "rv": 372.0, "av": 52.0, "pv": 72.0, "netto": 2700.0,
              "auszahlung": 2650.4}

    def mit_vorschlag(werte):
        sp = logik.speicher_sauber({})
        logik.lesen_angefragt(sp, {"pid": 3}, {"ok": True, "auftrag": "q3"}, "z")
        logik.lesen_stand_uebernehmen(sp, [{"schluessel": "d3", "auftrag": "q3", "status": "beantwortet",
                                            "werte": werte}])
        return sp, logik.auswerten(docs, sp, konto, HEUTE)

    erg = logik.auswerten(docs, logik.speicher_sauber({}), konto, HEUTE)
    assert "weicht ab" in _eintrag(erg, kid)["titel"]  # ohne Vorschlag wie bisher

    # Claudes Auszahlung passt auf den Cent zur Gutschrift: nur der Vorschlag steht da – mit der Zeile „Konto:“
    sp, erg = mit_vorschlag(claude)
    assert _eintrag(erg, kid) is None
    v = _eintrag(erg, "d:3:vorschlag")
    assert v["hinweis"].endswith("\nKonto: Die Gutschrift vom 27.03.2026 über 2.650,40 € passt genau zu Claudes "
                                 "Auszahlung. „Gutschrift März 2026 weicht ab“ kam nur daher, dass bisher 270,00 € als "
                                 "Auszahlung gelesen war – mit „Übernehmen“ ist das erledigt.")
    assert v["bezuege"] == ["buchung:g3"]
    assert erg["lesen"]["konto_passt"] == 1 and erg["lesen"]["konto_weicht"] == 0
    assert logik.diagnose(docs, erg)["claude_liest"]["konto_passt"] == 1  # nur Anzahlen
    assert next(z for z in erg["zeilen"] if z["monat"] == "2026-03")["konto"]["status"] == "abweichung"  # zählt erst danach
    assert logik.entscheiden(sp, erg, "pruefen", "d:3:vorschlag", "vorschlag", {}, "z")["ok"]
    erg = logik.auswerten(docs, sp, konto, HEUTE)
    assert next(z for z in erg["zeilen"] if z["monat"] == "2026-03")["konto"]["status"] == "ok"
    assert _eintrag(erg, kid) is None and _eintrag(erg, "d:3:vorschlag") is None

    # Auch mit Claudes Wert weicht die Gutschrift ab: der Vorschlag sagt es, nach „Verwerfen“ kommt der Eintrag wieder
    sp, erg = mit_vorschlag({**claude, "auszahlung": 2600.0})
    assert _eintrag(erg, kid) is None
    assert "\nKonto: Die Gutschrift vom 27.03.2026 über 2.650,40 € weicht auch von Claudes Werten ab (laut Claude " \
           "2.600,00 €, +50,40 €). Nach „Übernehmen“ oder „Verwerfen“" in _eintrag(erg, "d:3:vorschlag")["hinweis"]
    assert erg["lesen"]["konto_passt"] == 0 and erg["lesen"]["konto_weicht"] == 1
    assert logik.entscheiden(sp, erg, "pruefen", "d:3:vorschlag", "vorschlag_weg", {}, "z")["ok"]
    erg = logik.auswerten(docs, sp, konto, HEUTE)
    assert "laut Abrechnung 270,00 €" in _eintrag(erg, kid)["hinweis"]

    # Ändert der Vorschlag den verglichenen Betrag nicht (Auszahlung gleich gelesen), bleibt „weicht ab“ stehen
    _, erg = mit_vorschlag({**claude, "auszahlung": 270.0})
    assert _eintrag(erg, kid) is not None
    v = _eintrag(erg, "d:3:vorschlag")
    assert "Konto:" not in v["hinweis"] and "bezuege" not in v
