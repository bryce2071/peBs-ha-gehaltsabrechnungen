/*
 * peBs Gehaltsabrechnungen – Karte für Home Assistant
 *
 * type: custom:pebs-gehaltsabrechnungen-karte
 * titel: Gehaltsabrechnungen    # optional
 * arbeitgeber: [musterfirma]    # optional: nur diese Arbeitgeber (Kennung oder Name)
 *
 * Alle Daten kommen von der Integration „peBs Gehaltsabrechnungen“ (Dienst pebs_gehaltsabrechnungen.daten): Sie liest
 * Gehaltsabrechnungen, Lohnsteuer- und Meldebescheinigungen (Sozialversicherung) aus Paperless und die Gutschriften aus peBs Kontoauszüge.
 * Hochgeladen wird über den peBs Assistenten (window.pebsAssistent.oeffnen), fehlende und unklare Abrechnungen
 * entscheidet man dort unter „Zu entscheiden“. Sprung hierher: ?pebs_gehalt=<Jahr>, <JJJJ-MM>, lstb-<Paperless-Nr.> oder sv-<Meldung>.
 * Quelle: peBs (MIT-Lizenz)
 */
(() => {
  const TAG = "pebs-gehaltsabrechnungen-karte";
  const VERSION = "1.24.0";
  if (customElements.get(TAG)) return;
  const DOMAIN = "pebs_gehaltsabrechnungen";
  const HERKUNFT = "peBs Gehaltsabrechnungen";
  const PARAM = "pebs_gehalt";
  const ROT = "var(--error-color, #db4437)";
  const GRUEN = "var(--success-color, #43a047)";
  const ORANGE = "#f47230";

  // ------------------------------------------------------------------ Hilfen
  const ok = (v) => typeof v === "number" && Number.isFinite(v);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const nf = {};
  const zahlF = (v, d = 2) => {
    if (!ok(v)) return "–";
    const k = String(d);
    nf[k] = nf[k] || new Intl.NumberFormat("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d });
    return nf[k].format(v).replace("-", "−");
  };
  const NB = "\u00a0";
  const eur = (v, d = 2) => (ok(v) ? `${zahlF(v, d)}${NB}€` : "–");
  const datum = (iso) => (iso ? `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}` : "–");
  const zeit = (iso) => (iso ? `${datum(iso.slice(0, 10))} ${iso.slice(11, 16)}` : "–");
  const MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];
  const MONATE_L = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
  const monatK = (m) => (m ? MONATE[Number(m.slice(5, 7)) - 1] : "–");
  const monatL = (m) => (m ? `${MONATE_L[Number(m.slice(5, 7)) - 1]} ${m.slice(0, 4)}` : "–");
  const monatEnde = (m) => {
    const j = Number(m.slice(0, 4));
    const mo = Number(m.slice(5, 7));
    return `${m}-${String(new Date(j, mo, 0).getDate()).padStart(2, "0")}`;
  };
  // JJJJ-MM plus n Monate (ab 1.9)
  const monatPlus = (m, n) => {
    const x = Number(m.slice(0, 4)) * 12 + Number(m.slice(5, 7)) - 1 + n;
    return `${String(Math.floor(x / 12)).padStart(4, "0")}-${String((x % 12) + 1).padStart(2, "0")}`;
  };
  const MONAT_RE = /^\d{4}-(0[1-9]|1[0-2])$/;
  const zeitraumL = (von, bis) => (von === bis ? monatL(von) : von.slice(0, 4) === bis.slice(0, 4) ? `${MONATE_L[Number(von.slice(5, 7)) - 1]} – ${monatL(bis)}` : `${monatL(von)} – ${monatL(bis)}`);
  const pfadOk = (p) => typeof p === "string" && p.length <= 300 && /^\/[^/\\\s<>"'`][^\\\s<>"'`]*$/.test(p);
  const urlOk = (u) => typeof u === "string" && /^https?:\/\/[^\s<>"'`]+$/.test(u);
  // Zahl aus einem Eingabefeld: „1.234,5“, „48,12“, „48.12“
  const zahlLesen = (t) => {
    let s = String(t ?? "").trim().replace(/\s/g, "").replace("€", "");
    if (!s) return null;
    if (s.includes(",")) s = s.replace(/\./g, "").replace(",", ".");
    else if ((s.match(/\./g) || []).length > 1) s = s.replace(/\./g, "");
    const x = Number(s);
    return Number.isFinite(x) ? x : NaN;
  };
  const QUELLE_MONAT = { text: "aus dem Text", titel: "aus dem Titel", allgemein: "erster Monat im Text", datum: "geschätzt aus dem Datum in Paperless", hand: "von dir eingetragen" };
  const STATUS = {
    da: { icon: "mdi:check-circle", farbe: GRUEN, text: "da" },
    fehlt: { icon: "mdi:alert-circle", farbe: ROT, text: "fehlt" },
    kommt: { icon: "mdi:clock-outline", farbe: "var(--secondary-text-color)", text: "kommt noch" },
    ohne: { icon: "mdi:minus-circle-outline", farbe: "var(--secondary-text-color)", text: "gibt es nicht" },
    vorher: { icon: "mdi:circle-small", farbe: "var(--secondary-text-color)", text: "vor Beginn" },
    nachher: { icon: "mdi:circle-small", farbe: "var(--secondary-text-color)", text: "nach Ende" },
    pause: { icon: "mdi:pause-circle-outline", farbe: "var(--secondary-text-color)", text: "pausiert" }, // ab 1.9
  };
  const NICHT_ERWARTET = ["vorher", "nachher", "pause"];
  const KONTO = {
    ok: { icon: "mdi:bank-check", farbe: GRUEN, text: "Gutschrift passt" },
    quittiert: { icon: "mdi:bank-check", farbe: "var(--secondary-text-color)", text: "Gutschrift weicht ab – „passt so“ bestätigt" },
    abweichung: { icon: "mdi:bank-remove", farbe: ORANGE, text: "Gutschrift weicht ab" },
    teil: { icon: "mdi:bank-outline", farbe: ORANGE, text: "nur ein Teil auf dem Konto gefunden" },
    keine: { icon: "mdi:bank-off-outline", farbe: "var(--secondary-text-color)", text: "keine Gutschrift gefunden (anderes Konto?)" },
    gutschrift: { icon: "mdi:bank-transfer-in", farbe: ROT, text: "Gutschrift ohne Abrechnung" },
  };

  const STIL = `
    :host { display:block; }
    ha-card { overflow:hidden; position:relative; container-type:inline-size; }
    /* Home Assistant sperrt im Dashboard das Markieren (hui-root: user-select:none) – Texte der Karte wieder markierbar */
    ha-card { -webkit-user-select:text; user-select:text; -webkit-touch-callout:default; }
    button, select, label, summary, .chips, .tip, .zeile .pfeil { -webkit-user-select:none; user-select:none; }
    .kopf { display:flex; align-items:center; gap:10px; padding:14px 16px 4px; }
    .kopf > ha-icon { color:var(--primary-color); }
    .kopf .t { font-size:1.2rem; font-weight:600; flex:1; min-width:0; }
    .kopf .stand { font-size:.74rem; font-weight:400; color:var(--secondary-text-color); }
    .kopf button.rund { border:0; background:transparent; color:var(--secondary-text-color); border-radius:50%; width:38px; height:38px; display:inline-flex; align-items:center; justify-content:center; cursor:pointer; padding:0; flex:none; }
    .kopf button.rund:hover, .kopf button.rund.an { background:rgba(127,127,127,.12); color:var(--primary-color); }
    .kopf button.rund ha-icon { --mdc-icon-size:22px; }
    .inhalt { padding:6px 16px 16px; }
    .leiste { display:flex; flex-wrap:wrap; gap:6px; align-items:center; margin:6px 0 8px; }
    .chips { display:flex; gap:5px; flex-wrap:wrap; }
    .chips button { font:inherit; font-size:.8rem; border:1px solid var(--divider-color); background:transparent; color:var(--primary-text-color); border-radius:14px; padding:4px 11px; cursor:pointer; display:inline-flex; align-items:center; gap:4px; }
    .chips button.an { background:var(--primary-color); border-color:var(--primary-color); color:var(--text-primary-color, #fff); }
    .chips button .zahl { font-size:.7rem; font-weight:700; color:${ROT}; }
    .chips button.an .zahl { color:inherit; }
    .kpis { display:grid; grid-template-columns:repeat(auto-fill, minmax(min(140px, 46%), 1fr)); gap:8px; margin:6px 0 8px; }
    .kpi { background:var(--secondary-background-color, rgba(127,127,127,.08)); border-radius:12px; padding:9px 11px; min-width:0; }
    .kpi .l { font-size:.74rem; color:var(--secondary-text-color); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
    .kpi .w { font-size:1.08rem; font-weight:700; margin-top:2px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; font-variant-numeric:tabular-nums; }
    .kpi .s { font-size:.72rem; color:var(--secondary-text-color); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
    .kpi.rot .w { color:${ROT}; } .kpi.gruen .w { color:${GRUEN}; }
    h3 { font-size:.98rem; margin:16px 0 4px; display:flex; align-items:center; gap:6px; flex-wrap:wrap; }
    h3 ha-icon { --mdc-icon-size:20px; color:var(--primary-color); }
    h3 .r { margin-left:auto; font-size:.78rem; font-weight:400; color:var(--secondary-text-color); }
    .ag { border:1px solid var(--divider-color); border-radius:14px; margin:10px 0; overflow:hidden; }
    .ag-kopf { padding:10px 12px 4px; display:flex; gap:8px; align-items:baseline; flex-wrap:wrap; }
    .ag-kopf .n { font-weight:600; }
    .ag-kopf .u { font-size:.76rem; color:var(--secondary-text-color); }
    .ag-kopf .rechts { margin-left:auto; align-self:center; }
    .ag > .form { margin:4px 12px 10px; }
    .zeile.s-pause { cursor:default; opacity:.7; }
    .inaktiv { border:1px dashed var(--divider-color); border-radius:14px; margin:10px 0; padding:6px 12px; }
    .inaktiv-z { display:flex; gap:8px; align-items:center; flex-wrap:wrap; font-size:.84rem; color:var(--secondary-text-color); padding:4px 0; }
    .inaktiv-z b { color:var(--primary-text-color); }
    .inaktiv-z .rechts { margin-left:auto; }
    .tabelle { padding:0 8px 8px; }
    .zeile { display:grid; grid-template-columns:38px 22px repeat(5, minmax(0, 1fr)) 22px; gap:2px 6px; align-items:center; padding:7px 4px; border-bottom:1px solid var(--divider-color); cursor:pointer; font-size:.86rem; }
    .zeile.kopfz { cursor:default; font-size:.72rem; color:var(--secondary-text-color); font-weight:600; padding-top:4px; }
    .zeile.summe { cursor:default; font-weight:700; border-bottom:0; border-top:2px solid var(--divider-color); }
    .zeile .m { font-weight:600; display:flex; flex-direction:column; line-height:1.15; min-width:0; }
    .zeile .m small { font-size:.62rem; font-weight:600; color:var(--secondary-text-color); white-space:nowrap; overflow:hidden; }
    .zeile .z { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
    .zeile .lang { grid-column:3 / 8; font-size:.8rem; color:var(--secondary-text-color); display:flex; gap:6px; align-items:center; flex-wrap:wrap; min-width:0; }
    .zeile.s-fehlt .lang { color:${ROT}; }
    .zeile ha-icon { --mdc-icon-size:18px; }
    .zeile.s-vorher, .zeile.s-nachher { opacity:.6; }
    .zeile.auf { background:rgba(127,127,127,.06); }
    @container (max-width: 560px) {
      .zeile { grid-template-columns:36px 20px repeat(2, minmax(0, 1fr)) 20px; }
      .zeile .c-s, .zeile .c-v, .zeile .c-n { display:none; }
      .zeile .lang { grid-column:3 / 5; }
    }
    .details { font-size:.82rem; background:var(--secondary-background-color, rgba(127,127,127,.06)); border-radius:10px; padding:8px 10px; margin:4px 0 8px; line-height:1.45; cursor:default; }
    .dok { border-bottom:1px dashed var(--divider-color); padding:4px 0 8px; margin-bottom:6px; }
    .dok:last-child { border-bottom:0; margin-bottom:0; }
    .dok .dt { font-weight:600; display:flex; gap:6px; align-items:center; flex-wrap:wrap; }
    .werte { display:grid; grid-template-columns:repeat(auto-fill, minmax(min(190px, 100%), 1fr)); gap:1px 14px; margin:6px 0; }
    .werte div { display:flex; justify-content:space-between; gap:8px; border-bottom:1px dotted rgba(127,127,127,.25); padding:1px 0; }
    .werte div span:last-child { font-variant-numeric:tabular-nums; white-space:nowrap; }
    .werte div.hand span:last-child::after { content:" ✎"; color:var(--primary-color); }
    .werte div.summe { font-weight:600; }
    .marke { display:inline-block; font-size:.7rem; font-weight:600; padding:1px 7px; border-radius:8px; background:rgba(127,127,127,.15); color:var(--secondary-text-color); white-space:nowrap; }
    .marke.gruen { background:rgba(67,160,71,.15); color:#2e7d32; }
    .marke.orange { background:rgba(244,114,48,.15); color:#c2410c; }
    .marke.rot { background:rgba(219,68,55,.14); color:#c62828; }
    .marke.blau { background:rgba(37,125,224,.14); color:#257de0; }
    .knoepfe { display:flex; gap:6px; flex-wrap:wrap; margin-top:6px; }
    button.k { font:inherit; font-size:.8rem; border:1px solid var(--divider-color); background:var(--card-background-color); color:var(--primary-text-color); border-radius:14px; padding:4px 11px; cursor:pointer; display:inline-flex; align-items:center; gap:4px; }
    button.k ha-icon { --mdc-icon-size:16px; }
    button.k.haupt { background:var(--primary-color); color:var(--text-primary-color, #fff); border-color:var(--primary-color); }
    button.k.mini { padding:2px 8px; font-size:.74rem; }
    a { color:var(--primary-color); }
    .form { border:1px solid var(--divider-color); border-radius:12px; padding:10px; margin:8px 0; background:var(--card-background-color); }
    .form h4 { margin:0 0 6px; font-size:.92rem; display:flex; align-items:center; gap:6px; }
    .feld { display:grid; grid-template-columns:repeat(auto-fill, minmax(min(150px, 100%), 1fr)); gap:8px; margin:6px 0; }
    .feld label { font-size:.74rem; color:var(--secondary-text-color); display:block; }
    .feld label > span { display:block; margin-bottom:2px; }
    .feld input, .feld select { font:inherit; font-size:.88rem; padding:7px 9px; border-radius:10px; border:1px solid var(--divider-color); background:var(--card-background-color); color:var(--primary-text-color); width:100%; box-sizing:border-box; }
    .feld .breit { grid-column:1 / -1; }
    label.haken { display:flex; gap:6px; align-items:center; font-size:.84rem; margin:6px 0; cursor:pointer; }
    .hinweis { border-left:4px solid var(--primary-color); padding:8px 10px; margin:8px 0; border-radius:8px; background:var(--secondary-background-color, rgba(127,127,127,.06)); font-size:.86rem; display:flex; gap:8px; align-items:flex-start; }
    .hinweis > ha-icon { --mdc-icon-size:20px; color:var(--primary-color); flex:none; margin-top:1px; }
    .hinweis > div { min-width:0; flex:1; }
    .hinweis.fehlt { border-color:${ROT}; } .hinweis.fehlt > ha-icon { color:${ROT}; }
    .hinweis.pruefen { border-color:${ORANGE}; } .hinweis.pruefen > ha-icon { color:${ORANGE}; }
    .hinweis.fehler { border-color:${ROT}; }
    .hinweis .t { font-weight:600; }
    .klein { font-size:.78rem; color:var(--secondary-text-color); }
    .leer { color:var(--secondary-text-color); font-size:.86rem; padding:10px 0; text-align:center; }
    .lade { padding:24px; text-align:center; color:var(--secondary-text-color); }
    .fehlertext { color:${ROT}; font-size:.84rem; }
    .meldung { margin:0 16px 6px; padding:7px 10px; border-radius:10px; background:var(--secondary-background-color, rgba(127,127,127,.08)); font-size:.84rem; }
    .einst { border:1px dashed var(--divider-color); border-radius:12px; padding:8px 12px; margin:6px 0 10px; }
    .einst h4 { margin:10px 0 4px; font-size:.9rem; display:flex; gap:6px; align-items:center; }
    .lstb { padding:2px 12px 10px; font-size:.84rem; }
    .lstb .kz { display:flex; gap:6px; align-items:center; flex-wrap:wrap; }
    .lstb .kz > span { flex:1 1 180px; min-width:0; }
    table { width:100%; border-collapse:collapse; font-size:.8rem; margin-top:6px; }
    th, td { padding:4px 3px; border-bottom:1px solid var(--divider-color); text-align:left; vertical-align:top; }
    th { font-size:.72rem; color:var(--secondary-text-color); font-weight:600; }
    td.z, th.z { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
    tr.ab td { color:#c2410c; font-weight:600; }
    .tip { position:absolute; z-index:5; pointer-events:none; background:var(--card-background-color, #fff); color:var(--primary-text-color); border:1px solid var(--divider-color); border-radius:8px; padding:6px 8px; font-size:.78rem; box-shadow:0 2px 8px rgba(0,0,0,.18); max-width:260px; display:none; line-height:1.45; }
    /* Kleines Fragezeichen am Abschnitt (gleich in allen peBs-Karten mit Abschnitts-Erklärungen) */
    .hk-knopf { flex: none; align-self: center; width: 40px; height: 40px; margin: -9px -8px -9px auto; padding: 0; border: 0; border-radius: 50%; background: none; color: var(--success-color, #43a047); cursor: pointer; display: inline-grid; place-items: center; font: inherit; vertical-align: middle; }
    .hk-knopf ha-icon, h2 .hk-knopf ha-icon, h3 .hk-knopf ha-icon, h4 .hk-knopf ha-icon { --mdc-icon-size: 22px; color: var(--success-color, #43a047); }
    .hk-knopf:hover, .hk-knopf:focus-visible { background: color-mix(in srgb, var(--success-color, #43a047) 18%, transparent); outline: none; }
    .hk-kopf { display: flex; align-items: center; gap: 6px; }
    h3 .r ~ .hk-knopf { margin-left: 0; }
    .hk-text { margin: 6px 0 8px; border: 2px solid var(--success-color, #43a047); border-radius: 10px; overflow: hidden; background: color-mix(in srgb, var(--success-color, #43a047) 9%, var(--card-background-color, #fff)); font-weight: 400; text-align: left; }
    .hk-text[hidden] { display: none; }
    .hk-inhalt { padding: 8px 12px; font-size: 13px; line-height: 1.45; color: var(--primary-text-color); }
    .hk-inhalt ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; } .hk-inhalt p { margin: 6px 0 0; } .hk-inhalt b { font-weight: 600; }
    .hk-zu { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 26px; margin: 0; padding: 2px 12px; border: 0; border-radius: 0; background: var(--success-color, #43a047); color: #fff; font: inherit; font-size: 13px; font-weight: 500; cursor: pointer; text-align: left; --mdc-icon-size: 16px; }
    .hk-zu ha-icon { color: #fff; --mdc-icon-size: 16px; }
    details.pebs-hilfe { border:1px dashed var(--divider-color); border-radius:10px; padding:6px 10px; margin:6px 0 8px; }
    details.pebs-hilfe > summary { cursor:pointer; list-style:none; display:flex; gap:6px; align-items:center; color:var(--primary-color); font-size:.86rem; font-weight:500; }
    details.pebs-hilfe > summary::-webkit-details-marker { display:none; }
    details.pebs-hilfe > summary ha-icon { --mdc-icon-size:18px; flex:none; }
    details.pebs-hilfe .pebs-hilfe-pfeil { margin-left:auto; transition:transform .2s; }
    details.pebs-hilfe[open] .pebs-hilfe-pfeil { transform:rotate(180deg); }
    .pebs-hilfe-text { font-size:.84rem; line-height:1.45; padding-top:6px; color:var(--primary-text-color); }
    .pebs-hilfe-text ul { margin:0; padding-left:18px; display:flex; flex-direction:column; gap:5px; }
    .pebs-hilfe-text p { margin:6px 0 0; } .pebs-hilfe-text b { font-weight:600; }
    .sv { border:1px solid var(--divider-color); border-radius:14px; margin:6px 0 10px; padding:2px 8px; overflow:hidden; }
    .sv-z { display:grid; grid-template-columns:22px minmax(0, 1fr) auto; gap:2px 8px; align-items:center; padding:8px 4px; border-bottom:1px solid var(--divider-color); cursor:pointer; font-size:.86rem; }
    .sv-z:last-child { border-bottom:0; }
    .sv-z.auf { background:rgba(127,127,127,.06); }
    .sv-z ha-icon { --mdc-icon-size:18px; }
    .sv-z .b { min-width:0; overflow-wrap:anywhere; line-height:1.3; }
    .sv-z .b b { font-weight:600; }
    .sv-z .z { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; font-weight:600; }
    .aus { opacity:.55; }
    details.fremde > summary { cursor:pointer; }
    details.fremde ul { margin:4px 0 0; padding-left:18px; }
  `;

  // ------------------------------------------------------------------ Position halten (gleich in allen peBs-Karten)
  // Was man antippt, bleibt beim Neuzeichnen der Karte genau an seiner Stelle auf dem Bildschirm – auch wenn sie kurz
  // nachlädt (solange hält die Karte ihre Höhe). Verschwindet es (z. B. ein erledigter Eintrag), rückt das Nächste an
  // seine Stelle. Zeichnet die Karte ohne Tippen neu (neue Daten), bleibt stehen, was oben im Bild ist. Rollt man selbst
  // (Wischen, Mausrad, Tasten), tippt man außerhalb der Karte oder ändert sich die Größe des Bildes (Tastatur auf dem
  // Handy), hält der Baustein nichts mehr fest; Elemente in einem Fenster über der Seite hält er nie. Von selbst rollt
  // eine Karte nie mehr ganz nach oben: PebsPosition.zeigen(el) bringt Aufgeklapptes nur so weit ins Bild, dass sein
  // Anfang zu sehen ist ({ ganz: true }: das ganze Element, wenn es passt); nur Sprünge aus einer anderen Karte dürfen
  // mit { oben: true } an den oberen Rand. Erkannt werden Elemente am Merkmal (data-…, id, name, for, href; sonst Tag und
  // Klassen) und ihrer Nummer darunter – so übersteht der Halt das Neuzeichnen (innerHTML).
  // „Weitere zeigen“ (Attribut data-pebs-weiter am Knopf, bei Umschaltern nur im zugeklappten Zustand): gehalten wird,
  // was über dem Knopf steht, nicht der Knopf oder das Nächste – neue Zeilen wachsen nach unten, die Ansicht bleibt stehen.
  // Einbinden: PebsPosition.anbinden(this.shadowRoot) direkt nach attachShadow; mehrfaches Anbinden schadet nicht.
  class PebsPosition {
    static anbinden(wurzel) {
      if (!wurzel || typeof MutationObserver === "undefined" || typeof wurzel.addEventListener !== "function") return null;
      let p = PebsPosition.gebunden.get(wurzel);
      if (!p) {
        try {
          p = new PebsPosition(wurzel);
        } catch (_e) {
          return null; // Tests ohne echtes DOM: ohne Halt
        }
        PebsPosition.gebunden.set(wurzel, p);
      }
      return p;
    }

    // Element ins Bild bringen, ohne zu springen: nur wenn sein Anfang nicht zu sehen ist, und nur so weit wie nötig.
    static zeigen(el, { oben = false, ganz = false, glatt = true } = {}) {
      if (!el?.isConnected || typeof el.getBoundingClientRect !== "function") return;
      for (const w of [el.shadowRoot, el.getRootNode?.()]) {
        const p = w && PebsPosition.gebunden.get(w);
        if (!p) continue;
        p.loslassen(); // die Karte will selbst dorthin – nichts mehr festhalten …
        p.frei = Date.now() + 1200; // … auch nicht beim gleich folgenden Neuzeichnen
      }
      const r = el.getBoundingClientRect();
      if (!r.height && !r.width) return;
      const kopf = PebsPosition.kopf(el);
      const hoehe = window.innerHeight || document.documentElement.clientHeight || 0;
      let dy = 0;
      if (oben || r.top < kopf) dy = r.top - kopf - 8;
      else {
        // so viel vom Anfang soll zu sehen sein: ein Drittel des Bildes – mit ganz das ganze Element, wenn es passt
        const passt = ganz && r.height <= hoehe - kopf - 16;
        const anfang = passt ? r.height : Math.min(r.height, Math.max(80, (hoehe - kopf) * 0.33));
        if (r.top + anfang > hoehe) dy = Math.min(r.top + anfang - hoehe + 8, r.top - kopf - 8);
      }
      if (Math.abs(dy) >= 1) PebsPosition.rollen(el, dy, glatt);
    }

    // Unterkante der Kopfleiste von Home Assistant (Titel und Tabs) – darunter beginnt das Sichtbare
    static kopf(start) {
      let n = start;
      for (let i = 0; i < 40 && n; i += 1) {
        const host = n.getRootNode?.()?.host;
        if (!host) break;
        if (host.localName === "hui-root") {
          const r = host.shadowRoot?.querySelector(".header")?.getBoundingClientRect();
          if (r) return r.height > 0 ? Math.max(0, r.bottom) : 0;
          break;
        }
        n = host;
      }
      try {
        const h = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--header-height"));
        return Number.isFinite(h) && h > 0 ? h : 56;
      } catch (_e) {
        return 56;
      }
    }

    // Der Bereich, in dem die Karte rollt (in Home Assistant meist die ganze Seite)
    static rollbar(start) {
      for (let n = start; n;) {
        n = n.assignedSlot || n.parentElement || n.parentNode?.host || null;
        if (!n || n === document.body || n === document.documentElement) break;
        let oy = "";
        try {
          oy = getComputedStyle(n).overflowY;
        } catch (_e) {
          oy = "";
        }
        if (["auto", "scroll", "overlay"].includes(oy) && n.scrollHeight > n.clientHeight + 1) return n;
      }
      return document.scrollingElement || document.documentElement;
    }

    // Rollen; gibt den Bereich zurück und wie weit er sich (sofort) bewegt hat
    static rollen(start, dy, glatt = false) {
      const s = PebsPosition.rollbar(start);
      const vorher = s.scrollTop;
      let ruhig = false;
      try {
        ruhig = matchMedia("(prefers-reduced-motion: reduce)").matches;
      } catch (_e) {
        ruhig = false;
      }
      try {
        s.scrollBy({ top: dy, behavior: glatt && !ruhig ? "smooth" : "instant" });
      } catch (_e) {
        s.scrollTop += dy;
      }
      return { s, bewegt: s.scrollTop - vorher };
    }

    // Merkmal eines Elements, das das Neuzeichnen übersteht (leer: keins)
    static merkmal(el) {
      if (!el || el.nodeType !== 1 || !el.attributes) return "";
      const teile = [];
      for (const a of el.attributes) {
        const stark = (a.name.startsWith("data-") && !a.name.startsWith("data-pebs")) ||
          ["id", "name", "for", "href"].includes(a.name);
        if (stark && a.value.length <= 300) teile.push(`[${a.name}="${window.CSS.escape(a.value)}"]`);
      }
      if (teile.length) return el.localName + teile.join("");
      const klassen = [...(el.classList || [])].filter((k) => !/^(auf|zu|offen|aktiv|an|aus|busy|laeuft|neu|gewaehlt|markiert)$/.test(k));
      return klassen.length ? el.localName + klassen.map((k) => `.${window.CSS.escape(k)}`).join("") : "";
    }

    static global() {
      if (PebsPosition.angemeldet) return;
      PebsPosition.angemeldet = true;
      const nutzer = () => {
        const t = Date.now();
        for (const p of PebsPosition.alle) {
          if (!p.wurzel.host?.isConnected) PebsPosition.alle.delete(p); // kommt beim nächsten Tippen wieder dazu
          p.bewegt = t;
          p.loslassen();
        }
      };
      let startY = null;
      window.addEventListener("wheel", nutzer, { passive: true, capture: true });
      window.addEventListener("touchstart", (ev) => { startY = ev.touches?.[0]?.clientY ?? null; }, { passive: true, capture: true });
      window.addEventListener("touchmove", (ev) => {
        const y = ev.touches?.[0]?.clientY;
        if (startY === null || y === undefined || Math.abs(y - startY) > 10) nutzer(); // kleines Zittern beim Tippen zählt nicht
      }, { passive: true, capture: true });
      window.addEventListener("keydown", (ev) => {
        const t = ev.composedPath?.()[0];
        if (t && (t.isContentEditable || ["input", "textarea", "select"].includes(t.localName))) return;
        if (["PageDown", "PageUp", "ArrowDown", "ArrowUp", "Home", "End", " "].includes(ev.key)) nutzer();
      }, true);
      // Ein Tipp außerhalb einer Karte (auch auf die Bildlaufleiste) beendet ihren Halt
      window.addEventListener("pointerdown", (ev) => {
        const pfad = ev.composedPath?.() || [];
        for (const p of PebsPosition.alle) if (!pfad.includes(p.wurzel)) p.loslassen();
      }, { passive: true, capture: true });
      // Tastatur auf dem Handy, Drehen, anderes Fenster: das Bild ändert sich – der Browser rollt dann selbst
      window.addEventListener("resize", nutzer, { passive: true });
      window.visualViewport?.addEventListener("resize", nutzer, { passive: true });
    }

    constructor(wurzel) {
      this.wurzel = wurzel;
      this.halt = null; // nach dem Tippen: { kette, seit, ende, max, hoehe }
      this.oben = null; // ohne Tippen: was oben im Bild ist
      this.bewegt = 0;
      this.gerollt = 0;
      this.min = null;
      this.box = null;
      this.uhr = null;
      this.bild = 0;
      this.frei = 0; // bis dahin hält der Baustein nichts fest (die Karte rollt selbst, zeigen)
      const merken = (ev) => this.tippen(ev);
      wurzel.addEventListener("pointerdown", merken, true);
      wurzel.addEventListener("click", merken, true);
      wurzel.addEventListener("change", merken, true);
      wurzel.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") merken(ev); }, true);
      PebsPosition.global();
      this.zeichnenAbfangen();
      this.beob = new MutationObserver(() => this.neu());
      this.beob.observe(wurzel, { childList: true, subtree: true });
    }

    // Zeichnet die Karte alles neu (wurzel.innerHTML = …), ist die neue ha-card einen Moment lang leer. Der Browser
    // rollte dann ganz nach oben. Deshalb vorher die Höhe festhalten; neu() gibt sie wieder frei.
    zeichnenAbfangen() {
      const art = typeof ShadowRoot === "undefined" ? null : Object.getOwnPropertyDescriptor(ShadowRoot.prototype, "innerHTML")
        || Object.getOwnPropertyDescriptor(window.Element?.prototype || {}, "innerHTML");
      if (!art?.set || !(this.wurzel instanceof ShadowRoot)) return;
      const p = this;
      Object.defineProperty(this.wurzel, "innerHTML", {
        configurable: true,
        get() { return art.get.call(this); },
        set(html) {
          const host = this.host;
          if (!p.min && host?.isConnected && host.style) {
            const h = host.getBoundingClientRect().height;
            if (h && PebsPosition.rollbar(host).scrollTop >= 1) {
              p.min = { alt: host.style.minHeight };
              host.style.minHeight = `${Math.round(h)}px`;
            }
          }
          art.set.call(this, html);
        },
      });
    }

    // Die neue ha-card, solange sie ihren Inhalt noch nicht zeigt (Lit zeichnet erst im nächsten Schritt)
    unfertig() {
      const k = this.wurzel.querySelector("ha-card");
      return k?.shadowRoot && !k.shadowRoot.querySelector("slot") ? k : null;
    }

    tippen(ev) {
      const jetzt = Date.now();
      if (ev.type !== "pointerdown" && this.halt && jetzt - this.halt.seit < 800) return; // schon gemerkt
      const host = this.wurzel.host;
      if (!host?.isConnected) return;
      const pfad = ev.composedPath?.() || [];
      const ziel = pfad.find((n) => n?.nodeType === 1 && n.getRootNode?.() === this.wurzel);
      const kette = [];
      for (let el = ziel; el && kette.length < 8; el = el.parentElement) {
        const k = this.eintrag(el);
        if (k) kette.push(k);
      }
      // Eindeutige Merkmale (data-…, id) zuerst: Klassen allein treffen nach dem Aufklappen leicht die nächste Zeile
      kette.sort((a, b) => b.sel.includes("[") - a.sel.includes("["));
      const oben = this.obenFinden();
      if (oben) kette.push(oben); // zur Not: was oben im Bild ist
      const weiter = pfad.find((n) => n?.nodeType === 1 && n.hasAttribute?.("data-pebs-weiter"));
      const fest = weiter ? this.darueber(weiter) : null;
      if (fest) kette.splice(0, kette.length, fest);
      if (!kette.length) return;
      PebsPosition.alle.add(this);
      this.anschliessen();
      this.mindestEnde();
      this.halt = { kette, seit: jetzt, ende: jetzt + PebsPosition.FENSTER, max: jetzt + PebsPosition.MAX,
        hoehe: host.getBoundingClientRect().height || 0 };
      this.wecker();
    }

    // Was über einem Knopf „Weitere zeigen“ steht (am Knopf hochsteigen, bis davor etwas mit Merkmal kommt)
    darueber(knopf) {
      for (let n = knopf; n && n.getRootNode?.() === this.wurzel; n = n.parentElement) {
        const oben = n.getBoundingClientRect().top;
        for (let v = n.previousElementSibling; v; v = v.previousElementSibling) {
          const k = v.getBoundingClientRect().bottom <= oben + 1 ? this.eintrag(v) : null;
          if (k) return { ...k, danach: null, davor: null };
        }
      }
      return null;
    }

    eintrag(el) {
      const sel = PebsPosition.merkmal(el);
      if (!sel) return null;
      const r = el.getBoundingClientRect();
      if (!r.height && !r.width) return null;
      return { sel, nr: this.nummer(el, sel), top: r.top, danach: this.nachbar(el, "nextElementSibling"),
        davor: this.nachbar(el, "previousElementSibling") };
    }

    nachbar(el, richtung) {
      let n = el[richtung];
      for (let i = 0; n && i < 6; i += 1, n = n[richtung]) {
        const sel = PebsPosition.merkmal(n);
        const r = n.getBoundingClientRect();
        if (sel && (r.height || r.width)) return { sel, nr: this.nummer(n, sel), top: r.top };
      }
      return null;
    }

    nummer(el, sel) {
      try {
        return Math.max(0, [...this.wurzel.querySelectorAll(sel)].indexOf(el));
      } catch (_e) {
        return 0;
      }
    }

    finden(sel, nr) {
      try {
        return this.wurzel.querySelectorAll(sel)[nr] || null;
      } catch (_e) {
        return null;
      }
    }

    // Nach dem Neuzeichnen (MutationObserver – noch vor dem nächsten Bild)
    neu(versuch = 0) {
      const jetzt = Date.now();
      if (this.halt && jetzt > this.halt.ende) this.loslassen(false);
      const host = this.wurzel.host;
      if (!host?.isConnected) {
        this.mindestEnde();
        return;
      }
      const karte = versuch < 5 ? this.unfertig() : null;
      if (karte) { // erst messen, wenn die ha-card fertig ist – noch vor dem nächsten Bild, notfalls im nächsten
        const weiter = () => this.neu(versuch + 1);
        if (versuch < 4) Promise.resolve(karte.updateComplete).then(weiter, weiter);
        else requestAnimationFrame(weiter);
        return;
      }
      PebsPosition.alle.add(this);
      this.anschliessen(); // ab jetzt merkt sich der Baustein beim Rollen, was oben im Bild ist
      if (jetzt < this.frei) {
        // die Karte rollt gerade selbst (zeigen) – nichts festhalten
      } else if (this.halt) {
        this.halt.ende = Math.min(this.halt.max, Math.max(this.halt.ende, jetzt + PebsPosition.NACHLAUF));
        this.mindestHalten(); // erst die Höhe halten, dann messen – sonst rollt der Browser schon nach oben
        if (this.halten(this.halt.kette, true)) this.mindestEnde();
        this.wecker();
      } else if (this.oben && jetzt - this.bewegt > 400 && jetzt - this.gerollt > 200) {
        this.halten([this.oben], false); // nicht, während die Seite noch rollt (Schwung nach dem Wischen)
      }
      if (!this.halt) this.mindestEnde();
      this.oben = this.obenFinden();
    }

    halten(kette, tipp) {
      for (const k of kette) {
        let el = this.finden(k.sel, k.nr);
        let soll = k.top;
        if (!el && k.danach) el = this.finden(k.danach.sel, k.danach.nr); // das Nächste rückt an die Stelle
        if (!el && k.davor) {
          el = this.finden(k.davor.sel, k.davor.nr);
          soll = k.davor.top;
        }
        if (!el) continue;
        const r = el.getBoundingClientRect();
        if (!r.height && !r.width) continue;
        const dy = r.top - soll;
        if (Math.abs(dy) < 1) return true;
        const { s, bewegt } = PebsPosition.rollen(this.wurzel.host, dy, false);
        if (Math.abs(bewegt) >= 1 && Math.abs(el.getBoundingClientRect().top - r.top) < 0.5) {
          // bleibt beim Rollen stehen (z. B. in einem Fenster über der Seite): zurück, das Nächste versuchen
          try {
            s.scrollBy({ top: -bewegt, behavior: "instant" });
          } catch (_e) {
            s.scrollTop -= bewegt;
          }
          continue;
        }
        return true;
      }
      return !tipp;
    }

    // Was oben im Bild ist (nur wenn die Karte oben aus dem Bild ragt)
    obenFinden() {
      const host = this.wurzel.host;
      if (!host?.isConnected || typeof this.wurzel.elementFromPoint !== "function") return null;
      const kopf = PebsPosition.kopf(host);
      const h = host.getBoundingClientRect();
      if (h.top >= kopf || h.bottom <= kopf + 20) return null;
      const x = Math.min(Math.max(h.left + h.width / 2, 1), (window.innerWidth || 1) - 1);
      let el = this.wurzel.elementFromPoint(x, kopf + 12);
      for (; el && el.getRootNode?.() === this.wurzel; el = el.parentElement) {
        const k = this.eintrag(el);
        if (k) return k;
      }
      return null;
    }

    anschliessen() {
      const s = PebsPosition.rollbar(this.wurzel.host);
      if (s === this.box) return;
      const auf = s === document.scrollingElement || s === document.documentElement ? window : s;
      if (this.box) (this.box === document.scrollingElement || this.box === document.documentElement ? window : this.box)
        .removeEventListener("scroll", this.beimRollen);
      this.beimRollen = this.beimRollen || (() => {
        this.gerollt = Date.now();
        if (this.bild) return;
        this.bild = requestAnimationFrame(() => {
          this.bild = 0;
          if (!this.halt) this.oben = this.obenFinden();
        });
      });
      auf.addEventListener("scroll", this.beimRollen, { passive: true });
      this.box = s;
    }

    mindestHalten() {
      const host = this.wurzel.host;
      if (this.min || !host?.style || !this.halt?.hoehe) return;
      this.min = { alt: host.style.minHeight };
      host.style.minHeight = `${Math.round(this.halt.hoehe)}px`;
    }

    mindestEnde() {
      const host = this.wurzel.host;
      if (!this.min) return;
      if (host?.style) host.style.minHeight = this.min.alt;
      this.min = null;
    }

    wecker() {
      clearTimeout(this.uhr);
      const h = this.halt;
      if (!h) return;
      this.uhr = setTimeout(() => {
        if (this.halt === h && Date.now() >= h.ende) this.loslassen();
        else if (this.halt === h) this.wecker();
      }, Math.max(50, h.ende - Date.now() + 20));
    }

    loslassen(freigeben = true) {
      this.halt = null;
      clearTimeout(this.uhr);
      if (freigeben) this.mindestEnde();
    }
  }
  PebsPosition.gebunden = new WeakMap();
  PebsPosition.alle = new Set();
  PebsPosition.angemeldet = false;
  PebsPosition.FENSTER = 2500; // so lange nach dem Tippen hält der Baustein fest …
  PebsPosition.NACHLAUF = 1500; // … und nach jedem Neuzeichnen noch so lange (die Antwort des Diensts kommt später) …
  PebsPosition.MAX = 10000; // … höchstens aber so lange

  // ------------------------------------------------------------------ Rückmeldung beim Speichern (gleich in allen peBs-Karten)
  // Der gedrückte Knopf blinkt „Wird gespeichert …“, danach steht dort „✓ Gespeichert“ oder „✗ Nicht gespeichert“ mit dem
  // Grund darunter. Der Zustand hängt am Merkmal des Knopfs (Aktion, Formular, Kennung, Beschriftung) und übersteht so
  // das Neuzeichnen der Karte. arbeit() meldet: false = nicht gespeichert, Text = nicht gespeichert mit Grund,
  // Fehler werfen = nicht gespeichert mit Fehlertext, null = abgebrochen bzw. Rückfrage (keine Anzeige),
  // alles andere = gespeichert.
  class PebsSpeichern {
    constructor(wurzel) {
      this.wurzel = wurzel;
      this.stand = null;
      this.geaendert = new Set();
      try {
        const blatt = new CSSStyleSheet();
        blatt.replaceSync(PebsSpeichern.STIL);
        wurzel.adoptedStyleSheets = [...wurzel.adoptedStyleSheets, blatt];
      } catch (e) {
        /* ohne eigenen Stil: nur der Text am Knopf wechselt */
      }
      this.beobachter = typeof MutationObserver === "undefined" ? null : new MutationObserver(() => this.anwenden());
    }

    static merkmal(knopf) {
      const attr = (el) => [...el.attributes]
        .filter((a) => /^(data-|id$|name$|value$|type$)/.test(a.name))
        .map((a) => `${a.name}=${a.value}`).join(",");
      const teile = [`${knopf.tagName}[${attr(knopf)}]`];
      const form = knopf.closest("form");
      if (form) {
        teile.push(`form[${attr(form)}]`);
        form.querySelectorAll('input[type="hidden"]').forEach((i) => teile.push(`${i.name}=${i.value}`));
      }
      for (let el = knopf.parentElement; el; el = el.parentElement) {
        const d = el.dataset || {};
        if (el !== form && (d.id || d.key || d.uid)) {
          teile.push(`${el.tagName}[${d.id || ""},${d.key || ""},${d.uid || ""}]`);
          break;
        }
      }
      teile.push(knopf._pebsSp ? knopf._pebsSp.text : (knopf.textContent || "").trim());
      return teile.join("|");
    }

    // arbeit ausführen und den Stand am Knopf zeigen; texte: {laeuft, ok, fehler} ersetzt die Standardtexte
    async speichern(knopf, arbeit, texte = {}) {
      if (!knopf || !knopf.isConnected) return arbeit();
      const merkmal = PebsSpeichern.merkmal(knopf);
      if (this.stand && this.stand.merkmal === merkmal && this.stand.phase === "laeuft") return undefined; // läuft schon
      this.beenden();
      const s = {
        merkmal, phase: "laeuft", grund: "",
        texte: { laeuft: "Wird gespeichert …", ok: "✓ Gespeichert", fehler: "✗ Nicht gespeichert", ...texte },
      };
      this.stand = s;
      this.anwenden();
      const beginn = Date.now();
      let ergebnis;
      let grund = "";
      try {
        ergebnis = await arbeit();
      } catch (e) {
        ergebnis = false;
        grund = String(e?.message || e || "");
      }
      if (ergebnis === null && !grund) {
        if (this.stand === s) this.beenden();
        return null;
      }
      if (typeof ergebnis === "string") grund = ergebnis;
      const ok = ergebnis !== false && typeof ergebnis !== "string" && !grund;
      const rest = 450 - (Date.now() - beginn); // „Wird gespeichert …“ kurz sichtbar lassen
      if (rest > 0) await new Promise((fertig) => setTimeout(fertig, rest));
      if (this.stand !== s) return ergebnis;
      s.phase = ok ? "ok" : "fehler";
      s.grund = ok ? "" : grund;
      this.anwenden();
      clearTimeout(this.uhr);
      this.uhr = setTimeout(() => {
        if (this.stand === s) this.beenden();
      }, ok ? 2500 : 6000);
      return ergebnis;
    }

    anwenden() {
      const s = this.stand;
      if (!s || !this.wurzel) return;
      this.beobachter?.disconnect();
      try {
        for (const k of this.wurzel.querySelectorAll("button")) {
          const merk = k._pebsSp ? k._pebsSp.merkmal : PebsSpeichern.merkmal(k);
          if (merk === s.merkmal) this.zeigen(k, s);
        }
      } finally {
        this.beobachter?.observe(this.wurzel, { childList: true, subtree: true });
      }
    }

    zeigen(k, s) {
      if (!k._pebsSp) {
        k._pebsSp = { merkmal: s.merkmal, html: k.innerHTML, text: (k.textContent || "").trim(), phase: "" };
        this.geaendert.add(k);
      }
      if (k._pebsSp.phase === s.phase) return;
      k._pebsSp.phase = s.phase;
      k.classList.remove("pebs-sp-laeuft", "pebs-sp-ok", "pebs-sp-fehler");
      k.classList.add(`pebs-sp-${s.phase}`);
      k.textContent = s.texte[s.phase];
      if (s.phase === "laeuft") k.setAttribute("aria-busy", "true");
      else k.removeAttribute("aria-busy");
      // Liegt der Knopf nach dem Neuzeichnen in einem zugeklappten Bereich, steht der Stand an dessen Überschrift
      let zu = null;
      for (let el = k.parentElement; el && el !== this.wurzel; el = el.parentElement) {
        if (el.tagName === "DETAILS" && !el.open) zu = el;
      }
      const ueberschrift = zu && zu.querySelector(":scope > summary");
      k._pebsSpMarke?.remove();
      k._pebsSpMarke = null;
      if (ueberschrift) {
        const m = document.createElement("span");
        m.className = `pebs-sp-marke pebs-sp-${s.phase}`;
        m.textContent = s.texte[s.phase];
        ueberschrift.appendChild(m);
        k._pebsSpMarke = m;
      }
      k._pebsSpGrund?.remove();
      if (s.phase === "fehler" && s.grund) {
        const g = document.createElement("span");
        g.className = "pebs-sp-grund";
        g.setAttribute("role", "alert");
        g.textContent = s.grund;
        if (k.parentElement) k.parentElement.appendChild(g); // unter die Knopfreihe, nicht zwischen die Knöpfe
        else k.insertAdjacentElement("afterend", g);
        k._pebsSpGrund = g;
      }
    }

    beenden() {
      clearTimeout(this.uhr);
      this.stand = null;
      this.beobachter?.disconnect();
      for (const k of this.geaendert) {
        k._pebsSpGrund?.remove();
        k._pebsSpMarke?.remove();
        if (k.isConnected && k._pebsSp) {
          k.innerHTML = k._pebsSp.html;
          k.classList.remove("pebs-sp-laeuft", "pebs-sp-ok", "pebs-sp-fehler");
          k.removeAttribute("aria-busy");
        }
        delete k._pebsSp;
        delete k._pebsSpGrund;
        delete k._pebsSpMarke;
      }
      this.geaendert.clear();
    }
  }
  PebsSpeichern.STIL = `
    .pebs-sp-laeuft { pointer-events:none; cursor:progress; animation:pebs-sp-blinken .9s ease-in-out infinite; }
    .pebs-sp-ok { background:var(--success-color, #43a047) !important; border-color:var(--success-color, #43a047) !important; color:#fff !important; }
    .pebs-sp-fehler { background:var(--error-color, #db4437) !important; border-color:var(--error-color, #db4437) !important; color:#fff !important; }
    .pebs-sp-marke { display:inline-block; margin-left:8px; padding:1px 8px; border-radius:10px; font-size:.78rem; font-weight:600; vertical-align:middle; }
    .pebs-sp-grund { display:block; flex-basis:100%; margin-top:4px; color:var(--error-color, #db4437); font-size:.8rem; line-height:1.3; }
    @keyframes pebs-sp-blinken { 50% { opacity:.35; } }
    @media (prefers-reduced-motion: reduce) { .pebs-sp-laeuft { animation:none; opacity:.6; } }
  `;

  // ------------------------------------------------------------------ Animierter Aktualisieren-Knopf (gleich in allen peBs-Karten)
  // Knöpfe, die Daten neu holen, tragen data-pebs-ak. Gedrückt dreht sich das ⟳, ein Lichtstreifen läuft über den Knopf und
  // dort steht „Wird aktualisiert …“; danach steht kurz „Aktualisiert“ mit ✓ (grün) oder „Nicht aktualisiert“ (rot, Grund
  // darunter). Läuft eine Aktualisierung im Hintergrund (Zeitplan, anderes Gerät), setzt die Karte data-pebs-ak="laeuft" –
  // dann dreht sich der Knopf ebenso (ohne ✓ am Ende). Der Zustand hängt am Merkmal des Knopfs (Aktion,
  // Kennung, Beschriftung) und übersteht das Neuzeichnen der Karte; die Drehung läuft dabei ohne Sprung weiter. Eigene
  // Texte: data-pebs-ak-text="Wird eingelesen …|Eingelesen|Nicht eingelesen" am Knopf oder optionen beim Drücken.
  // Einbinden: PebsAktualisieren.anbinden(shadowRoot) – auch für Fenster mit eigener Wurzel; mehrfaches Anbinden schadet nicht.
  // Drücken: PebsAktualisieren.anbinden(wurzel).aktualisieren(knopf, arbeit, optionen). arbeit() meldet: false = nicht
  // aktualisiert, Text = nicht aktualisiert mit Grund, Fehler werfen = nicht aktualisiert mit Fehlertext, null = abgebrochen
  // (keine Anzeige), alles andere = aktualisiert. optionen: { laeuft, ok, fehler } ersetzt die Texte; warten (ms, Standard
  // 15 s): so lange weiterdrehen, wie die Karte den Knopf danach noch als laufend zeigt.
  class PebsAktualisieren {
    static anbinden(wurzel) {
      if (!wurzel) return null;
      let a = PebsAktualisieren.gebunden.get(wurzel);
      if (!a) {
        a = new PebsAktualisieren(wurzel);
        PebsAktualisieren.gebunden.set(wurzel, a);
      }
      return a;
    }

    constructor(wurzel) {
      this.wurzel = wurzel;
      this.staende = new Map(); // Merkmal → { phase, beginn, texte, grund }
      this.extern = new Map(); // Merkmal → Beginn einer Aktualisierung, die die Karte als laufend zeigt
      this.geaendert = new Set();
      try {
        const blatt = new CSSStyleSheet();
        blatt.replaceSync(PebsAktualisieren.STIL);
        wurzel.adoptedStyleSheets = [...wurzel.adoptedStyleSheets, blatt];
      } catch (e) {
        /* ohne eigenen Stil: nur Symbol und Text wechseln */
      }
      this.beobachter = typeof MutationObserver === "undefined" ? null : new MutationObserver(() => this.anwenden());
      this.anwenden();
    }

    static merkmal(knopf) {
      if (knopf._pebsAk) return knopf._pebsAk.merkmal;
      const attr = (el) => [...el.attributes]
        .filter((a) => /^(data-|id$|name$|value$|type$)/.test(a.name) && !a.name.startsWith("data-pebs-"))
        .map((a) => `${a.name}=${a.value}`).join(",");
      const teile = [`${knopf.tagName}[${attr(knopf)}]`];
      for (let el = knopf.parentElement; el; el = el.parentElement) {
        const d = el.dataset || {};
        if (d.id || d.key || d.uid) {
          teile.push(`${el.tagName}[${d.id || ""},${d.key || ""},${d.uid || ""}]`);
          break;
        }
      }
      teile.push((knopf.textContent || "").trim());
      return teile.join("|");
    }

    static texte(knopf, s) {
      const [laeuft, ok, fehler] = String(knopf.getAttribute("data-pebs-ak-text") || "").split("|");
      const eigen = Object.fromEntries(Object.entries({ laeuft, ok, fehler }).filter(([, t]) => t));
      return { ...PebsAktualisieren.TEXTE, ...eigen, ...(s ? s.texte : {}) };
    }

    // Zeigt die Karte den Knopf (nach dem Neuzeichnen) als laufend?
    laeuftExtern(merkmal) {
      if (typeof this.wurzel.querySelectorAll !== "function") return false;
      return [...this.wurzel.querySelectorAll('[data-pebs-ak="laeuft"]')].some((k) => PebsAktualisieren.merkmal(k) === merkmal);
    }

    // arbeit ausführen und den Stand am Knopf zeigen
    async aktualisieren(knopf, arbeit, optionen = {}) {
      if (!knopf || !knopf.isConnected) return arbeit();
      if (!knopf.hasAttribute("data-pebs-ak")) knopf.setAttribute("data-pebs-ak", "");
      const merkmal = PebsAktualisieren.merkmal(knopf);
      const alt = this.staende.get(merkmal);
      if (alt && alt.phase === "laeuft") return undefined; // läuft schon
      clearTimeout(alt?.uhr);
      const { warten = 15000, ...texte } = optionen || {};
      const s = { merkmal, phase: "laeuft", beginn: this.extern.get(merkmal) ?? Date.now(), grund: "", texte };
      this.staende.set(merkmal, s);
      this.anwenden();
      const start = Date.now();
      let ergebnis;
      let grund = "";
      try {
        ergebnis = await arbeit();
      } catch (e) {
        ergebnis = false;
        grund = String(e?.message || e || "");
      }
      if (ergebnis === null && !grund) {
        if (this.staende.get(merkmal) === s) this.loesen(merkmal);
        return null;
      }
      if (typeof ergebnis === "string") grund = ergebnis;
      const ok = ergebnis !== false && typeof ergebnis !== "string" && !grund;
      const rest = 1000 - (Date.now() - start); // mindestens eine Umdrehung – man sieht, dass der Druck ankam
      if (rest > 0) await new Promise((fertig) => setTimeout(fertig, rest));
      // Zeigt die Karte noch „läuft“ (Arbeit im Hintergrund), weiterdrehen, bis sie fertig meldet
      const bis = Date.now() + warten;
      while (ok && this.staende.get(merkmal) === s && Date.now() < bis && this.laeuftExtern(merkmal)) {
        await new Promise((fertig) => setTimeout(fertig, 250));
      }
      if (this.staende.get(merkmal) !== s) return ergebnis;
      this.extern.delete(merkmal); // das ✓ kommt von hier, nicht noch einmal vom Ende im Hintergrund
      s.phase = ok ? "ok" : "fehler";
      s.grund = ok ? "" : grund;
      this.anwenden();
      s.uhr = setTimeout(() => {
        if (this.staende.get(merkmal) === s) this.loesen(merkmal);
      }, ok ? 2200 : 6000);
      return ergebnis;
    }

    loesen(merkmal) {
      clearTimeout(this.staende.get(merkmal)?.uhr);
      this.staende.delete(merkmal);
      this.anwenden();
    }

    anwenden() {
      if (!this.wurzel || typeof this.wurzel.querySelectorAll !== "function") return;
      this.beobachter?.disconnect();
      try {
        const jetzt = Date.now();
        const knoepfe = [...this.wurzel.querySelectorAll("[data-pebs-ak]")];
        const gesehen = new Map(); // Merkmal → läuft laut Karte
        for (const k of knoepfe) {
          const m = PebsAktualisieren.merkmal(k);
          gesehen.set(m, gesehen.get(m) || k.getAttribute("data-pebs-ak") === "laeuft");
        }
        // Lauf im Hintergrund zu Ende (oder Knopf nicht mehr zu sehen): einfach wieder normal – das ✓ gibt es nur nach dem Drücken
        for (const m of this.extern.keys()) {
          if (!gesehen.get(m)) this.extern.delete(m);
        }
        for (const [m, laeuft] of gesehen) {
          if (laeuft && !this.extern.has(m)) this.extern.set(m, this.staende.get(m)?.beginn ?? jetzt);
        }
        for (const k of this.geaendert) {
          if (!k.isConnected) {
            k._pebsAkGrund?.remove();
            this.geaendert.delete(k);
          }
        }
        for (const k of knoepfe) {
          const m = PebsAktualisieren.merkmal(k);
          const s = this.staende.get(m);
          const phase = s ? s.phase : this.extern.has(m) ? "laeuft" : "";
          this.zeigen(k, phase, s, s?.beginn ?? this.extern.get(m) ?? jetzt);
        }
      } finally {
        this.beobachter?.observe(this.wurzel, { childList: true, subtree: true, attributes: true, attributeFilter: ["data-pebs-ak"] });
      }
    }

    zeigen(k, phase, s, beginn) {
      if (!phase) {
        if (k._pebsAk) this.zuruecksetzen(k);
        return;
      }
      const grund = phase === "fehler" && s ? s.grund : "";
      if (!k._pebsAk) {
        k._pebsAk = {
          merkmal: PebsAktualisieren.merkmal(k), html: k.innerHTML, phase: "", grund: "",
          titel: k.getAttribute("title"), aria: k.getAttribute("aria-label"),
        };
        this.geaendert.add(k);
      }
      if (k._pebsAk.phase === phase && k._pebsAk.grund === grund) return;
      if (phase === "laeuft" && k._pebsAk.phase !== "laeuft") {
        k.style.setProperty("--pebs-ak-phase", `-${(Date.now() - beginn) % 1000}ms`); // Drehung ohne Sprung fortsetzen
      }
      k._pebsAk.phase = phase;
      k._pebsAk.grund = grund;
      const texte = PebsAktualisieren.texte(k, s);
      const vorlage = document.createElement("template");
      vorlage.innerHTML = k._pebsAk.html;
      const inhalt = vorlage.content;
      const symbol = { laeuft: "mdi:refresh", ok: "mdi:check", fehler: "mdi:alert-circle-outline" }[phase];
      let ikon = inhalt.querySelector("ha-icon");
      if (!ikon) {
        ikon = document.createElement("ha-icon");
        const anderes = inhalt.querySelector("ha-svg-icon, svg");
        if (anderes) anderes.replaceWith(ikon);
        else inhalt.prepend(ikon);
      }
      ikon.setAttribute("icon", symbol);
      ikon.classList.add("pebs-ak-ikon");
      // Beschriftung: der erste Text außerhalb des Symbols bekommt den neuen Text (Leerzeichen davor und danach bleiben),
      // weitere Texte werden leer
      let beschriftet = false;
      const gang = document.createTreeWalker(inhalt, NodeFilter.SHOW_TEXT);
      for (let t = gang.nextNode(); t; t = gang.nextNode()) {
        if (ikon.contains(t) || !t.nodeValue.trim()) continue;
        const [, vor, , nach] = t.nodeValue.match(/^(\s*)([\s\S]*?)(\s*)$/);
        t.nodeValue = beschriftet ? "" : vor + texte[phase] + nach;
        beschriftet = true;
      }
      k.replaceChildren(inhalt);
      k.classList.remove("pebs-ak-laeuft", "pebs-ak-ok", "pebs-ak-fehler");
      k.classList.add(`pebs-ak-${phase}`);
      k.classList.toggle("pebs-ak-rund", !beschriftet);
      if (phase === "laeuft") k.setAttribute("aria-busy", "true");
      else k.removeAttribute("aria-busy");
      const titel = grund ? `${texte[phase]}: ${grund}` : texte[phase];
      k.setAttribute("title", titel);
      if (!beschriftet) k.setAttribute("aria-label", titel);
      k._pebsAkGrund?.remove();
      k._pebsAkGrund = null;
      if (grund && beschriftet) {
        const g = document.createElement("span");
        g.className = "pebs-ak-grund";
        g.setAttribute("role", "alert");
        g.textContent = grund;
        if (k.parentElement) k.parentElement.appendChild(g); // unter die Knopfreihe, nicht zwischen die Knöpfe
        else k.insertAdjacentElement("afterend", g);
        k._pebsAkGrund = g;
      }
    }

    zuruecksetzen(k) {
      const a = k._pebsAk;
      k._pebsAkGrund?.remove();
      k.innerHTML = a.html;
      k.classList.remove("pebs-ak-laeuft", "pebs-ak-ok", "pebs-ak-fehler", "pebs-ak-rund");
      k.removeAttribute("aria-busy");
      k.style.removeProperty("--pebs-ak-phase");
      if (a.titel === null) k.removeAttribute("title");
      else k.setAttribute("title", a.titel);
      if (a.aria === null) k.removeAttribute("aria-label");
      else k.setAttribute("aria-label", a.aria);
      delete k._pebsAk;
      delete k._pebsAkGrund;
      this.geaendert.delete(k);
    }
  }
  PebsAktualisieren.gebunden = new WeakMap();
  PebsAktualisieren.TEXTE = { laeuft: "Wird aktualisiert …", ok: "Aktualisiert", fehler: "Nicht aktualisiert" };
  PebsAktualisieren.STIL = `
    [data-pebs-ak] { transition:transform .12s ease, background-color .25s ease, border-color .25s ease, color .25s ease; }
    [data-pebs-ak]:active { transform:scale(.94); }
    [data-pebs-ak] ha-icon { display:inline-flex; transition:transform .45s ease; }
    @media (hover: hover) {
      [data-pebs-ak]:not(.pebs-ak-laeuft, .pebs-ak-ok, .pebs-ak-fehler, :disabled):hover ha-icon { transform:rotate(180deg); }
    }
    .pebs-ak-laeuft, .pebs-ak-ok, .pebs-ak-fehler { position:relative; overflow:hidden; opacity:1 !important; }
    .pebs-ak-laeuft { pointer-events:none; cursor:progress; }
    .pebs-ak-laeuft .pebs-ak-ikon { animation:pebs-ak-drehen 1s linear infinite; animation-delay:var(--pebs-ak-phase, 0ms); }
    .pebs-ak-laeuft:not(.pebs-ak-rund)::after {
      content:""; position:absolute; inset:0; border-radius:inherit; pointer-events:none;
      background:linear-gradient(105deg, transparent 30%, rgba(255,255,255,.5) 50%, transparent 70%) no-repeat;
      background:linear-gradient(105deg, transparent 30%, color-mix(in srgb, currentColor 40%, transparent) 50%, transparent 70%) no-repeat;
      background-size:250% 100%; animation:pebs-ak-streifen 1.4s ease-in-out infinite;
    }
    .pebs-ak-laeuft.pebs-ak-rund { color:var(--primary-color, #03a9f4) !important; animation:pebs-ak-puls 1.2s ease-out infinite; }
    .pebs-ak-ok { background:var(--success-color, #43a047) !important; border-color:var(--success-color, #43a047) !important; color:#fff !important; }
    .pebs-ak-fehler { background:var(--error-color, #db4437) !important; border-color:var(--error-color, #db4437) !important; color:#fff !important;
      animation:pebs-ak-wackeln .45s ease-in-out; }
    .pebs-ak-ok .pebs-ak-ikon { animation:pebs-ak-hupf .5s cubic-bezier(.3, 1.6, .5, 1) both; }
    .pebs-ak-grund { display:block; flex-basis:100%; margin-top:4px; color:var(--error-color, #db4437); font-size:.8rem; line-height:1.3; }
    @keyframes pebs-ak-drehen { to { transform:rotate(360deg); } }
    @keyframes pebs-ak-streifen { from { background-position:130% 0; } to { background-position:-30% 0; } }
    @keyframes pebs-ak-puls {
      from { box-shadow:0 0 0 0 rgba(3, 169, 244, .45); box-shadow:0 0 0 0 color-mix(in srgb, var(--primary-color, #03a9f4) 45%, transparent); }
      to { box-shadow:0 0 0 10px rgba(3, 169, 244, 0); box-shadow:0 0 0 10px color-mix(in srgb, var(--primary-color, #03a9f4) 0%, transparent); }
    }
    @keyframes pebs-ak-hupf { from { transform:scale(.2) rotate(-120deg); opacity:0; } to { transform:none; opacity:1; } }
    @keyframes pebs-ak-wackeln { 20%, 60% { transform:translateX(-3px); } 40%, 80% { transform:translateX(3px); } }
    @media (prefers-reduced-motion: reduce) {
      .pebs-ak-laeuft .pebs-ak-ikon { animation-duration:2.5s; }
      .pebs-ak-laeuft::after, .pebs-ak-laeuft.pebs-ak-rund, .pebs-ak-ok .pebs-ak-ikon, .pebs-ak-fehler { animation:none; }
    }
  `;

  // ------------------------------------------------------------------ Zeile „Zuletzt aktualisiert“ (gleich in allen peBs-Karten)
  // Steht neben jedem Aktualisieren-Knopf: immer mit Datum und Uhrzeit, z. B. „Zuletzt aktualisiert: 27.12.2026, 17:13 Uhr“.
  // zeit: ISO-Text, Millisekunden oder leer (dann „noch nie“). Reiner Text ohne HTML.
  const pebsStand = (zeit) => {
    const d = new Date(typeof zeit === "string" ? zeit.trim().replace(/^(\d{4}-\d{2}-\d{2}) (?=\d)/, "$1T") : zeit || NaN);
    if (Number.isNaN(d.getTime())) return "Zuletzt aktualisiert: noch nie";
    const z = (n) => String(n).padStart(2, "0");
    return `Zuletzt aktualisiert: ${z(d.getDate())}.${z(d.getMonth() + 1)}.${d.getFullYear()}, ${z(d.getHours())}:${z(d.getMinutes())} Uhr`;
  };
  // ------------------------------------------------------------------ Ende „Animierter Aktualisieren-Knopf“

  // ------------------------------------------------------------------ Suchfeld bleibt beim Tippen stehen
  // Mit innerHTML verlor ein Suchfeld nach jedem Buchstaben den Cursor (die Tastatur schloss sich). Deshalb:
  // einsetzen() lässt das Suchfeld, in das gerade getippt wird, samt seinen Vorfahren stehen und ersetzt nur alles daneben
  // (passt der Aufbau nicht, wie bisher alles). setzen() wählt ein neu gezeichnetes Feld wieder aus – notfalls einen
  // Schritt später, denn die neue ha-card zeigt ihren Inhalt erst, wenn Lit gezeichnet hat; vorher wirkt focus() nicht.
  class PebsFeld {
    static einsetzen(w, html, sel) {
      const feld = sel ? w.activeElement : null;
      let vorlage = null;
      let neu = null;
      if (feld?.localName === "input" && feld.type === "search" && feld.matches(sel)) {
        vorlage = document.createElement("template");
        vorlage.innerHTML = html;
        neu = vorlage.content.querySelector(sel);
      }
      const kette = (el, wurzel) => { const k = []; for (let n = el; n && n !== wurzel; n = n.parentNode) k.unshift(n); return k; };
      const alt = neu ? kette(feld, w) : [];
      const ziel = neu ? kette(neu, vorlage.content) : [];
      if (!alt.length || alt.length !== ziel.length || alt.some((n, i) => n.localName !== ziel[i].localName)) {
        w.innerHTML = html;
        return;
      }
      let eltern = w;
      let neueEltern = vorlage.content;
      alt.forEach((bleibt, i) => {
        const ersatz = ziel[i];
        for (const n of [...eltern.childNodes]) if (n !== bleibt) n.remove();
        const kinder = [...neueEltern.childNodes];
        const stelle = kinder.indexOf(ersatz);
        for (const n of kinder.slice(0, stelle)) eltern.insertBefore(n, bleibt);
        for (const n of kinder.slice(stelle + 1)) eltern.appendChild(n);
        // Merkmale übernehmen; das Feld selbst bleibt, wie es ist, und eigene Elemente wie ha-card behalten ihre
        if (bleibt !== feld) {
          if (!bleibt.localName.includes("-")) for (const a of [...bleibt.attributes]) if (!ersatz.hasAttribute(a.name)) bleibt.removeAttribute(a.name);
          for (const a of [...ersatz.attributes]) if (bleibt.getAttribute(a.name) !== a.value) bleibt.setAttribute(a.name, a.value);
        }
        eltern = bleibt;
        neueEltern = ersatz;
      });
    }

    static setzen(w, el, a = null, b = a) {
      if (!el || w.activeElement === el) return;
      const versuch = () => {
        el.focus({ preventScroll: true });
        if (w.activeElement !== el) return false;
        try { if (a !== null && a !== undefined) el.setSelectionRange(a, b); } catch (_e) { /* nicht jedes Feld */ }
        return true;
      };
      if (versuch()) return;
      Promise.resolve(w.querySelector("ha-card")?.updateComplete).then(() => {
        if (el.isConnected && !w.activeElement) versuch();
      });
    }
  }

  // ------------------------------------------------------------------ Auswahllisten von A bis Z (gleich in allen peBs-Karten)
  // Regel des Nutzers (30.12.2026): Auswahllisten sind alphabetisch von A bis Z sortiert – deutsch, Groß/klein egal, Umlaute
  // beim Grundbuchstaben, Zahlen nach ihrem Wert. Sortiert werden alle <datalist> (Vorschläge beim Tippen) und jedes
  // <select> mit dem Attribut data-pebs-az. Oben bleiben Einträge mit leerem Wert („alle“, „automatisch“, „bitte wählen“),
  // unten Einträge zum Neuanlegen (Wert beginnt mit „+“ oder „__“, oder ist „-“). Die Auswahl bleibt erhalten. Kein
  // data-pebs-az bekommen Listen mit eigener Reihenfolge: Zeiträume, Jahre, Sortierung, Zustand, Einheiten, Stufen.
  // Eine <datalist> mit eigener Reihenfolge bekommt data-pebs-az="aus".
  // Einbinden: PebsAz.anbinden(shadowRoot) – auch für Fenster mit eigener Wurzel; mehrfaches Anbinden schadet nicht.
  class PebsAz {
    static vergleich(a, b) {
      return String(a ?? "").localeCompare(String(b ?? ""), "de", { sensitivity: "base", numeric: true });
    }

    static ordnen(wurzel) {
      for (const liste of wurzel.querySelectorAll("select[data-pebs-az], datalist")) {
        if (liste.getAttribute("data-pebs-az") === "aus") continue;
        const wahl = liste.tagName === "SELECT";
        const vorher = wahl ? liste.value : null;
        let bewegt = false;
        for (const eltern of [liste, ...liste.querySelectorAll("optgroup")]) {
          const alt = [...eltern.children].filter((o) => o.tagName === "OPTION");
          if (alt.length < 2) continue;
          const neu = alt.map((o, i) => {
            const wert = o.hasAttribute("value") ? o.getAttribute("value") : o.textContent.trim();
            const rang = !wahl ? 1 : wert === "" ? 0 : /^(\+|__)|^-$/.test(wert) ? 2 : 1;
            return { o, i, rang, text: (wahl ? o.textContent : wert || o.textContent).trim() };
          }).sort((a, b) => a.rang - b.rang || (a.rang === 1 ? PebsAz.vergleich(a.text, b.text) : 0) || a.i - b.i).map((x) => x.o);
          if (neu.every((o, i) => o === alt[i])) continue;
          const platz = alt.map((o) => { const p = document.createComment(""); eltern.replaceChild(p, o); return p; });
          platz.forEach((p, i) => eltern.replaceChild(neu[i], p));
          bewegt = true;
        }
        if (bewegt && wahl && liste.value !== vorher) liste.value = vorher;
      }
    }

    static anbinden(wurzel) {
      if (!wurzel || PebsAz.gebunden.has(wurzel) || typeof MutationObserver === "undefined") return;
      PebsAz.gebunden.add(wurzel);
      const beobachter = new MutationObserver(() => lauf());
      const lauf = () => {
        beobachter.disconnect(); // das eigene Umsortieren nicht wieder beobachten
        try { PebsAz.ordnen(wurzel); } catch (_e) { /* eine Liste, die sich nicht sortieren lässt, bleibt, wie sie ist */ }
        beobachter.observe(wurzel, { childList: true, subtree: true });
      };
      lauf();
    }
  }
  PebsAz.gebunden = new WeakSet();
  // ------------------------------------------------------------------ Ende „Auswahllisten von A bis Z“

  // ------------------------------------------------------------------ ✕ zum Leeren (gleich in allen peBs-Karten)
  // Jedes Eingabe- und Suchfeld (Text, Zahl, Suche, E-Mail, Telefon, Passwort, mehrzeilig) zeigt rechts ein ✕, sobald etwas
  // drinsteht: in Suchfeldern immer, in den anderen Feldern, solange man darin schreibt (am Rechner auch beim Darüberfahren).
  // Ein Tipp aufs ✕ leert das Feld und meldet das der Karte wie getippt: „input“ sofort, „change“ beim Verlassen des Felds –
  // oder sofort, wenn das Feld nicht ausgewählt war. Ein Suchfeld, das nicht ausgewählt war, wird dabei nicht ausgewählt
  // (am Handy geht keine Tastatur auf). Strg+Z direkt danach holt den Text zurück. Am Aufbau der Karte ändert sich nichts:
  // Das ✕ ist ein Hintergrundbild im Feld, ein Tipp in seinen Bereich wird abgefangen. Ohne ✕ bleiben Datum und Uhrzeit,
  // schreibgeschützte Felder und Felder mit data-pebs-x="aus" (z. B. mit eigenem Knopf zum Leeren).
  // Einbinden: PebsLeeren.anbinden(shadowRoot) – auch für Fenster mit eigener Wurzel; mehrfaches Anbinden schadet nicht.
  class PebsLeeren {
    static anbinden(wurzel) {
      if (!wurzel) return null;
      let l = PebsLeeren.gebunden.get(wurzel);
      if (!l) {
        l = new PebsLeeren(wurzel);
        PebsLeeren.gebunden.set(wurzel, l);
      }
      return l;
    }

    constructor(wurzel) {
      this.wurzel = wurzel;
      this.treffer = null;
      this.ueber = null;
      try {
        const blatt = new CSSStyleSheet();
        blatt.replaceSync(PebsLeeren.stil());
        wurzel.adoptedStyleSheets = [...(wurzel.adoptedStyleSheets || []), blatt];
      } catch (e) {
        return; // ältere Browser oder Tests ohne echtes DOM: ohne ✕
      }
      if (typeof wurzel.addEventListener !== "function") return;
      this.markieren(wurzel);
      if (typeof MutationObserver !== "undefined") {
        new MutationObserver((liste) => {
          for (const m of liste) for (const n of m.addedNodes) if (n.nodeType === 1) this.markieren(n);
        }).observe(wurzel, { childList: true, subtree: true });
      }
      const an = (art, f) => wurzel.addEventListener(art, f, true);
      an("pointerdown", (e) => this.runter(e));
      an("mousedown", (e) => {
        // Ohne frisches pointerdown hier prüfen: Am Handy schluckt der Griff zum Vergrößern niedriger Textfelder (unten rechts,
        // für Finger größer) die Berührung, nur mousedown und click kommen an (seit 28.12.2026).
        const t = this.treffer;
        if (!t || t.el !== e.target || Date.now() - t.zeit > 2500) this.runter(e);
        if (this.treffer && this.treffer.el === e.target) e.preventDefault(); // Fokus und Einfügemarke bleiben, wo sie sind
      });
      an("click", (e) => this.klick(e));
      an("pointerover", (e) => {
        if (e.pointerType === "mouse") this.breite(e.target);
      });
      an("pointermove", (e) => this.zeiger(e));
      an("pointerout", (e) => {
        if (e.target === this.ueber) this.zeiger(null);
      });
      an("focusin", (e) => this.breite(e.target));
      an("focusout", (e) => this.verlassen(e.target));
      an("input", (e) => {
        if (e.isTrusted && e.target) delete e.target._pebsLeerAlt; // danach selbst getippt: Strg+Z wie gewohnt
        if (e.target && e.target.localName === "textarea") this.breite(e.target); // Rollbalken kann dazukommen
      });
      an("change", (e) => {
        if (e.target) delete e.target._pebsLeerOffen;
      });
      an("keydown", (e) => this.taste(e));
    }

    static feld(el) {
      if (!el || el.nodeType !== 1) return false;
      if (el.localName === "textarea") return true;
      return el.localName === "input" && PebsLeeren.TYPEN.includes(el.type);
    }

    static suche(el) {
      if (el.type === "search" || el.getAttribute("role") === "searchbox") return true;
      const d = el.dataset ? Object.values(el.dataset) : [];
      const text = [el.name, el.getAttribute("class"), el.getAttribute("aria-label"), el.getAttribute("placeholder"), ...d].join(" ");
      return /such|search|filter/i.test(text);
    }

    // Felder kennzeichnen; ohne Platzhalter bekommen sie einen leeren, damit :placeholder-shown „leer“ anzeigt
    markieren(knoten) {
      const liste = PebsLeeren.feld(knoten) ? [knoten] : knoten.querySelectorAll ? knoten.querySelectorAll("input, textarea") : [];
      for (const el of liste) {
        if (!PebsLeeren.feld(el) || el.hasAttribute("data-pebs-x")) continue;
        const suche = PebsLeeren.suche(el);
        el.setAttribute("data-pebs-x", suche ? "suche" : "");
        if (!(el.getAttribute("placeholder") || "").trim()) el.setAttribute("placeholder", " ");
        if (suche && el.isConnected) this.breite(el);
      }
    }

    aktiv(el) {
      const a = el && el.getAttribute("data-pebs-x");
      return a !== null && a !== undefined && a !== "aus";
    }

    // Schmale Felder bekommen ein kleineres ✕; in mehrzeiligen Feldern rückt es links neben den Rollbalken
    breite(el) {
      if (!PebsLeeren.feld(el) || !this.aktiv(el)) return;
      if (el.localName === "textarea") {
        const st = getComputedStyle(el);
        const rb = el.offsetWidth - el.clientWidth - (parseFloat(st.borderLeftWidth) || 0) - (parseFloat(st.borderRightWidth) || 0);
        const neu = rb > 0 ? `${rb}px` : "";
        if (el.style.getPropertyValue("--pebs-x-rb") !== neu) {
          if (neu) el.style.setProperty("--pebs-x-rb", neu);
          else el.style.removeProperty("--pebs-x-rb");
        }
        return;
      }
      const w = el.offsetWidth;
      if (w) el.toggleAttribute("data-pebs-x-eng", w < 110);
    }

    leer(el) {
      try {
        return el.matches(":placeholder-shown");
      } catch (e) {
        return !el.value;
      }
    }

    // Ist das ✕ gerade zu sehen?
    sichtbar(el, e) {
      if (!this.aktiv(el) || el.readOnly || el.disabled || this.leer(el)) return false;
      if (el.getAttribute("data-pebs-x") === "suche" || this.wurzel.activeElement === el) return true;
      if (!e || e.pointerType !== "mouse") return false;
      try {
        return matchMedia("(any-hover: hover)").matches;
      } catch (x) {
        return true;
      }
    }

    // Liegt der Zeiger auf dem ✕? Rechts im Feld, bei mehrzeiligen Feldern oben rechts
    imX(el, e) {
      const r = el.getBoundingClientRect();
      if (!r.width) return false;
      const st = getComputedStyle(el);
      const rechts = el.localName === "textarea" // mehrzeilig: links vom Rollbalken
        ? r.left + (parseFloat(st.borderLeftWidth) || 0) + el.clientWidth
        : r.right - (parseFloat(st.borderRightWidth) || 0);
      const breite = el.hasAttribute("data-pebs-x-eng") ? 26 : 34;
      if (e.clientX < rechts - breite || e.clientX > rechts + 1) return false;
      if (el.localName === "textarea") return e.clientY <= r.top + (parseFloat(st.borderTopWidth) || 0) + 34;
      return true;
    }

    runter(e) {
      this.treffer = null;
      const el = e.target;
      if (e.button || !PebsLeeren.feld(el) || !this.sichtbar(el, e) || !this.imX(el, e)) return;
      this.treffer = { el, fokus: this.wurzel.activeElement === el, zeit: Date.now() };
    }

    klick(e) {
      const t = this.treffer;
      this.treffer = null;
      if (!t || t.el !== e.target || e.button || Date.now() - t.zeit > 2500 || !this.imX(t.el, e)) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      this.leeren(t.el, t.fokus);
    }

    leeren(el, fokus) {
      el._pebsLeerAlt = el.value;
      el.value = "";
      this.melden(el, fokus);
      if (fokus && !el.isConnected) this.wiederfinden(el); // die Karte hat das Feld neu gezeichnet: dort weiterschreiben
    }

    // input sofort; change beim Verlassen des Felds wie beim Tippen – oder sofort, wenn es nicht ausgewählt ist
    melden(el, fokus) {
      let ereignis;
      try {
        ereignis = new InputEvent("input", { bubbles: true, composed: true, inputType: "deleteContentBackward" });
      } catch (x) {
        ereignis = new Event("input", { bubbles: true, composed: true });
      }
      el.dispatchEvent(ereignis);
      if (fokus && el.isConnected && this.wurzel.activeElement === el) el._pebsLeerOffen = true;
      else el.dispatchEvent(new Event("change", { bubbles: true }));
    }

    verlassen(el) {
      if (!el || !el._pebsLeerOffen) return;
      delete el._pebsLeerOffen;
      el.dispatchEvent(new Event("change", { bubbles: true }));
    }

    wiederfinden(alt) {
      const merkmal = (el) => [el.localName, el.type, el.name, el.getAttribute("class"),
        ...[...el.attributes].filter((a) => a.name.startsWith("data-") && !a.name.startsWith("data-pebs-x")).map((a) => `${a.name}=${a.value}`)].join("|");
      const m = merkmal(alt);
      const gleich = [...this.wurzel.querySelectorAll("input, textarea")].filter((el) => merkmal(el) === m);
      if (gleich.length === 1) {
        try {
          gleich[0].focus({ preventScroll: true });
        } catch (x) {
          /* nichts */
        }
      }
    }

    // Strg+Z gleich nach dem Leeren holt den Text zurück
    taste(e) {
      const el = e.target;
      if (!el || el._pebsLeerAlt === undefined || el.value !== "") return;
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || String(e.key).toLowerCase() !== "z") return;
      e.preventDefault();
      const alt = el._pebsLeerAlt;
      delete el._pebsLeerAlt;
      el.value = alt;
      const offen = el._pebsLeerOffen;
      delete el._pebsLeerOffen;
      el.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
      if (!offen) el.dispatchEvent(new Event("change", { bubbles: true })); // war das Leeren schon gemeldet, auch das Zurückholen
    }

    // Maus über dem ✕: Hand als Zeiger, ✕ dunkler
    zeiger(e) {
      const el = e && e.pointerType === "mouse" && PebsLeeren.feld(e.target) && this.sichtbar(e.target, e) && this.imX(e.target, e)
        ? e.target : null;
      if (el === this.ueber) return;
      if (this.ueber) this.ueber.removeAttribute("data-pebs-x-ueber");
      this.ueber = el;
      if (el) el.setAttribute("data-pebs-x-ueber", "");
    }

    static stil() {
      const bild = (deckung) => `url("data:image/svg+xml,${encodeURIComponent(
        `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><circle cx='12' cy='12' r='10' fill='#7a7a7a' fill-opacity='${deckung}'/>`
        + "<path d='M8.2 8.2l7.6 7.6M15.8 8.2l-7.6 7.6' stroke='#fff' stroke-width='2.2' stroke-linecap='round'/></svg>")}")`;
      const v = '[data-pebs-x]:not([data-pebs-x="aus"]):not(:placeholder-shown):read-write';
      const zu = (z) => [`${v}:is(:focus, [data-pebs-x="suche"])${z}`];
      const ueber = (z) => [`${v}:hover${z}`];
      const regel = (sel, inhalt) => `${sel.join(", ")} { ${inhalt} }`;
      const an = `padding-right:30px !important; background-image:${bild(0.6)} !important; background-repeat:no-repeat !important;
        background-size:18px 18px !important; background-position:right 7px center !important; background-origin:padding-box !important;`;
      const eng = "padding-right:24px !important; background-size:15px 15px !important; background-position:right 5px center !important;";
      const oben = "background-position:right calc(7px + var(--pebs-x-rb, 0px)) top 7px !important;";
      const ohneDreher = "-webkit-appearance:none; appearance:none; margin:0;";
      return `
        ${regel(zu(""), an)}
        ${regel(zu("[data-pebs-x-eng]"), eng)}
        ${regel(zu("").map((s) => `textarea${s}`), oben)}
        ${regel(zu("[data-pebs-x-eng]").map((s) => `input[type="number"]${s}::-webkit-inner-spin-button`), ohneDreher)}
        @media (any-hover: hover) {
          ${regel(ueber(""), an)}
          ${regel(ueber("[data-pebs-x-eng]"), eng)}
          ${regel(ueber("").map((s) => `textarea${s}`), oben)}
          ${regel(ueber("[data-pebs-x-eng]").map((s) => `input[type="number"]${s}::-webkit-inner-spin-button`), ohneDreher)}
          ${v}[data-pebs-x-ueber] { cursor:pointer !important; background-image:${bild(0.9)} !important; }
        }
        textarea[data-pebs-x]:not([data-pebs-x="aus"]):read-write { padding-right:30px !important; }
        input[type="search"][data-pebs-x]:not([data-pebs-x="aus"])::-webkit-search-cancel-button { -webkit-appearance:none; appearance:none; display:none; }
      `;
    }
  }
  PebsLeeren.TYPEN = ["text", "search", "number", "email", "url", "tel", "password"];
  PebsLeeren.gebunden = new WeakMap();
  // ------------------------------------------------------------------ Ende „✕ zum Leeren“

  // ------------------------------------------------------------------ Markieren und kopieren (gleich in allen peBs-Karten)
  // Home Assistant sperrt im Dashboard das Markieren (hui-root: user-select:none). Der Baustein macht Texte und Zahlen der
  // Karte wieder markierbar (am Handy lange drücken, am Rechner ziehen oder doppelklicken); Knöpfe, Reiter und Schalter
  // bleiben ausgenommen. Solange etwas markiert oder ein Zettel offen ist, hält halten() das Neuzeichnen an und holt es
  // danach nach. Der Klick am Ende einer Markierung löst nichts aus. In Diagrammen öffnet ein Tipp auf einen Teil mit
  // data-tip (HTML) oder SVG-<title> einen Zettel mit den Werten: Er bleibt stehen, bis woanders getippt wird, lässt sich
  // markieren und kopiert mit „Kopieren“ alles. zeigen(html|{text}, ereignis, element[, behaelter]) öffnet ihn auch für eigene Tooltips.
  // Optionen: nurIn = nur diese Teile markierbar, tips = eigene Tooltips der Karte (bei offenem Zettel ausgeblendet),
  // aktionen = weitere Teile, die selbst etwas tun (dort kein Zettel), titel = auch der Hinweistext (title) von HTML-Teilen.
  class PebsMarkieren {
    constructor(wurzel, optionen = {}) {
      this.wurzel = wurzel;
      this.opt = optionen;
      this.wartet = new Map(); // aufgeschobenes Neuzeichnen, je Aufruf nur das letzte
      this.zettelEl = null;
      this.tippsBlatt = null;
      try {
        const blatt = new CSSStyleSheet();
        blatt.replaceSync(PebsMarkieren.stil(optionen));
        const neu = [blatt];
        if (optionen.tips) {
          this.tippsBlatt = new CSSStyleSheet();
          this.tippsBlatt.replaceSync(`${optionen.tips} { visibility:hidden !important; }`);
          this.tippsBlatt.disabled = true;
          neu.push(this.tippsBlatt);
        }
        wurzel.adoptedStyleSheets = [...(wurzel.adoptedStyleSheets || []), ...neu];
      } catch (e) {
        /* ältere Browser: ohne eigenen Stil */
      }
      if (!wurzel || typeof wurzel.addEventListener !== "function") return; // ohne echtes DOM (Tests)
      wurzel.addEventListener("pointerdown", (e) => this._runter(e), true);
      wurzel.addEventListener("click", (e) => this._klickVorher(e), true);
      wurzel.addEventListener("click", (e) => this._klickNachher(e));
      PebsMarkieren.global();
    }

    static stil(o) {
      return `${o.nurIn || ":host"} { -webkit-user-select:text; user-select:text; -webkit-touch-callout:default; }
      ${PebsMarkieren.NICHT_MARKIERBAR} { -webkit-user-select:none; user-select:none; }
      input, textarea, [contenteditable]:not([contenteditable="false"]) { -webkit-user-select:text; user-select:text; }
      .pebs-mk-zettel { position:absolute; z-index:30; box-sizing:border-box; min-width:130px; max-width:min(300px, calc(100% - 8px));
        padding:8px 10px 6px; border-radius:10px; border:1px solid var(--divider-color, #ddd); text-align:left; white-space:normal;
        background:var(--card-background-color, var(--ha-card-background, #fff)); color:var(--primary-text-color, #212121);
        box-shadow:0 4px 14px rgba(0,0,0,.22); font-size:.82rem; line-height:1.4; font-weight:normal; letter-spacing:normal;
        -webkit-user-select:text; user-select:text; pointer-events:auto; cursor:auto; }
      .pebs-mk-inhalt { overflow-wrap:anywhere; }
      .pebs-mk-inhalt.pebs-mk-text { white-space:pre-line; }
      .pebs-mk-leiste { display:flex; justify-content:flex-end; gap:6px; margin-top:6px; }
      .pebs-mk-zettel button { all:unset; display:inline-flex; align-items:center; box-sizing:border-box; padding:3px 10px; min-height:26px;
        border-radius:13px; border:1px solid var(--divider-color, #ddd); font:inherit; font-size:.78rem; line-height:1.2;
        color:var(--primary-color, #03a9f4); background:transparent; cursor:pointer; -webkit-user-select:none; user-select:none; }
      .pebs-mk-zettel button:focus-visible { outline:2px solid var(--primary-color, #03a9f4); outline-offset:1px; }
      .pebs-mk-zettel button.pebs-mk-zu { color:var(--secondary-text-color, #727272); }`;
    }

    // Markierter Text in dieser Karte?
    markiert() {
      let s = null;
      try {
        s = this.wurzel.getSelection ? this.wurzel.getSelection() : document.getSelection();
      } catch (e) {
        s = null;
      }
      if (!s || s.isCollapsed || !s.rangeCount || !String(s).trim()) return false;
      const drin = (n) => !!n && (n === this.wurzel.host || this.wurzel.contains(n));
      if (drin(s.anchorNode) || drin(s.focusNode)) return true;
      try {
        const r = s.getComposedRanges ? s.getComposedRanges({ shadowRoots: [this.wurzel] })[0] : null;
        return !!r && (drin(r.startContainer) || drin(r.endContainer));
      } catch (e) {
        return false;
      }
    }

    belegt() {
      if (this.zettelEl && !this.zettelEl.isConnected) this.zettelZu(false);
      return !!this.zettelEl || this.markiert();
    }

    // Am Anfang des Neuzeichnens: if (this._mk.halten(() => this._render())) return; – später kommt jeder Aufruf einmal dran
    halten(weiter) {
      if (!this.belegt()) return false;
      const k = String(weiter);
      this.wartet.delete(k);
      this.wartet.set(k, weiter);
      PebsMarkieren.wartende.add(this);
      return true;
    }

    nachholen() {
      if (PebsMarkieren.unten || this.belegt()) return;
      PebsMarkieren.wartende.delete(this);
      const alle = [...this.wartet.values()];
      this.wartet.clear();
      alle.forEach((f) => {
        try {
          f();
        } catch (e) {
          console.error(e);
        }
      });
    }

    // Knopf antippen beendet die Markierung, damit er wirkt; in Text tippen erledigt der Browser selbst
    _runter(e) {
      if (e.button || !this.markiert()) return;
      let weg = !!this.opt.nurIn;
      for (const el of e.composedPath()) {
        if (el === this.wurzel) break;
        if (!el || el.nodeType !== 1) continue;
        if (el.matches(PebsMarkieren.STEUERUNG)) {
          weg = true;
          break;
        }
        const st = getComputedStyle(el);
        const us = st.userSelect || st.webkitUserSelect;
        if (us && us !== "auto") {
          weg = us === "none";
          break;
        }
      }
      if (weg) {
        try {
          document.getSelection().removeAllRanges();
        } catch (e2) {
          /* nichts */
        }
      }
    }

    // Ende einer Markierung (ziehen, doppelt oder dreifach klicken): nicht auf- und zuklappen oder auswählen
    _klickVorher(e) {
      if (e.button || !this.markiert()) return;
      let zusammenfassung = false;
      for (const el of e.composedPath()) {
        if (el === this.wurzel) break;
        if (!el || el.nodeType !== 1) continue;
        if (el.matches(PebsMarkieren.STEUERUNG)) return;
        if (el.localName === "summary") zusammenfassung = true;
      }
      e.stopImmediatePropagation();
      e.stopPropagation();
      if (zusammenfassung) e.preventDefault();
    }

    _klickNachher(e) {
      if (e.button || this.markiert()) return;
      let quelle = null;
      for (const el of e.composedPath()) {
        if (el === this.wurzel) break;
        if (!el || el.nodeType !== 1) continue;
        if (el.classList.contains("pebs-mk-zettel") || el.matches(PebsMarkieren.AKTION)) return;
        if (this.opt.aktionen && el.matches(this.opt.aktionen)) return;
        if (!quelle) quelle = PebsMarkieren.quelle(el, this.opt.titel);
      }
      if (!quelle) return;
      // erst nach den Klick-Handlern der Karte: zeichnet sie dabei neu, war es eine Aktion – dann kein Zettel
      const pfad = e.composedPath();
      const ort = { clientX: e.clientX, clientY: e.clientY, composedPath: () => pfad };
      setTimeout(() => {
        if (quelle.el.isConnected && !this.markiert()) {
          this.zeigen(quelle.html != null ? quelle.html : { text: quelle.text }, ort, quelle.el);
        }
      }, 0);
    }

    static quelle(el, mitTitel) {
      const tip = el.getAttribute("data-tip");
      if (tip && tip.trim()) return { el, html: tip };
      if (typeof SVGElement !== "undefined" && el instanceof SVGElement) {
        const t = [...el.children].find((k) => k.localName === "title");
        const text = t ? t.textContent.trim() : "";
        if (text) return { el, text };
      }
      const titel = mitTitel ? (el.getAttribute("title") || "").trim() : "";
      return titel ? { el, text: titel } : null;
    }

    // Zettel mit den Werten (html: Text mit HTML der Karte, sonst { text }); behaelter: wohin (auch die Wurzel selbst)
    zeigen(inhaltWert, ereignis, el, behaelter) {
      this.zettelZu(false);
      const pfad = ereignis && ereignis.composedPath ? ereignis.composedPath() : [];
      // Kind ohne eigenes Schatten-DOM (dort würde der Zettel nicht gezeigt), sonst die Wurzel selbst
      const ohne = (x) => x && x.nodeType === 1 && !x.shadowRoot && !/^(style|link|script|template)$/.test(x.localName);
      behaelter = behaelter
        || pfad.find((x) => x && x.localName === "ha-card" && this.wurzel.contains(x))
        || (el && el.closest && el.closest("ha-card"))
        || this.wurzel.querySelector("ha-card")
        || [...this.wurzel.children].find(ohne)
        || this.wurzel;
      const mass = behaelter.host || behaelter; // an der Wurzel selbst: an der Karte messen
      const z = document.createElement("div");
      z.className = "pebs-mk-zettel";
      z.setAttribute("role", "dialog");
      z.setAttribute("aria-label", "Werte");
      z.innerHTML = '<div class="pebs-mk-inhalt"></div><div class="pebs-mk-leiste">'
        + '<button type="button" class="pebs-mk-kopieren">Kopieren</button>'
        + '<button type="button" class="pebs-mk-zu" title="Schließen" aria-label="Schließen">✕</button></div>';
      const inhalt = z.firstElementChild;
      if (typeof inhaltWert === "string") inhalt.innerHTML = inhaltWert;
      else {
        inhalt.textContent = (inhaltWert && inhaltWert.text) || "";
        inhalt.classList.add("pebs-mk-text");
      }
      z.querySelector(".pebs-mk-kopieren").addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const k = ev.currentTarget;
        const ok = await PebsMarkieren.kopieren(inhalt.innerText.trim());
        k.textContent = ok ? "✓ Kopiert" : "✗ Nicht kopiert";
        clearTimeout(k._uhr);
        k._uhr = setTimeout(() => { k.textContent = "Kopieren"; }, 1800);
      });
      z.querySelector(".pebs-mk-zu").addEventListener("click", (ev) => {
        ev.stopPropagation();
        this.zettelZu();
      });
      if (getComputedStyle(mass).position === "static") mass.style.position = "relative";
      behaelter.appendChild(z);
      this.zettelEl = z;
      PebsMarkieren.offen.add(this);
      if (this.tippsBlatt) this.tippsBlatt.disabled = false;
      this._legen(z, mass, ereignis, el);
    }

    _legen(z, b, e, el) {
      const er = el && el.getBoundingClientRect ? el.getBoundingClientRect() : b.getBoundingClientRect();
      const x = e && e.clientX ? e.clientX : er.left + er.width / 2;
      const y = e && e.clientY ? e.clientY : er.top + er.height / 2;
      const br = b.getBoundingClientRect();
      const ox = br.left + b.clientLeft;
      const oy = br.top + b.clientTop;
      const zb = z.offsetWidth;
      const zh = z.offsetHeight;
      const bb = b.clientWidth;
      const bh = b.clientHeight;
      const links = Math.max(4, Math.min(x - ox - zb / 2, bb - zb - 4));
      let oben = y - oy + 16;
      if (oben + zh > bh - 4 && y - oy - zh - 16 >= 4) oben = y - oy - zh - 16;
      const st = getComputedStyle(b);
      const schneidet = st.overflowX !== "visible" || st.overflowY !== "visible";
      if (schneidet && (oben + zh > bh - 2 || oben < 2 || zb > bb - 8)) {
        // Karte zu klein und schneidet ab: über allem am Bildschirm festmachen
        z.style.position = "fixed";
        const fl = Math.max(4, Math.min(x - zb / 2, window.innerWidth - zb - 4));
        const fo = y + 16 + zh > window.innerHeight - 4 ? Math.max(4, y - zh - 16) : y + 16;
        z.style.left = `${fl}px`;
        z.style.top = `${fo}px`;
        const ist = z.getBoundingClientRect(); // ein Vorfahr mit transform verschiebt „fixed“ – ausgleichen
        z.style.left = `${2 * fl - ist.left}px`;
        z.style.top = `${2 * fo - ist.top}px`;
        return;
      }
      z.style.left = `${links}px`;
      z.style.top = `${oben}px`;
    }

    zettelZu(nachholen = true) {
      if (this.zettelEl) this.zettelEl.remove();
      this.zettelEl = null;
      PebsMarkieren.offen.delete(this);
      if (this.tippsBlatt) this.tippsBlatt.disabled = true;
      if (nachholen) PebsMarkieren.spaeter();
    }

    static async kopieren(text) {
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(text);
          return true;
        }
      } catch (e) {
        /* weiter mit dem alten Weg */
      }
      const feld = document.createElement("textarea");
      feld.value = text;
      feld.setAttribute("readonly", "");
      feld.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;";
      document.body.appendChild(feld);
      feld.select();
      let ok = false;
      try {
        ok = document.execCommand("copy");
      } catch (e) {
        ok = false;
      }
      feld.remove();
      return ok;
    }

    static spaeter(ms = 150) {
      clearTimeout(PebsMarkieren.uhr);
      PebsMarkieren.uhr = setTimeout(() => [...PebsMarkieren.wartende].forEach((m) => m.nachholen()), ms);
    }

    static global() {
      if (PebsMarkieren.bereit || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
      PebsMarkieren.bereit = true;
      document.addEventListener("selectionchange", () => PebsMarkieren.spaeter());
      window.addEventListener("pointerdown", (e) => {
        PebsMarkieren.unten = true;
        const pfad = e.composedPath();
        [...PebsMarkieren.offen].forEach((m) => {
          if (!pfad.includes(m.zettelEl)) m.zettelZu();
        });
        // Tipp außerhalb einer wartenden Karte beendet deren Markierung – wo nichts markierbar ist, hebt der Browser
        // sie sonst nicht auf und die Karte bliebe angehalten
        if (!e.button) {
          [...PebsMarkieren.wartende].forEach((m) => {
            if (!pfad.includes(m.wurzel.host) && m.markiert()) {
              try {
                document.getSelection().removeAllRanges();
              } catch (e2) {
                /* nichts */
              }
            }
          });
        }
      }, true);
      const hoch = () => {
        PebsMarkieren.unten = false;
        PebsMarkieren.spaeter(300);
      };
      window.addEventListener("pointerup", hoch, true);
      window.addEventListener("pointercancel", hoch, true);
      window.addEventListener("keydown", (e) => {
        if (e.key === "Escape") [...PebsMarkieren.offen].forEach((m) => m.zettelZu());
      }, true);
    }
  }
  PebsMarkieren.wartende = new Set();
  PebsMarkieren.offen = new Set();
  PebsMarkieren.unten = false;
  PebsMarkieren.LEER = { halten: () => false, zeigen() {}, zettelZu() {}, markiert: () => false };
  PebsMarkieren.STEUERUNG = "button, a[href], input, select, textarea, label, option, [role=tab], [role=link], [role=menuitem], "
    + "[role=option], [role=checkbox], [role=switch], [role=slider], [contenteditable]:not([contenteditable=false]), ha-icon-button, "
    + "ha-button, mwc-button, ha-switch, ha-checkbox, ha-radio, ha-select, ha-textfield, ha-slider, ha-formfield";
  PebsMarkieren.AKTION = `${PebsMarkieren.STEUERUNG}, summary, [role=button], [data-aktion], [data-action], [data-a], [data-tab], [data-pick], [onclick]`;
  PebsMarkieren.NICHT_MARKIERBAR = "button, label, select, option, [role=tab], [role=switch], [role=checkbox], [draggable=true], "
    + "ha-icon, ha-svg-icon, ha-state-icon, ha-icon-button, ha-button, mwc-button, ha-switch, ha-checkbox, ha-radio, ha-slider, ha-select";
  // ------------------------------------------------------------------ Ende „Markieren und kopieren“

  // ------------------------------------------------------------------ Weitergeben (gleich in allen peBs-Karten)
  // Unter jeder Einschätzung und jedem Eintrag – Befunden, Hinweisen, Empfehlungen, Fristen, Buchungen, Antworten von
  // Claude … – stehen vier Knöpfe: „Kopieren“ legt Titel und Text in die Zwischenablage (auch ohne HTTPS). „Teilen“ schickt
  // sie an eine App: in der Android-App von Home Assistant über die Android-Auswahl „Teilen mit …“ (ein intent:-Link, den
  // die App an Android weiterreicht), im Browser mit HTTPS über die Teilen-Funktion des Systems, sonst wird kopiert.
  // „Als Aufgabe“ öffnet das Formular „Neue Aufgabe“ von peBs Familienaufgaben vorausgefüllt über der Seite (ohne
  // Familienaufgaben fehlt der Knopf). „Claude fragen“ schickt eine Frage samt Text des Eintrags an den peBs Assistenten
  // (Dienst frage); dieselbe Claude-Aufgabe, die dort die Dokumente auswertet, beantwortet sie. Frage, Stand und Antwort
  // stehen danach unter dem Eintrag (Websocket pebs_assistent/fragen) – die Antwort wieder mit Kopieren, Teilen, Als
  // Aufgabe. Unter der letzten Antwort steht „Antworten“: Das Feld öffnet sich genau dort, die Antwort geht mit
  // antwort_auf als weitere Frage zum selben Eintrag (Assistent ab 1.68.0). Mit erledigen = { domain, ziel, was } – nur
  // bei Einträgen, die sich abhaken lassen, z. B. offenen Hinweisen – darf Claude den Eintrag abhaken, wenn die Frage
  // sagt, dass er erledigt ist: Der Assistent ruft dann <domain>.eintrag_erledigt auf (ziel, auftrag, grund, antwort →
  // ok, text, ziele); das Ergebnis steht unter der Antwort, mit „Rückgängig“ (Dienst auftrag, aktion erledigt_zurueck).
  // Angelegte Aufgaben merkt sich peBs Familienaufgaben (ab 1.13.0, Feld „verweis“ = Schlüssel des Eintrags,
  // Dienst verweise): Unter dem Eintrag steht dann auf jedem Gerät „Als Aufgabe angelegt: …“ mit Link, erledigte mit
  // „erledigt“, gelöschte nicht mehr (bei älteren Fassungen nur auf dem Gerät, das sie angelegt hat).
  // Karte: PebsWeitergeben.knoepfe(this, { id, titel, text, quelle, tags, aufgabe, notiz, kopieren, betreff, frist,
  // geplant, fragen, dom }[, { klasse, kompakt }]) gibt die Leiste als HTML zurück – id = fester Schlüssel des Eintrags
  // (sonst der Titel), quelle = Name der Integration, aufgabe = Titel der Aufgabe (sonst titel), notiz = Notiz der Aufgabe
  // (sonst Titel, Text und Herkunft), kopieren = nur dieser Text beim Kopieren, frist bzw. geplant = Frist bzw. Termin der
  // Aufgabe (JJJJ-MM-TT; vergangene Daten bleiben leer), fragen: false = ohne „Claude fragen“ (z. B. wo die Karte eigene
  // Rückfragen hat), dom: true bzw. ein CSS-Selektor = den Text erst beim Tippen aus dem umgebenden Bereich lesen (was
  // dort zu sehen ist, ohne Knöpfe und Eingabefelder) – für Abschnitte, deren Text sich schwer zusammensetzen lässt.
  // Klicks und Eingaben fängt der Baustein selbst an this.shadowRoot ab, in der Erfassungsphase – so klappt ein
  // umgebender Klick-Bereich nichts auf oder zu. PebsWeitergeben.text(...teile) setzt Zeilen ohne leere Teile zusammen.
  class PebsWeitergeben {
    static knoepfe(karte, e, opt = {}) {
      if (!karte || !e || !(e.titel || e.text)) return "";
      const k = PebsWeitergeben.schluessel(e);
      PebsWeitergeben.ablegen(karte, k, e);
      PebsWeitergeben.binden(karte);
      if (!PebsWeitergeben.karten) PebsWeitergeben.karten = new Set();
      PebsWeitergeben.karten.add(karte);
      PebsWeitergeben.verweiseLaden(karte);
      const esc = PebsWeitergeben.esc;
      const knopf = (art, icon, text, hinweis) => `<button type="button" class="pebs-wg-knopf" data-pebs-wg="${art}" data-pebs-wg-k="${k}" title="${esc(hinweis)}"><ha-icon icon="${icon}"></ha-icon><span>${text}</span></button>`;
      const fragen = PebsWeitergeben.fragenDa(karte, e);
      if (fragen) PebsWeitergeben.fragenLaden(karte, e.quelle);
      const klassen = ["pebs-wg", opt.klasse || "", opt.kompakt ? "pebs-wg-kompakt" : ""].filter(Boolean).join(" ");
      return `<div class="${esc(klassen)}" data-pebs-wg-leiste="${k}">`
        + knopf("kopieren", "mdi:content-copy", "Kopieren", "Text in die Zwischenablage kopieren")
        + knopf("teilen", "mdi:share-variant", "Teilen", "An eine App senden, z. B. WhatsApp oder E-Mail")
        + (PebsWeitergeben.aufgabenDa(karte) ? knopf("aufgabe", "mdi:clipboard-plus-outline", "Als Aufgabe", "Als Aufgabe in peBs Familienaufgaben anlegen – das Formular öffnet sich vorausgefüllt") : "")
        + (fragen ? knopf("fragen", "mdi:chat-question-outline", "Claude fragen", "Frage zu diesem Eintrag an Claude – die Antwort erscheint hier") : "")
        + `<div class="pebs-wg-unten" data-pebs-wg-unten="${k}">${PebsWeitergeben.untenHtml(karte, k, e)}</div></div>`;
    }

    // Zeilen zusammensetzen: leere Teile fallen weg, Listen werden aufgelöst
    static text(...teile) {
      return teile.flat(3).map((t) => (t === null || t === undefined || t === false ? "" : String(t).trim())).filter(Boolean).join("\n");
    }

    static schluessel(e) {
      const s = `${e.quelle || ""}|${e.id || e.titel || e.text || ""}`;
      let h = 0x811c9dc5;
      for (let i = 0; i < s.length; i += 1) {
        h ^= s.charCodeAt(i);
        h = Math.imul(h, 0x01000193) >>> 0;
      }
      return `w${h.toString(36)}`;
    }

    static ablegen(karte, k, e) {
      if (!karte.__pebsWg) karte.__pebsWg = new Map();
      const m = karte.__pebsWg;
      m.delete(k);
      m.set(k, e);
      if (m.size > 800) [...m.keys()].slice(0, 400).forEach((alt) => m.delete(alt));
    }

    static binden(karte) {
      const w = karte.shadowRoot;
      if (!w || typeof w.addEventListener !== "function") return;
      if (!w.__pebsWgBlatt) {
        try {
          w.__pebsWgBlatt = new CSSStyleSheet();
          w.__pebsWgBlatt.replaceSync(PebsWeitergeben.STIL);
        } catch (x) {
          w.__pebsWgBlatt = "ohne"; // ältere Browser: ohne eigenen Stil
        }
      }
      // Setzt eine Karte ihre Stile später neu, den eigenen wieder dazunehmen
      if (w.__pebsWgBlatt !== "ohne" && Array.isArray(w.adoptedStyleSheets) && !w.adoptedStyleSheets.includes(w.__pebsWgBlatt)) {
        try {
          w.adoptedStyleSheets = [...w.adoptedStyleSheets, w.__pebsWgBlatt];
        } catch (x) {
          /* ohne eigenen Stil */
        }
      }
      if (w.__pebsWgAn) return;
      w.__pebsWgAn = true;
      w.addEventListener("click", (ev) => {
        const el = ev.target && ev.target.closest ? ev.target.closest("[data-pebs-wg]") : null;
        if (el) {
          ev.preventDefault();
          ev.stopPropagation();
          PebsWeitergeben.klick(karte, el);
        } else if (ev.target && ev.target.closest && ev.target.closest(".pebs-wg-form")) {
          ev.stopPropagation(); // Tipp ins Frage-Feld: nichts auf- oder zuklappen
        }
      }, true);
      // Eingaben im Frage-Feld merken (übersteht das Neuzeichnen der Karte) und nicht an die Karte weitergeben
      const eingabe = (ev) => {
        const el = ev.target;
        if (!el || !el.dataset || !el.dataset.pebsWgFeld) return;
        ev.stopPropagation();
        const f = karte.__pebsWgFrage;
        if (f) f[el.dataset.pebsWgFeld] = el.value;
        PebsWeitergeben.schreibmarke(karte, el);
      };
      w.addEventListener("input", eingabe, true);
      w.addEventListener("change", eingabe, true);
      w.addEventListener("keydown", (ev) => {
        if (ev.target && ev.target.dataset && ev.target.dataset.pebsWgFeld) ev.stopPropagation();
      }, true);
      ["focusin", "keyup", "pointerup"].forEach((art) => w.addEventListener(art, (ev) => PebsWeitergeben.schreibmarke(karte, ev.target), true));
      // Verlässt man das Frage-Feld selbst (es ist danach noch da), bleibt es beim Neuzeichnen unausgewählt
      w.addEventListener("focusout", (ev) => {
        const el = ev.target;
        if (!el || !el.dataset || el.dataset.pebsWgFeld !== "text") return;
        setTimeout(() => {
          const f = karte.__pebsWgFrage;
          if (f && el.isConnected && w.activeElement !== el) f.tippt = 0;
        }, 0);
      }, true);
      // Zeichnet die Karte neu, während im Frage-Feld getippt wird: Feld wieder auswählen, Schreibmarke an dieselbe Stelle
      if (!w.__pebsWgBeobachter && typeof MutationObserver === "function") {
        w.__pebsWgBeobachter = new MutationObserver(() => {
          const f = karte.__pebsWgFrage;
          if (!f || !f.tippt || Date.now() - f.tippt > 300000) return;
          const feld = w.querySelector(`[data-pebs-wg-unten="${f.k}"] textarea`);
          if (!feld || w.activeElement === feld || (w.activeElement && w.activeElement !== feld)) return;
          const pos = Math.min(typeof f.pos === "number" ? f.pos : feld.value.length, feld.value.length);
          try {
            feld.focus({ preventScroll: true }); // löst „focusin“ aus und würde die Stelle überschreiben – daher vorher gemerkt
            feld.setSelectionRange(pos, pos);
            f.pos = pos;
          } catch (x) {
            /* Feld nicht auswählbar */
          }
        });
        w.__pebsWgBeobachter.observe(w, { childList: true, subtree: true });
      }
    }

    // Merkt, dass im Frage-Feld getippt wird, und wo die Schreibmarke steht
    static schreibmarke(karte, el) {
      if (!el || !el.dataset || el.dataset.pebsWgFeld !== "text") return;
      const f = karte.__pebsWgFrage;
      if (!f) return;
      f.tippt = Date.now();
      if (typeof el.selectionStart === "number") f.pos = el.selectionStart;
    }

    static async klick(karte, el) {
      const art = el.dataset.pebsWg;
      if (art === "oeffnen") {
        PebsWeitergeben.navigieren(el.getAttribute("href"));
        return;
      }
      if (el.disabled) return;
      const k = el.dataset.pebsWgK;
      const e = karte.__pebsWg && karte.__pebsWg.get(k);
      if (art === "frage-weg") {
        await PebsWeitergeben.frageWeg(karte, el);
        return;
      }
      if (art === "erledigt-zurueck") {
        await PebsWeitergeben.erledigtZurueck(karte, el);
        return;
      }
      if (!e) return;
      if (e.dom) {
        e.text = PebsWeitergeben.bereichText(el, e);
        if (e.text.startsWith(`${e.titel}\n`)) e.text = e.text.slice(e.titel.length + 1);
      }
      if (art === "kopieren") {
        const ok = await PebsWeitergeben.kopieren(PebsWeitergeben.kopierText(e));
        PebsWeitergeben.meldung(karte, el, ok ? "Kopiert" : "Kopieren ging nicht", ok);
      } else if (art === "teilen") {
        await PebsWeitergeben.teilen(karte, el, e);
      } else if (art === "aufgabe") {
        await PebsWeitergeben.alsAufgabe(karte, el, e, k);
      } else if (art === "fragen") {
        PebsWeitergeben.fragenFormular(karte, k);
      } else if (art === "antworten") {
        PebsWeitergeben.fragenFormular(karte, k, el.dataset.pebsWgQ || "");
      } else if (art === "fragen-zu") {
        karte.__pebsWgFrage = null;
        PebsWeitergeben.aktualisieren(karte, k);
      } else if (art === "senden") {
        await PebsWeitergeben.fragenSenden(karte, el, e, k);
      }
    }

    // Sichtbarer Text des Bereichs um die Leiste (ohne Knöpfe, Felder, Symbole und Erklärungen)
    static bereichText(el, e) {
      const leiste = el && el.closest ? el.closest("[data-pebs-wg-leiste]") : null;
      if (!leiste) return e.text || "";
      const wurzel = (typeof e.dom === "string" && leiste.closest(e.dom)) || leiste.parentElement;
      return PebsWeitergeben.domText(wurzel);
    }

    static domText(wurzel) {
      if (!wurzel) return "";
      const BLOCK = /^(DIV|P|LI|TR|H[1-6]|SECTION|TABLE|THEAD|TBODY|UL|OL|DL|DT|DD|DETAILS|SUMMARY|FIGURE|ARTICLE|HEADER|FOOTER|BLOCKQUOTE|PRE|HA-CARD)$/;
      const WEG = /^(BUTTON|SELECT|OPTION|INPUT|TEXTAREA|SCRIPT|STYLE|SVG|HA-ICON|DATALIST|TEMPLATE|CANVAS|IMG)$/;
      // Anzeigeart laut Stil: Ausgeblendetes fällt weg; Kästchen in der Zeile (Chips, Marken) bekommen Abstand
      const anzeige = (n) => {
        try {
          return typeof getComputedStyle === "function" && n.isConnected ? getComputedStyle(n).display || "" : "";
        } catch (_) {
          return "";
        }
      };
      let aus = "";
      const gehe = (n) => {
        if (n.nodeType === 3) {
          aus += n.nodeValue.replace(/\s+/g, " ");
          return;
        }
        if (n.nodeType !== 1) return;
        const t = String(n.tagName).toUpperCase();
        const kl = n.classList;
        if (WEG.test(t) || (kl && (kl.contains("pebs-wg") || kl.contains("pebs-hilfe") || kl.contains("pebs-mk-zettel")))) return;
        if (t === "BR") {
          aus += "\n";
          return;
        }
        const d = n === wurzel ? "" : anzeige(n);
        if (d === "none") return;
        const block = BLOCK.test(t);
        const kaestchen = !block && d !== "" && d !== "inline" && d !== "contents" && !/^table-/.test(d);
        if (block) aus += "\n";
        else if (kaestchen) aus += " ";
        if (t === "DETAILS" && !n.open) {
          const kopf = [...n.children].find((c) => String(c.tagName).toUpperCase() === "SUMMARY");
          if (kopf) gehe(kopf);
          aus += "\n";
          return;
        }
        n.childNodes.forEach(gehe);
        if (t === "TH") aus += ": ";
        else if (t === "TD") aus += "  ";
        if (block) aus += "\n";
        else if (kaestchen) aus += " ";
      };
      gehe(wurzel);
      return aus.split("\n").map((z) => z.replace(/[ \t]+/g, " ").trim()).filter(Boolean).join("\n");
    }

    static kopierText(e) {
      if (e.kopieren !== undefined && e.kopieren !== null) return String(e.kopieren);
      return [e.titel, e.text].map((x) => String(x || "").trim()).filter(Boolean).join("\n\n");
    }

    static teilText(e) {
      const teile = [e.titel, e.text].map((x) => String(x || "").trim()).filter(Boolean);
      if (e.quelle) teile.push(`– aus ${e.quelle} (Home Assistant)`);
      return teile.join("\n\n");
    }

    static kuerzen(t, n) {
      const x = String(t || "").trim();
      return x.length <= n ? x : `${x.slice(0, n - 1).trimEnd()}…`;
    }

    // Zwischenablage – ohne HTTPS (lokale Adresse, VPN) gibt es navigator.clipboard nicht, dann über ein Textfeld
    static async kopieren(text) {
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(text);
          return true;
        }
      } catch (x) {
        /* weiter mit dem alten Weg */
      }
      const feld = document.createElement("textarea");
      feld.value = text;
      feld.setAttribute("readonly", "");
      feld.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;";
      document.body.appendChild(feld);
      feld.select();
      try {
        feld.setSelectionRange(0, text.length);
      } catch (x) {
        /* nicht überall nötig */
      }
      let ok = false;
      try {
        ok = document.execCommand("copy");
      } catch (x) {
        ok = false;
      }
      feld.remove();
      return ok;
    }

    // Android-App von Home Assistant (WebView mit der Schnittstelle „externalApp“)
    static androidApp() {
      const ua = (typeof navigator !== "undefined" && navigator.userAgent) || "";
      return !!window.externalApp || (/Android/i.test(ua) && /Home ?Assistant\//i.test(ua));
    }

    // Die WebView der Android-App kennt navigator.share nicht – dort öffnet ein intent:-Link die Auswahl „Teilen mit …“
    static async teilen(karte, el, e) {
      const titel = e.betreff || e.titel || "";
      const text = PebsWeitergeben.teilText(e);
      if (PebsWeitergeben.androidApp()) {
        const k = encodeURIComponent;
        window.location.href = `intent:#Intent;action=android.intent.action.SEND;type=text/plain;S.android.intent.extra.SUBJECT=${k(titel)};S.android.intent.extra.TEXT=${k(text)};end`;
        return;
      }
      if (navigator.share) {
        try {
          await navigator.share({ title: titel, text });
          return;
        } catch (err) {
          if (err && err.name === "AbortError") return; // Auswahl geschlossen
        }
      }
      const ok = await PebsWeitergeben.kopieren(text);
      PebsWeitergeben.meldung(karte, el, ok ? "Kopiert – in der App einfügen" : "Teilen geht hier nicht", ok);
    }

    static aufgabenDa(karte) {
      const h = karte && karte._hass;
      return !!((h && h.services && h.services.familienaufgaben)
        || (typeof customElements !== "undefined" && customElements.get(PebsWeitergeben.FA_KARTE)));
    }

    // Sprunglink zur Aufgabe auf der Seite mit der Karte von peBs Familienaufgaben (Option „Link“ der Integration)
    static faLink(hass, id) {
      const st = (hass && hass.states) || {};
      let s = st["sensor.familienaufgaben"];
      if (!s) {
        const n = Object.keys(st).find((x) => x.startsWith("sensor.familienaufgaben") && "in_planung" in ((st[x] && st[x].attributes) || {}));
        s = n ? st[n] : null;
      }
      const basis = (s && s.attributes && s.attributes.link) || "/familienaufgaben";
      return `${basis}${basis.includes("?") ? "&" : "?"}aufgabe=${encodeURIComponent(id)}`;
    }

    // Formular von peBs Familienaufgaben vorausgefüllt über dieser Seite (ab Familienaufgaben 1.10.0); ältere Fassungen
    // legen nach Rückfrage direkt an. Abbrechen, Schließen oder die Zurück-Taste legen nichts an.
    static async alsAufgabe(karte, el, e, k) {
      const hass = karte._hass;
      const vorlage = {
        titel: PebsWeitergeben.kuerzen(String(e.aufgabe || e.titel || e.text || "").replace(/\s+/g, " "), 120),
        notiz: PebsWeitergeben.kuerzen(e.notiz || PebsWeitergeben.teilText(e), 5000),
        tags: Array.isArray(e.tags) ? e.tags : e.tags ? [e.tags] : [],
        quelle: e.quelle || "",
        verweis: k,
      };
      const tag = (x) => (/^\d{4}-\d{2}-\d{2}$/.test(String(x || "")) ? String(x) : "");
      if (tag(e.frist)) vorlage.frist = tag(e.frist);
      if (tag(e.geplant)) vorlage.geplant = tag(e.geplant);
      const K = typeof customElements !== "undefined" ? customElements.get(PebsWeitergeben.FA_KARTE) : null;
      let r = null;
      el.disabled = true;
      try {
        if (K && typeof K.neueAufgabe === "function") {
          r = await K.neueAufgabe(hass, vorlage); // null = abgebrochen
        } else if (hass && hass.services && hass.services.familienaufgaben && hass.services.familienaufgaben.speichern) {
          // eslint-disable-next-line no-alert
          if (!confirm(`Aufgabe „${vorlage.titel}“ in peBs Familienaufgaben anlegen?`)) return;
          const aufgabe = { titel: vorlage.titel, notiz: vorlage.notiz, tags: vorlage.tags, verweis: k };
          if (vorlage.frist && vorlage.frist >= PebsWeitergeben.heute()) aufgabe.frist = vorlage.frist;
          if (vorlage.geplant && vorlage.geplant >= PebsWeitergeben.heute()) aufgabe.geplant = vorlage.geplant;
          const w = await hass.callWS({ type: "call_service", domain: "familienaufgaben", service: "speichern", service_data: { aufgabe }, return_response: true });
          const a = (w && w.response) || {};
          if (!a.ok || !a.aufgabe) throw new Error(a.fehler || "Speichern ging nicht.");
          r = { id: a.aufgabe.id, titel: a.aufgabe.titel };
          PebsWeitergeben.meldung(karte, el, "Aufgabe angelegt", true);
        } else {
          PebsWeitergeben.meldung(karte, el, "peBs Familienaufgaben fehlt", false);
        }
      } catch (err) {
        PebsWeitergeben.meldung(karte, el, `Ging nicht: ${(err && err.message) || err}`, false);
      } finally {
        el.disabled = false;
      }
      if (r && r.id) {
        const mitVerweis = !!(hass && hass.services && hass.services.familienaufgaben && hass.services.familienaufgaben.verweise);
        PebsWeitergeben.merken(k, { id: r.id, titel: r.titel || vorlage.titel, link: r.link || PebsWeitergeben.faLink(hass, r.id), verweis: mitVerweis });
        PebsWeitergeben.aktualisieren(karte, k);
        PebsWeitergeben.verweiseLaden(karte, true);
      }
    }

    static heute() {
      const d = new Date();
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    }

    // Angelegte Aufgaben aus peBs Familienaufgaben (ab 1.13.0): Verweis → { id, titel, status, link } – für alle Karten
    // der Seite zusammen, höchstens einmal je Minute (sofort = nach dem Anlegen); ohne den Dienst bleibt es beim Gerät
    static async verweiseLaden(karte, sofort = false) {
      const hass = karte && karte._hass;
      if (!hass || !hass.services || !hass.services.familienaufgaben || !hass.services.familienaufgaben.verweise) return;
      if (typeof hass.callWS !== "function") return;
      const s = PebsWeitergeben.server || (PebsWeitergeben.server = { zeit: 0, laeuft: null, liste: null });
      if (s.laeuft) {
        if (!sofort) return;
        await s.laeuft;
      }
      if (!sofort && Date.now() - s.zeit < 60000) return;
      const start = Date.now();
      s.zeit = start;
      s.laeuft = (async () => {
        try {
          const w = await hass.callWS({ type: "call_service", domain: "familienaufgaben", service: "verweise", service_data: {}, return_response: true });
          const v = w && w.response && w.response.verweise;
          if (v && typeof v === "object") {
            s.liste = v;
            s.stand = start;
          }
        } catch (x) {
          /* ohne Liste: nur, was dieses Gerät sich gemerkt hat */
        }
      })();
      await s.laeuft;
      s.laeuft = null;
      for (const kk of [...(PebsWeitergeben.karten || [])]) {
        if (!kk.isConnected) PebsWeitergeben.karten.delete(kk);
        else if (kk.shadowRoot && typeof kk.shadowRoot.querySelectorAll === "function") {
          kk.shadowRoot.querySelectorAll("[data-pebs-wg-unten]").forEach((u) => PebsWeitergeben.angelegtZeigen(kk, u.dataset.pebsWgUnten));
        }
      }
    }

    // Aufgabe zu einem Eintrag: aus peBs Familienaufgaben (jedes Gerät), sonst was sich dieses Gerät gemerkt hat
    static angelegt(k) {
      const liste = PebsWeitergeben.server && PebsWeitergeben.server.liste;
      const a = liste && liste[k];
      if (a && a.id) return { id: a.id, titel: a.titel, link: a.link, erledigt: a.status === "erledigt" };
      const g = PebsWeitergeben.gemerkt()[k] || null;
      // mit Verweis angelegt, laut der Liste (geholt nach dem Anlegen) aber nicht mehr da: inzwischen gelöscht
      if (g && (g.verweis || g.server) && liste && (PebsWeitergeben.server.stand || 0) > (g.zeit || 0)) return null;
      return g;
    }

    static angelegtHtml(k) {
      const a = PebsWeitergeben.angelegt(k);
      if (!a || !a.link) return "";
      const esc = PebsWeitergeben.esc;
      return `<span class="pebs-wg-angelegt"><ha-icon icon="mdi:clipboard-check-outline"></ha-icon><span>Als Aufgabe angelegt: <a href="${esc(a.link)}" data-pebs-wg="oeffnen" title="In peBs Familienaufgaben öffnen">${esc(a.titel || "öffnen")}</a>${a.erledigt ? " · erledigt" : ""}</span></span>`;
    }

    // Nur den Hinweis „Als Aufgabe angelegt“ unter einer Leiste erneuern (das Frage-Feld bleibt, wie es ist)
    static angelegtZeigen(karte, k) {
      const w = karte.shadowRoot;
      if (!w || typeof w.querySelectorAll !== "function") return;
      const neu = PebsWeitergeben.angelegtHtml(k);
      w.querySelectorAll(`[data-pebs-wg-unten="${k}"]`).forEach((u) => {
        const alt = u.querySelector(".pebs-wg-angelegt");
        if ((alt ? alt.outerHTML : "") === neu) return;
        if (alt) alt.remove();
        if (neu) u.insertAdjacentHTML("afterbegin", neu);
      });
    }

    // Angelegte Aufgaben je Eintrag auf diesem Gerät (Browser bzw. App) – peBs Familienaufgaben gleicht den Speicher ab,
    // daher nach 20 Sekunden neu lesen
    static gemerkt() {
      if (!PebsWeitergeben.liste || Date.now() - (PebsWeitergeben.listeZeit || 0) > 20000) {
        PebsWeitergeben.listeZeit = Date.now();
        let d = {};
        try {
          d = JSON.parse(window.localStorage.getItem(PebsWeitergeben.SPEICHER) || "{}") || {};
        } catch (x) {
          d = {};
        }
        PebsWeitergeben.liste = d && typeof d === "object" ? d : {};
      }
      return PebsWeitergeben.liste;
    }

    static merken(k, a) {
      PebsWeitergeben.liste = null; // andere Karten haben vielleicht inzwischen etwas gemerkt
      const d = PebsWeitergeben.gemerkt();
      d[k] = { ...a, zeit: Date.now() };
      const alle = Object.entries(d);
      if (alle.length > 300) alle.sort((x, y) => (x[1].zeit || 0) - (y[1].zeit || 0)).slice(0, alle.length - 300).forEach(([n]) => delete d[n]);
      try {
        window.localStorage.setItem(PebsWeitergeben.SPEICHER, JSON.stringify(d));
      } catch (x) {
        /* ohne Speicher nur bis zum Neuladen */
      }
    }

    // Unter den Knöpfen: angelegte Aufgabe, Hinweis nach dem Senden, Frage-Feld, Fragen mit Antworten
    static untenHtml(karte, k, e) {
      const esc = PebsWeitergeben.esc;
      let html = PebsWeitergeben.angelegtHtml(k);
      if (!e || e.fragen === false) return html;
      const h = PebsWeitergeben.hinweise.get(k);
      if (h && Date.now() - h.zeit < 120000) html += `<div class="pebs-wg-klein">${esc(h.text)}</div>`;
      const f = karte.__pebsWgFrage;
      if (f && f.k === k && !f.auf) html += PebsWeitergeben.formularHtml(f, k, e); // „Antworten“: unter der Antwort
      return html + PebsWeitergeben.fragenHtml(karte, k, e);
    }

    // Nach einer Änderung nur die Teile unter den Knöpfen neu zeichnen (die Karte selbst bleibt, wie sie ist)
    static aktualisieren(karte, k) {
      const w = karte.shadowRoot;
      if (!w || typeof w.querySelectorAll !== "function") return;
      const e = karte.__pebsWg && karte.__pebsWg.get(k);
      w.querySelectorAll(`[data-pebs-wg-unten="${k}"]`).forEach((u) => {
        u.innerHTML = PebsWeitergeben.untenHtml(karte, k, e);
      });
    }

    // ---- Claude fragen (über den peBs Assistenten)

    static fragenDa(karte, e) {
      if (!e || e.fragen === false || !e.quelle) return false;
      const h = karte && karte._hass;
      if (!(h && h.services && h.services.pebs_assistent && h.services.pebs_assistent.frage)) return false;
      const c = PebsWeitergeben.fragenCache.get(e.quelle);
      return !(c && c.darf === false);
    }

    static fragenLaden(karte, herkunft, jetzt = false) {
      const hass = karte && karte._hass;
      if (!hass || typeof hass.callWS !== "function") return Promise.resolve();
      let c = PebsWeitergeben.fragenCache.get(herkunft);
      if (!c) {
        c = { zeit: 0, liste: [], darf: true, laedt: null, karten: new Set() };
        PebsWeitergeben.fragenCache.set(herkunft, c);
      }
      c.karten.add(karte);
      if (c.laedt) return c.laedt;
      if (!jetzt && Date.now() - c.zeit < 120000) return Promise.resolve();
      c.laedt = hass.callWS({ type: "pebs_assistent/fragen", herkunft }).then((r) => {
        c.liste = (r && r.fragen) || [];
        c.sofort = !!(r && r.sofort);
        c.naechster = (r && r.naechster_lauf) || "";
        c.darf = true;
      }).catch((err) => {
        if (err && (err.code === "unauthorized" || /unauthori/i.test(String(err.message || err.code || "")))) c.darf = false;
      }).finally(() => {
        c.zeit = Date.now();
        c.laedt = null;
        [...c.karten].forEach((kt) => {
          if (kt.isConnected === false) {
            c.karten.delete(kt);
            return;
          }
          (kt.__pebsWg ? [...kt.__pebsWg.entries()] : []).forEach(([k, e]) => {
            if (e.quelle === herkunft) PebsWeitergeben.aktualisieren(kt, k);
          });
        });
        // Offene Fragen: in einer Minute wieder nachsehen
        clearTimeout(c.uhr);
        if (c.karten.size && c.liste.some((f) => (f.auftraege || []).some((x) => PebsWeitergeben.OFFEN.includes(x.status)))) {
          c.uhr = setTimeout(() => {
            const kt = [...c.karten].find((x) => x.isConnected !== false);
            if (kt) PebsWeitergeben.fragenLaden(kt, herkunft, true);
          }, 60000);
        }
      });
      return c.laedt;
    }

    // auf = Kennung der Antwort von Claude, auf die man antwortet („Antworten“) – das Feld steht dann unter ihr
    static fragenFormular(karte, k, auf = "") {
      const alt = karte.__pebsWgFrage;
      karte.__pebsWgFrage = alt && alt.k === k && (alt.auf || "") === auf ? null : { k, text: "", wann: "sofort", auf };
      if (alt && alt.k !== k) PebsWeitergeben.aktualisieren(karte, alt.k);
      PebsWeitergeben.aktualisieren(karte, k);
      if (karte.__pebsWgFrage) {
        const feld = karte.shadowRoot && karte.shadowRoot.querySelector(`[data-pebs-wg-unten="${k}"] textarea`);
        if (feld) feld.focus();
      }
    }

    static formularHtml(f, k, e) {
      const esc = PebsWeitergeben.esc;
      const c = PebsWeitergeben.fragenCache.get(e.quelle) || {};
      const optionen = [["sofort", c.sofort === false ? "Sofort (ohne Token: beim nächsten Lauf)" : "Sofort"], ["stunden:1", "In 1 Stunde"],
        ["stunden:3", "In 3 Stunden"], ["morgen", "Morgen früh"], ["lauf", "Mit dem nächsten Lauf"]];
      const platz = f.auf ? "Deine Antwort – z. B. „Passt so, ist für mich in Ordnung“"
        : "Frage an Claude zu diesem Eintrag – z. B. „Was ist das?“ oder „Was soll ich tun?“";
      const abhaken = e.erledigen ? " Schreibst du, dass die Sache für dich erledigt oder in Ordnung ist, hakt Claude den Eintrag selbst ab – mit „Rückgängig“ darunter." : "";
      return `<div class="pebs-wg-form${f.auf ? " pebs-wg-antwort" : ""}"><textarea data-pebs-wg-feld="text" rows="2" placeholder="${esc(platz)}">${esc(f.text || "")}</textarea>`
        + `<div class="pebs-wg-zeile"><select data-pebs-wg-feld="wann">${optionen.map(([w, t]) => `<option value="${w}"${w === f.wann ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>`
        + `<button type="button" class="pebs-wg-knopf" data-pebs-wg="senden" data-pebs-wg-k="${k}"><ha-icon icon="mdi:send"></ha-icon><span>Senden</span></button>`
        + `<button type="button" class="pebs-wg-knopf pebs-wg-leise" data-pebs-wg="fragen-zu" data-pebs-wg-k="${k}"><span>Abbrechen</span></button></div>`
        + `<div class="pebs-wg-klein">${f.auf ? "Claude sieht dazu seine Antwort darüber und den Text dieses Eintrags." : "Claude bekommt dazu den Text dieses Eintrags (wie bei „Kopieren“) und kann in peBs Kontoauszüge und Paperless nachsehen – nur lesend."}${abhaken} Beantwortet wird über die Claude-Aufgabe des peBs Assistenten.</div></div>`;
    }

    static async fragenSenden(karte, el, e, k) {
      const f = karte.__pebsWgFrage || {};
      const feld = karte.shadowRoot && karte.shadowRoot.querySelector(`[data-pebs-wg-unten="${k}"] textarea`);
      const text = String((feld && feld.value) || f.text || "").trim();
      if (!text) {
        PebsWeitergeben.meldung(karte, el, "Bitte eine Frage eingeben", false);
        return;
      }
      const [wann, stunden] = String(f.wann || "sofort").split(":");
      if (e.dom) e.text = PebsWeitergeben.bereichText(el, e);
      el.disabled = true;
      try {
        const r = await karte._hass.callWS({
          type: "call_service", domain: "pebs_assistent", service: "frage", return_response: true,
          service_data: {
            herkunft: e.quelle, schluessel: k, titel: PebsWeitergeben.kuerzen(e.titel || "", 160),
            kontext: PebsWeitergeben.kuerzen([e.titel, e.text].filter(Boolean).join("\n\n"), 4000), text, wann,
            ...(stunden ? { stunden: Number(stunden) } : {}), pfad: `${window.location.pathname}${window.location.search}`.slice(0, 300),
            ...(f.auf ? { antwort_auf: f.auf } : {}), ...(e.erledigen ? { erledigen: e.erledigen } : {}),
            ...(PebsWeitergeben.reiterVon(karte) ? { reiter: PebsWeitergeben.reiterVon(karte) } : {}),
          },
        });
        const a = (r && r.response) || {};
        if (!a.ok) throw new Error(a.fehler || "Senden ging nicht.");
        karte.__pebsWgFrage = null;
        PebsWeitergeben.hinweise.set(k, { text: a.hinweis || "Gesendet.", zeit: Date.now() });
        PebsWeitergeben.aktualisieren(karte, k);
        await PebsWeitergeben.fragenLaden(karte, e.quelle, true);
      } catch (err) {
        PebsWeitergeben.meldung(karte, el, `Ging nicht: ${(err && err.message) || err}`, false);
      } finally {
        el.disabled = false;
      }
    }

    // ---- Fragen an Claude zählen (orange Zahl am Eintrag, am Bereich und am Reiter)

    static reiterVon(karte) {
      try {
        const r = karte && typeof karte.pebsReiter === "function" ? karte.pebsReiter() : "";
        const t = String(r || "").trim();
        return /^[^\s<>"'`\\/?#&]{1,40}$/.test(t) ? t : "";
      } catch (x) {
        return "";
      }
    }

    static claudeWerte(karte) {
      const h = karte && karte._hass;
      const st = h && h.states && h.states[PebsWeitergeben.CLAUDE_SENSOR];
      return (st && st.attributes) || {};
    }

    static claudeOffen(karte, ...eintraege) {
      const s = PebsWeitergeben.claudeWerte(karte).claude_schluessel;
      if (!s || typeof s !== "object") return 0;
      return eintraege.flat(4).filter(Boolean).reduce((n, e) => {
        const k = typeof e === "string" ? e : PebsWeitergeben.schluessel(e);
        return n + (Number(s[k]) || 0);
      }, 0);
    }

    static claudeAnzahl(karte, quelle, ...ids) {
      return PebsWeitergeben.claudeOffen(karte, ids.flat(4).filter((id) => id !== undefined && id !== null && id !== "").map((id) => ({ id: String(id), quelle })));
    }

    static claudeJeReiter(karte, quelle, reiter = [], rest = reiter[0]) {
      const r = PebsWeitergeben.claudeWerte(karte).claude_reiter;
      const q = r && typeof r === "object" && r[quelle] && typeof r[quelle] === "object" ? r[quelle] : {};
      const aus = {};
      reiter.forEach((x) => { aus[x] = 0; });
      Object.entries(q).forEach(([x, n]) => {
        const ziel = Object.prototype.hasOwnProperty.call(aus, x) ? x : rest;
        if (ziel !== undefined) aus[ziel] = (aus[ziel] || 0) + (Number(n) || 0);
      });
      return aus;
    }

    static claudeReiter(karte, quelle, reiter) {
      const r = PebsWeitergeben.claudeWerte(karte).claude_reiter;
      const q = r && typeof r === "object" ? r[quelle] : null;
      if (!q || typeof q !== "object") return 0;
      if (reiter === undefined || reiter === null) return Object.values(q).reduce((n, x) => n + (Number(x) || 0), 0);
      return Number(q[String(reiter)]) || 0;
    }

    static claudeZahl(karte, n, opt = {}) {
      const z = Number(n) || 0;
      if (z <= 0) return "";
      if (karte) PebsWeitergeben.binden(karte);
      const titel = opt.titel || `${z === 1 ? "1 Frage" : `${z} Fragen`} an Claude – offen oder die Antwort noch nicht gesehen`;
      return `<span class="pebs-claude-zahl" title="${PebsWeitergeben.esc(titel)}"><ha-icon icon="mdi:chat-question-outline"></ha-icon>${z > 99 ? "99+" : z}</span>`;
    }

    static claudeNeu(karte, hass) {
      const st = hass && hass.states && hass.states[PebsWeitergeben.CLAUDE_SENSOR];
      if (!karte || karte.__pebsClaudeObj === st) return false;
      karte.__pebsClaudeObj = st;
      const a = (st && st.attributes) || {};
      const stand = JSON.stringify([a.claude_schluessel || null, a.claude_reiter || null]);
      const erst = karte.__pebsClaudeStand === undefined;
      if (karte.__pebsClaudeStand === stand) return false;
      karte.__pebsClaudeStand = stand;
      return !erst;
    }

    static zeitText(iso) {
      if (!iso) return "";
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return "";
      const heute = new Date();
      const uhr = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
      if (d.toDateString() === heute.toDateString()) return `heute ${uhr}`;
      const morgen = new Date(heute.getTime() + 86400000);
      if (d.toDateString() === morgen.toDateString()) return `morgen ${uhr}`;
      return `${d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" })} ${uhr}`;
    }

    static fragenHtml(karte, k, e) {
      const c = PebsWeitergeben.fragenCache.get(e.quelle);
      const f = c && (c.liste || []).find((x) => x.schluessel === k);
      if (!f || !(f.auftraege || []).length) return "";
      const esc = PebsWeitergeben.esc;
      const zt = PebsWeitergeben.zeitText;
      const lauf = `beim nächsten Lauf${c.naechster ? ` (${zt(c.naechster)})` : ""}`;
      const liste = f.auftraege.slice(-5);
      const offenesFeld = karte.__pebsWgFrage && karte.__pebsWgFrage.k === k ? karte.__pebsWgFrage : null;
      return liste.map((x, i) => {
        const stand = {
          geplant: `geplant für ${zt(x.faellig)}`,
          faellig: x.wann === "lauf" || !c.sofort ? `kommt ${lauf} dran` : "Claude wird gestartet …",
          laeuft: `Claude arbeitet daran${x.gestartet ? ` (seit ${zt(x.gestartet)})` : ""}`,
          beantwortet: `beantwortet ${zt(x.beantwortet)}`,
          abgebrochen: "abgebrochen",
          fehler: x.fehler || "nicht beantwortet",
        }[x.status] || x.status;
        const neu = x.status === "beantwortet" && (!x.gelesen || PebsWeitergeben.neuGezeigt.has(x.id));
        if (x.status === "beantwortet" && !x.gelesen && !PebsWeitergeben.neuGezeigt.has(x.id)) {
          PebsWeitergeben.neuGezeigt.add(x.id);
          karte._hass.callWS({ type: "call_service", domain: "pebs_assistent", service: "auftrag", service_data: { aktion: "gelesen", auftrag: x.id } }).catch(() => {});
        }
        const offen = PebsWeitergeben.OFFEN.includes(x.status);
        let html = `<div class="pebs-wg-auftrag${neu ? " pebs-wg-neu" : ""}"><div class="pebs-wg-q"><ha-icon icon="mdi:account-question-outline"></ha-icon><div><div class="pebs-wg-text">${esc(x.text)}</div><div class="pebs-wg-klein">${esc(stand)}${neu ? " · <b>neu</b>" : ""}</div></div></div>`;
        if (x.antwort) {
          const quellen = (x.quellen || []).map((q) => q.titel || (q.paperless_id ? `Paperless #${q.paperless_id}` : "")).filter(Boolean);
          const wg = PebsWeitergeben.knoepfe(karte, {
            id: `antwort:${x.id}`, titel: `Antwort von Claude: ${e.titel || ""}`, fragen: false, quelle: e.quelle, tags: e.tags,
            aufgabe: `${e.titel || ""}: ${String(x.text || "").split("\n")[0]}`, kopieren: x.antwort,
            text: [`Frage (${zt(x.erstellt)}):\n${x.text}`, `Antwort von Claude (${zt(x.beantwortet)}):\n${x.antwort}`, x.erledigt && x.erledigt.ok && !x.erledigt.zurueck ? `Von Claude abgehakt: ${x.erledigt.text}` : "", quellen.length ? `Quellen:\n${quellen.map((q) => `• ${q}`).join("\n")}` : "", `Zum Eintrag:\n${e.text || ""}`].filter(Boolean).join("\n\n"),
          }, { kompakt: true });
          html += `<div class="pebs-wg-a"><ha-icon icon="mdi:robot-outline"></ha-icon><div><div class="pebs-wg-text">${esc(x.antwort)}</div>${quellen.length ? `<div class="pebs-wg-klein">Quellen: ${esc(quellen.join(" · "))}</div>` : ""}${PebsWeitergeben.erledigtHtml(k, x)}${wg}</div></div>`;
        }
        // „Antworten“ nur unter der letzten Antwort – das Feld öffnet sich direkt darunter
        const antworten = i === liste.length - 1 && x.status === "beantwortet" ? `<button type="button" class="pebs-wg-knopf" data-pebs-wg="antworten" data-pebs-wg-k="${k}" data-pebs-wg-q="${esc(x.id)}" title="Claude auf diese Antwort antworten – direkt hier"><ha-icon icon="mdi:reply-outline"></ha-icon><span>Antworten</span></button>` : "";
        html += `<div class="pebs-wg-zeile">${antworten}<button type="button" class="pebs-wg-knopf pebs-wg-leise" data-pebs-wg="frage-weg" data-pebs-wg-k="${k}" data-pebs-wg-q="${esc(x.id)}" data-pebs-wg-aktion="${offen ? "abbrechen" : "entfernen"}"><span>${offen ? "Abbrechen" : "Entfernen"}</span></button></div>`;
        if (offenesFeld && offenesFeld.auf === x.id) html += PebsWeitergeben.formularHtml(offenesFeld, k, e);
        return `${html}</div>`;
      }).join("");
    }

    static async frageWeg(karte, el) {
      const k = el.dataset.pebsWgK;
      const e = karte.__pebsWg && karte.__pebsWg.get(k);
      el.disabled = true;
      try {
        await karte._hass.callWS({ type: "call_service", domain: "pebs_assistent", service: "auftrag", return_response: true, service_data: { aktion: el.dataset.pebsWgAktion, auftrag: el.dataset.pebsWgQ } });
      } catch (err) {
        PebsWeitergeben.meldung(karte, el, `Ging nicht: ${(err && err.message) || err}`, false);
      }
      if (e) await PebsWeitergeben.fragenLaden(karte, e.quelle, true);
    }

    // Ab Assistent 1.68.0: Claude hat den Eintrag abgehakt (bzw. es ging nicht, bzw. es ist zurückgenommen)
    static erledigtHtml(k, x) {
      const r = x && x.erledigt;
      if (!r || !r.text) return "";
      const esc = PebsWeitergeben.esc;
      const zt = PebsWeitergeben.zeitText;
      if (r.zurueck) return `<div class="pebs-wg-erl pebs-wg-erl-zurueck"><ha-icon icon="mdi:undo-variant"></ha-icon><span>${esc(r.zurueck_text || "Abhaken zurückgenommen")} · ${esc(zt(r.zurueck))}</span></div>`;
      if (!r.ok) return `<div class="pebs-wg-erl pebs-wg-erl-fehler"><ha-icon icon="mdi:alert-circle-outline"></ha-icon><span>Nicht abgehakt: ${esc(r.text)}</span></div>`;
      return `<div class="pebs-wg-erl"><ha-icon icon="mdi:check-circle-outline"></ha-icon><span>${esc(String(r.text).replace(/\.\s*$/, ""))} – von Claude${r.zeit ? `, ${esc(zt(r.zeit))}` : ""}</span>`
        + `<button type="button" class="pebs-wg-knopf pebs-wg-leise" data-pebs-wg="erledigt-zurueck" data-pebs-wg-k="${k}" data-pebs-wg-q="${esc(x.id)}" title="Den Eintrag wieder öffnen"><ha-icon icon="mdi:undo-variant"></ha-icon><span>Rückgängig</span></button></div>`;
    }

    static async erledigtZurueck(karte, el) {
      const k = el.dataset.pebsWgK;
      const e = karte.__pebsWg && karte.__pebsWg.get(k);
      el.disabled = true;
      try {
        const r = await karte._hass.callWS({ type: "call_service", domain: "pebs_assistent", service: "auftrag", return_response: true, service_data: { aktion: "erledigt_zurueck", auftrag: el.dataset.pebsWgQ } });
        const a = (r && r.response) || {};
        if (!a.ok) throw new Error(a.fehler || "Zurücknehmen ging nicht.");
        PebsWeitergeben.hinweise.set(k, { text: a.text || "Zurückgenommen.", zeit: Date.now() });
      } catch (err) {
        PebsWeitergeben.meldung(karte, el, `Ging nicht: ${(err && err.message) || err}`, false);
      } finally {
        el.disabled = false;
      }
      if (e) await PebsWeitergeben.fragenLaden(karte, e.quelle, true);
    }

    // Kurze Rückmeldung am Knopf (ist er inzwischen neu gezeichnet, am neuen)
    static meldung(karte, el, text, ok = true) {
      const w = karte.shadowRoot;
      if (el && !el.isConnected && w && typeof w.querySelector === "function") {
        el = w.querySelector(`[data-pebs-wg="${el.dataset.pebsWg}"][data-pebs-wg-k="${el.dataset.pebsWgK}"]`) || el;
      }
      if (!el || !el.isConnected) return;
      if (el.__pebsWgVorher === undefined) el.__pebsWgVorher = el.innerHTML;
      el.innerHTML = `<ha-icon icon="${ok ? "mdi:check" : "mdi:alert-circle-outline"}"></ha-icon><span>${PebsWeitergeben.esc(text)}</span>`;
      el.classList.toggle("pebs-wg-ok", !!ok);
      el.classList.toggle("pebs-wg-fehler", !ok);
      clearTimeout(el.__pebsWgUhr);
      el.__pebsWgUhr = setTimeout(() => {
        el.innerHTML = el.__pebsWgVorher;
        el.__pebsWgVorher = undefined;
        el.classList.remove("pebs-wg-ok", "pebs-wg-fehler");
      }, 2500);
    }

    static navigieren(pfad) {
      if (!pfad) return;
      if (/^https?:/i.test(pfad)) {
        window.open(pfad, "_blank", "noopener");
        return;
      }
      window.history.pushState(null, "", pfad);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    }

    static esc(s) {
      return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    }
  }
  PebsWeitergeben.FA_KARTE = "familienaufgaben-karte";
  PebsWeitergeben.SPEICHER = "pebs-weitergeben-aufgaben";
  PebsWeitergeben.OFFEN = ["geplant", "faellig", "laeuft"];
  PebsWeitergeben.liste = null;
  PebsWeitergeben.fragenCache = new Map(); // Herkunft → { zeit, liste, darf, sofort, naechster, laedt, karten, uhr }
  PebsWeitergeben.hinweise = new Map(); // Schlüssel → Hinweis nach dem Senden
  PebsWeitergeben.neuGezeigt = new Set(); // Antworten, die beim Zeigen neu waren (bleiben bis zum Neuladen markiert)
  PebsWeitergeben.CLAUDE_SENSOR = "sensor.pebs_assistent_in_arbeit"; // Zahlen der Fragen an Claude (Assistent ab 1.97.0)
  PebsWeitergeben.STIL = `.pebs-claude-zahl { display:inline-flex; align-items:center; justify-content:center; gap:2px; box-sizing:border-box;
      min-width:20px; height:20px; padding:0 6px 0 4px; margin-inline-start:6px; border-radius:10px; font-size:12px; font-weight:600; line-height:1;
      letter-spacing:0; vertical-align:middle; flex:none; white-space:nowrap; background:var(--accent-color, #ff9800); color:var(--text-accent-color, #fff); }
    .pebs-claude-zahl ha-icon { --mdc-icon-size:13px; width:13px; height:13px; display:inline-flex; flex:none; margin:0; color:inherit; }
    .pebs-wg { display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin:8px 0 2px; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf { all:unset; box-sizing:border-box; display:inline-flex; align-items:center; gap:5px; min-height:30px;
      padding:4px 12px; margin:0; border-radius:16px; border:1px solid var(--divider-color, #ddd); font:inherit; font-size:.85rem; line-height:1.2;
      white-space:nowrap; color:var(--primary-color, #03a9f4); background:transparent; cursor:pointer; -webkit-user-select:none; user-select:none; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf ha-icon { --mdc-icon-size:18px; width:18px; height:18px; display:inline-flex; flex:none; margin:0; color:inherit; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf:hover { background:rgba(var(--rgb-primary-color, 3, 169, 244), .08); }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf:focus-visible { outline:2px solid var(--primary-color, #03a9f4); outline-offset:1px; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf[disabled] { opacity:.55; cursor:progress; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf.pebs-wg-ok { color:var(--success-color, #43a047); border-color:currentColor; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf.pebs-wg-fehler { color:var(--error-color, #db4437); border-color:currentColor; white-space:normal; }
    .pebs-wg .pebs-wg-knopf.pebs-wg-knopf.pebs-wg-leise { color:var(--secondary-text-color, #727272); }
    .pebs-wg.pebs-wg-kompakt { margin:6px 0 0; gap:4px; }
    .pebs-wg.pebs-wg-kompakt .pebs-wg-knopf.pebs-wg-knopf { min-height:26px; padding:2px 9px; font-size:.78rem; }
    .pebs-wg.pebs-wg-kompakt .pebs-wg-knopf.pebs-wg-knopf ha-icon { --mdc-icon-size:16px; width:16px; height:16px; }
    .pebs-wg .pebs-wg-unten { flex-basis:100%; min-width:0; display:flex; flex-direction:column; gap:6px; }
    .pebs-wg .pebs-wg-unten:empty { display:none; }
    .pebs-wg .pebs-wg-angelegt { display:flex; align-items:center; gap:6px; font-size:.82rem; color:var(--secondary-text-color, #727272); }
    .pebs-wg .pebs-wg-angelegt ha-icon { --mdc-icon-size:16px; width:16px; height:16px; display:inline-flex; flex:none; margin:0; color:var(--success-color, #43a047); }
    .pebs-wg .pebs-wg-angelegt a { color:var(--primary-color, #03a9f4); cursor:pointer; text-decoration:none; }
    .pebs-wg .pebs-wg-klein { font-size:.78rem; line-height:1.35; color:var(--secondary-text-color, #727272); }
    .pebs-wg .pebs-wg-form { display:flex; flex-direction:column; gap:6px; padding:8px; border:1px solid var(--divider-color, #ddd); border-radius:10px; }
    .pebs-wg .pebs-wg-form textarea { box-sizing:border-box; width:100%; min-height:54px; resize:vertical; margin:0; font:inherit; font-size:.9rem;
      padding:6px 8px; border-radius:8px; border:1px solid var(--divider-color, #ddd); background:var(--card-background-color, #fff); color:var(--primary-text-color, #212121); }
    .pebs-wg .pebs-wg-form select { box-sizing:border-box; max-width:100%; margin:0; font:inherit; font-size:.85rem; padding:4px 6px; border-radius:8px;
      border:1px solid var(--divider-color, #ddd); background:var(--card-background-color, #fff); color:var(--primary-text-color, #212121); }
    .pebs-wg .pebs-wg-zeile { display:flex; flex-wrap:wrap; align-items:center; gap:6px; }
    .pebs-wg .pebs-wg-auftrag { border:1px solid var(--divider-color, #ddd); border-radius:10px; padding:6px 10px; font-size:.88rem; line-height:1.4; }
    .pebs-wg .pebs-wg-auftrag.pebs-wg-neu { border-color:var(--success-color, #43a047); }
    .pebs-wg .pebs-wg-q, .pebs-wg .pebs-wg-a { display:flex; align-items:flex-start; gap:8px; }
    .pebs-wg .pebs-wg-q > div, .pebs-wg .pebs-wg-a > div { min-width:0; flex:1; }
    .pebs-wg .pebs-wg-a { margin-top:6px; padding-top:6px; border-top:1px dashed var(--divider-color, #ddd); }
    .pebs-wg .pebs-wg-q > ha-icon, .pebs-wg .pebs-wg-a > ha-icon { --mdc-icon-size:18px; width:18px; height:18px; display:inline-flex; flex:none; margin:1px 0 0; color:var(--secondary-text-color, #727272); }
    .pebs-wg .pebs-wg-a > ha-icon { color:var(--primary-color, #03a9f4); }
    .pebs-wg .pebs-wg-text { white-space:pre-line; overflow-wrap:anywhere; }
    .pebs-wg .pebs-wg-auftrag .pebs-wg-zeile { margin-top:4px; }
    .pebs-wg .pebs-wg-auftrag .pebs-wg-form.pebs-wg-antwort { margin-top:6px; }
    .pebs-wg .pebs-wg-erl { display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin-top:6px; padding:4px 8px; border-radius:8px;
      font-size:.85rem; line-height:1.35; background:rgba(67, 160, 71, .1); }
    .pebs-wg .pebs-wg-erl > span { flex:1; min-width:160px; overflow-wrap:anywhere; }
    .pebs-wg .pebs-wg-erl > ha-icon { --mdc-icon-size:18px; width:18px; height:18px; display:inline-flex; flex:none; margin:0; color:var(--success-color, #43a047); }
    .pebs-wg .pebs-wg-erl.pebs-wg-erl-fehler { background:rgba(219, 68, 55, .08); }
    .pebs-wg .pebs-wg-erl.pebs-wg-erl-fehler > ha-icon { color:var(--error-color, #db4437); }
    .pebs-wg .pebs-wg-erl.pebs-wg-erl-zurueck { background:transparent; padding-left:0; color:var(--secondary-text-color, #727272); }
    .pebs-wg .pebs-wg-erl.pebs-wg-erl-zurueck > ha-icon { color:inherit; }
    @media print { .pebs-wg { display:none !important; } }`;
  // ------------------------------------------------------------------ Ende „Weitergeben“

  // ------------------------------------------------------------------ Verbund (gleich in allen peBs-Karten)
  // peBs-Verbund: Unter jedem Eintrag (Meldung, Hinweis, Aufgabe, Frage …) steht eingeklappt eine Kurzzeile „Dazu in
  // anderen Integrationen: …“ – was die Zentrale im peBs Assistenten (Dienst zusammenhang, ab Assistent 1.69.0) zu
  // diesem Eintrag in den anderen peBs-Integrationen findet: dieselbe Sache dort (mit Stand), Buchungen, Bestellungen,
  // Dokumente, Mails, Claude-Fragen und Aufgaben. Antippen klappt alles auf, „Öffnen“ springt zum Eintrag. Wurde
  // dieselbe Sache woanders erledigt, steht darunter „Erledigt in … am …“. Ohne die Zentrale fehlt die Zeile; findet
  // sie nichts, auch.
  // Karte: PebsVerbund.html(karte, { herkunft, id, schluessel, bezuege }) gibt die Zeile als HTML zurück – herkunft =
  // Domain der Integration, id = Kennung des Eintrags dort, schluessel = Schlüssel aus „Weitergeben“
  // (PebsWeitergeben.schluessel, daran hängen Claude-Fragen und Aufgaben), bezuege = Liste „art:wert“ (buchung:…,
  // vertrag:…, bestellnr:…, vertragsnr:…, paperless:…, mail:…; Beschreibung in docs/verbund.md im Repo
  // peBs-Assistent). Die Kurzzeilen aller gezeigten Einträge holt der Baustein gesammelt mit einem Aufruf kurz nach
  // dem Zeichnen (gemerkt PebsVerbund.MERKEN_MS), das Aufgeklappte beim Antippen. Er zeichnet nur seine eigene Zeile
  // neu – die Karte muss dafür nichts tun. Klicks fängt er an this.shadowRoot ab (Erfassungsphase).
  class PebsVerbund {
    static html(karte, e) {
      if (!karte || !e || !e.herkunft || !e.id || !PebsVerbund.da(karte)) return "";
      const k = PebsVerbund.schluessel(e);
      PebsVerbund.eintraege.set(k, {
        herkunft: String(e.herkunft), id: String(e.id), schluessel: e.schluessel ? String(e.schluessel) : "",
        bezuege: (Array.isArray(e.bezuege) ? e.bezuege : []).map(String).slice(0, 80),
      });
      PebsVerbund.binden(karte);
      PebsVerbund.planen(karte, k);
      return `<div class="pebs-vb" data-pebs-vb="${k}">${PebsVerbund.zeile(k)}</div>`;
    }

    static da(karte) {
      const s = karte && karte._hass && karte._hass.services;
      return !!(s && s.pebs_assistent && s.pebs_assistent.zusammenhang);
    }

    static schluessel(e) {
      const s = `${e.herkunft}|${e.id}`;
      let h = 0x811c9dc5;
      for (let i = 0; i < s.length; i += 1) {
        h ^= s.charCodeAt(i);
        h = Math.imul(h, 0x01000193) >>> 0;
      }
      return `v${h.toString(36)}`;
    }

    // Kurzzeile (zugeklappt) bzw. alles (aufgeklappt)
    static zeile(k) {
      const esc = PebsVerbund.esc;
      const r = PebsVerbund.cache.get(k);
      if (!r || !r.daten) return "";
      const d = r.daten;
      const erledigt = d.erledigt && d.erledigt.text
        ? `<div class="pebs-vb-erledigt"><ha-icon icon="mdi:check-circle-outline"></ha-icon><span>${esc(d.erledigt.text)}</span></div>` : "";
      if (!d.anzahl) return erledigt;
      const auf = PebsVerbund.offen.has(k);
      const kopf = `<div class="pebs-vb-kopf" data-pebs-vb-auf="${k}" role="button" tabindex="0" title="${auf ? "Zuklappen" : "Alles zeigen, was die anderen peBs-Integrationen dazu wissen"}">`
        + `<ha-icon icon="mdi:link-variant"></ha-icon><span><b>Dazu in anderen Integrationen:</b> ${esc(d.kurz || `${d.anzahl} Treffer`)}</span>`
        + `<ha-icon class="pebs-vb-pfeil" icon="mdi:chevron-${auf ? "up" : "down"}"></ha-icon></div>`;
      return kopf + erledigt + (auf ? `<div class="pebs-vb-inhalt">${PebsVerbund.voll(k)}</div>` : "");
    }

    static voll(k) {
      const esc = PebsVerbund.esc;
      const r = PebsVerbund.cache.get(k);
      const v = r && r.voll;
      if (!v) return `<div class="pebs-vb-klein">${r && r.vollFehler ? esc(r.vollFehler) : "Wird geladen …"}</div>`;
      const gruppen = v.gruppen || [];
      if (!gruppen.length) return `<div class="pebs-vb-klein">Nichts mehr gefunden.</div>`;
      return gruppen.map((g) => `<div class="pebs-vb-gruppe"><div class="pebs-vb-gname">${g.icon ? `<ha-icon icon="${esc(g.icon)}"></ha-icon>` : ""}${esc(g.name || g.domain || "")}</div>`
        + (g.treffer || []).map((t) => {
          const stand = t.status_text ? `<span class="pebs-vb-stand${t.status && t.status !== "offen" ? " zu" : ""}">${esc(t.status_text)}</span>` : "";
          const link = t.link && t.link.pfad ? `<a href="#" data-pebs-vb-link="${esc(t.link.pfad)}" title="Dort öffnen">Öffnen</a>` : "";
          return `<div class="pebs-vb-treffer"><div class="pebs-vb-titel">${esc(t.titel || "")}${stand}${link}</div>${t.text ? `<div class="pebs-vb-text">${esc(t.text)}</div>` : ""}</div>`;
        }).join("") + "</div>").join("");
    }

    // Kurzzeilen gesammelt holen: alle Einträge der Karte ohne frische Antwort mit einem Aufruf
    static planen(karte, k) {
      const r = PebsVerbund.cache.get(k);
      if (r && (r.laedt || Date.now() - r.zeit < PebsVerbund.MERKEN_MS)) return;
      PebsVerbund.wartend.add(k);
      PebsVerbund.karteZuletzt = karte;
      clearTimeout(PebsVerbund.uhr);
      PebsVerbund.uhr = setTimeout(() => PebsVerbund.laden(), 80);
    }

    static async laden() {
      const karte = PebsVerbund.karteZuletzt;
      const hass = karte && karte._hass;
      const keys = [...PebsVerbund.wartend].slice(0, 120);
      PebsVerbund.wartend.clear();
      if (!hass || typeof hass.callWS !== "function" || !keys.length) return;
      const liste = keys.map((k) => ({ ref: k, ...PebsVerbund.eintraege.get(k) })).filter((e) => e.herkunft);
      keys.forEach((k) => PebsVerbund.cache.set(k, { ...(PebsVerbund.cache.get(k) || {}), laedt: true, zeit: Date.now() }));
      let antwort = null;
      try {
        const w = await hass.callWS({ type: "call_service", domain: "pebs_assistent", service: "zusammenhang", service_data: { eintraege: liste }, return_response: true });
        antwort = (w && w.response && w.response.eintraege) || {};
      } catch (x) {
        antwort = {};
      }
      keys.forEach((k) => {
        const alt = PebsVerbund.cache.get(k) || {};
        PebsVerbund.cache.set(k, { ...alt, laedt: false, zeit: Date.now(), daten: antwort[k] || { anzahl: 0 }, voll: alt.voll && antwort[k] ? alt.voll : null });
        PebsVerbund.zeichnen(k);
      });
    }

    static async vollLaden(karte, k) {
      const hass = karte && karte._hass;
      const e = PebsVerbund.eintraege.get(k);
      if (!hass || !e) return;
      try {
        const w = await hass.callWS({ type: "call_service", domain: "pebs_assistent", service: "zusammenhang", service_data: { eintraege: [{ ref: k, ...e }], voll: true }, return_response: true });
        const d = w && w.response && w.response.eintraege && w.response.eintraege[k];
        const alt = PebsVerbund.cache.get(k) || {};
        PebsVerbund.cache.set(k, { ...alt, daten: d || alt.daten, voll: d || { gruppen: [] }, vollFehler: "", zeit: Date.now() });
      } catch (x) {
        const alt = PebsVerbund.cache.get(k) || {};
        PebsVerbund.cache.set(k, { ...alt, vollFehler: `Nicht geladen: ${x.message || x}` });
      }
      PebsVerbund.zeichnen(k);
    }

    // nur die eigene Zeile neu zeichnen – in allen Karten, die sie zeigen
    static zeichnen(k) {
      for (const karte of PebsVerbund.karten) {
        const w = karte.shadowRoot;
        if (!w || typeof w.querySelectorAll !== "function") continue;
        w.querySelectorAll(`[data-pebs-vb="${k}"]`).forEach((el) => { el.innerHTML = PebsVerbund.zeile(k); });
      }
    }

    static binden(karte) {
      PebsVerbund.karten.add(karte);
      const w = karte.shadowRoot;
      if (!w || typeof w.addEventListener !== "function") return;
      if (!w.__pebsVbBlatt) {
        try {
          w.__pebsVbBlatt = new CSSStyleSheet();
          w.__pebsVbBlatt.replaceSync(PebsVerbund.STIL);
        } catch (x) {
          w.__pebsVbBlatt = "ohne";
        }
      }
      if (w.__pebsVbBlatt !== "ohne" && Array.isArray(w.adoptedStyleSheets) && !w.adoptedStyleSheets.includes(w.__pebsVbBlatt)) {
        try {
          w.adoptedStyleSheets = [...w.adoptedStyleSheets, w.__pebsVbBlatt];
        } catch (x) {
          /* ohne eigenen Stil */
        }
      }
      if (w.__pebsVbAn) return;
      w.__pebsVbAn = true;
      const handeln = (ev) => {
        const t = ev.target && ev.target.closest ? ev.target : null;
        if (!t) return;
        const link = t.closest("[data-pebs-vb-link]");
        const auf = link ? null : t.closest("[data-pebs-vb-auf]");
        if (!link && !auf) return;
        if (ev.type === "keydown" && ev.key !== "Enter" && ev.key !== " ") return;
        ev.preventDefault();
        ev.stopPropagation();
        if (link) {
          PebsVerbund.navigieren(link.dataset.pebsVbLink);
          return;
        }
        const k = auf.dataset.pebsVbAuf;
        if (PebsVerbund.offen.has(k)) PebsVerbund.offen.delete(k);
        else {
          PebsVerbund.offen.add(k);
          const r = PebsVerbund.cache.get(k);
          if (!r || !r.voll) PebsVerbund.vollLaden(karte, k);
        }
        PebsVerbund.zeichnen(k);
      };
      w.addEventListener("click", handeln, true);
      w.addEventListener("keydown", handeln, true);
    }

    static navigieren(pfad) {
      if (!pfad) return;
      window.history.pushState(null, "", pfad);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    }

    // nach einer eigenen Antwort (Erledigt, Ignorieren …): Kurzzeilen neu holen
    static vergessen() {
      PebsVerbund.cache.clear();
    }

    static esc(s) {
      return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    }
  }
  PebsVerbund.MERKEN_MS = 120000;
  PebsVerbund.eintraege = new Map(); // Schlüssel → { herkunft, id, schluessel, bezuege }
  PebsVerbund.cache = new Map(); // Schlüssel → { zeit, laedt, daten, voll, vollFehler }
  PebsVerbund.offen = new Set();
  PebsVerbund.wartend = new Set();
  PebsVerbund.karten = new Set();
  PebsVerbund.karteZuletzt = null;
  PebsVerbund.uhr = null;
  PebsVerbund.STIL = `.pebs-vb { margin:6px 0 0; font-size:.85rem; line-height:1.35; }
    .pebs-vb:empty { display:none; }
    .pebs-vb .pebs-vb-kopf { display:flex; align-items:flex-start; gap:6px; padding:5px 8px; border-radius:8px; cursor:pointer;
      border:1px dashed var(--divider-color, #ddd); color:var(--secondary-text-color, #727272); -webkit-user-select:none; user-select:none; }
    .pebs-vb .pebs-vb-kopf:hover { background:rgba(var(--rgb-primary-color, 3, 169, 244), .06); }
    .pebs-vb .pebs-vb-kopf:focus-visible { outline:2px solid var(--primary-color, #03a9f4); outline-offset:1px; }
    .pebs-vb .pebs-vb-kopf b { color:var(--primary-text-color, #212121); font-weight:600; }
    .pebs-vb .pebs-vb-kopf > span { flex:1; min-width:0; overflow-wrap:anywhere; }
    .pebs-vb ha-icon { --mdc-icon-size:16px; width:16px; height:16px; display:inline-flex; flex:none; margin:1px 0 0; }
    .pebs-vb .pebs-vb-kopf > ha-icon:first-child { color:var(--primary-color, #03a9f4); }
    .pebs-vb .pebs-vb-erledigt { display:flex; align-items:center; gap:6px; margin:4px 2px 0; color:var(--success-color, #43a047); font-size:.82rem; }
    .pebs-vb .pebs-vb-inhalt { margin:4px 0 0 10px; padding-left:10px; border-left:2px solid var(--divider-color, #ddd); display:flex; flex-direction:column; gap:8px; }
    .pebs-vb .pebs-vb-gname { display:flex; align-items:center; gap:5px; font-weight:600; font-size:.8rem; color:var(--secondary-text-color, #727272);
      text-transform:none; margin-bottom:2px; }
    .pebs-vb .pebs-vb-treffer { padding:3px 0; }
    .pebs-vb .pebs-vb-titel { display:flex; flex-wrap:wrap; align-items:baseline; gap:6px; color:var(--primary-text-color, #212121); overflow-wrap:anywhere; }
    .pebs-vb .pebs-vb-titel a { color:var(--primary-color, #03a9f4); text-decoration:none; font-size:.8rem; cursor:pointer; }
    .pebs-vb .pebs-vb-text { font-size:.8rem; color:var(--secondary-text-color, #727272); white-space:pre-line; overflow-wrap:anywhere; }
    .pebs-vb .pebs-vb-stand { font-size:.72rem; padding:0 6px; border-radius:8px; border:1px solid var(--warning-color, #ffa600); color:var(--warning-color, #ffa600); }
    .pebs-vb .pebs-vb-stand.zu { border-color:var(--success-color, #43a047); color:var(--success-color, #43a047); }
    .pebs-vb .pebs-vb-klein { font-size:.8rem; color:var(--secondary-text-color, #727272); }
    @media print { .pebs-vb { display:none !important; } }`;
  // ------------------------------------------------------------------ Ende „Verbund“

  // ------------------------------------------------------------------ Die Karte
  // ------------------------------------------------------------------ Auf- und Zuklappen (gleich in allen peBs-Karten)
  // Jeder aufklappbare Bereich (<details>) zeigt rechts in seiner Überschrift einen Doppelpfeil als Markierung: nach unten =
  // lässt sich aufklappen, nach oben = ist offen. Die ganze Zeile der Überschrift reagiert auf Tipp und Klick, ein Tipp auf
  // eine offene Überschrift klappt den Bereich wieder zu. Ist ein Bereich offen, steht an seinem Ende die Zeile „Zuklappen“
  // mit Doppelpfeil nach oben – auch sie reagiert auf ganzer Breite. Danach rollt die Überschrift wieder ins Bild, falls sie
  // nach oben hinausgeschoben war. Am Aufbau der Karte ändert sich nichts: Pfeil und Zeile unten sind reine Gestaltung
  // (::after), der Tipp auf die Zeile unten wird an der Wurzel abgefangen; die Karte erfährt das Zuklappen wie gewohnt über
  // „toggle“. Ausnehmen: <details data-pebs-klapp="aus"> (z. B. Menüs, die nur wie ein Aufklapp-Bereich gebaut sind).
  // Einbinden: PebsKlappen.anbinden(shadowRoot) – auch für Fenster mit eigener Wurzel; mehrfaches Anbinden schadet nicht.
  class PebsKlappen {
    static anbinden(wurzel) {
      if (!wurzel) return null;
      let k = PebsKlappen.gebunden.get(wurzel);
      if (!k) {
        k = new PebsKlappen(wurzel);
        PebsKlappen.gebunden.set(wurzel, k);
      }
      return k;
    }

    constructor(wurzel) {
      this.wurzel = wurzel;
      try {
        const blatt = new CSSStyleSheet();
        blatt.replaceSync(PebsKlappen.stil());
        wurzel.adoptedStyleSheets = [...(wurzel.adoptedStyleSheets || []), blatt];
      } catch (e) {
        return; // ältere Browser oder Tests ohne echtes DOM: ohne Pfeil und ohne Zeile unten
      }
      if (typeof wurzel.addEventListener !== "function") return;
      wurzel.addEventListener("click", (e) => this.klick(e));
    }

    // Ein Klick, der den Bereich selbst trifft (nicht seinen Inhalt), und zwar in der Zeile ganz unten
    klick(e) {
      const d = e.target;
      if (!d || d.localName !== "details" || !d.open || d.getAttribute("data-pebs-klapp") === "aus") return;
      if (!PebsKlappen.inZeileUnten(d, e.clientY)) return;
      e.preventDefault();
      d.open = false;
      const kopf = d.querySelector(":scope > summary") || d;
      const zeigen = () => {
        const r = kopf.getBoundingClientRect();
        const hoehe = window.innerHeight || document.documentElement.clientHeight;
        if (r.top < 64 || r.bottom > hoehe) kopf.scrollIntoView({ block: "center", behavior: "auto" });
      };
      if (typeof requestAnimationFrame === "function") requestAnimationFrame(zeigen);
      else zeigen();
    }

    static inZeileUnten(d, y) {
      const r = d.getBoundingClientRect();
      let hoehe = 40, rand = 0;
      try {
        const zeile = getComputedStyle(d, "::after"), eigen = getComputedStyle(d);
        const px = (v) => parseFloat(v) || 0;
        hoehe = (px(zeile.height) || 20) + px(zeile.paddingTop) + px(zeile.paddingBottom) + px(zeile.borderTopWidth);
        rand = px(eigen.paddingBottom) + px(eigen.borderBottomWidth);
      } catch (e) {
        /* dann mit den üblichen Maßen */
      }
      return y >= r.bottom - rand - hoehe - 1 && y <= r.bottom;
    }

    static pfeil(pfad) {
      const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="#8a8a8a" d="${pfad}"/></svg>`;
      return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
    }

    static stil() {
      const K = `details:not([data-pebs-klapp="aus"])`;
      const runter = PebsKlappen.pfeil("M16.59,5.59L18,7L12,13L6,7L7.41,5.59L12,10.17L16.59,5.59M16.59,11.59L18,13L12,19L6,13L7.41,11.59L12,16.17L16.59,11.59Z");
      const hoch = PebsKlappen.pfeil("M7.41,18.41L6,17L12,11L18,17L16.59,18.41L12,13.83L7.41,18.41M7.41,12.41L6,11L12,5L18,11L16.59,12.41L12,7.83L7.41,12.41Z");
      return `
        ${K} > summary { cursor: pointer; list-style: none; position: relative; box-sizing: border-box; padding-right: 30px;
          min-height: 28px; -webkit-tap-highlight-color: transparent; }
        ${K} > summary::-webkit-details-marker { display: none; }
        ${K} > summary::marker { content: ""; }
        ${K} > summary::after { content: ""; position: absolute; right: 4px; top: 50%; width: 22px; height: 22px;
          margin: -11px 0 0; padding: 0; border: 0; transform: none; background: ${runter} center / 22px 22px no-repeat; }
        ${K}[open] > summary::after { background-image: ${hoch}; }
        ${K}[open]::after { content: "Zuklappen"; display: block; box-sizing: content-box; height: 20px; line-height: 20px;
          margin: 8px 0 0; padding: 10px 30px 10px 4px; border-top: 1px solid var(--divider-color, rgba(127, 127, 127, 0.3));
          color: var(--secondary-text-color, #727272); font-size: 13px; font-weight: 400; text-align: left; cursor: pointer;
          background: ${hoch} right 4px center / 22px 22px no-repeat; -webkit-tap-highlight-color: transparent; }
      `;
    }
  }
  PebsKlappen.gebunden = new WeakMap();
  // ------------------------------------------------------------------ Ende „Auf- und Zuklappen“

  // ------------------------------------------------------------------ Fragezeichen und Zahnrad (gleich in allen peBs-Karten)
  // Über der Karte steht rechts außen eine schmale Zeile mit zwei Zeichen: Fragezeichen = Erklärungen (grün umrandet),
  // Zahnrad = Einstellungen (blau umrandet). Nur die Zeichen öffnen (nicht die Zeile, kein Pfeil nach unten); der Bereich
  // geht direkt darunter auf und schiebt die Karte nach unten. Oben und unten hat er je eine Zeile in der Rahmenfarbe mit
  // Pfeil nach oben, die auf ganzer Breite schließt. Die Erklärungen sind nach Abschnitten gegliedert (Balken über die
  // ganze Breite): „Zu den Einstellungen“ (nur solange sie offen sind), „Zum Reiter …“ (nur der gerade offene), „Allgemein“.
  // Muster: peBs FRITZ!Box-Infos 1.14.0 (Wünsche des Nutzers vom 30.12.2026); Stand des Bausteins: 30.12.2026.
  //
  // Einbinden (Karten, die alles neu zeichnen – shadowRoot.innerHTML = …):
  //   direkt nach dem Zeichnen, vor dem Anbinden der Klicks:
  //     PebsLeiste.zeichnen(this, { hilfe: () => [[titel, html], …], einst: () => html, geaendert: bool, neu: () => this._render() });
  //   hilfe  – Abschnitte der Erklärungen; leere fallen weg. Fehlt hilfe, gibt es kein Fragezeichen.
  //   einst  – eigene Einstellungen der Karte als HTML (wird in den blauen Bereich gesetzt). Fehlt einst, zeigt die Karte
  //            das Zahnrad nur, wenn „peBs Menü-Zahlen“ Schalter für sie hat (es fragt dann pebsEinstellungenPlatz() ab).
  //   einstHilfe – Erklärung zu den Einstellungen (HTML), steht bei offenen Einstellungen als erster Abschnitt.
  //   geaendert – oranger Punkt am Zahnrad (nicht gespeicherte Änderungen).
  //   schonen – true: Erklärungen und Einstellungen nur bei Änderung neu setzen, die Einstellungen nie, während darin
  //            getippt wird (für Karten, die nur Teile neu zeichnen und ihre Klicks an der Wurzel abfangen).
  //   neu    – zeichnet die Karte neu, wenn ein Bereich auf- oder zugeht. Fehlt neu (Karten, die ihr Gerüst nur einmal bauen),
  //            zeichnet nur der Baustein seine Zeile und Bereiche neu.
  //   In der Karte außerdem: pebsEinstellungenPlatz() { return PebsLeiste.platz(this); }
  // Der Baustein hält seine Zeile und die beiden Bereiche in einem eigenen Knoten und setzt ihn nach jedem Zeichnen wieder
  // an den Anfang – so überleben die Schalter von „peBs Menü-Zahlen“ das Neuzeichnen. Offen/zu merkt er sich selbst:
  // PebsLeiste.offen(karte, "einst" | "hilfe") und PebsLeiste.oeffnen(karte, name, auf = true, zeichnen = true).
  class PebsLeiste {
    static stand(karte) {
      return (karte._pl ||= { hilfe: false, einst: false, mz: 0, knoten: null, opt: {}, gebunden: false });
    }

    static offen(karte, name) { return !!PebsLeiste.stand(karte)[name === "hilfe" ? "hilfe" : "einst"]; }

    static oeffnen(karte, name, auf = true, zeichnen = true) {
      const p = PebsLeiste.stand(karte), n = name === "hilfe" ? "hilfe" : "einst";
      if (p[n] === !!auf) return;
      p[n] = !!auf;
      if (!zeichnen) return;
      if (typeof p.opt.neu === "function") p.opt.neu(); else PebsLeiste.zeichnen(karte, p.opt); // ohne „neu“ zeichnet nur der Baustein neu
    }

    // Für „peBs Menü-Zahlen“ (ab 2.14.0): Platz für seine Schalter, solange die Einstellungen offen sind
    static platz(karte) {
      const p = PebsLeiste.stand(karte), neu = !PebsLeiste.mzDa(p);
      p.mz = Date.now();
      if (neu && p.knoten) PebsLeiste.leiste(karte); // jetzt ist bekannt, dass es Schalter gibt: Zahnrad zeigen
      return p.einst && p.knoten ? p.knoten.querySelector("#pl-mz") : null;
    }

    static mzDa(p) { return Date.now() - p.mz < 20000; }

    static esc(s) { return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

    static bauen(karte) {
      const p = PebsLeiste.stand(karte);
      if (p.knoten) return p.knoten;
      const k = p.knoten = document.createElement("div");
      k.id = "pl";
      const zu = (name, icon, text) => `<div id="pl-${name}" class="pl pl-${name}" hidden><button type="button" class="pl-zu" data-pl="${name}-zu" title="${text} schließen"><ha-icon icon="${icon}"></ha-icon><span>${text}</span><i class="pl-version"></i><b>▴</b></button><div id="pl-${name}-inhalt" class="pl-inhalt"></div>${name === "einst" ? `<div id="pl-mz" class="pl-inhalt pl-mz"></div>` : ""}<button type="button" class="pl-zu unten" data-pl="${name}-zu" data-unten="1" title="${text} schließen"><b>▴</b>${text} schließen</button></div>`;
      k.innerHTML = `<style>${PebsLeiste.stil()}</style><div id="pl-leiste"></div>${zu("hilfe", "mdi:help-circle-outline", "Erklärungen")}${zu("einst", "mdi:cog-outline", "Einstellungen")}`;
      return k;
    }

    static binden(karte) {
      const p = PebsLeiste.stand(karte), w = karte.shadowRoot;
      if (p.gebunden || !w || typeof w.addEventListener !== "function") return;
      p.gebunden = true;
      w.addEventListener("click", (ev) => {
        const el = (ev.composedPath?.() || []).find((x) => x?.dataset?.pl);
        if (!el || !p.knoten?.contains(el)) return;
        ev.stopPropagation();
        const a = el.dataset.pl;
        if (a === "hilfe") PebsLeiste.oeffnen(karte, "hilfe", !p.hilfe);
        else if (a === "einst") PebsLeiste.oeffnen(karte, "einst", !p.einst);
        else if (a === "hilfe-zu" || a === "einst-zu") {
          PebsLeiste.oeffnen(karte, a.startsWith("hilfe") ? "hilfe" : "einst", false);
          // unten geschlossen: die Zeile mit den Zeichen wieder ins Bild holen (nur so weit wie nötig)
          if (el.dataset.unten) {
            const z = p.knoten.querySelector("#pl-leiste");
            if (typeof PebsPosition !== "undefined" && PebsPosition.zeigen) PebsPosition.zeigen(z);
          }
        }
      }, true);
    }

    static leiste(karte) {
      const p = PebsLeiste.stand(karte), o = p.opt, ziel = p.knoten.querySelector("#pl-leiste");
      const mitHilfe = typeof o.hilfe === "function", mitEinst = typeof o.einst === "function" || PebsLeiste.mzDa(p);
      if (!mitEinst && p.einst) p.einst = false;
      const html = !mitHilfe && !mitEinst ? "" : `<div class="pl-leiste">${mitHilfe ? `<button type="button" class="pl-knopf pl-k-hilfe${p.hilfe ? " an" : ""}" data-pl="hilfe" aria-expanded="${p.hilfe}" aria-label="Erklärungen" title="Erklärungen zu dem, was gerade offen ist"><ha-icon icon="mdi:help-circle-outline"></ha-icon></button>` : ""}${mitEinst ? `<button type="button" class="pl-knopf pl-k-einst${p.einst ? " an" : ""}" data-pl="einst" aria-expanded="${p.einst}" aria-label="Einstellungen" title="Einstellungen${o.geaendert ? " – nicht gespeicherte Änderungen" : ""}"><ha-icon icon="mdi:cog-outline"></ha-icon>${o.geaendert ? `<span class="pl-punkt">•</span>` : ""}</button>` : ""}</div>`;
      if (p.leisteHtml !== html) { ziel.innerHTML = html; p.leisteHtml = html; }
    }

    static zeichnen(karte, opt = {}) {
      const w = karte.shadowRoot;
      if (!w || typeof document === "undefined" || typeof w.insertBefore !== "function") return; // Tests ohne echtes DOM: ohne Zeile
      const p = PebsLeiste.stand(karte);
      p.opt = opt;
      const k = PebsLeiste.bauen(karte);
      PebsLeiste.binden(karte);
      if (w.firstChild !== k) w.insertBefore(k, w.firstChild);
      // Versionsnummer der Karte rechts in der Kopfzeile beider Bereiche (opt.version), statt unten in den Erklärungen
      k.querySelectorAll(".pl-version").forEach((v) => { const nr = opt.version || karte.pebsVersion; const s = nr ? `Version ${nr}` : ""; if (v.textContent !== s) v.textContent = s; });
      PebsLeiste.leiste(karte);
      const teil = (titel, html) => (html ? `<div class="pl-teil"><div class="pl-titel">${titel}</div>${html}</div>` : "");
      const hilfe = k.querySelector("#pl-hilfe"), einst = k.querySelector("#pl-einst");
      // zuerst die Einstellungen: Ihre Erklärung („Zu den Einstellungen“) kann dabei erst entstehen
      einst.hidden = !p.einst;
      const eigen = p.einst && typeof opt.einst === "function" ? opt.einst() || "" : "";
      const ziel = k.querySelector("#pl-einst-inhalt");
      // schonen: Bereich nur bei Änderung neu setzen und nie, während darin getippt wird (Karten, die nur Teile neu zeichnen)
      const aktiv = w.activeElement, tippt = opt.schonen && aktiv && ziel.contains(aktiv) && /^(INPUT|TEXTAREA|SELECT)$/.test(aktiv.tagName);
      if (!(opt.schonen && (tippt || p.einstHtml === eigen))) { ziel.innerHTML = eigen; p.einstHtml = eigen; }
      ziel.hidden = !eigen;
      const hilfeAuf = p.hilfe && typeof opt.hilfe === "function";
      hilfe.hidden = !hilfeAuf;
      const hilfeHtml = hilfeAuf
        ? (p.einst && opt.einstHilfe ? teil("Zu den Einstellungen", typeof opt.einstHilfe === "function" ? opt.einstHilfe() : opt.einstHilfe) : "")
          + (opt.hilfe() || []).filter(Boolean).map(([t, h]) => teil(t, h)).join("")
        : "";
      // schonen: Aufgeklapptes bleibt offen, solange sich der Text nicht ändert
      if (!(opt.schonen && p.hilfeHtml === hilfeHtml)) { k.querySelector("#pl-hilfe-inhalt").innerHTML = hilfeHtml; p.hilfeHtml = hilfeHtml; }
    }

    static stil() {
      const grund = "var(--card-background-color, var(--ha-card-background, #fff))";
      return `
        #pl { display: block; color: var(--primary-text-color); font-size: 14px; }
        .pl-leiste { display: flex; justify-content: flex-end; align-items: center; gap: 2px; min-height: 32px; padding: 0 8px; }
        .pl-knopf { position: relative; flex: none; display: flex; align-items: center; justify-content: center; width: 40px; height: 32px; padding: 0; border: 0; border-radius: 8px; background: none; color: var(--secondary-text-color); cursor: pointer; --mdc-icon-size: 20px; }
        .pl-knopf:hover, .pl-knopf:focus-visible { color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 10%, transparent); outline: none; }
        .pl-knopf.pl-k-einst.an { color: #1976d2; } .pl-knopf.pl-k-hilfe.an { color: var(--success-color, #43a047); }
        .pl-punkt { position: absolute; top: -2px; right: 4px; font-size: 20px; line-height: 1; color: var(--accent-color, #ff9800); }
        .pl { --pl-farbe: #1976d2; --pl-grund: color-mix(in srgb, var(--primary-text-color) 7%, ${grund}); --pl-kopf: color-mix(in srgb, var(--primary-text-color) 28%, ${grund});
          margin: 0 8px 8px; border: 2px solid var(--pl-farbe); border-radius: 12px; overflow: hidden; background: var(--pl-grund); color: var(--primary-text-color); }
        .pl[hidden], .pl-inhalt[hidden] { display: none; }
        .pl-hilfe { --pl-farbe: var(--success-color, #43a047); --pl-grund: color-mix(in srgb, var(--success-color, #43a047) 9%, ${grund}); --pl-kopf: color-mix(in srgb, var(--success-color, #43a047) 46%, ${grund}); }
        .pl-zu { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 26px; margin: 0; padding: 2px 12px; border: 0; border-radius: 0; background: var(--pl-farbe); font: inherit; font-size: 13px; font-weight: 600; color: #fff; cursor: pointer; text-align: left; --mdc-icon-size: 16px; }
        .pl-zu span { flex: 1; min-width: 0; } .pl-zu .pl-version { flex: none; font-style: normal; font-weight: 400; font-size: 12px; opacity: .9; } .pl-zu b { flex: none; font-size: 13px; padding: 0 6px; }
        .pl-zu.unten { justify-content: center; font-weight: 500; } .pl-zu.unten b { padding: 0 6px 0 0; }
        .pl-inhalt { padding: 6px 12px 8px; } .pl-mz:empty { display: none; } .pl-inhalt:not([hidden]) + .pl-mz { border-top: 1px solid var(--divider-color); }
        .pl-titel { margin: 10px -12px 4px; padding: 6px 12px; background: var(--pl-kopf); font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; color: var(--primary-text-color); }
        .pl-hilfe .pl-inhalt { padding-top: 0; } .pl-hilfe .pl-teil:first-child > .pl-titel { margin-top: 0; }
        .pl-einst #pl-einst-inhalt h3, .pl-einst #pl-einst-inhalt h4 { margin: 14px -12px 8px; padding: 6px 12px; background: var(--pl-kopf); font-size: 13.5px; font-weight: 700; display: flex; align-items: center; gap: 6px; }
        .pl-einst #pl-einst-inhalt > :first-child > h4:first-child, .pl-einst #pl-einst-inhalt > h4:first-child { margin-top: -6px; }
        /* Einstellungen, die die Karte bisher als eigenen Kasten (.einst) in sich zeigte: ohne dessen Rahmen */
        #pl .pl-einst .einst { border: 0; border-radius: 0; padding: 0; margin: 0; background: none; }
        /* Einstellungen, die die Karte bisher als Fenster (.dialog) zeigte: hier ohne Kasten, Schatten und feste Breite */
        #pl .pl-einst .dialog { position: static; width: auto; max-width: none; max-height: none; margin: 0; padding: 0; border: 0; border-radius: 0; box-shadow: none; background: none; overflow: visible; transform: none; animation: none; }
        /* … oder als Kasten in der Kopfzeile (.panel.settings mit eigener Überschrift .p-title) */
        #pl .pl-einst .panel { max-width: none; margin: 0; padding: 0; border: 0; border-radius: 0; box-shadow: none; background: none; }
        #pl .pl-einst .panel > .p-title:first-child { display: none; }
        /* Erklärungen als Zeilen – gleich, wie die Karte ihre zugeklappten Erklärungen baut (details.pebs-hilfe, .hilfe, .erkl …) */
        #pl .pl-hilfe details { margin: 0; padding: 0; border: 0; border-radius: 0; background: none; box-shadow: none; }
        #pl .pl-hilfe details + details { border-top: 1px solid color-mix(in srgb, var(--pl-farbe) 18%, transparent); }
        #pl .pl-hilfe details > summary { display: flex; align-items: center; gap: 6px; margin: 0; padding: 8px 0; font-size: 14px; font-weight: 400; color: var(--primary-text-color); cursor: pointer; list-style: none; }
        #pl .pl-hilfe details > summary::-webkit-details-marker { display: none; }
        #pl .pl-hilfe details > summary ha-icon { --mdc-icon-size: 18px; flex: none; color: var(--secondary-text-color); transform: none; }
        #pl .pl-hilfe details > summary .pebs-hilfe-pfeil, #pl .pl-hilfe details > summary .pfeil, #pl .pl-hilfe details > summary ha-icon[icon^="mdi:chevron"] { display: none; }
        #pl .pl-hilfe details > :not(summary) { font-size: 13.5px; line-height: 1.45; color: var(--primary-text-color); }
        #pl .pl-hilfe details ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; }
        #pl .pl-hilfe details p { margin: 6px 0 0; }
        /* Aufklappbare Zeilen hinterlegt: zugeklappt grau, aufgeklappt oben und unten in der Farbe des Bereichs (hellgrün bzw. hellblau) */
        .pl { --pl-zeile: color-mix(in srgb, var(--primary-text-color) 9%, var(--pl-grund)); --pl-zeile-offen: color-mix(in srgb, var(--pl-farbe) 26%, var(--pl-grund)); }
        #pl .pl details > summary { background-color: var(--pl-zeile); }
        #pl .pl details[open] > summary, #pl .pl details[open]::after { background-color: var(--pl-zeile-offen); }
        #pl .pl details[open]::after { border-top: 0; color: var(--primary-text-color); }
        #pl .pl-hilfe details > summary { margin: 0 -12px; padding: 4px 42px 4px 12px; min-height: 0; }
        #pl .pl-hilfe details > summary::after { right: 12px; }
        #pl .pl-hilfe details[open]::after { margin: 10px -12px 0; padding: 2px 42px 2px 12px; background-position: right 12px center; }
        #pl .pl-einst details[open]::after { padding-top: 2px; padding-bottom: 2px; }
        /* Keine feinen Trennlinien zwischen den Abschnitten der Einstellungen: Die Überschriften-Balken trennen schon */
        #pl .pl-einst #pl-einst-inhalt section { border-top: 0; border-bottom: 0; margin: 0; padding: 0; }
        /* Kein Leerraum vor den Überschriften-Balken: oben direkt unter der Kopfzeile, dazwischen nur 6 px Luft zum Inhalt davor */
        #pl .pl-einst .pl-inhalt { padding-top: 0; }
        #pl .pl-einst #pl-einst-inhalt h3, #pl .pl-einst #pl-einst-inhalt h4 { margin-top: 6px; }
        #pl .pl-einst #pl-einst-inhalt > :first-child > h3:first-child, #pl .pl-einst #pl-einst-inhalt > :first-child > h4:first-child, #pl .pl-einst #pl-einst-inhalt > h3:first-child, #pl .pl-einst #pl-einst-inhalt > h4:first-child { margin-top: 0; }
        #pl .pl-einst #pl-einst-inhalt section > :last-child { margin-bottom: 0; }
        #pl .pl-einst #pl-einst-inhalt hr { display: none; }
        #pl .pl-hilfe details > :not(summary) { margin-top: 8px; }
        @media print { #pl { display: none; } }
      `;
    }
  }
  // ------------------------------------------------------------------ Ende „Fragezeichen und Zahnrad“

  class GehaltKarte extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      PebsPosition.anbinden(this.shadowRoot);
      PebsKlappen.anbinden(this.shadowRoot); // Doppelpfeil und „Zuklappen“ an jeder aufklappbaren Zeile
      this._mk = new PebsMarkieren(this.shadowRoot, { tips: ".tip" });
      PebsLeeren.anbinden(this.shadowRoot); // ✕ zum Leeren in allen Eingabe- und Suchfeldern
      PebsAz.anbinden(this.shadowRoot); // Auswahllisten von A bis Z
      PebsAktualisieren.anbinden(this.shadowRoot); // animierter Aktualisieren-Knopf
      this._jahr = null;
      this._ag = "alle";
      this._offen = new Set(); // aufgeklappt: z:<ag>:<monat>, l:<ag>:<jahr>, a:<ag> (Einstellungen des Arbeitgebers)
      this._form = null; // { art: korrektur | ag | einst, id, werte }
      this._einst = false;
      this.shadowRoot.addEventListener("click", (e) => this._klick(e));
      this.shadowRoot.addEventListener("change", (e) => this._aenderung(e));
      this.shadowRoot.addEventListener("input", (e) => this._aenderung(e));
    }

    // Rückmeldung beim Speichern (Knopf blinkt, dann ✓ oder ✗)
    get _sp() {
      if (!this.__sp) this.__sp = new PebsSpeichern(this.shadowRoot);
      return this.__sp;
    }

    setConfig(c) {
      this._c = { titel: "Gehaltsabrechnungen", ...(c || {}) };
      this._darstellen();
    }

    static getStubConfig() {
      return {};
    }

    getCardSize() {
      return 12;
    }

    getGridOptions() {
      return { columns: "full", rows: "auto", min_columns: 6 };
    }

    set hass(h) {
      const erst = !this._hass;
      this._hass = h;
      if (PebsWeitergeben.claudeNeu(this, h) && !erst && this._d) this._darstellen();
      if (erst) {
        this._laden();
        this._abonnieren();
      } else if (!this._abo) {
        const s = h.states?.["sensor.pebs_gehaltsabrechnungen"]?.last_updated;
        if (s && s !== this._sensorStand) {
          this._sensorStand = s;
          this._neu();
        }
      }
    }

    connectedCallback() {
      if (!this._ortHoerer) this._ortHoerer = () => setTimeout(() => this._sprungLesen(), 0);
      window.addEventListener("location-changed", this._ortHoerer);
      window.addEventListener("popstate", this._ortHoerer);
      this._sprungLesen();
      if (this._hass && !this._abo) this._abonnieren();
    }

    disconnectedCallback() {
      if (this._ortHoerer) {
        window.removeEventListener("location-changed", this._ortHoerer);
        window.removeEventListener("popstate", this._ortHoerer);
      }
      if (this._abo) {
        this._abo.then((weg) => weg && weg()).catch(() => {});
        this._abo = null;
      }
    }

    _abonnieren() {
      if (this._abo || !this._hass?.connection?.subscribeMessage || !this.isConnected) return;
      this._abo = this._hass.connection.subscribeMessage(() => this._neu(), { type: `${DOMAIN}/abonnieren` });
      this._abo.catch(() => { this._abo = null; });
    }

    _neu() {
      clearTimeout(this._neuTimer);
      this._neuTimer = setTimeout(() => this._laden(true), 800);
    }

    async _dienst(dienst, daten = {}) {
      const r = await this._hass.callWS({ type: "call_service", domain: DOMAIN, service: dienst, service_data: daten, return_response: true });
      return r && r.response;
    }

    async _laden(hintergrund = false) {
      if (!this._hass) return;
      if (!this._hass.services?.[DOMAIN]?.daten) {
        this._fehler = "Die Integration „peBs Gehaltsabrechnungen“ ist nicht eingerichtet (Einstellungen › Geräte & Dienste).";
        this._darstellen();
        return;
      }
      try {
        this._d = await this._dienst("daten");
        this._fehler = null;
      } catch (e) {
        const text = String(e?.message || e?.code || e);
        this._fehler = /unauthori/i.test(text) || e?.code === "unauthorized"
          ? "Gehaltsdaten – nur für Administratoren freigegeben."
          : `Daten nicht lesbar: ${text}`;
      }
      if (this._d && !this._jahr) this._jahr = this._standardJahr();
      if (!hintergrund) this._sprungLesen(false);
      if (hintergrund && this._beschaeftigt()) {
        this._nachholen(true);
        return;
      }
      this._darstellen();
    }

    _standardJahr() {
      const jahre = this._jahre();
      const jetzt = String(new Date().getFullYear());
      // im Januar und Februar zuerst das Vorjahr (Lohnsteuerbescheinigung, Steuererklärung)
      if (new Date().getMonth() < 2 && jahre.includes(String(Number(jetzt) - 1))) return String(Number(jetzt) - 1);
      return jahre.includes(jetzt) ? jetzt : jahre[0] || jetzt;
    }

    _nachholen(start = false) {
      if (start) this._wartet = true;
      clearTimeout(this._nachholTimer);
      if (!this._wartet) return;
      if (this._beschaeftigt()) {
        this._nachholTimer = setTimeout(() => this._nachholen(), 2000);
        return;
      }
      this._wartet = false;
      this._darstellen();
    }

    _auswahl() {
      const s = this.shadowRoot.getSelection ? this.shadowRoot.getSelection() : document.getSelection();
      if (!s || s.type !== "Range" || !String(s).trim()) return null;
      const n = s.anchorNode;
      return !n || this.shadowRoot.contains(n) || n === this ? s : null;
    }

    _beschaeftigt() {
      const aktiv = this.shadowRoot.activeElement;
      return !!(this._auswahl() || this._mk.belegt() || (aktiv && ["INPUT", "SELECT", "TEXTAREA"].includes(aktiv.tagName)));
    }

    _meldung(text, fehler = false) {
      const el = this.shadowRoot.querySelector(".meldung");
      if (!el) return;
      el.textContent = text;
      el.style.display = text ? "block" : "none";
      el.style.color = fehler ? ROT : "";
      clearTimeout(this._meldungTimer);
      if (text) this._meldungTimer = setTimeout(() => { el.style.display = "none"; }, fehler ? 9000 : 5000);
    }

    // Sprung aus anderen Karten: ?pebs_gehalt=2026 oder ?pebs_gehalt=2026-03
    _sprungLesen(zeichnen = true) {
      const roh = (new URLSearchParams(location.search).get(PARAM) || "").trim();
      const liste = roh.match(/^(lstb|sv)-([\w:]{1,30})$/); // ab 1.14.0: Zeile in den Lohnsteuerbescheinigungen bzw. SV-Meldungen
      const wert = liste ? roh : roh.slice(0, 7);
      const schluessel = wert ? location.pathname + location.search : "";
      if (!schluessel || schluessel === this._sprungZuletzt || !this._d) return;
      this._sprungZuletzt = schluessel;
      if (liste) {
        const key = `${liste[1] === "lstb" ? "lb" : "sv"}:${liste[2]}`;
        this._offen.add(key);
        this._scrollZu = key;
        this._scrollOben = true;
      } else if (/^\d{4}(-\d{2})?$/.test(wert)) {
        this._jahr = wert.slice(0, 4);
        if (wert.length === 7) {
          for (const z of this._d.zeilen || []) if (z.monat === wert) this._offen.add(`z:${z.ag}:${z.monat}`);
          this._scrollZu = wert;
          this._scrollOben = true; // Sprung aus einer anderen Karte
        }
      }
      if (zeichnen) this._darstellen();
    }

    // ------------------------------------------------------------------ Ereignisse
    _klick(e) {
      const a = e.target.closest("[data-aktion]");
      if (!a) return;
      if (!a.matches("button, a, input, select, label") && (e.detail > 1 || this._auswahl())) return;
      const [art, wert, extra] = a.dataset.aktion.split("|");
      if (a.tagName === "A" && art !== "paperless") return;
      e.stopPropagation();
      if (a.tagName === "A") e.preventDefault();
      this[`_a_${art}`]?.(wert, extra, a);
    }

    _aenderung(e) {
      const el = e.target;
      if (el.dataset.f && this._form) {
        this._form.werte[el.dataset.f] = el.type === "checkbox" ? el.checked : el.value;
      }
    }

    // ------------------------------------------------------------------ Daten
    _arbeitgeber() {
      const filter = (this._c?.arbeitgeber || []).map((x) => String(x).toLowerCase());
      return (this._d?.arbeitgeber || []).filter((a) => !filter.length || filter.includes(a.key) || filter.includes(String(a.name).toLowerCase()));
    }

    _jahre() {
      const keys = new Set(this._arbeitgeber().map((a) => a.key));
      const jahre = new Set((this._d?.zeilen || []).filter((z) => keys.has(z.ag) && !NICHT_ERWARTET.includes(z.status)).map((z) => z.monat.slice(0, 4)));
      for (const a of this._arbeitgeber()) for (const j of Object.keys(this._d?.summen?.[a.key] || {})) jahre.add(j);
      return [...jahre].sort().reverse();
    }

    _zeilen(ag, jahr) {
      return (this._d?.zeilen || []).filter((z) => z.ag === ag && z.monat.startsWith(jahr)).sort((a, b) => a.monat.localeCompare(b.monat));
    }

    _agName(key) {
      return (this._d?.arbeitgeber || []).find((a) => a.key === key)?.name || key;
    }

    // ab 1.22: „Wessen Abrechnungen sind das?“ steht im peBs Assistenten – hier nur die Marke mit Sprung dorthin
    _personFragen(a) {
      return !a.person && !a.person_egal && !a.aus && !!(a.anzahl || a.lstb) && this._assistentDa() &&
        !!this._hass?.services?.[DOMAIN]?.assistent_entscheiden;
    }

    _assistentDa() {
      return !!window.pebsAssistent?.da?.(this._hass);
    }

    // ------------------------------------------------------------------ Darstellen
    // ab 1.19.0: Die Einstellungen stehen im blauen Bereich hinter dem Zahnrad über der Karte (Baustein PebsLeiste) –
    // this._einst liest und setzt, ob er offen ist.
    get _einst() { return PebsLeiste.offen(this, "einst"); }
    set _einst(auf) { PebsLeiste.oeffnen(this, "einst", !!auf, false); }
    pebsEinstellungenPlatz() { return PebsLeiste.platz(this); }
    get pebsVersion() { return VERSION; } // steht rechts in der Kopfzeile des grünen und des blauen Bereichs

    _darstellen() {
      if (this._mk.halten(() => this._darstellen())) return;
      const root = this.shadowRoot;
      if (!this._c) return;
      if (this._fehler && !this._d) {
        root.innerHTML = `<style>${STIL}</style><ha-card><div class="lade fehlertext">${esc(this._fehler)}</div></ha-card>`;
        return;
      }
      if (!this._d) {
        root.innerHTML = `<style>${STIL}</style><ha-card><div class="lade">Gehaltsabrechnungen werden geladen …</div></ha-card>`;
        return;
      }
      const aktiv = root.activeElement;
      const fokus = aktiv?.dataset?.f ? { sel: `[data-f="${aktiv.dataset.f}"]`, a: aktiv.selectionStart, b: aktiv.selectionEnd } : null;
      let inhalt = "";
      try {
        this._plTeile = []; /* ab 1.19.0: Erklärungen sammeln, sie stehen hinter dem Fragezeichen */ inhalt = this._inhaltHtml();
      } catch (e) {
        inhalt = `<div class="fehlertext">Darstellung fehlgeschlagen: ${esc(e.message)}</div>`;
      }
      const st = this._d.stand || {};
      const pl = this._d.paperless || {};
      PebsFeld.einsetzen(root, `<style>${STIL}</style><ha-card>
        <div class="kopf"><ha-icon icon="mdi:cash-check"></ha-icon><div class="t">${esc(this._c.titel)}
          <div class="stand">${st.zeit ? pebsStand(st.zeit) : "noch nicht gelesen"}${ok(pl.abrechnungen) ? ` · ${pl.abrechnungen} Abrechnungen` : ""}${st.laeuft ? " · wird gelesen …" : ""}</div></div>
          ${this._assistentDa() ? `<button class="rund" data-aktion="hochladen" title="Gehaltsabrechnung hochladen (im peBs Assistenten)" aria-label="Hochladen"><ha-icon icon="mdi:file-upload-outline"></ha-icon></button>` : ""}
          <button class="rund" data-aktion="aktualisieren" data-pebs-ak="${st.laeuft ? "laeuft" : ""}" data-pebs-ak-text="Wird gelesen …|Gelesen|Nicht gelesen" title="Paperless und Kontoauszüge jetzt neu lesen" aria-label="Aktualisieren"><ha-icon icon="mdi:refresh"></ha-icon></button>
        </div>
        <div class="meldung" style="display:none"></div>
        <div class="inhalt">${inhalt}</div>
        <div class="tip"></div>
      </ha-card>`, fokus?.sel);
      // ab 1.19.0: Fragezeichen (Erklärungen) und Zahnrad (Einstellungen) über der Karte
      const plHilfe = this._plTeile || [];
      this._plTeile = null;
      PebsLeiste.zeichnen(this, {
        hilfe: () => [["Zu dieser Karte", plHilfe.filter(([k]) => k !== "allgemein").map((x) => x[1]).join("")], ["Allgemein", this._hilfeAllgemein()]],
        einst: () => { this._plTeile = []; try { const html = this._einstHtml(); this._plEinstHilfe = this._plTeile.map((x) => x[1]).join(""); return html; } finally { this._plTeile = null; } },
        einstHilfe: () => this._plEinstHilfe || "",
        neu: () => this._darstellen(),
      });
      if (fokus) {
        const el = root.querySelector(fokus.sel);
        if (el) {
          PebsFeld.setzen(root, el, fokus.a, fokus.b);
        }
      }
      if (this._scrollZu) {
        const ziel = root.querySelector(`[data-anker="${CSS.escape(this._scrollZu)}"], .sv-z[data-key="${CSS.escape(this._scrollZu)}"]`);
        const oben = !!this._scrollOben;
        this._scrollZu = "";
        this._scrollOben = false;
        requestAnimationFrame(() => PebsPosition.zeigen(ziel, { oben, ganz: true }));
      }
    }

    _inhaltHtml() {
      const teile = [this._hilfeAllgemein()];
      teile.push(this._hinweiseHtml());
      const ags = this._arbeitgeber();
      const sv = this._svListe();
      const lstb = this._lstbListe();
      if (!ags.length) {
        const pl = this._d.paperless || {};
        teile.push(`<div class="leer">${pl.da === false ? "Paperless-ngx ist in Home Assistant nicht eingerichtet." : pl.da ? "In Paperless ist noch keine Gehaltsabrechnung – Dokumenttyp „Gehaltsabrechnung“ (oder ein ähnlicher Name) bzw. ein Titel wie „Gehaltsabrechnung März 2026“." : "Die Abrechnungen werden gerade gelesen …"}</div>`);
        if (this._assistentDa()) teile.push(`<div class="knoepfe" style="justify-content:center"><button class="k haupt" data-aktion="hochladen"><ha-icon icon="mdi:file-upload-outline"></ha-icon>Gehaltsabrechnung hochladen</button></div>`);
        teile.push(this._lstbListeHtml(lstb), this._svHtml(sv));
        return teile.join("");
      }
      const jahre = this._jahre();
      if (!jahre.includes(this._jahr)) this._jahr = this._standardJahr();
      const zeigen = ags.filter((a) => !a.aus || this._ag === a.key);
      const imJahr = zeigen.filter((a) => this._zeilen(a.key, this._jahr).some((z) => !NICHT_ERWARTET.includes(z.status)) || this._d.summen?.[a.key]?.[this._jahr]);
      const agChips = imJahr.length > 1 || (this._ag !== "alle")
        ? `<div class="chips"><button class="${this._ag === "alle" ? "an" : ""}" data-aktion="ag|alle">Alle</button>${imJahr.map((a) => `<button class="${this._ag === a.key ? "an" : ""}" data-aktion="ag|${esc(a.key)}">${esc(a.name)}</button>`).join("")}</div>` : "";
      teile.push(`<div class="leiste"><div class="chips">${jahre.map((j) => {
        const fehlt = zeigen.reduce((n, a) => n + (this._d.summen?.[a.key]?.[j]?.fehlt || 0), 0);
        return `<button class="${this._jahr === j ? "an" : ""}" data-aktion="jahr|${j}">${j}${fehlt ? ` <span class="zahl">${fehlt}</span>` : ""}${PebsWeitergeben.claudeZahl(this, PebsWeitergeben.claudeAnzahl(this, HERKUNFT, `gehalt:jahr:${this._ag}:${j}`))}</button>`;
      }).join("")}</div>${agChips}${lstb.length || sv.length ? `<div class="chips">${lstb.length ? `<button data-aktion="listeZeigen|lstb" title="Zur Liste der Lohnsteuerbescheinigungen weiter unten"><ha-icon icon="mdi:file-percent-outline" style="--mdc-icon-size:15px"></ha-icon>Lohnsteuer (${lstb.length})</button>` : ""}${sv.length ? `<button data-aktion="listeZeigen|sv" title="Zur Liste der Meldebescheinigungen weiter unten"><ha-icon icon="mdi:shield-account-outline" style="--mdc-icon-size:15px"></ha-icon>SV-Meldungen (${sv.length})</button>` : ""}</div>` : ""}</div>`);
      const auswahl = this._ag === "alle" ? imJahr : imJahr.filter((a) => a.key === this._ag);
      teile.push(this._ueberblickHtml(auswahl));
      for (const a of auswahl) teile.push(this._agHtml(a));
      if (!auswahl.length) teile.push(`<div class="leer">Für ${esc(this._jahr)} gibt es keine Abrechnungen.</div>`);
      if (this._ag === "alle") teile.push(this._inaktivHtml(zeigen, imJahr));
      teile.push(this._ohneMonatHtml());
      teile.push(this._lstbListeHtml(lstb), this._svHtml(sv));
      return teile.join("");
    }

    // ------------------------------------------------------------------ Hinweise
    _hinweiseHtml() {
      const d = this._d;
      const aus = [];
      const offen = d.offen || {};
      const pa = this._assistentDa();
      const fehltZeilen = (d.zeilen || []).filter((z) => z.status === "fehlt" && !this._agAus(z.ag));
      if (offen.fehlt) {
        const liste = fehltZeilen.slice(-6).reverse().map((z) => `${monatL(z.monat)}${this._arbeitgeber().length > 1 ? ` (${this._agName(z.ag)})` : ""}`);
        const lstb = Math.max(0, offen.fehlt - fehltZeilen.length);
        aus.push(`<div class="hinweis fehlt"><ha-icon icon="mdi:file-alert-outline"></ha-icon><div><div class="t">${offen.fehlt} ${offen.fehlt === 1 ? "Abrechnung fehlt" : "Abrechnungen fehlen"}</div>
          <div class="klein">${esc(liste.join(", "))}${fehltZeilen.length > 6 ? " …" : ""}${lstb ? `${liste.length ? " · " : ""}${lstb} Lohnsteuerbescheinigung${lstb === 1 ? "" : "en"}` : ""}. ${pa ? "Hochladen oder „gibt es nicht“ (z. B. Elternzeit) geht gesammelt im peBs Assistenten unter „Zu entscheiden“." : "Bitte in Paperless ablegen."}</div>
          ${pa ? `<div class="knoepfe"><button class="k haupt" data-aktion="zumAssistenten|fehlt"><ha-icon icon="mdi:open-in-app"></ha-icon>Im Assistenten erledigen</button><button class="k" data-aktion="hochladen"><ha-icon icon="mdi:file-upload-outline"></ha-icon>Hochladen</button></div>` : ""}</div></div>`);
      }
      if (offen.pruefen) {
        aus.push(`<div class="hinweis pruefen"><ha-icon icon="mdi:file-search-outline"></ha-icon><div><div class="t">${offen.pruefen} ${offen.pruefen === 1 ? "Punkt" : "Punkte"} zu prüfen</div>
          <div class="klein">Zwei Abrechnungen in einem Monat, geschätzter Monat, nicht lesbare Beträge, abweichende Gutschrift oder Lohnsteuerbescheinigung – ${pa ? "entschieden wird im peBs Assistenten." : "korrigieren geht unten in der Zeile („Korrigieren“)."}</div>
          ${pa ? `<div class="knoepfe"><button class="k haupt" data-aktion="zumAssistenten|pruefen"><ha-icon icon="mdi:open-in-app"></ha-icon>Im Assistenten prüfen</button></div>` : ""}</div></div>`);
      }
      const le = d.lesen || {};
      const liest = (le.angefragt || 0) + (le.laeuft || 0);
      if (le.da && (le.vorschlaege || liest)) {
        const teile = [];
        if (le.vorschlaege) teile.push(`${le.vorschlaege} ${le.vorschlaege === 1 ? "Vorschlag" : "Vorschläge"} zum Bestätigen`);
        if (liest) teile.push(`${liest} ${liest === 1 ? "Scan" : "Scans"} in Arbeit`);
        aus.push(`<div class="hinweis"><ha-icon icon="mdi:text-recognition"></ha-icon><div><div class="t">Claude liest Scans</div>
          <div class="klein">${teile.join(" · ")}. ${le.vorschlaege ? "Im peBs Assistenten unter „Zu entscheiden“ steht bei jedem Scan, was Claude gelesen hat – mit dem Dokument vergleichen, dann „Übernehmen“ oder „Ändern“." : "Die Werte kommen als Vorschlag in den peBs Assistenten unter „Zu entscheiden“; bis du sie übernimmst, zählt nur, was gelesen ist."}</div>
          ${le.vorschlaege && pa ? `<div class="knoepfe"><button class="k haupt" data-aktion="zumAssistenten|pruefen"><ha-icon icon="mdi:open-in-app"></ha-icon>Vorschläge prüfen</button></div>` : ""}</div></div>`);
      }
      for (const h of d.hinweise || []) {
        if (this._agAus(h.ag)) continue;
        aus.push(`<div class="hinweis"><ha-icon icon="mdi:information-outline"></ha-icon><div>${esc(h.text)}${h.monat ? ` <button class="k mini" data-aktion="zeige|${esc(h.monat)}">Ansehen</button>` : ""}</div></div>`);
      }
      const fremde = d.fremde || [];
      if (fremde.length) {
        aus.push(`<div class="hinweis"><ha-icon icon="mdi:bank-transfer-in"></ha-icon><div><details class="fremde"><summary><span class="t">Gehaltseingänge ohne Abrechnung in Paperless: ${fremde.length} ${fremde.length === 1 ? "Absender" : "Absender"}</span></summary>
          <div class="klein">Gutschriften der Kategorie Lohn/Gehalt im Konto, zu denen keine Abrechnung passt – etwa ein weiteres Gehalt im Haushalt oder ein Arbeitgeber, dessen Abrechnungen noch nicht in Paperless sind:</div>
          <ul class="klein">${fremde.map((f) => `<li><b>${esc(f.name)}</b> – ${f.anzahl} Gutschrift${f.anzahl === 1 ? "" : "en"}, ${f.erste === f.letzte ? esc(monatL(f.erste)) : `${esc(monatL(f.erste))} bis ${esc(monatL(f.letzte))}`}</li>`).join("")}</ul>
          ${this._assistentDa() ? `<div class="knoepfe"><button class="k" data-aktion="hochladen"><ha-icon icon="mdi:file-upload-outline"></ha-icon>Abrechnungen hochladen</button></div>` : ""}</details></div></div>`);
      }
      const st = d.stand || {};
      for (const f of st.fehler || []) aus.push(`<div class="hinweis fehler"><ha-icon icon="mdi:alert-outline"></ha-icon><div>${esc(f)}</div></div>`);
      if ((d.paperless || {}).offen) aus.push(`<div class="hinweis"><ha-icon icon="mdi:progress-clock"></ha-icon><div>Noch ${d.paperless.offen} Dokumente zu lesen – geht gleich weiter.</div></div>`);
      return aus.join("");
    }

    _agAus(key) {
      return !!(this._d?.arbeitgeber || []).find((a) => a.key === key)?.aus;
    }

    // ------------------------------------------------------------------ Überblick des Jahres
    _summe(auswahl) {
      if (this._ag === "alle" && auswahl.length > 1) return this._d.gesamt?.[this._jahr] || null;
      return auswahl.length ? this._d.summen?.[auswahl[0].key]?.[this._jahr] || null : null;
    }

    _ueberblickHtml(auswahl) {
      const s = this._summe(auswahl);
      if (!s) return "";
      const w = s.werte || {};
      const brutto = ok(w.brutto) ? w.brutto : w.steuer_brutto;
      const monate = s.monate || 0;
      const erwartet = monate + (s.fehlt || 0);
      const kachel = (l, wert, sub = "", klasse = "") => `<div class="kpi ${klasse}"><div class="l">${l}</div><div class="w">${wert}</div>${sub ? `<div class="s">${sub}</div>` : ""}</div>`;
      const titel = this._ag === "alle" && auswahl.length > 1 ? `Gehalt ${this._jahr} (alle)` : `Gehalt ${this._jahr} – ${auswahl[0]?.name || ""}`;
      const text = PebsWeitergeben.text(titel, ...this._d.felder.filter((f) => ok(w[f.key])).map((f) => `${f.name}: ${eur(w[f.key])}`),
        ok(w.steuern) ? `Steuern zusammen: ${eur(w.steuern)}` : "", ok(w.sozial) ? `Sozialabgaben zusammen: ${eur(w.sozial)}` : "",
        `Monate mit Abrechnung: ${monate}${s.fehlt ? ` (${s.fehlt} fehlen)` : ""}`);
      return `<div class="kpis">
          ${kachel("Brutto", eur(brutto, 0), ok(w.brutto) ? "Gesamt-Brutto" : ok(w.steuer_brutto) ? "Steuer-Brutto" : "")}
          ${kachel("Netto", eur(ok(w.netto) ? w.netto : w.auszahlung, 0), ok(w.auszahlung) && ok(w.netto) && Math.abs(w.auszahlung - w.netto) > 0.5 ? `Auszahlung ${eur(w.auszahlung, 0)}` : monate ? `Ø ${eur((ok(w.netto) ? w.netto : w.auszahlung || 0) / monate, 0)} je Monat` : "")}
          ${kachel("Steuern", eur(w.steuern, 0), "Lohnsteuer, Soli, Kirchensteuer")}
          ${kachel("Sozialabgaben", eur(w.sozial, 0), "KV, RV, AV, PV")}
          ${kachel("Abrechnungen", `${monate}${erwartet ? ` von ${erwartet}` : ""}`, s.fehlt ? `${s.fehlt} ${s.fehlt === 1 ? "fehlt" : "fehlen"}` : s.kommt ? `${s.kommt} ${s.kommt === 1 ? "kommt" : "kommen"} noch` : "vollständig", s.fehlt ? "rot" : erwartet && !s.kommt ? "gruen" : "")}
        </div>
        ${PebsWeitergeben.knoepfe(this, { id: `gehalt:jahr:${this._ag}:${this._jahr}`, titel, text, quelle: HERKUNFT, tags: ["Finanzen"] }, { kompakt: true })}`;
    }

    // ------------------------------------------------------------------ Ein Arbeitgeber im Jahr
    _agHtml(a) {
      const zeilen = this._zeilen(a.key, this._jahr).filter((z) => !["vorher", "nachher"].includes(z.status) || z.dokumente?.length);
      const s = this._d.summen?.[a.key]?.[this._jahr] || {};
      const seit = a.seit || a.beginn || a.erste;
      const zeitraum = [seit ? `seit ${monatL(seit)}` : "", a.ende ? `bis ${monatL(a.ende)}` : a.ende_vermutet ? `zuletzt ${monatL(a.ende_vermutet)}` : ""].filter(Boolean).join(" · ");
      const kopfzeile = `<div class="zeile kopfz"><span>Monat</span><span></span><span class="z">Brutto</span><span class="z c-s">Steuern</span><span class="z c-v">Sozialabg.</span><span class="z c-n">Netto</span><span class="z">Auszahlung</span><span></span></div>`;
      const w = s.werte || {};
      const summe = zeilen.length ? `<div class="zeile summe"><span>Σ</span><span></span><span class="z">${eur(ok(w.brutto) ? w.brutto : w.steuer_brutto, 0)}</span><span class="z c-s">${eur(w.steuern, 0)}</span><span class="z c-v">${eur(w.sozial, 0)}</span><span class="z c-n">${eur(w.netto, 0)}</span><span class="z">${eur(w.auszahlung, 0)}</span><span></span></div>` : "";
      return `<div class="ag ${a.aus ? "aus" : ""}">
        <div class="ag-kopf"><span class="n">${esc(a.name)}</span>${a.person ? `<span class="marke blau"${a.person_auto ? ` title="Selbst von den Dokumenten gelesen – ändern im Zahnrad des Arbeitgebers"` : ""}>${esc(a.person)}</span>` : this._personFragen(a) ? `<button class="marke" style="border:0;cursor:pointer;font:inherit;color:var(--warning-color,#e08a00)" title="Im Persönlichen Assistenten eintragen, wessen Abrechnungen das sind" data-aktion="zumAssistenten|person|p:${esc(a.key)}"><ha-icon icon="mdi:account-question-outline" style="--mdc-icon-size:14px"></ha-icon> Für wen?</button>` : ""}${this._deaktiviert(a) ? `<span class="marke">deaktiviert</span>` : ""}<span class="u">${esc(zeitraum)}</span>${(a.bank || []).length && (a.bank.length > 1 || a.bank[0] !== a.name) ? `<span class="u">· Gutschrift von ${esc(a.bank.join(", "))}</span>` : ""}${this._aktivKnopf(a)}</div>
        ${this._deaktFormHtml(a)}
        ${this._unklarNotiz(a)}${a.unklar ? "" : this._kontoNotiz(a)}
        <div class="tabelle">${kopfzeile}${this._mitPausen(zeilen).map((z) => (z.pause ? this._pauseHtml(z) : this._zeileHtml(z))).join("")}${summe}</div>
        ${this._lstbHtml(a, s.lstb)}
      </div>`;
    }

    // ------------------------------------------------------------------ Deaktivieren und Pausen (ab 1.9)
    _jetztM() {
      return String(this._d?.heute || new Date().toISOString()).slice(0, 7);
    }

    _deaktiviert(a) {
      return !!a.ende && a.ende < this._jetztM();
    }

    _aktivKnopf(a, klasse = "rechts", ort = "jahr") {
      if (a.unklar) return "";
      return a.ende
        ? `<button class="k mini ${klasse}" data-aktion="aktiv|${esc(a.key)}|${ort}" title="Arbeitest du wieder dort? Ab dann werden die Abrechnungen wieder erwartet."><ha-icon icon="mdi:briefcase-check-outline"></ha-icon>Wieder aktivieren</button>`
        : `<button class="k mini ${klasse}" data-aktion="deakt|${esc(a.key)}|${ort}" title="Arbeitest du dort nicht mehr? Danach wird nichts mehr erwartet."><ha-icon icon="mdi:briefcase-off-outline"></ha-icon>Deaktivieren</button>`;
    }

    // Aufeinanderfolgende Pausenmonate ohne Dokument werden eine Zeile
    _mitPausen(zeilen) {
      const aus = [];
      for (const z of zeilen) {
        const letzte = aus[aus.length - 1];
        if (z.status === "pause" && !z.dokumente?.length) {
          if (letzte?.pause && monatPlus(letzte.bis, 1) === z.monat) letzte.bis = z.monat;
          else aus.push({ pause: true, von: z.monat, bis: z.monat });
        } else aus.push(z);
      }
      return aus;
    }

    _pauseHtml(p) {
      const st = STATUS.pause;
      const text = p.von === p.bis ? "pausiert – keine Abrechnung erwartet" : `pausiert bis ${MONATE_L[Number(p.bis.slice(5, 7)) - 1]} – keine Abrechnung erwartet`;
      return `<div class="zeile s-pause" title="Pause: ${esc(zeitraumL(p.von, p.bis))}"><span class="m">${monatK(p.von)}</span><ha-icon icon="${st.icon}" style="color:${st.farbe}"></ha-icon><span class="lang">${esc(text)}</span><span></span></div>`;
    }

    // Vorschläge für den letzten Monat: letzte Abrechnung, letzte Gutschrift, Vormonat
    _deaktVorschlaege(a) {
      const v = [];
      if (a.letzte) v.push([a.letzte, "letzte Abrechnung"]);
      if (a.gutschrift_bis && a.gutschrift_bis !== a.letzte) v.push([a.gutschrift_bis, "letzte Gutschrift"]);
      const vormonat = monatPlus(this._jetztM(), -1);
      if (!v.some(([m]) => m >= vormonat)) v.push([vormonat, "letzter Monat"]);
      return v.sort((x, y) => x[0].localeCompare(y[0]));
    }

    _deaktFormHtml(a, ort = "jahr") {
      const f = this._form;
      if (!f || f.id !== a.key || !["deakt", "aktiv"].includes(f.art) || (f.ort || "jahr") !== ort) return "";
      const k = esc(a.key);
      const monat = esc(f.werte.monat || "");
      if (f.art === "aktiv") {
        return `<div class="form" data-key="${esc(`d:${a.key}`)}"><h4><ha-icon icon="mdi:briefcase-check-outline"></ha-icon>${esc(a.name)} wieder aktivieren</h4>
          <div class="feld"><label><span>Wieder dort ab (JJJJ-MM)</span><input data-f="monat" value="${monat}" inputmode="numeric" placeholder="${esc(this._jetztM())}"></label></div>
          <div class="klein">Ab diesem Monat werden die Abrechnungen wieder erwartet. Die Zeit nach ${esc(monatL(a.ende))} bis dahin zählt als <b>Pause</b> – dort fehlt nichts.</div>
          <div class="knoepfe"><button class="k haupt" data-aktion="aktivSpeichern|${k}"><ha-icon icon="mdi:briefcase-check-outline"></ha-icon>Wieder aktivieren</button><button class="k" data-aktion="formWeg"><ha-icon icon="mdi:close"></ha-icon>Abbrechen</button></div>
        </div>`;
      }
      const chips = this._deaktVorschlaege(a).map(([m, text]) => `<button class="k mini ${f.werte.monat === m ? "haupt" : ""}" data-aktion="deaktMonat|${k}|${m}">${esc(monatL(m))} · ${esc(text)}</button>`).join("");
      return `<div class="form" data-key="${esc(`d:${a.key}`)}"><h4><ha-icon icon="mdi:briefcase-off-outline"></ha-icon>${esc(a.name)} deaktivieren</h4>
        <div class="klein">In welchem Monat hast du zuletzt dort gearbeitet?</div>
        <div class="knoepfe">${chips}</div>
        <div class="feld"><label><span>Letzter Monat (JJJJ-MM)</span><input data-f="monat" value="${monat}" inputmode="numeric" placeholder="JJJJ-MM"></label></div>
        <div class="klein">Danach wird nichts mehr erwartet: keine fehlenden Abrechnungen, keine Erinnerungen im peBs Assistenten, keine Lohnsteuerbescheinigung für die Jahre danach. Alles bis dahin bleibt samt Summen – fehlt davor eine Abrechnung, bleibt sie als fehlend stehen. Arbeitest du wieder dort, tippst du auf „Wieder aktivieren“; die Zeit dazwischen zählt dann als Pause.</div>
        <div class="knoepfe"><button class="k haupt" data-aktion="deaktSpeichern|${k}"><ha-icon icon="mdi:briefcase-off-outline"></ha-icon>Deaktivieren</button><button class="k" data-aktion="formWeg"><ha-icon icon="mdi:close"></ha-icon>Abbrechen</button></div>
        <div class="klein" style="margin-top:8px">Oder ganz <b>ausblenden</b>: Dann wird auch nichts Früheres geprüft, und der Arbeitgeber zählt nicht in den Summen – etwa ein Gehalt, um das du dich nicht kümmern willst.</div>
        <div class="knoepfe"><button class="k" data-aktion="ausblenden|${k}"><ha-icon icon="mdi:eye-off-outline"></ha-icon>Ausblenden</button></div>
      </div>`;
    }

    // Deaktivierte Arbeitgeber in den Jahren nach ihrem Ende: eine Zeile zum Wiederfinden
    _inaktivHtml(zeigen, imJahr) {
      const drin = new Set(imJahr.map((a) => a.key));
      const liste = zeigen.filter((a) => a.ende && !a.aus && !a.unklar && !drin.has(a.key) && a.ende.slice(0, 4) < this._jahr);
      if (!liste.length) return "";
      return `<div class="inaktiv">${liste.map((a) => `<div class="inaktiv-z"><ha-icon icon="mdi:briefcase-off-outline"></ha-icon><span><b>${esc(a.name)}</b> · deaktiviert, zuletzt ${esc(monatL(a.ende))}</span>${this._aktivKnopf(a)}</div>${this._deaktFormHtml(a)}`).join("")}</div>`;
    }

    _unklarNotiz(a) {
      if (!a.unklar) return "";
      const namen = (a.unklar || []).map((x) => `„${esc(x.name)}“`).join(" oder ");
      return `<div class="hinweis" style="margin:0 12px 6px"><ha-icon icon="mdi:office-building-marker-outline" style="color:${ORANGE}"></ha-icon><div>
        <div>In Paperless steht nur „${esc(a.paperless_name || "Arbeitgeber")}“ – die Gehaltseingänge im Konto kommen aber von ${namen}. Zu welchem gehören diese Dokumente? Bis zur Zuordnung werden hier keine Monate erwartet.</div>
        <div class="knoepfe">${this._assistentDa() ? `<button class="k haupt" data-aktion="zumAssistenten|pruefen"><ha-icon icon="mdi:open-in-app"></ha-icon>Im Assistenten zuordnen</button>` : ""}<span class="klein">oder Zeile antippen › Korrigieren › Arbeitgeber</span></div></div></div>`;
    }

    _kontoNotiz(a) {
      const k = this._d.konto || {};
      if (!k.da || k.aus || a.key === "ohne" || a.konto_gefunden) return "";
      return `<div class="klein" style="padding:0 12px 4px">Konto: ${a.suchwort ? `keine Gutschrift mit „${esc(a.suchwort)}“ gefunden` : "kein Suchwort"} – anderes Konto, oder das Suchwort im Zahnrad ändern.</div>`;
    }

    _zeileHtml(z) {
      const key = `z:${z.ag}:${z.monat}`;
      const auf = this._offen.has(key);
      const st = STATUS[z.status] || STATUS.da;
      const w = z.werte || {};
      const k = z.konto ? KONTO[z.konto.status] : null;
      const kontoIcon = k ? `<ha-icon icon="${k.icon}" style="color:${k.farbe}" title="${esc(k.text)}"></ha-icon>` : "<span></span>";
      const docs = z.dokumente || [];
      const chips = [];
      if (docs.filter((d) => d.zaehlt).length > 1) chips.push(["+SZ", "mit Sonderzahlung"]);
      else if (docs.some((d) => d.art === "korrektur" && d.zaehlt)) chips.push(["Korr.", "Korrektur ersetzt die Abrechnung"]);
      if (z.zustand === "mehrdeutig") chips.push(["2×?", "zwei verschiedene Abrechnungen – Entscheidung im Assistenten"]);
      if (docs.some((d) => (d.hand || []).length || d.monat_quelle === "hand")) chips.push(["✎", "von Hand korrigiert"]);
      const monat = `<span class="m">${monatK(z.monat)}${chips.length ? `<small title="${esc(chips.map((c) => c[1]).join(" · "))}">${esc(chips.map((c) => c[0]).join(" "))}</small>` : ""}</span>`;
      let mitte;
      if (z.status === "da") {
        mitte = `<span class="z">${eur(ok(w.brutto) ? w.brutto : w.steuer_brutto)}</span><span class="z c-s">${eur(w.steuern)}</span><span class="z c-v">${eur(w.sozial)}</span><span class="z c-n">${eur(w.netto)}</span><span class="z">${eur(ok(w.auszahlung) ? w.auszahlung : w.netto)}</span>`;
      } else {
        let text = st.text;
        if (z.status === "kommt") text = `kommt noch – spätestens ${datum(this._plusTage(monatEnde(z.monat), this._d.nachfrist || 20))} sollte sie da sein`;
        if (z.status === "fehlt" && z.konto?.status === "gutschrift") text = `fehlt – Gutschrift am ${datum(z.konto.datum)} über ${eur(z.konto.betrag)}`;
        if (z.status === "ohne") text = "gibt es nicht (so eingetragen)";
        mitte = `<span class="lang">${esc(text)}${z.status === "fehlt" && this._assistentDa() ? ` <button class="k mini" data-aktion="hochladen|${z.monat}|${esc(z.ag)}"><ha-icon icon="mdi:file-upload-outline"></ha-icon>Hochladen</button>` : ""}</span>`;
      }
      return `<div class="zeile s-${z.status} ${auf ? "auf" : ""}" data-aktion="auf|${esc(key)}" data-anker="${z.monat}" title="${esc(monatL(z.monat))}">
          ${monat}<ha-icon icon="${st.icon}" style="color:${st.farbe}"></ha-icon>${mitte}${kontoIcon}</div>
        ${auf ? this._detailsHtml(z) : ""}`;
    }

    _plusTage(iso, n) {
      const d = new Date(`${iso}T12:00:00`);
      d.setDate(d.getDate() + n);
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    }

    _detailsHtml(z) {
      const teile = [];
      const k = z.konto;
      if (z.status === "fehlt") {
        teile.push(`<div>Für ${esc(monatL(z.monat))} ist keine Gehaltsabrechnung in Paperless${k?.status === "gutschrift" ? ` – auf dem Konto kam am ${esc(datum(k.datum))} aber eine Gutschrift über ${esc(eur(k.betrag))}` : ""}. Hochladen geht über den peBs Assistenten; gibt es für den Monat keine (Elternzeit, unbezahlter Urlaub), sagst du es dort unter „Zu entscheiden“.</div>
          ${this._assistentDa() ? `<div class="knoepfe"><button class="k haupt" data-aktion="hochladen|${z.monat}|${esc(z.ag)}"><ha-icon icon="mdi:file-upload-outline"></ha-icon>Hochladen</button><button class="k" data-aktion="zumAssistenten|fehlt|f:${esc(z.ag)}:${z.monat}"><ha-icon icon="mdi:open-in-app"></ha-icon>Im Assistenten</button></div>` : ""}`);
      }
      if (z.status === "kommt") teile.push(`<div>Die Abrechnung für ${esc(monatL(z.monat))} ist noch nicht fällig – sie zählt als fehlend erst ${this._d.nachfrist || 20} Tage nach Monatsende.</div>`);
      if (z.status === "ohne") teile.push(`<div>Für diesen Monat erwartest du keine Abrechnung. Zurücknehmen geht im peBs Assistenten unter „Zu entscheiden“ › „Fehlende Gehaltsabrechnungen“ (Verworfenes) oder in den Einstellungen des Arbeitgebers.</div>`);
      if (k && z.status === "da") {
        const kk = KONTO[k.status];
        let text = kk.text;
        if (k.status === "ok") text = `Gutschrift am ${datum(k.datum)} über ${eur(k.betrag)} – passt.`;
        if (["abweichung", "quittiert"].includes(k.status)) text = `Gutschrift am ${datum(k.datum)} über ${eur(k.betrag)}, laut Abrechnung ${eur(k.erwartet)} (${k.diff > 0 ? "+" : ""}${eur(k.diff)})${k.status === "quittiert" ? " – als „passt so“ bestätigt" : ""}.`;
        if (k.status === "teil") text = `Nur ein Teil gefunden: ${eur(k.betrag)} am ${datum(k.datum)}, erwartet ${eur(k.erwartet)}.`;
        if (k.status === "keine") text = `Keine passende Gutschrift gefunden (erwartet ${eur(k.erwartet)}) – anderes Konto, oder das Suchwort passt nicht.`;
        teile.push(`<div class="kz"><ha-icon icon="${kk.icon}" style="color:${kk.farbe};--mdc-icon-size:16px"></ha-icon> ${esc(text)}</div>`);
      }
      for (const d of z.dokumente || []) teile.push(this._dokHtml(d, z));
      // ab 1.11.0 (peBs-Verbund): was die anderen peBs-Integrationen zu Abrechnung und Gutschrift wissen
      if ((z.bezuege || []).length) teile.push(PebsVerbund.html(this, { herkunft: DOMAIN, id: `z:${z.ag}:${z.monat}`, bezuege: z.bezuege }));
      return `<div class="details" data-key="${esc(`z:${z.ag}:${z.monat}`)}">${teile.join("")}</div>`;
    }

    _dokHtml(d, z) {
      const w = d.werte || {};
      const hand = new Set(d.hand || []);
      const art = d.art || "regulaer";
      const artMarke = { regulaer: "", sonder: `<span class="marke blau">Sonderzahlung</span>`, korrektur: `<span class="marke orange">Korrektur</span>`, ignorieren: `<span class="marke">zählt nicht</span>` }[art] || "";
      const status = d.zaehlt ? `<span class="marke gruen">zählt</span>` : `<span class="marke">${esc(d.grund || "zählt nicht")}</span>`;
      const felder = this._d.felder.filter((f) => ok(w[f.key]) || hand.has(f.key));
      const steuern = ["lohnsteuer", "soli", "kirchensteuer"].filter((f) => ok(w[f])).reduce((s, f) => s + w[f], 0);
      const sozial = ["kv", "rv", "av", "pv"].filter((f) => ok(w[f])).reduce((s, f) => s + w[f], 0);
      const kontoMarke = `<ha-icon icon="mdi:bank-check" title="Auszahlung per Kontoabgleich bestätigt" style="--mdc-icon-size:14px;color:${GRUEN};margin-left:4px"></ha-icon>`;
      const werte = felder.map((f) => `<div class="${hand.has(f.key) ? "hand" : ""}"><span>${esc(f.name)}${f.key === "auszahlung" && d.auszahlung_konto && !hand.has(f.key) ? kontoMarke : ""}</span><span>${eur(w[f.key])}</span></div>`).join("")
        + (steuern ? `<div class="summe"><span>Steuern zusammen</span><span>${eur(steuern)}</span></div>` : "")
        + (sozial ? `<div class="summe"><span>Sozialabgaben zusammen</span><span>${eur(sozial)}</span></div>` : "");
      const jahr = d.jahr && typeof d.jahr === "object" ? Object.entries(d.jahr).filter(([, v]) => ok(v)) : [];
      const jahrHtml = jahr.length ? `<div class="klein" style="margin-top:4px">Jahreswerte auf der Abrechnung: ${jahr.map(([f, v]) => `${esc(this._d.felder.find((x) => x.key === f)?.name || f)} ${eur(v)}`).join(" · ")}</div>` : "";
      // ab 1.7: „Ignorieren (ohne Beträge)“ im Assistenten – der Monat zählt, nur ohne Beträge
      const leer = !felder.length ? (d.ohne_werte
        ? `<div class="klein">Beträge ignoriert – der Monat zählt ohne Beträge (zurück im peBs Assistenten unter „Verworfen“ › „Wieder fragen“, oder hier Korrigieren).</div>`
        : `<div class="klein" style="color:${ROT}">${d.leer ? "Kein Text in Paperless – Scan ohne Texterkennung oder PDF mit Passwort? Beträge bitte von Hand eintragen (Korrigieren) oder in Paperless die Texterkennung wiederholen. Ein PDF mit Passwort entsperrt der peBs Assistent mit „Entsperren und neu einlesen“ (unter „Zu entscheiden“ › „Dokument anzeigen“), sobald dort das Passwort hinterlegt ist." : "Keine Beträge erkannt – bitte von Hand eintragen (Korrigieren)."}</div>`) : "";
      const form = this._form?.art === "korrektur" && String(this._form.id) === String(d.id) ? this._korrekturFormHtml(d, z) : "";
      return `<div class="dok" data-id="${d.id}">
        <div class="dt"><ha-icon icon="mdi:file-document-outline" style="--mdc-icon-size:16px"></ha-icon>${urlOk(d.url) ? `<a href="${esc(d.url)}" target="_blank" rel="noopener noreferrer">${esc(d.titel || `Dokument ${d.id}`)}</a>` : esc(d.titel || `Dokument ${d.id}`)}${artMarke}${status}</div>
        <div class="klein">${d.datum ? `vom ${esc(datum(d.datum))} · ` : ""}Monat ${esc(QUELLE_MONAT[d.monat_quelle] || "")}${d.korrespondent ? ` · ${esc(d.korrespondent)}` : ""} · Paperless ${d.id}</div>
        ${leer}<div class="werte">${werte}</div>${jahrHtml}
        ${form || `<div class="knoepfe"><button class="k" data-aktion="korrigieren|${d.id}"><ha-icon icon="mdi:pencil-outline"></ha-icon>Korrigieren</button>${urlOk(d.url) ? `<button class="k" data-aktion="paperless|${d.id}"><ha-icon icon="mdi:open-in-new"></ha-icon>In Paperless</button>` : ""}</div>`}
      </div>`;
    }

    _korrekturFormHtml(d, z) {
      const w = this._form.werte;
      const arten = Object.entries(this._d.arten || {});
      const ags = (this._d.arbeitgeber || []).filter((a) => !a.unklar);
      const offenAg = !ags.some((a) => a.key === w.arbeitgeber);
      const hatHand = (d.hand || []).length || d.monat_quelle === "hand" || d.art_hand;
      return `<div class="form"><h4><ha-icon icon="mdi:pencil-outline"></ha-icon>Korrigieren</h4>
        <div class="feld">
          <label><span>Abrechnungsmonat (JJJJ-MM)</span><input data-f="monat" value="${esc(w.monat)}" placeholder="2026-03" inputmode="numeric"></label>
          <label><span>Art</span><select data-pebs-az data-f="art">${arten.map(([k, n]) => `<option value="${k}"${w.art === k ? " selected" : ""}>${esc(n)}</option>`).join("")}</select></label>
          ${ags.length > 1 || (ags.length && offenAg) ? `<label><span>Arbeitgeber</span><select data-pebs-az data-f="arbeitgeber">${offenAg ? `<option value="" selected>– bitte wählen –</option>` : ""}${ags.map((a) => `<option value="${esc(a.key)}"${w.arbeitgeber === a.key ? " selected" : ""}>${esc(a.name)}</option>`).join("")}</select></label>` : ""}
        </div>
        <div class="feld">${this._d.felder.map((f) => `<label><span>${esc(f.name)}</span><input data-f="w_${f.key}" value="${esc(w[`w_${f.key}`])}" inputmode="decimal" placeholder="–"></label>`).join("")}</div>
        <label class="haken"><input type="checkbox" data-f="leeren" ${w.leeren ? "checked" : ""}> Leere Felder heißen „gibt es nicht“ (sonst gilt dort, was gelesen wurde)</label>
        <div class="klein">Was du hier einträgst, gilt statt des Gelesenen – auch wenn Paperless das Dokument später neu liest. Beträge wie auf der Abrechnung, z. B. 1.234,56.</div>
        <div class="knoepfe"><button class="k haupt" data-aktion="korrekturSpeichern|${d.id}"><ha-icon icon="mdi:content-save-outline"></ha-icon>Speichern</button>
          ${hatHand ? `<button class="k" data-aktion="korrekturZurueck|${d.id}"><ha-icon icon="mdi:restore"></ha-icon>Wie gelesen</button>` : ""}
          <button class="k" data-aktion="formWeg"><ha-icon icon="mdi:close"></ha-icon>Abbrechen</button></div>
      </div>`;
    }

    // ------------------------------------------------------------------ Lohnsteuerbescheinigung
    _lstbHtml(a, lv) {
      if (!lv || ["keine"].includes(lv.status)) return "";
      const j = this._jahr;
      const key = `l:${a.key}:${j}`;
      const auf = this._offen.has(key) || lv.status === "abweichung";
      const texte = {
        passt: ["mdi:check-decagram-outline", GRUEN, `Lohnsteuerbescheinigung ${j} passt zur Summe der Abrechnungen.`],
        abweichung: ["mdi:alert-decagram-outline", ORANGE, `Lohnsteuerbescheinigung ${j} weicht von der Summe ab.`],
        gesehen: ["mdi:eye-check-outline", "var(--secondary-text-color)", `Lohnsteuerbescheinigung ${j} weicht ab – als gesehen markiert.`],
        fehlt: ["mdi:file-alert-outline", ROT, `Lohnsteuerbescheinigung ${j} fehlt – sie kommt bis Ende Februar vom Arbeitgeber.`],
        kommt: ["mdi:clock-outline", "var(--secondary-text-color)", `Lohnsteuerbescheinigung ${j} kommt bis Ende Februar ${Number(j) + 1}.`],
        ohne: ["mdi:minus-circle-outline", "var(--secondary-text-color)", `Lohnsteuerbescheinigung ${j}: gibt es nicht (so eingetragen).`],
        nur_bescheinigung: ["mdi:file-document-outline", "var(--secondary-text-color)", `Lohnsteuerbescheinigung ${j} ist da, Abrechnungen für ${j} nicht.`],
        leer: ["mdi:file-question-outline", ORANGE, `Lohnsteuerbescheinigung ${j} ist da, aber nichts darin ließ sich lesen.`],
      };
      const [icon, farbe, text] = texte[lv.status] || texte.leer;
      const tabelle = (lv.vergleich || []).length && auf ? `<table><tr><th>Zeile</th><th class="z">Bescheinigung</th><th class="z">Summe</th><th class="z">Differenz</th></tr>${lv.vergleich.map((v) => `<tr class="${v.abweichung ? "ab" : ""}"><td>${esc(v.name)}${v.aus && !v.name.includes(v.aus) ? `<div class="klein">verglichen mit ${esc(v.aus)}</div>` : ""}</td><td class="z">${eur(v.bescheinigung)}</td><td class="z">${eur(v.summe)}</td><td class="z">${ok(v.diff) ? `${v.diff > 0 ? "+" : ""}${eur(v.diff)}` : "–"}</td></tr>`).join("")}</table>` : "";
      const knoepfe = [];
      if ((lv.vergleich || []).length && lv.status !== "abweichung") knoepfe.push(`<button class="k mini" data-aktion="auf|${esc(key)}">${auf ? "Zuklappen" : "Zahlen zeigen"}</button>`);
      if (urlOk(lv.url)) knoepfe.push(`<button class="k mini" data-aktion="paperlessUrl|${esc(lv.id)}"><ha-icon icon="mdi:open-in-new"></ha-icon>In Paperless</button>`);
      if (lv.id && ["leer", "abweichung", "gesehen", "passt", "nur_bescheinigung"].includes(lv.status)) knoepfe.push(`<button class="k mini" data-aktion="korrigieren|${esc(lv.id)}"><ha-icon icon="mdi:pencil-outline"></ha-icon>${lv.status === "leer" ? "Werte eintragen" : "Korrigieren"}</button>`);
      const lstbDok = (this._d.lstb || []).find((x) => String(x.id) === String(lv.id));
      const lstbForm = lstbDok && this._form?.ort !== "liste" && this._form?.art === "korrektur" && String(this._form.id) === String(lv.id) ? this._lstbFormHtml(lstbDok) : "";
      if (lv.status === "fehlt" && this._assistentDa()) knoepfe.push(`<button class="k mini haupt" data-aktion="hochladen|lstb|${esc(a.key)}"><ha-icon icon="mdi:file-upload-outline"></ha-icon>Hochladen</button>`);
      const hk = (lv.vergleich || []).length ? this._hilfeK(`lstb-${a.key}`, "Was wird verglichen?", [
          "Die Summe aller Abrechnungen des Jahres mit dem Ausdruck der elektronischen Lohnsteuerbescheinigung: Zeile 3 (Bruttoarbeitslohn) mit dem Steuer-Brutto, 4–7 mit Lohnsteuer, Soli und Kirchensteuer, 23a, 25, 26 und 27 mit den Arbeitnehmeranteilen zur Renten-, Kranken-, Pflege- und Arbeitslosenversicherung.",
          "Bis 1 € Unterschied gilt als gleich (Rundung). Weicht etwas ab, fehlt meist eine Abrechnung, eine Korrektur ist nicht da oder ein Betrag wurde falsch gelesen – „Korrigieren“ in der Zeile des Monats.",
          "Für die Steuererklärung (Anlage N) zählen die Werte der Lohnsteuerbescheinigung – ELSTER kann sie auch selbst abrufen.",
        ]) : { knopf: "", text: "" };
      return `<div class="lstb"><div class="kz"><ha-icon icon="${icon}" style="color:${farbe};--mdc-icon-size:18px"></ha-icon><span>${esc(text)}</span>${knoepfe.join("")}${hk.knopf}</div>${hk.text}
        ${tabelle}${lstbForm}
      </div>`;
    }

    _lstbFormHtml(d) {
      const w = this._form.werte;
      const namen = this._d.lstb_namen || {};
      return `<div class="form"><h4><ha-icon icon="mdi:pencil-outline"></ha-icon>Lohnsteuerbescheinigung – Werte</h4>
        <div class="feld"><label><span>Jahr</span><input data-f="jahr" value="${esc(w.jahr)}" inputmode="numeric" placeholder="2025"></label></div>
        <div class="feld">${Object.keys(namen).map((f) => `<label><span>${esc(namen[f])}</span><input data-f="w_${f}" value="${esc(w[`w_${f}`])}" inputmode="decimal" placeholder="–"></label>`).join("")}</div>
        <div class="klein">Die Beträge wie auf dem Ausdruck der elektronischen Lohnsteuerbescheinigung, z. B. 45.678,90 (Zeile 6 und 7 zusammen bei der Kirchensteuer).</div>
        <div class="knoepfe"><button class="k haupt" data-aktion="korrekturSpeichern|${d.id}"><ha-icon icon="mdi:content-save-outline"></ha-icon>Speichern</button>
          ${(d.hand || []).length ? `<button class="k" data-aktion="korrekturZurueck|${d.id}"><ha-icon icon="mdi:restore"></ha-icon>Wie gelesen</button>` : ""}
          <button class="k" data-aktion="formWeg"><ha-icon icon="mdi:close"></ha-icon>Abbrechen</button></div>
      </div>`;
    }

    _ohneMonatHtml() {
      const liste = (this._d.ohne_monat || []).filter((d) => d.art !== "ignorieren");
      if (!liste.length) return "";
      return `<h3><ha-icon icon="mdi:calendar-question"></ha-icon>Ohne Abrechnungsmonat<span class="r">${liste.length}</span></h3>
        <div class="details">${liste.map((d) => this._dokHtml(d, { ag: "", monat: "" })).join("")}</div>`;
    }

    // ------------------------------------------------------------------ Alle Lohnsteuerbescheinigungen als Liste (ab 1.13)
    _lstbListe() {
      const keys = (this._c?.arbeitgeber || []).length ? new Set(this._arbeitgeber().map((a) => a.key)) : null;
      return (this._d?.lstb || []).filter((d) => d.art !== "ignorieren" && (!keys || keys.has(d.ag)))
        .sort((a, b) => (b.jahr || 0) - (a.jahr || 0) || String(b.datum || "").localeCompare(String(a.datum || "")));
    }

    // Vergleich mit den Abrechnungen – nur an der Bescheinigung, die im Jahr zählt
    _lstbVergleich(d) {
      const lv = this._d.summen?.[d.ag]?.[String(d.jahr)]?.lstb;
      if (!lv || String(lv.id) !== String(d.id)) return "";
      return { passt: "passt zur Summe der Abrechnungen", abweichung: "weicht von der Summe der Abrechnungen ab", gesehen: "weicht ab – als gesehen markiert" }[lv.status] || "";
    }

    _lstbListeHtml(liste) {
      if (!liste.length) return "";
      const namen = this._d.lstb_namen || {};
      const text = PebsWeitergeben.text("Lohnsteuerbescheinigungen", ...liste.map((d) => `${d.jahr || "ohne Jahr"} – ${this._agName(d.ag)}: ${Object.keys(namen).filter((f) => ok(d.werte?.[f])).map((f) => `${namen[f]} ${eur(d.werte[f])}`).join(", ") || "Beträge nicht gelesen"}`));
      const luecken = liste.filter((d) => this._lstbFehlt(d).length).length;
      const hk = this._hilfeK("lstbliste", "Was steht in dieser Liste?", [
          "<b>Alle Lohnsteuerbescheinigungen</b> (früher Lohnsteuerkarte; neu in 1.13) aus Paperless über alle Jahre, neueste zuerst. Rechts steht der Bruttoarbeitslohn (Zeile 3). Neue erscheinen von selbst.",
          "<b>Antippen</b> zeigt alle gelesenen Zeilen, das Dokument und ob die Beträge zur Summe deiner Abrechnungen passen. Den Vergleich Zeile für Zeile gibt es weiterhin oben beim Arbeitgeber im jeweiligen Jahr.",
          "<b>Orange</b> heißt: Jahr, Bruttoarbeitslohn oder Lohnsteuer ließen sich nicht lesen (meist ein Scan). Über „Werte eintragen“ ergänzt du sie.",
        ]);
      return `<h3 data-anker="lstb"><ha-icon icon="mdi:file-percent-outline"></ha-icon>Lohnsteuerbescheinigungen<span class="r">${liste.length} – alle Jahre${luecken ? ` · ${luecken} unvollständig` : ""}</span>${hk.knopf}</h3>${hk.text}
        <div class="sv">${liste.map((d) => this._lstbZeileHtml(d)).join("")}</div>
        ${PebsWeitergeben.knoepfe(this, { id: "gehalt:lstb", titel: "Lohnsteuerbescheinigungen", text, quelle: HERKUNFT, tags: ["Finanzen"] }, { kompakt: true })}`;
    }

    _lstbFehlt(d) {
      return [["Jahr", d.jahr], ["Bruttoarbeitslohn", ok(d.werte?.brutto)], ["Lohnsteuer", ok(d.werte?.lohnsteuer)]].filter(([, da]) => !da).map(([n]) => n);
    }

    _lstbZeileHtml(d) {
      const key = `lb:${d.id}`;
      const auf = this._offen.has(key);
      const fehlt = this._lstbFehlt(d);
      const vergleich = this._lstbVergleich(d);
      const w = d.werte || {};
      const namen = this._d.lstb_namen || {};
      const form = this._form?.art === "korrektur" && this._form.ort === "liste" && String(this._form.id) === String(d.id);
      const details = auf ? `<div class="details" data-key="${esc(`${key}:d`)}">
          ${fehlt.length ? `<div style="color:${ORANGE}">${d.leer ? "Kein Text in Paperless." : `Nicht gelesen: ${esc(fehlt.join(", "))}.`} Bitte vom Dokument über „Werte eintragen“ ergänzen.</div>` : ""}
          <div class="werte">${Object.keys(namen).filter((f) => ok(w[f])).map((f) => `<div class="${(d.hand || []).includes(f) ? "hand" : ""}"><span>${esc(namen[f])}</span><span>${eur(w[f])}</span></div>`).join("")}</div>
          ${vergleich ? `<div>${esc(vergleich[0].toUpperCase() + vergleich.slice(1))}.</div>` : ""}
          <div class="klein">${esc(d.titel || `Dokument ${d.id}`)}${d.datum ? ` · vom ${esc(datum(d.datum))}` : ""} · Paperless ${d.id}</div>
          ${form ? this._lstbFormHtml(d) : `<div class="knoepfe">${urlOk(d.url) ? `<button class="k" data-aktion="paperlessUrl|${d.id}"><ha-icon icon="mdi:open-in-new"></ha-icon>In Paperless</button>` : ""}<button class="k" data-aktion="korrigieren|${d.id}|liste"><ha-icon icon="mdi:pencil-outline"></ha-icon>${fehlt.length ? "Werte eintragen" : "Korrigieren"}</button></div>`}
          ${PebsVerbund.html(this, { herkunft: DOMAIN, id: key, bezuege: [`paperless:${d.id}`] })}</div>` : "";
      return `<div class="sv-z ${auf ? "auf" : ""}" data-aktion="auf|${esc(key)}" data-key="${esc(key)}">
          <ha-icon icon="${fehlt.length ? "mdi:alert-circle-outline" : "mdi:check-circle"}" style="color:${fehlt.length ? ORANGE : GRUEN}" title="${fehlt.length ? `nicht gelesen: ${esc(fehlt.join(", "))}` : "gelesen"}"></ha-icon>
          <span class="b"><b>${esc(d.jahr || "Jahr unklar")} · Lohnsteuerbescheinigung</b>${(d.hand || []).length ? ` <span class="marke blau">✎</span>` : ""}
            <div class="klein">${esc(this._agName(d.ag))}${ok(w.lohnsteuer) ? ` · Lohnsteuer ${eur(w.lohnsteuer)}` : ""}</div></span>
          <span class="z">${eur(w.brutto)}</span></div>${details}`;
    }

    // ------------------------------------------------------------------ Meldebescheinigungen zur Sozialversicherung (ab 1.12)
    _svListe() {
      const alle = this._d?.sv || [];
      if (!(this._c?.arbeitgeber || []).length) return alle;
      const keys = new Set(this._arbeitgeber().map((a) => a.key));
      return alle.filter((m) => keys.has(m.ag));
    }

    _svZeitraum(m) {
      if (m.von && m.bis) return `${datum(m.von)} – ${datum(m.bis)}`;
      return m.von ? `ab ${datum(m.von)}` : m.bis ? `bis ${datum(m.bis)}` : "Zeitraum nicht gelesen";
    }

    _svHtml(liste) {
      if (!liste.length) return "";
      const text = PebsWeitergeben.text("Meldungen zur Sozialversicherung", ...liste.map((m) => `${this._svZeitraum(m)}: ${m.grund_name || "Meldung"} – ${m.name}${ok(m.entgelt) ? ` – ${eur(m.entgelt, m.entgelt % 1 ? 2 : 0)}` : ""}`));
      const unvollstaendig = liste.filter((m) => (m.fehlt || []).length).length;
      const hk = this._hilfeK("sv", "Was sind diese Meldungen?", [
          "<b>Meldebescheinigungen zur Sozialversicherung</b> (neu in 1.12): Der Arbeitgeber meldet der Krankenkasse und damit der Rentenversicherung, wie lange du beschäftigt warst und wie viel du verdient hast – jedes Jahr als Jahresmeldung, dazu bei Beginn und Ende. Danach richtet sich deine Rente. Mit dem Versicherungsverlauf der Rentenversicherung vergleichen und aufbewahren.",
          "<b>Woher:</b> aus Paperless, Dokumenttyp oder Titel „Meldebescheinigung Sozialversicherung“, „Jahresmeldung Sozialversicherung“ oder ähnlich. Neue erscheinen von selbst. Stehen mehrere Meldungen in einem Dokument (z. B. Abmeldung und Jahresmeldung), bekommt jede ihre Zeile.",
          "<b>Doppelt abgelegt?</b> Dieselbe Meldung in mehreren Dokumenten steht nur einmal da, mit „2× abgelegt“. Aufgeklappt siehst du beide Dokumente.",
          "<b>Entgelt</b> ist das gemeldete beitragspflichtige Entgelt in vollen Euro. Es kann vom Brutto der Abrechnungen abweichen (Beitragsbemessungsgrenze, beitragsfreie Teile) und zählt nicht in den Jahressummen.",
          "<b>Korrigieren:</b> Ließ sich ein Scan nicht ganz lesen, steht die Zeile orange da. Antippen und „Korrigieren“ – leere Felder heißen „wie gelesen“.",
        ]);
      return `<h3 data-anker="sv"><ha-icon icon="mdi:shield-account-outline"></ha-icon>Meldungen zur Sozialversicherung<span class="r">${liste.length} – alle Jahre${unvollstaendig ? ` · ${unvollstaendig} unvollständig` : ""}</span>${hk.knopf}</h3>${hk.text}
        <div class="sv">${liste.map((m) => this._svZeileHtml(m)).join("")}</div>
        ${PebsWeitergeben.knoepfe(this, { id: "gehalt:sv", titel: "Meldungen zur Sozialversicherung", text, quelle: HERKUNFT, tags: ["Finanzen"] }, { kompakt: true })}`;
    }

    _svZeileHtml(m) {
      const key = `sv:${m.id}`;
      const auf = this._offen.has(key);
      const luecke = (m.fehlt || []).length;
      const docs = m.dokumente || [];
      const jahr = (m.bis || m.von || "").slice(0, 4);
      return `<div class="sv-z ${auf ? "auf" : ""}" data-aktion="auf|${esc(key)}" data-key="${esc(key)}">
          <ha-icon icon="${luecke ? "mdi:alert-circle-outline" : "mdi:check-circle"}" style="color:${luecke ? ORANGE : GRUEN}" title="${luecke ? `nicht gelesen: ${esc(m.fehlt.join(", "))}` : "vollständig gelesen"}"></ha-icon>
          <span class="b"><b>${esc([jahr, m.grund_name || "Meldung"].filter(Boolean).join(" · "))}</b>${docs.length > 1 ? ` <span class="marke">${docs.length}× abgelegt</span>` : ""}${docs.some((d) => d.hand) ? ` <span class="marke blau">✎</span>` : ""}
            <div class="klein">${esc(m.name)} · ${esc(this._svZeitraum(m))}</div></span>
          <span class="z">${ok(m.entgelt) ? eur(m.entgelt, m.entgelt % 1 ? 2 : 0) : "–"}</span></div>
        ${auf ? this._svDetailsHtml(m, key) : ""}`;
    }

    _svDetailsHtml(m, key) {
      const paar = (l, w) => (w ? `<div><span>${l}</span><span style="white-space:normal;text-align:right">${esc(w)}</span></div>` : "");
      const docs = m.dokumente || [];
      return `<div class="details" data-key="${esc(`${key}:d`)}">
        ${(m.fehlt || []).length ? `<div style="color:${ORANGE}">${m.leer ? "Kein Text in Paperless." : `Nicht gelesen: ${esc(m.fehlt.join(", "))}.`} Bitte mit dem Dokument vergleichen und über „Korrigieren“ eintragen.</div>` : ""}
        <div class="werte">${paar("Grund der Abgabe", m.grund ? `${m.grund} – ${m.grund_name}` : "")}${paar("Arbeitgeber", m.name)}${paar("Zeitraum", this._svZeitraum(m))}${paar("Gemeldetes Entgelt", ok(m.entgelt) ? eur(m.entgelt, m.entgelt % 1 ? 2 : 0) : "")}${paar("Einzugsstelle", m.kasse)}${paar("Datum der Meldung", m.gesendet ? datum(m.gesendet) : "")}</div>
        ${docs.map((d) => this._svDokHtml(m, d)).join("")}
        ${PebsVerbund.html(this, { herkunft: DOMAIN, id: key, bezuege: [...new Set(docs.map((d) => `paperless:${d.id}`))] })}</div>`;
    }

    _svDokHtml(m, d) {
      const nr = `${d.id}:${d.nr}`;
      const f = this._form?.art === "sv" && this._form.id === nr ? this._form.werte : null;
      const gruende = Object.entries(this._d.sv_gruende || {});
      const form = f ? `<div class="form" data-key="${esc(`svf:${nr}`)}"><h4><ha-icon icon="mdi:pencil-outline"></ha-icon>Meldung korrigieren</h4>
          <div class="feld">
            <label class="breit"><span>Grund der Abgabe</span><select data-pebs-az data-f="grund"><option value="">– wie gelesen –</option>${gruende.map(([k, n]) => `<option value="${esc(k)}"${f.grund === k ? " selected" : ""}>${esc(k)} – ${esc(n)}</option>`).join("")}</select></label>
            <label><span>Von</span><input type="date" data-f="von" value="${esc(f.von)}"></label>
            <label><span>Bis</span><input type="date" data-f="bis" value="${esc(f.bis)}"></label>
            <label><span>Gemeldetes Entgelt (€)</span><input data-f="entgelt" value="${esc(f.entgelt)}" inputmode="decimal" placeholder="z. B. 38.500,00"></label>
          </div>
          <div class="klein">Was du einträgst, gilt statt des Gelesenen. Leere Felder heißen „wie gelesen“.</div>
          <div class="knoepfe"><button class="k haupt" data-aktion="svSpeichern|${d.id}|${d.nr}"><ha-icon icon="mdi:content-save-outline"></ha-icon>Speichern</button>
            ${d.hand ? `<button class="k" data-aktion="svZurueck|${d.id}|${d.nr}"><ha-icon icon="mdi:restore"></ha-icon>Wie gelesen</button>` : ""}
            <button class="k" data-aktion="formWeg"><ha-icon icon="mdi:close"></ha-icon>Abbrechen</button></div></div>`
        : `<div class="knoepfe">${urlOk(d.url) ? `<button class="k" data-aktion="svPaperless|${d.id}"><ha-icon icon="mdi:open-in-new"></ha-icon>In Paperless</button>` : ""}<button class="k" data-aktion="svKorrigieren|${d.id}|${d.nr}"><ha-icon icon="mdi:pencil-outline"></ha-icon>Korrigieren</button></div>`;
      return `<div class="dok" data-id="${esc(nr)}"><div class="dt"><ha-icon icon="mdi:file-document-outline" style="--mdc-icon-size:16px"></ha-icon>${esc(d.titel || `Dokument ${d.id}`)}</div>
        <div class="klein">${d.datum ? `vom ${esc(datum(d.datum))} · ` : ""}Paperless ${d.id}</div>${form}</div>`;
    }

    _svFinden(id, nr) {
      return (this._d.sv || []).find((m) => (m.dokumente || []).some((d) => String(d.id) === String(id) && (nr === undefined || String(d.nr) === String(nr))));
    }

    _a_listeZeigen(liste) {
      PebsPosition.zeigen(this.shadowRoot.querySelector(`[data-anker="${liste === "lstb" ? "lstb" : "sv"}"]`), { oben: true });
    }

    _a_svPaperless(id) {
      const d = this._svFinden(id)?.dokumente.find((x) => String(x.id) === String(id));
      if (d && urlOk(d.url)) window.open(d.url, "_blank", "noopener");
    }

    _a_svKorrigieren(id, nr) {
      const m = this._svFinden(id, nr);
      if (!m) return;
      const werte = { grund: m.grund || "", von: m.von || "", bis: m.bis || "", entgelt: ok(m.entgelt) ? zahlF(m.entgelt) : "" };
      this._form = { art: "sv", id: `${id}:${nr}`, werte, vorher: { ...werte } };
      this._darstellen();
    }

    async _a_svSpeichern(id, nr, knopf) {
      const f = this._form;
      if (f?.art !== "sv" || f.id !== `${id}:${nr}`) return null;
      const meldung = { nr: Number(nr) };
      for (const k of Object.keys(f.vorher)) if (String(f.werte[k] ?? "").trim() !== f.vorher[k]) meldung[k] = String(f.werte[k] ?? "").trim();
      if (Object.keys(meldung).length === 1) return this._a_formWeg();
      if (meldung.entgelt && Number.isNaN(zahlLesen(meldung.entgelt))) return this._sp.speichern(knopf, async () => "Entgelt: bitte eine Zahl, z. B. 38.500.");
      return this._svMerken(knopf, id, nr, meldung);
    }

    async _a_svZurueck(id, nr, knopf) {
      return this._svMerken(knopf, id, nr, { nr: Number(nr), grund: "", von: "", bis: "", entgelt: "" });
    }

    // Nach dem Speichern kann die Zeile eine andere Kennung haben (gleiche Meldungen werden eine) – dann diese aufklappen
    async _svMerken(knopf, id, nr, meldung) {
      const r = await this._speichern(knopf, "korrektur", { paperless_id: Number(id), meldung }, () => { this._form = null; });
      const m = this._svFinden(id, nr);
      if (m && !this._offen.has(`sv:${m.id}`)) {
        this._offen.add(`sv:${m.id}`);
        this._darstellen();
      }
      return r;
    }

    // ------------------------------------------------------------------ Einstellungen (Zahnrad)
    _einstHtml() {
      const e = this._d.einstellungen || {};
      const f = this._form?.art === "einst" ? this._form.werte : null;
      const w = f || { nur_admins: e.nur_admins, konto: e.konto, claude_lesen: e.claude_lesen !== false, pruefen_ab: e.pruefen_ab || "", typen: (e.typen || []).join(", "), typen_lstb: (e.typen_lstb || []).join(", ") };
      const pl = this._d.paperless || {};
      const le = this._d.lesen || {};
      const typen = (pl.typen || []).map((t) => `${t.name} (${t.anzahl}${t.art === "lstb" ? ", Bescheinigung" : t.art === "sv" ? ", SV-Meldung" : ""})`).join(", ");
      const kt = this._d.konto || {};
      return `<div class="einst">
        <h4><ha-icon icon="mdi:tune-variant"></ha-icon>Allgemein</h4>
        <label class="haken"><input type="checkbox" data-f="nur_admins" ${w.nur_admins ? "checked" : ""} data-aktion="einstForm"> Nur Administratoren sehen die Gehaltsdaten (empfohlen)</label>
        <label class="haken"><input type="checkbox" data-f="konto" ${w.konto ? "checked" : ""} data-aktion="einstForm"> Gutschriften mit peBs Kontoauszüge abgleichen</label>
        <label class="haken"><input type="checkbox" data-f="claude_lesen" ${w.claude_lesen ? "checked" : ""} data-aktion="einstForm"> Scans, die sich nicht lesen lassen, von Claude lesen lassen (Werte als Vorschlag)${le.da === false ? " – braucht peBs Assistent ab 1.48.0" : ""}</label>
        <div class="feld">
          <label><span>Fehlende Monate melden ab Jahr</span><input data-f="pruefen_ab" value="${esc(w.pruefen_ab)}" placeholder="leer = ab der ersten Abrechnung" inputmode="numeric" data-aktion="einstForm"></label>
          <label class="breit"><span>Weitere Dokumenttypen in Paperless, die Gehaltsabrechnungen sind (mit Komma)</span><input data-f="typen" value="${esc(w.typen)}" placeholder="z. B. Lohnzettel, Monatsabrechnung" data-aktion="einstForm"></label>
          <label class="breit"><span>Weitere Dokumenttypen für Lohnsteuerbescheinigungen</span><input data-f="typen_lstb" value="${esc(w.typen_lstb)}" placeholder="z. B. Jahresbescheinigung" data-aktion="einstForm"></label>
        </div>
        <div class="knoepfe"><button class="k haupt" data-aktion="einstSpeichern"><ha-icon icon="mdi:content-save-outline"></ha-icon>Speichern</button></div>
        <div class="klein" style="margin-top:6px">Gelesen werden: ${typen ? esc(typen) : "noch kein passender Dokumenttyp gefunden"} – dazu Dokumente ohne Typ, deren Titel nach Gehaltsabrechnung, Lohnsteuerbescheinigung oder Meldebescheinigung zur Sozialversicherung klingt.
          ${kt.aus ? "Kontoabgleich aus." : kt.da ? `Konto: ${kt.gutschriften || 0} Gutschriften gefunden, ${kt.zugeordnet || 0} passen genau.` : "peBs Kontoauszüge ist nicht da – ohne Kontoabgleich."}</div>
        <h4><ha-icon icon="mdi:office-building-outline"></ha-icon>Arbeitgeber</h4>
        ${(this._d.arbeitgeber || []).filter((a) => !a.unklar).map((a) => this._agEinstHtml(a)).join("")}
        ${this._hilfe("einst", "Was bedeuten die Einstellungen?", [
          "<b>Nur Administratoren</b>: Gehaltsdaten sehen und ändern nur Benutzer mit Administratorrechten – für alle anderen meldet die Karte „nur für Administratoren“. Der Sensor zeigt nur die Zahl der fehlenden Abrechnungen, keine Beträge.",
          "<b>Beginn und Ende</b> je Arbeitgeber legen fest, welche Monate erwartet werden. Ohne Beginn zählt die erste Abrechnung in Paperless. Kommt drei fällige Monate lang weder Abrechnung noch Gutschrift, fragt der Assistent, ob die Beschäftigung beendet ist. Ein Ende heißt <b>deaktiviert</b>: Danach wird nichts mehr erwartet – schneller geht es mit „Deaktivieren“ oben am Arbeitgeber (neu in 1.9).",
          "<b>Pausen</b> (neu in 1.9): Zeiten, in denen du dort nicht gearbeitet hast (z. B. Saisonarbeit, Auszeit ohne Abrechnung) – in diesen Monaten wird nichts erwartet, und die Rückfrage „Beschäftigung beendet?“ zählt sie nicht mit. Pausen entstehen beim „Wieder aktivieren“ aus der Zeit zwischen Ende und neuem Beginn, oder du trägst sie mit „Pause von/bis“ ein und speicherst; „entfernen“ nimmt eine zurück. Reicht eine Pause bis an das Ende, endete die Beschäftigung schon vor der Pause.",
          "<b>Suchwort fürs Konto</b>: Damit werden die Gutschriften in peBs Kontoauszüge gefunden (Vorschlag: das längste Wort des Namens). <b>Zahltag</b> „im Voraus“ z. B. für Beamte – sonst kommt das Gehalt zum Monatsende oder danach.",
          "<b>Zusammenfassen</b>: dieselbe Firma unter zwei Namen in Paperless (z. B. nach einer Umfirmierung) – die Abrechnungen zählen dann zusammen.",
          "<b>Ausblenden</b>: Arbeitgeber wird nicht geprüft und zählt nicht in den Summen (z. B. ein alter Minijob).",
          "<b>Claude liest Scans</b> (neu in 1.4.0, Standard an): Gehaltsabrechnungen und Lohnsteuerbescheinigungen, deren Werte die Texterkennung nicht lesen konnte, gibt die Integration an den peBs Assistenten (ab 1.48.0). Claude sieht sich die Seiten als Bilder an und schlägt die Werte vor – übernommen wird erst, wenn du bestätigst. Jedes Dokument geht dafür nur einmal an Claude; aus = nur noch über den Knopf „Claude lesen lassen“ am Eintrag.",
        ])}
      </div>`;
    }

    _agEinstHtml(a) {
      const key = `a:${a.key}`;
      const auf = this._offen.has(key);
      const f = this._form?.art === "ag" && this._form.id === a.key ? this._form.werte : null;
      const pausen = a.pausen || [];
      const kopf = `<div class="zeile" style="grid-template-columns:minmax(0,1fr) auto" data-aktion="agAuf|${esc(a.key)}"><span><b>${esc(a.name)}</b>${a.person ? ` · ${esc(a.person)}` : ""}<div class="klein">${a.anzahl} Abrechnungen${a.erste ? ` · ${esc(monatL(a.erste))} – ${esc(monatL(a.letzte))}` : ""}${a.ende ? ` · ${this._deaktiviert(a) ? "deaktiviert, " : ""}bis ${esc(monatL(a.ende))}` : ""}${pausen.length ? ` · ${pausen.length} ${pausen.length === 1 ? "Pause" : "Pausen"}` : ""}${a.aus ? " · ausgeblendet" : ""}${a.gleich ? ` · zusammengefasst mit ${esc(this._agName(a.gleich))}` : ""}</div></span><ha-icon icon="mdi:chevron-${auf ? "up" : "down"}"></ha-icon></div>`;
      if (!auf) return kopf;
      const w = f || { name: a.name === a.paperless_name ? "" : a.name, person: a.person_auto ? "" : a.person || "", beginn: a.beginn || "", ende: a.ende || "", suchwort: a.suchwort_eigen ? a.suchwort : "", zahlung: a.zahlung || "ende", gleich: a.gleich || "", aus: !!a.aus, weiter: !!a.weiter, pause_von: "", pause_bis: "" };
      const andere = (this._d.arbeitgeber || []).filter((x) => x.key !== a.key);
      return `${kopf}<div class="form" data-key="${esc(key)}">
        <div class="feld">
          <label><span>Name (leer = aus Paperless)</span><input data-f="name" value="${esc(w.name)}" placeholder="${esc(a.paperless_name || "")}" data-aktion="agForm|${esc(a.key)}"></label>
          <label><span>Person</span><input data-f="person" value="${esc(w.person)}" placeholder="${a.person_auto ? `${esc(a.person)} (selbst gelesen)` : "für wen"}" data-aktion="agForm|${esc(a.key)}"></label>
          <label><span>Beginn (JJJJ-MM)</span><input data-f="beginn" value="${esc(w.beginn)}" placeholder="${esc(a.seit || a.erste || "erste Abrechnung")}" data-aktion="agForm|${esc(a.key)}"></label>
          <label><span>Ende (JJJJ-MM)</span><input data-f="ende" value="${esc(w.ende)}" placeholder="läuft noch" data-aktion="agForm|${esc(a.key)}"></label>
          <label><span>Suchwort fürs Konto</span><input data-f="suchwort" value="${esc(w.suchwort)}" placeholder="${esc(a.suchwort || "")}" data-aktion="agForm|${esc(a.key)}"></label>
          <label><span>Zahltag</span><select data-f="zahlung" data-aktion="agForm|${esc(a.key)}"><option value="ende"${w.zahlung !== "voraus" ? " selected" : ""}>zum Monatsende oder danach</option><option value="voraus"${w.zahlung === "voraus" ? " selected" : ""}>im Voraus (z. B. Beamte)</option></select></label>
          ${andere.length ? `<label><span>Zusammenfassen mit</span><select data-pebs-az data-f="gleich" data-aktion="agForm|${esc(a.key)}"><option value="">–</option>${andere.map((x) => `<option value="${esc(x.key)}"${w.gleich === x.key ? " selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>` : ""}
        </div>
        <label class="haken"><input type="checkbox" data-f="aus" ${w.aus ? "checked" : ""} data-aktion="agForm|${esc(a.key)}"> Ausblenden (nicht prüfen, nicht in den Summen)</label>
        <label class="haken"><input type="checkbox" data-f="weiter" ${w.weiter ? "checked" : ""} data-aktion="agForm|${esc(a.key)}"> Läuft weiter (nicht als beendet vermuten)</label>
        ${(a.ohne || []).length ? `<div class="klein">Ohne Abrechnung: ${a.ohne.map((m) => `${esc(monatL(m))} <button class="k mini" data-aktion="ohneWeg|${esc(a.key)}|${m}">doch erwarten</button>`).join(" ")}</div>` : ""}
        <div class="klein" style="margin-top:6px"><b>Pausen</b> – Zeit ohne Arbeit dort, nichts wird erwartet${pausen.length ? ": " : " (noch keine)."}${pausen.map((p) => `${esc(zeitraumL(p.von, p.bis))} <button class="k mini" data-aktion="pauseWeg|${esc(a.key)}|${esc(p.von)}">entfernen</button>`).join(" ")}</div>
        <div class="feld">
          <label><span>Pause von (JJJJ-MM)</span><input data-f="pause_von" value="${esc(w.pause_von || "")}" placeholder="z. B. 2026-01" inputmode="numeric" data-aktion="agForm|${esc(a.key)}"></label>
          <label><span>Pause bis (JJJJ-MM)</span><input data-f="pause_bis" value="${esc(w.pause_bis || "")}" placeholder="z. B. 2026-03" inputmode="numeric" data-aktion="agForm|${esc(a.key)}"></label>
        </div>
        <div class="knoepfe"><button class="k haupt" data-aktion="agSpeichern|${esc(a.key)}"><ha-icon icon="mdi:content-save-outline"></ha-icon>Speichern</button>${a.unklar ? "" : this._aktivKnopf(a, "", "einst")}</div>
        ${this._deaktFormHtml(a, "einst")}
      </div>`;
    }

    // ------------------------------------------------------------------ Erklärungen
    /* Kleines Fragezeichen am Abschnitt (ab 1.20.0, Wunsch des Nutzers vom 31.12.2026, gleich in allen peBs-Karten mit
       Abschnitts-Erklärungen): Die Erklärung eines einzelnen Abschnitts steht nicht oben hinter dem großen Fragezeichen,
       sondern hinter einem kleinen grünen Fragezeichen rechts in der Überschrift des Abschnitts. Liefert { knopf, text }:
       knopf gehört in die Überschrift, text direkt darunter. Tippen öffnet und schließt ohne Neuzeichnen; was offen ist,
       bleibt beim Neuzeichnen offen (_hkOffen). */
    _hilfeK(key, titel, punkte, nachsatz = "") {
      const liste = (punkte || []).filter(Boolean);
      if (!liste.length && !nachsatz) return { knopf: "", text: "" };
      if (!this._hkOffen) {
        this._hkOffen = new Set();
        (this.shadowRoot || this).addEventListener("click", (ev) => {
          const b = ev.target && ev.target.closest ? ev.target.closest("[data-hk]") : null;
          if (!b) return;
          ev.preventDefault();
          ev.stopPropagation();
          const k = b.dataset.hk, auf = !this._hkOffen.has(k), wurzel = this.shadowRoot || this;
          if (auf) this._hkOffen.add(k); else this._hkOffen.delete(k);
          wurzel.querySelectorAll(".hk-knopf").forEach((x) => {
            if (x.dataset.hk !== k) return;
            x.classList.toggle("an", auf);
            x.setAttribute("aria-expanded", String(auf));
            const i = x.querySelector("ha-icon");
            if (i) i.setAttribute("icon", auf ? "mdi:help-circle" : "mdi:help-circle-outline");
          });
          wurzel.querySelectorAll(".hk-text").forEach((x) => { if (x.dataset.hkText === k) x.hidden = !auf; });
        }, true);
      }
      const auf = this._hkOffen.has(String(key));
      const k = String(key).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
      const knopf = `<button type="button" class="hk-knopf${auf ? " an" : ""}" data-hk="${k}" aria-expanded="${auf}" aria-label="Erklärung: ${titel}" title="Erklärung: ${titel}"><ha-icon icon="${auf ? "mdi:help-circle" : "mdi:help-circle-outline"}"></ha-icon></button>`;
      const text = `<div class="hk-text" data-hk-text="${k}"${auf ? "" : " hidden"}><div class="hk-inhalt"><ul>${liste.map((p) => `<li>${p}</li>`).join("")}</ul>${nachsatz ? `<p>${nachsatz}</p>` : ""}</div><button type="button" class="hk-zu" data-hk="${k}"><ha-icon icon="mdi:chevron-up"></ha-icon>Zuklappen</button></div>`;
      return { knopf, text };
    }

    _hilfe(key, titel, punkte, nachsatz = "") {
      if (!this._hilfeOffen) {
        this._hilfeOffen = new Set();
        const wurzel = this.shadowRoot || this;
        wurzel.addEventListener("toggle", (ev) => {
          const el = ev.target;
          if (el?.dataset?.hilfe) { if (el.open) this._hilfeOffen.add(el.dataset.hilfe); else this._hilfeOffen.delete(el.dataset.hilfe); }
        }, true);
      }
      const html = `<details class="pebs-hilfe" data-hilfe="${key}"${this._hilfeOffen.has(key) ? " open" : ""}><summary><ha-icon icon="mdi:help-circle-outline"></ha-icon><span>${titel}</span><ha-icon class="pebs-hilfe-pfeil" icon="mdi:chevron-down"></ha-icon></summary><div class="pebs-hilfe-text"><ul>${punkte.filter(Boolean).map((p) => `<li>${p}</li>`).join("")}</ul>${nachsatz ? `<p>${nachsatz}</p>` : ""}</div></details>`;
      if (this._plTeile) { this._plTeile.push([String(key), html]); return ""; } // ab 1.19.0: hinter das Fragezeichen
      return html;
    }

    _hilfeAllgemein() {
      return this._hilfe("allgemein", "Wichtig zu wissen", [
        "<b>Für wen? (neu in 1.24):</b> Den Namen liest die Integration selbst von den Abrechnungen und Lohnsteuerbescheinigungen und trägt die Person ein; eine von Hand im Zahnrad eingetragene geht immer vor. Nur wenn kein Name oder mehrere aus dem Haushalt zu finden sind, fragt der Persönliche Assistent einmal unter „Zu tun“ › „Zu entscheiden“ › „Gehalt: Wessen Abrechnungen sind das?“. Hier steht am Arbeitgeber dann die orange Marke <b>Für wen?</b> – ein Tipp springt direkt zu dieser Frage. Dort stehen die Abrechnungen und Lohnsteuerbescheinigungen, um die es geht, jede mit „Dokument anzeigen“ (neu in 1.23); mit „Person eintragen …“ ist die neueste gleich offen über dem Feld. Dann wählst du die Person oder „Nicht mehr fragen“. Ändern lässt sich die Person weiter im Zahnrad des Arbeitgebers.",
        "<b>Sprung direkt zum Monat (neu in 1.21):</b> „Im Assistenten“ an einem fehlenden Monat öffnet im peBs Assistenten unter „Zu entscheiden“ nicht mehr nur die Liste „Fehlende Gehaltsabrechnungen“, sondern springt zu genau diesem Monat – der Eintrag ist dort umrandet. „Zurück zu den Gehaltsabrechnungen“ führt wieder hierher. Braucht peBs Assistent ab 1.114. „Deaktivieren“ am Arbeitgeber und „Korrigieren“ bleiben hier – das sind Einstellungen und Korrekturen, keine Fragen.",
        "<b>Kleines Fragezeichen am Abschnitt (neu in 1.20):</b> Die Erklärung zu einem einzelnen Abschnitt steht jetzt direkt dort – hinter dem kleinen grünen <b>Fragezeichen</b> rechts in seiner Überschrift: beim Vergleich mit der Lohnsteuerbescheinigung („Was wird verglichen?“), bei der Liste der Lohnsteuerbescheinigungen und bei den Meldungen zur Sozialversicherung. Tippen öffnet sie grün umrandet direkt darunter, ein zweiter Tipp oder „Zuklappen“ schließt sie. Das große Fragezeichen über der Karte erklärt weiter die Karte und die Einstellungen.",
        "<b>Fragezeichen und Zahnrad (neu in 1.19):</b> Alle Erklärungen stehen jetzt hinter dem <b>Fragezeichen</b> rechts über der Karte – immer nur die zu dem, was gerade offen ist, und darunter „Allgemein“. Das <b>Zahnrad</b> daneben öffnet die Einstellungen; dort stehen auch die Schalter „Im Menü mitzählen“. Nur die beiden Zeichen öffnen. Der Bereich geht direkt darunter auf (Erklärungen grün, Einstellungen blau umrandet) und lässt sich oben und unten über die Zeile mit dem Pfeil schließen.",
        "<b>Auf- und Zuklappen (neu in 1.19):</b> Jede aufklappbare Zeile zeigt rechts einen Doppelpfeil und reagiert auf ganzer Breite. Ist sie offen, steht an ihrem Ende die Zeile „Zuklappen“; ein Tipp auf die offene Überschrift schließt sie ebenfalls. Neu in 1.19.1: Aufklappbare Zeilen sind hinterlegt (zugeklappt grau, offen hellgrün bzw. in den Einstellungen hellblau) und schmaler, in den Einstellungen gibt es keine Trennlinien und Leerräume mehr vor den Überschriften, und die Versionsnummer steht rechts in der Kopfzeile neben dem Pfeil.",
        "<b>Fragen an Claude als orange Zahl (neu in 1.17):</b> Hast du über „Claude fragen“ etwas gefragt, steht eine orange Zahl mit Sprechblase am Jahr und am Knopf „Claude fragen“ – genauso links im Menü und oben am Tab. Sie zählt vom Absenden, bis du die Antwort gesehen hast. Grau ist sie, wenn „Fragen an Claude“ im Balken über der Karte nicht mitzählt.",
        "<b>Zuletzt aktualisiert (neu in 1.16):</b> Beim ⟳ steht immer mit Datum und Uhrzeit, wann die Daten zuletzt geholt wurden. Drückst du darauf, dreht es sich, bis es fertig ist – danach steht dort die neue Zeit.",
        "<b>Im peBs Assistenten korrigieren</b> (neu in 1.15): Dort steht unter jedem Dokument „Verarbeitet und weitergeleitet an“. „Keine Gehaltsunterlage“ lässt ein Dokument hier nicht mehr zählen. Rückgängig geht an derselben Stelle.",
        "<b>Im peBs Assistenten sichtbar (neu in 1.14):</b> Klappst du dort ein Dokument auf, steht unter „Verarbeitet und weitergeleitet an“, in welcher Liste es hier liegt – Gehaltsabrechnungen mit Monat, Lohnsteuerbescheinigungen mit Jahr oder Meldungen zur Sozialversicherung. „Öffnen“ springt zur Zeile. Beträge und Arbeitgeber gibt diese Integration dafür nicht weiter.",
        "<b>Lohnsteuerbescheinigungen als Liste (neu in 1.13):</b> Alle Lohnsteuerbescheinigungen (früher Lohnsteuerkarte) stehen unten über alle Jahre in einer eigenen Liste, mit Bruttoarbeitslohn und Lohnsteuer. „Lohnsteuer“ oben neben den Jahren springt hin. Antippen zeigt alle Zeilen und das Dokument.",
        "<b>Meldungen zur Sozialversicherung (neu in 1.12):</b> Alle Meldebescheinigungen aus Paperless (Jahresmeldung, An- und Abmeldung) stehen darunter als eigene Liste über alle Jahre – mit Zeitraum, Arbeitgeber und gemeldetem Entgelt. „SV-Meldungen“ oben neben den Jahren springt hin. Antippen zeigt Einzugsstelle, Datum und das Dokument; Hochladen wie immer über den peBs Assistenten.",
        "<b>Nach einem Neustart (neu in 1.11.3):</b> Neu eingelesen wird erst, wenn Home Assistant fertig gestartet ist – ein paar Minuten danach ist alles aktuell. So hält das Einlesen den Start nicht auf.",
        "<b>Dazu in anderen Integrationen (peBs-Verbund, neu in 1.11):</b> Ein aufgeklappter Monat zeigt zugeklappt, was die anderen peBs-Integrationen zu seiner Abrechnung und Gutschrift wissen – das Dokument im peBs Assistenten, die Buchung in peBs Kontoauszüge (mit Verwendungszweck und Hinweisen), Claude-Fragen und Aufgaben dazu; „Öffnen“ springt hin. Dieselbe Zeile steht im Assistenten unter „Zu entscheiden“ (z. B. „Gutschrift weicht ab“). Die Gehaltsabrechnungen geben dafür nur Kennungen weiter (Paperless, Buchung), keine Beträge.",
        "<b>Claude antworten (neu in 1.10):</b> Hast du Claude über „Claude fragen“ zu einem Eintrag gefragt, steht unter der letzten Antwort <b>Antworten</b>. Das Feld öffnet sich genau dort; deine Antwort geht als weitere Frage zum selben Eintrag, und Claude sieht dazu seine Antwort davor.",
        "<b>Woher:</b> alle Gehaltsabrechnungen und Lohnsteuerbescheinigungen aus Paperless – Dokumenttyp „Gehaltsabrechnung“ (auch Lohn-, Entgelt-, Verdienstabrechnung, Bezügemitteilung …) bzw. „Lohnsteuerbescheinigung“, dazu Dokumente ohne Typ mit passendem Titel. Die Integration liest nur.",
        "<b>Hochladen</b> immer über den peBs Assistenten (Knopf oben oder in der Zeile) – nach der Texterkennung legt er die Abrechnung in Paperless ab, und sie zählt hier mit. Was direkt in Paperless landet, zählt genauso.",
        "<b>Vollständig?</b> Je Arbeitgeber wird jeder Monat vom Beginn bis heute erwartet. Fehlend heißt: keine Abrechnung, 20 Tage nach Monatsende. Fehlende Monate stehen auch im Assistenten unter „Zu entscheiden“ – dort hochladen oder „gibt es nicht“ (z. B. Elternzeit).",
        "<b>Arbeitgeber deaktivieren</b> (neu in 1.9): Arbeitest du bei einem Arbeitgeber gerade nicht mehr, tippe oben rechts an seinem Kasten auf <b>Deaktivieren</b> und wähle den letzten Monat, in dem du dort gearbeitet hast – vorgeschlagen werden die letzte Abrechnung und die letzte Gutschrift. Danach wird nichts mehr erwartet: keine fehlenden Abrechnungen, keine Erinnerungen im peBs Assistenten, keine Lohnsteuerbescheinigung für die Jahre danach. Alles bis dahin bleibt samt Summen; fehlt davor eine Abrechnung, bleibt sie fehlend (gab es dort nie welche, wähle einen früheren Monat oder <b>Ausblenden</b>). In den Jahren danach steht der Arbeitgeber unten als „deaktiviert“. <b>Wieder aktivieren</b> fragt, ab wann du wieder dort arbeitest – die Monate dazwischen zählen als <b>Pause</b> (<ha-icon icon=\"mdi:pause-circle-outline\" style=\"--mdc-icon-size:15px\"></ha-icon> „pausiert“, nichts erwartet). Pausen, z. B. bei Saisonarbeit, lassen sich auch im Zahnrad beim Arbeitgeber eintragen.",
        "<b>Mehrere im Monat:</b> Eine Korrektur ersetzt den Monat, eine Sonderzahlung zählt dazu, doppelt Abgelegtes zählt einmal. Zwei verschiedene ohne Kennzeichnung kommen zur Entscheidung in den Assistenten.",
        "<b>Arbeitgeber:</b> der Korrespondent in Paperless – heißt er nur allgemein (z. B. „Arbeitgeber“), benennt ihn der Absender der passenden Gehaltsgutschrift im Konto. Von dessen erster Gutschrift an wird jeder Monat erwartet. Gehaltseingänge ohne passende Abrechnung stehen oben unter „Gehaltseingänge ohne Abrechnung“. Gehören Abrechnungen mit allgemeinem Korrespondenten laut Konto zu mehreren Arbeitgebern, wird nicht geraten: die nicht zuordenbaren stehen unter „Arbeitgeber unklar“ und im Assistenten unter „Zu entscheiden“ – einmal zuordnen, dann zählen sie beim richtigen Arbeitgeber.",
        "<b>Personalnummern:</b> Stehen beim selben Arbeitgeber verschiedene Personalnummern (z. B. zwei Personen im Haushalt), bekommt jede eine eigene Reihe – „(Pers.-Nr. …12)“ zeigt nur die letzten zwei Ziffern. Name und Person je Reihe im Zahnrad; eine falsch einsortierte Abrechnung über Korrigieren › Arbeitgeber umhängen.",
        "<b>Konto:</b> Die Auszahlung (sonst das Netto) wird mit den Gutschriften in peBs Kontoauszüge verglichen – <ha-icon icon=\"mdi:bank-check\" style=\"--mdc-icon-size:15px;color:var(--success-color,#43a047)\"></ha-icon> passt, <ha-icon icon=\"mdi:bank-remove\" style=\"--mdc-icon-size:15px;color:#f47230\"></ha-icon> weicht ab, <ha-icon icon=\"mdi:bank-transfer-in\" style=\"--mdc-icon-size:15px;color:var(--error-color,#db4437)\"></ha-icon> Gutschrift ohne Abrechnung. Passt ein Betrag rund um „Auszahlungsbetrag“ auf den Cent zu einer Gutschrift, gilt er als Auszahlung (grünes Bank-Häkchen an der Auszahlung) – so stimmen auch schlecht gelesene Scans.",
        "<b>Jahressummen</b> oben je Jahr (Kopieren für die Steuererklärung) und unter jedem Arbeitgeber (Σ). Mit der Lohnsteuerbescheinigung wird die Summe Zeile für Zeile verglichen; stehen auf den Abrechnungen Jahreswerte, werden auch die geprüft.",
        "<b>Antippen</b> einer Zeile zeigt alle Beträge, die Quelle des Monats und den Link nach Paperless. <b>Korrigieren</b> überschreibt falsch Gelesenes (✎) – „Wie gelesen“ nimmt das zurück.",
        "<b>Monat</b> (verbessert in 1.3.1): aus dem Text der Abrechnung („Abrechnungsmonat Mai 2025“), sonst aus dem Titel bzw. Dateinamen – auch „2025_Mai“ oder „Mai_2025“ –, erst dann aus dem Datum in Paperless (dann „geschätzt“).",
        "<b>Nicht lesbare Beträge:</b> Meist sind es Scans oder Fotos – die Texterkennung in Paperless liest Bezeichnungen falsch („8rutto“ statt „Brutto“), verliert Spalten oder Beträge. Digitale PDFs vom Arbeitgeber werden ganz gelesen. Im Assistenten unter „Zu entscheiden“ › „Speichern“ steht das Dokument direkt über den Eingabefeldern (ab peBs Assistent 1.46.0) – dort abtippen.",
        "<b>Claude liest Scans</b> (neu in 1.4.0): Fehlen nach dem Einlesen Beträge, Steuern und Abzüge oder ist der Monat nur geschätzt, gibt die Integration das Dokument an den peBs Assistenten. Claude sieht sich die Seiten als Bilder an und liest alle Werte – den Monat, Brutto, Steuern, Sozialversicherung, Netto, Auszahlung bzw. die Zeilen der Lohnsteuerbescheinigung. Unter „Zu entscheiden“ › „Von Claude gelesen“ steht dann je Scan alles, was Claude gelesen hat (neu in 1.8.0, mit peBs Assistent ab 1.55.0): eine kleine Tabelle mit jedem Wert und rechts daneben, was bisher galt. <b>Fett</b> ist, was fehlte oder anders gelesen war – das speichert „Übernehmen“; grau, was bleibt (gleich gelesen, von Hand eingetragen oder steht laut Claude nicht drauf); orange mit ⚠, wo Claude unsicher war. „Dokument anzeigen“ zeigt den Scan darunter zum Vergleichen. „Übernehmen“ speichert die fetten Werte wie ein Korrigieren (zurück geht es mit „Wie gelesen“), „Ändern“ öffnet sie als Felder zum Korrigieren und Speichern, „Verwerfen“ lässt alles, wie es ist, „Neu lesen lassen“ schickt das Dokument noch einmal an Claude. Bis du übernimmst, zählt nur das Gelesene. Oben steht, wie viele Scans Claude gerade liest und wie viele Vorschläge warten. <b>Neu in 1.11.1:</b> Weicht die Gutschrift eines Monats ab und ändert Claudes Vorschlag die Auszahlung (sonst das Netto), wartet „Gutschrift weicht ab“, bis der Vorschlag entschieden ist – meist war dann nur falsch gelesen. Im Vorschlag steht unter „Konto:“, ob Claudes Wert auf den Cent zur Gutschrift passt; passt er, ist mit „Übernehmen“ alles erledigt.",
        "<b>Abrechnung beim Entscheiden</b> (neu in 1.6): Unter „Zu entscheiden“ im peBs Assistenten zeigt „Dokument anzeigen“ die Abrechnung gleich im Eintrag – bei „Gutschrift weicht ab“ die Abrechnung des Monats und darunter die Gutschrift auf dem Konto mit ihrem ganzen Buchungstext, bei zwei Abrechnungen in einem Monat jede in ihrer Zeile, bei „Beschäftigung beendet?“ die letzte Abrechnung. Ansehen geht mit peBs Assistent ab 1.52.",
        "<b>Nicht lesbar – ignorieren oder überall löschen</b> (neu in 1.7): Unter „Zu entscheiden“ › „Beträge nicht lesbar“ gibt es zwei weitere Antworten. <b>Ignorieren (ohne Beträge):</b> Der Monat zählt als da, nur fehlen seine Beträge in den Summen; die Frage kommt nicht wieder, und das Dokument geht nicht mehr an Claude – zurück mit „Wieder fragen“ unter „Verworfen“. <b>Dokument überall löschen</b> (mit peBs Assistent ab 1.54, auch bei „Monat fehlt“ eines nicht lesbaren Dokuments): Nach einer Rückfrage kommt das Dokument in Paperless in den Papierkorb (dort wiederherstellbar) und verschwindet im Assistenten samt der Datei, die er in Synology Drive abgelegt hat; hier ist es sofort weg. Fehlt der Monat danach, steht er unter „Fehlende Gehaltsabrechnungen“ – dort eine lesbare Fassung hochladen. Ein PDF mit Passwort können weder Paperless noch Claude lesen; der Assistent sagt das beim Anzeigen ausdrücklich.",
        "<b>PDF mit Passwort</b> (mit peBs Assistent ab 1.57): Hinterlege das Passwort deiner Abrechnungen im peBs Assistenten unter Einstellungen → „PDFs mit Passwort“. Neue Abrechnungen entsperrt er dann beim Hochladen selbst – in Drive und Paperless liegt nur die Fassung ohne Passwort, und die Beträge werden hier ganz normal gelesen. Für schon abgelegte steht unter „Zu entscheiden“ › „Beträge nicht lesbar“ › „Dokument anzeigen“ der Knopf <b>Entsperren und neu einlesen</b>: Die Fassung ohne Passwort kommt als neues Dokument (mit Titel, Typ und Tags der alten), die alte in den Papierkorb von Paperless; der Monat erscheint danach mit seinen Beträgen.",
        "<b>Datenschutz:</b> Standardmäßig sehen nur Administratoren die Gehaltsdaten (Zahnrad). Der Sensor zählt nur fehlende Abrechnungen. Gelöscht wird nur über den peBs Assistenten und nur von Administratoren.",
        "<b>Auswahllisten von A bis Z (neu in 1.18):</b> Auswahllisten mit Namen – zum Beispiel Personen, Kategorien, Konten oder Gruppen – sind alphabetisch sortiert, ebenso die Vorschläge, die beim Tippen in einem Feld erscheinen. Umlaute stehen bei ihrem Grundbuchstaben (Ä bei A), Groß- und Kleinschreibung spielt keine Rolle. Einträge wie „alle“, „automatisch“ oder „bitte wählen“ bleiben oben, ein Eintrag zum Neuanlegen bleibt unten. Listen mit eigener Reihenfolge – Zeiträume, Jahre, Sortierung, Zustand, Einheiten – bleiben, wie sie sind.",
        "<b>✕ zum Leeren:</b> Steht in einem Such- oder Eingabefeld etwas, zeigt es rechts ein ✕ – in Suchfeldern immer, in den anderen Feldern, während du darin schreibst (am Rechner auch beim Darüberfahren). Ein Tipp darauf leert das Feld; ein Suchfeld leert sich, ohne dass die Tastatur aufgeht. Strg+Z holt den Text gleich danach zurück. Datum und Uhrzeit haben kein ✕.",
        "<b>Ansicht bleibt stehen (neu in 1.5):</b> Was du antippst, bleibt an seiner Stelle auf dem Bildschirm – auch wenn die Karte neu zeichnet oder kurz lädt. Verschwindet es (etwa weil es erledigt ist), rückt das Nächste an seinen Platz. Aufgeklapptes rollt nur so weit ins Bild, dass sein Anfang zu sehen ist – nie mehr von selbst ganz nach oben. Sobald du selbst rollst, hält die Karte nichts mehr fest.",
      ]);
    }

    // ------------------------------------------------------------------ Aktionen (data-aktion="name|wert|extra")
    async _a_aktualisieren(_w, _x, knopf) {
      return PebsAktualisieren.anbinden(this.shadowRoot).aktualisieren(knopf, async () => {
        try {
          const r = await this._dienst("aktualisieren");
          await this._laden();
          if (r && r.ok === false) return r.fehler || "nicht gelesen";
          return true;
        } catch (e) {
          return String(e.message || e);
        }
      }, { laeuft: "Wird gelesen …", ok: "Gelesen", fehler: "Nicht gelesen" });
    }

    _a_jahr(j) {
      this._jahr = j;
      this._darstellen();
    }

    _a_ag(key) {
      this._ag = key || "alle";
      this._darstellen();
    }

    _a_auf(key) {
      if (this._offen.has(key)) this._offen.delete(key);
      else this._offen.add(key);
      if (this._form?.art === "korrektur" && !this._offen.has(key)) this._form = null;
      this._darstellen();
    }

    _a_zeige(monat) {
      this._jahr = monat.slice(0, 4);
      for (const z of this._d.zeilen || []) if (z.monat === monat) this._offen.add(`z:${z.ag}:${z.monat}`);
      this._scrollZu = monat;
      this._scrollOben = false;
      this._darstellen();
    }

    _a_einst() {
      this._einst = !this._einst;
      if (!this._einst && (["einst", "ag"].includes(this._form?.art) || this._form?.ort === "einst")) this._form = null;
      this._darstellen();
    }

    _a_agAuf(key) {
      this._a_auf(`a:${key}`);
    }

    _a_einstForm() {
      if (this._form?.art !== "einst") {
        const e = this._d.einstellungen || {};
        this._form = { art: "einst", werte: { nur_admins: e.nur_admins, konto: e.konto, claude_lesen: e.claude_lesen !== false, pruefen_ab: e.pruefen_ab || "", typen: (e.typen || []).join(", "), typen_lstb: (e.typen_lstb || []).join(", ") } };
        this._formAusFeldern(".einst > .feld, .einst > label.haken");
      }
    }

    _a_agForm(key) {
      if (this._form?.art !== "ag" || this._form.id !== key) {
        this._form = { art: "ag", id: key, werte: {} };
        this._formAusFeldern(`.form[data-key="${CSS.escape(`a:${key}`)}"]`);
      }
    }

    // Werte eines Formulars aus seinen Feldern lesen (Fallback, wenn noch nichts im Formular-Zustand steht)
    _formAusFeldern(selektor) {
      for (const bereich of this.shadowRoot.querySelectorAll(selektor)) {
        for (const el of bereich.querySelectorAll("[data-f]")) this._form.werte[el.dataset.f] = el.type === "checkbox" ? el.checked : el.value;
      }
    }

    async _a_hochladen(monat, ag, knopf) {
      const pa = window.pebsAssistent;
      const titel = monat === "lstb" ? "Lohnsteuerbescheinigung hochladen" : monat ? `Gehaltsabrechnung ${monatL(monat)} hochladen` : "Gehaltsabrechnung hochladen";
      let erfolg = false;
      try {
        erfolg = await pa?.oeffnen?.(this._hass, { ansicht: "hochladen", titel, zurueck: location.pathname + location.search,
          zurueckText: "Zurück zu den Gehaltsabrechnungen", herkunft: "Gehaltsabrechnungen" });
      } catch (_e) {
        erfolg = false;
      }
      if (!erfolg) this._meldung("peBs Assistent nicht erreichbar – die Abrechnung bitte direkt in Paperless ablegen (Dokumenttyp „Gehaltsabrechnung“).", true);
      return knopf ? null : undefined;
    }

    // ab 1.21.0: mit Kennung springt der Assistent (ab 1.114) direkt zu genau diesem Eintrag
    async _a_zumAssistenten(gruppe, eintrag) {
      const erfolg = await window.pebsAssistent?.oeffnen?.(this._hass, { ansicht: "entscheiden", ziel: DOMAIN, gruppe: gruppe || "fehlt",
        ...(eintrag ? { eintrag } : {}), zurueck: location.pathname + location.search,
        titel: gruppe === "pruefen" ? "Gehaltsabrechnungen prüfen" : gruppe === "person" ? "Gehalt: Wessen Abrechnungen sind das?" : "Fehlende Gehaltsabrechnungen",
        zurueckText: "Zurück zu den Gehaltsabrechnungen", herkunft: HERKUNFT });
      if (!erfolg) this._meldung("peBs Assistent nicht erreichbar.", true);
    }

    _a_paperless(id) {
      const d = this._alleDokumente().find((x) => String(x.id) === String(id));
      if (d && urlOk(d.url)) window.open(d.url, "_blank", "noopener");
    }

    _a_paperlessUrl(id) {
      const lv = (this._d.lstb || []).find((x) => String(x.id) === String(id));
      if (lv && urlOk(lv.url)) window.open(lv.url, "_blank", "noopener");
    }

    _alleDokumente() {
      return [...(this._d.zeilen || []).flatMap((z) => z.dokumente || []), ...(this._d.ohne_monat || []), ...(this._d.lstb || [])];
    }

    _a_korrigieren(id, ort) {
      const d = this._alleDokumente().find((x) => String(x.id) === String(id));
      if (!d) return;
      const w = d.werte || {};
      const werte = { monat: d.monat || "", art: d.art || "regulaer", arbeitgeber: (this._d.zeilen || []).find((z) => (z.dokumente || []).some((x) => x.id === d.id))?.ag || "", leeren: false, jahr: d.doc_art === "lstb" ? String(d.jahr || "") : "" };
      for (const f of this._d.felder) werte[`w_${f.key}`] = ok(w[f.key]) ? zahlF(w[f.key]).replace("−", "-") : "";
      this._form = { art: "korrektur", id: d.id, ort: ort === "liste" ? "liste" : "", werte, vorher: { ...werte } };
      this._darstellen();
    }

    _a_formWeg() {
      this._form = null;
      this._darstellen();
    }

    async _a_korrekturSpeichern(id, _x, knopf) {
      const f = this._form;
      if (!f || String(f.id) !== String(id)) return null;
      const w = f.werte;
      const daten = { paperless_id: Number(id) };
      if (w.jahr !== f.vorher.jahr) {
        if (w.jahr && !/^\d{4}$/.test(String(w.jahr).trim())) return this._sp.speichern(knopf, async () => "Jahr bitte vierstellig, z. B. 2025.");
        daten.jahr = String(w.jahr || "").trim();
      }
      if (w.monat !== f.vorher.monat) {
        if (w.monat && !/^\d{4}-(0[1-9]|1[0-2])$/.test(String(w.monat).trim())) return this._sp.speichern(knopf, async () => "Monat bitte als JJJJ-MM, z. B. 2026-03.");
        daten.monat = String(w.monat || "").trim();
      }
      if (w.art !== f.vorher.art) daten.art = w.art;
      if (w.arbeitgeber && w.arbeitgeber !== f.vorher.arbeitgeber) daten.arbeitgeber = w.arbeitgeber;
      const werte = {};
      for (const fe of this._d.felder) {
        const neu = String(w[`w_${fe.key}`] ?? "").trim();
        if (neu === String(f.vorher[`w_${fe.key}`] ?? "").trim() && !(w.leeren && !neu)) continue;
        if (neu && Number.isNaN(zahlLesen(neu))) return this._sp.speichern(knopf, async () => `${fe.name}: bitte eine Zahl, z. B. 1.234,56.`);
        werte[fe.key] = neu;
      }
      if (Object.keys(werte).length) {
        daten.werte = werte;
        if (w.leeren) daten.leeren = true;
      }
      if (Object.keys(daten).length === 1) {
        this._form = null;
        this._darstellen();
        return null;
      }
      return this._speichern(knopf, "korrektur", daten, () => { this._form = null; });
    }

    async _a_korrekturZurueck(id, _x, knopf) {
      return this._speichern(knopf, "korrektur", { paperless_id: Number(id), zuruecksetzen: true }, () => { this._form = null; });
    }

    async _a_einstSpeichern(_w, _x, knopf) {
      if (this._form?.art !== "einst") this._a_einstForm();
      const w = this._form.werte;
      const jahr = String(w.pruefen_ab || "").trim();
      if (jahr && !/^\d{4}$/.test(jahr)) return this._sp.speichern(knopf, async () => "„Fehlende Monate melden ab“ bitte als Jahr, z. B. 2020.");
      return this._speichern(knopf, "einstellungen", { nur_admins: !!w.nur_admins, konto: !!w.konto, claude_lesen: !!w.claude_lesen, pruefen_ab: jahr, typen: w.typen || "", typen_lstb: w.typen_lstb || "" }, () => { this._form = null; });
    }

    async _a_agSpeichern(key, _x, knopf) {
      if (this._form?.art !== "ag" || this._form.id !== key) this._a_agForm(key);
      const w = this._form.werte;
      for (const feld of ["beginn", "ende"]) {
        const v = String(w[feld] || "").trim();
        if (v && !/^\d{4}-(0[1-9]|1[0-2])$/.test(v)) return this._sp.speichern(knopf, async () => `${feld === "beginn" ? "Beginn" : "Ende"} bitte als JJJJ-MM, z. B. 2019-04.`);
      }
      const daten = { key, name: String(w.name || "").trim(), person: String(w.person || "").trim(), beginn: String(w.beginn || "").trim(), ende: String(w.ende || "").trim(),
        suchwort: String(w.suchwort || "").trim(), zahlung: w.zahlung === "voraus" ? "voraus" : "ende", aus: !!w.aus, weiter: !!w.weiter };
      if ("gleich" in w) daten.gleich = w.gleich || "";
      // Pause von Hand (ab 1.9)
      const pv = String(w.pause_von || "").trim();
      const pb = String(w.pause_bis || "").trim();
      if (pv || pb) {
        if (!MONAT_RE.test(pv) || !MONAT_RE.test(pb)) return this._sp.speichern(knopf, async () => "Pause bitte mit „von“ und „bis“ als JJJJ-MM, z. B. 2026-01 bis 2026-03.");
        if (pb < pv) return this._sp.speichern(knopf, async () => "Die Pause endet vor ihrem Beginn.");
        daten.pause_von = pv;
        daten.pause_bis = pb;
      }
      return this._speichern(knopf, "arbeitgeber", daten, () => { this._form = null; });
    }

    async _a_ohneWeg(key, monat, knopf) {
      return this._speichern(knopf, "arbeitgeber", { key, ohne_weg: monat });
    }

    // Deaktivieren und wieder aktivieren (ab 1.9)
    _a_deakt(key, ort) {
      const a = (this._d.arbeitgeber || []).find((x) => x.key === key);
      if (!a) return;
      const v = this._deaktVorschlaege(a);
      // Nur ein Vorschlag: gleich ausgewählt – bei mehreren entscheidest du (die Folgen sind verschieden)
      this._form = { art: "deakt", id: key, ort: ort || "jahr", werte: { monat: v.length === 1 ? v[0][0] : "" } };
      this._darstellen();
    }

    _a_deaktMonat(key, monat) {
      if (this._form?.art !== "deakt" || this._form.id !== key) return;
      this._form.werte.monat = monat;
      this._darstellen();
    }

    async _a_deaktSpeichern(key, _x, knopf) {
      const m = String(this._form?.werte?.monat || "").trim();
      if (!m) return this._sp.speichern(knopf, async () => "Bitte den letzten Monat wählen, in dem du dort gearbeitet hast.");
      if (!MONAT_RE.test(m)) return this._sp.speichern(knopf, async () => "Letzter Monat bitte als JJJJ-MM, z. B. 2026-08.");
      return this._speichern(knopf, "arbeitgeber", { key, deaktivieren: m }, () => { this._form = null; });
    }

    _a_aktiv(key, ort) {
      this._form = { art: "aktiv", id: key, ort: ort || "jahr", werte: { monat: this._jetztM() } };
      this._darstellen();
    }

    async _a_aktivSpeichern(key, _x, knopf) {
      const m = String(this._form?.werte?.monat || "").trim();
      if (!MONAT_RE.test(m)) return this._sp.speichern(knopf, async () => "Ab wann bitte als JJJJ-MM, z. B. 2027-04.");
      return this._speichern(knopf, "arbeitgeber", { key, wieder_ab: m }, () => { this._form = null; });
    }

    async _a_ausblenden(key, _x, knopf) {
      return this._speichern(knopf, "arbeitgeber", { key, aus: true }, () => { this._form = null; });
    }

    async _a_pauseWeg(key, von, knopf) {
      return this._speichern(knopf, "arbeitgeber", { key, pause_weg: von });
    }

    // Speichern über einen Dienst: Knopf blinkt, danach ✓ oder ✗ mit Grund
    async _speichern(knopf, dienst, daten, danach) {
      return this._sp.speichern(knopf, async () => {
        let r;
        try {
          r = await this._dienst(dienst, daten);
        } catch (e) {
          return String(e.message || e);
        }
        if (r && r.ok === false) return r.fehler || "Nicht gespeichert.";
        if (danach) danach(r);
        if (r?.text && r.text !== "Gespeichert.") this._meldung(r.text);
        await this._laden();
        return true;
      });
    }
  }

  customElements.define(TAG, GehaltKarte);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: TAG, name: "peBs Gehaltsabrechnungen", description: "Gehaltsabrechnungen je Monat mit Prüfung auf Vollständigkeit, Jahressummen und Abgleich mit Konto und Lohnsteuerbescheinigung", preview: false });
  console.info(`%c peBs Gehaltsabrechnungen ${VERSION} `, "background:#257de0;color:#fff;border-radius:3px");
})();
