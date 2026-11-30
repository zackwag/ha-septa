"""Constants for the SEPTA integration."""

import logging
from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "septa"
LOGGER = logging.getLogger(__package__)

PLATFORMS = [Platform.BINARY_SENSOR, Platform.EVENT, Platform.SENSOR]

# Entity unique IDs are "<entry unique ID>_<key>"; see _async_migrate_unique_ids.
ENTITY_KEYS = ("service_alert", "long_term_problem", "alert", "next_departure")

CONF_ROUTE_ID = "route_id"
CONF_DIRECTION_ID = "direction_id"
CONF_STOP_ID = "stop_id"
CONF_ORIGIN_STOP_ID = "origin_stop_id"
CONF_DESTINATION_STOP_ID = "destination_stop_id"

# The alerts feed is ~103 KB uncompressed and SEPTA regenerates it every 30 s,
# so conditional requests never return 304: every poll is a full download.
# Every 5 minutes is ~30 MB/day instead of ~150 MB/day at one a minute; alerts
# and cancellations are usually posted well before they matter.
ALERT_SCAN_INTERVAL = timedelta(minutes=5)
DEPARTURE_SCAN_INTERVAL = timedelta(minutes=1)

# Severities that turn the service alert binary sensor on. Lower ones (INFO,
# UNKNOWN_SEVERITY) are standing notices like parking or elevator outages that
# would otherwise keep it on for months; they're still listed in its attributes.
PROBLEM_SEVERITIES = frozenset({"WARNING", "SEVERE"})

# Alerts whose current period runs longer than this go to the "Long-term problem"
# sensor instead of "Service alert". On 2026-11-30, 32 of 122 warning/severe route
# alerts lasted two weeks or less (crashes, contractors), only 2 lasted 2-4 weeks,
# and 88 ran a month to over a year or had no end (construction reroutes, stop
# closures) and would have kept "Service alert" on for months.
LONG_TERM_ALERT = timedelta(days=30)

# Departures listed in the next-departure sensor's attributes.
UPCOMING_DEPARTURES = 5
