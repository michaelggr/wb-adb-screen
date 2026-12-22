"""Constants for WB ADB Screen integration."""

DOMAIN = "wb_adb_screen"
DEFAULT_NAME = "ADB 屏幕"
DEFAULT_MAC = "de:a6:c3:ef:ab:88"
DEFAULT_HOST = "192.168.0.202"
DEFAULT_FALLBACK_HOST = DEFAULT_HOST
DEFAULT_PORT = 5555
DEFAULT_SCAN_INTERVAL = 0  # 0 = 仅按需抓图，不后台轮询

CONF_MAC = "mac"
CONF_FALLBACK_HOST = "fallback_host"
CONF_PORT = "port"
CONF_SCAN_INTERVAL = "scan_interval"

ATTR_MAC = "mac"
ATTR_RESOLVED_HOST = "resolved_host"
ATTR_RESOLVED_VIA = "resolved_via"
ATTR_SERIALNO = "serialno"
ATTR_MODEL = "model"
ATTR_LAST_CAPTURE = "last_capture"
ATTR_LAST_ERROR = "last_error"

SERVICE_CAPTURE = "capture"
