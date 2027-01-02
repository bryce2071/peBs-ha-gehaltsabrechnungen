# Hinweise für Claude

## Versionsnummern und Releases

- Jede Änderung an `custom_components/` bekommt eine neue Versionsnummer `x.y.z`: Fehlerbehebung → z, neue Funktion → y, große Umstellung → x.
- Die Nummer steht an diesen Stellen und muss überall gleich sein (der Test `tests/test_paket.py` prüft das):
  - `custom_components/pebs_gehaltsabrechnungen/manifest.json` („version“)
  - `custom_components/pebs_gehaltsabrechnungen/const.py` (`VERSION`)
  - `custom_components/pebs_gehaltsabrechnungen/frontend/pebs-gehaltsabrechnungen-karte.js` (`VERSION`)
- Nach dem Push auf `main` legt die Action „Release“ (`.github/workflows/release.yml`) Tag und GitHub-Release mit dieser Nummer an (ohne „v“). Die Commit-Texte seit dem letzten Release werden zu den Release-Notes – deshalb als Betreff „x.y.z: Was ist neu“ und darunter kurz auf Deutsch, was sich ändert.
- Ohne neue Nummer gibt es kein Release, und der Marketplace in Home Assistant bietet kein Update an. Tags und Releases nicht von Hand anlegen oder verschieben.
- In Home Assistant installieren: warten, bis GitHub das Release zeigt (`git ls-remote --tags origin`), dann im Marketplace `update_information` und `download` für dieses Repo (Kennung 1500650622), danach Home Assistant neu starten.
- Beim Nutzer eingerichtet (17.12.2026): Dashboard „Finanzen“ (`dashboard-finanzen`), Tab „Gehalt“ (Pfad `gehalt`, Panel; am 27.12.2026 zwischen „Versicherungen Sparverträge“ und „Google Play“ – die Reihenfolge der Tabs ändert sich mit neuen Tabs). Wo die Karte gerade liegt, sagt der Websocket `pebs_gehaltsabrechnungen/ort`.
- Neue Funktionen in der Karte immer auch in den zugeklappten Erklärungen beschreiben („Wichtig zu wissen“, „Was wird verglichen?“, „Was bedeuten die Einstellungen?“).

## Datenschutz (Gehaltsdaten!)

- Das Repo ist öffentlich: keine echten Namen, Arbeitgeber, Beträge, Nummern oder Dokumenttexte in Code, Tests, Kommentaren oder Commits – auch nicht „anonymisiert“ nachgebaut. Beispiele in `tests/beispiele.py` und `tests/conftest.py` sind frei erfunden (Musterfirma, Musterstadt).
- Echte Abrechnungen nur in Home Assistant prüfen und dabei nur Zählwerte ansehen: Dienst `pebs_gehaltsabrechnungen.diagnose` (Anzahlen). Passt das Auslesen nicht, mit `layout` den Aufbau ansehen (`neueste`, `wenigste`, `alle` – mit `lstb: true` die Bescheinigungen – oder eine Paperless-Kennung) – Ziffern als 9, unbekannte Wörter als x, ohne IBAN (`lesen.maskiert`). Keine Beträge, Namen oder Texte in den Chat übernehmen.
- Die Integration liest nur (Paperless über den Zugang der Paperless-ngx-Integration, Konto über `pebs_kontoauszuege.buchungen`) und speichert keine Zugangsdaten. Gelöscht wird nur über den peBs Assistenten (`pebs_assistent.ueberall_loeschen`, ab 1.7.0) – auf Knopfdruck nach einer Rückfrage, mit dem Kontext des Benutzers. „Nur Administratoren“ (Standard) sperrt alle Dienste für andere Benutzer (`__init__._erlaubt`); der Sensor zeigt keine Beträge.

## Aufbau

- Reine Logik ohne Home Assistant (`python -m pytest tests`):
  - `lesen.py` – Text aus Paperless lesen: `abrechnung_lesen` (Weg 1 Zeile: `_zeile_holen`, Weg 2 Spalten: `_spalten_holen` mit `_zuordnen` nach der Mitte der Spalte; Jahreswerte aus Zeilen mit „Jahr“/„kumuliert“), `monat_finden` (Stichwort im Text → Titel → erster Monat oben → Datum aus Paperless), `art_finden` (Korrektur, Sonderzahlung nur aus Titel und Kopf), `lstb_lesen` (Zeilen des amtlichen Musters, Euro und Cent auch in zwei Spalten), `typ_art`/`titel_art`, `maskiert` (Diagnose).
  - Bezeichnungen je Feld in `_MUSTER_TEXT`; `_DAVOR_NICHT` verwirft Arbeitgeberanteile, Zuschüsse, pauschale Steuer. Neue Schreibweisen dort ergänzen und in `tests/beispiele.py` mit einem erfundenen Beispiel abdecken.
  - Ändert sich das Auslesen so, dass alte Ergebnisse falsch wären: `LESER_VERSION` in `const.py` erhöhen – dann wird jedes Dokument neu gelesen.
  - Ab 1.1.0: Lesefehler der Texterkennung bei Beträgen mit EUR glätten (`_glaetten`, gleiche Länge), unscharfe
    Schreibweisen (`_BR` für Brutto, „Stever“, „Nettoentgeit“, „Auszahlungsbeirag“), Spalten ohne eigenen Wert
    (`_NEUTRAL`: KV-/PV-/RV-/AV-Brutto, Abzüge-Summen) zählen mit; gleich viele Beträge wie Spalten → der Reihe nach
    (`_wertzeile`); zwischen Bezeichnung und Betrag nur Füllwerk (`_FUELL`); Abschnitt „Jahreswerte“ bis zur nächsten
    Überschrift „Abrechnung der …“ (doppelte Textebene); Zeilen mit „Σ“ zählen nicht.
  - Ab 1.2.0 (`LESER_VERSION` 3): `_auszahlung_kandidaten` – alle Beträge rund um „Auszahlungsbetrag“ (Zeile danach und
    drei Zeilen darunter); `_bank_zuordnen` nimmt den, der auf den Cent zu einer Gutschrift passt, als Auszahlung
    (`auszahlung_konto`, von Hand Eingetragenes bleibt). `_plausibel` verwirft eine Auszahlung unter 30 % oder über
    125 % des Nettos. `personalnummer` liefert nur eine Prüfsumme (sha256, 8 Zeichen) und die letzten zwei Ziffern –
    die Nummer selbst wird nie gespeichert; mehrere Nummern beim selben Arbeitgeber → Reihen `<key>~<prüfsumme>`
    (`_arbeitgeber_festlegen`), Gutschriften desselben Absenders an die Reihe mit der ähnlichsten Auszahlung
    (`_reihe_fuer`).
  - Ab 1.3.0: Allgemeiner Korrespondent mit Gutschriften von mehreren Absendern → nicht zuordenbare Dokumente bekommen
    `ag_unklar` (Kandidaten); ihre Reihe hat `unklar` (Name „Arbeitgeber unklar“), erwartet keine Monate und keine
    Bescheinigung; Entscheidung `d:<id>:arbeitgeber` mit Aktionen `ag=<key>` (setzt die Korrektur `arbeitgeber`).
  - Ab 1.3.1 (`LESER_VERSION` 4): `_MON_JAHR_NAME` (Jahr vor dem Monatsnamen, „2025_Mai“), `_MON_NAME` auch mit „_“;
    im Titel zählt jeder Treffer (`finditer`), nicht nur der erste („_Mai_4711_“ ist kein Jahr).
  - `logik.py` – `auswerten` (Arbeitgeber: `_bank_zuordnen` – Absender der genau passenden Gutschrift, `_arbeitgeber_festlegen` – von Hand, Korrespondent oder bei `ALLGEMEIN` der Absender; Korrekturen von Hand über `_wirksam`, je Monat `_monat_zaehlen`, Konto `_konto_abgleichen` mit gelerntem Abstand, Zeitraum und Status je Monat, Jahressummen, `_lstb_vergleich`, `_jahreswerte_pruefen`, Entscheidungen `_offene`, `fremde` = Gehaltsabsender ohne Abrechnung), `entscheiden`, `korrektur_setzen`, `arbeitgeber_setzen`, `einstellungen_setzen`, `speicher_sauber`, `diagnose`.
  - Ab 1.4.0 – Claude liest Scans: `braucht_lesen` (wirksames Dokument), `lesen_anfragen` (Ergebnis `lesen_anfragen` in
    `auswerten`; Status „neu“ = Knopf, sonst nur mit `einstellungen.claude_lesen` und nie zweimal), `lesen_felder`
    (Abrechnung: monat + `FELDER`; Bescheinigung: jahr + `LSTB_FELDER`), `HINWEIS_ABRECHNUNG`/`HINWEIS_LSTB` (gehen als
    `hinweis` an Claude), Stand je Dokument in `sp["lesen"][pid]` (`_lesen_sauber`: status neu|angefragt|laeuft|
    beantwortet|abgebrochen|fehler, auftrag, werte, unsicher, antwort, entscheidung uebernommen|verworfen),
    `lesen_stand_uebernehmen` (nur der zuletzt geschickte Auftrag), Vorschlag `d:<pid>:vorschlag` (`vorschlag_felder`
    – nur Fehlendes oder anders Gelesenes, Handwerte bleiben; `_vorschlag_eintrag`, Aktionen vorschlag, neu_lesen,
    vorschlag_weg; „Beträge nicht lesbar“ entfällt, solange ein Vorschlag offen ist), `_lesen_hinweis`/`_lesen_knopf`
    (`einstellungen.lesen_da` setzt der Kern nur für die Auswertung), `lesen_uebersicht` (Anzahlen für Karte und
    Diagnose `claude_liest`).
  - Ab 1.8.0 – Vorschlag mit Tabelle: Feld `tabelle` am Eintrag `d:<pid>:vorschlag` (`_vorschlag_tabelle`: alles, was
    Claude gelesen hat; normal = wird übernommen (die `felder`), `blass` = bleibt (gleich gelesen, von Hand, steht
    nicht drauf), `unsicher` nur an übernommenen; Anzeige ab peBs Assistent 1.55.0). „Übernehmen“ (`vorschlag`, haupt)
    ohne Formular – ohne `werte` nimmt `entscheiden` die Felder des Eintrags aus `erg` (`_angezeigte_werte`) –,
    „Ändern“ (`vorschlag_aendern`, Formular) schickt `werte`. Ändert der Assistent `tabelle` oder die Regel „Hauptknopf
    ohne Formular verschwindet bei offenem Formular“, hier mitziehen.
  - Ab 1.11.1 – „weicht ab“ wartet auf Claude: `_konto_mit_vorschlag` (in `_offene`) – weicht die Gutschrift eines
    Monats ab und ändert ein offener Vorschlag bei einer gezählten Abrechnung ohne passende Gutschrift den Betrag aus
    `_betrag_fuer_konto` (Auszahlung, sonst Netto), entfällt `k:<ag>:<monat>`; der Vorschlag bekommt die Zeile
    „Konto:“ (`_konto_vorschlag_text`: passt auf den Cent / weicht auch so ab) und `bezuege` mit den Gutschriften.
    Anlass: Auszahlung falsch aus dem Text gelesen, Netto gar nicht – `_plausibel` konnte nichts prüfen, und der
    Nutzer sah zwei gleiche Beträge (Konto) und „weicht ab“. Test: `test_gutschrift_weicht_ab_wartet_auf_claudes_vorschlag`.
  - Ab 1.7.0 – „Beträge nicht lesbar“: Korrektur `ohne_werte` (Aktion `ohne_werte` „Ignorieren (ohne Beträge)“,
    zurück mit `wieder_fragen`; der Monat zählt, `braucht_lesen` nein, der Eintrag steht unter `verworfen`) und
    Aktion `loeschen` „Dokument überall löschen“ mit `frage` (`_loeschen_knopf`, nur mit `einstellungen.loeschen_da` –
    setzt der Kern wie `lesen_da` – und auch bei „Monat fehlt“ eines Dokuments mit `leer`). `entscheiden` gibt dafür
    nur `{ok, loeschen: pid}` zurück; `kern._loeschen` ruft `pebs_assistent.ueberall_loeschen` (paperless_id,
    herkunft) mit `call.context` auf (`async_dienst(…, kontext)`) und vergisst danach `gelesen`, `korrekturen` und
    `lesen` der Kennung. Ändern sich Dienst, Felder oder Antwort im Assistenten (`kern._ueberall_loeschen`), hier
    mitziehen. `korrektur_setzen` speichert keine Korrektur mehr, in der nur noch „geändert“ stünde.
  - Ab 1.9.0 – Deaktivieren und Pausen: Arbeitgeber-Feld `pausen` (Liste `{von, bis}`, `_pausen_sauber` sortiert und
    legt Überlappendes zusammen, höchstens `MAX_PAUSEN`). `arbeitgeber_setzen` mit `deaktivieren` (letzter Monat →
    `ende`, `weiter` aus), `wieder_ab` (Zeit nach dem Ende bis zum Vormonat wird Pause, `ende` leer), `pause_von`/
    `pause_bis`, `pause_weg`; danach `_ende_mit_pausen` (Pausen nach dem Ende fallen weg, reicht eine Pause bis ans Ende,
    rückt das Ende vor die Pause) – Antwort mit `ende`. In `auswerten`: Status `pause`, vermutetes Ende erst nach der
    letzten vergangenen Pause (`ende_nach_pause`), Jahre nur aus Pause tauchen nicht auf, `_jahreswerte_pruefen` springt
    über Pausen; je Arbeitgeber `seit` (Beginn vor „prüfen ab“), `gutschrift_bis` (letzter Monat mit Gutschrift),
    `pausen`. Karte: „Deaktivieren“/„Wieder aktivieren“ im Kopf des Arbeitgebers (Formular `_deaktFormHtml`, `ort`
    jahr|einst), Pausenmonate als eine Zeile (`_mitPausen`), deaktivierte in späteren Jahren unten (`_inaktivHtml`).
  - Ab 1.12.0 – Meldebescheinigungen zur Sozialversicherung (`doc_art` „sv“): `lesen.sv_lesen` (zwei Formulararten:
    „Meldeentgelt : …“ mit „Zeitraum von … bis …“ und das Kästchen-Formular „Beschäftigungszeit“/„Entgelt
    Rentenberechnung“; je Überschrift eine Meldung, der leere Storno-Teil zählt nicht), `_SV_ART` (braucht
    „Sozialversicherung“ oder „SV“ – sonst Einwohnermeldeamt). `auswerten` nimmt sie nach `_arbeitgeber_festlegen` aus
    `wirksam` heraus (keine Monate, keine Summen, nicht an Claude) → `logik.sv_liste` (Feld `sv`; Arbeitgeber nach dem
    Namen auf der Meldung, gleiche Meldungen zusammengefasst). Korrektur `meldungen: {nr: {grund, von, bis, entgelt}}`
    über den Dienst `korrektur` mit `meldung`. Karte: `_svHtml`. Schlüssel der Gründe in `const.SV_GRUENDE`.
  - Ab 1.13.0 – alle Lohnsteuerbescheinigungen als Liste: nur Karte (`_lstbListeHtml`, Daten aus `lstb`); das Formular
    ist dasselbe wie im Jahr, `_form.ort` „liste“ entscheidet, wo es aufgeht.
- Home-Assistant-Teil: `quellen.py` (Paperless-ngx, peBs Kontoauszüge), `kern.py` (Speicher `.storage/pebs_gehaltsabrechnungen` mit `gelesen` = Angaben und Leseergebnis je Paperless-Kennung, Zeitplan, Signale, Dienste, Diagnose, Fundstelle der Karte), `__init__.py` (Dienste mit Rechteprüfung, Websocket `pebs_gehaltsabrechnungen/ort` und `/abonnieren`, Karte), `sensor.py`, `config_flow.py`, Karte in `frontend/`.
- Rechnen läuft im Hintergrund-Thread auf Kopien (`Kern._rechnen`); Lesen der Texte ebenso (`_lesen_sync`).

## Zusammenspiel mit anderen peBs-Integrationen (dort mitziehen, wenn sich etwas ändert)

- **peBs Assistent:** „Zu entscheiden“ über `assistent_offen` (Gruppen `fehlt`, `pruefen`; Einträge mit `aktionen`, `felder`, `art: "hochladen"`) und `assistent_entscheiden` (`gruppe`, `id`, `aktion`, `werte`) – Aufbau siehe README des Assistenten. Ab 1.6.0 trägt jeder Eintrag mit Dokument seine `paperless_id` (`logik._abrechnungen_felder`): „Gutschrift weicht ab“ die Abrechnung des Monats plus Details mit den Abrechnungen und den Gutschriften (`konto.buchungen` aus `_konto_zeile`, Buchungstext bis 400 Zeichen), „mehrdeutig“ jede Abrechnung als Zeile der Details mit eigener `paperless_id` (Anzeige je Zeile ab Assistent 1.52.0), „Beschäftigung beendet?“ die letzte Abrechnung. Hochladen über `window.pebsAssistent.oeffnen(hass, { ansicht: "hochladen", titel, zurueck, zurueckText, herkunft })` (ohne `ziel` – der Assistent kennt Gehaltsabrechnungen nicht als Weitergabe-Ziel), Sprung zu den Entscheidungen mit `{ ansicht: "entscheiden", ziel: DOMAIN, gruppe }`. Signal `pebs_assistent_neu` → Paperless nach `NACHLAUF_S` neu lesen.
- **peBs Kontoauszüge:** `pebs_kontoauszuege.daten` (`teile: ["kategorien_namen"]`) für die Gehaltskategorien (`quellen.gehalt_gutschriften`: Lohn/Gehalt im Namen, z. B. „Einnahmen/Lohn / Gehalt“), dann `pebs_kontoauszuege.buchungen` mit `kategorie` bzw. `suche` (Suchwort des Arbeitgebers), `richtung: "ein"`, `von`, `auswertung: true`, Seiten (`pro_seite`, `seite`, Antwort `seiten`); Felder der Buchung `id`, `datum`, `betrag`, `gegenpartei`, `zweck`. Signal `pebs_kontoauszuege_neu`, Ereignis `pebs_kontoauszuege_import`.
- **peBs Assistent – Werte lesen** (ab Assistent 1.48.0): `kern._lesen` ruft `pebs_assistent.werte_lesen` mit
  `aktion: stand` (herkunft = DOMAIN; Einträge mit schluessel `d<pid>`, auftrag, status, werte, unsicher, antwort) und
  für jede Anfrage `aktion: neu` (schluessel, titel, paperless_id, felder, hinweis, kontext, wann sofort, pfad). Das
  Ereignis `pebs_assistent_werte_gelesen` (herkunft) löst nach `LESEN_NACHLAUF_S` das Abholen aus. Ändern sich Dienst,
  Felder oder Antwort im Assistenten (`werte_lesen.py`), hier mitziehen.
- **peBs Assistent – PDFs mit Passwort** (ab Assistent 1.57.0): Die Hinweise („Beträge nicht lesbar“ in `logik.py`,
  `d.leer` und „Wichtig zu wissen“ in der Karte, README) nennen den Weg dort: Passwort unter Einstellungen → „PDFs mit
  Passwort“, neue Abrechnungen werden beim Hochladen entsperrt, abgelegte mit „Entsperren und neu einlesen“ in der
  Vorschau (Dienst `pebs_assistent.entsperren`; die alte Fassung kommt danach überall weg wie mit
  `ueberall_loeschen`). Ändert sich der Weg im Assistenten, die Texte hier mitziehen.
- **Paperless-ngx-Integration:** Zugang aus `entry.data` (`url`, `api_key`, `verify_ssl`) wie in peBs Krankenkassenleistungen.
- Karte: die Bausteine „Rückmeldung beim Speichern“, „Animierter Aktualisieren-Knopf“, „✕ zum Leeren“, „Markieren und kopieren“ und „Weitergeben“ sind dieselben wie in allen peBs-Karten (übernommen aus peBs Kostenaufstellung 1.1.1, dort aus peBs Kontoauszüge 1.24.0) – Änderungen dort hierher mitziehen.

## Position halten (gemeinsamer Baustein)

- `PebsPosition` steht vor den übrigen gemeinsamen Bausteinen und ist in allen peBs-Karten gleich (zuletzt aus peBs
  Einkäufe, Stand 28.12.2026) – Änderungen in allen Karten mitziehen. Eingebunden mit `PebsPosition.anbinden(this.shadowRoot)`
  direkt nach `attachShadow`: Was angetippt wurde, bleibt beim Neuzeichnen an seiner Stelle (verschwindet es, rückt das
  Nächste nach); ohne Tippen bleibt stehen, was oben im Bild ist. Eigenes Rollen, Mausrad, Tasten und eine Größenänderung
  des Bildes (Handy-Tastatur) beenden den Halt.
- Von selbst rollt die Karte nur über `PebsPosition.zeigen(el)`: nur so weit, dass der Anfang zu sehen ist
  (`{ ganz: true }`: das ganze Element, wenn es passt) – kein `scrollIntoView` mit `block: "start"`/`"center"`, nie von
  selbst ganz nach oben. `{ oben: true }` nur für Sprünge aus einer anderen Karte (Link mit Parameter).
- `PebsPosition` ab 1.11.2: fängt `wurzel.innerHTML = …` ab und hält die Höhe der Karte, bis die neue `ha-card` ihren
  Inhalt zeigt (Lit zeichnet erst im nächsten Microtask – vorher rollte die Seite beim Tippen ganz nach oben); beim
  Tippen gelten zuerst Elemente mit `data-…`/`id`, dann erst Klassen. Gleich in allen peBs-Karten (seit 24.12.2026).
- `PebsPosition` ab 1.17.3 (28.12.2026) wieder gleich wie in allen peBs-Karten (aus peBs Einkäufe): kennt „Weitere zeigen“-Knöpfe: Mit dem Attribut `data-pebs-weiter` am Knopf (bei Umschaltern nur zugeklappt) hält er fest, was über dem Knopf steht, und neue Zeilen wachsen nach unten.

## ✕ zum Leeren (gemeinsamer Baustein)

- Regel für alle peBs-Karten (Wunsch des Nutzers vom 8.12.2026): in jedem Eingabe- und Suchfeld ein ✕ zum Löschen des
  Eingetippten. `PebsLeeren` in
  `custom_components/pebs_gehaltsabrechnungen/frontend/pebs-gehaltsabrechnungen-karte.js` steht vor „Markieren und
  kopieren“ und ist in allen peBs-Karten mit Eingabefeldern gleich – Änderungen in allen Karten mitziehen; für neue
  Karten unverändert aus einer bestehenden nehmen. Eingebunden mit `PebsLeeren.anbinden(this.shadowRoot)` in
  `GehaltKarte`. Neue Felder brauchen nichts: Der Baustein kennzeichnet sie selbst (MutationObserver, Attribut
  `data-pebs-x`).
- Verhalten: Steht etwas im Feld, zeigt es rechts ein ✕ – in Suchfeldern immer (`type="search"` oder „such“, „search“,
  „filter“ in Name, Klasse, Platzhalter bzw. `data-*` → `data-pebs-x="suche"`), in anderen Feldern nur mit Fokus, am
  Rechner auch beim Darüberfahren. Schmale Felder (unter 110 px, `data-pebs-x-eng`) bekommen ein kleineres ✕,
  mehrzeilige eins oben rechts (links vom Rollbalken). Tipp aufs ✕: Feld leer, `input` sofort, `change` beim Verlassen
  des Felds wie beim Tippen – oder sofort, wenn es nicht ausgewählt war; ein nicht ausgewähltes Suchfeld bekommt dabei
  keinen Fokus (am Handy geht keine Tastatur auf). Strg+Z gleich danach holt den Text zurück.
- Technik: Das ✕ ist ein Hintergrundbild im Feld (kein zusätzliches Element, das Layout bleibt); der Tipp in seinen
  Bereich wird in der Capture-Phase der Wurzel abgefangen (`pointerdown`, `mousedown`, `click`). Felder ohne
  Platzhalter bekommen `placeholder=" "`, damit `:placeholder-shown` „leer“ erkennt. Seit 28.12.2026 (Version 1.17.1)
  prüft auch `mousedown` den Tipp, wenn kein `pointerdown` ankam – am Handy schluckt der Griff zum Vergrößern
  niedriger Textfelder (unten rechts, für Finger rund 30 px groß) sonst die Berührung, nur `mousedown` und `click`
  kommen an.
- Ohne ✕ bleiben Datum und Uhrzeit, Haken, Schieber und Dateiauswahl, schreibgeschützte Felder und Felder mit
  `data-pebs-x="aus"` – für Felder mit eigenem Knopf zum Leeren (hier keins).
- Erklärt zugeklappt unter „Wichtig zu wissen“ (Punkt „✕ zum Leeren“, seit 1.17.2).

## peBs-Verbund (ab 1.11.0)

- Zentrale im peBs Assistenten (ab 1.69.0, Beschreibung dort in `docs/verbund.md`). Bewusst kein `verbund_suchen`
  und keine eigenen Einträge: Gehaltsdaten gehen nicht an andere Integrationen (die Zentrale ruft ohne Benutzer auf –
  „Nur Administratoren“ griffe dort nicht). Weitergegeben werden nur Kennungen: `logik._abrechnungen_felder` gibt
  Einträgen in „Zu entscheiden“ `bezuege` (`buchung:` der zugeordneten und abweichenden Gutschriften – deshalb `id`
  in `_konto_zeile` → `buchungen`; das Dokument kennt der Assistent über `paperless_id`), `logik._zeile_bezuege` jeder
  Monatszeile (`paperless:` der Abrechnungen, `buchung:` der Gutschriften). Karte: gemeinsamer Baustein `PebsVerbund`
  (gleich in allen peBs-Karten, nach „Weitergeben“), Zeile am Ende von `_detailsHtml` (id `z:<ag>:<monat>`). Hilfe
  „Wichtig zu wissen“. Tests in `tests/test_logik.py` (`test_konto_passt_weicht_ab_und_gutschrift_ohne_abrechnung`).

- Ab 1.14.0 Dienst `verbund_dokumente` (`logik.dokument_orte`): für „Verarbeitet und weitergeleitet an“ im peBs
  Assistenten (ab 1.85.0) nur Bereich mit Monat bzw. Jahr – keine Beträge, keine Arbeitgeber. Sprung `?pebs_gehalt=` kennt
  dazu `lstb-<Paperless-Nr.>` und `sv-<Meldung>` (`_sprungLesen`). Test: `tests/test_verbund_dokumente.py`.

## Zeitgeber erst nach dem Start (ab 1.11.3, gemeinsamer Baustein)

- `nach_start.py` ist in allen Integrationen mit diesem Baustein gleich (Änderungen überall mitziehen): `async_call_later`
  und `async_track_time_interval` von dort statt aus `homeassistant.helpers.event` nehmen – `tests/test_nach_start.py`
  prüft das. Die Zeit läuft erst ab dem fertigen Start. Grund: Home Assistant wartet am Ende des Starts auf alle
  angemeldeten Aufgaben, höchstens 5 Minuten; das Einlesen hielt den Start so lange auf. Auch der erste Lauf beim Start
  gehört dahin – kein `hass.async_create_task` in `async_start`.
  Eingebaut in (Stand 27.12.2026): Assistent, Kostenaufstellung, Versicherungen, Strom & Wasser, Gehaltsabrechnungen,
  Kontoauszüge, Krankenkassenleistungen, Diabetes-Live, Hausanalyse, Garantieablaufliste, Google Play, Laborwerte,
  Einkäufe, Update-Überwachung, Grundlast, YouTube-Serien, FRITZ!Box-Infos, BVB-Infos, Geräteverwaltung. Bewusst nicht:
  YourLoops und Medikamente (Alarme und Erinnerungen sollen nach einem Neustart nicht später kommen), Warmwasser und
  Aquarium (Steuerung), Logs-Auswertung (misst den Start selbst); Fahrtenbuch und Dawarich warten schon selbst mit
  `async_at_started`; die übrigen haben beim Start keine solche Aufgabe.

## Korrigieren aus dem peBs Assistenten (ab 1.15.0)

- Dienst `verbund_korrektur` (Vertrag: `docs/verbund.md` im Repo peBs-ha-assistent, Punkt 9; `aktion` stand | weg | zurueck |
  aendern | annehmen, `paperless_id`/`dokument`, `id`, `wert`). „Keine Gehaltsunterlage“ lässt ein Dokument hier nicht mehr zählen. Code: `logik.dokument_korrektur`: Korrektur `art: ignorieren` (auch für Meldungen zur Sozialversicherung); `LESEN_HINWEIS` lässt Claude den Dokumenttyp setzen, wenn der Nutzer ein Dokument hierher gibt.
  Die Karte des Assistenten zeigt die Knöpfe unter „Verarbeitet und weitergeleitet an“ – ändern sich Felder, dort mitziehen.

## Dubletten (Regel für alle peBs-Integrationen, festgelegt am 27.12.2026)

- Wunsch des Nutzers: Vor jedem automatischen Anlegen oder Übernehmen prüfen, ob es das schon gibt.
  - Sicher doppelt: das neue Exemplar von selbst weg, das ältere bleibt mit allem, was daran hängt. Nur eine Meldung
    „… war eine Dublette“ – keine Aufgabe, zählt nirgends mit –, mit „Zurückholen“, wo es geht.
  - Unsicher: eine Frage „Ist das doppelt?“ mit Ja und Nein und beiden Dokumenten bzw. Einträgen direkt darunter
    (nebeneinander, am Handy untereinander). Nur dann eine Aufgabe.
  - Anderes Datum, anderer Betrag, andere Nummer oder eine andere Person im Haushalt: kein Doppel, keine Frage.
- Dokumente (Paperless, Synology Drive) prüft und löscht nur peBs Assistent; hier geht es um die eigenen Einträge.
  Vorbild: Repo peBs-ha-assistent, `dubletten_logik.py`, `dubletten.py`, in der Karte `_dublettenHtml` und
  `_dubletteFrageHtml` (dort in der CLAUDE.md: „Dubletten ab“).
- Diese Regel ist hier nur festgehalten. Was es in dieser Integration schon gegen Doppeltes gibt, steht oben; bei der
  nächsten passenden Änderung angleichen. Verlangt eine Regel oben ausdrücklich ein OK vor dem Löschen, vorher fragen.

## Aktualisieren-Knopf und „Zuletzt aktualisiert“ (feste Regel für alle peBs-Karten, 27.12.2026)

- Jeder Knopf, der Daten neu holt, nutzt den gemeinsamen Baustein `PebsAktualisieren` (Attribut `data-pebs-ak`, unverändert
  aus den anderen Karten): Solange es läuft, dreht sich das ⟳; danach kurz ✓ (grün) oder rot mit dem Grund. Holt die
  Integration von selbst Daten, setzt die Karte `data-pebs-ak="laeuft"`.
- Beim Knopf steht immer `pebsStand(zeit)`: „Zuletzt aktualisiert: TT.MM.JJJJ, HH:MM Uhr“ – mit Datum, nicht „Stand“,
  „heute“ oder „vor 5 Min.“. `zeit` ist der letzte gelungene Abruf der Integration; lädt der Knopf nur die Ansicht neu,
  der Zeitpunkt dieses Ladens. Nach dem Aktualisieren muss dort die neue Zeit stehen.
- `pebsStand` steht direkt hinter `PebsAktualisieren` und ist in allen peBs-Karten gleich.

## „Antworten“ im Baustein „Weitergeben“ (gemeinsamer Baustein, ab 1.10.0)

- Wunsch des Nutzers (20.12.2026): direkt unter Claudes Antwort antworten können, ohne woandershin zu springen.
- Unter der letzten beantworteten Rückfrage aus „Claude fragen“ steht „Antworten“ – das Feld öffnet sich genau dort
  (`fragenFormular(karte, k, auf)`), gesendet über `pebs_assistent.frage` mit `antwort_auf`; Claude sieht dabei Frage
  und Antwort davor. Erklärung zugeklappt in der Hilfe („Claude antworten (neu in 1.10)“). Abhaken durch Claude
  (`erledigen` → `<domain>.eintrag_erledigt`, peBs Assistent ab 1.68.0) gibt diese Karte nicht mit – ohne ändert sich
  nichts. Den Baustein in allen peBs-Karten gleich halten (Vorlage: eine aktuelle Karte, z. B. peBs Kontoauszüge).

## Fragen an Claude als orange Zahl (ab 1.17.0, Regel für alle peBs-Karten mit „Claude fragen“)

- Wunsch des Nutzers (27.12.2026): Alles, was er in Home Assistant in ein Claude-Feld eingibt, bekommt eine orange Zahl
  und zählt in jedem Bereich mit, wo das geht – vom Absenden, bis die Antwort gesehen ist.
- Der Baustein „Weitergeben“ (gleich in allen peBs-Karten, Stand peBs Assistent 1.97.0) schickt beim Fragen den Reiter
  mit (`pebsReiter()` der Karte) und hat die Helfer `claudeAnzahl` (je Eintrag, Schlüssel wie bei
  `PebsWeitergeben.knoepfe`), `claudeJeReiter` (Fragen ohne oder mit unbekanntem Reiter zählen beim angegebenen Reiter,
  so ergeben die Reiter zusammen alle Fragen der Karte), `claudeZahl` (orange mit Sprechblase, `.pebs-claude-zahl`) und
  `claudeNeu` (in `set hass`: neu zeichnen, wenn sich die Zahlen ändern). Daten: `sensor.pebs_assistent_in_arbeit`,
  Attribute `claude_schluessel` und `claude_reiter`. peBs Menü-Zahlen färbt die Zahl grau, wenn „Fragen an Claude“ der
  Karte nicht mitzählt.
- Hier: keine Reiter – Zahl an der Jahres-Auswahl (`gehalt:jahr:<Arbeitgeber>:<Jahr>`, nur Kennungen, keine Gehaltsdaten), die Listen „Lohnsteuerbescheinigungen“ (`gehalt:lstb`) und „Meldebescheinigungen“ (`gehalt:sv`) tragen sie am Knopf „Claude fragen“ (peBs Menü-Zahlen). `set hass` zeichnet bei `claudeNeu` neu. Hilfe: Punkt in „Wichtig zu wissen“.
- Neue Einträge mit „Claude fragen“ bekommen die Zahl ebenso, neue Bereiche die Summe ihrer Einträge.

## Veröffentlichung: Lizenz, Haftungsausschluss, keine echten Daten

Das Repo ist öffentlich. Seit 6.12.2026 gilt (so für alle peBs-Repos festgelegt):

- Lizenz MIT (Datei `LICENSE`). Die README endet mit dem Abschnitt „Haftungsausschluss“ (privates Hobbyprojekt,
  kostenlos und ohne Gewähr, Nutzung auf eigene Gefahr, darunter eine englische Zeile) – beim Überarbeiten der
  README stehen lassen.
- Tests, Beispiele und Kommentare nur mit erfundenen Namen und Orten (z. B. „Musterstadt“): keine echten Namen,
  Adressen, Koordinaten, Kennzeichen, Vertrags- oder Versichertennummern, Zugangsdaten oder Messwerte.

## Auswahllisten von A bis Z (gemeinsamer Baustein, ab 1.18.0)

- Regel für alle peBs-Karten (Wunsch des Nutzers vom 30.12.2026): alle Pull-Down-Felder alphabetisch von A bis Z – deutsch
  sortiert, Groß/klein egal, Umlaute beim Grundbuchstaben, Zahlen nach ihrem Wert.
- Baustein `PebsAz` (steht vor „✕ zum Leeren“, in allen peBs-Karten gleich – Änderungen überall mitziehen), eingebunden mit
  `PebsAz.anbinden(…)` direkt nach `PebsLeeren.anbinden(…)`. Er sortiert nach jedem Zeichnen jede `<datalist>` und jedes
  `<select>` mit dem Attribut `data-pebs-az`; die Auswahl bleibt erhalten. Oben bleiben Einträge mit leerem Wert („alle“,
  „automatisch“, „bitte wählen“), unten Einträge zum Neuanlegen (Wert beginnt mit „+“ oder „__“, oder ist „-“).
- Kein `data-pebs-az` bekommen Listen mit eigener Reihenfolge: Zeiträume, Jahre, Sortierung, Zustand, Einheiten, Stufen,
  Ja/Nein. Eine `<datalist>` mit eigener Reihenfolge bekommt `data-pebs-az="aus"`.
- Hier gekennzeichnet – `pebs-gehaltsabrechnungen-karte.js`: `data-f="art"`, `data-f="arbeitgeber"`, `data-f="grund"`, `data-f="gleich"`.
- Neue Auswahllisten mit Namen (Personen, Kategorien, Konten, Gruppen …) immer mit `data-pebs-az` anlegen. Vorbild für
  Sortieren schon beim Erzeugen: peBs Geräteverwaltung (`az`, `azPaare`). Erklärt zugeklappt in der Hilfe der Karte
  („Auswahllisten von A bis Z“).

## Fragezeichen und Zahnrad (ab 1.19.0, gemeinsamer Baustein `PebsLeiste`)

- Regel des Nutzers für alle peBs-Karten (30.12.2026, Muster: peBs FRITZ!Box-Infos 1.14.0): Erklärungen stehen nur hinter
  einem Fragezeichen, Einstellungen nur hinter einem Zahnrad – beide rechts außen in einer schmalen Zeile über der Karte.
  Nur die Zeichen öffnen (nicht die Zeile, kein Pfeil nach unten). Der Bereich geht direkt darunter auf: Erklärungen grün
  umrandet, Einstellungen blau (`#1976d2`), Kopf- und Fußzeile in der Rahmenfarbe mit Pfeil nach oben, beide schließen auf
  ganzer Breite. Abschnitte der Erklärungen als kräftige Balken: „Zu den Einstellungen“ (nur solange sie offen sind),
  „Zum Reiter …“ (nur der gerade offene Reiter – nicht überall dieselbe Hilfe), „Allgemein“.
- Baustein `PebsLeiste` (Block „Fragezeichen und Zahnrad (gleich in allen peBs-Karten)“, Vorlage: peBs-ha-update-ueberwachung (ab 1.3.0)) –
  unverändert übernehmen. Er hält Zeile und Bereiche in einem eigenen Knoten (`#pl`) und setzt ihn nach jedem Zeichnen an
  den Anfang des Schattenbaums: `PebsLeiste.zeichnen(this, { hilfe, einst, einstHilfe, geaendert, neu })` direkt nach
  dem Zeichnen, vor dem Anbinden der Klicks. Offen/zu: `PebsLeiste.offen(karte, name)`, `PebsLeiste.oeffnen(…)`.
- peBs Menü-Zahlen (ab 2.14.0): `pebsEinstellungenPlatz()` gibt `PebsLeiste.platz(this)` zurück – bei offenen
  Einstellungen `#pl-mz`, sonst `null`. Dort stehen die Schalter „Im Menü mitzählen“; Menü-Zahlen zeigt für die Karte kein
  eigenes Zahnrad mehr. Hat die Karte keine eigenen Einstellungen, zeigt sie das Zahnrad nur, wenn Menü-Zahlen nachfragt.
- In dieser Karte:
  - `this._einst` ist jetzt ein Zugriff auf `PebsLeiste` (offen/zu); `_einstHtml()` steht im blauen Bereich, das Zahnrad in der Kopfzeile der Karte gibt es nicht mehr. Erklärungen aus `_einstHtml()` stehen bei offenen Einstellungen als „Zu den Einstellungen“ hinter dem Fragezeichen.
  - `_darstellen` sammelt alle `_hilfe`-Blöcke in `this._plTeile` (Paare aus Schlüssel und HTML): `allgemein` steht unter „Allgemein“, der Rest unter dem Abschnitt zur offenen Ansicht bzw. zum offenen Reiter.
- Auf- und Zuklappen: gemeinsamer Baustein `PebsKlappen` (unverändert aus peBs News 1.10.0), eingebunden mit
  `PebsKlappen.anbinden(shadowRoot)` – Doppelpfeil rechts an jeder aufklappbaren Zeile, ganze Zeile antippbar, Zeile
  „Zuklappen“ am Ende; ausnehmen mit `data-pebs-klapp="aus"`. Keine eigene `summary::after`-Gestaltung in der Karte.
- Neue Erklärungen weiter mit `_hilfe(…)` im betroffenen Reiter schreiben – sie landen von selbst hinter dem Fragezeichen.
  Nicht wieder unten in den Reiter oder als eigenen Reiter „Hilfe“/„Einstellungen“ bauen.
- Geprüft am 30.12.2026 im Test-Browser (echtes Chrome mit nachgebautem Home Assistant: Fragezeichen, Reiterwechsel,
  Zuklappen, Platz für Menü-Zahlen übersteht das Neuzeichnen); im echten Home Assistant vom Nutzer noch nicht angesehen.

### Zeilenfarben, Version in der Kopfzeile (ab 1.19.1, Baustein `PebsLeiste` wie in peBs-ha-youtube 1.26.5)

- Aufklappbare Zeilen im grünen und blauen Bereich hinterlegt (`--pl-zeile` grau, `--pl-zeile-offen` hellgrün/hellblau, oben und „Zuklappen“ unten) und schmaler.
- Im blauen Bereich keine Trennlinien (`section`, `hr`) und kein Leerraum vor den Überschriften-Balken.
- Versionsnummer rechts in der Kopfzeile: Getter `pebsVersion` der Karte (oder `version` an `PebsLeiste.zeichnen`); eigene Versionszeilen in Erklärungen/Einstellungen entfernt.

## Kleines Fragezeichen am Abschnitt (ab 1.20.0)

- Wunsch des Nutzers (31.12.2026, Regel für alle peBs-Karten, Vorbild peBs Assistent 1.113.0): Die Erklärung zu einem
  einzelnen Abschnitt oder Kasten steht nicht oben hinter dem großen Fragezeichen, sondern hinter einem kleinen grünen
  Fragezeichen rechts in der Überschrift des Abschnitts. Hinter dem großen Fragezeichen bleibt, was die ganze Karte, einen
  ganzen Reiter oder die Einstellungen erklärt.
- Baustein in der Karte: `_hilfeK(key, titel, punkte, nachsatz)` → `{ knopf, text }` (gleich in allen Karten mit diesem
  Umbau; Stil `.hk-knopf`, `.hk-text`, `.hk-zu`, `.hk-kopf`). `knopf` gehört in die Überschrift, `text` direkt darunter.
  Auf und zu geht ohne Neuzeichnen (ein Klick-Hörer an der Wurzel, Attribut `data-hk`); offen bleibt über `_hkOffen`
  auch nach dem Neuzeichnen. Kein Knopf in einen `<button>` setzen.
- Hier: beim Vergleich mit der Lohnsteuerbescheinigung (`lstb-<Schlüssel>`), an der Liste der Lohnsteuerbescheinigungen (`lstbliste`) und an den Meldungen zur Sozialversicherung (`sv`).
- Neue Abschnitte mit eigener Erklärung genauso bauen, nicht mit `_hilfe(…)`.
- Geprüft am 31.12.2026: Baustein für sich im Test-Browser (öffnen, schließen, Neuzeichnen, 40 px Tippfläche), die Karte
  selbst nur mit `node --check` und den Tests – nicht im Bild und nicht im echten Home Assistant.

## Sprung direkt zum Eintrag im peBs Assistenten (ab 1.21.0)

- Vorhaben des Nutzers (31.12.2026/1.1.2027): Fragen stehen nur im Persönlichen Assistenten, ein Tipp in der Karte
  springt direkt zur Entscheidung (peBs Assistent ab 1.114.0, Parameter `eintrag`). Hier: `zumAssistenten|fehlt|f:<ag>:<Monat>`
  an der Zeile eines fehlenden Monats → `_a_zumAssistenten(gruppe, eintrag)`. Die Sammel-Hinweise oben springen weiter
  zur Gruppe. „Deaktivieren“/„Wieder aktivieren“ am Arbeitgeber und „Korrigieren“ bleiben in der Karte (Einstellung bzw.
  Korrektur – Linie des Nutzers).

## „Wessen Abrechnungen sind das?“ im peBs Assistenten (ab 1.22.0)

Wunsch des Nutzers vom 1.1.2027: die Frage „Für wen?“ überall im Persönlichen Assistenten, wo es Sinn macht.

- Dritte Gruppe unter „Zu entscheiden“: `person` („Gehalt: Wessen Abrechnungen sind das?“), gebaut in
  `logik.person_gruppe(arbeitgeber)` und am Ende von `_offene` angehängt. Ein Eintrag je Arbeitgeber (Reihe) ohne
  `person`, nicht ausgeblendet, mit mindestens einem Dokument; Kennung `p:<key>`.
- Ab 1.23.0 stehen die Dokumente in der Frage (Kritik des Nutzers vom 2.1.2027: „Wie soll ich eine Person zuordnen, wenn
  du mir nicht mal sagst, um welche Abrechnung es geht?“): `logik._person_dokumente` liefert `paperless_id` (neuestes,
  steht mit offenem Formular über dem Feld) und `details` (je Dokument eine Zeile mit Monat bzw. Jahr, Titel, Beträgen
  und eigener `paperless_id`; ab `PERSON_ZEILEN` die neuesten und das älteste, dazu die Zeile `rest`, der `kern` den
  Sprung in den Tab „Gehalt“ mitgibt). Regel für alle peBs-Integrationen: Jede Frage im Assistenten bringt die
  Dokumente bzw. Einträge mit, um die es geht – nie nur Name und Anzahl. Test:
  `test_wessen_abrechnungen_zeigt_die_dokumente`.
- Ab 1.24.0 erst selbst nachsehen, dann fragen (Nutzer, 2.1.2027; Regel für alle peBs-Integrationen):
  `lesen.personen_im_text` sucht die Vornamen der HA-Personen im Text und Titel (ohne Zeilen mit Ansprechpartnern), Feld
  `personen` je Dokument (`LESER_VERSION` 5 liest alles einmal neu); `logik._person_erkannt`: genau ein Name je
  Arbeitgeber → `person` mit `person_auto`, keine Frage; von Hand geht vor; mehrere → Frage nennt sie. Anzahlen in
  `diagnose` unter `personen_erkannt`. Test: `test_person_steht_auf_dem_dokument`.
- Aktionen: `person` (Formular, Feld `person`), `egal` („Nicht mehr fragen“ → Feld `person_egal` am Arbeitgeber, steht
  dann unter „Verworfen“ mit `wiederherstellen`). `logik.person_entscheiden` speichert über `arbeitgeber_setzen`.
- `kern` macht aus dem Textfeld eine Auswahl mit den Personen aus Home Assistant (`_personen_namen`), wenn es welche gibt.
- Die Zahlen `fehlt`/`pruefen` (Sensor, orange Zahlen der Karte) zählen die Frage nicht mit.
- Karte: am Arbeitgeber-Kopf die orange Marke „Für wen?“ (`_personFragen`), Sprung mit
  `zumAssistenten|person|p:<key>`. Die Person bleibt im Zahnrad des Arbeitgebers änderbar.
- Tests: `tests/test_logik.py::test_wessen_abrechnungen_im_assistenten`.

- Ab 1.24.1: Auch Fehlendes bringt mit, was es gibt (`logik._nachbarn`): fehlender Monat → Abrechnung davor und danach und die
  Gutschrift, fehlende Lohnsteuerbescheinigung → alle Abrechnungen des Jahres. Test: `test_fehlendes_bringt_mit_was_es_gibt`.
