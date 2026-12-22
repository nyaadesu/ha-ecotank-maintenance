"""Select platform: test page style."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import EcoTankConfigEntry, EcoTankEntity
from .const import CONF_PAGE_STYLE, PAGE_STYLES


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcoTankConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([EcoTankPageStyleSelect(entry)])


class EcoTankPageStyleSelect(EcoTankEntity, SelectEntity):
    """Which test page style to print."""

    _attr_translation_key = "page_style"
    _attr_icon = "mdi:palette"
    _attr_options = list(PAGE_STYLES)

    def __init__(self, entry: EcoTankConfigEntry) -> None:
        super().__init__(entry, "page_style")

    @property
    def current_option(self) -> str:
        return self.manager.page_style

    async def async_select_option(self, option: str) -> None:
        if option in PAGE_STYLES:
            self._update_option(CONF_PAGE_STYLE, option)
