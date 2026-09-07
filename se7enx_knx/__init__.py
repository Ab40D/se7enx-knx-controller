"""SE7ENX KNX Integration.

A self-contained, isolated KNX integration layer for the SE7ENX AI project.

Design rules honoured here:

 * KNX-specific code lives ONLY in this package (transport + adapter).
 * The ActionEngine maps high-level actions to the KnxAdapter, never touching
   group addresses or DPTs directly.
 * Dimming is RELATIVE (DPT 3.007) - there is no absolute brightness control.
 * Config (group addresses, DPTs, router IP) lives in a YAML file, never in code.
 * Physical KNX programming is not modified - SE7ENX is just another KNX
   participant connected through the KNX/IP Router (MTN680329 / REG-K).
"""
from .config import KnxConfig, load_config
from .dpt import (
    DPTSwitch,
    DPTUpDown,
    DPTStart,
    DPTDimming,
    dimming_control,
    decode_dimming_control,
    to_bytes,
    from_bytes,
)
from .state import ConnectionStatus, LightState, ShutterState, DigitalTwin, StateEntry
from .transport import KnxTransport, XknxTransport, MockTransport, TransportError
from .knx_adapter import KnxAdapter, KnxError
from .action_engine import ActionEngine, Action, ActionResult

__all__ = [
    "KnxConfig",
    "load_config",
    "DPTSwitch",
    "DPTUpDown",
    "DPTStart",
    "DPTDimming",
    "dimming_control",
    "decode_dimming_control",
    "to_bytes",
    "from_bytes",
    "ConnectionStatus",
    "LightState",
    "ShutterState",
    "DigitalTwin",
    "StateEntry",
    "KnxTransport",
    "XknxTransport",
    "MockTransport",
    "TransportError",
    "KnxAdapter",
    "KnxError",
    "ActionEngine",
    "Action",
    "ActionResult",
]
