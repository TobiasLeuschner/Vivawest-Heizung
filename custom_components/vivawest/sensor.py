"""Sensoren für Vivawest-Verbrauchsdaten."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfEnergy
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ATTR_DEVICE_TYPE,
    ATTR_METER_NUMBER,
    ATTR_MONTH,
    ATTR_RATING_FACTOR,
    ATTR_ROOM,
    ATTR_YEAR,
    CONSUMPTION_TYPE_NAMES,
    DOMAIN,
    MANUFACTURER,
)
from .coordinator import (
    VivawestConfigEntry,
    VivawestConsumption,
    VivawestCoordinator,
    VivawestMeter,
    latest_record,
    month_start,
    parse_reading_date,
    period_key,
    to_float,
)

PARALLEL_UPDATES = 0

# Ab HA 2026.8 wird das Elterngerät per Registry-ID verknüpft; `via_device`
# (Identifier-Tupel) ist veraltet und entfällt mit HA 2027.8.
_HAS_VIA_DEVICE_ID = "via_device_id" in DeviceInfo.__annotations__


@dataclass(frozen=True, kw_only=True)
class VivawestSensorEntityDescription(SensorEntityDescription):
    """Beschreibung eines Vivawest-Sensors."""

    # Feld im Messwert, aus dem der Zustand gelesen wird
    field: str
    value_fn: Callable[[Any], StateType | datetime] = to_float
    # Einheit der Verbrauchsart (z. B. "VE") verwenden
    use_type_unit: bool = False
    # Monatswert: last_reset = Monatserster
    monthly: bool = False
    # Nur anlegen, wenn kWh-Werte geliefert werden
    requires_kwh: bool = False


TYPE_SENSORS: tuple[VivawestSensorEntityDescription, ...] = (
    VivawestSensorEntityDescription(
        key="consumption",
        translation_key="consumption",
        icon="mdi:counter",
        state_class=SensorStateClass.TOTAL,
        use_type_unit=True,
        monthly=True,
        field="verbrauchswert",
    ),
    VivawestSensorEntityDescription(
        key="consumption_kwh",
        translation_key="consumption_kwh",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        monthly=True,
        requires_kwh=True,
        field="kwh",
    ),
    VivawestSensorEntityDescription(
        key="deviation",
        translation_key="deviation",
        icon="mdi:scale-unbalanced",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1,
        field="differenz_liegenschaft_qm_prozent",
    ),
    VivawestSensorEntityDescription(
        key="last_reading",
        translation_key="last_reading",
        device_class=SensorDeviceClass.TIMESTAMP,
        field="ablesedatum",
        value_fn=parse_reading_date,
    ),
)

METER_SENSORS: tuple[VivawestSensorEntityDescription, ...] = (
    VivawestSensorEntityDescription(
        key="meter_reading",
        translation_key="meter_reading",
        icon="mdi:gauge",
        state_class=SensorStateClass.TOTAL_INCREASING,
        field="ablesewert",
    ),
    VivawestSensorEntityDescription(
        key="consumption",
        translation_key="consumption",
        icon="mdi:counter",
        state_class=SensorStateClass.TOTAL,
        use_type_unit=True,
        monthly=True,
        field="verbrauchswert",
    ),
    VivawestSensorEntityDescription(
        key="consumption_kwh",
        translation_key="consumption_kwh",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        monthly=True,
        requires_kwh=True,
        field="verbrauchswert_kwh",
    ),
)


def _type_name(consumption_type: str) -> str:
    return CONSUMPTION_TYPE_NAMES.get(
        consumption_type.lower(), consumption_type.replace("_", " ").capitalize()
    )


def _meter_name(consumption: VivawestConsumption, meter: VivawestMeter) -> str:
    """Gerätename: Raum, bei mehreren Geräten im selben Raum mit Nummer."""
    if not meter.room:
        return f"{_type_name(consumption.consumption_type)} {meter.number or meter.meter_id}"
    same_room = sum(1 for m in consumption.meters.values() if m.room == meter.room)
    if same_room > 1:
        return f"{meter.room} ({meter.number or meter.meter_id})"
    return meter.room


def _type_device_info(type_device_id: str, consumption_type: str) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, type_device_id)},
        name=_type_name(consumption_type),
        manufacturer=MANUFACTURER,
        model="Kundenportal – Verbrauchsinformation",
        entry_type=DeviceEntryType.SERVICE,
        configuration_url="https://kundenportal.vivawest.de",
    )


def _type_device_id(entry: VivawestConfigEntry, consumption_type: str) -> str:
    return f"{entry.unique_id or entry.entry_id}_{consumption_type}"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VivawestConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Sensoren anlegen – auch für später neu auftauchende Arten/Geräte."""
    coordinator = entry.runtime_data
    dev_reg = dr.async_get(hass)
    known: set[str] = set()

    @callback
    def _add_new_entities() -> None:
        new: list[VivawestSensor] = []
        for consumption in (coordinator.data or {}).values():
            for description in TYPE_SENSORS:
                if description.requires_kwh and not consumption.has_kwh:
                    continue
                entity = VivawestSensor(coordinator, consumption, None, description)
                if entity.unique_id not in known:
                    known.add(entity.unique_id)
                    new.append(entity)
            parent_id: str | None = None
            if consumption.meters and _HAS_VIA_DEVICE_ID:
                # Elterngerät vorab anlegen, damit die Messgeräte seine ID kennen
                parent_id = dev_reg.async_get_or_create(
                    config_entry_id=entry.entry_id,
                    **_type_device_info(
                        _type_device_id(entry, consumption.consumption_type),
                        consumption.consumption_type,
                    ),
                ).id
            for meter in consumption.meters.values():
                for description in METER_SENSORS:
                    if description.requires_kwh and not meter.has_kwh:
                        continue
                    entity = VivawestSensor(
                        coordinator, consumption, meter, description, parent_id
                    )
                    if entity.unique_id not in known:
                        known.add(entity.unique_id)
                        new.append(entity)
        if new:
            async_add_entities(new)

    _add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_entities))


class VivawestSensor(CoordinatorEntity[VivawestCoordinator], SensorEntity):
    """Sensor für eine Verbrauchsart oder ein einzelnes Messgerät."""

    _attr_has_entity_name = True
    entity_description: VivawestSensorEntityDescription

    def __init__(
        self,
        coordinator: VivawestCoordinator,
        consumption: VivawestConsumption,
        meter: VivawestMeter | None,
        description: VivawestSensorEntityDescription,
        parent_device_id: str | None = None,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._type = consumption.consumption_type
        self._meter_id = meter.meter_id if meter else None

        type_device_id = _type_device_id(coordinator.config_entry, self._type)

        if meter is None:
            self._attr_unique_id = f"{type_device_id}_{description.key}"
            self._attr_device_info = _type_device_info(type_device_id, self._type)
        else:
            meter_device_id = f"{type_device_id}_{meter.meter_id}"
            self._attr_unique_id = f"{meter_device_id}_{description.key}"
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, meter_device_id)},
                name=_meter_name(consumption, meter),
                manufacturer=MANUFACTURER,
                model=meter.device_type or "Heizkostenverteiler",
                serial_number=meter.number,
            )
            if parent_device_id is not None:
                self._attr_device_info["via_device_id"] = parent_device_id
            else:
                self._attr_device_info["via_device"] = (DOMAIN, type_device_id)

        if description.use_type_unit:
            self._attr_native_unit_of_measurement = consumption.unit

    # -- Datenzugriff -------------------------------------------------------- #

    @property
    def _consumption(self) -> VivawestConsumption | None:
        return (self.coordinator.data or {}).get(self._type)

    @property
    def _meter(self) -> VivawestMeter | None:
        consumption = self._consumption
        if consumption is None or self._meter_id is None:
            return None
        return consumption.meters.get(self._meter_id)

    @property
    def _record(self) -> dict[str, Any] | None:
        """Jüngster Monat, in dem das Feld dieses Sensors einen Wert hat."""
        if self._meter_id is not None:
            source = self._meter
        else:
            source = self._consumption
        if source is None:
            return None
        return latest_record(source.records, self.entity_description.field)

    # -- Entity-Properties ---------------------------------------------------- #

    @property
    def available(self) -> bool:
        if not super().available or self._consumption is None:
            return False
        return self._meter_id is None or self._meter is not None

    @property
    def native_value(self) -> StateType | datetime:
        record = self._record
        if record is None:
            return None
        return self.entity_description.value_fn(record.get(self.entity_description.field))

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self.entity_description.use_type_unit and (c := self._consumption):
            return c.unit
        return super().native_unit_of_measurement

    @property
    def last_reset(self) -> datetime | None:
        if not self.entity_description.monthly:
            return None
        return month_start(self._record)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        attrs: dict[str, Any] = {}
        record = self._record
        if record is not None and self.entity_description.key != "last_reading":
            year, month = period_key(record)
            if year:
                attrs[ATTR_YEAR] = year
                attrs[ATTR_MONTH] = month
        if (meter := self._meter) is not None:
            attrs[ATTR_ROOM] = meter.room
            attrs[ATTR_METER_NUMBER] = meter.number
            attrs[ATTR_RATING_FACTOR] = meter.rating_factor
            if meter.device_type:
                attrs[ATTR_DEVICE_TYPE] = meter.device_type
        return attrs or None
