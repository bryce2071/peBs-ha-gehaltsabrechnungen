"""Konstanten von peBs Gehaltsabrechnungen."""

from __future__ import annotations

DOMAIN = "pebs_gehaltsabrechnungen"
NAME = "peBs Gehaltsabrechnungen"
VERSION = "1.24.1"
REPO = "https://github.com/bryce2071/peBs-ha-gehaltsabrechnungen"

SPEICHER_VERSION = 1
SPEICHER_SCHLUESSEL = DOMAIN
# Ändert sich das Auslesen so, dass alte Ergebnisse falsch wären: erhöhen – dann wird jedes Dokument neu gelesen
LESER_VERSION = 5  # 5: Name der Person (1.24.0); 2: Formular-Abrechnungen und Lesefehler (1.1.0); 3: Auszahlung über das Konto, Personalnummer;
# 4: Monat aus Dateinamen mit Jahr vor dem Monat („2025_Mai“, 1.3.1)

STATIC_URL = f"/{DOMAIN}_dateien"
KARTE_DATEI = "pebs-gehaltsabrechnungen-karte.js"
KARTE_URL = f"{STATIC_URL}/{KARTE_DATEI}?v={VERSION}"
KARTE_TYP = "custom:pebs-gehaltsabrechnungen-karte"
SIGNAL_NEU = f"{DOMAIN}_neu"
WS_ORT = f"{DOMAIN}/ort"
WS_ABO = f"{DOMAIN}/abonnieren"

# Quellen
PAPERLESS_DOMAIN = "paperless_ngx"  # Zugang (Adresse, Token) aus der Paperless-ngx-Integration – kein eigener
PAPERLESS_SEITE = 100
PAPERLESS_MAX = 3000  # so viele Dokumente höchstens
TEXT_MAX = 60000  # Zeichen Text je Dokument
NEU_LESEN_JE_LAUF = 60  # so viele Dokumente werden je Lauf (neu) gelesen – der Rest beim nächsten
KONTO_DOMAIN = "pebs_kontoauszuege"
KONTO_DIENST = "buchungen"
KONTO_SIGNAL = "pebs_kontoauszuege_neu"
KONTO_EREIGNIS = "pebs_kontoauszuege_import"
KONTO_SEITE = 1000
KONTO_SEITEN_MAX = 5
ASSISTENT_DOMAIN = "pebs_assistent"
ASSISTENT_SIGNAL = "pebs_assistent_neu"  # neue Auswertung im Assistenten (z. B. eine hochgeladene Abrechnung)
# Claude liest Scans (ab 1.4.0): Dokumente mit nicht lesbaren Werten gehen an peBs Assistent (ab 1.48.0, Dienst
# werte_lesen); Claude sieht die Seiten als Bilder und schlägt die Werte vor – übernommen wird erst nach Bestätigung
LESEN_DIENST = "werte_lesen"
LESEN_EREIGNIS = "pebs_assistent_werte_gelesen"
LESEN_MAX_JE_LAUF = 12  # so viele Dokumente gehen je Lauf höchstens neu an Claude
LESEN_NACHLAUF_S = 5  # nach der Meldung des Assistenten so lange warten, dann die Werte holen
# „Dokument überall löschen“ (ab 1.7.0): über peBs Assistent ab 1.54.0 – Paperless (Papierkorb), Assistent, Drive
LOESCHEN_DIENST = "ueberall_loeschen"
ZEITLIMIT_S = 60

# Takt
START_VERZOEGERUNG_S = 120
INTERVALL_MIN = 60
NACHLAUF_S = 90  # nach einem Signal (Assistent, Kontoauszüge) so lange sammeln, dann neu lesen

# Dokumenttypen in Paperless: Name enthält eines der Wörter (Groß-/Kleinschreibung egal) – die Lohnsteuerbescheinigung
# wird zuerst geprüft („Lohnsteuer…“ enthält „lohn“). Allgemeine Namen wie „Gehalt“ zählen nur, wenn sie genau so heißen
# (nicht „Gehaltsumwandlung“). Weitere Namen in den Einstellungen der Karte.
TYPEN_LSTB = ("lohnsteuerbescheinigung", "lohnsteuer-bescheinigung", "lohnsteuerkarte")
TYPEN_ABRECHNUNG = (
    "gehaltsabrechnung", "lohnabrechnung", "entgeltabrechnung", "verdienstabrechnung", "bezügeabrechnung",
    "bezuegeabrechnung", "gehaltsnachweis", "lohnnachweis", "entgeltnachweis", "verdienstnachweis", "lohnzettel",
    "gehaltszettel", "bezügemitteilung", "bezuegemitteilung", "besoldungsmitteilung", "besoldungsabrechnung",
    "brutto/netto", "brutto-netto", "lohn- und gehaltsabrechnung", "lohn-/gehaltsabrechnung",
)
TYPEN_ABRECHNUNG_GENAU = ("gehalt", "lohn", "gehälter", "gehaelter", "lohn & gehalt", "lohn und gehalt",
                          "gehalt & lohn", "gehalt und lohn", "lohn/gehalt", "gehalt/lohn", "bezüge", "bezuege",
                          "besoldung", "entgelt", "verdienst")
# Titelsuche zusätzlich zu den Dokumenttypen (für Dokumente ohne oder mit anderem Typ)
TITEL_SUCHE = ("Gehaltsabrechnung", "Lohnabrechnung", "Entgeltabrechnung", "Verdienstabrechnung",
               "Lohnsteuerbescheinigung", "Lohnsteuerkarte", "Meldebescheinigung", "Jahresmeldung",
               "Meldung zur Sozialversicherung")

# Prüfen
NACHFRIST_TAGE = 20  # so lange nach Monatsende gilt eine fehlende Abrechnung als „kommt noch“
ENDE_NACH_MONATEN = 3  # so viele fällige Monate ohne Abrechnung (und ohne Gutschrift) → vermutlich beendet
TOLERANZ_EUR = 1.0  # Abweichungen bis hierhin gelten als gleich (Rundung)
LSTB_AB_TAG = (3, 1)  # ab 1. März des Folgejahres wird die Lohnsteuerbescheinigung erwartet

# Felder einer Abrechnung (Reihenfolge = Anzeige)
FELDER = ("brutto", "steuer_brutto", "lohnsteuer", "soli", "kirchensteuer", "kv", "rv", "av", "pv", "netto",
          "auszahlung")
FELD_NAMEN = {
    "brutto": "Gesamt-Brutto", "steuer_brutto": "Steuer-Brutto", "lohnsteuer": "Lohnsteuer",
    "soli": "Solidaritätszuschlag", "kirchensteuer": "Kirchensteuer", "kv": "Krankenversicherung",
    "rv": "Rentenversicherung", "av": "Arbeitslosenversicherung", "pv": "Pflegeversicherung", "netto": "Netto",
    "auszahlung": "Auszahlung",
}
STEUER_FELDER = ("lohnsteuer", "soli", "kirchensteuer")
SV_FELDER = ("kv", "rv", "av", "pv")
# Lohnsteuerbescheinigung: Zeile → Feld der Abrechnung, mit dem verglichen wird
LSTB_FELDER = ("brutto", "lohnsteuer", "soli", "kirchensteuer", "rv", "kv", "pv", "av")
LSTB_NAMEN = {
    "brutto": "3. Bruttoarbeitslohn", "lohnsteuer": "4. Lohnsteuer", "soli": "5. Solidaritätszuschlag",
    "kirchensteuer": "6./7. Kirchensteuer", "rv": "23. Rentenversicherung (Arbeitnehmeranteil)",
    "kv": "25. Krankenversicherung", "pv": "26. Pflegeversicherung", "av": "27. Arbeitslosenversicherung",
}

# Meldebescheinigungen zur Sozialversicherung (ab 1.12.0): Grund der Abgabe (Schlüssel nach DEÜV)
SV_GRUENDE = {
    "10": "Anmeldung – Beginn der Beschäftigung", "11": "Anmeldung – Wechsel der Krankenkasse",
    "12": "Anmeldung – Wechsel der Beitragsgruppe", "13": "Anmeldung – sonstige Gründe",
    "30": "Abmeldung – Ende der Beschäftigung", "31": "Abmeldung – Wechsel der Krankenkasse",
    "32": "Abmeldung – Wechsel der Beitragsgruppe", "33": "Abmeldung – sonstige Gründe",
    "34": "Abmeldung – Unterbrechung über einen Monat", "35": "Abmeldung – Arbeitskampf",
    "36": "Abmeldung – Wechsel des Abrechnungssystems", "40": "An- und Abmeldung zugleich",
    "49": "Abmeldung – Tod", "50": "Jahresmeldung", "51": "Unterbrechung – Entgeltersatz (z. B. Krankengeld)",
    "52": "Unterbrechung – Elternzeit", "53": "Unterbrechung – Dienst", "54": "Einmalzahlung (Sondermeldung)",
    "57": "Gesonderte Meldung (Rentenantrag)", "92": "Jahresmeldung zur Unfallversicherung",
}
MAX_MELDUNGEN = 12  # so viele Meldungen höchstens je Dokument

ARTEN = ("regulaer", "sonder", "korrektur", "ignorieren")
ART_NAMEN = {"regulaer": "Monatsabrechnung", "sonder": "Sonderzahlung (zählt zusätzlich)",
             "korrektur": "Korrektur (ersetzt den Monat)", "ignorieren": "zählt nicht"}

# Grenzen
MAX_ARBEITGEBER = 30
MAX_KORREKTUREN = 2000
MAX_TEXT = 120
MAX_TYPEN = 20
MAX_PAUSEN = 40  # Pausen je Arbeitgeber (ab 1.9.0)

DIENSTE = (
    "daten",
    "aktualisieren",
    "korrektur",
    "arbeitgeber",
    "einstellungen",
    "diagnose",
    "assistent_offen",
    "assistent_entscheiden",
    "verbund_dokumente",
    "verbund_korrektur",
)
NUR_ANTWORT = ("daten", "diagnose", "assistent_offen", "verbund_dokumente")
