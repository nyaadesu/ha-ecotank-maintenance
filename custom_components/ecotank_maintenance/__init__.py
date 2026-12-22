"""EcoTank Maintenance: print a colour test page weekly.

Keeps inkjet feeders/nozzles from drying out by printing a CMYK test page
on a schedule: every day at the configured time, if the last successful
print was at least ``interval_days`` ago (or never), it prints. A missed
day self-heals the next day and a failed print retries the next day.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from datetime import time as dt_time
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.entity import DeviceInfo, Entity
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ENABLED,
    CONF_INTERVAL_DAYS,
    CONF_MODEL,
    CONF_PAGE_STYLE,
    CONF_PATH,
    CONF_PRINT_TIME,
    DEFAULT_ENABLED,
    DEFAULT_INTERVAL_DAYS,
    DEFAULT_PAGE_STYLE,
    DEFAULT_PATH,
    DEFAULT_PORT,
    DEFAULT_PRINT_TIME,
    DOMAIN,
    PAGE_STYLES,
    SIGNAL_UPDATED,
    STORAGE_VERSION,
)
from . import pages
from .printer import IppPrinter, PrintResult, PrinterError

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BUTTON,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]

type EcoTankConfigEntry = ConfigEntry["EcoTankManager"]


class EcoTankManager:
    """Runtime state and actions for one configured printer."""

    def __init__(self, hass: HomeAssistant, entry: EcoTankConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.printer = IppPrinter(
            host=entry.data[CONF_HOST],
            port=entry.data.get(CONF_PORT, DEFAULT_PORT),
            path=entry.data.get(CONF_PATH, DEFAULT_PATH),
        )
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self.last_printed: datetime | None = None
        self.last_result: str | None = None
        self._lock = asyncio.Lock()
        self._unsub_schedule: CALLBACK_TYPE | None = None

    # -- settings (entry.options with defaults) ---------------------------

    @property
    def enabled(self) -> bool:
        return bool(self.entry.options.get(CONF_ENABLED, DEFAULT_ENABLED))

    @property
    def page_style(self) -> str:
        style = self.entry.options.get(CONF_PAGE_STYLE, DEFAULT_PAGE_STYLE)
        return style if style in PAGE_STYLES else DEFAULT_PAGE_STYLE

    @property
    def print_time(self) -> dt_time:
        raw = self.entry.options.get(CONF_PRINT_TIME, DEFAULT_PRINT_TIME)
        try:
            return dt_time.fromisoformat(str(raw))
        except ValueError:
            return dt_time.fromisoformat(DEFAULT_PRINT_TIME)

    @property
    def interval_days(self) -> int:
        try:
            return max(1, int(self.entry.options.get(CONF_INTERVAL_DAYS, DEFAULT_INTERVAL_DAYS)))
        except (TypeError, ValueError):
            return DEFAULT_INTERVAL_DAYS

    # -- lifecycle ---------------------------------------------------------

    async def async_load(self) -> None:
        """Load persisted last-printed/last-result from storage."""
        data = await self._store.async_load() or {}
        if raw := data.get("last_printed"):
            self.last_printed = dt_util.parse_datetime(raw)
        self.last_result = data.get("last_result")

    async def _async_persist(self) -> None:
        await self._store.async_save(
            {
                "last_printed": self.last_printed.isoformat()
                if self.last_printed
                else None,
                "last_result": self.last_result,
            }
        )
        async_dispatcher_send(
            self.hass, f"{DOMAIN}_{self.entry.entry_id}_{SIGNAL_UPDATED}"
        )

    async def async_remove_storage(self) -> None:
        await self._store.async_remove()

    def async_start_schedule(self) -> None:
        """Arm the daily check at the configured time of day."""
        print_time = self.print_time
        self._unsub_schedule = async_track_time_change(
            self.hass,
            self._async_scheduled_check,
            hour=print_time.hour,
            minute=print_time.minute,
            second=print_time.second,
        )

    @callback
    def async_stop_schedule(self) -> None:
        if self._unsub_schedule is not None:
            self._unsub_schedule()
            self._unsub_schedule = None

    # -- actions -----------------------------------------------------------

    def _notify(self, title: str, message: str) -> None:
        persistent_notification.async_create(
            self.hass,
            message,
            title=title,
            notification_id=f"{DOMAIN}_{self.entry.entry_id}",
        )

    async def _async_scheduled_check(self, now: datetime) -> None:
        """Daily tick: print if enabled and due."""
        if not self.enabled:
            return
        if self.last_printed is not None and now - self.last_printed < timedelta(
            days=self.interval_days
        ):
            return
        await self.async_print_now(scheduled=True)

    async def async_print_now(self, scheduled: bool = False) -> None:
        """Print the selected test page; update last-printed on success."""
        async with self._lock:
            try:
                result = await self.hass.async_add_executor_job(
                    self._generate_and_print, self.page_style
                )
            except PrinterError as err:
                _LOGGER.warning("Test page print failed: %s", err)
                self.last_result = f"Failed: {err}"
                await self._async_persist()
                retry = (
                    " It will retry tomorrow at the scheduled time."
                    if scheduled
                    else ""
                )
                self._notify(
                    "EcoTank test page FAILED", f"{err}{retry}"
                )
                return
            self.last_printed = dt_util.now()
            self.last_result = f"Printed {self.page_style}: {result.describe()}"
            await self._async_persist()
            self._notify("EcoTank test page sent", self.last_result)

    def _generate_and_print(self, style: str) -> PrintResult:
        """Sync helper for the executor: render the page, then print it."""
        def document_for_format(fmt: str, dpi: int) -> bytes:
            if fmt == "image/jpeg":
                return pages.get_jpeg_bytes(style)
            if fmt == "image/pwg-raster":
                return pages.get_pwg_bytes(style, dpi)
            return pages.get_pdf_bytes(style)

        return self.printer.print_page(document_for_format)

    async def async_check_printer(self) -> None:
        """Query the printer and notify with the result (no print)."""
        async with self._lock:
            try:
                info = await self.hass.async_add_executor_job(self.printer.check)
            except PrinterError as err:
                self.last_result = f"Check failed: {err}"
                await self._async_persist()
                self._notify("EcoTank printer check FAILED", str(err))
                return
            chosen = info.chosen_format(self.printer.path)
            verdict = (
                f"Ready: would print {chosen}."
                if chosen
                else "Not directly printable: no JPEG/PDF support. "
                "Point this at a CUPS queue instead."
            )
            self.last_result = f"Check: {info.describe()} {verdict}"
            await self._async_persist()
            self._notify("EcoTank printer check", f"{info.describe()}\n{verdict}")


class EcoTankEntity(Entity):
    """Base entity grouping everything under one device per printer."""

    _attr_has_entity_name = True

    def __init__(self, entry: EcoTankConfigEntry, key: str) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Epson"
            if str(entry.data.get(CONF_MODEL, "")).upper().startswith("EPSON")
            else None,
            model=entry.data.get(CONF_MODEL),
            configuration_url=f"http://{entry.data[CONF_HOST]}",
        )

    @property
    def manager(self) -> EcoTankManager:
        return self._entry.runtime_data

    def _update_option(self, key: str, value: Any) -> None:
        """Write a setting to entry.options; the update listener reloads."""
        self.hass.config_entries.async_update_entry(
            self._entry, options={**self._entry.options, key: value}
        )


async def async_setup_entry(hass: HomeAssistant, entry: EcoTankConfigEntry) -> bool:
    """Set up EcoTank Maintenance from a config entry."""
    manager = EcoTankManager(hass, entry)
    await manager.async_load()
    entry.runtime_data = manager

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    manager.async_start_schedule()
    entry.async_on_unload(manager.async_stop_schedule)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EcoTankConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: EcoTankConfigEntry) -> None:
    """Clean up persisted state when the entry is deleted."""
    await EcoTankManager(hass, entry).async_remove_storage()


async def _async_update_listener(
    hass: HomeAssistant, entry: EcoTankConfigEntry
) -> None:
    """Reload when options change so entities/schedule pick them up."""
    await hass.config_entries.async_reload(entry.entry_id)
