from __future__ import annotations

from typing import Any

AIRCON_MODE_BY_ACTION: dict[str, int] = {
    "winter": 5,
    "summer": 2,
    "fan": 4,
}


def normalize_aircon_temperature(value: Any) -> int:
    """Return a SwitchBot-compatible integer temperature.

    The IR ``setAll`` command expects an integer. ``round`` avoids truncating
    floating-point noise such as ``23.999999`` down to ``23``.
    """
    return int(round(float(value)))


def build_aircon_parameter(
    temperature: Any,
    mode: Any,
    fan_speed: Any,
    power_state: Any,
) -> str:
    """Build the canonical ``"{temperature},{mode},{fan_speed},{power}"``."""
    return (
        f"{normalize_aircon_temperature(temperature)},"
        f"{int(mode)},{int(fan_speed)},{power_state}"
    )


def normalize_aircon_parameter(parameter: str | None) -> str | None:
    """Normalize a stored ``setAll`` parameter, including legacy floats.

    Returns the original value when it is not a valid four-field parameter so
    corrupted state is never silently rewritten.
    """
    if not isinstance(parameter, str):
        return parameter
    parts = parameter.split(",")
    if len(parts) != 4:
        return parameter
    try:
        return build_aircon_parameter(parts[0], parts[1], parts[2], parts[3])
    except (TypeError, ValueError):
        return parameter


def parse_aircon_parameter(
    parameter: str | None,
) -> tuple[int, int, int, str] | None:
    """Parse a canonical or legacy parameter, returning ``None`` if invalid."""
    normalized = normalize_aircon_parameter(parameter)
    if not isinstance(normalized, str):
        return None
    parts = normalized.split(",")
    if len(parts) != 4:
        return None
    try:
        return int(parts[0]), int(parts[1]), int(parts[2]), parts[3]
    except ValueError:
        return None
