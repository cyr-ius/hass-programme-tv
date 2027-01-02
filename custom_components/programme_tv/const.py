"""Constants for the programme_tv integration."""

import socket

DOMAIN = "programme_tv"
CONF_CHANNELS = "channels"
CONF_APP_TOKEN = "app_token"
CONF_REMINDER_DELAY = "reminder_delay"

ATTR_CHANNELS = "channels"
ATTR_START = "start"
ATTR_END = "end"
ATTR_CHANNEL = "channel"
ATTR_TITLE = "title"
ATTR_ENABLED = "enabled"
SERVICE_GET_PROGRAMS = "get_programs"
SERVICE_SET_REMINDER = "set_reminder"
SERVICE_FOLLOW_SHOW = "follow_show"
EVENT_REMINDER = f"{DOMAIN}_reminder"
MAX_CHANNELS = 500
MAX_CHANNEL_LENGTH = 255
MAX_TITLE_LENGTH = 255
# Chosen programs and followed shows, together
MAX_REMINDERS = 200

# Minutes between the notification and the start of the program
DEFAULT_REMINDER_DELAY = 30
MIN_REMINDER_DELAY = 1
MAX_REMINDER_DELAY = 180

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
