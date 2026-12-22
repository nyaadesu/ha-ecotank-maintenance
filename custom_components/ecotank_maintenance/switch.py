"""Switch platform: enable/disable the weekly test page."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import EcoTankConfigEntry, EcoTankEntity
from .const import CONF_ENABLED


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcoTankConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([EcoTankEnabledSwitch(entry)])


class EcoTankEnabledSwitch(EcoTankEntity, SwitchEntity):
    """Whether the scheduled weekly print is enabled."""

    _attr_translation_key = "enabled"
    _attr_icon = "mdi:printer-check"

    def __init__(self, entry: EcoTankConfigEntry) -> None:
        super().__init__(entry, "enabled")

    @property
    def is_on(self) -> bool:
        return self.manager.enabled

    async def async_turn_on(self, **kwargs) -> None:
        self._update_option(CONF_ENABLED, True)

    async def async_turn_off(self, **kwargs) -> None:
        self._update_option(CONF_ENABLED, False)
