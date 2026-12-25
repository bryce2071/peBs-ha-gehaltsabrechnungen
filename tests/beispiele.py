"""Frei erfundene Texte von Gehaltsabrechnungen und einer Lohnsteuerbescheinigung (Musterfirma, Musterstadt).

So, wie Paperless den Text ablegt: Spalten mit Leerzeichen. Alle Namen, Nummern und Beträge sind ausgedacht.
"""

# Aufbau wie bei vielen Lohnprogrammen: Lohnarten, darunter Blöcke mit Kopfzeile und Werten (Monat, Jahr)
SPALTEN_JANUAR = """\
Musterfirma GmbH - Industriestrasse 1 - 12345 Musterstadt
                                              Abrechnung der Brutto/Netto-Bezuege fuer Januar 2026
Herrn                                         Personal-Nr. 00042
Max Mustermann                                Steuer-ID 99 999 999 999
Musterweg 7                                   SV-Nummer 99 999999 X 999
12345 Musterstadt                             Eintritt 01.04.2015   StKl 4   Konf. ev

Lohnart  Bezeichnung                          Menge     Faktor          Betrag
1000     Gehalt                                                       4.200,00
2010     Vermoegenswirksame Leistung                                     40,00
3050     Dienstwagen 1%-Regel                                           350,00
         Gesamt-Brutto                                                4.590,00

         Steuer-Brutto    Lohnsteuer   Kirchensteuer   Solidaritaetszuschlag
lfd.         4.590,00        612,33           48,99                     0,00
Jahr         4.590,00        612,33           48,99                     0,00

         KV-Beitrag   RV-Beitrag   AV-Beitrag   PV-Beitrag
lfd.         391,30       426,87        59,67        82,62
Jahr         391,30       426,87        59,67        82,62

         Netto-Verdienst                                              2.968,22
         Abzug Dienstwagen                                             -350,00
         Abzug VWL                                                      -40,00
         Auszahlungsbetrag                                            2.578,22
Ueberweisung an DE12 3456 7890 1234 5678 90                          2.578,22
"""

# Einfache Liste „Bezeichnung … Betrag“, Monat als Zahl
LISTE_FEBRUAR = """\
Musterfirma AG
Gehaltsabrechnung                         Abrechnungsmonat: 02/2026
Erika Musterfrau, Beispielallee 3, 54321 Beispielhausen

Bezüge
Grundgehalt                                    3.800,00 EUR
Überstundenvergütung                             250,00 EUR
Bruttobezüge                                   4.050,00 EUR

Gesetzliche Abzüge
Lohnsteuer                                       520,41 EUR
Solidaritätszuschlag                               0,00 EUR
Kirchensteuer rk                                  41,63 EUR
Krankenversicherung                              331,10 EUR
Pflegeversicherung                                72,90 EUR
Rentenversicherung                               376,65 EUR
Arbeitslosenversicherung                          52,65 EUR
Arbeitgeberzuschuss zur Krankenversicherung      210,00 EUR

Nettobezüge                                    2.654,66 EUR
Auszahlung                                     2.654,66 EUR
"""

# Öffentlicher Dienst: Spalten „Monat“ und „Jahr“ in derselben Zeile wie die Bezeichnung
BEZUEGE_MAERZ = """\
Landesamt für Besoldung (Muster)                    Bezügemitteilung für März 2026
Frau Erika Musterfrau

                                          Monat                 Jahr
Steuerpflichtiges Brutto               5.123,45            15.370,35
Lohnsteuer                               987,65             2.962,95
Kirchensteuer                             79,01               237,03
Solidaritätszuschlag                       0,00                 0,00

Nettobezüge                            4.056,79
Zahlbetrag                             3.856,79
"""

# Korrektur einer Abrechnung (Titel sagt es)
KORREKTUR_TITEL = "Korrektur Gehaltsabrechnung Januar 2026"

# Abrechnung ohne Monat im Text – nur im Titel
OHNE_MONAT = """\
Musterfirma GmbH
Gesamt-Brutto          4.200,00
Netto-Verdienst        2.800,00
Auszahlungsbetrag      2.760,00
"""

LSTB_2025 = """\
Ausdruck der elektronischen Lohnsteuerbescheinigung für 2025
Nachstehende Daten wurden maschinell an die Finanzverwaltung übertragen.
Musterfirma GmbH, Industriestrasse 1, 12345 Musterstadt
                                                                                      EUR        Ct
1. Bescheinigungszeitraum                                     vom 01.01.  bis 31.12.2025
2. Zeiträume ohne Anspruch auf Arbeitslohn                    Anzahl "U"
3. Bruttoarbeitslohn einschl. Sachbezüge ohne 9. und 10.                           55.080      00
4. Einbehaltene Lohnsteuer von 3.                                                   7.347      96
5. Einbehaltener Solidaritätszuschlag von 3.                                            0      00
6. Einbehaltene Kirchensteuer des Arbeitnehmers von 3.                                587      88
7. Einbehaltene Kirchensteuer des Ehegatten/Lebenspartners von 3.
   (nur bei konfessionsverschiedener Ehe)
8. In 3. enthaltene Versorgungsbezüge
22. Arbeitgeber-   a) zur gesetzlichen Rentenversicherung                           5.122      44
    anteil/-zuschuss
23. Arbeitnehmer-  a) zur gesetzlichen Rentenversicherung                           5.122      44
    anteil
24. Steuerfreie Arbeitgeberzuschüsse a) zur gesetzlichen Krankenversicherung        4.695      60
25. Arbeitnehmerbeiträge zur gesetzlichen Krankenversicherung                       4.695      60
26. Arbeitnehmerbeiträge zur sozialen Pflegeversicherung                              991      44
27. Arbeitnehmerbeiträge zur Arbeitslosenversicherung                                 716      04
"""

# Lohnsteuerbescheinigung mit Komma-Beträgen
LSTB_KOMMA = """\
Lohnsteuerbescheinigung 2025
Bescheinigungszeitraum 01.01.2025 - 31.12.2025
3. Bruttoarbeitslohn einschl. Sachbezüge ohne 9. und 10.        48.600,00
4. Einbehaltene Lohnsteuer von 3.                                6.240,92
5. Einbehaltener Solidaritätszuschlag von 3.                         0,00
6. Einbehaltene Kirchensteuer des Arbeitnehmers von 3.             499,56
"""

# Aufbau wie ein gescanntes Formular „Abrechnung der Brutto-Netto-Bezüge“: Text doppelt (erst nur die Bezeichnungen,
# dann mit Beträgen), Beträge eine Zeile unter der Bezeichnung, Spalten in derselben Reihenfolge, Summenzeilen mit Σ,
# Abschnitt „Jahreswerte“ mit Beträgen aus der Nachbarspalte und typischen Lesefehlern („Stever“, „Bntwo“, „4.040.00“)
FORMULAR_SCAN = """\
Abrechnung der Brutto-Netto-Bezüge Januar 2026
Pers.-Nr. 12345 Geburtsdatum 01.01.1980 Steuer-ID 12345678901
Krankenkasse Musterkasse KV / AN-Beitrag KV 14,60% / 1,25%
KV RV AV PV
monatlich 30 30 30 30
1 Gehalt 4.000,00 EUR
11 Fahrtkosten (AG) 40,00 EUR
Gesamtbrutto
Steuer / Sozialversicherung
Steuer - Brutto Lohnsteuer Kirchensteuer SolZ KV - Brutto PV - Brutto Steuerrechtl. Abzüge
RV - Brutto AV - Brutto KV - Beitrag PV - Beitrag RV - Beitrag AV - Beitrag SV - rechtl. Abzüge
Σ Gesamtsumme
Nettoentgelt
Jahreswerte kumuliert Netto - Bezüge / Netto - Abzüge
Gesamtbrutto Steuer - Brutto 9999 Sachbezug Job-Ticket -45,00 EUR
Lohnsteuer Kirchensteuer
Auszahlungsbetrag Auszahlungsbetrag
Abrechnung der Brutto-Netto-Bezüge Januar 2026
1 Gehalt 4.000,00 EUR
Gesamtbrutto
Steuer / Sozialversicherung 4.040,00 EUR
Stever - Brutto Lohnsteuer Kirchensteuer SolZ KV - Bntwo PV - Brutto Steuerrechtl. Abzüge
4.000,00 EUR 512,25 EUR 40,98 EUR 0,00 EUR 4.040,00 EUR 4.040.00 EUR 553,23 EUR
Σ 4.000,00 EUR Σ 512,25 EUR Σ 40,98 EUR Σ 0,00 EUR Σ 4.040,00 EUR Σ 4.040,00 EUR Σ 553,23 EUR
RV - Brutto AV - Brutto KV - Beitrag PV - Beitrag RV - Beitrag AV - Beitrag SV - rechtl. Abzüge
4.040,00 EUR 4.040,00 EUR 345,42 EUR 72,72 EUR 375,72 EUR 52,52 EUR 846,38 EUR
Σ Gesamtsumme
Nettoentgeit
2.640,39 EUR
Jahreswerte kumuliert Netto - Bezüge / Netto - Abzüge
Gesamtbrutto Steuer - Brutto 9999 Sachbezug Job-Ticket -45,00 EUR
4.040,00 EUR 4.000,00 EUR
Lohnsteuer Kirchensteuer
512,25 EUR 40,98 EUR
SolZ KV - Brutto
0,00 EUR 4,040,00 EUR
Bankverb. Überweisungsbetrag Auszahlungsbeirag Auszahlungsbetrag
2.595,39 EUR 2,595,39 EUR IBAN: DE12 3456 7890 1234 5678 90
2.595,39 EUR
"""

# Meldebescheinigungen zur Sozialversicherung (ab 1.12.0) – frei erfunden
SV_JAHR = """Meldebescheinigung zur Sozialversicherung für den Arbeitnehmer nach § 28a Absatz 5 SGB IV

Musterfirma GmbH & Co. KG
Musterweg 1
12345 Musterstadt

Erika Muster Personalnummer: 77
Geburtsdatum: 01.02.1980

Grund der Abgabe : 50 = Jahresmeldung für den Zeitraum von 01.01.2024 bis
31.12.2024

Sendedatum : 20.01.2025 10 : 00

Arbeitgeber : 11111111 = Musterfirma GmbH & Co. KG, Firma
Einzugsstelle : 22222222 = Musterkasse, Musterstadt

Meldeentgelt : 030000 Euro
Krankenversicherung : 1 = allgemeiner Beitrag

Lohn+Gehalt Druckdatum: 21.01.2025
"""

_SV_KASTEN = """Meldebescheinigung zur Sozialversicherung für den Arbeitnehmer nach § 25 DEÜV
AG-Betriebsnummer:
33333333
Grund der Abgabe
{grund}
Beispiel-Hof Muster KG
Musterallee 2 * 12345 Musterstadt
Geburtsdatum: 01.02.1980
Datum: 11.02.2022
Beschäftigungszeit: Mehrfach- Rechtskreis
von bis Personengruppe beschäftigung Ost West
{tage} 101=Beispielgruppe
Beitragsgruppen Angaben zur Tätigkeit
Beitragspflichtiges Bruttoarbeitsentgelt / Entgelt Rentenberechnung {entgelt}

Stornierung einer bereits abgegebenen Meldung
Grund der Abgabe
Beschäftigungszeit: Mehrfach- Rechtskreis
von bis Personengruppe beschäftigung Ost West
Beitragsgruppen Angaben zur Tätigkeit
Beitragspflichtiges Bruttoarbeitsentgelt / Entgelt Rentenberechnung
Name der Einzugsstelle: Beispielkasse
Betriebsnummer der Einzugsstelle: 44444444
"""
SV_ZWEI = (_SV_KASTEN.format(grund="30=Abmeldung wegen Ende einer Beschäftigung", tage="01.01.2022 25.01.2022",
                             entgelt="000200")
           + _SV_KASTEN.format(grund="50=Jahresmeldung", tage="10.05.2021 31.12.2021", entgelt="004000"))
# Schlechter Scan: Beginn unlesbar, ein Datum in der Zukunft, Schlüssel falsch gelesen, Überschrift des Zeitraums weg
SV_SCAN = (_SV_KASTEN.format(grund="30=Abmeldung wegen Ende", tage="~ x1 1. 2020] [22.01.2020\n[22.01.2020\n22. ]|",
                             entgelt="000100")
           + _SV_KASTEN.format(grund="80=Jahresmeldung", tage="09.05.2041\n[09.04.2019\n09. || [31.12.2019 |",
                               entgelt="003000")).replace("Beschäftigungszeit:", "Bexchaftjgungxz")
