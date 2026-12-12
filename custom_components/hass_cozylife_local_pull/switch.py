"""CozyLife switch / plug platform.

Protocol note: the device returns state as integers (0/1), not booleans.
CMD_SET payload uses string keys: {"1": 1} to turn on, {"1": 0} to turn off.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import get_devices
from .cozylife_device import CozyLifeDevice, CozyLifeDeviceError

_LOGGER = logging.getLogger(__name__)

DOMAIN = "hass_cozylife_local_pull"
_DP_SWITCH = "1"


async def async_setup_platform(
    hass: HomeAssistant,
    config: dict,
    async_add_entities: AddEntitiesCallback,
    discovery_info: dict | None = None,
) -> None:
    _setup_switches(get_devices(hass), async_add_entities)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    _setup_switches(get_devices(hass, entry), async_add_entities)


def _is_switch(device) -> bool:
    dpids: list[int] = list(getattr(device, "dpid", None) or [])
    if dpids:
        return 4 not in dpids
    dmn: str = (getattr(device, "dmn", "") or "").lower()
    if any(k in dmn for k in ("light", "bulb", "lamp", "strip", "led")):
        return False
    return True


def _setup_switches(devices: list[CozyLifeDevice], async_add_entities: AddEntitiesCallback) -> None:
    if not devices:
        _LOGGER.debug("CozyLife switch: no devices in hass.data yet")
        return
    entities = [CozyLifeSwitch(d) for d in devices if _is_switch(d)]
    _LOGGER.debug("CozyLife switch: registering %d entity/entities", len(entities))
    if entities:
        async_add_entities(entities, update_before_add=True)


class CozyLifeSwitch(SwitchEntity):
    """One CozyLife switch or smart plug."""

    _attr_device_class = SwitchDeviceClass.OUTLET

    def __init__(self, device: CozyLifeDevice) -> None:
        self._device = device
        self._device_id: str = (
            getattr(device, "did", None) or getattr(device, "ip", "unknown")
        )
        self._attr_unique_id = self._device_id
        self._attr_name = getattr(device, "dmn", None) or "CozyLife Switch"
        self._attr_is_on: bool | None = None
        self._attr_available = False

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            name=self._attr_name,
            manufacturer="CozyLife",
            model=getattr(self._device, "pid", None),
        )

    def update(self) -> None:
        try:
            raw = self._device.query_cached().get(_DP_SWITCH)
        except (CozyLifeDeviceError, OSError) as exc:
            _LOGGER.debug("CozyLife switch %s: %s", self._attr_unique_id, exc)
            raw = None
        self._attr_available = raw in (0, 1)
        self._attr_is_on = bool(raw) if self._attr_available else None

    def turn_on(self, **kwargs: Any) -> None:
        self._set_switch(True)

    def turn_off(self, **kwargs: Any) -> None:
        self._set_switch(False)

    def _set_switch(self, on: bool) -> None:
        try:
            self._device.apply_state({_DP_SWITCH: int(on)})
        except (CozyLifeDeviceError, OSError) as exc:
            raise HomeAssistantError(f"Could not control CozyLife outlet: {exc}") from exc
        self._attr_is_on = on
