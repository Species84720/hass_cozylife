"""Current, active power, voltage, and cumulative energy from CozyLife plugs."""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import get_devices
from .cozylife_device import (
    DP_CURRENT,
    DP_POWER,
    DP_TOTAL_ENERGY,
    DP_VOLTAGE,
    CozyLifeDevice,
    CozyLifeDeviceError,
)

_LOGGER = logging.getLogger(__name__)

DOMAIN = "hass_cozylife_local_pull"


@dataclass(frozen=True)
class CozyLifeSensorDescription(SensorEntityDescription):
    dpid: int = 0
    scale: float = 1.0


SENSOR_DESCRIPTIONS: tuple[CozyLifeSensorDescription, ...] = (
    CozyLifeSensorDescription(
        key="current",
        dpid=DP_CURRENT,
        name="Current",
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        scale=0.001,
        icon="mdi:current-ac",
    ),
    CozyLifeSensorDescription(
        key="power",
        dpid=DP_POWER,
        name="Power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        icon="mdi:flash",
    ),
    CozyLifeSensorDescription(
        key="voltage",
        dpid=DP_VOLTAGE,
        name="Voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        icon="mdi:sine-wave",
    ),
    CozyLifeSensorDescription(
        key="total_energy",
        dpid=DP_TOTAL_ENERGY,
        name="Total energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        scale=0.001,
    ),
)


async def async_setup_platform(
    hass: HomeAssistant,
    config: dict,
    async_add_entities: AddEntitiesCallback,
    discovery_info: dict | None = None,
) -> None:
    _setup_sensors(get_devices(hass), async_add_entities)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    _setup_sensors(get_devices(hass, entry), async_add_entities)


def _is_switch_device(device) -> bool:
    """True for plugs/switches (no brightness dpid 4).

    Same logic as switch.py so sensors only appear alongside switch entities.
    """
    dpids: list[int] = list(getattr(device, "dpid", None) or [])
    if dpids:
        return 4 not in dpids
    # No dpid info yet - use model name heuristic
    dmn: str = (getattr(device, "dmn", "") or "").lower()
    if any(k in dmn for k in ("light", "bulb", "lamp", "strip", "led")):
        return False
    # Default: assume switch/plug and try energy sensors
    return True


def _setup_sensors(devices: list[CozyLifeDevice], async_add_entities: AddEntitiesCallback) -> None:
    if not devices:
        _LOGGER.debug("CozyLife sensor: no devices in hass.data yet")
        return

    entities: list[CozyLifeSensor] = []
    for device in devices:
        if not _is_switch_device(device):
            continue
        for description in SENSOR_DESCRIPTIONS:
            if description.dpid == DP_TOTAL_ENERGY and DP_TOTAL_ENERGY not in device.dpid:
                continue
            entities.append(CozyLifeSensor(device, description))
            _LOGGER.debug(
                "CozyLife sensor: registering %s for %s",
                description.key,
                getattr(device, "ip", "?"),
            )

    if entities:
        async_add_entities(entities, update_before_add=True)
    else:
        _LOGGER.debug("CozyLife sensor: no switch-type devices found")


class CozyLifeSensor(SensorEntity):
    """One energy sensor for a CozyLife plug."""

    entity_description: CozyLifeSensorDescription

    def __init__(self, device: CozyLifeDevice, description: CozyLifeSensorDescription) -> None:
        self._device = device
        self.entity_description = description
        self._device_id: str = (
            getattr(device, "did", None) or getattr(device, "ip", "unknown")
        )
        self._attr_unique_id = f"{self._device_id}_{description.key}"
        self._attr_name = f"{getattr(device, 'dmn', None) or 'CozyLife'} {description.name}"
        self._attr_native_value: float | None = None
        self._attr_available: bool = True

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            name=getattr(self._device, "dmn", None) or "CozyLife Device",
            manufacturer="CozyLife",
            model=getattr(self._device, "pid", None),
        )

    def update(self) -> None:
        """Poll state from device. Mark unavailable if dpid not in response."""
        try:
            state = self._device.query_cached()
        except (CozyLifeDeviceError, OSError) as exc:
            _LOGGER.debug("CozyLife sensor %s: %s", self._attr_unique_id, exc)
            self._attr_available = False
            return

        raw = state.get(str(self.entity_description.dpid))
        self._attr_available = (
            isinstance(raw, (int, float))
            and not isinstance(raw, bool)
            and math.isfinite(raw)
        )
        self._attr_native_value = (
            round(raw * self.entity_description.scale, 3) if self._attr_available else None
        )
