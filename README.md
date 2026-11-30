# SEPTA for Home Assistant

Home Assistant integration for [SEPTA](https://www.septa.org/): service alerts and next departures for Regional Rail, subway, trolley, and bus routes. Built on [`septa-api`](https://github.com/zackwag/septa-api). Not affiliated with SEPTA.

## Installation

1. In HACS, add `https://github.com/zackwag/ha-septa` as a custom repository of type **Integration**.
1. Install **SEPTA** and restart Home Assistant.
1. Go to **Settings → Devices & services → Add integration → SEPTA**.

No account or API key is needed.

## Setup

Each time you add the integration, you set up one route as its own device:

- **Bus, trolley, subway:** pick the route, a direction, then the stop you board at, e.g. "B1 Northbound · Tasker-Morris".
- **Regional Rail:** pick the line, the station you leave from, then where you're going, e.g. "Paoli/Thorndale Line: Wayne → Suburban Station". The direction follows from the two stations, and trains on any line between them count.

Add the integration again for each route you want to track.

## Entities

Each device has three entities.

### Service alert and Long-term problem

Two problem binary sensors split the route's alerts by how long they last:

- **Service alert** covers alerts lasting 30 days or less, like a detour around a crash or a cancelled train.
- **Long-term problem** covers longer ones and alerts with no end date, like a year-long construction reroute or a closed stop.

Without the split, long-running detours would keep a single alert sensor on for months: on 2026-11-30, 88 of SEPTA's 122 warning and severe route alerts ran a month or longer, 20 of them over a year. With it, "notify me when my route has a problem" can watch **Service alert**, and **Long-term problem** turning on is the heads-up about a lasting change.

Each sensor is on while one of its alerts is `WARNING` or `SEVERE`, such as a detour, shuttle bus, or station closure. Informational notices (parking, elevator outages, delay notes) don't turn either on, but every active alert is listed in one sensor's `alerts` attribute with its header, description, severity, effect, and end time.

SEPTA's alerts aren't directional, so both directions of a route show the same alerts. Overnight service alerts (e.g. `B1 OWL`) count toward their daytime route.

### Next departure

A timestamp sensor for when the next running trip leaves, including any live delay. Cancelled trips and trips whose time has passed are skipped.

| Attribute | Meaning |
| --- | --- |
| `realtime` | `true` if the time is a live prediction, `false` if it's the timetable |
| `scheduled` / `delay_minutes` | The timetable time and the live delay, if any |
| `destination` | Where a bus, trolley, or subway trip is headed |
| `line` / `arrives` / `connection_station` | Regional Rail: the train's line, arrival at your destination, and transfer station |
| `cancellation_note` | SEPTA's text for a train cancelled for only part of its run |
| `upcoming` | The next five departures, cancelled ones included and flagged |

The Broad Street and Market-Frankford Lines have no live tracking from SEPTA, so their times always come from the timetable and `realtime` is `false`.

## Data and polling

Alerts are fetched once a minute for all routes together (about 100 KB each time). Each route's departures are fetched once a minute: two small requests for a bus, trolley, or subway stop, and one for a Regional Rail station pair.

## License

MIT. The SEPTA logo in `custom_components/septa/brand/` comes from [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:SEPTA.svg), where it's in the public domain; it's a trademark of SEPTA and is used here only to identify the service.
