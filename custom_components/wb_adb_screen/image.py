"""Image entity returning a fresh ADB screencap of the Android TV / projector."""

from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AdbScreenManager
from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    mgr: AdbScreenManager = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([AdbScreenImage(mgr)])


class AdbScreenImage(ImageEntity):
    _attr_has_entity_name = True
    _attr_name = "实时画面"
    _attr_content_type = "image/png"

    def __init__(self, mgr: AdbScreenManager) -> None:
        super().__init__(mgr.hass)
        self._mgr = mgr
        self._attr_unique_id = f"{mgr.device_id}_screen"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, mgr.mac)},
            "name": mgr.name,
            "manufacturer": "Android TV / ADB",
            "model": mgr.model or "ADB Screen",
            "connections": {("mac", mgr.mac)},
        }

    async def async_image(self) -> bytes | None:
        try:
            png = await self._mgr.async_capture()
            self._attr_image_last_updated = datetime.now(timezone.utc)
            self.async_write_ha_state()
            return png
        except Exception as err:  # pragma: no cover
            self._mgr.last_error = str(err)
            return self._mgr.png

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "mac": self._mgr.mac,
            "resolved_host": self._mgr.host,
            "resolved_via": self._mgr.via,
            "capture_url": f"/api/wb_adb_screen/capture/{self._mgr.device_id}",
            "last_capture": datetime.fromtimestamp(self._mgr.last_capture, tz=timezone.utc).isoformat() if self._mgr.last_capture else None,
            "last_error": self._mgr.last_error,
            "serialno": self._mgr.serialno,
            "model": self._mgr.model,
        }
