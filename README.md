# peBs Gehaltsabrechnungen

Home-Assistant-Integration mit Karte: **alle Gehaltsabrechnungen als Liste je Monat** – mit **Prüfung auf
Vollständigkeit**, **Jahressummen**, **Abgleich mit dem Konto** und **Vergleich mit der Lohnsteuerbescheinigung**.

- **Woher:** Gehaltsabrechnungen und Lohnsteuerbescheinigungen aus **Paperless-ngx** (Zugang der Paperless-ngx-
  Integration von Home Assistant – kein eigener Token). Gefunden wird über den Dokumenttyp (Gehalts-, Lohn-, Entgelt-,
  Verdienstabrechnung, Bezügemitteilung, Lohnsteuerbescheinigung …; weitere Namen in den Einstellungen) und über den
  Titel („Gehaltsabrechnung März 2026“). Die Integration liest nur. Der Monat kommt aus dem Text, sonst aus dem Titel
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
- **Hinweise** oben: fehlende Abrechnungen und Punkte zu prüfen – mit Sprung in den peBs Assistenten.
- **Zahnrad:** nur Administratoren, Kontoabgleich, „fehlende Monate melden ab“, weitere Dokumenttypen; je Arbeitgeber
  Name, Person, Beginn, Ende, Suchwort fürs Konto, Zahltag, Zusammenfassen, Ausblenden.

## Regeln

- **Erwartet** wird je Arbeitgeber jeder Monat vom Beginn (Einstellung, sonst die erste Abrechnung) bis zum Ende
  (Einstellung) bzw. bis heute. **Fehlend** ist ein Monat 20 Tage nach Monatsende („kommt noch“ bis dahin).
- Kommen drei fällige Monate lang weder Abrechnung noch Gutschrift, fragt der Assistent, ob die Beschäftigung
  **beendet** ist – statt vieler fehlender Monate.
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
- Der Sensor `sensor.pebs_gehaltsabrechnungen` zählt nur fehlende Abrechnungen (Attribute: zu prüfen, Zahl der
  Dokumente) – keine Beträge.
- Steuer-ID, Sozialversicherungsnummer, Bankverbindung und Namen werden nicht gelesen. Die Diagnose liefert nur
  Anzahlen; ihr „Aufbau“ zeigt Bezeichnungen mit unkenntlichen Ziffern und Namen.

## Dienste

| Dienst | Zweck |
|---|---|
| `pebs_gehaltsabrechnungen.daten` | alles für die Karte (nur Antwort) |
| `pebs_gehaltsabrechnungen.aktualisieren` | Paperless und Kontoauszüge neu lesen |
| `pebs_gehaltsabrechnungen.korrektur` | Monat, Art (`regulaer`, `sonder`, `korrektur`, `ignorieren`), Beträge oder Arbeitgeber eines Dokuments von Hand; `zuruecksetzen` |
| `pebs_gehaltsabrechnungen.arbeitgeber` | Name, Person, Beginn, Ende, Suchwort, Zahltag (`ende`/`voraus`), Zusammenfassen, Ausblenden, Monat ohne Abrechnung |
| `pebs_gehaltsabrechnungen.einstellungen` | `nur_admins`, `konto`, `typen`, `typen_lstb`, `pruefen_ab` |
| `pebs_gehaltsabrechnungen.diagnose` | nur Anzahlen; `layout` (`neueste`, `wenigste` oder Paperless-Kennung) zeigt den Aufbau ohne Inhalt |
| `pebs_gehaltsabrechnungen.assistent_offen` / `assistent_entscheiden` | „Zu entscheiden“ im peBs Assistenten |

Neu gelesen wird stündlich, kurz nach einer neuen Auswertung im Assistenten und nach neuen Buchungen in peBs
Kontoauszüge; je Lauf höchstens 60 neue Dokumente (der Rest gleich danach).
