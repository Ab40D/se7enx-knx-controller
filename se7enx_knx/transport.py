"""KNX transport layer.

This is the ONLY place in the project that talks to ``xknx``. It provides two
interchangeable transports behind one interface:

 * :class:`XknxTransport` - real KNXnet/IP tunneling via xknx (MTN680329).
 * :class:`MockTransport` - a simulated bus for offline testing / demo.

Both deliver the same two callbacks:

 * ``on_telegram(group_address, value, dpt)`` - a telegram received on the bus.
 * ``on_connection_status(status)`` - connection state change.

``value`` is a *Python-native* value (bool->int 0/1 for 1-bit DPTs, int percent
0-100 for 5.001). DPT encoding/decoding is centralised in :mod:`.dpt`.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from abc import ABC, abstractmethod
from typing import Any, Callable, Optional

from . import dpt as dptmod
from .config import KnxConfig
from .state import ConnectionStatus

logger = logging.getLogger("knx")

# on_telegram receives (group_address, raw_payload_bytes). The caller (KnxAdapter)
# owns the group-address -> DPT map and is responsible for decoding the payload,
# so DPT knowledge stays out of the transport.
TelegramCallback = Callable[[str, bytes], None]
ConnectionCallback = Callable[[ConnectionStatus], None]


class TransportError(Exception):
    """Raised for connection / send failures on the KNX transport."""


class KnxTransport(ABC):
    """Abstract base for a KNX bus transport."""

    @abstractmethod
    async def connect(
        self,
        on_telegram: TelegramCallback,
        on_connection_status: ConnectionCallback,
    ) -> None:
        """Connect to the bus and start delivering callbacks."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Disconnect from the bus."""

    @abstractmethod
    async def send_write(self, group_address: str, value: Any, dpt: str) -> None:
        """Write a value to a group address."""

    @abstractmethod
    async def send_read(self, group_address: str, dpt: str) -> Optional[Any]:
        """Request a read (GroupValueRead) from a group address."""


# --------------------------------------------------------------------------- #
# Real KNXnet/IP tunnelling transport (wraps xknx)                             #
# --------------------------------------------------------------------------- #
class XknxTransport(KnxTransport):
    """KNXnet/IP tunneling transport backed by ``xknx``.

    Connects to the KNX/IP Router (MTN680329) exactly the way ETS does when it
    connects to the bus. The router's own programming is untouched.
    """

    def __init__(self, config: KnxConfig) -> None:
        self.config = config
        self._xknx = None
        self._send_lock = asyncio.Lock()
        self._on_telegram: Optional[TelegramCallback] = None
        self._on_connection_status: Optional[ConnectionCallback] = None

    # -- connection -----------------------------------------------------------
    async def connect(
        self,
        on_telegram: TelegramCallback,
        on_connection_status: ConnectionCallback,
    ) -> None:
        # Imported here so the module stays importable even without xknx
        # installed (e.g. the mock path).
        from xknx import XKNX
        from xknx.io import ConnectionConfig, ConnectionType
        from .state import ConnectionStatus as CS

        self._on_telegram = on_telegram
        self._on_connection_status = on_connection_status

        connection_type = (
            ConnectionType.ROUTING
            if self.config.connection_mode.value == "routing"
            else ConnectionType.TUNNELING
        )

        conn_cfg = ConnectionConfig(
            connection_type=connection_type,
            gateway_ip=self.config.router_ip,
            gateway_port=self.config.router_port,
            local_ip=self.config.local_ip,
            auto_reconnect=self.config.auto_reconnect,
            auto_reconnect_wait=self.config.auto_reconnect_wait,
        )

        self._xknx = XKNX(
            telegram_received_cb=self._handle_telegram,
            connection_state_changed_cb=self._handle_connection_state,
            connection_config=conn_cfg,
        )

        logger.info("Starting KNX connection (mode=%s)...", connection_type.name.lower())
        try:
            await self._xknx.start()
        except Exception as exc:  # noqa: BLE001
            logger.error("KNX connection failed: %s", exc)
            if self._on_connection_status:
                self._on_connection_status(CS.ERROR)
            raise TransportError(f"KNX connection failed: {exc}") from exc
        logger.info("KNX client started.")

    async def disconnect(self) -> None:
        if self._xknx is not None:
            try:
                await self._xknx.stop()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Error stopping KNX client: %s", exc)
            self._xknx = None

    # -- sending --------------------------------------------------------------
    async def send_write(self, group_address: str, value: Any, dpt: str) -> None:
        if self._xknx is None:
            raise TransportError("KNX transport is not connected.")
        from xknx.telegram import GroupAddress, Telegram
        from xknx.telegram.apci import GroupValueWrite
        from xknx.dpt import DPTArray, DPTBinary

        raw = dptmod.to_bytes(dpt, value)
        if dptmod.dpt_is_one_bit(dpt) or dptmod.dpt_is_dimming(dpt):
            payload = GroupValueWrite(DPTBinary(raw[0]))
        else:
            payload = GroupValueWrite(DPTArray(raw))
        telegram = Telegram(
            destination_address=GroupAddress(group_address),
            payload=payload,
        )
        async with self._send_lock:
            self._xknx.telegrams.put_nowait(telegram)

    async def send_read(self, group_address: str, dpt: str) -> Optional[Any]:
        if self._xknx is None:
            raise TransportError("KNX transport is not connected.")
        try:
            from xknx.tools import group_communication

            value = await group_communication.read_group_value(
                self._xknx, group_address
            )
            return value
        except Exception as exc:  # noqa: BLE001
            logger.warning("KNX read of %s failed: %s", group_address, exc)
            return None

    # -- callbacks (invoked synchronously by xknx) -----------------------------
    def _handle_telegram(self, telegram) -> None:  # noqa: ANN001
        try:
            from xknx.telegram.apci import GroupValueRead, GroupValueResponse, GroupValueWrite

            apci = telegram.payload
            if isinstance(apci, GroupValueWrite):
                action = "WRITE"
            elif isinstance(apci, GroupValueResponse):
                action = "RESPONSE"
            elif isinstance(apci, GroupValueRead):
                action = "READ"
            else:
                return
            ga = str(telegram.destination_address)
            data = self._decode_payload(apci)
            if data is None:
                return
            logger.debug("Bus telegram %s -> %s payload=%s", ga, action, data.hex())
            if self._on_telegram:
                self._on_telegram(ga, data)
        except Exception:  # noqa: BLE001
            logger.exception("Failed to process incoming KNX telegram")

    def _decode_payload(self, apci) -> Optional[bytes]:
        """Extract the raw payload bytes from a GroupValueWrite/Response."""
        from xknx.dpt import DPTArray, DPTBinary

        value = getattr(apci, "value", None)
        if value is None:
            # GroupValueRead / other APCI carry no value.
            return None
        if isinstance(value, DPTBinary):
            return bytes((value.value,))
        if isinstance(value, DPTArray):
            return bytes(value.value)
        return None

    def _handle_connection_state(self, state) -> None:  # noqa: ANN001
        if self._on_connection_status is None:
            return
        # xknx 3.20.x passes an enum such as
        # XKNXConnectionState.CONNECTING.
        raw_name = getattr(state, "name", None)
        if raw_name is None:
            raw_name = str(state).split(".")[-1]
        name = raw_name.lower()
        try:
            status = ConnectionStatus(name)
        except ValueError:
            return
        self._on_connection_status(status)


# --------------------------------------------------------------------------- #
# Mock transport (offline test / demo)                                         #
# --------------------------------------------------------------------------- #
class MockTransport(KnxTransport):
    """Simulated KNX bus for offline testing.

    It echoes every write back on the same group address (as an actuator would
    send a status telegram) so the Digital Twin / dashboard feedback path can be
    exercised without hardware. It is always reported as ``mock`` so it can
    never be mistaken for the real bus.
    """

    def __init__(self, config: KnxConfig) -> None:
        self.config = config
        self._connected = False
        self._on_telegram: Optional[TelegramCallback] = None
        self._on_connection_status: Optional[ConnectionCallback] = None
        self._last_write_at: dict[str, float] = {}

    @property
    def connected(self) -> bool:
        return self._connected

    async def connect(
        self,
        on_telegram: TelegramCallback,
        on_connection_status: ConnectionCallback,
    ) -> None:
        self._on_telegram = on_telegram
        self._on_connection_status = on_connection_status
        self._connected = True
        if self._on_connection_status:
            self._on_connection_status(ConnectionStatus.MOCK)
        logger.info("Mock KNX bus connected (no real hardware).")

    async def disconnect(self) -> None:
        self._connected = False
        if self._on_connection_status:
            self._on_connection_status(ConnectionStatus.DISCONNECTED)

    async def send_write(self, group_address: str, value: Any, dpt: str) -> None:
        if not self._connected:
            raise TransportError("Mock transport not connected.")
        # Echo the written value back as "bus feedback" shortly after.
        self._last_write_at[group_address] = time.time()
        _echo = asyncio.create_task(self._echo(group_address, value, dpt))
        logger.debug("Mock write scheduled %s", group_address)

    async def send_read(self, group_address: str, dpt: str) -> Optional[Any]:
        return None

    async def _echo(self, group_address: str, value: Any, dpt: str) -> None:
        await asyncio.sleep(0.15)
        if not self._connected:
            return
        # Deliver the raw payload bytes back as a "bus status" telegram, exactly
        # as the real transport would. The adapter decodes using the DPT.
        raw = dptmod.to_bytes(dpt, value)
        if self._on_telegram:
            self._on_telegram(group_address, raw)


def build_transport(config: KnxConfig, *, mock: bool = False) -> KnxTransport:
    """Create the appropriate transport for the config.

    ``mock`` forces the simulated transport (used for offline testing/demo).
    Otherwise, if no ``router_ip`` is configured we warn and fall back to mock so
    the dashboard still runs, but it will be clearly labelled as mock.
    """
    if mock:
        return MockTransport(config)
    if not config.router_ip:
        logger.warning(
            "No router_ip configured in KNX config - using MOCK transport. "
            "Set knx.router_ip to connect to the MTN680329."
        )
        return MockTransport(config)
    return XknxTransport(config)
