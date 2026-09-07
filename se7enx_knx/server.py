"""FastAPI dashboard server for the SE7ENX KNX integration.

Serves the test dashboard that talks to the SAME Action Engine that voice uses.
The dashboard exercises KNX; the voice endpoints added here run the multilingual
voice pipeline (Whisper -> intent -> ActionEngine -> KNX feedback -> Piper) on
top of the exact same components. No parallel KNX logic anywhere.

Endpoints:
 * GET /                 -> dashboard HTML
 * GET /api/state        -> current Digital Twin snapshot
 * GET /api/connection   -> connection status
 * GET /api/config       -> effective KNX configuration flags
 * POST /api/action      -> execute a high-level Action (LIGHT_ON, DIMMING, ...)
 * WS /ws                -> live state + [KNX]/[VOICE] log + voice event push
 * GET /api/voice/status -> voice pipeline status (STT/TTS availability, last result)
 * POST /api/voice/utterance -> raw WAV bytes from the browser mic (full pipeline)
 * POST /api/voice/text  -> typed command {"text": ..., "lang": ...} (no mic needed)
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse

from . import dashboard_html
from .action_engine import Action, ActionEngine, ActionResult
from .config import load_config
from .knx_adapter import KnxAdapter, KnxError
from .state import DigitalTwin
from .voice.agent import VoiceAgent
from .voice.stt import FasterWhisperSTT
from .voice.tts import PiperTTS

logger = logging.getLogger("se7enx")

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "knx.yaml"


# --------------------------------------------------------------------------- #
# A logging handler that mirrors [KNX]/[VOICE] lines to connected websockets    #
# --------------------------------------------------------------------------- #
class WebSocketLogHandler(logging.Handler):
    def __init__(self, broadcaster: "Broadcaster") -> None:
        super().__init__()
        self.broadcaster = broadcaster

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            if msg.startswith("[KNX]") or msg.startswith("[VOICE]"):
                self.broadcaster.publish_event("log", {"line": msg})
        except Exception:  # noqa: BLE001
            pass


class Broadcaster:
    """Simple fan-out of JSON events to all connected websockets."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)

    def publish_event(self, kind: str, payload: dict) -> None:
        """Best-effort, non-blocking push. Async delivery scheduled."""
        event = {"kind": kind, **payload}
        loop = asyncio.get_event_loop()
        loop.create_task(self._broadcast(event))

    async def _broadcast(self, event: dict) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(event)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            await self.disconnect(ws)


# --------------------------------------------------------------------------- #
# App factory                                                                   #
# --------------------------------------------------------------------------- #
def create_app(config_path=DEFAULT_CONFIG, *, mock: bool = False) -> FastAPI:
    config = load_config(config_path)
    twin = DigitalTwin()
    adapter = KnxAdapter(config, twin, mock=mock)
    engine = ActionEngine(adapter)
    broadcaster = Broadcaster()

    # Mirror [KNX]/[VOICE] logs to the dashboard.
    knx_logger = logging.getLogger("knx")
    ws_handler = WebSocketLogHandler(broadcaster)
    ws_handler.setFormatter(logging.Formatter("%(message)s"))
    if not any(isinstance(h, WebSocketLogHandler) for h in knx_logger.handlers):
        knx_logger.addHandler(ws_handler)
    voice_logger = logging.getLogger("voice.agent")
    voice_handler = WebSocketLogHandler(broadcaster)
    voice_handler.setFormatter(logging.Formatter("%(message)s"))
    if not any(isinstance(h, WebSocketLogHandler) for h in voice_logger.handlers):
        voice_logger.addHandler(voice_handler)

    # Push Digital Twin changes to the dashboard.
    twin.subscribe(lambda payload: broadcaster.publish_event("state", {"state": payload}))

    # ---- Voice pipeline (Whisper -> intents -> ActionEngine -> Piper) --------
    voice_agent: Optional[VoiceAgent] = None
    if config.voice.enabled:
        voice_agent = VoiceAgent(
            config=config,
            twin=twin,
            engine=engine,
            stt=FasterWhisperSTT(config.voice.stt),
            tts=PiperTTS(config.voice.tts),
            broadcaster=broadcaster,
            verify_timeout=config.voice.verify_timeout,
            momentary_verify_timeout=config.voice.momentary_verify_timeout,
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await adapter.start()
        try:
            yield
        finally:
            await adapter.stop()

    app = FastAPI(title="SE7ENX KNX Test Dashboard", lifespan=lifespan)
    app.state.twin = twin
    app.state.adapter = adapter
    app.state.engine = engine
    app.state.broadcaster = broadcaster
    app.state.mock = adapter.is_mock
    app.state.voice = voice_agent

    # ---- Routes ---------------------------------------------------------------
    @app.get("/", response_class=HTMLResponse)
    async def index():
        return HTMLResponse(dashboard_html.HTML)

    @app.get("/api/state")
    async def state():
        return JSONResponse(twin.snapshot())

    @app.get("/api/connection")
    async def connection():
        snap = twin.snapshot()
        return JSONResponse(
            {
                "status": snap["connection"],
                "router_ip": snap["router_ip"],
                "detail": snap["connection_detail"],
                "mock": snap["mock"],
            }
        )

    @app.get("/api/config")
    async def app_config():
        return JSONResponse(
            {
                "mock": adapter.is_mock,
                "shutter_updown_configured": bool(config.shutter.up_down),
                "shutter_stop_configured": bool(config.shutter.stop),
                "light_switch": config.light.switch,
                "light_dimming": config.light.dimming,
                "dimming_dpt": config.light.dimming_dpt,
                "dimming_step": config.light.dimming_step,
                "shutter_up_down": config.shutter.up_down,
                "shutter_stop": config.shutter.stop,
                "voice_enabled": bool(voice_agent is not None),
            }
        )

    @app.post("/api/action")
    async def action(payload: dict):
        action = payload.get("action")
        value = payload.get("value")
        try:
            result: ActionResult = await engine.execute(action, value)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Action failed")
            return JSONResponse(
                {"success": False, "error": str(exc), "message": "Action failed"}, status_code=500
            )
        return JSONResponse(result.to_dict())

    # ---- Voice routes -----------------------------------------------------------
    @app.get("/api/voice/status")
    async def voice_status():
        if voice_agent is None:
            return JSONResponse({"enabled": False})
        return JSONResponse(voice_agent.status())

    @app.post("/api/voice/utterance")
    async def voice_utterance(request: Request):
        if voice_agent is None:
            return JSONResponse(
                {"error": "Voice is disabled (knx.voice.enabled=false in knx.yaml)."},
                status_code=503,
            )
        audio = await request.body()
        if not audio:
            return JSONResponse({"error": "Empty audio body."}, status_code=400)
        result = await voice_agent.handle_audio(audio)
        return JSONResponse(result.to_dict())

    @app.post("/api/voice/text")
    async def voice_text(payload: dict):
        if voice_agent is None:
            return JSONResponse(
                {"error": "Voice is disabled (knx.voice.enabled=false in knx.yaml)."},
                status_code=503,
            )
        text = (payload.get("text") or "").strip()
        if not text:
            return JSONResponse({"error": "Empty text."}, status_code=400)
        result = await voice_agent.handle_text(text, lang=payload.get("lang"))
        return JSONResponse(result.to_dict())

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        await broadcaster.connect(ws)
        # Send the current snapshot immediately upon connect.
        await ws.send_json({"kind": "state", "state": twin.snapshot()})
        try:
            while True:
                await ws.receive_text()  # keep the socket alive; ping/pong
        except WebSocketDisconnect:
            await broadcaster.disconnect(ws)
        except Exception:  # noqa: BLE001
            await broadcaster.disconnect(ws)

    return app
