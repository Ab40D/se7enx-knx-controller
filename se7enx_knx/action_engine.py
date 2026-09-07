"""Action Engine for KNX.

The Action Engine is the SINGLE entry point for controlling KNX devices. Voice
and the dashboard BOTH call ``ActionEngine.execute(...)`` so there is never a
second, parallel implementation of KNX logic.

It exposes a small, high-level vocabulary (LIGHT_ON, LIGHT_OFF, DIMMING_INCREASE,
DIMMING_DECREASE, DIMMING_STOP, SHUTTER_UP, SHUTTER_DOWN, SHUTTER_STOP) and knows
nothing about group addresses or DPTs - those stay inside :class:`KnxAdapter`.

Dimming is RELATIVE only: there is no "set brightness" action.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional

from .knx_adapter import KnxAdapter, KnxError

logger = logging.getLogger("action_engine")


class Action(str, Enum):
    LIGHT_ON = "LIGHT_ON"
    LIGHT_OFF = "LIGHT_OFF"
    DIMMING_INCREASE = "DIMMING_INCREASE"
    DIMMING_DECREASE = "DIMMING_DECREASE"
    DIMMING_STOP = "DIMMING_STOP"
    SHUTTER_UP = "SHUTTER_UP"
    SHUTTER_DOWN = "SHUTTER_DOWN"
    SHUTTER_STOP = "SHUTTER_STOP"


@dataclass
class ActionResult:
    action: Optional[Action]
    success: bool
    message: str = ""
    error: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action.value if self.action is not None else None,
            "success": self.success,
            "message": self.message,
            "error": self.error,
        }


class ActionEngine:
    """Maps high-level actions to the KNX adapter."""

    def __init__(self, adapter: KnxAdapter) -> None:
        self.adapter = adapter

    async def execute(
        self,
        action: Action | str,
        value: Optional[float] = None,  # kept for API compat; unused for relative dimming
    ) -> ActionResult:
        if isinstance(action, str):
            try:
                action = Action(action.upper())
            except ValueError:
                return ActionResult(
                    action=None,
                    success=False,
                    error=f"Unknown action '{action}'",
                )
        try:
            # ---- Light on/off ------------------------------------------------
            if action == Action.LIGHT_ON:
                await self.adapter.set_light_on()
                return ActionResult(action, True, message="Light is on.")
            if action == Action.LIGHT_OFF:
                await self.adapter.set_light_off()
                return ActionResult(action, True, message="Light is off.")

            # ---- Relative dimming -------------------------------------------
            if action == Action.DIMMING_INCREASE:
                await self.adapter.dimming_brighten()
                return ActionResult(action, True, message="Brightness up.")
            if action == Action.DIMMING_DECREASE:
                await self.adapter.dimming_darken()
                return ActionResult(action, True, message="Brightness down.")
            if action == Action.DIMMING_STOP:
                await self.adapter.dimming_stop()
                return ActionResult(action, True, message="Dimming stopped.")

            # ---- Shutters -----------------------------------------------------
            if action == Action.SHUTTER_UP:
                await self.adapter.shutter_up()
                return ActionResult(action, True, message="Shutters up.")
            if action == Action.SHUTTER_DOWN:
                await self.adapter.shutter_down()
                return ActionResult(action, True, message="Shutters down.")
            if action == Action.SHUTTER_STOP:
                await self.adapter.shutter_stop()
                return ActionResult(action, True, message="Shutters stopped.")
        except KnxError as exc:
            logger.error("Action %s failed: %s", action.value, exc)
            return ActionResult(action, False, error=str(exc), message=f"Action failed: {exc}")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Action %s raised unexpectedly", action.value)
            return ActionResult(
                action, False, error=str(exc), message=f"Action failed unexpectedly: {exc}"
            )

        return ActionResult(action, False, error=f"Unhandled action '{action.value}'")
