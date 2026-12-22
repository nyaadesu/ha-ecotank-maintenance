"""Sensor platform: last printed timestamp and last result."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import EcoTankConfigEntry, EcoTankEntity
from .const import DOMAIN, SIGNAL_UPDATED


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcoTankConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities(
        [EcoTankLastPrintedSensor(entry), EcoTankLastResultSensor(entry)]
    )


class _EcoTankSensor(EcoTankEntity, SensorEntity):
    """Sensor that refreshes when the manager signals an update."""

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{DOMAIN}_{self._entry.entry_id}_{SIGNAL_UPDATED}",
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()


class EcoTankLastPrintedSensor(_EcoTankSensor):
    """When the test page last printed successfully."""

    _attr_translation_key = "last_printed"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:calendar-check"

    def __init__(self, entry: EcoTankConfigEntry) -> None:
        super().__init__(entry, "last_printed")

    @property
    def native_value(self) -> datetime | None:
        return self.manager.last_printed


class EcoTankLastResultSensor(_EcoTankSensor):
    """Outcome of the most recent print or check."""

    _attr_translation_key = "last_result"
    _attr_icon = "mdi:printer-outline"

    def __init__(self, entry: EcoTankConfigEntry) -> None:
        super().__init__(entry, "last_result")

    @property
    def native_value(self) -> str | None:
        result = self.manager.last_result
        # HA states are capped at 255 characters.
        return result[:255] if result else None
