"""Digital Twin state for the SE7ENX room.

The Digital Twin reflects the *actual known* state of the room (as learned from
real KNX bus feedback), not merely "we sent a command". Each field also carries
a ``confirmed`` flag so callers can distinguish "requested (sent)" from
"confirmed by the bus" when a real status/feedback address is available.

Dimming is RELATIVE (DPT 3.007), so the D twin does not hold an absolute
percentage - it only records the last dimming *activity* (increase / decrease /
stop).

This module has no KNX dependency: it is a plain in-memory state holder with a
listener bus. The KnxAdapter feeds it; the dashboard / websocket reads it.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, Optional


class ConnectionStatus(str, Enum):
    CONNECTING = "connecting"
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    ERROR = "error"
    MOCK = "mock"


@dataclass
class LightState:
    on: Optional[bool] = field(default=None)
    # Last relative dimming activity from either our command or the bus.
    dimming_activity: Optional[str] = field(default=None)  # "increase"|"decrease"|"stop"|None
    # True when the value came from an actual bus telegram.
    on_confirmed: bool = field(default=False)
    dimming_activity_confirmed: bool = field(default=False)
    # Last command we sent (for the dashboard to show intent vs. reality).
    last_command: Optional[str] = field(default=None)
    updated_at: Optional[float] = field(default=None)
    updated_by: Optional[str] = field(default=None)  # "bus" | "command" | None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "on": self.on,
            "dimming_activity": self.dimming_activity,
            "on_confirmed": self.on_confirmed,
            "dimming_activity_confirmed": self.dimming_activity_confirmed,
            "last_command": self.last_command,
            "updated_at": self.updated_at,
            "updated_by": self.updated_by,
        }


@dataclass
class ShutterState:
    # DPT 1.008/1.010 are momentary; we track the last commanded movement.
    movement: Optional[str] = field(default=None)  # "up" | "down" | "stop"
    # True when the movement was confirmed by an actual bus telegram (mirrors
    # LightState.on_confirmed; required by the voice verification rule).
    movement_confirmed: bool = field(default=False)
    last_command: Optional[str] = field(default=None)
    updated_at: Optional[float] = field(default=None)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "movement": self.movement,
            "movement_confirmed": self.movement_confirmed,
            "last_command": self.last_command,
            "updated_at": self.updated_at,
        }


@dataclass
class StateEntry:
    """A single reusable state payload pushed to subscribers."""

    light: LightState = field(default_factory=LightState)
    shutter: ShutterState = field(default_factory=ShutterState)
    connection: ConnectionStatus = field(default=ConnectionStatus.DISCONNECTED)
    router_ip: Optional[str] = field(default=None)
    connection_detail: Optional[str] = field(default=None)
    mock: bool = field(default=False)
    revision: int = field(default=0)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "light": self.light.to_dict(),
            "shutter": self.shutter.to_dict(),
            "connection": self.connection.value,
            "router_ip": self.router_ip,
            "connection_detail": self.connection_detail,
            "mock": self.mock,
            "revision": self.revision,
        }


class DigitalTwin:
    """Holds the room state and notifies subscribers on change."""

    def __init__(self) -> None:
        self._entry = StateEntry()
        self._revision = 0
        self._listeners: list[Callable[[Dict[str, Any]], None]] = []

    # -- state access ---------------------------------------------------------
    @property
    def entry(self) -> StateEntry:
        return self._entry

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def light(self) -> LightState:
        return self._entry.light

    @property
    def shutter(self) -> ShutterState:
        return self._entry.shutter

    def snapshot(self) -> Dict[str, Any]:
        return self._entry.to_dict()

    # -- mutation -------------------------------------------------------------
    def set_light_on(
        self,
        value: bool,
        *,
        confirmed: bool,
        by: str = "bus",
        last_command: Optional[str] = None,
    ) -> None:
        self._entry.light.on = bool(value)
        self._entry.light.on_confirmed = bool(confirmed)
        if last_command:
            self._entry.light.last_command = last_command
        if by != "bus":
            self._entry.light.updated_by = by
        self._entry.light.updated_at = time.time()
        self._bump()

    def set_light_dimming_activity(
        self,
        activity: str,
        *,
        confirmed: bool,
        by: str = "bus",
        last_command: Optional[str] = None,
    ) -> None:
        if activity not in ("increase", "decrease", "stop"):
            raise ValueError(f"Unknown dimming activity '{activity}'.")
        self._entry.light.dimming_activity = activity
        self._entry.light.dimming_activity_confirmed = bool(confirmed)
        if last_command:
            self._entry.light.last_command = last_command
        if by != "bus":
            self._entry.light.updated_by = by
        self._entry.light.updated_at = time.time()
        self._bump()

    def set_shutter_movement(
        self,
        movement: str,
        *,
        confirmed: bool = False,
        last_command: Optional[str] = None,
    ) -> None:
        self._entry.shutter.movement = movement
        self._entry.shutter.movement_confirmed = bool(confirmed)
        if last_command:
            self._entry.shutter.last_command = last_command
        self._entry.shutter.updated_at = time.time()
        self._bump()

    def set_connection(
        self,
        status: ConnectionStatus,
        *,
        router_ip: Optional[str] = None,
        detail: Optional[str] = None,
        mock: bool = False,
    ) -> None:
        self._entry.connection = status
        if router_ip is not None:
            self._entry.router_ip = router_ip
        self._entry.connection_detail = detail
        self._entry.mock = mock
        self._bump()

    def apply_state(self, state: StateEntry) -> None:
        """Replace the whole state (used for restore / initial sync)."""
        self._entry = state
        self._bump()

    # -- subscribers ----------------------------------------------------------
    def subscribe(self, callback: Callable[[Dict[str, Any]], None]) -> Callable[[], None]:
        self._listeners.append(callback)

        def _unsub() -> None:
            if callback in self._listeners:
                self._listeners.remove(callback)

        return _unsub

    def _bump(self) -> None:
        self._revision += 1
        self._entry.revision = self._revision
        payload = self.snapshot()
        for cb in list(self._listeners):
            try:
                result = cb(payload)
                if asyncio.iscoroutine(result):
                    asyncio.get_event_loop().create_task(result)
            except Exception:  # noqa: BLE001 - a single subscriber must not break us
                import logging

                logging.getLogger("knx").exception("DigitalTwin subscriber failed")
