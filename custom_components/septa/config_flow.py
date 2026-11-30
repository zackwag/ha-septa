"""Config flow for the SEPTA integration."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from septa_api import (
    Catalog,
    Route,
    RouteDirection,
    SeptaClient,
    SeptaError,
    SeptaRequestError,
    load_catalog,
)

from .const import (
    CONF_DESTINATION_STOP_ID,
    CONF_DIRECTION_ID,
    CONF_ORIGIN_STOP_ID,
    CONF_ROUTE_ID,
    CONF_STOP_ID,
    DOMAIN,
    LOGGER,
)


def _select(options: list[tuple[str, str]]) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[SelectOptionDict(value=value, label=label) for value, label in options],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


def _route_sort_key(route: Route) -> tuple[bool, list[str | int]]:
    # Regional Rail first, then the rest in natural order (2 before 17 before B1).
    parts = re.split(r"(\d+)", route.short_name)
    return route.feed != "rail", [int(p) if p.isdigit() else p for p in parts]


def _route_label(route: Route) -> str:
    return route.long_name if route.feed == "rail" else f"{route.short_name}: {route.long_name}"


class SeptaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up one SEPTA route: a direction and stop, or a Regional Rail station pair."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._catalog: Catalog | None = None
        self._route: Route | None = None
        self._direction: RouteDirection | None = None
        self._origin: str | None = None

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change an entry's route, direction, stop, or stations, keeping its entities."""
        return await self.async_step_user()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pick a route."""
        if self._catalog is None:
            self._catalog = await self.hass.async_add_executor_job(load_catalog)
        if user_input is not None:
            self._route = self._catalog.routes[user_input[CONF_ROUTE_ID]]
            if self._route.feed == "rail":
                return await self.async_step_origin()
            return await self.async_step_direction()

        routes = sorted(self._catalog.routes.values(), key=_route_sort_key)
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_ROUTE_ID): _select([(r.id, _route_label(r)) for r in routes])}
            ),
        )

    async def async_step_direction(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a bus, trolley, or subway direction."""
        assert self._route is not None
        if user_input is not None:
            self._direction = next(
                d for d in self._route.directions if str(d.id) == user_input[CONF_DIRECTION_ID]
            )
            return await self.async_step_stop()

        options = [(str(d.id), f"{d.name} to {d.destination}") for d in self._route.directions]
        return self.async_show_form(
            step_id="direction",
            data_schema=vol.Schema({vol.Required(CONF_DIRECTION_ID): _select(options)}),
            description_placeholders={"route": _route_label(self._route)},
        )

    async def async_step_stop(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pick the stop to track departures from."""
        assert self._catalog and self._route and self._direction
        route, direction, stops = self._route, self._direction, self._catalog.stops
        errors: dict[str, str] = {}
        if user_input is not None:
            stop_id = user_input[CONF_STOP_ID]
            if duplicate := await self._claim_unique_id(f"{route.id}_{direction.id}_{stop_id}"):
                return duplicate
            errors = await self._validate(
                lambda client: client.async_get_stop_departures(stop_id, route.id, results=1)
            )
            if not errors:
                return self._finish(
                    title=f"{route.short_name} {direction.name} · {stops[stop_id]}",
                    data={
                        CONF_ROUTE_ID: route.id,
                        CONF_DIRECTION_ID: direction.id,
                        CONF_STOP_ID: stop_id,
                    },
                )

        options = [(stop_id, stops[stop_id]) for stop_id in direction.stop_ids]
        return self.async_show_form(
            step_id="stop",
            data_schema=vol.Schema({vol.Required(CONF_STOP_ID): _select(options)}),
            description_placeholders={"route": f"{route.short_name} {direction.name}"},
            errors=errors,
        )

    async def async_step_origin(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pick the Regional Rail station to depart from."""
        assert self._catalog and self._route
        if user_input is not None:
            self._origin = user_input[CONF_ORIGIN_STOP_ID]
            return await self.async_step_destination()

        stop_ids = list(dict.fromkeys(s for d in self._route.directions for s in d.stop_ids))
        return self.async_show_form(
            step_id="origin",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ORIGIN_STOP_ID): _select(
                        [(s, self._catalog.stops[s]) for s in stop_ids]
                    )
                }
            ),
            description_placeholders={"route": self._route.long_name},
        )

    async def async_step_destination(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick the Regional Rail station to travel to; the direction follows from the pair."""
        assert self._catalog and self._route and self._origin
        route, origin, stops = self._route, self._origin, self._catalog.stops
        # Only stations after the origin in some direction, so the direction is
        # always known: destination -> the direction it was offered from.
        reachable: dict[str, RouteDirection] = {}
        for direction in route.directions:
            if origin in direction.stop_ids:
                after = direction.stop_ids[direction.stop_ids.index(origin) + 1 :]
                for stop_id in after:
                    reachable.setdefault(stop_id, direction)

        errors: dict[str, str] = {}
        if user_input is not None:
            destination = user_input[CONF_DESTINATION_STOP_ID]
            if duplicate := await self._claim_unique_id(f"{route.id}_{origin}_{destination}"):
                return duplicate
            errors = await self._validate(
                lambda client: client.async_get_next_to_arrive(
                    stops[origin], stops[destination], results=1
                )
            )
            if not errors:
                return self._finish(
                    title=f"{route.long_name}: {stops[origin]} → {stops[destination]}",
                    data={
                        CONF_ROUTE_ID: route.id,
                        CONF_DIRECTION_ID: reachable[destination].id,
                        CONF_ORIGIN_STOP_ID: origin,
                        CONF_DESTINATION_STOP_ID: destination,
                    },
                )

        return self.async_show_form(
            step_id="destination",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DESTINATION_STOP_ID): _select(
                        [(s, f"{stops[s]} ({d.name})") for s, d in reachable.items()]
                    )
                }
            ),
            description_placeholders={"origin": stops[origin]},
            errors=errors,
        )

    async def _claim_unique_id(self, unique_id: str) -> ConfigFlowResult | None:
        """Set the flow's unique ID; an abort if another entry already tracks it.

        Reconfiguring an entry onto its own route and stop isn't a duplicate.
        """
        await self.async_set_unique_id(unique_id)
        if self.source != SOURCE_RECONFIGURE:
            self._abort_if_unique_id_configured()
            return None
        current = self._get_reconfigure_entry()
        if any(
            e.unique_id == unique_id and e.entry_id != current.entry_id
            for e in self._async_current_entries(include_ignore=False)
        ):
            return self.async_abort(reason="already_configured")
        return None

    def _finish(self, title: str, data: dict[str, Any]) -> ConfigFlowResult:
        """Create the entry, or update the one being reconfigured and reload it."""
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_reload_and_abort(
                self._get_reconfigure_entry(), unique_id=self.unique_id, title=title, data=data
            )
        return self.async_create_entry(title=title, data=data)

    async def _validate(self, call: Callable[[SeptaClient], Awaitable[Any]]) -> dict[str, str]:
        """Make one request so a bad stop or an outage shows up now, not after setup."""
        try:
            await call(SeptaClient(async_get_clientsession(self.hass)))
        except SeptaRequestError:
            return {"base": "invalid_stop"}
        except SeptaError:
            return {"base": "cannot_connect"}
        except Exception:  # noqa: BLE001
            LOGGER.exception("Unexpected error validating SEPTA stop")
            return {"base": "unknown"}
        return {}
