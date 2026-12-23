"""Diagnostic sensors for WB ADB Screen."""

from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AdbScreenManager
from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    mgr: AdbScreenManager = hass.data[DOMAIN][entry.entry_id]
    device_info = {
        "identifiers": {(DOMAIN, mgr.mac)},
        "name": mgr.name,
        "manufacturer": "Android TV / ADB",
        "connections": {("mac", mgr.mac)},
    }
    async_add_entities([
        _ResolvedIpSensor(mgr, device_info),
        _ResolvedViaSensor(mgr, device_info),
        _LastCaptureSensor(mgr, device_info),
    ])


class _Base(SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, mgr: AdbScreenManager, device_info: dict, key: str, name: str) -> None:
        self._mgr = mgr
        self._attr_unique_id = f"{mgr.device_id}_{key}"
        self._attr_name = name
        self._attr_device_info = device_info
        self._attr_should_poll = True

    @property
    def native_value(self):
        return None


class _ResolvedIpSensor(_Base):
    def __init__(self, mgr, di):
        super().__init__(mgr, di, "ip", "解析 IP")

    @property
    def native_value(self):
        return self._mgr.host

    @property
    def extra_state_attributes(self):
        return {"mac": self._mgr.mac, "via": self._mgr.via, "serialno": self._mgr.serialno, "model": self._mgr.model}


class _ResolvedViaSensor(_Base):
    def __init__(self, mgr, di):
        super().__init__(mgr, di, "via", "IP 校准方式")

    @property
    def native_value(self):
        return self._mgr.via


class _LastCaptureSensor(_Base):
    def __init__(self, mgr, di):
        super().__init__(mgr, di, "last_capture", "最近抓图")
        self._attr_device_class = "timestamp"

    @property
    def native_value(self):
        if not self._mgr.last_capture:
            return None
        return datetime.fromtimestamp(self._mgr.last_capture, tz=timezone.utc)

    @property
    def extra_state_attributes(self):
        return {
            "last_error": self._mgr.last_error,
            "bytes": len(self._mgr.png) if self._mgr.png else 0,
            "dlp_enable": self._mgr.dlp_enable,
            "power_state": self._mgr.power_state,
            "blank": self._mgr.blank,
        }
