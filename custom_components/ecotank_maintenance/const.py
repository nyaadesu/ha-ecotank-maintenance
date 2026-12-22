"""Constants for the EcoTank Maintenance integration."""

DOMAIN = "ecotank_maintenance"

# entry.data keys (printer connection). CONF_HOST/CONF_PORT/CONF_NAME come
# from homeassistant.const; these are integration-specific.
CONF_PATH = "path"
CONF_MODEL = "model"

# entry.options keys (user settings).
CONF_PAGE_STYLE = "page_style"
CONF_PRINT_TIME = "print_time"
CONF_INTERVAL_DAYS = "interval_days"
CONF_ENABLED = "enabled"

# Page styles, rendered at runtime by pages.py (no binary files in repo).
PAGE_STYLES = ("Light", "Standard", "Full purge", "Nozzle lines")

DEFAULT_PAGE_STYLE = "Full purge"
DEFAULT_PRINT_TIME = "12:00:00"
DEFAULT_INTERVAL_DAYS = 7
DEFAULT_ENABLED = True
DEFAULT_PORT = 631
DEFAULT_PATH = "/ipp/print"

STORAGE_VERSION = 1

# Dispatcher signal suffix; full signal is f"{DOMAIN}_{entry_id}_updated".
SIGNAL_UPDATED = "updated"
