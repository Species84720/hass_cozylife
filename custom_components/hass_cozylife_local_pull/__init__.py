"""CozyLife Local Pull integration.

Supports both:
  - UI-based setup via config_flow (recommended)
  - Legacy configuration.yaml for backward compatibility

cozylife_device.py is now bundled with this integration - no external files needed.
"""
from __future__ import annotations

import asyncio
import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.discovery import async_load_platform
import homeassistant.helpers.config_validation as cv

_LOGGER = logging.getLogger(__name__)

DOMAIN = "hass_cozylife_local_pull"
CONF_LANG = "lang"
CONF_IPS = "ip"

PLATFORMS: list[Platform] = [Platform.LIGHT, Platform.SWITCH, Platform.SENSOR]

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Optional(CONF_LANG, default="en"): cv.string,
                vol.Optional(CONF_IPS, default=[]): vol.All(
                    cv.ensure_list, [cv.string]
                ),
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)


# ---------------------------------------------------------------------------
# Legacy setup (configuration.yaml)
# ---------------------------------------------------------------------------

async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up from configuration.yaml (legacy path)."""
    if DOMAIN not in config:
        return True
    if hass.config_entries.async_entries(DOMAIN):
        _LOGGER.debug("CozyLife: config entry exists - skipping yaml setup")
        return True

    conf = config[DOMAIN]
    hass.data.setdefault(DOMAIN, {})[None] = await _async_build_devices(
        hass, conf.get(CONF_IPS, [])
    )

    for platform in PLATFORMS:
        hass.async_create_task(
            async_load_platform(hass, platform, DOMAIN, {}, config)
        )
    return True


# ---------------------------------------------------------------------------
# Config-entry setup (UI flow)
# ---------------------------------------------------------------------------

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up CozyLife from a UI config entry."""
    devices = await _async_build_devices(hass, entry.data.get(CONF_IPS, []))
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = devices
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload all platforms and clean up."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Let users remove obsolete registry records for a configured entry."""
    devices = get_devices(hass, entry)
    if entry.entry_id not in hass.data.get(DOMAIN, {}):
        return False

    current_identifiers = {(DOMAIN, device.did or device.ip) for device in devices}
    return current_identifiers.isdisjoint(device_entry.identifiers)


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the integration when options are saved."""
    await hass.config_entries.async_reload(entry.entry_id)


# ---------------------------------------------------------------------------
# Device initialisation
# ---------------------------------------------------------------------------

def get_devices(hass: HomeAssistant, entry: ConfigEntry | None = None) -> list:
    """Return the devices that belong to this config entry or the YAML setup."""
    entry_id = entry.entry_id if entry is not None else None
    return hass.data.get(DOMAIN, {}).get(entry_id, [])


async def _async_build_devices(hass: HomeAssistant, ip_list: list[str]) -> list:
    """Create the configured devices, including devices that are offline."""
    from .cozylife_device import CozyLifeDevice, CozyLifeDeviceError

    async def _init_one(ip: str) -> CozyLifeDevice:
        device = CozyLifeDevice(ip)
        try:
            await hass.async_add_executor_job(device.query)
        except (CozyLifeDeviceError, OSError) as exc:
            _LOGGER.warning("CozyLife: could not reach %s (%s)", ip, exc)
        return device

    return await asyncio.gather(*(_init_one(ip) for ip in dict.fromkeys(ip_list)))
