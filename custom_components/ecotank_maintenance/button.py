"""Button platform: print now and check printer."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import EcoTankConfigEntry, EcoTankEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcoTankConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities(
        [EcoTankPrintNowButton(entry), EcoTankCheckPrinterButton(entry)]
    )


class EcoTankPrintNowButton(EcoTankEntity, ButtonEntity):
    """Print the selected test page immediately (re-anchors the schedule)."""

    _attr_translation_key = "print_now"
    _attr_icon = "mdi:printer"

    def __init__(self, entry: EcoTankConfigEntry) -> None:
        super().__init__(entry, "print_now")

    async def async_press(self) -> None:
        await self.manager.async_print_now()


class EcoTankCheckPrinterButton(EcoTankEntity, ButtonEntity):
    """Query the printer over IPP and notify with the result."""

    _attr_translation_key = "check_printer"
    _attr_icon = "mdi:printer-search"

    def __init__(self, entry: EcoTankConfigEntry) -> None:
        super().__init__(entry, "check_printer")

    async def async_press(self) -> None:
        await self.manager.async_check_printer()
