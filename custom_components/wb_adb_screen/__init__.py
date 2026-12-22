"""WB ADB Screen: MAC-calibrated ADB real-time screenshot for Android TV / projectors."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import re
import time
from dataclasses import dataclass, field

from homeassistant.components.http import HomeAssistantView
from adb_shell.adb_device_async import AdbDeviceAsync
from adb_shell.transport.tcp_transport_async import TcpTransportAsync
from adb_shell.auth.keygen import keygen
from adb_shell.auth.sign_pythonrsa import PythonRSASigner

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import (
    ATTR_LAST_CAPTURE,
    ATTR_LAST_ERROR,
    ATTR_MAC,
    ATTR_MODEL,
    ATTR_RESOLVED_HOST,
    ATTR_RESOLVED_VIA,
    ATTR_SERIALNO,
    CONF_FALLBACK_HOST,
    CONF_MAC,
    CONF_SCAN_INTERVAL,
    DEFAULT_FALLBACK_HOST,
    DEFAULT_MAC,
    DEFAULT_PORT,
    DOMAIN,
    SERVICE_CAPTURE,
)

_LOGGER = logging.getLogger(__name__)
PLATFORMS = ("image", "sensor")
MAC_RE = re.compile(r"^[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}$")


def normalize_mac(mac: str) -> str:
    return mac.strip().lower().replace("-", ":").replace("_", ":")


def is_ip(value: str | None) -> bool:
    if not value:
        return False
    try:
        ipaddress.ip_address(value.strip())
        return True
    except ValueError:
        return False


def arp_lookup(mac: str) -> str | None:
    """Read /proc/net/arp on the HA host and return the IP bound to MAC."""
    try:
        with open("/proc/net/arp", encoding="utf-8") as f:
            next(f, None)
            for line in f:
                parts = line.split()
                if len(parts) >= 4:
                    ip, _flags, _hwtype, hwaddr = parts[:4]
                    if normalize_mac(hwaddr) == mac and is_ip(ip):
                        return ip
    except OSError:
        pass
    return None


def local_subnet(host: str) -> str | None:
    try:
        net = ipaddress.ip_network(f"{host}/24", strict=False)
        return str(net.network_address)[:-1] if net.version == 4 else None
    except ValueError:
        return None


async def refresh_arp(subnet: str) -> None:
    """Lightly probe port 5555 across the /24 to populate the kernel ARP table."""
    async def probe(last: int) -> None:
        try:
            _reader, writer = await asyncio.wait_for(
                asyncio.open_connection(f"{subnet}{last}", 5555), timeout=0.22
            )
            writer.close()
        except Exception:
            pass

    await asyncio.gather(*(probe(i) for i in range(1, 255)), return_exceptions=True)


@dataclass
class AdbScreenManager:
    hass: HomeAssistant
    entry: ConfigEntry
    name: str
    mac: str
    fallback_host: str
    port: int
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _adb_shell_mod: object | None = None
    _signer: object | None = None
    host: str | None = None
    via: str = "未解析"
    serialno: str = ""
    model: str = ""
    last_capture: float = 0.0
    last_error: str = ""
    png: bytes | None = None

    @property
    def device_id(self) -> str:
        return self.entry.entry_id[:8]

    def _ensure_adb(self) -> tuple[object, object]:
        if self._adb_shell_mod is None:
            from adb_shell.adb_device_async import AdbDeviceAsync
            from adb_shell.transport.tcp_transport_async import TcpTransportAsync
            from adb_shell.auth.keygen import keygen
            from adb_shell.auth.sign_pythonrsa import PythonRSASigner

            key_path = self.hass.config.path(".storage", "wb_adb_screen_adbkey")
            os.makedirs(os.path.dirname(key_path), exist_ok=True)
            if not os.path.exists(key_path):
                keygen(key_path)
            pub = open(key_path + ".pub", encoding="utf-8").read()
            priv = open(key_path, encoding="utf-8").read()
            self._adb_shell_mod = (AdbDeviceAsync, TcpTransportAsync)
            self._signer = PythonRSASigner(pub, priv)
        return self._adb_shell_mod, self._signer

    async def _candidates(self) -> list[tuple[str, str]]:
        """Resolve IP by MAC: device_registry -> ARP -> ARP sweep -> zero-conf -> fallback."""
        out: list[tuple[str, str]] = []
        seen: set[str] = set()

        def add(ip: str | None, via: str) -> None:
            if ip and is_ip(ip) and ip not in seen:
                seen.add(ip)
                out.append((ip, via))

        # 1. HA device registry / device_tracker bound to this MAC
        try:
            dev_reg = dr.async_get(self.hass)
            ent_reg = er.async_get(self.hass)
            for device in dev_reg.devices.values():
                conns = {normalize_mac(c[1]) for c in device.connections if c[0] == dr.CONNECTION_NETWORK_MAC}
                if self.mac not in conns:
                    continue
                for cfg in device.config_entries:
                    e = self.hass.config_entries.async_get_entry(cfg)
                    if e and e.data.get(CONF_HOST):
                        add(e.data[CONF_HOST], "device_registry")
                for ent in ent_reg.entities.values():
                    if ent.device_id == device.id and ent.domain == "device_tracker":
                        st = self.hass.states.get(ent.entity_id)
                        if st:
                            add(st.state, "device_tracker")
                            m = st.attributes.get("mac")
                            if isinstance(m, str):
                                add(m, "device_tracker.mac")
        except Exception as err:  # pragma: no cover
            _LOGGER.debug("device_registry lookup failed: %s", err)

        # 2. Kernel ARP cache
        add(arp_lookup(self.mac), "arp")

        # 3. Refresh ARP cache by probing the local /24, then recheck
        base = self.fallback_host or self.host or local_subnet(out[0][0] if out else "")
        subnet = local_subnet(base or "")
        if subnet:
            await refresh_arp(subnet)
            add(arp_lookup(self.mac), "arp_scan")

        # 4. Previously verified IP
        add(self.host, "cached")

        # 5. Configured fallback
        add(self.fallback_host, "fallback")
        return out

    async def _try_capture(self, host: str, via: str) -> bytes | None:
        (AdbDeviceAsync, TcpTransportAsync), signer = self._ensure_adb()
        device = AdbDeviceAsync(TcpTransportAsync(host, self.port))
        try:
            await device.connect(rsa_keys=[signer], auth_timeout_s=10, read_timeout_s=10)
            # 校验对端确实是我们绑定的那台电视/投影，防止 IP 被别的 ADB 设备占用
            mac_out = (await device.shell("cat /sys/class/net/wlan0/address", decode=False, read_timeout_s=5)).decode("utf-8", "replace").strip().lower()
            if not MAC_RE.match(mac_out):
                mac_out = (await device.shell("ip -o link show wlan0", decode=False, read_timeout_s=5)).decode("utf-8", "replace")
                m = re.search(r"link/ether\s+([0-9a-f:]{17})", mac_out, re.I)
                mac_out = m.group(1).lower() if m else ""
            if normalize_mac(mac_out) != self.mac:
                raise RuntimeError(f"MAC 不匹配：{mac_out or '未知'} != {self.mac}")

            serial = (await device.shell("getprop ro.serialno", decode=False, read_timeout_s=5)).decode("utf-8", "replace").strip()
            model = (await device.shell("getprop ro.product.model", decode=False, read_timeout_s=5)).decode("utf-8", "replace").strip()
            png = await device.shell("screencap -p", decode=False, read_timeout_s=20)
            if not png.startswith(b"\x89PNG"):
                raise RuntimeError("screencap 未返回 PNG")

            self.host = host
            self.via = via
            self.serialno = serial
            self.model = model
            self.last_error = ""
            self.last_capture = time.time()
            self.png = png
            return png
        except Exception as err:
            self.last_error = f"{host}: {type(err).__name__}: {str(err)[:160]}"
            _LOGGER.debug("ADB capture via %s failed: %s", host, self.last_error)
            return None
        finally:
            try:
                await device.close()
            except Exception:
                pass

    async def async_capture(self) -> bytes:
        """Return a fresh PNG, auto-calibrating the device IP by MAC on every miss."""
        async with self._lock:
            candidates = await self._candidates()
            errors = []
            for host, via in candidates:
                png = await self._try_capture(host, via)
                if png is not None:
                    return png
                errors.append(self.last_error)
            self.last_error = " | ".join(errors[:3]) or "未找到设备"
            raise RuntimeError(self.last_error)

    def status(self) -> dict:
        return {
            "name": self.name,
            "id": self.device_id,
            "mac": self.mac,
            "host": self.host,
            "via": self.via,
            "serialno": self.serialno,
            "model": self.model,
            "last_capture": self.last_capture,
            "last_error": self.last_error,
            "bytes": len(self.png) if self.png else 0,
        }


def _manager_by_id(hass: HomeAssistant, device_id: str) -> AdbScreenManager | None:
    for mgr in hass.data.get(DOMAIN, {}).values():
        if isinstance(mgr, AdbScreenManager) and mgr.device_id == device_id:
            return mgr
    return None


class WbAdbCaptureView(HomeAssistantView):
    url = "/api/wb_adb_screen/capture"
    name = "api:wb_adb_screen:capture"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request):
        device_id = request.match_info.get("device_id")
        mgr = _manager_by_id(self.hass, device_id) if device_id else next(
            (m for m in self.hass.data.get(DOMAIN, {}).values() if isinstance(m, AdbScreenManager)), None
        )
        if mgr is None:
            return self.json_message("device not found", status_code=404)
        try:
            png = await mgr.async_capture()
        except Exception as err:
            return self.json_message(str(err), status_code=503)
        from aiohttp import web
        return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "no-store"})


class WbAdbCaptureByIdView(WbAdbCaptureView):
    url = "/api/wb_adb_screen/capture/{device_id}"
    name = "api:wb_adb_screen:capture_by_id"


class WbAdbStatusView(HomeAssistantView):
    url = "/api/wb_adb_screen/status"
    name = "api:wb_adb_screen:status"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request):
        return self.json({
            d.device_id: d.status()
            for d in self.hass.data.get(DOMAIN, {}).values()
            if isinstance(d, AdbScreenManager)
        })


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})
    data = entry.data
    mgr = AdbScreenManager(
        hass=hass,
        entry=entry,
        name=data.get(CONF_NAME, "ADB 屏幕"),
        mac=normalize_mac(data.get(CONF_MAC, DEFAULT_MAC)),
        fallback_host=data.get(CONF_FALLBACK_HOST, DEFAULT_FALLBACK_HOST),
        port=int(data.get(CONF_PORT, DEFAULT_PORT)),
    )
    hass.data[DOMAIN][entry.entry_id] = mgr

    if not hass.data[DOMAIN].get("_views_registered"):
        hass.http.register_view(WbAdbCaptureView(hass))
        hass.http.register_view(WbAdbCaptureByIdView(hass))
        hass.http.register_view(WbAdbStatusView(hass))
        hass.data[DOMAIN]["_views_registered"] = True

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def _capture_service(call: ServiceCall) -> None:
        device_id = call.data.get("device_id")
        targets = [_manager_by_id(hass, device_id)] if device_id else [
            m for m in hass.data[DOMAIN].values() if isinstance(m, AdbScreenManager)
        ]
        for m in targets:
            if m:
                await m.async_capture()

    if not hass.services.has_service(DOMAIN, SERVICE_CAPTURE):
        hass.services.async_register(DOMAIN, SERVICE_CAPTURE, _capture_service)

    entry.async_on_unload(entry.add_update_listener(_reload_entry))
    return True


async def _reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return ok
