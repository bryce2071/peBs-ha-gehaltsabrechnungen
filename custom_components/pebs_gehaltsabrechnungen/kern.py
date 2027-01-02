"""Ablauf in Home Assistant: Paperless lesen, Gutschriften holen, auswerten, Dienste und Entscheidungen."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import copy
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import lesen, logik, quellen
from .const import (
    ART_NAMEN,
    ASSISTENT_DOMAIN,
    DOMAIN,
    ASSISTENT_SIGNAL,
    FELD_NAMEN,
    FELDER,
    INTERVALL_MIN,
    KARTE_TYP,
    KONTO_EREIGNIS,
    KONTO_SIGNAL,
    LESEN_DIENST,
    LESEN_EREIGNIS,
    LESEN_MAX_JE_LAUF,
    LESEN_NACHLAUF_S,
    LOESCHEN_DIENST,
    LESER_VERSION,
    LSTB_NAMEN,
    NACHFRIST_TAGE,
    NACHLAUF_S,
    NAME,
    NEU_LESEN_JE_LAUF,
    SIGNAL_NEU,
    SPEICHER_SCHLUESSEL,
    SPEICHER_VERSION,
    START_VERZOEGERUNG_S,
    SV_GRUENDE,
    VERSION,
)
from .nach_start import async_call_later, async_track_time_interval

_LOGGER = logging.getLogger(__name__)
ORTE_S = 10 * 60
_META = ("titel", "datum", "geaendert", "hinzugefuegt", "korrespondent", "typ", "url")


def _karten(knoten: Any, tiefe: int = 0) -> Any:
    """Alle Karten unter einer Ansicht (auch in Abschnitten, Stapeln und bedingten Karten)."""
    if tiefe > 10:
        return
    if isinstance(knoten, list):
        for x in knoten:
            yield from _karten(x, tiefe + 1)
    elif isinstance(knoten, dict):
        if tiefe and isinstance(knoten.get("type"), str):
            yield knoten
        for wert in knoten.values():
            if isinstance(wert, (dict, list)):
                yield from _karten(wert, tiefe + 1)


def _lesen_sync(meta: dict[str, Any], text: str, heute: Any, namen: list[str] | None = None) -> dict[str, Any]:
    """Ein Dokument lesen (läuft im Hintergrund-Thread) → Eintrag für den Speicher."""
    if meta["doc_art"] == "lstb":
        r = lesen.lstb_lesen(text, meta["titel"], meta["datum"], heute)
        teil = {k: r[k] for k in ("werte", "jahr", "jahr_quelle", "von", "bis", "leer")}
        teil["pnr"], teil["pnr_ende"] = lesen.personalnummer(text)
    elif meta["doc_art"] == "sv":  # Meldebescheinigung zur Sozialversicherung (ab 1.12.0)
        teil = lesen.sv_lesen(text, heute)
        teil["pnr"], teil["pnr_ende"] = lesen.personalnummer(text)
    else:
        r = lesen.abrechnung_lesen(text, meta["titel"], meta["datum"], heute)
        teil = {k: r[k] for k in ("werte", "jahr", "quelle", "monat", "monat_quelle", "art", "leer", "kandidaten", "pnr",
                                  "pnr_ende")}
    if namen:  # ab 1.24.0: wer auf dem Dokument steht (nur Namen aus dem Haushalt)
        teil["personen"] = lesen.personen_im_text(text, meta.get("titel") or "", namen)
    return {**meta, **teil, "v": LESER_VERSION}


class Kern:
    """Hält Speicher, gelesene Dokumente, Gutschriften und das Ergebnis."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.store: Store = Store(hass, SPEICHER_VERSION, SPEICHER_SCHLUESSEL)
        self.sp: dict[str, Any] = logik.speicher_sauber({})
        self.erg: dict[str, Any] = {}
        self.konto: dict[str, Any] = {"da": False, "je_ag": {}}
        self.paperless: dict[str, Any] = {"da": None, "typen": [], "abrechnungen": 0, "bescheinigungen": 0,
                                          "meldebescheinigungen": 0, "offen": 0}
        self.stand: dict[str, Any] = {"zeit": None, "laeuft": False, "fehler": [], "grund": ""}
        self._abmelden: list[Callable[[], None]] = []
        self._nachlauf: dict[str, Callable[[], None]] = {}
        self._sperre = asyncio.Lock()
        self._rechnung = 0
        self._weiter_lesen = False
        self._orte: dict[str, Any] = {}
        self._orte_zeit = 0.0

    # ------------------------------------------------------------ Start und Speicher

    async def async_laden(self) -> None:
        self.sp = logik.speicher_sauber(await self.store.async_load())
        await self._rechnen()

    async def async_start(self) -> None:
        self._abmelden.append(async_call_later(self.hass, START_VERZOEGERUNG_S, self._zeitplan))
        self._abmelden.append(async_track_time_interval(self.hass, self._zeitplan, timedelta(minutes=INTERVALL_MIN)))
        # Neue Auswertung im Assistenten (z. B. eine hochgeladene Abrechnung) oder neue Buchungen: bald neu lesen
        for signal, teil in ((ASSISTENT_SIGNAL, "paperless"), (KONTO_SIGNAL, "konto")):
            self._abmelden.append(async_dispatcher_connect(
                self.hass, signal, callback(lambda *_a, t=teil: self._anstossen(t))))
        self._abmelden.append(self.hass.bus.async_listen(KONTO_EREIGNIS, callback(lambda _e: self._anstossen("konto"))))
        # Claude hat einen Scan gelesen (peBs Assistent, ab 1.4.0): Werte gleich abholen
        self._abmelden.append(self.hass.bus.async_listen(LESEN_EREIGNIS, callback(
            lambda e: self._lesen_anstossen() if e.data.get("herkunft") == DOMAIN else None)))

    @callback
    def async_stop(self) -> None:
        for weg in self._abmelden:
            weg()
        self._abmelden.clear()
        for weg in self._nachlauf.values():
            weg()
        self._nachlauf.clear()

    def _speichern(self) -> None:
        self.store.async_delay_save(lambda: self.sp, 3)

    @callback
    def _anstossen(self, teil: str, warten: float = NACHLAUF_S) -> None:
        if teil in self._nachlauf:
            return

        async def los(_jetzt: Any = None) -> None:
            self._nachlauf.pop(teil, None)
            await self.aktualisieren(f"neu:{teil}", {teil})

        self._nachlauf[teil] = async_call_later(self.hass, warten, los)

    async def _zeitplan(self, *_: Any) -> None:
        await self.aktualisieren("zeitplan")

    # ------------------------------------------------------------ Lesen und Rechnen

    def _dokumente(self) -> list[dict[str, Any]]:
        return [g for g in self.sp["gelesen"].values() if isinstance(g, dict) and g.get("doc_art")]

    async def aktualisieren(self, grund: str = "hand", teile: set[str] | None = None) -> dict[str, Any]:
        """Paperless und/oder Konto neu lesen und neu auswerten. Läuft schon eine, wird gewartet."""
        async with self._sperre:
            teile = teile or {"paperless", "konto"}
            self.stand["laeuft"] = True
            async_dispatcher_send(self.hass, SIGNAL_NEU)
            fehler: list[str] = []
            if "paperless" in teile:
                try:
                    await self._paperless_lesen()
                except quellen.QuellenFehler as err:
                    fehler.append(str(err))
                except Exception as err:  # noqa: BLE001 – unerwartete Antwort nicht als Absturz enden lassen
                    _LOGGER.exception("%s: Paperless lesen fehlgeschlagen", NAME)
                    fehler.append(f"Paperless lesen fehlgeschlagen: {err}")
            await self._rechnen()  # liefert Arbeitgeber und Suchwörter für das Konto
            if self.sp["einstellungen"]["konto"]:
                try:
                    await self._konto_lesen()
                except quellen.QuellenFehler as err:
                    fehler.append(str(err))
            else:
                self.konto = {"da": False, "aus": True, "je_ag": {}}
            await self._rechnen()
            await self._lesen()
            self.stand.update(zeit=dt_util.now().isoformat(timespec="seconds"), laeuft=False, fehler=fehler, grund=grund)
            self._speichern()
            if fehler:
                _LOGGER.warning("%s: %s", NAME, "; ".join(fehler))
        async_dispatcher_send(self.hass, SIGNAL_NEU)
        if self._weiter_lesen:
            self._weiter_lesen = False
            self._anstossen("paperless", 20)  # der Rest gleich im nächsten Lauf
        return {"ok": not fehler, "fehler": "; ".join(fehler), **self._kurz()}

    async def _paperless_lesen(self) -> None:
        zugang = quellen.paperless_zugang(self.hass)
        if zugang is None:
            self.paperless = {**self.paperless, "da": False}
            raise quellen.QuellenFehler("Paperless-ngx ist in Home Assistant nicht eingerichtet (Einstellungen › "
                                        "Geräte & Dienste) – daher kommen die Abrechnungen.")
        einst = self.sp["einstellungen"]
        r = await quellen.paperless_dokumente(self.hass, zugang, einst["typen"], einst["typen_lstb"])
        gelesen = self.sp["gelesen"]
        neu: list[dict[str, Any]] = []
        haushalt_da = bool(self._personen_namen())
        for d in r["dokumente"]:
            g = gelesen.get(str(d["id"]))
            if g is None or g.get("v") != LESER_VERSION or g.get("geaendert") != d["geaendert"] \
                    or g.get("doc_art") != d["doc_art"] or ("personen" not in g and haushalt_da):
                neu.append(d)
            else:
                g.update({k: d[k] for k in _META})
        neu.sort(key=lambda d: (d["geaendert"], d["id"]), reverse=True)
        heute = dt_util.now().date()
        namen = self._personen_namen()
        for d in neu[:NEU_LESEN_JE_LAUF]:
            text = await quellen.paperless_text(self.hass, zugang, d["id"])
            gelesen[str(d["id"])] = await self.hass.async_add_executor_job(_lesen_sync, d, text, heute, namen)
        self._weiter_lesen = len(neu) > NEU_LESEN_JE_LAUF
        if r["vollstaendig"]:
            da = {str(d["id"]) for d in r["dokumente"]}
            for pid in [p for p in gelesen if p not in da]:
                gelesen.pop(pid, None)  # in Paperless gelöscht oder nicht mehr als Abrechnung eingeordnet
        docs = self._dokumente()
        self.paperless = {"da": True, "typen": r["typen"], "url": zugang["url"],
                          "abrechnungen": sum(1 for d in docs if d.get("doc_art") == "abrechnung"),
                          "bescheinigungen": sum(1 for d in docs if d.get("doc_art") == "lstb"),
                          "meldebescheinigungen": sum(1 for d in docs if d.get("doc_art") == "sv"),
                          "offen": max(0, len(neu) - NEU_LESEN_JE_LAUF)}

    async def _konto_lesen(self) -> None:
        heute = dt_util.now().date()
        arbeitgeber = [a for a in self.erg.get("arbeitgeber") or [] if not a["aus"] and a["key"] != logik.OHNE]
        suche = {a["key"]: a["suchwort"] for a in arbeitgeber if a.get("suchwort")}
        anfaenge = [m for a in arbeitgeber for m in (a.get("erste"), a.get("beginn")) if m]
        von = f"{logik.monat_plus(min(anfaenge), -1)}-01" if anfaenge else f"{heute.year - 1}-01-01"
        self.konto = await quellen.konto_gutschriften(self.hass, suche, von)

    async def _rechnen(self) -> None:
        self._rechnung += 1
        nr = self._rechnung
        sp = {k: copy.deepcopy(self.sp[k]) for k in ("einstellungen", "arbeitgeber", "korrekturen", "lesen")}
        sp["gelesen"] = {}
        sp["einstellungen"]["lesen_da"] = self._lesen_da()  # nur für die Auswertung, nicht gespeichert
        sp["einstellungen"]["loeschen_da"] = self._loeschen_da()
        erg = await self.hass.async_add_executor_job(
            logik.auswerten, copy.deepcopy(self._dokumente()), sp, copy.deepcopy(self.konto), dt_util.now().date())
        if nr == self._rechnung:  # inzwischen neu gerechnet – das Neuere gilt
            self.erg = erg

    # ------------------------------------------------------------ Claude liest Scans (ab 1.4.0)

    def _lesen_da(self) -> bool:
        return self.hass.services.has_service(ASSISTENT_DOMAIN, LESEN_DIENST)

    def _loeschen_da(self) -> bool:
        return self.hass.services.has_service(ASSISTENT_DOMAIN, LOESCHEN_DIENST)

    async def _loeschen(self, pid: int, kontext: Any = None) -> dict[str, Any]:
        """„Dokument überall löschen“ (ab 1.7.0): Die Integration liest selbst nur – gelöscht wird über peBs Assistent
        (ab 1.54.0, Dienst ueberall_loeschen: Paperless-Papierkorb, Einträge im Assistenten samt Datei in Drive), mit
        dem Benutzer, der den Knopf gedrückt hat (nur Administratoren). Danach ist das Dokument hier sofort vergessen
        (Leseergebnis, Korrekturen, „Claude liest“) – ohne auf das nächste Lesen von Paperless zu warten."""
        if not self._loeschen_da():
            return {"ok": False, "fehler": "Löschen geht über peBs Assistent ab Version 1.54.0 – bitte den Assistenten "
                                           "aktualisieren."}
        try:
            r = await self.hass.services.async_call(ASSISTENT_DOMAIN, LOESCHEN_DIENST,
                                                    {"paperless_id": int(pid), "herkunft": DOMAIN}, blocking=True,
                                                    context=kontext, return_response=True)
        except Unauthorized:
            return {"ok": False, "fehler": "Löschen dürfen nur Administratoren."}
        except Exception as err:  # noqa: BLE001 – der Assistent startet gerade neu o. Ä.
            _LOGGER.warning("%s: Dokument %s nicht gelöscht: %s", NAME, pid, err)
            return {"ok": False, "fehler": f"Nicht gelöscht: {err}"}
        r = r or {}
        if not r.get("ok"):
            return {"ok": False, "fehler": r.get("fehler") or "Nicht gelöscht."}
        for teil in ("gelesen", "korrekturen", "lesen"):
            self.sp[teil].pop(str(pid), None)
        await self._nach_aenderung()
        return {"ok": True, "text": " ".join(x for x in (r.get("text") or "Gelöscht.",
                                                          "Fehlt der Monat jetzt, steht er unter „Fehlende "
                                                          "Gehaltsabrechnungen“.") if x)}

    async def _lesen(self) -> None:
        """Stand aus peBs Assistent holen und neue Scans schicken (unter der Sperre). Die Werte kommen als Vorschlag
        unter „Zu entscheiden“; übernommen wird erst nach Bestätigung."""
        if not self._lesen_da():
            return
        geaendert = 0
        try:
            r = await self.hass.services.async_call(ASSISTENT_DOMAIN, LESEN_DIENST,
                                                    {"aktion": "stand", "herkunft": DOMAIN},
                                                    blocking=True, return_response=True)
        except Exception as err:  # noqa: BLE001 – der Assistent startet gerade neu o. Ä.
            _LOGGER.warning("%s: Stand von „Claude liest“ nicht abrufbar: %s", NAME, err)
            return
        geaendert += logik.lesen_stand_uebernehmen(self.sp, (r or {}).get("eintraege"))
        if geaendert:
            await self._rechnen()
        anfragen = (self.erg.get("lesen_anfragen") or [])[:LESEN_MAX_JE_LAUF]
        if anfragen:
            pfad = ((await self.ort()).get("eigen") or {}).get("pfad") or ""
            zeit = dt_util.now().isoformat(timespec="seconds")
            for a in anfragen:
                daten = {"aktion": "neu", "herkunft": DOMAIN, "schluessel": a["schluessel"], "titel": a["titel"],
                         "paperless_id": a["pid"], "felder": a["felder"], "hinweis": a["hinweis"],
                         "kontext": a["kontext"], "wann": "sofort", **({"pfad": pfad} if pfad else {})}
                try:
                    antwort = await self.hass.services.async_call(ASSISTENT_DOMAIN, LESEN_DIENST, daten,
                                                                  blocking=True, return_response=True)
                except Exception as err:  # noqa: BLE001
                    _LOGGER.warning("%s: Scan nicht an Claude gegeben: %s", NAME, err)
                    break
                if (antwort or {}).get("ok"):
                    logik.lesen_angefragt(self.sp, a, antwort, zeit)
                    geaendert += 1
                else:
                    _LOGGER.warning("%s: Scan nicht an Claude gegeben: %s", NAME, (antwort or {}).get("fehler"))
        if geaendert:
            self._speichern()
            await self._rechnen()

    async def _lesen_gesperrt(self) -> None:
        async with self._sperre:
            await self._lesen()
        async_dispatcher_send(self.hass, SIGNAL_NEU)

    @callback
    def _lesen_anstossen(self) -> None:
        if "lesen" in self._nachlauf:
            return

        async def los(_jetzt: Any = None) -> None:
            self._nachlauf.pop("lesen", None)
            await self._lesen_gesperrt()

        self._nachlauf["lesen"] = async_call_later(self.hass, LESEN_NACHLAUF_S, los)

    async def _nach_aenderung(self) -> None:
        self._speichern()
        await self._rechnen()
        async_dispatcher_send(self.hass, SIGNAL_NEU)

    def _kurz(self) -> dict[str, Any]:
        offen = self.erg.get("offen") or {}
        return {"abrechnungen": self.paperless.get("abrechnungen", 0), "fehlt": offen.get("fehlt", 0),
                "pruefen": offen.get("pruefen", 0), "stand": self.stand.get("zeit")}

    # ------------------------------------------------------------ Ausgaben

    def daten(self) -> dict[str, Any]:
        """Alles für die Karte."""
        e = self.erg
        return {
            "version": VERSION, "heute": dt_util.now().date().isoformat(), "stand": self.stand,
            "paperless": {k: self.paperless.get(k) for k in ("da", "typen", "abrechnungen", "bescheinigungen",
                                                            "meldebescheinigungen", "offen")},
            "konto": {**(e.get("konto") or {}), "aus": not self.sp["einstellungen"]["konto"]},
            "einstellungen": self.sp["einstellungen"], "nachfrist": NACHFRIST_TAGE,
            "arbeitgeber": e.get("arbeitgeber") or [], "zeilen": e.get("zeilen") or [], "summen": e.get("summen") or {},
            "gesamt": e.get("gesamt") or {}, "jahre": e.get("jahre") or [], "ohne_monat": e.get("ohne_monat") or [],
            "lstb": e.get("lstb") or [], "sv": e.get("sv") or [], "sv_gruende": SV_GRUENDE,
            "hinweise": e.get("hinweise") or [], "offen": e.get("offen") or {},
            "fremde": e.get("fremde") or [], "bank_zugeordnet": e.get("bank_zugeordnet", 0),
            "felder": [{"key": f, "name": FELD_NAMEN[f]} for f in FELDER], "arten": ART_NAMEN, "lstb_namen": LSTB_NAMEN,
            "assistent": self.hass.services.has_service(ASSISTENT_DOMAIN, "offene_dokumente"),
            "lesen": {**(e.get("lesen") or {}), "an": self.sp["einstellungen"]["claude_lesen"], "da": self._lesen_da()},
        }

    def offen(self) -> dict[str, int]:
        return dict(self.erg.get("offen") or {"fehlt": 0, "pruefen": 0})

    # ------------------------------------------------------------ Dienste

    async def async_dienst(self, name: str, d: dict[str, Any], kontext: Any = None) -> dict[str, Any]:
        zeit = dt_util.now().isoformat(timespec="seconds")
        if name == "daten":
            return self.daten()
        if name == "aktualisieren":
            if d.get("neu_lesen"):
                for g in self.sp["gelesen"].values():
                    g["v"] = 0  # beim nächsten Lauf neu lesen
            return await self.aktualisieren("hand")
        if name == "korrektur":
            erg = logik.korrektur_setzen(self.sp, d, zeit)
            if erg.get("ok"):
                await self._nach_aenderung()
            return erg
        if name == "arbeitgeber":
            erg = logik.arbeitgeber_setzen(self.sp, d)
            if erg.get("ok"):
                await self._nach_aenderung()
                if any(k in d for k in ("suchwort", "gleich", "beginn", "aus")) and self.sp["einstellungen"]["konto"]:
                    self.hass.async_create_task(self.aktualisieren("arbeitgeber", {"konto"}))
            return erg
        if name == "einstellungen":
            vorher = copy.deepcopy(self.sp["einstellungen"])
            erg = logik.einstellungen_setzen(self.sp, d)
            if erg.get("ok"):
                await self._nach_aenderung()
                e = self.sp["einstellungen"]
                if (e["typen"], e["typen_lstb"]) != (vorher["typen"], vorher["typen_lstb"]):
                    self.hass.async_create_task(self.aktualisieren("einstellungen"))
                elif e["konto"] != vorher["konto"]:
                    self.hass.async_create_task(self.aktualisieren("einstellungen", {"konto"}))
            return erg
        if name == "diagnose":
            return await self._diagnose(d)
        if name == "verbund_dokumente":  # ab 1.14.0: „Verarbeitet und weitergeleitet an“ im peBs Assistenten
            return {"ok": True, "name": NAME, "karte": KARTE_TYP, "treffer": logik.dokument_orte(self.erg, d.get("bezuege"))}
        if name == "verbund_korrektur":  # ab 1.15.0: im peBs Assistenten zurücknehmen bzw. wieder zählen
            erg, geaendert = logik.dokument_korrektur(self.sp, self.erg, d, zeit)
            if geaendert:
                await self._nach_aenderung()
            return {"name": NAME, **erg}
        if name == "assistent_offen":
            gruppen = copy.deepcopy(self.erg.get("entscheidungen") or [])
            if not d.get("mit_verworfen"):
                for g in gruppen:
                    g["verworfen"] = []
            namen = self._personen_namen()  # ab 1.22.0: „Wessen Abrechnungen?“ mit den Personen aus Home Assistant
            if namen:
                for g in gruppen:
                    if g.get("key") == logik.PERSON_GRUPPE:
                        for e in g["eintraege"]:
                            for f in e.get("felder") or []:
                                if f.get("key") == "person":
                                    f.update(typ="auswahl", hinweis="", optionen=[
                                        {"wert": "", "name": "Bitte wählen …"}, *({"wert": n, "name": n} for n in namen)])
            # ab 1.23.0: „Weitere N Dokumente“ an dieser Frage springt in den Tab „Gehalt“
            reste = [r for g in gruppen if g.get("key") == logik.PERSON_GRUPPE for e in g["eintraege"]
                     for r in e.get("details") or [] if r.get("id") == logik.PERSON_REST]
            if reste and (pfad := ((await self.ort()).get("eigen") or {}).get("pfad")):
                for r in reste:
                    r["link"] = {"pfad": pfad, "text": "Alle im Tab „Gehalt“", "icon": "mdi:open-in-app"}
            return {"ok": True, "name": NAME, "gruppen": gruppen}
        if name == "assistent_entscheiden":
            erg = logik.entscheiden(self.sp, self.erg, str(d.get("gruppe") or ""), str(d.get("id") or ""),
                                    str(d.get("aktion") or ""), d.get("werte") or {}, zeit)
            if erg.get("ok") and erg.get("loeschen"):  # „Dokument überall löschen“ (ab 1.7.0)
                return await self._loeschen(erg["loeschen"], kontext)
            if erg.get("ok"):
                await self._nach_aenderung()
                if erg.get("lesen"):  # „Claude lesen lassen“: gleich an den Assistenten
                    self.hass.async_create_task(self._lesen_gesperrt())
                return {"ok": True, "text": erg.get("text") or "Gespeichert."}
            return {"ok": False, "fehler": erg.get("fehler") or "Nicht gespeichert."}
        return {"ok": False, "fehler": f"Unbekannter Dienst {name}."}

    def _personen_namen(self) -> list[str]:
        """Namen der Personen in Home Assistant, A bis Z – leer, wenn es keine gibt."""
        try:
            namen = {str(st.attributes.get("friendly_name") or st.name or "").strip()
                     for st in self.hass.states.async_all("person")}
        except Exception:  # noqa: BLE001 – dann bleibt das Feld ein Textfeld
            return []
        return sorted((n for n in namen if n), key=str.casefold)

    async def _diagnose(self, d: dict[str, Any]) -> dict[str, Any]:
        """Nur Anzahlen – keine Beträge, Namen oder Texte. Mit layout: Aufbau einer Abrechnung ohne Inhalt."""
        dg = logik.diagnose(self._dokumente(), self.erg)
        dg.update(version=VERSION, stand=self.stand.get("zeit"), fehler=self.stand.get("fehler"),
                  paperless={k: self.paperless.get(k) for k in ("da", "typen", "abrechnungen", "bescheinigungen",
                                                                 "meldebescheinigungen", "offen")},
                  einstellungen={k: v for k, v in self.sp["einstellungen"].items()},
                  korrekturen=len(self.sp["korrekturen"]))
        wahl = d.get("layout")
        if wahl == "alle":
            dg["layouts"] = await self._layouts(bool(d.get("lstb")))
            wahl = None
        if wahl:
            docs = [x for x in self._dokumente() if x.get("doc_art") == ("lstb" if d.get("lstb") else "abrechnung")]
            if str(wahl).isdigit():
                ziel = next((x for x in docs if int(x["id"]) == int(wahl)), None)
            elif wahl == "wenigste":
                ziel = min(docs, key=lambda x: (len(x.get("werte") or {}), x.get("datum") or ""), default=None)
            else:
                ziel = max(docs, key=lambda x: (x.get("datum") or "", x["id"]), default=None)
            zugang = quellen.paperless_zugang(self.hass)
            if ziel is None or zugang is None:
                dg["layout"] = {"fehler": "Kein passendes Dokument oder Paperless nicht eingerichtet."}
            else:
                try:
                    text = await quellen.paperless_text(self.hass, zugang, ziel["id"])
                except quellen.QuellenFehler as err:
                    dg["layout"] = {"fehler": str(err)}
                else:
                    if d.get("lstb"):
                        r = lesen.lstb_lesen(text, "", "")
                        erkannt = {"felder": sorted(r["werte"]), "jahr_aus": r["jahr_quelle"]}
                    else:
                        r = lesen.abrechnung_lesen(text, "", "")
                        erkannt = {"felder": sorted(r["werte"]), "wege": r["quelle"], "jahreswerte": sorted(r["jahr"]),
                                   "monat_aus": r["monat_quelle"], "art": r["art"]}
                    dg["layout"] = {"id": ziel["id"], "zeilen": lesen.maskiert(text), **erkannt}
        return dg

    async def _layouts(self, lstb: bool) -> list[dict[str, Any]]:
        """Aufbau aller Abrechnungen (oder Bescheinigungen) ohne Inhalt – höchstens 12, ohne leere."""
        zugang = quellen.paperless_zugang(self.hass)
        if zugang is None:
            return []
        docs = sorted((x for x in self._dokumente() if x.get("doc_art") == ("lstb" if lstb else "abrechnung")
                       and not x.get("leer")), key=lambda x: (x.get("datum") or "", x["id"]))[:12]
        aus: list[dict[str, Any]] = []
        for nr, x in enumerate(docs, 1):
            try:
                text = await quellen.paperless_text(self.hass, zugang, x["id"])
            except quellen.QuellenFehler as err:
                aus.append({"nr": nr, "id": x["id"], "fehler": str(err)})
                continue
            if lstb:
                r = lesen.lstb_lesen(text, "", "")
                erkannt: dict[str, Any] = {"felder": sorted(r["werte"]), "jahr_aus": r["jahr_quelle"]}
            else:
                r = lesen.abrechnung_lesen(text, x.get("titel") or "", x.get("datum") or "")
                erkannt = {"felder": sorted(r["werte"]), "wege": r["quelle"], "jahreswerte": sorted(r["jahr"]),
                           "monat": r["monat"], "monat_aus": r["monat_quelle"], "art": r["art"]}
            aus.append({"nr": nr, "id": x["id"], **erkannt, "zeilen": lesen.maskiert(text, 70)})
        return aus

    # ------------------------------------------------------------ Wo steht die Karte?

    async def ort(self) -> dict[str, Any]:
        """Wo steht die Karte (für Sprünge aus anderen peBs-Karten)? 10 Minuten gemerkt."""
        if self._orte and time.monotonic() - self._orte_zeit < ORTE_S:
            return self._orte
        gefunden: dict[str, Any] = {}
        try:
            lovelace = self.hass.data.get("lovelace")
            dashboards = getattr(lovelace, "dashboards", None)
            if dashboards is None and isinstance(lovelace, dict):
                dashboards = lovelace.get("dashboards")
            panels = self.hass.data.get("frontend_panels") or {}
            for url_path, dash in list((dashboards or {}).items()):
                try:
                    cfg = await dash.async_load(False)
                except Exception:  # noqa: BLE001 – leeres oder fehlerhaftes Dashboard
                    continue
                if not isinstance(cfg, dict):
                    continue
                basis = url_path or "lovelace"
                panel = panels.get(basis) if isinstance(panels, dict) else None
                dash_titel = str(getattr(panel, "sidebar_title", None) or "").strip() or (
                    "Übersicht" if basis == "lovelace" else basis)
                for nr, ansicht in enumerate(cfg.get("views") or []):
                    if not isinstance(ansicht, dict):
                        continue
                    if any(k["type"] == KARTE_TYP for k in _karten(ansicht)) and "eigen" not in gefunden:
                        name = str(ansicht.get("title") or "").strip()
                        gefunden["eigen"] = {"titel": " › ".join(x for x in (dash_titel, name) if x),
                                             "pfad": f"/{basis}/{ansicht.get('path') or nr}"}
        except Exception:  # noqa: BLE001 – ohne Fundstelle bleibt der Sprung aus
            _LOGGER.debug("%s: Karte in den Dashboards nicht gefunden", NAME, exc_info=True)
        self._orte = gefunden
        self._orte_zeit = time.monotonic()
        return gefunden
