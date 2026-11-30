"""Tests for the SEPTA config flow, against the real bundled catalog."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry
from septa_api import SeptaConnectionError, SeptaRequestError

from custom_components.septa.const import DOMAIN

# Catalog IDs: route 17 Southbound (direction 1) serves JFK Blvd & 15th St;
# on PAO, Wayne comes before Suburban Station inbound (direction 0).
WAYNE, SUBURBAN = "90511", "90005"


@pytest.fixture(autouse=True)
def _skip_setup():
    """Keep the created entry from being set up, so only the flow's requests count."""
    with patch("custom_components.septa.async_setup_entry", return_value=True):
        yield


async def _start(hass: HomeAssistant, route_id: str):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"route_id": route_id})


def _options(result, key: str) -> dict[str, str]:
    selector = result["data_schema"].schema[key]
    return {o["value"]: o["label"] for o in selector.config["options"]}


async def test_bus_flow(hass: HomeAssistant, client):
    result = await _start(hass, "17")
    assert result["step_id"] == "direction"
    assert _options(result, "direction_id") == {
        "0": "Northbound to 2nd-Market",
        "1": "Southbound to 20th-Johnston",
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"direction_id": "1"}
    )
    assert result["step_id"] == "stop"
    assert _options(result, "stop_id")["17842"] == "JFK Blvd & 15th St"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"stop_id": "17842"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "17 Southbound · JFK Blvd & 15th St"
    assert result["data"] == {"route_id": "17", "direction_id": 1, "stop_id": "17842"}
    assert result["result"].unique_id == "17_1_17842"
    client.async_get_stop_departures.assert_awaited_once_with("17842", "17", results=1)


@pytest.mark.parametrize(
    ("origin", "destination", "direction_id", "title"),
    [
        (WAYNE, SUBURBAN, 0, "Paoli/Thorndale Line: Wayne → Suburban Station"),
        (SUBURBAN, WAYNE, 1, "Paoli/Thorndale Line: Suburban Station → Wayne"),
    ],
)
async def test_rail_flow_infers_direction(
    hass: HomeAssistant, client, origin, destination, direction_id, title
):
    result = await _start(hass, "PAO")
    assert result["step_id"] == "origin"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"origin_stop_id": origin}
    )
    assert result["step_id"] == "destination"
    assert origin not in _options(result, "destination_stop_id")

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"destination_stop_id": destination}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == title
    assert result["data"]["direction_id"] == direction_id
    client.async_get_next_to_arrive.assert_awaited_once()


async def test_destinations_only_after_origin(hass: HomeAssistant, client):
    result = await _start(hass, "PAO")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"origin_stop_id": WAYNE}
    )
    labels = _options(result, "destination_stop_id")
    assert labels[SUBURBAN] == "Suburban Station (Inbound)"
    assert any(label.endswith("(Outbound)") for label in labels.values())


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (SeptaRequestError("bad stop"), "invalid_stop"),
        (SeptaConnectionError("down"), "cannot_connect"),
        (RuntimeError("boom"), "unknown"),
    ],
)
async def test_stop_errors(hass: HomeAssistant, client, error, expected):
    client.async_get_stop_departures.side_effect = error
    result = await _start(hass, "17")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"direction_id": "1"}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"stop_id": "17842"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": expected}


async def test_already_configured(hass: HomeAssistant, client):
    MockConfigEntry(domain=DOMAIN, unique_id="17_1_17842").add_to_hass(hass)
    result = await _start(hass, "17")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"direction_id": "1"}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"stop_id": "17842"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    client.async_get_stop_departures.assert_not_awaited()
