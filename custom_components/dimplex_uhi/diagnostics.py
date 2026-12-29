"""Diagnostics data for the Dimplex System M (UHI) integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .coordinator import DimplexUhiCoordinator

# token/device_id: no longer asked for, but still in entries set up earlier.
TO_REDACT = {"token", "device_id", "mac"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    coordinator: DimplexUhiCoordinator = hass.data[DOMAIN][entry.entry_id]
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "version": async_redact_data(coordinator.version, TO_REDACT),
        "known_key_count": len(coordinator.known_keys),
        "mode_names": coordinator.mode_names,
        "current_mode_id": coordinator.current_mode_id,
        "data": coordinator.data,
    }
