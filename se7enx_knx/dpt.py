"""DPT (Datapoint Type) codec for the KNX adapter.

Only the datapoints actually used by SE7ENX today are supported:

 * DPT 1.001 (switch): 1 byte, 0 = OFF, 1 = ON.
 * DPT 1.008 (up/down): 1 byte, 0 = UP, 1 = DOWN. (verified in xknx dpt_1)
 * DPT 1.010 (start/stop): 1 byte, 0 = STOP, 1 = START. (verified in xknx dpt_1)
 * DPT 3.007 (dimming control): a 4-bit value carried in a 1-byte DPTBinary:
     bit 3 = direction (0 = DECREASE, 1 = INCREASE)
     bits 0-2 = step code (0 = break/stop, 1-7 = step size)
   (verified in xknx dpt_3.ControlDimming)

There is deliberately NO absolute (5.001) brightness codec here - SE7ENX controls
dimming only relatively, matching the physical KNX actuator.
"""
from __future__ import annotations

# Canonical DPT identifiers used across config and adapter.
DPTSwitch = "1.001"  # on/off
DPTUpDown = "1.008"  # shutter up/down
DPTStart = "1.010"  # shutter stop/start
DPTDimming = "3.007"  # relative dimming control

_ONE_BIT_DPTS = frozenset({DPTSwitch, DPTUpDown, DPTStart})
_DPT_DIMMING = DPTDimming

# Dimming control directions (mirror how the adapter / dashboard label them).
DIMMING_INCREASE = "increase"
DIMMING_DECREASE = "decrease"
DIMMING_STOP = "stop"

_DIRECTION_ALIASES = {
    "increase": DIMMING_INCREASE,
    "brighten": DIMMING_INCREASE,
    "on": DIMMING_INCREASE,
    "+": DIMMING_INCREASE,
    "decrease": DIMMING_DECREASE,
    "darken": DIMMING_DECREASE,
    "off": DIMMING_DECREASE,
    "-": DIMMING_DECREASE,
    "stop": DIMMING_STOP,
    "break": DIMMING_STOP,
}


def dpt_is_one_bit(dpt: str) -> bool:
    """True for the 1-bit DPTs encoded as a plain 0/1 byte."""
    return str(dpt).strip() in _ONE_BIT_DPTS


def dpt_is_dimming(dpt: str) -> bool:
    return str(dpt).strip() == _DPT_DIMMING


def dimming_control(direction: str, step: int = 1) -> int:
    """Build the 4-bit DPT 3.007 control byte.

    ``direction`` in {increase, decrease, stop} (aliases accepted).
    ``step`` (1-7) is the relative dim step size; ignored for stop.
    Returns a value 0-15.
    """
    direction = _DIRECTION_ALIASES.get(str(direction).strip().lower())
    if direction is None:
        raise ValueError(
            f"Unknown dimming direction '{direction}'. "
            f"Expected one of {sorted(set(_DIRECTION_ALIASES))}."
        )
    if direction == DIMMING_STOP:
        return 0  # step_code = 0 (break); direction bit is immaterial on break.
    step = max(1, min(7, int(step)))
    if direction == DIMMING_INCREASE:
        return (1 << 3) | step  # bit3 set (INCREASE) + step
    return step  # bit3 clear (DECREASE) + step


def decode_dimming_control(value: int) -> dict:
    """Decode a DPT 3.007 control byte into {direction, step}."""
    value = int(value) & 0xFF
    step_code = value & 0x07
    increase = bool(value & 0x08)
    if step_code == 0:
        return {"direction": DIMMING_STOP, "step": 0}
    return {
        "direction": DIMMING_INCREASE if increase else DIMMING_DECREASE,
        "step": step_code,
    }


def to_bytes(dpt: str, value) -> bytes:
    """Encode a Python-native value to the raw KNX bus payload bytes.

    * One-bit DPTs (1.001 / 1.008 / 1.010): a truthy value -> 1 byte of 0/1.
    * DPT 3.007: ``value`` is the already-built control byte (0-15).
    """
    dpt = str(dpt).strip()
    if dpt in _ONE_BIT_DPTS:
        return bytes((1 if value else 0,))
    if dpt == _DPT_DIMMING:
        return bytes((int(value) & 0xFF,))
    raise ValueError(f"Unsupported DPT '{dpt}'.")


def from_bytes(dpt: str, data: bytes | tuple) -> int:
    """Decode raw KNX payload bytes back to a Python-native value.

    * One-bit DPTs return 0 or 1.
    * DPT 3.007 returns the raw control byte (0-15); use ``decode_dimming_control``.
    """
    dpt = str(dpt).strip()
    if isinstance(data, tuple):
        data = bytes(data)
    if not data:
        raise ValueError(f"Empty payload for DPT '{dpt}'.")
    if dpt in _ONE_BIT_DPTS:
        return 1 if data[0] else 0
    if dpt == _DPT_DIMMING:
        return data[0]
    raise ValueError(f"Unsupported DPT '{dpt}'.")
