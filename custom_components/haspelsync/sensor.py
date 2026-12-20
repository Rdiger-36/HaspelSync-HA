from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, PERCENTAGE, UnitOfMass, UnitOfTemperature, UnitOfTime
from homeassistant.util import dt as dt_util

from .const import DOMAIN, DATA_COORDINATORS
from .coordinator import AmsPrinterCoordinator
from .entity import DRYING_STATES, AmsEntity, AmsSlotEntity, AmsUnitEntity, async_track_members, drying_status, drying_attributes


@dataclass(frozen=True, kw_only=True)
class AmsPrinterSensorDescription(SensorEntityDescription):
    """A printer sensor and the way it reads its value out of the coordinator."""

    value: Callable[[AmsPrinterCoordinator], Any]
    attributes: Callable[[AmsPrinterCoordinator], dict] | None = None


def _progress(coordinator: AmsPrinterCoordinator):
    """The print progress in percent, or None while no layer count is known.

    Layers are what the backend reports, so they are what the progress is built
    from. It stays None rather than 0 for a printer that is idle, because a
    finished print and a print that has not started would otherwise look the
    same on a graph.
    """
    job = coordinator.print_job
    total = job.get("totalLayers")
    layer = job.get("layerNum")
    if not total or layer is None:
        return None
    return min(round(layer / total * 100, 1), 100)


def _timestamp(value):
    """Parses a backend timestamp, which is ISO 8601 in UTC or absent."""
    if not value:
        return None
    parsed = dt_util.parse_datetime(value)
    return dt_util.as_utc(parsed) if parsed else None


def _epoch(value):
    """Reads a backend time in epoch milliseconds, the unit /api/print uses."""
    if value is None:
        return None
    return dt_util.utc_from_timestamp(value / 1000)


def _consumption(entries):
    """The per filament figures of /api/print, as a list a template can walk.

    The backend keys them by the position of the filament in the slicer's list.
    Only what a person looks at is kept: the slot, the grams and the material.
    From backend 1.4.0 on a filament split at an AMS refill has two entries, the
    part printed before the switch and the part after it, each carrying a
    `refill` block. The part before sorts first, so the list reads in the order
    the spools were used.
    """
    rows = []
    for entry in sorted(
        (e for e in (entries or {}).values() if isinstance(e, dict)),
        key=lambda e: (e.get("index") or 0, not (e.get("refill") or {}).get("before")),
    ):
        row = {
            "slot": entry.get("matchedAmsId") or entry.get("amsId"),
            "grams": entry.get("grams"),
            "type": entry.get("type"),
            "color": _hex_color(entry.get("color")),
        }
        refill = entry.get("refill")
        if isinstance(refill, dict):
            row["refill"] = {
                "before": refill.get("before"),
                "from": refill.get("from"),
                "to": refill.get("to"),
                "layer": refill.get("layer"),
            }
        rows.append(row)
    return rows


def _emptied_slots(coordinator: AmsPrinterCoordinator) -> list:
    """The slots the running print drew from that the AMS reports empty now.

    Their grams are still booked on the spool they held, which is named here,
    and where the AMS took over from a backup slot the slot it switched to.
    """
    rows = []
    for entry in coordinator.print_job.get("emptiedSlots") or []:
        if not isinstance(entry, dict):
            continue
        spool = entry.get("spool") or {}
        refill = entry.get("refill") or {}
        rows.append({
            "slot": entry.get("amsId"),
            "spool_id": spool.get("id"),
            "spool_name": spool.get("name"),
            "refill_to": refill.get("to"),
            "refill_layer": refill.get("layer"),
        })
    return rows


def _holder_filaments(coordinator: AmsPrinterCoordinator) -> list:
    """The filaments of a print that take turns on one external holder.

    Bambu Studio's "Use Multicolor with External" stops at every change for the
    spool to be swapped by hand, and the printer never says which spool went in.
    Each filament is booked on the spool named for it in the backend Web UI, so
    a filament without one is what an automation would warn about.
    """
    rows = []
    for entry in coordinator.print_job.get("holderFilaments") or []:
        if not isinstance(entry, dict):
            continue
        spool = entry.get("spool") or {}
        rows.append({
            "index": entry.get("index"),
            "slot": entry.get("amsId"),
            "type": entry.get("type"),
            "color": _hex_color(entry.get("color")),
            "grams": entry.get("grams"),
            "used_grams": entry.get("usedGrams"),
            "spool_id": spool.get("id"),
            "status": entry.get("status"),
        })
    return rows


def _ran_out(summary: dict) -> list:
    """The spools an AMS refill ran empty while Spoolman still lists weight on them."""
    return [
        {
            "spool_id": entry.get("spoolId"),
            "slot": entry.get("amsId"),
            "vendor": entry.get("vendor"),
            "material": entry.get("material"),
            "spool_name": entry.get("spoolName"),
            "color": _hex_color(entry.get("color")),
            "remaining_weight": entry.get("remainingWeight"),
            "archived": entry.get("archived"),
            "assignment_released": entry.get("assignmentReleased"),
        }
        for entry in summary.get("ranOut") or []
        if isinstance(entry, dict)
    ]


def _active_slot_attributes(coordinator: AmsPrinterCoordinator) -> dict:
    """What sits in the slot that feeds the printing nozzle."""
    slot = coordinator.slots.get(coordinator.status.get("activeSlot")) or {}
    slot_data = slot.get("slot") or {}
    return {
        "filament_name": slot.get("filamentName"),
        "material": slot.get("material"),
        "color": _hex_color(slot_data.get("tray_color")),
        "spool_id": slot.get("spoolmanId"),
    }


def _print_error_details(coordinator: AmsPrinterCoordinator, parts) -> list:
    """The parts of a print error, each worded in the language of Home Assistant.

    The backend sends Bambu Lab's sentence for a code in every language it
    ships, keyed by language code. The one matching the Home Assistant language
    is picked, English where that language is not shipped, and the code stays
    next to it for an automation that compares rather than reads.
    """
    language = (coordinator.hass.config.language or "en").split("-")[0].lower()
    details = []
    for part in parts or []:
        if not isinstance(part, dict):
            continue
        texts = part.get("texts") or {}
        details.append({
            "kind": part.get("kind"),
            "code": part.get("code"),
            "text": texts.get(language) or texts.get("en"),
        })
    return details


def _last_print_attributes(coordinator: AmsPrinterCoordinator) -> dict:
    """The closing report of the last print: what was booked where."""
    summary = coordinator.print_job.get("lastPrintSummary") or {}
    duration = summary.get("durationMs")
    return {
        "job_name": summary.get("jobName"),
        "started": _epoch(summary.get("startedAt")),
        "ended": _epoch(summary.get("endedAt")),
        "duration_minutes": round(duration / 60000) if duration else None,
        "layer": summary.get("layerNum"),
        "total_layers": summary.get("totalLayers"),
        # The English line of the backend log, kept as it is for an automation
        # that already reads it. The worded parts follow in the HA language.
        "error": summary.get("printError"),
        "error_details": _print_error_details(coordinator, summary.get("printErrorDetails")),
        "note": summary.get("note"),
        # Where the sliced file came from, printer, cloud or upload, and when
        # none was read, why: one of the kinds of the sliced file sensor.
        "slice_source": summary.get("sliceSource"),
        "unbooked_reason": summary.get("reason"),
        "ran_out": _ran_out(summary),
        "bookings": [
            {
                "slot": row.get("amsId"),
                "grams": row.get("grams"),
                "status": row.get("status"),
                "spool_id": row.get("spoolId"),
                "note": row.get("note"),
            }
            for row in summary.get("rows") or []
        ],
        "result_clears_at": _epoch(coordinator.print_job.get("printResetAt")),
    }


PRINTER_SENSORS: tuple[AmsPrinterSensorDescription, ...] = (
    AmsPrinterSensorDescription(
        key="print_state",
        translation_key="print_state",
        icon="mdi:printer-3d",
        value=lambda c: c.status.get("gcodeState"),
        attributes=lambda c: {
            "job_name": c.print_job.get("jobName"),
            # Set when the job is named after a MakerWorld print profile rather
            # than after the model, which is when the job name says nothing.
            "model_title": c.print_job.get("modelTitle"),
            "layer": c.print_job.get("layerNum"),
            "total_layers": c.print_job.get("totalLayers"),
            "consumption_booked": c.print_job.get("consumptionBooked"),
            "consumption_needed": _consumption(c.print_job.get("fullConsumption")),
            "consumption_so_far": _consumption(c.print_job.get("consumption")),
            # printer for the USB stick or SD card, cloud for the cloud link,
            # upload for a file handed to the backend Web UI. None until read.
            "slice_source": c.print_job.get("sliceSource"),
            "sliced_file_upload": c.print_job.get("slicedFileUpload"),
            "emptied_slots": _emptied_slots(c),
            "holder_filaments": _holder_filaments(c),
        },
    ),
    # The next four are filled by the backend only while a print is active and
    # are None otherwise, because the printer keeps reporting the last values of
    # a job that is already over.
    AmsPrinterSensorDescription(
        key="print_stage",
        translation_key="print_stage",
        icon="mdi:list-status",
        value=lambda c: c.print_job.get("stage"),
        attributes=lambda c: {
            "preparing": c.print_job.get("preparing"),
            # The number the printer reports for the stage, for an automation
            # that compares rather than reads the words.
            "stage_code": c.print_job.get("stageCode"),
        },
    ),
    AmsPrinterSensorDescription(
        key="print_remaining_time",
        translation_key="print_remaining_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value=lambda c: c.print_job.get("remainingMinutes"),
    ),
    AmsPrinterSensorDescription(
        key="print_start",
        translation_key="print_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda c: _epoch(c.print_job.get("startedAt")),
    ),
    AmsPrinterSensorDescription(
        key="print_end",
        translation_key="print_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        # Empty while paused: the backend names no end that would slide forward
        # for as long as the pause lasts.
        value=lambda c: _epoch(c.print_job.get("estimatedEndAt")),
    ),
    AmsPrinterSensorDescription(
        key="print_progress",
        translation_key="print_progress",
        icon="mdi:progress-clock",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value=_progress,
    ),
    AmsPrinterSensorDescription(
        key="active_slot",
        translation_key="active_slot",
        icon="mdi:printer-3d-nozzle-outline",
        # Null while nothing is loaded, which reads as unknown here.
        value=lambda c: c.status.get("activeSlot"),
        attributes=lambda c: _active_slot_attributes(c),
    ),
    AmsPrinterSensorDescription(
        key="last_print",
        translation_key="last_print",
        icon="mdi:history",
        value=lambda c: (c.print_job.get("lastPrintSummary") or {}).get("state"),
        attributes=lambda c: _last_print_attributes(c),
    ),
    AmsPrinterSensorDescription(
        key="last_ams_update",
        translation_key="last_ams_update",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda c: _timestamp(c.status.get("lastMqttAmsUpdate")),
    ),
    AmsPrinterSensorDescription(
        key="last_printer_message",
        translation_key="last_printer_message",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda c: _timestamp(c.status.get("lastMqttUpdate")),
    ),
    AmsPrinterSensorDescription(
        key="backend_version",
        translation_key="backend_version",
        icon="mdi:tag-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda c: c.status.get("VERSION"),
        attributes=lambda c: {
            "mode": c.status.get("MODE"),
            "legacy_mode": c.status.get("LEGACY_MODE"),
            "spoolman_url": c.status.get("SPOOLMAN_URL"),
        },
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    """Sets up the printer, AMS unit and slot sensors of this entry."""
    coordinators = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATORS]

    entities = [
        AmsPrinterSensor(coordinator, description)
        for coordinator in coordinators.values()
        for description in PRINTER_SENSORS
    ]
    async_add_entities(entities)

    for coordinator in coordinators.values():
        async_track_members(
            entry,
            coordinator,
            async_add_entities,
            lambda c=coordinator: c.ams_units,
            lambda ams_id, c=coordinator: [
                AmsHumiditySensor(c, ams_id),
                AmsHumidityLevelSensor(c, ams_id),
                AmsTemperatureSensor(c, ams_id),
                AmsDryingRemainingSensor(c, ams_id),
                AmsDryingStatusSensor(c, ams_id),
            ],
        )
        # Only a unit that measures per zone, the AMS 3H of an H3C, has a
        # drying zone with readings of its own beside the ordinary one.
        async_track_members(
            entry,
            coordinator,
            async_add_entities,
            lambda c=coordinator: {ams_id for ams_id, unit in c.ams_units.items() if _dryer_zone(unit)},
            lambda ams_id, c=coordinator: [
                AmsDryerZoneHumiditySensor(c, ams_id),
                AmsDryerZoneTemperatureSensor(c, ams_id),
            ],
        )
        async_track_members(
            entry,
            coordinator,
            async_add_entities,
            lambda c=coordinator: c.slots,
            lambda ams_id, c=coordinator: [
                AmsSlotSensor(c, ams_id),
                AmsSlotWeightSensor(c, ams_id),
                AmsSlotPercentageSensor(c, ams_id),
            ],
        )


class AmsPrinterSensor(AmsEntity, SensorEntity):
    """One reading about the printer itself, its backend or its current print."""

    entity_description: AmsPrinterSensorDescription

    def __init__(self, coordinator: AmsPrinterCoordinator, description: AmsPrinterSensorDescription):
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        return self.entity_description.value(self.coordinator)

    @property
    def extra_state_attributes(self):
        if not self.entity_description.attributes:
            return None
        return self.entity_description.attributes(self.coordinator)


def _zones(unit: dict) -> list:
    """The zones of a unit that measures per zone, empty for every other unit.

    From backend 1.4.0 on the AMS 3H of an H3C reports its seven ordinary slots
    and its two drying slots as zones with readings of their own, and the
    readings of the unit itself are null then.
    """
    return [zone for zone in unit.get("zones") or [] if isinstance(zone, dict)]


def _ordinary_zone(unit: dict) -> dict:
    """The zone without the heater, the one that holds most slots."""
    return next((zone for zone in _zones(unit) if not zone.get("dryer")), {})


def _dryer_zone(unit: dict) -> dict:
    """The zone with the heater, empty on a unit without zones."""
    return next((zone for zone in _zones(unit) if zone.get("dryer")), {})


def _unit_reading(unit: dict, key: str):
    """A reading of the unit, from its ordinary zone where the unit has none.

    An AMS 3H reports null for the unit itself, and the ordinary zone is what
    the AMS shows for the slots most spools sit in, so the unit sensors keep a
    value there. The drying zone has sensors of its own.
    """
    value = unit.get(key)
    if value is None:
        value = _ordinary_zone(unit).get(key)
    return value


def _zone_attributes(unit: dict) -> dict:
    """The zones of a unit as attributes, nothing on a unit without zones."""
    zones = _zones(unit)
    if not zones:
        return {}
    return {
        "zones": [
            {
                "slots": zone.get("slots") or [],
                "dryer": bool(zone.get("dryer")),
                "humidity": zone.get("humidityPercent"),
                "humidity_level": zone.get("humidity"),
                "temperature": zone.get("temperature"),
            }
            for zone in zones
        ]
    }


class AmsHumiditySensor(AmsUnitEntity, SensorEntity):
    """The humidity inside one AMS unit in percent."""

    _attr_translation_key = "ams_humidity"
    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, ams_id):
        super().__init__(coordinator, "ams_humidity", ams_id)

    @property
    def native_value(self):
        return _unit_reading(self.unit, "humidityPercent")

    @property
    def extra_state_attributes(self):
        # The model is what the printer reports for the unit, AMS 2 Pro, AMS HT
        # and so on, and it explains why a unit has a dryer or none.
        return {"model": self.unit.get("model"), **_zone_attributes(self.unit)}


class AmsHumidityLevelSensor(AmsUnitEntity, SensorEntity):
    """The humidity level 1 to 5 an AMS shows as its drop icons.

    Kept beside the percentage because the two come from different fields and an
    AMS that reports only the level exists: the percentage is then empty and the
    level is the only reading there is.
    """

    _attr_translation_key = "ams_humidity_level"
    _attr_icon = "mdi:water-percent"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, ams_id):
        super().__init__(coordinator, "ams_humidity_level", ams_id)

    @property
    def native_value(self):
        return _unit_reading(self.unit, "humidity")


class AmsTemperatureSensor(AmsUnitEntity, SensorEntity):
    """The temperature inside one AMS unit."""

    _attr_translation_key = "ams_temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, ams_id):
        super().__init__(coordinator, "ams_temperature", ams_id)

    @property
    def native_value(self):
        return _unit_reading(self.unit, "temperature")


class AmsDryerZoneEntity(AmsUnitEntity, SensorEntity):
    """Base for a reading of the drying zone of an AMS 3H."""

    _reading: str

    @property
    def available(self) -> bool:
        return super().available and bool(_dryer_zone(self.unit))

    @property
    def native_value(self):
        return _dryer_zone(self.unit).get(self._reading)

    @property
    def extra_state_attributes(self):
        return {"slots": _dryer_zone(self.unit).get("slots") or []}


class AmsDryerZoneHumiditySensor(AmsDryerZoneEntity):
    """The humidity in the drying zone of an AMS 3H in percent."""

    _attr_translation_key = "ams_dryer_zone_humidity"
    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _reading = "humidityPercent"

    def __init__(self, coordinator, ams_id):
        super().__init__(coordinator, "ams_dryer_zone_humidity", ams_id)


class AmsDryerZoneTemperatureSensor(AmsDryerZoneEntity):
    """The temperature in the drying zone of an AMS 3H."""

    _attr_translation_key = "ams_dryer_zone_temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _reading = "temperature"

    def __init__(self, coordinator, ams_id):
        super().__init__(coordinator, "ams_dryer_zone_temperature", ams_id)


class AmsDryingRemainingSensor(AmsUnitEntity, SensorEntity):
    """How many minutes of drying are left in one AMS unit.

    Only a unit with a dryer reports the drying block at all, so this stays
    unavailable on an AMS that cannot dry rather than claiming zero minutes.
    """

    _attr_translation_key = "ams_drying_remaining"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    def __init__(self, coordinator, ams_id):
        super().__init__(coordinator, "ams_drying_remaining", ams_id)

    @property
    def available(self) -> bool:
        return super().available and self.unit.get("drying") is not None

    @property
    def native_value(self):
        return (self.unit.get("drying") or {}).get("remainingMinutes")

    @property
    def extra_state_attributes(self):
        return drying_attributes(self.unit.get("drying") or {})


class AmsDryingStatusSensor(AmsUnitEntity, SensorEntity):
    """What the dryer of one AMS unit is doing.

    More than the drying switch says: a dryer cooling down after its cycle or
    stopped by an error is not drying, but it is not idle either. Unknown where
    the unit names no state, a backend before 1.4.0 among them.
    """

    _attr_translation_key = "ams_drying_status"
    _attr_icon = "mdi:heat-wave"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = DRYING_STATES

    def __init__(self, coordinator, ams_id):
        super().__init__(coordinator, "ams_drying_status", ams_id)

    @property
    def available(self) -> bool:
        return super().available and self.unit.get("drying") is not None

    @property
    def native_value(self):
        return drying_status(self.unit.get("drying") or {})

    @property
    def extra_state_attributes(self):
        return {"phase": (self.unit.get("drying") or {}).get("phase")}


def _grams(value):
    """Reads a spool weight the AMS reports, or None when there is none.

    The backend passes tray_weight through as the printer sends it, which is a
    string such as "1000", and an empty slot as the number 0. JavaScript on the
    dashboard coerces either, Python raises on the string.
    """
    try:
        grams = float(value)
    except (TypeError, ValueError):
        return None
    return grams if grams > 0 else None


def _hex_color(value):
    """A colour as #RRGGBB, the form a Home Assistant card takes.

    The AMS appends an alpha byte, RRGGBBAA, and Spoolman sends six digits
    without the hash. Anything that is not a colour becomes None.
    """
    value = (value or "").strip().lstrip("#")
    if len(value) not in (6, 8):
        return None
    try:
        int(value, 16)
    except ValueError:
        return None
    return f"#{value[:6].upper()}"


def _remaining(slot: dict, legacy_mode: bool):
    """Resolves what is left on the spool in a slot.

    The same resolution the backend dashboard makes, so both show one figure:
    the AMS RFID remain percentage is the source only in legacy mode, because
    the G-code tracking does not keep it current. Wherever a Spoolman spool is
    linked, its weight wins, and the total is then the filament weight rather
    than the value the tag carries. The one deliberate difference is the missing
    reading below.

    @returns weight in grams, percentage and total weight, each possibly None
    """
    slot_data = slot.get("slot") or {}
    remain = slot_data.get("remain")
    tray_weight = _grams(slot_data.get("tray_weight"))

    # The AMS reports -1 while it has no reading, for the first seconds after a
    # spool goes in and for every spool without an RFID tag. The dashboard prints
    # that number, a sensor may not: a negative percentage is not a measurement
    # and it would sit in the history forever.
    if remain is not None and remain < 0:
        remain = None

    weight = slot.get("amsWeight")
    if weight is None and remain is not None and tray_weight:
        weight = round(tray_weight / 100 * remain)

    percentage = slot.get("correctedRemain")
    if percentage is None:
        percentage = remain

    total = round(tray_weight) if tray_weight else None
    spool = slot.get("existingSpool") or {}
    # An archived spool still sits in the slot and Spoolman still knows its
    # weight, so the dashboard reads it off Spoolman like a linked one.
    linked = slot.get("connectedViaTag") or slot.get("connectedViaMapping") or slot.get("archived")

    if not legacy_mode and linked and spool.get("remaining_weight") is not None:
        weight = round(spool["remaining_weight"])
        full = (spool.get("filament") or {}).get("weight")
        if spool.get("remaining_percentage") is not None:
            percentage = round(spool["remaining_percentage"])
        elif full:
            percentage = round(spool["remaining_weight"] / full * 100)
        if full:
            total = round(full)

    return weight, percentage, total


class AmsSlotSensor(AmsSlotEntity, SensorEntity):
    """What sits in one AMS slot.

    The state is the filament name, which is what a dashboard shows, and
    everything else about the slot rides along as an attribute. That keeps the
    slot readable as a single entity without an entity per field.
    """

    _attr_translation_key = "slot"
    _attr_icon = "mdi:printer-3d-nozzle"

    def __init__(self, coordinator, ams_id):
        super().__init__(coordinator, "slot", ams_id)

    @property
    def native_value(self):
        slot = self.slot
        # An empty slot has no filament name, and its slot state is the only
        # thing there is to show.
        return slot.get("filamentName") or slot.get("slotState")

    @property
    def extra_state_attributes(self):
        slot = self.slot
        slot_data = slot.get("slot") or {}
        weight, percentage, total = _remaining(slot, bool(self.coordinator.status.get("LEGACY_MODE")))

        spool = slot.get("existingSpool") or {}
        filament = spool.get("filament") or {}

        # The names ha-bambulab gives the same values where it has them, so a
        # card written for one reads the other. What the tag and the printer's
        # filament table say comes first, what Spoolman holds for the spool
        # after it under a spoolman_ prefix.
        return {
            "ams_slot": self._ams_id,
            "active": self.coordinator.status.get("activeSlot") == self._ams_id,
            "empty": slot.get("slotState") == "Empty",
            "slot_state": slot.get("slotState"),
            "name": slot.get("filamentName"),
            "filament_name": slot.get("filamentName"),
            "material": slot.get("material"),
            "vendor": slot.get("vendor"),
            "type": slot_data.get("tray_type"),
            "tray_type": slot_data.get("tray_type"),
            "sub_brand": slot_data.get("tray_sub_brands"),
            "filament_id": slot_data.get("tray_info_idx"),
            "preset_name": slot_data.get("preset_name"),
            "preset_vendor": slot_data.get("preset_vendor"),
            "color": _hex_color(slot_data.get("tray_color")),
            "colors": [c for c in map(_hex_color, slot_data.get("cols") or []) if c],
            "remain": slot_data.get("remain"),
            "tray_weight": _grams(slot_data.get("tray_weight")),
            "tray_diameter": slot_data.get("tray_diameter"),
            "nozzle_temp_min": slot_data.get("nozzle_temp_min"),
            "nozzle_temp_max": slot_data.get("nozzle_temp_max"),
            "bed_temp": slot_data.get("bed_temp"),
            "dry_temp": slot_data.get("drying_temp"),
            "dry_time": slot_data.get("drying_time"),
            "k_value": slot_data.get("k"),
            "tag_uid": slot_data.get("tag_uid"),
            "tray_uuid": slot_data.get("tray_uuid"),
            "remaining_weight": weight,
            "remaining_percentage": percentage,
            "total_weight": total,
            "spool_id": slot.get("spoolmanId"),
            "spoolman_filament_id": filament.get("id"),
            "spoolman_filament_weight": filament.get("weight"),
            "spoolman_initial_weight": spool.get("initial_weight"),
            "spoolman_color": _hex_color(filament.get("color_hex")),
            "spoolman_colors": [c for c in map(_hex_color, (filament.get("multi_color_hexes") or "").split(",")) if c],
            "connected_via_tag": slot.get("connectedViaTag"),
            "connected_via_mapping": slot.get("connectedViaMapping"),
            "assigned_automatically": slot.get("assignedAutomatically"),
            "archived": slot.get("archived"),
            "action": slot.get("option"),
            "error": slot.get("error"),
        }


class AmsSlotWeightSensor(AmsSlotEntity, SensorEntity):
    """The grams left on the spool in one slot."""

    _attr_translation_key = "slot_remaining_weight"
    _attr_device_class = SensorDeviceClass.WEIGHT
    _attr_native_unit_of_measurement = UnitOfMass.GRAMS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, ams_id):
        super().__init__(coordinator, "slot_remaining_weight", ams_id)

    @property
    def native_value(self):
        weight, _, _ = _remaining(self.slot, bool(self.coordinator.status.get("LEGACY_MODE")))
        return weight

    @property
    def extra_state_attributes(self):
        _, _, total = _remaining(self.slot, bool(self.coordinator.status.get("LEGACY_MODE")))
        return {"total_weight": total}


class AmsSlotPercentageSensor(AmsSlotEntity, SensorEntity):
    """How much of the spool in one slot is left, in percent."""

    _attr_translation_key = "slot_remaining_percentage"
    _attr_icon = "mdi:gauge"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, ams_id):
        super().__init__(coordinator, "slot_remaining_percentage", ams_id)

    @property
    def native_value(self):
        _, percentage, _ = _remaining(self.slot, bool(self.coordinator.status.get("LEGACY_MODE")))
        return percentage
