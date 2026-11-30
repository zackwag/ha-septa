"""Constants for the SEPTA integration."""

import logging
from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "septa"
LOGGER = logging.getLogger(__package__)

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]

CONF_ROUTE_ID = "route_id"
CONF_DIRECTION_ID = "direction_id"
CONF_STOP_ID = "stop_id"
CONF_ORIGIN_STOP_ID = "origin_stop_id"
CONF_DESTINATION_STOP_ID = "destination_stop_id"

ALERT_SCAN_INTERVAL = timedelta(minutes=1)
DEPARTURE_SCAN_INTERVAL = timedelta(minutes=1)

# Severities that turn the service alert binary sensor on. Lower ones (INFO,
# UNKNOWN_SEVERITY) are standing notices like parking or elevator outages that
# would otherwise keep it on for months; they're still listed in its attributes.
PROBLEM_SEVERITIES = frozenset({"WARNING", "SEVERE"})

# Departures listed in the next-departure sensor's attributes.
UPCOMING_DEPARTURES = 5
