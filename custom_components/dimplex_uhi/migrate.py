"""One-time config entry migration (entry minor version 1 -> 2)."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .models import COMMISSIONING_KEYS, EXCLUDED_DISCOVERY_KEYS, WRITABLE_SPECS

_LOGGER = logging.getLogger(__name__)

# Raw heating curve register, replaced by the heating curve shift of the
# heating unit with a different scale: removed, not migrated.
_REMOVED_NUMBERS = ("P_HK1_WK",)
# Config options up to 0.2.x; the local UHI API never evaluated them.
_REMOVED_OPTIONS = ("token", "device_id")


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if entry.version > 1:
        return False  # Downgrade from a future version.
    if entry.minor_version < 2:
        _migrate_entities(hass, entry)
        data = {k: v for k, v in entry.data.items() if k not in _REMOVED_OPTIONS}
        hass.config_entries.async_update_entry(entry, data=data, minor_version=2)
    return True


@callback
def _migrate_entities(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Keep entity ids stable where entities were replaced (0.2.0).

    - Commissioning parameters became read-only: their number/select entity
      is replaced by a sensor with the same object id (number.x -> sensor.x).
    - Entities without a successor and generic sensors of keys that are now
      settings are removed.
    """
    ent_reg = er.async_get(hass)
    # Same identifier the coordinator uses for unique ids.
    uid = entry.unique_id or entry.entry_id

    def find(domain: str, key: str) -> str | None:
        return ent_reg.async_get_entity_id(domain, DOMAIN, f"{uid}_{key}")

    def remove(entity_id: str) -> None:
        _LOGGER.info("Removing replaced entity %s", entity_id)
        ent_reg.async_remove(entity_id)

    for key in COMMISSIONING_KEYS:
        for domain in ("number", "select"):
            old = find(domain, key)
            if old is None:
                continue
            object_id = old.split(".", 1)[1]
            remove(old)
            target = f"sensor.{object_id}"
            current = find("sensor", key)
            if current is None:
                ent_reg.async_get_or_create(
                    "sensor",
                    DOMAIN,
                    f"{uid}_{key}",
                    config_entry=entry,
                    suggested_object_id=object_id,
                )
            elif current != target and ent_reg.async_get(target) is None:
                ent_reg.async_update_entity(current, new_entity_id=target)

    for key in _REMOVED_NUMBERS:
        if old := find("number", key):
            remove(old)
    for key in (*WRITABLE_SPECS, *EXCLUDED_DISCOVERY_KEYS):
        for domain in ("sensor", "binary_sensor"):
            if old := find(domain, key):
                remove(old)
