"""Quellen: Paperless-ngx (Gehaltsabrechnungen, Lohnsteuerbescheinigungen) und peBs Kontoauszüge (Gutschriften).

Es werden keine eigenen Zugangsdaten gespeichert – Adresse und Token kommen aus der Paperless-ngx-Integration von
Home Assistant. Gelesen wird nur. Die Gutschriften holt der Dienst ``pebs_kontoauszuege.buchungen`` (nur Eingänge,
gesucht mit dem Suchwort des Arbeitgebers).
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import lesen
from .const import (
    KONTO_DIENST,
    KONTO_DOMAIN,
    KONTO_SEITE,
    KONTO_SEITEN_MAX,
    PAPERLESS_DOMAIN,
    PAPERLESS_MAX,
    PAPERLESS_SEITE,
    TEXT_MAX,
    TITEL_SUCHE,
    ZEITLIMIT_S,
)

_LOGGER = logging.getLogger(__name__)
_FELDER = "id,title,created,created_date,modified,added,correspondent,document_type"
_TITEL_ANFANG = re.compile(r"^\W*(?:(?:gehalts|lohn|entgelt|verdienst|bez(?:ü|ue)ge)\w*abrechnung|"
                           r"lohnsteuerbescheinigung|lohnsteuerkarte|(?:sv-)?meldebescheinigung|jahresmeldung|meldung\s+zur\s+sozial)", re.IGNORECASE)


class QuellenFehler(Exception):
    """Eine Quelle ist nicht erreichbar oder liefert Unerwartetes."""


# ---------------------------------------------------------------- Paperless-ngx

def paperless_zugang(hass: HomeAssistant) -> dict[str, Any] | None:
    """Adresse und Token aus der Paperless-ngx-Integration (der geladene Eintrag zuerst)."""
    eintraege = sorted(hass.config_entries.async_entries(PAPERLESS_DOMAIN),
                       key=lambda e: e.state is not ConfigEntryState.LOADED)
    for e in eintraege:
        d = dict(e.data or {})
        url = str(d.get("url") or "").strip().rstrip("/")
        token = str(d.get("api_key") or d.get("token") or "").strip()
        if url and token:
            return {"url": url, "token": token, "ssl": bool(d.get("verify_ssl", True))}
    return None


def _kopf(zugang: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Token {zugang['token']}", "Accept": "application/json"}


async def _json(hass: HomeAssistant, zugang: dict[str, Any], pfad: str, params: dict[str, Any] | None = None) -> Any:
    session = async_get_clientsession(hass, verify_ssl=zugang["ssl"])
    url = pfad if pfad.startswith("http") else f"{zugang['url']}{pfad}"
    try:
        async with asyncio.timeout(ZEITLIMIT_S):
            async with session.get(url, headers=_kopf(zugang), params=params) as antwort:
                if antwort.status in (401, 403):
                    raise QuellenFehler(f"Paperless lehnt den Zugang ab ({antwort.status}) – Token in der "
                                        "Paperless-ngx-Integration prüfen.")
                if antwort.status >= 400:
                    raise QuellenFehler(f"Paperless antwortet mit Fehler {antwort.status}.")
                return await antwort.json(content_type=None)
    except TimeoutError as err:
        raise QuellenFehler("Paperless antwortet nicht.") from err
    except QuellenFehler:
        raise
    except Exception as err:  # noqa: BLE001 – Netzwerkfehler nur melden
        raise QuellenFehler(f"Paperless nicht erreichbar: {err}") from err


async def _namen(hass: HomeAssistant, zugang: dict[str, Any], art: str) -> dict[int, str]:
    aus: dict[int, str] = {}
    pfad: str | None = f"/api/{art}/"
    params: dict[str, Any] | None = {"page_size": 1000}
    for _ in range(20):
        if not pfad:
            break
        daten = await _json(hass, zugang, pfad, params) or {}
        for x in daten.get("results") or []:
            if x.get("id") is not None:
                aus[int(x["id"])] = str(x.get("name") or "")
        pfad, params = daten.get("next"), None
    return aus


async def paperless_dokumente(hass: HomeAssistant, zugang: dict[str, Any], typen: list[str],
                              typen_lstb: list[str]) -> dict[str, Any]:
    """Alle Gehaltsabrechnungen, Lohnsteuer- und Meldebescheinigungen: über den Dokumenttyp (Name passt) und über den Titel.
    Antwort: dokumente (nur Angaben, ohne Text), typen (gefundene Dokumenttypen mit Art), vollstaendig."""
    doktypen = await _namen(hass, zugang, "document_types")
    korrespondenten = await _namen(hass, zugang, "correspondents")
    art_je_typ = {i: lesen.typ_art(n, typen, typen_lstb) for i, n in doktypen.items()}
    passende = {i: a for i, a in art_je_typ.items() if a}
    gefunden: dict[int, dict[str, Any]] = {}
    vollstaendig = True

    def eintrag(x: dict[str, Any]) -> dict[str, Any] | None:
        typ_id = x.get("document_type")
        art = passende.get(int(typ_id)) if typ_id is not None else ""
        titel = str(x.get("title") or "")
        if not art:
            # über den Titel: ohne Dokumenttyp jeder passende Titel, mit anderem Typ nur ein eindeutiger Anfang
            # („Gehaltsabrechnung Mai 2026“ – nicht „Rechnung zur Lohnabrechnung“)
            if typ_id is None or _TITEL_ANFANG.match(titel):
                art = lesen.titel_art(titel)
        if not art:
            return None
        datum = str(x.get("created_date") or x.get("created") or "")[:10]
        return {
            "id": int(x["id"]), "titel": titel[:200], "datum": datum, "geaendert": str(x.get("modified") or ""),
            "hinzugefuegt": str(x.get("added") or "")[:10],
            "korrespondent": korrespondenten.get(int(x["correspondent"]), "") if x.get("correspondent") else "",
            "typ": doktypen.get(int(typ_id), "") if typ_id is not None else "", "doc_art": art,
            "url": f"{zugang['url']}/documents/{int(x['id'])}/details",
        }

    async def seiten(params: dict[str, Any]) -> None:
        nonlocal vollstaendig
        pfad: str | None = "/api/documents/"
        p: dict[str, Any] | None = {**params, "page_size": PAPERLESS_SEITE, "fields": _FELDER, "ordering": "-created"}
        while pfad:
            if len(gefunden) >= PAPERLESS_MAX:
                vollstaendig = False
                return
            daten = await _json(hass, zugang, pfad, p) or {}
            for x in daten.get("results") or []:
                if x.get("id") is None:
                    continue
                e = eintrag(x)
                if e:
                    gefunden[e["id"]] = e
            pfad, p = daten.get("next"), None

    if passende:
        ids = sorted(passende)
        for i in range(0, len(ids), 50):
            await seiten({"document_type__id__in": ",".join(str(x) for x in ids[i:i + 50])})
    for wort in TITEL_SUCHE:
        await seiten({"title__icontains": wort})
    anzahl: dict[int, int] = {}
    for d in gefunden.values():
        for i, n in doktypen.items():
            if n == d["typ"]:
                anzahl[i] = anzahl.get(i, 0) + 1
    typen_info = [{"name": doktypen[i], "art": a, "anzahl": anzahl.get(i, 0)} for i, a in sorted(passende.items())]
    return {"dokumente": list(gefunden.values()), "typen": typen_info, "vollstaendig": vollstaendig}


async def paperless_text(hass: HomeAssistant, zugang: dict[str, Any], pid: int) -> str:
    daten = await _json(hass, zugang, f"/api/documents/{int(pid)}/") or {}
    return str(daten.get("content") or "")[:TEXT_MAX]


# ---------------------------------------------------------------- peBs Kontoauszüge

async def _dienst(hass: HomeAssistant, domain: str, dienst: str, daten: dict[str, Any]) -> dict[str, Any] | None:
    if not hass.services.has_service(domain, dienst):
        return None
    try:
        async with asyncio.timeout(ZEITLIMIT_S):
            antwort = await hass.services.async_call(domain, dienst, daten, blocking=True, return_response=True)
    except TimeoutError as err:
        raise QuellenFehler(f"{domain}.{dienst} hat nicht rechtzeitig geantwortet.") from err
    except Exception as err:  # noqa: BLE001 – jede Störung der Quelle nur melden
        raise QuellenFehler(f"{domain}.{dienst}: {err}") from err
    return antwort if isinstance(antwort, dict) else {}


_GEHALT_KATEGORIE = re.compile(r"lohn|gehalt|bez(?:ü|ue)ge|besoldung|verdienst", re.IGNORECASE)
_NICHT_GEHALT = re.compile(r"kinder|rente|pension|arbeitslos|kranken|eltern", re.IGNORECASE)


def _gutschrift(b: Any) -> dict[str, Any] | None:
    if isinstance(b, dict) and b.get("id") and b.get("datum") and isinstance(b.get("betrag"), (int, float)):
        return {"id": str(b["id"]), "datum": str(b["datum"])[:10], "betrag": float(b["betrag"]),
                "gegenpartei": str(b.get("gegenpartei") or "")[:80], "zweck": str(b.get("zweck") or "")[:400],
                "konto": str(b.get("konto") or "")[:60]}
    return None


async def gehalt_gutschriften(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Alle Gehaltseingänge aus peBs Kontoauszüge: Gutschriften der Kategorien mit Lohn/Gehalt im Namen (Finanzguru:
    „Einnahmen/Lohn / Gehalt“) – über alle Jahre."""
    namen = (await _dienst(hass, KONTO_DOMAIN, "daten", {"teile": ["kategorien_namen"]}) or {}).get(
        "kategorien_namen") or []
    kategorien = [str(n) for n in namen if _GEHALT_KATEGORIE.search(str(n)) and not _NICHT_GEHALT.search(str(n))]
    aus: dict[str, dict[str, Any]] = {}
    for kategorie in kategorien:
        for seite in range(1, KONTO_SEITEN_MAX + 1):
            r = await _dienst(hass, KONTO_DOMAIN, KONTO_DIENST, {
                "kategorie": kategorie, "richtung": "ein", "auswertung": True, "pro_seite": KONTO_SEITE,
                "seite": seite}) or {}
            for b in r.get("buchungen") or []:
                g = _gutschrift(b)
                if g:
                    aus[g["id"]] = g
            if seite >= int(r.get("seiten") or 1):
                break
    return sorted(aus.values(), key=lambda g: g["datum"])


async def konto_gutschriften(hass: HomeAssistant, suche: dict[str, str], von: str) -> dict[str, Any]:
    """Gutschriften je Arbeitgeber (suche: Kennung → Suchwort) seit „von“ (JJJJ-MM-TT)."""
    if not hass.services.has_service(KONTO_DOMAIN, KONTO_DIENST):
        return {"da": False, "je_ag": {}}
    je_ag: dict[str, list[dict[str, Any]]] = {}
    for key, wort in suche.items():
        wort = str(wort or "").strip()
        if len(wort) < 3:
            continue
        liste: dict[str, dict[str, Any]] = {}
        for seite in range(1, KONTO_SEITEN_MAX + 1):
            r = await _dienst(hass, KONTO_DOMAIN, KONTO_DIENST, {
                "suche": wort, "richtung": "ein", "von": von, "auswertung": True, "pro_seite": KONTO_SEITE,
                "seite": seite}) or {}
            for b in r.get("buchungen") or []:
                g = _gutschrift(b)
                if g:
                    liste[g["id"]] = g
            if seite >= int(r.get("seiten") or 1):
                break
        je_ag[key] = sorted(liste.values(), key=lambda b: b["datum"])
    return {"da": True, "je_ag": je_ag, "gehalt": await gehalt_gutschriften(hass)}
