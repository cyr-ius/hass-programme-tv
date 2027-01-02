<div align="center">

<img src="custom_components/programme_tv/brand/dark_icon.png" alt="" width="128">

# Programme TV

**The TV guide of your Freebox, in Home Assistant**

[![GitHub release](https://img.shields.io/github/release/cyr-ius/hass-programme-tv)](https://github.com/cyr-ius/hass-programme-tv/releases)
[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![License](https://img.shields.io/github/license/cyr-ius/hass-programme-tv)](LICENSE)

[Installation](#installation) • [Dashboard card](#dashboard-card) • [Media browser](#media-browser) • [Reminders](#reminders) • [Recordings](#recordings) • [Action](#action-programme_tvget_programs) • [Troubleshooting](#troubleshooting)

![TV guide card](docs/images/card.png)

</div>

## Features

- 🗓️ **Dashboard card**: one row per channel, a time axis, light and dark themes,
  desktop and mobile.
- ▶️ **Media browser**: the current program of each channel, then its schedule.
- 🤖 **Action**: the schedule for your automations and scripts.
- 🔔 **Reminders**: be notified before a program, or before each broadcast of a show.
- ⏺️ **Recordings**: schedule them in the cloud of Free TV, from the card (optional).
- 🧹 **A single entity**, whatever the number of channels.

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

Change them later with **Reconfigure** in the entry menu. The channels, the
reminder delay and the recordings are changed with **Configure**.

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

For a wide guide, use a view of type **Panel**: the guide then fills the height
of the view, unless `max_height` is set.

Jump to the evening with **Ce soir** (_Tonight_), and select a program to read
its details:

![Evening programs](docs/images/card-tonight.png)

![Details of a program](docs/images/card-details.png)

On a phone, the channels are reduced to their logo:

<img src="docs/images/card-mobile.png" alt="Card on a phone, dark theme" width="320">

## Reminders

Select a program in the card, then:

- **Me le rappeler** (_Remind me_): this broadcast only. Choose as many programs
  as you want.
- **Suivre l'émission** (_Follow the show_): every broadcast to come, until you
  stop following it.

A bell marks these programs in the guide. A persistent notification is shown 30
minutes before the start, or at once if the program starts sooner. Change this
delay with **Configure** in the entry menu.

The reminders are shared by all the users of Home Assistant, and kept after a
restart. Things to know about the followed shows:

- A show is recognized by its exact title on the same channel: a rerun is
  notified too.
- The broadcasts are found as the guide goes on, until the end of tomorrow.
- The schedule already loaded is read again every 12 hours: a last-minute change
  may be missed.

### Your own notifications

The event `programme_tv_reminder` is fired with each notification. It has the
keys of a program (see the [action](#action-programme_tvget_programs)), with
`channel`, `channel_id` and `followed`:

```yaml
triggers:
  - trigger: event
    event_type: programme_tv_reminder
actions:
  - action: notify.notify
    data:
      title: "{{ trigger.event.data.title }}"
      message: >
        {{ trigger.event.data.channel }} à
        {{ as_datetime(trigger.event.data.start).strftime('%H:%M') }}
```

The sensor **Next reminder** gives the start of the next program. Its attributes
are `title`, `channel`, `reminders` (all the programs to come) and
`followed_shows`. Prefer the event to send notifications: the sensor only follows
one program at a time, and would miss those starting close together.

### Actions

| Action                      | Fields                        | Description                            |
| --------------------------- | ----------------------------- | -------------------------------------- |
| `programme_tv.set_reminder` | `channel`, `start`, `enabled` | Remind of the program starting then.   |
| `programme_tv.follow_show`  | `channel`, `title`, `enabled` | Follow a show, even not yet scheduled. |

Set `enabled` to `false` to cancel. Use `follow_show` this way to stop following
a show which is no longer in the guide.

## Recordings

The programs can be recorded by **Free TV** (formerly OQEE), the television
application of the recent Freebox players. The recordings are kept by Free in the
cloud: find them in the application, on any device. The disk of the Freebox is not
used.

> [!WARNING]
> Free does not document this API, and may change or block it at any time. This
> project is not affiliated with Free. Check your important recordings in the Free
> TV application.

Requirements:

- a Freebox subscription which includes the recording;
- Home Assistant connected to the Internet through this Freebox, without VPN: Free
  recognizes you by your IP address, there is no password.

In the entry menu, select **Configure** and enable **Record with Free TV**. Then
select an upcoming program in the card, and **Enregistrer** (_Record_). A red dot
marks the recorded programs, including those chosen on the television, which appear
within 15 minutes.

| Option                      | Default  | Description                               |
| --------------------------- | -------- | ----------------------------------------- |
| Record with Free TV         | Disabled | Shows the button, and enables the action. |
| Recorded before the program | 5 min    | From 0 to 60 minutes.                     |
| Recorded after the program  | 10 min   | From 0 to 60 minutes.                     |

- The margins count in your recording quota. A recording which would exceed your
  current limit is refused: the integration never raises this limit, since Free may
  charge for it.
- All the users of Home Assistant can schedule and cancel the recordings.
- Only the programs to come can be cancelled: a recording already made is deleted
  from the Free TV application.
- Free TV limits a recording to 4 hours.

For your automations, the action `programme_tv.set_recording` has the fields
`channel`, `start` and `enabled`, like `programme_tv.set_reminder`:

```yaml
actions:
  - action: programme_tv.set_recording
    data:
      channel: France 2
      start: "2027-01-01 21:10:00"
```

## Media browser

Open **Media > Programme TV** to see the selected channels and their current
program, then a channel to see its schedule.

In a web browser, the integration converts the stream of the Freebox to HLS with
the `ffmpeg` of Home Assistant. Allow a few seconds for a channel to start. The
Freebox only sends its video over UDP, to the machine which asks for it: in
Docker, Home Assistant needs the `host` network mode, and it must not be behind
another router. The video is encoded again, as the browsers cannot decode
the one of the Freebox: this takes about one core of a recent computer for each
channel being watched, and may be too much for a Raspberry Pi. It stops a few
seconds after the last viewer. Several channels watched at the same time may lose
some of their video.
The audio description is left out.

A media player receives the RTSP stream of the Freebox, which it must support.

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
`description`, `season` and `episode`. The unknown ones are `null`. `reminder` and
`followed` tell if the program was chosen, or if its show is followed. `recording`
tells if it is recorded by Free TV, and is `null` when this option is disabled.

## Troubleshooting

- **The guide is incomplete after a restart**: only the next hours are loaded
  during the startup, the rest follows in the background. The card is refreshed
  every 5 minutes.
- **A channel does not start in Media**: look for
  `custom_components.programme_tv.player` in the logs of Home Assistant. Only the channels that the Freebox broadcasts
  without protection can be played. The streams of the Free TV website are
  encrypted (DRM): Home Assistant cannot play them.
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
