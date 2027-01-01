<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="custom_components/programme_tv/brand/dark_logo.png">
  <img src="custom_components/programme_tv/brand/logo.png" alt="Programme TV" width="420">
</picture>

# Programme TV

**The TV guide of your Freebox, in Home Assistant**

[![GitHub release](https://img.shields.io/github/release/cyr-ius/hass-programme-tv)](https://github.com/cyr-ius/hass-programme-tv/releases)
[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![License](https://img.shields.io/github/license/cyr-ius/hass-programme-tv)](LICENSE)

[Installation](#installation) • [Dashboard card](#dashboard-card) • [Media browser](#media-browser) • [Action](#action-programme_tvget_programs) • [Troubleshooting](#troubleshooting)

![TV guide card](docs/images/card.png)

</div>

## Features

- 🗓️ **Dashboard card**: one row per channel, a time axis, light and dark themes,
  desktop and mobile.
- ▶️ **Media browser**: the current program of each channel, then its schedule.
- 🤖 **Action**: the schedule for your automations and scripts.
- 🧹 **No entity created**, whatever the number of channels.

The guide covers the period from now to the end of tomorrow.

> The programs and logos of the screenshots are fictitious.

## Requirements

- A Freebox with the TV service, reachable from Home Assistant on the local network.
- Home Assistant 2026.12.0 or later.

## Installation

1. Install [HACS](https://hacs.xyz/) if it is not already installed.
2. Add this repository in HACS as a custom repository (category **Integration**)
   and download **Programme TV**:

   [![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=cyr-ius&repository=hass-programme-tv&category=integration)

3. Restart Home Assistant.
4. Go to **Settings > Devices & services > Add integration** and search for
   **Programme TV**:

   [![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=programme_tv)

5. Submit the form, then touch the right arrow on the Freebox to authorize
   Home Assistant.
6. Select your channels.

### Configuration parameters

| Parameter | Default                | Description                            |
| --------- | ---------------------- | -------------------------------------- |
| Host      | `mafreebox.freebox.fr` | Hostname or IP address of the Freebox. |
| Port      | `443`                  | HTTPS port of the Freebox.             |

Change them later with **Reconfigure** in the entry menu. The channels are
changed with **Configure**.

## Dashboard card

The card is loaded by the integration: there is no resource to declare. Add it
from the card picker, or in YAML:

```yaml
type: custom:programme-tv-card
title: Ce soir à la télé
channels:
  - France 2
  - Arte
max_height: 500
```

| Option       | Default               | Description                                           |
| ------------ | --------------------- | ----------------------------------------------------- |
| `title`      | `Programme TV`        | Title of the card.                                    |
| `channels`   | All selected channels | Names or identifiers of the channels, in their order. |
| `max_height` | `600`                 | Maximum height of the guide, in pixels.               |

For a wide guide, use a view of type **Panel**.

Jump to the evening with **Ce soir** (_Tonight_), and select a program to read
its details:

![Evening programs](docs/images/card-tonight.png)

![Details of a program](docs/images/card-details.png)

On a phone, the channels are reduced to their logo:

<img src="docs/images/card-mobile.png" alt="Card on a phone, dark theme" width="320">

## Media browser

Open **Media > Programme TV** to see the selected channels and their current
program, then a channel to see its schedule. A channel resolves to the RTSP
stream of the Freebox, which your player must support; web browsers do not.

![Schedule of a channel in the media browser](docs/images/media-browser.png)

## Action `programme_tv.get_programs`

| Field      | Default               | Description                           |
| ---------- | --------------------- | ------------------------------------- |
| `channels` | All selected channels | Names or identifiers of the channels. |
| `start`    | Now                   | Start of the period.                  |
| `end`      | 24 hours after start  | End of the period.                    |

Every program broadcast during the period, even partly, is returned. Example:
send the programs of the evening every day at 19:00.

```yaml
triggers:
  - trigger: time
    at: "19:00:00"
actions:
  - action: programme_tv.get_programs
    data:
      channels:
        - France 2
        - Arte
      start: "{{ today_at('21:00') }}"
      end: "{{ today_at('22:00') }}"
    response_variable: guide
  - action: notify.notify
    data:
      title: Ce soir à la télé
      message: >
        {% for channel in guide.channels %}
        {{ channel.name }} : {{ channel.programs | map(attribute='title') | join(', ') }}
        {% endfor %}
```

Each program has the keys `title`, `subtitle`, `start`, `end`, `category`,
`description`, `season` and `episode`. The unknown ones are `null`.

## Troubleshooting

- **The guide is incomplete after a restart**: only the next hours are loaded
  during the startup, the rest follows in the background. The card is refreshed
  every 5 minutes.
- **The card is not found**: restart Home Assistant after the installation, then
  clear the cache of your browser.
- **Home Assistant asks to authenticate again**: the authorization was removed
  from the Freebox. Follow the steps and touch the right arrow again.

To report an [issue](https://github.com/cyr-ius/hass-programme-tv/issues), enable
the debug logs:

```yaml
logger:
  logs:
    custom_components.programme_tv: debug
```

Attach the diagnostics as well (**Download diagnostics** in the entry menu): the
token and the address of the Freebox are removed from them.

## Development

This repository uses [`uv`](https://docs.astral.sh/uv/):

```bash
uv sync --group dev
uv run pytest
uv run prek run --all-files
```

## License

[MIT](LICENSE)
