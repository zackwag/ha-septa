# SEPTA for Home Assistant

Home Assistant integration for [SEPTA](https://www.septa.org/): service alerts and next departures for Regional Rail, subway, trolley, and bus routes. Built on [`septa-api`](https://github.com/zackwag/septa-api). Not affiliated with SEPTA.

## Installation

Requires Home Assistant 2026.10 or newer. No account or API key is needed.

1. In HACS, add `https://github.com/zackwag/ha-septa` as a custom repository of type **Integration**.
1. Install **SEPTA** and restart Home Assistant.
1. Go to **Settings → Devices & services → Add integration → SEPTA**.

To install without HACS, download `septa.zip` from the [latest release](https://github.com/zackwag/ha-septa/releases/latest), unzip it into `config/custom_components/septa/`, and restart Home Assistant.

## Setup

Each time you add the integration, you set up one route as its own device:

- **Bus, trolley, subway:** pick the route, a direction, then the stop you board at, e.g. "B1 Northbound · Tasker-Morris".
- **Regional Rail:** pick the line, the station you leave from, then where you're going, e.g. "Paoli/Thorndale Line: Wayne → Suburban Station". The direction follows from the two stations, and trains on any line between them count.

Add the integration again for each route you want to track. To change a route, direction, stop, or stations later, open the entry's menu under **Settings → Devices & services → SEPTA** and choose **Reconfigure**; its entities, history, and automations carry over.

The route, direction, and stop lists come from SEPTA's published schedule data, bundled with [`septa-api`](https://github.com/zackwag/septa-api). A route or stop SEPTA adds shows up after the next update of this integration. If SEPTA renames or drops a route or stop you use, Home Assistant shows a repair asking you to reconfigure it.

## Entities

Each device has four entities.

### Service alert and Long-term problem

Two problem binary sensors split the route's alerts by how long they last:

- **Service alert** covers alerts lasting 30 days or less, like a detour around a crash or a cancelled train.
- **Long-term problem** covers longer ones and alerts with no end date, like a year-long construction reroute or a closed stop.

Without the split, long-running detours would keep a single alert sensor on for months: on 2026-11-30, 88 of SEPTA's 122 warning and severe route alerts ran a month or longer, 20 of them over a year. With it, "notify me when my route has a problem" can watch **Service alert**, and **Long-term problem** turning on is the heads-up about a lasting change.

Each sensor is on while one of its alerts is `WARNING` or `SEVERE`, such as a detour, shuttle bus, or station closure. Informational notices (parking, elevator outages, delay notes) don't turn either on, but every active alert is listed in one sensor's `alerts` attribute with its `alert_id`, `header`, `description`, `severity`, `effect`, `cause`, `url`, `end`, `long_term`, and `detours`.

SEPTA's alerts don't say which direction they affect, but its detour feed (fetched along with alerts, about 7 KB compressed) does, so a bus or trolley detour shows only on the direction it affects, with a `detours` list of where it runs, e.g. Northbound from 11th St & Snyder Ave to 11th St & Moore. Other alerts, and detours SEPTA lists for both directions, show on both. Overnight service alerts (e.g. `B1 OWL`) count toward their daytime route.

These sensors only change when they flip between off and on, so a second alert on a route that already has one doesn't trigger anything. To be told about every new alert, use the alert event below.

### Alert

An event entity that fires `alert_started` when a new alert for the route appears and `alert_ended` when one goes away, with the same alert fields as the sensors' `alerts` attribute as event data. It fires for each alert even while others are active, so it catches a new long-term closure on a route with a year-long detour already in place. Alerts already active when Home Assistant starts are recorded without firing, so a restart doesn't replay them; an alert that starts and ends while Home Assistant is down is missed.

For example, to be notified of each new long-term change on a route:

```yaml
triggers:
  - trigger: state
    entity_id: event.17_southbound_jfk_blvd_15th_st_alert
conditions:
  - condition: template
    value_template: >-
      {{ trigger.to_state.attributes.event_type == 'alert_started'
         and trigger.to_state.attributes.long_term }}
actions:
  - action: notify.notify
    data:
      title: "Route 17: {{ trigger.to_state.attributes.header }}"
      message: "{{ trigger.to_state.attributes.description }}"
```

### Next departure

A timestamp sensor for when the next running trip leaves, including any live delay. Cancelled trips and trips whose time has passed are skipped.

| Attribute | Meaning |
| --- | --- |
| `departs` | When the trip leaves, including any live delay (the sensor's state) |
| `realtime` | `true` if the time is a live prediction, `false` if it's the timetable |
| `scheduled` / `delay_minutes` | The timetable time and the live delay, if any |
| `trip` | SEPTA's trip ID for a bus, trolley, or subway trip; the train number for Regional Rail, e.g. `9584 → 9719` with a transfer |
| `cancelled` | Always `false` for the next departure; flags cancelled trips in `upcoming` |
| `destination` | Where a bus, trolley, or subway trip is headed |
| `line` / `arrives` / `connection_station` | Regional Rail: the train's line, arrival at your destination, and transfer station |
| `cancellation_note` | SEPTA's text for a train cancelled for only part of its run |
| `upcoming` | The next five departures, cancelled ones included and flagged |

The Broad Street and Market-Frankford Lines have no live tracking from SEPTA, so their times always come from the timetable and `realtime` is `false`.

## Data and polling

Alerts are fetched every 5 minutes for all routes together, about 100 KB each time, so a new alert or cancellation can take up to 5 minutes to appear. SEPTA's alert feed can't be fetched only when it changes, so polling it every minute would cost about 150 MB a day; every 5 minutes is about 30 MB. Each route's departures are fetched once a minute: two small requests for a bus, trolley, or subway stop, and one for a Regional Rail station pair.

## Troubleshooting

When reporting a problem, attach the entry's diagnostics: under **Settings → Devices & services → SEPTA**, open the entry's menu and choose **Download diagnostics**. It holds the entry's route and stop, the `septa-api` and schedule data versions, the current departures, and the route's alerts, all public SEPTA data.

## License

MIT. The SEPTA logo in `custom_components/septa/brand/` comes from [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:SEPTA.svg), where it's in the public domain; it's a trademark of SEPTA and is used here only to identify the service.
