"""peBs Gehaltsabrechnungen – Liste der Gehaltsabrechnungen mit Prüfung auf Vollständigkeit und Jahressummen.

Die Integration liest die Gehaltsabrechnungen und Lohnsteuerbescheinigungen aus Paperless-ngx (Zugang der
Paperless-ngx-Integration, nur lesend), dazu die Gutschriften aus peBs Kontoauszüge. Hochgeladen wird immer über den
peBs Assistenten; fehlende Abrechnungen und Unklares stehen dort unter „Zu entscheiden“. Karte
``custom:pebs-gehaltsabrechnungen-karte`` (wird automatisch geladen), Sensor ``sensor.pebs_gehaltsabrechnungen``
(Zahl der fehlenden Abrechnungen – keine Beträge). Gehaltsdaten: Standardmäßig dürfen nur Administratoren die Dienste
nutzen.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.typing import ConfigType

from .const import DIENSTE, DOMAIN, KARTE_URL, NAME, NUR_ANTWORT, SIGNAL_NEU, STATIC_URL, WS_ABO, WS_ORT
from .kern import Kern

PLATFORMS = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
# Geprüft wird im Kern (die Karte und der peBs Assistent schicken Texte und Zahlen gemischt)
_DIENST_SCHEMA = vol.Schema({}, extra=vol.ALLOW_EXTRA)

type GehaltConfigEntry = ConfigEntry[Kern]


def _geladen(hass: HomeAssistant) -> Kern | None:
    for eintrag in hass.config_entries.async_entries(DOMAIN):
        if eintrag.state is ConfigEntryState.LOADED:
            return eintrag.runtime_data
    return None


async def _erlaubt(hass: HomeAssistant, call: ServiceCall) -> Kern:
    """Gehaltsdaten: Ist „nur Administratoren“ eingestellt (Standard), dürfen andere Benutzer die Dienste nicht nutzen.
    Aufrufe ohne Benutzer (Automationen, andere Integrationen) sind erlaubt."""
    kern = _geladen(hass)
    if kern is None:
        raise ServiceValidationError(f"{NAME} ist nicht eingerichtet oder noch nicht geladen.")
    if kern.sp["einstellungen"]["nur_admins"] and call.context.user_id:
        benutzer = await hass.auth.async_get_user(call.context.user_id)
        if benutzer is None or not benutzer.is_admin:
            raise Unauthorized(context=call.context)
    return kern


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Dienste und Websocket-Befehle einmalig anmelden (sie greifen auf den geladenen Eintrag zu)."""

    async def _ausfuehren(call: ServiceCall) -> ServiceResponse:
        kern = await _erlaubt(hass, call)
        return await kern.async_dienst(call.service, dict(call.data), call.context)

    for name in DIENSTE:
        hass.services.async_register(
            DOMAIN, name, _ausfuehren, schema=_DIENST_SCHEMA,
            supports_response=SupportsResponse.ONLY if name in NUR_ANTWORT else SupportsResponse.OPTIONAL,
        )
    websocket_api.async_register_command(hass, ws_ort)
    websocket_api.async_register_command(hass, ws_abonnieren)
    return True


@websocket_api.websocket_command({vol.Required("type"): WS_ORT})
@websocket_api.async_response
async def ws_ort(hass: HomeAssistant, connection: Any, msg: dict[str, Any]) -> None:
    """Wo steht die Karte (Dashboard-Pfad und Name)? Für den Sprung aus anderen peBs-Karten."""
    kern = _geladen(hass)
    if kern is None:
        connection.send_error(msg["id"], "nicht_geladen", f"{NAME} ist nicht eingerichtet oder noch nicht geladen.")
        return
    eigen = (await kern.ort()).get("eigen") or {}
    connection.send_result(msg["id"], {"pfad": eigen.get("pfad") or "", "titel": eigen.get("titel") or ""})


@websocket_api.websocket_command({vol.Required("type"): WS_ABO})
@callback
def ws_abonnieren(hass: HomeAssistant, connection: Any, msg: dict[str, Any]) -> None:
    """Meldet der Karte jede Änderung (ohne Inhalt – die Karte holt die Daten dann über den Dienst)."""

    @callback
    def neu() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], {"neu": True}))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_NEU, neu)
    connection.send_result(msg["id"])


async def async_setup_entry(hass: HomeAssistant, entry: GehaltConfigEntry) -> bool:
    kern = Kern(hass, entry)
    await kern.async_laden()
    entry.runtime_data = kern
    entry.async_on_unload(kern.async_stop)
    await _karte_anmelden(hass)
    entry.async_on_unload(lambda: _karte_abmelden(hass))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await kern.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GehaltConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _karte_anmelden(hass: HomeAssistant) -> None:
    """Karte ausliefern und auf allen Dashboards laden (keine Dashboard-Ressource nötig)."""
    merker = hass.data.setdefault(DOMAIN, {})
    if not merker.get("statisch"):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "frontend"), True)]
        )
        merker["statisch"] = True
    frontend.add_extra_js_url(hass, KARTE_URL)
    merker["karte"] = True


def _karte_abmelden(hass: HomeAssistant) -> None:
    merker = hass.data.setdefault(DOMAIN, {})
    if merker.pop("karte", False):
        frontend.remove_extra_js_url(hass, KARTE_URL)
