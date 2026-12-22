"""Config flow for EcoTank Maintenance.

Two entry points:
- Zeroconf discovery of ``_ipp._tcp.local.`` printers (confirm step).
- Manual setup by host/port/path (also how CUPS queues are added).

Both validate by asking the printer for its IPP attributes in an executor
and require image/jpeg or application/pdf support.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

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
)
from .printer import CannotConnect, IppPrinter, PrinterInfo


def _unique_id(host: str, port: int, path: str) -> str:
    return f"{host.lower()}:{port}{path}"


def _prop(properties: dict[str, Any], key: str) -> str | None:
    """Zeroconf TXT property as text (values may arrive as bytes)."""
    value = properties.get(key)
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


class EcoTankConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for EcoTank Maintenance."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovery: dict[str, Any] = {}

    async def _async_validate(
        self, host: str, port: int, path: str
    ) -> tuple[PrinterInfo | None, str | None]:
        """IPP-check the printer; return (info, error_key)."""
        printer = IppPrinter(host=host, port=port, path=path)
        try:
            info = await self.hass.async_add_executor_job(printer.check)
        except (CannotConnect, ValueError):
            return None, "cannot_connect"
        if info.chosen_format(path) is None:
            return info, "unsupported_format"
        return info, None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manual setup: name, host, port, IPP path."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = int(user_input[CONF_PORT])
            path = user_input[CONF_PATH].strip() or DEFAULT_PATH
            if not path.startswith("/"):
                path = f"/{path}"
            await self.async_set_unique_id(_unique_id(host, port, path))
            self._abort_if_unique_id_configured()
            info, error = await self._async_validate(host, port, path)
            if error is None and info is not None:
                return self.async_create_entry(
                    title=user_input[CONF_NAME],
                    data={
                        CONF_NAME: user_input[CONF_NAME],
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_PATH: path,
                        CONF_MODEL: info.model,
                    },
                )
            errors["base"] = error or "cannot_connect"

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default="EcoTank"): str,
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(
                    int, vol.Range(min=1, max=65535)
                ),
                vol.Required(CONF_PATH, default=DEFAULT_PATH): str,
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors
        )

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle a discovered IPP printer."""
        properties = discovery_info.properties or {}
        host = discovery_info.host
        port = discovery_info.port or DEFAULT_PORT
        rp = (_prop(properties, "rp") or "ipp/print").strip("/")
        path = f"/{rp}" if rp else DEFAULT_PATH
        # Service name is "<display name>._ipp._tcp.local."
        name = discovery_info.name.split("._ipp._tcp")[0] or "EcoTank"
        model = _prop(properties, "ty") or (_prop(properties, "product") or "").strip("()")

        await self.async_set_unique_id(_unique_id(host, port, path))
        # If already configured, abort — updating the host if the IP moved.
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})

        self._discovery = {
            CONF_NAME: name,
            CONF_HOST: host,
            CONF_PORT: port,
            CONF_PATH: path,
            CONF_MODEL: model or name,
        }
        self.context["title_placeholders"] = {"name": name}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm adding the discovered printer."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = self._discovery
            info, error = await self._async_validate(
                data[CONF_HOST], data[CONF_PORT], data[CONF_PATH]
            )
            if error is None and info is not None:
                return self.async_create_entry(
                    title=data[CONF_NAME],
                    data={**data, CONF_MODEL: info.model},
                )
            errors["base"] = error or "cannot_connect"

        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders={
                "name": self._discovery.get(CONF_NAME, "printer"),
                "host": self._discovery.get(CONF_HOST, ""),
            },
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        """Create the options flow (HA >= 2024.11 pattern, no entry arg)."""
        return EcoTankOptionsFlow()


class EcoTankOptionsFlow(OptionsFlow):
    """Settings: page style, print time, interval, enabled."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_PAGE_STYLE,
                    default=options.get(CONF_PAGE_STYLE, DEFAULT_PAGE_STYLE),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=list(PAGE_STYLES),
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(
                    CONF_PRINT_TIME,
                    default=options.get(CONF_PRINT_TIME, DEFAULT_PRINT_TIME),
                ): selector.TimeSelector(),
                vol.Required(
                    CONF_INTERVAL_DAYS,
                    default=options.get(CONF_INTERVAL_DAYS, DEFAULT_INTERVAL_DAYS),
                ): vol.All(int, vol.Range(min=1, max=30)),
                vol.Required(
                    CONF_ENABLED,
                    default=options.get(CONF_ENABLED, DEFAULT_ENABLED),
                ): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
