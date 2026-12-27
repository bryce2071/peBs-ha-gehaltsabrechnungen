# peBs Gehaltsabrechnungen

Home-Assistant-Integration mit Karte: **alle Gehaltsabrechnungen als Liste je Monat** – mit **Prüfung auf
Vollständigkeit**, **Jahressummen**, **Abgleich mit dem Konto** und **Vergleich mit der Lohnsteuerbescheinigung**.

- **Woher:** Gehaltsabrechnungen und Lohnsteuerbescheinigungen aus **Paperless-ngx** (Zugang der Paperless-ngx-
  Integration von Home Assistant – kein eigener Token). Gefunden wird über den Dokumenttyp (Gehalts-, Lohn-, Entgelt-,
  Verdienstabrechnung, Bezügemitteilung, Lohnsteuerbescheinigung …; weitere Namen in den Einstellungen) und über den
  Titel („Gehaltsabrechnung März 2026“). Die Integration liest nur (gelöscht wird nur über den peBs Assistenten, siehe
  „Dokument überall löschen“). Der Monat kommt aus dem Text, sonst aus dem Titel
  bzw. Dateinamen (ab 1.3.1 auch „2025_Mai“, „Mai_2025“), erst dann aus dem Datum in Paperless.
- **Hochladen** immer über den **peBs Assistenten**: Die Knöpfe der Karte springen in seinen Upload (mit Link zurück).
  Nach der Texterkennung legt der Assistent die Abrechnung in Paperless ab – sie zählt dann hier mit. Was direkt in
  Paperless landet, zählt genauso.
- **Auslesen** aus dem Text in Paperless – ohne Claude, auch für den ganzen Altbestand: Gesamt-Brutto, Steuer-Brutto,
  Lohnsteuer, Solidaritätszuschlag, Kirchensteuer, Kranken-, Renten-, Arbeitslosen- und Pflegeversicherung, Netto,
  Auszahlung, dazu der Abrechnungsmonat und – wenn gedruckt – die Jahreswerte. Zwei Wege: Bezeichnung und Betrag in
  einer Zeile oder eine Kopfzeile mit den Beträgen darunter (Spalten – nach der Stelle oder, wie beim Formular
  „Abrechnung der Brutto-Netto-Bezüge“, der Reihe nach). Typische Lesefehler gescannter Abrechnungen werden toleriert
  („Stever-Brutto“, „Nettoentgeit“, „9.999.99 EUR“). Falsch Gelesenes lässt sich je Dokument korrigieren (✎).
- **Arbeitgeber:** der Korrespondent in Paperless. Heißt er nur allgemein („Arbeitgeber“, „Lohnabrechnung“ …), benennt
  ihn der Absender der Gutschrift, die genau zur Auszahlung passt. Kommen diese Gutschriften von mehreren Firmen, wird
  für die übrigen Abrechnungen nicht geraten: sie stehen unter **„Arbeitgeber unklar“** (dort werden keine Monate
  erwartet) und im Assistenten unter „Zu entscheiden“ zum Zuordnen. Stehen beim selben Arbeitgeber verschiedene
  **Personalnummern** (z. B. zwei Personen im Haushalt), bekommt jede eine eigene Reihe („Pers.-Nr. …12“ – nur die
  letzten zwei Ziffern; gespeichert wird nur eine Prüfsumme der Nummer).

> **Start von Home Assistant (ab 1.11.3):** Neu eingelesen wird erst, wenn Home Assistant fertig gestartet ist – so hält das
> Einlesen den Start nicht auf. Ein paar Minuten danach ist alles aktuell.

## Was die Karte zeigt

- **Je Jahr** (Chips oben, mit Zahl der fehlenden Monate) und **je Arbeitgeber**: Januar bis Dezember mit Brutto,
  Steuern, Sozialabgaben, Netto, Auszahlung und dem Stand im Konto; darunter die Summe (Σ).
- **Überblick des Jahres:** Brutto, Netto, Steuern, Sozialabgaben, Zahl der Abrechnungen – zum Kopieren und Teilen
  (z. B. für die Steuererklärung).
- **Antippen** einer Zeile: alle Beträge jedes Dokuments, woher der Monat stammt, Link nach Paperless,
  **Korrigieren** (Monat, Art, Beträge, Arbeitgeber) und **Wie gelesen** (Korrektur zurücknehmen).
- **Lohnsteuerbescheinigung:** Zeile für Zeile gegen die Summe der Abrechnungen (3 ↔ Steuer-Brutto, 4–7 ↔ Lohnsteuer,
  Soli, Kirchensteuer, 23a/25/26/27 ↔ Arbeitnehmeranteile). Bis 1 € gilt als gleich. Lässt sich ein Scan nicht lesen,
  trägt man die Werte mit „Werte eintragen“ ein.
- **Lohnsteuerbescheinigungen als Liste** (ab 1.13.0): alle über alle Jahre, mit Bruttoarbeitslohn und Lohnsteuer;
  aufgeklappt alle gelesenen Zeilen, Vergleich mit den Abrechnungen, Dokument und Korrigieren. „Lohnsteuer“ neben den
  Jahren springt hin. Auch Dokumente mit „Lohnsteuerkarte“ im Titel werden gefunden.
- **Meldungen zur Sozialversicherung** (ab 1.12.0): alle Meldebescheinigungen (§ 28a SGB IV / § 25 DEÜV) als Liste über
  alle Jahre, neueste zuerst – Grund der Abgabe (Jahresmeldung, An-/Abmeldung …), Zeitraum, Arbeitgeber, gemeldetes
  Entgelt; aufgeklappt Einzugsstelle, Datum und Dokument. Mehrere Meldungen in einem Dokument bekommen je eine Zeile,
  dieselbe Meldung in mehreren Dokumenten steht einmal da („2× abgelegt“). Nicht ganz Gelesenes ist orange und lässt
  sich eintragen („Korrigieren“). „SV-Meldungen“ neben den Jahren springt zur Liste. Gefunden über Dokumenttyp oder
  Titel mit „Meldebescheinigung“/„Jahresmeldung“ und „Sozialversicherung“/„SV“ (eine Meldebescheinigung vom
  Einwohnermeldeamt zählt nicht). Versicherungsnummer, Geburtsdatum und Name werden nicht gelesen.
- **Hinweise** oben: fehlende Abrechnungen und Punkte zu prüfen – mit Sprung in den peBs Assistenten.
- **Deaktivieren** (ab 1.9.0) oben rechts am Arbeitgeber: für einen Arbeitgeber, bei dem du gerade nicht mehr
  arbeitest. Du wählst den letzten Monat dort (Vorschläge: letzte Abrechnung, letzte Gutschrift); danach wird nichts
  mehr erwartet – keine fehlenden Monate, keine Erinnerungen im Assistenten, keine Lohnsteuerbescheinigung für die
  Jahre danach. Alles bis dahin bleibt samt Summen. In späteren Jahren steht er unten als „deaktiviert“ mit
  **Wieder aktivieren**: Ab dem gewählten Monat wird wieder erwartet, die Zeit dazwischen zählt als **Pause**.
- **Zahnrad:** nur Administratoren, Kontoabgleich, „fehlende Monate melden ab“, weitere Dokumenttypen; je Arbeitgeber
  Name, Person, Beginn, Ende, Suchwort fürs Konto, Zahltag, Zusammenfassen, Ausblenden, Pausen (von–bis, ab 1.9.0),
  Deaktivieren / Wieder aktivieren.

## Regeln

- **Erwartet** wird je Arbeitgeber jeder Monat vom Beginn (Einstellung, sonst die erste Abrechnung) bis zum Ende
  (Einstellung) bzw. bis heute. **Fehlend** ist ein Monat 20 Tage nach Monatsende („kommt noch“ bis dahin).
- Kommen drei fällige Monate lang weder Abrechnung noch Gutschrift, fragt der Assistent, ob die Beschäftigung
  **beendet** ist – statt vieler fehlender Monate.
- **Ende = deaktiviert** (ab 1.9.0): Nach dem Ende wird nichts mehr erwartet. **Pausen** (von–bis) sind Monate ohne
  Erwartung („pausiert“) – sie entstehen beim Wieder-Aktivieren oder von Hand und zählen bei „beendet?“ nicht mit;
  die Jahreswerte auf den Abrechnungen laufen über eine Pause hinweg weiter. Reicht eine Pause bis an das Ende, endete
  die Beschäftigung schon vor der Pause.
- **Mehrere Abrechnungen im Monat:** Eine **Korrektur** ersetzt den Monat (die neueste gilt), eine **Sonderzahlung**
  zählt dazu, **doppelt** Abgelegtes (gleiche Beträge) zählt einmal. Zwei verschiedene ohne Kennzeichnung kommen zur
  Entscheidung in den Assistenten; bis dahin zählt die neuere.
- **Konto** (peBs Kontoauszüge): alle Gehaltseingänge (Kategorie „Lohn / Gehalt“) und die Gutschriften mit dem
  Suchwort des Arbeitgebers. Ist der Absender über eine passende Auszahlung bekannt, wird jeder Monat ab seiner ersten
  Gutschrift erwartet. Gehaltseingänge, zu denen keine Abrechnung passt, stehen als Hinweis oben („Gehaltseingänge
  ohne Abrechnung in Paperless“). Passt die Auszahlung (sonst das
  Netto) genau → ✓; sonst „weicht ab“. Passt einer der Beträge rund um „Auszahlungsbetrag“ auf den Cent zu einer
  Gutschrift, gilt er als Auszahlung (grünes Bank-Häkchen) – so stimmen auch schlecht gelesene Scans. Eine Gutschrift in einem Monat ohne Abrechnung steht beim fehlenden Monat. Vor
  der ersten gefundenen Gutschrift wird nicht verglichen.
- **Jahreswerte** auf den Abrechnungen werden mit der Summe der Monate verglichen, wenn alle Monate ab Januar da sind.

## Im peBs Assistenten („Zu entscheiden“)

Die Integration bietet `assistent_offen` und `assistent_entscheiden` an – der Assistent zeigt die Einträge von selbst:

- **Fehlende Gehaltsabrechnungen:** je fehlendem Monat **Hochladen**, **Gibt es nicht** (z. B. Elternzeit) oder
  **Beschäftigung endete vorher**; fehlende Lohnsteuerbescheinigungen (ab 1. März des Folgejahres).
- **Gehaltsabrechnungen prüfen:** zwei Abrechnungen im Monat (Korrektur oder Sonderzahlung?), geschätzter oder fehlender
  Monat, nicht lesbare Beträge, abweichende Gutschrift („Passt so“), Lohnsteuerbescheinigung passt nicht zur Summe,
  Arbeitgeber vermutlich beendet.
- **Von Claude gelesen** (ab 1.4.0): Vorschläge aus gescannten Dokumenten – siehe unten.
- **Beträge nicht lesbar** (ab 1.7.0 mit zwei weiteren Antworten): **Speichern** (Brutto, Netto, Auszahlung selbst
  eintragen), **Claude lesen lassen**, **Ignorieren (ohne Beträge)** – der Monat zählt als da, nur fehlen seine Beträge
  in den Summen; die Frage kommt nicht wieder, und das Dokument geht nicht mehr an Claude (zurück mit „Wieder fragen“
  unter „Verworfen“) –, **Keine Gehaltsabrechnung** (zählt gar nicht) und **Dokument überall löschen**.
- **Dokument überall löschen** (ab 1.7.0, mit peBs Assistent ab 1.54.0; auch bei „Monat fehlt“ eines Dokuments ohne
  Text): Nach einer Rückfrage ruft die Integration `pebs_assistent.ueberall_loeschen` auf – mit dem Benutzer, der
  gedrückt hat (nur Administratoren). Das Dokument kommt in Paperless in den Papierkorb (dort wiederherstellbar) und
  verschwindet im Assistenten samt der Datei, die er in Synology Drive abgelegt hat; hier ist es sofort vergessen.
  Fehlt der Monat danach, steht er unter „Fehlende Gehaltsabrechnungen“. Ein PDF mit Passwort können weder Paperless
  noch Claude lesen (Hinweis „Scan ohne Texterkennung oder PDF mit Passwort?“). Ab peBs Assistent 1.57.0: Passwort
  dort unter Einstellungen → „PDFs mit Passwort“ hinterlegen – neue Abrechnungen entsperrt er beim Hochladen selbst,
  schon abgelegte mit „Entsperren und neu einlesen“ unter „Dokument anzeigen“ (die alte kommt in den Papierkorb von
  Paperless). Sonst Beträge selbst eintragen oder ignorieren.

## Claude liest Scans (ab 1.4.0)

Fehlen nach dem Einlesen Brutto, Netto oder Auszahlung, Steuern und Sozialversicherung zugleich, ist der Monat nur
aus dem Datum geschätzt – oder fehlen in einer Lohnsteuerbescheinigung Zeilen oder das Jahr –, gibt die Integration
das Dokument an den peBs Assistenten (ab 1.48.0, Dienst `werte_lesen`). Die Claude-Aufgabe sieht sich die Seiten
dort als Bilder an und liest alle Werte: Monat, Brutto, Steuer-Brutto, Lohnsteuer, Solidaritätszuschlag,
Kirchensteuer, die vier Sozialversicherungen (Arbeitnehmeranteile), Netto und Auszahlung bzw. die Zeilen 3–7, 23 a
und 25–27 der Lohnsteuerbescheinigung.

- Jedes Dokument geht nur einmal an Claude (höchstens 12 je Lauf, die neuesten zuerst); von Hand Eingetragenes nicht.
- Die Werte kommen als **Vorschlag** unter „Zu entscheiden“ › „Gehaltsabrechnungen prüfen“ › „Von Claude gelesen“.
  Ab 1.8.0 (mit peBs Assistent ab 1.55.0) steht im Eintrag als kleine Tabelle alles, was Claude gelesen hat, rechts
  daneben, was bisher galt: **fett**, was fehlte oder anders gelesen war (das wird übernommen), grau, was bleibt
  (gleich gelesen, von Hand eingetragen, steht laut Claude nicht drauf), orange mit ⚠, wo Claude unsicher war.
  „Dokument anzeigen“ zeigt den Scan darunter zum Vergleichen. **Übernehmen** speichert die fetten Werte direkt wie
  „Korrigieren“ (zurück mit „Wie gelesen“), **Ändern** öffnet sie als Felder (Dokument darüber) zum Korrigieren und
  Speichern, **Verwerfen** lässt alles, wie es ist, **Neu lesen lassen** schickt das Dokument noch einmal an Claude.
  Bis dahin zählt nur das Gelesene.
- Ab 1.11.1: Weicht die Gutschrift eines Monats ab und ändert der Vorschlag den verglichenen Betrag (Auszahlung,
  sonst Netto), wartet „Gutschrift weicht ab“, bis der Vorschlag entschieden ist – meist war nur falsch gelesen.
  Der Vorschlag sagt unter „Konto:“, ob Claudes Wert auf den Cent zur Gutschrift passt (dann erledigt
  „Übernehmen“ beides); sonst steht „Gutschrift weicht ab“ nach der Entscheidung wieder da.
- „Beträge nicht lesbar“ sagt, ob Claude gerade liest; dort gibt es auch „Claude lesen lassen“ (z. B. wenn die
  Einstellung aus ist).
- Einstellung `claude_lesen` (Zahnrad, Standard an). Die Karte zeigt oben, wie viele Scans Claude liest und wie viele
  Vorschläge warten.

## Einrichten

1. Im Marketplace (HACS) dieses Repository als benutzerdefiniertes Repository (Integration) hinzufügen und
   installieren, Home Assistant neu starten.
2. Einstellungen → Geräte & Dienste → Integration hinzufügen → **peBs Gehaltsabrechnungen** (keine Fragen).
3. Karte in ein Dashboard (z. B. Tab „Gehalt“ im Dashboard Finanzen, Ansicht „Panel“):

```yaml
type: custom:pebs-gehaltsabrechnungen-karte
# titel: Gehaltsabrechnungen
# arbeitgeber: [musterfirma]   # optional: nur diese Arbeitgeber
```

Voraussetzung: die Paperless-ngx-Integration von Home Assistant. Optional: peBs Assistent (Hochladen, Entscheidungen),
peBs Kontoauszüge (Kontoabgleich).

## Datenschutz

- Standardmäßig dürfen **nur Administratoren** die Dienste nutzen (Karte, Assistent) – umstellbar im Zahnrad.
  Löschen geht immer nur für Administratoren (der Assistent prüft den Benutzer, der gedrückt hat).
- Der Sensor `sensor.pebs_gehaltsabrechnungen` zählt nur fehlende Abrechnungen (Attribute: zu prüfen, Zahl der
  Dokumente) – keine Beträge.
- Steuer-ID, Sozialversicherungsnummer, Bankverbindung und Namen werden nicht gelesen. Die Diagnose liefert nur
  Anzahlen; ihr „Aufbau“ zeigt Bezeichnungen mit unkenntlichen Ziffern und Namen.
- Claude liest Scans (ab 1.4.0, abschaltbar): Die Claude-Aufgabe des peBs Assistenten sieht das Dokument als Bild –
  so, wie sie dort jedes hochgeladene Dokument liest – und gibt nur die Beträge, den Monat bzw. das Jahr zurück, nie
  Nummern oder Namen. Die Werte holt diese Integration beim Assistenten ab (nur Administratoren); die Karte des
  Assistenten zeigt sie nur als Vorschlag unter „Zu entscheiden“ (wie alle Einträge dieser Integration – mit „Nur
  Administratoren“ nur für Administratoren). Im Speicher stehen sie bis zur Entscheidung als Vorschlag.

## Dienste

| Dienst | Zweck |
|---|---|
| `pebs_gehaltsabrechnungen.daten` | alles für die Karte (nur Antwort) |
| `pebs_gehaltsabrechnungen.verbund_korrektur` | ab 1.15.0: Dokument aus dem peBs Assistenten heraus zurücknehmen, ändern oder wieder zählen |
| `pebs_gehaltsabrechnungen.aktualisieren` | Paperless und Kontoauszüge neu lesen |
| `pebs_gehaltsabrechnungen.korrektur` | Monat, Art (`regulaer`, `sonder`, `korrektur`, `ignorieren`), Beträge oder Arbeitgeber eines Dokuments von Hand; `zuruecksetzen` |
| `pebs_gehaltsabrechnungen.arbeitgeber` | Name, Person, Beginn, Ende, Suchwort, Zahltag (`ende`/`voraus`), Zusammenfassen, Ausblenden, Monat ohne Abrechnung; ab 1.9.0 `deaktivieren` (letzter Monat), `wieder_ab` (Monat – die Zeit seit dem Ende wird Pause), `pause_von`/`pause_bis`, `pause_weg` |
| `pebs_gehaltsabrechnungen.einstellungen` | `nur_admins`, `konto`, `typen`, `typen_lstb`, `pruefen_ab`, `claude_lesen` |
| `pebs_gehaltsabrechnungen.diagnose` | nur Anzahlen; `layout` (`neueste`, `wenigste` oder Paperless-Kennung) zeigt den Aufbau ohne Inhalt |
| `pebs_gehaltsabrechnungen.verbund_dokumente` | ab 1.14.0 für „Verarbeitet und weitergeleitet an“ im peBs Assistenten: Bereich je Dokument, keine Beträge (nur Antwort) |
| `pebs_gehaltsabrechnungen.assistent_offen` / `assistent_entscheiden` | „Zu entscheiden“ im peBs Assistenten |

Neu gelesen wird stündlich, kurz nach einer neuen Auswertung im Assistenten und nach neuen Buchungen in peBs
Kontoauszüge; je Lauf höchstens 60 neue Dokumente (der Rest gleich danach). Was Claude gelesen hat, holt die
Integration ab, sobald der Assistent das Ereignis `pebs_assistent_werte_gelesen` meldet (und bei jedem Lauf).

## Lizenz

MIT – siehe [LICENSE](LICENSE).

## Haftungsausschluss

Privates Hobbyprojekt – kostenlos und ohne Gewähr. Die Nutzung erfolgt auf eigene Gefahr; prüfe Ergebnisse und
Einstellungen selbst, bevor du dich darauf verlässt. Keine Steuer- oder Rechtsberatung – maßgeblich sind die Abrechnungen und
Bescheinigungen selbst.

*Private hobby project, provided free of charge and without any warranty – use at your own risk.*
