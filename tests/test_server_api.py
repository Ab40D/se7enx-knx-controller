"""HTTP API tests: the existing dashboard endpoints + the new voice endpoints.

Runs the real FastAPI app (create_app) against the MOCK bus with httpx.
"""
from __future__ import annotations

import base64
import json

import pytest
from httpx import ASGITransport, AsyncClient

from se7enx_knx.server import create_app


@pytest.fixture()
async def client(config_path):
    app = create_app(config_path, mock=True)
    await app.state.adapter.start()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac, app
    await app.state.adapter.stop()


# --------------------------------------------------------------------------- #
# Existing endpoints (must keep working)                                        #
# --------------------------------------------------------------------------- #
async def test_index_serves_dashboard(client):
    ac, _ = client
    r = await ac.get("/")
    assert r.status_code == 200
    body = r.text
    assert "SE7ENX" in body
    assert "DIMMING (RELATIVE)".upper() in body.upper()
    # voice card present (additive)
    assert "micBtn" in body
    assert "/api/voice/utterance" in body


async def test_api_state_snapshot(client):
    ac, _ = client
    r = await ac.get("/api/state")
    assert r.status_code == 200
    snap = r.json()
    assert snap["connection"] == "mock"
    assert snap["light"]["on"] is None


async def test_api_connection(client):
    ac, _ = client
    r = await ac.get("/api/connection")
    assert r.status_code == 200
    assert r.json()["status"] == "mock"


async def test_api_config_reports_shutter_stop_null(client):
    ac, _ = client
    r = await ac.get("/api/config")
    j = r.json()
    assert j["shutter_stop_configured"] is False
    assert j["shutter_stop"] is None
    assert j["light_switch"] == "0/0/1"
    assert j["light_dimming"] == "0/0/3"
    assert j["voice_enabled"] is True


async def test_api_action_light_on_updates_twin(client):
    ac, app = client
    r = await ac.post("/api/action", json={"action": "LIGHT_ON"})
    assert r.status_code == 200
    assert r.json()["success"] is True
    import asyncio

    await asyncio.sleep(0.4)
    snap = (await ac.get("/api/state")).json()
    assert snap["light"]["on"] is True
    assert snap["light"]["on_confirmed"] is True


async def test_api_action_shutter_stop_fails_while_null(client):
    ac, _ = client
    r = await ac.post("/api/action", json={"action": "SHUTTER_STOP"})
    j = r.json()
    assert j["success"] is False
    assert "not configured" in (j["error"] or "")


# --------------------------------------------------------------------------- #
# Voice endpoints                                                               #
# --------------------------------------------------------------------------- #
async def test_voice_status(client):
    ac, _ = client
    r = await ac.get("/api/voice/status")
    j = r.json()
    assert j["enabled"] is True
    assert j["stt"]["engine"] == "faster-whisper"
    assert j["tts"]["engine"] == "piper"
    assert j["shutter_stop_configured"] is False


async def test_voice_text_full_pipeline(client):
    ac, app = client
    # use the app's real agent but with a silent TTS (no models needed here)
    from se7enx_knx.voice import NullTTS

    app.state.voice.tts = NullTTS()

    r = await ac.post("/api/voice/text", json={"text": "شعل الضو"})
    j = r.json()
    assert j["intent"] == "LIGHT1_ON"
    assert j["action"] == "LIGHT_ON"
    assert j["executed"] is True
    assert j["verified"] is True
    assert j["response_text"] == "الضو راه شاعل."

    import asyncio

    await asyncio.sleep(0.1)
    snap = (await ac.get("/api/state")).json()
    assert snap["light"]["on"] is True and snap["light"]["on_confirmed"] is True


async def test_voice_text_rejects_unknown(client):
    ac, app = client
    from se7enx_knx.voice import NullTTS

    app.state.voice.tts = NullTTS()
    r = await ac.post("/api/voice/text", json={"text": "rm -rf /"})
    j = r.json()
    assert j["intent"] == "UNKNOWN"
    assert j["executed"] is False
    assert j["verified"] is None


async def test_voice_text_requires_text(client):
    ac, _ = client
    r = await ac.post("/api/voice/text", json={"text": "  "})
    assert r.status_code == 400


async def test_voice_utterance_requires_body(client):
    ac, _ = client
    r = await ac.post("/api/voice/utterance", content=b"")
    assert r.status_code == 400


async def test_voice_utterance_with_scripted_stt(client):
    ac, app = client
    from se7enx_knx.voice import NullTTS, ScriptedSTT

    app.state.voice.tts = NullTTS()
    app.state.voice.stt = ScriptedSTT("Close the shutter", "en")

    r = await ac.post("/api/voice/utterance", content=b"any-audio-bytes")
    j = r.json()
    assert j["transcript"] == "Close the shutter"
    assert j["intent"] == "SHUTTER_DOWN"
    assert j["verified"] is True


async def test_websocket_receives_state_and_voice_events(client):
    ac, app = client
    from se7enx_knx.voice import NullTTS

    app.state.voice.tts = NullTTS()

    # Drive the pipeline and check the broadcaster got voice events.
    events = []
    app.state.broadcaster.publish_event = lambda kind, payload: events.append((kind, payload))

    await app.state.voice.handle_text("Turn on the light")

    kinds = [k for k, _ in events]
    assert "voice" in kinds
    stages = [p.get("stage") for k, p in events if k == "voice"]
    assert "thinking" in stages
    assert "idle" in stages
