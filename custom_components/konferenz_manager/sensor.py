"""Sensoren je Konferenzraum: Status, Verzug, voraussichtliches Ende."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import MATCH_ALL, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import KonferenzConfigEntry
from .const import DOMAIN, STATUS_FINISHED, STATUS_IDLE, STATUS_PAUSED, STATUS_RUNNING
from .manager import ConferenceManager


async def async_setup_entry(
    hass: HomeAssistant, entry: KonferenzConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    manager = entry.runtime_data
    known: set[str] = set()

    @callback
    def _add_rooms() -> None:
        entities: list[SensorEntity] = []
        for key in manager.rooms:
            if key in known:
                continue
            known.add(key)
            entities += [
                RoomStatusSensor(manager, entry.entry_id, key),
                RoomDelaySensor(manager, entry.entry_id, key),
                RoomEndSensor(manager, entry.entry_id, key),
            ]
        if entities:
            async_add_entities(entities)

    _add_rooms()
    entry.async_on_unload(async_dispatcher_connect(hass, manager.signal_new_room, _add_rooms))


class _RoomSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _suffix = ""

    def __init__(self, manager: ConferenceManager, entry_id: str, room_key: str) -> None:
        self._manager = manager
        self._room_key = room_key
        room = manager.rooms[room_key]
        self._attr_unique_id = f"{entry_id}_{room_key}_{self._suffix}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_{room_key}")},
            name=f"Konferenz {room.name}",
            manufacturer="Konferenz-Manager",
        )

    @property
    def available(self) -> bool:
        return self._room_key in self._manager.rooms

    def _snap(self) -> dict[str, Any]:
        return self._manager.snapshot(self._manager.rooms[self._room_key])

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, self._manager.signal_update, self.async_write_ha_state)
        )


class RoomStatusSensor(_RoomSensor):
    """Status plus alle Daten, die die Dashboard-Karte braucht."""

    _suffix = "status"
    _attr_name = "Status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [STATUS_IDLE, STATUS_RUNNING, STATUS_PAUSED, STATUS_FINISHED]
    _unrecorded_attributes = frozenset({MATCH_ALL})

    @property
    def native_value(self) -> str:
        return self._snap()["status"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._snap()


class RoomDelaySensor(_RoomSensor):
    """Verzug in Minuten (+ = Verzug, - = früher als geplant)."""

    _suffix = "delay"
    _attr_name = "Verzug"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    @property
    def native_value(self) -> float:
        return round((self._snap()["delay_s"] or 0) / 60, 1)


class RoomEndSensor(_RoomSensor):
    """Voraussichtliches Ende der gewählten Konferenz."""

    _suffix = "projected_end"
    _attr_name = "Voraussichtliches Ende"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | None:
        end = self._snap()["projected_end"]
        return dt_util.parse_datetime(end) if end else None
