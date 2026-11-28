"""Sensors for PinPaw pets: battery, tracking mode, GPS fix, activity, energy."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import PinPawConfigEntry
from .const import COLLAR_WEAR_MODES, TRACKING_MODES
from .entity import PinPawEntity


def _int(value: Any) -> int | None:
    return int(value) if isinstance(value, (int, float)) else None


def _utc(value: Any) -> datetime | None:
    """Parse a backend timestamp. They carry no offset and are UTC."""
    if not isinstance(value, str):
        return None
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@dataclass(frozen=True, kw_only=True)
class PinPawSensorDescription(SensorEntityDescription):
    """Describes a PinPaw sensor and how to read it from the pet payload."""

    value: Callable[[dict[str, Any]], Any]


SENSORS: tuple[PinPawSensorDescription, ...] = (
    PinPawSensorDescription(
        key="last_fix",
        translation_key="last_fix",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda pet: _utc((pet.get("latestPosition") or {}).get("lastFixTime")),
    ),
    PinPawSensorDescription(
        key="active_time_today",
        translation_key="active_time_today",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda pet: _int((pet.get("activityToday") or {}).get("activeMinutes")),
    ),
    PinPawSensorDescription(
        key="calm_time_today",
        translation_key="calm_time_today",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda pet: _int((pet.get("activityToday") or {}).get("inactiveMinutes")),
    ),
    PinPawSensorDescription(
        key="sleep_time_today",
        translation_key="sleep_time_today",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda pet: _int((pet.get("activityToday") or {}).get("sleepMinutes")),
    ),
    PinPawSensorDescription(
        key="calories_burned_today",
        translation_key="calories_burned_today",
        native_unit_of_measurement="kcal",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda pet: _int((pet.get("energy") or {}).get("todayBurnedKcal")),
    ),
    PinPawSensorDescription(
        key="calories_eaten_today",
        translation_key="calories_eaten_today",
        native_unit_of_measurement="kcal",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda pet: _int((pet.get("energy") or {}).get("eatenKcal")),
    ),
    PinPawSensorDescription(
        key="collar_wear",
        translation_key="collar_wear",
        device_class=SensorDeviceClass.ENUM,
        options=[mode.lower() for mode in COLLAR_WEAR_MODES],
        entity_category=EntityCategory.DIAGNOSTIC,
        # Not set means the backend treats it as worn all day.
        value=lambda pet: (
            pet["collarWear"].lower()
            if pet.get("collarWear") in COLLAR_WEAR_MODES
            else "all_day"
        ),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PinPawConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = []
    for pet_id in coordinator.data:
        entities.append(PinPawBatterySensor(coordinator, pet_id))
        entities.append(PinPawTrackingModeSensor(coordinator, pet_id))
        entities.extend(
            PinPawSensor(coordinator, pet_id, description) for description in SENSORS
        )
    async_add_entities(entities)


class PinPawSensor(PinPawEntity, SensorEntity):
    """A single value read straight from the pet payload."""

    entity_description: PinPawSensorDescription

    def __init__(
        self, coordinator, pet_id: int, description: PinPawSensorDescription
    ) -> None:
        super().__init__(coordinator, pet_id)
        self.entity_description = description
        self._attr_unique_id = f"{pet_id}_{description.key}"

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.pet)


class PinPawBatterySensor(PinPawEntity, SensorEntity):
    """Battery level (%) of the tracker."""

    _attr_translation_key = "battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, coordinator, pet_id: int) -> None:
        super().__init__(coordinator, pet_id)
        self._attr_unique_id = f"{pet_id}_battery"

    @property
    def native_value(self) -> int | None:
        level = self.position.get("batteryLevel")
        return int(level) if level is not None else None


class PinPawTrackingModeSensor(PinPawEntity, SensorEntity):
    """Which reporting schedule the tracker is on.

    Read-only because the three values are not reached the same way: live and
    daily are switch and command, while sleeping is one-way and lives behind
    its own button.
    """

    _attr_translation_key = "tracking_mode"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [mode.lower() for mode in TRACKING_MODES]

    def __init__(self, coordinator, pet_id: int) -> None:
        super().__init__(coordinator, pet_id)
        self._attr_unique_id = f"{pet_id}_tracking_mode"

    @property
    def native_value(self) -> str | None:
        mode = self.pet.get("trackingMode")
        return mode.lower() if isinstance(mode, str) else None
