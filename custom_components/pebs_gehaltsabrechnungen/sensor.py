"""Sensor: Zahl der fehlenden Gehaltsabrechnungen – ohne Beträge (die sieht nur, wer die Karte öffnen darf)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, NAME, SIGNAL_NEU, VERSION


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([FehltSensor(entry)])


class FehltSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_icon = "mdi:file-alert-outline"
    _attr_native_unit_of_measurement = "Abrechnungen"
    _unrecorded_attributes = frozenset({"stand", "version", "dokumente", "bescheinigungen"})

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{DOMAIN}_fehlend"
        self.entity_id = f"sensor.{DOMAIN}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name=NAME,
                                            entry_type=DeviceEntryType.SERVICE, sw_version=VERSION,
                                            manufacturer="peBs")

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_NEU, self._neu))

    @callback
    def _neu(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> int | None:
        kern = getattr(self._entry, "runtime_data", None)
        if kern is None or not kern.erg:
            return None
        return int(kern.offen().get("fehlt", 0))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        kern = getattr(self._entry, "runtime_data", None)
        if kern is None:
            return {}
        return {"zu_pruefen": int(kern.offen().get("pruefen", 0)),
                "dokumente": kern.paperless.get("abrechnungen", 0),
                "bescheinigungen": kern.paperless.get("bescheinigungen", 0),
                "stand": kern.stand.get("zeit"), "version": VERSION}
