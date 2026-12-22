"""Time platform: time of day for the daily due-check."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import EcoTankConfigEntry, EcoTankEntity
from .const import CONF_PRINT_TIME


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcoTankConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([EcoTankPrintTime(entry)])


class EcoTankPrintTime(EcoTankEntity, TimeEntity):
    """Time of day at which the integration checks if a print is due."""

    _attr_translation_key = "print_time"
    _attr_icon = "mdi:clock-outline"

    def __init__(self, entry: EcoTankConfigEntry) -> None:
        super().__init__(entry, "print_time")

    @property
    def native_value(self) -> time:
        return self.manager.print_time

    async def async_set_value(self, value: time) -> None:
        self._update_option(CONF_PRINT_TIME, value.isoformat())
