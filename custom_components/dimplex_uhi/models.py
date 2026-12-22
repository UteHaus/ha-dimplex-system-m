"""Static models: writable keys, curated list, typing logic."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .const import UNIT_MAP

# Platform identifiers (match the HA platform files)
PLATFORM_SENSOR = "sensor"
PLATFORM_BINARY_SENSOR = "binary_sensor"
PLATFORM_NUMBER = "number"
PLATFORM_SELECT = "select"


@dataclass(frozen=True)
class WritableSpec:
    """Definition of a writable entity."""

    key: str
    platform: str  # "number" | "select"
    min: float | None = None
    max: float | None = None
    step: float | None = None
    unit: str | None = None
    device_class: str | None = None
    # (German, English) name where the UHI name is ambiguous.
    name: tuple[str, str] | None = None


# Only what the UHI user interface lets an operator adjust. Heating-unit
# setpoints (heating circuits, hot water, pool), rapid heating and the
# automatic mode limits are created from the heating unit / operation mode
# APIs instead (see number.py, select.py).
WRITABLE_SPECS: dict[str, WritableSpec] = {
    "BA_aktiv": WritableSpec(
        key="BA_aktiv",
        platform=PLATFORM_SELECT,
    ),
    "P_WW_MIN_TEMP": WritableSpec(
        key="P_WW_MIN_TEMP",
        platform=PLATFORM_NUMBER,
        min=10,
        max=60,
        step=1,
        unit="°C",
        device_class="temperature",
        name=("Warmwasser-Minimaltemperatur", "Hot water minimum temperature"),
    ),
}

# Commissioning (EasyOn) parameters: shown read-only, they are not adjustable
# in the UHI user interface and have no read endpoint (values arrive only
# when they change, the last one is restored).
COMMISSIONING_KEYS: tuple[str, ...] = (
    "P_EVS",
    "P_EVSGT",
    "P_HK1_END",
    "P_HK1_MAX",
    "P_HK1_FWR_SOLL",
    "P_HK1_RT_GT",
    "P_WW_SOLLAB",
)

# Not created as generic sensors: P_WW_SOLL is the hot water heating unit
# setpoint (number entity).
EXCLUDED_DISCOVERY_KEYS: frozenset[str] = frozenset({"P_WW_SOLL"})

# Smart Grid (SG Ready) state as reported by the WPM inputs, in order.
SMART_GRID_KEYS: tuple[tuple[str, str], ...] = (
    ("SmartGrid_Niedrig", "low"),
    ("SmartGrid_Normal", "normal"),
    ("SmartGrid_Hoch", "high"),
    ("SmartGrid_Problem", "problem"),
)


def smart_grid_state(data: dict[str, Any]) -> str | None:
    """Current Smart Grid state from the four input flags, if one is set."""
    for key, state in SMART_GRID_KEYS:
        try:
            if int(float(data.get(key) or 0)) == 1:
                return state
        except (TypeError, ValueError):
            continue
    return None

# Core sensors that are enabled by default (in addition to the group
# DATEN_DISPLAY_BETREIBER and all writable keys).
CURATED_SENSOR_KEYS: frozenset[str] = frozenset(
    {
        "E_Aussen_T",
        "E_Vorl_T",
        "E_Rueckl_T",
        "E_Ww_Fuehl",
        "WPIO2_r_ECT_AC_Inp_Power",
        "WPIO2_r_ECT_AC_Inp_Volt",
        "WPIO2_r_ECT_Comp_Hz",
        # Efficiency: runtime, starts, backup heater, heat produced.
        "BS_Vd1",
        "BS_Vd1_SV_H",
        "BS_Vd1_SV_WW",
        "BS_ZWE",
        "WMZ_H",
        "WMZ_WW",
    }
)

# Groups whose keys are visible by default (operator display).
CURATED_GROUPS: frozenset[str] = frozenset({"DATEN_DISPLAY_BETREIBER"})


def resolve_unit(definition: dict | None, meta: dict | None) -> str | None:
    """Resolve the HA unit from definition (physicalUnit) or deviceKeys."""
    if definition:
        phys = definition.get("physicalUnit")
        if phys in UNIT_MAP:
            return UNIT_MAP[phys]
        if phys:
            return phys
    if meta:
        return UNIT_MAP.get(meta.get("unit"))
    return None


# Unit overrides for keys whose UHI physicalUnit is missing (NO_UNIT)
# but whose quantity is known (inverter telemetry, counters).
KEY_UNIT_OVERRIDES: dict[str, str] = {
    "WPIO2_r_ECT_AC_Inp_Power": "W",
    "WPIO2_r_ECT_AC_Inp_Volt": "V",
    "WPIO2_r_ECT_Comp_Hz": "Hz",
    "BS_Vd1": "h",
    "BS_Vd2": "h",
    "BS_PupVen": "h",
    "BS_WUP": "h",
    "BS_SUP": "h",
    "BS_ZWE": "h",
    "WMZ_H": "kWh",
    "WMZ_WW": "kWh",
}

# Ever-growing counters (operating hours, compressor starts, heat quantity):
# long-term statistics as totals.
TOTAL_INCREASING_KEYS: frozenset[str] = frozenset(
    {k for k, unit in KEY_UNIT_OVERRIDES.items() if unit in ("h", "kWh")}
    | {"BS_Vd1_SV_H", "BS_Vd1_SV_K", "BS_Vd1_SV_WW", "BS_Vd1_SV_SW"}
)

# Heat meters (kWh) split into 4-digit registers by the WPM. The UHI combines
# them as ST1bis4 + 10000 * ST5bis8 (uhi_getOperationData.py), but its group
# script reports WMZ_H/WMZ_WW as 0.
HEAT_METER_GROUP = "WAERMEMENGEN"
# A larger step between two live readings is a half-updated rollover of the
# blocks (they arrive in separate change bundles), not real heat.
HEAT_METER_MAX_STEP = 5000


def combine_heat_meter(values: dict[str, Any], key: str) -> int | None:
    """Heat meter in kWh from its register blocks, if both are known."""
    try:
        low = int(float(values[f"{key}_ST1bis4"]))
        mid = int(float(values[f"{key}_ST5bis8"]))
    except (KeyError, TypeError, ValueError):
        return None
    return low + 10_000 * mid


def unsigned_counter(value: Any) -> Any:
    """Undo the UHI's signed 16-bit reading of a counter register.

    The UHI turns register values above 32768 into negative numbers.
    """
    if isinstance(value, int) and not isinstance(value, bool) and value < 0:
        return value + 65536
    return value


# Key of the electrical power input (basis of the energy calculation).
ENERGY_POWER_KEY = "WPIO2_r_ECT_AC_Inp_Power"


def resolve_unit_for_key(
    key: str, definition: dict | None, meta: dict | None
) -> str | None:
    """Unit including key-specific overrides."""
    return KEY_UNIT_OVERRIDES.get(key) or resolve_unit(definition, meta)


def is_binary(definition: dict | None, meta: dict | None) -> bool:
    """Heuristic: 0/1 value range without unit -> binary_sensor."""
    if meta and meta.get("regType") == "D":
        return True
    lo = hi = None
    if definition:
        lo = definition.get("numberMin")
        hi = definition.get("numberMax")
    if (lo, hi) == (None, None) and meta:
        lo = meta.get("minVal")
        hi = meta.get("maxVal")
    if lo == 0 and hi == 1:
        unit = resolve_unit(definition, meta)
        if not unit:
            return True
    return False


def classify_platform(key: str, definition: dict | None, meta: dict | None) -> str:
    """Determine the HA platform for a key."""
    spec = WRITABLE_SPECS.get(key)
    if spec is not None:
        return spec.platform
    if is_binary(definition, meta):
        return PLATFORM_BINARY_SENSOR
    return PLATFORM_SENSOR


def is_curated(key: str, group: str | None) -> bool:
    """True if the entity should be enabled by default."""
    return (
        key in WRITABLE_SPECS or key in CURATED_SENSOR_KEYS or group in CURATED_GROUPS
    )


def coerce_number(payload: Any) -> Any:
    """Convert a write value to int/float if possible."""
    try:
        value = float(payload)
    except (TypeError, ValueError):
        return payload
    return int(value) if value.is_integer() else value


# HA unit -> (device_class, state_class) for measurement sensors.
_UNIT_CLASSES: dict[str, tuple[str | None, str]] = {
    "°C": ("temperature", "measurement"),
    "K": ("temperature", "measurement"),
    "%": (None, "measurement"),
    "s": ("duration", "measurement"),
    "min": ("duration", "measurement"),
    "h": ("duration", "measurement"),
    "rpm": (None, "measurement"),
    "bar": ("pressure", "measurement"),
    "L/h": ("volume_flow_rate", "measurement"),
    "W": ("power", "measurement"),
    "V": ("voltage", "measurement"),
    "A": ("current", "measurement"),
    "Hz": ("frequency", "measurement"),
    "kWh": ("energy", "total_increasing"),
}


def resolve_sensor_classes(unit: str | None) -> tuple[str | None, str | None]:
    """(device_class, state_class) matching the HA unit."""
    return _UNIT_CLASSES.get(unit, (None, None))


# device_class for binary sensors (0/1) based on the key
# (order = priority).
_BINARY_DC_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        (
            "hup", "zup", "wup", "sup", "pup", "zwup", "ven", "vent",
            "vd", "verdichter", "drhz", "kessel",
        ),
        "running",
    ),
    (("stf", "stoer", "fault", "ndp", "hdp", "pressost"), "problem"),
    (("sperre", "block"), "lock"),
    (("mia", "miz", "_mi", "ventil"), "opening"),
)


def resolve_binary_device_class(key: str) -> str | None:
    """BinarySensor device_class or None."""
    low = key.lower()
    for needles, dc in _BINARY_DC_RULES:
        if any(needle in low for needle in needles):
            return dc
    return None
