"""Isolated KNX adapter.

This is the single integration point between the SE7ENX Action Engine and the
KNX bus. It wraps a :class:`KnxTransport` and exposes ONLY high-level domain
methods (``set_light_on``, ``dimming_brighten``, ``shutter_up`` ...). It never
lets group addresses or DPTs leak anywhere else.

It also:

* listens to real bus telegrams (feedback) and updates the Digital Twin,
* distinguishes "command sent" from "confirmed by the bus",
* emits the ``[KNX] ...`` log lines.

Dimming is RELATIVE (DPT 3.007): the adapter only produces "increase /
decrease / stop" control telegrams - never an absolute brightness.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from . import dpt as dptmod
from .config import KnxConfig
from .state import ConnectionStatus, DigitalTwin
from .transport import KnxTransport, TransportError, build_transport

logger = logging.getLogger("knx")


class KnxError(Exception):
    """Raised when a KNX operation cannot be performed."""


class KnxAdapter:
    """High-level KNX facade."""

    def __init__(self, config: KnxConfig, twin: DigitalTwin, *, mock: bool = False) -> None:
        self.config = config
        self.twin = twin
        self.mock = mock
        self._transport: Optional[KnxTransport] = None
        self._started = False
        self._ga_dpt: Dict[str, str] = {}
        self._build_ga_map()

    # ------------------------------------------------------------------ #
    # Group address -> DPT map (used to decode incoming telegrams)        #
    # ------------------------------------------------------------------ #
    def _build_ga_map(self) -> None:
        c = self.config
        if c.light.switch:
            self._ga_dpt[c.light.switch] = dptmod.DPTSwitch
        if c.light.dimming:
            self._ga_dpt[c.light.dimming] = dptmod.DPTDimming
        if c.light.feedback_switch:
            self._ga_dpt[c.light.feedback_switch] = dptmod.DPTSwitch
        if c.shutter.up_down:
            self._ga_dpt[c.shutter.up_down] = dptmod.DPTUpDown
        if c.shutter.stop:
            self._ga_dpt[c.shutter.stop] = dptmod.DPTStart

    def dpt_for_ga(self, group_address: str) -> Optional[str]:
        return self._ga_dpt.get(group_address)

    # ------------------------------------------------------------------ #
    # Lifecycle                                                           #
    # ------------------------------------------------------------------ #
    async def start(self) -> None:
        if self._started:
            return
        self._transport = build_transport(self.config, mock=self.mock)
        self.twin.set_connection(
            ConnectionStatus.CONNECTING,
            router_ip=self.config.router_ip,
            mock=self.mock,
        )
        try:
            await self._transport.connect(
                on_telegram=self._on_telegram,
                on_connection_status=self._on_connection,
            )
        except TransportError:
            self.twin.set_connection(
                ConnectionStatus.ERROR,
                router_ip=self.config.router_ip,
                detail="Connection failed",
                mock=self.mock,
            )
            raise
        self._started = True

    async def stop(self) -> None:
        if self._transport is not None:
            await self._transport.disconnect()
        self._started = False

    @property
    def connected(self) -> bool:
        return self._started and self._transport is not None

    @property
    def is_mock(self) -> bool:
        return self.mock or not self.config.router_ip

    # ------------------------------------------------------------------ #
    # High-level actions (called by the Action Engine)                    #
    # ------------------------------------------------------------------ #
    async def set_light_on(self) -> None:
        ga = self.config.light.switch
        self._require_ga(ga, "light.switch")
        await self._write_async(ga, True, dptmod.DPTSwitch)
        self.twin.set_light_on(True, confirmed=False, by="command", last_command="LIGHT_ON")
        logger.info("[KNX] LIGHT_ON → GA %s", ga)

    async def set_light_off(self) -> None:
        ga = self.config.light.switch
        self._require_ga(ga, "light.switch")
        await self._write_async(ga, False, dptmod.DPTSwitch)
        self.twin.set_light_on(False, confirmed=False, by="command", last_command="LIGHT_OFF")
        logger.info("[KNX] LIGHT_OFF → GA %s", ga)

    async def dimming_brighten(self) -> None:
        ga = self.config.light.dimming
        self._require_ga(ga, "light.dimming")
        step = self.config.light.dimming_step
        value = dptmod.dimming_control(dptmod.DIMMING_INCREASE, step)
        await self._write_async(ga, value, dptmod.DPTDimming)
        self.twin.set_light_dimming_activity(
            "increase", confirmed=False, by="command", last_command="DIMMING_INCREASE"
        )
        logger.info("[KNX] DIMMING INCREASE → GA %s (step %s)", ga, step)

    async def dimming_darken(self) -> None:
        ga = self.config.light.dimming
        self._require_ga(ga, "light.dimming")
        step = self.config.light.dimming_step
        value = dptmod.dimming_control(dptmod.DIMMING_DECREASE, step)
        await self._write_async(ga, value, dptmod.DPTDimming)
        self.twin.set_light_dimming_activity(
            "decrease", confirmed=False, by="command", last_command="DIMMING_DECREASE"
        )
        logger.info("[KNX] DIMMING DECREASE → GA %s (step %s)", ga, step)

    async def dimming_stop(self) -> None:
        ga = self.config.light.dimming
        self._require_ga(ga, "light.dimming")
        value = dptmod.dimming_control(dptmod.DIMMING_STOP)
        await self._write_async(ga, value, dptmod.DPTDimming)
        self.twin.set_light_dimming_activity(
            "stop", confirmed=False, by="command", last_command="DIMMING_STOP"
        )
        logger.info("[KNX] DIMMING STOP → GA %s", ga)

    async def shutter_up(self) -> None:
        ga = self.config.shutter.up_down
        self._require_ga(ga, "shutter.up_down")
        # DPT 1.008: value 0 = UP.
        await self._write_async(ga, False, dptmod.DPTUpDown)
        self.twin.set_shutter_movement("up", last_command="SHUTTER_UP")
        logger.info("[KNX] SHUTTER_UP → GA %s", ga)

    async def shutter_down(self) -> None:
        ga = self.config.shutter.up_down
        self._require_ga(ga, "shutter.up_down")
        # DPT 1.008: value 1 = DOWN.
        await self._write_async(ga, True, dptmod.DPTUpDown)
        self.twin.set_shutter_movement("down", last_command="SHUTTER_DOWN")
        logger.info("[KNX] SHUTTER_DOWN → GA %s", ga)

    async def shutter_stop(self) -> None:
        ga = self.config.shutter.stop
        self._require_ga(ga, "shutter.stop")
        # DPT 1.010: value 0 = STOP, 1 = START. To stop movement we send 0.
        await self._write_async(ga, False, dptmod.DPTStart)
        self.twin.set_shutter_movement("stop", last_command="SHUTTER_STOP")
        logger.info("[KNX] SHUTTER_STOP → GA %s", ga)

    async def read(self, group_address: str, dpt: str) -> Optional[Any]:
        self._require_ga(group_address, "read")
        return await self._transport.send_read(group_address, dpt)

    async def _write_async(self, ga: str, value: Any, dpt: str) -> None:
        if self._transport is None or not self._started:
            raise KnxError("KNX adapter is not connected.")
        try:
            await self._transport.send_write(ga, value, dpt)
        except TransportError as exc:
            logger.error("[KNX] send failed %s → %s: %s", ga, value, exc)
            raise KnxError(f"KNX write failed: {exc}") from exc

    def _require_ga(self, ga: Optional[str], label: str) -> None:
        if not ga:
            raise KnxError(
                f"Group address '{label}' is not configured. "
                f"Set it in config/knx.yaml (currently null)."
            )

    # ------------------------------------------------------------------ #
    # Inbound telegrams (feedback) -> Digital Twin                        #
    # ------------------------------------------------------------------ #
    def _on_telegram(self, group_address: str, raw: bytes) -> None:
        dpt = self._ga_dpt.get(group_address)
        if dpt is None:
            logger.debug("[KNX] ignoring unknown GA %s", group_address)
            return
        value = dptmod.from_bytes(dpt, raw)
        self._apply_feedback(group_address, value, dpt)

    def _apply_feedback(self, group_address: str, value: Any, dpt: str) -> None:
        cfg = self.config

        # --- Light switch feedback -------------------------------------------
        if group_address in (cfg.light.switch, cfg.light.feedback_switch) and dpt == dptmod.DPTSwitch:
            self.twin.set_light_on(bool(value), confirmed=True, by="bus")
            logger.info("[KNX] Feedback → LIGHT = %s", "ON" if value else "OFF")
            return

        # --- Relative dimming feedback (DPT 3.007) -----------------------------
        if group_address == cfg.light.dimming and dpt == dptmod.DPTDimming:
            decoded = dptmod.decode_dimming_control(value)
            activity = decoded["direction"]
            self.twin.set_light_dimming_activity(activity, confirmed=True, by="bus")
            logger.info(
                "[KNX] Feedback → DIMMING = %s",
                activity.upper(),
            )
            return

        # --- Shutter movement (1.008) -----------------------------------------
        if group_address == cfg.shutter.up_down and dpt == dptmod.DPTUpDown:
            self.twin.set_shutter_movement(
                "up" if not value else "down",
                confirmed=True,
                last_command="SHUTTER_MOVE",
            )
            logger.info("[KNX] Feedback → SHUTTER = %s", "UP" if not value else "DOWN")
            return

        # --- Shutter stop (1.010) ---------------------------------------------
        if group_address == cfg.shutter.stop and dpt == dptmod.DPTStart:
            self.twin.set_shutter_movement("stop", confirmed=True, last_command="SHUTTER_STOP")
            logger.info("[KNX] Feedback → SHUTTER = STOP")
            return

    def _on_connection(self, status: ConnectionStatus) -> None:
        detail: Optional[str] = None
        if status == ConnectionStatus.CONNECTED:
            detail = f"Connected → {self.config.router_ip}" if self.config.router_ip else "Connected"
            logger.info("[KNX] %s", detail)
        elif status == ConnectionStatus.MOCK:
            logger.info("[KNX] MOCK bus connected (no hardware)")
        elif status == ConnectionStatus.DISCONNECTED:
            logger.info("[KNX] Disconnected")
        elif status == ConnectionStatus.ERROR:
            logger.info("[KNX] Connection error")
        self.twin.set_connection(
            status,
            router_ip=self.config.router_ip,
            detail=detail if status == ConnectionStatus.CONNECTED else None,
            mock=self.is_mock,
        )
