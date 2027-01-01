"""Constants for the programme_tv integration."""

import socket

DOMAIN = "programme_tv"
CONF_CHANNELS = "channels"
CONF_APP_TOKEN = "app_token"

ATTR_CHANNELS = "channels"
ATTR_START = "start"
ATTR_END = "end"
SERVICE_GET_PROGRAMS = "get_programs"
MAX_CHANNELS = 500
MAX_CHANNEL_LENGTH = 255

LOGO_URL = f"/api/{DOMAIN}/logo"
CARD_FILENAME = "programme-tv-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILENAME}"

DEFAULT_HOST = "mafreebox.freebox.fr"
DEFAULT_PORT = 443

APP_DESC = {
    "app_id": "hass_programme_tv",
    "app_name": "Home Assistant Programme TV",
    "app_version": "1.0.0",
    "device_name": socket.gethostname(),
}
API_VERSION = "v6"
