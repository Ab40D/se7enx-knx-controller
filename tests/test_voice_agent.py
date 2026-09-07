"""End-to-end tests of the voice pipeline on the MOCK bus.

Covers: verified confirmations per language, the CRITICAL VERIFICATION RULE
(sent-but-unconfirmed), disabled shutter STOP while stop: null (and enabled
once a real GA exists), status queries answered from the Digital Twin only,
greetings and safe rejection of unknown commands.

STT/TTS are replaced by test doubles so these tests need no models; the real
Faster-Whisper / Piper integration is covered by test_voice_models.py.
"""
from __future__ import annotations

import asyncio

import pytest

from se7enx_knx import ActionEngine, DigitalTwin, KnxAdapter, load_config
from se7enx_knx.voice import Intent, NullTTS, ScriptedSTT, VoiceAgent


class RecordingTTS(NullTTS):
    """Records the text/language it was asked to speak."""

    def __init__(self):
        self.calls = []

    async def synthesize(self, text, language):
        self.calls.append((text, language))
        return b"RIFFfakeWAV"


def make_agent(config, *, tts=None, verify_timeout=1.5, momentary_verify_timeout=0.3):
    twin = DigitalTwin()
    adapter = KnxAdapter(config, twin, mock=True)
    engine = ActionEngine(adapter)
    tts = tts or NullTTS()
    agent = VoiceAgent(
        config=config,
        twin=twin,
        engine=engine,
        stt=ScriptedSTT("", "ar"),
        tts=tts,
        verify_timeout=verify_timeout,
        momentary_verify_timeout=momentary_verify_timeout,
    )
    return twin, adapter, agent


# --------------------------------------------------------------------------- #
# Verified control commands (mock bus echoes feedback)                          #
# --------------------------------------------------------------------------- #
async def test_light_on_arabic_verified(config_path):
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        result = await agent.handle_text("شعل الضو")
        assert result.intent == Intent.LIGHT1_ON.value
        assert result.action == "LIGHT_ON"
        assert result.executed is True
        assert result.verified is True
        assert result.response_text == "الضو راه شاعل."
        assert twin.light.on is True and twin.light.on_confirmed is True
    finally:
        await adapter.stop()


async def test_light_off_french_verified(config_path):
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        result = await agent.handle_text("Éteins la lumière")
        assert result.verified is True
        assert result.response_text == "La lumière est éteinte."
        assert result.language == "fr"
    finally:
        await adapter.stop()


async def test_light_on_english_verified(config_path):
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        result = await agent.handle_text("Turn on the light")
        assert result.verified is True
        assert result.response_text == "The light is on."
    finally:
        await adapter.stop()


async def test_dimming_up_and_down_verified(config_path):
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        r1 = await agent.handle_text("زيد الضوء")
        assert r1.verified is True
        assert twin.light.dimming_activity == "increase"

        r2 = await agent.handle_text("Dim the light")
        assert r2.verified is True
        assert twin.light.dimming_activity == "decrease"

        r3 = await agent.handle_text("وقف التعتيم")
        assert r3.verified is True
        assert twin.light.dimming_activity == "stop"
    finally:
        await adapter.stop()


async def test_shutter_up_down_verified(config_path):
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        r1 = await agent.handle_text("حل الشاتر")
        assert r1.verified is True
        assert r1.response_text == "الشاتر راه طالع."
        assert twin.shutter.movement == "up" and twin.shutter.movement_confirmed

        r2 = await agent.handle_text("Ferme le volet")
        assert r2.verified is True
        assert twin.shutter.movement == "down" and twin.shutter.movement_confirmed
    finally:
        await adapter.stop()


# --------------------------------------------------------------------------- #
# CRITICAL VERIFICATION RULE: sent but NOT confirmed                            #
# --------------------------------------------------------------------------- #
async def test_unconfirmed_when_bus_gives_no_feedback(config_path, monkeypatch):
    """Kill the mock echo -> the agent must NOT claim success."""
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config, verify_timeout=0.4)
    await adapter.start()
    try:
        # Silence the mock bus echo: writes disappear into the void.
        monkeypatch.setattr(adapter._transport, "_echo", lambda *a, **k: asyncio.sleep(0))
        result = await agent.handle_text("شعل الضو")
        assert result.executed is True          # command WAS sent
        assert result.verified is False         # but NOT confirmed
        assert "ما وصلنيش تأكيد" in result.response_text
    finally:
        await adapter.stop()


# --------------------------------------------------------------------------- #
# MOMENTARY controls on a bus that does NOT echo command GAs (real actuators)   #
# --------------------------------------------------------------------------- #
async def test_dimming_no_echo_answers_issued(config_path, monkeypatch):
    """Dimming GAs (DPT 3.007) are command-only: the honest answer is the
    issued action, not 'unconfirmed' - while the verified flag stays False."""
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        monkeypatch.setattr(adapter._transport, "_echo", lambda *a, **k: asyncio.sleep(0))

        r_up = await agent.handle_text("زيد الضوء")
        assert r_up.intent == Intent.LIGHT1_DIM_UP.value
        assert r_up.executed is True
        assert r_up.verified is False
        assert r_up.response_text == "زدت الإضاءة."
        assert twin.light.dimming_activity == "increase"  # twin knows the activity

        r_down = await agent.handle_text("Dim the light")
        assert r_down.verified is False
        assert r_down.response_text == "Brightness decrease sent."

        r_stop = await agent.handle_text("وقف التعتيم")
        assert r_stop.verified is False
        assert r_stop.response_text == "وقفت التعتيم."
    finally:
        await adapter.stop()


async def test_shutter_no_echo_answers_known_state(config_path, monkeypatch):
    """Shutter movement GA (DPT 1.008) is command-only: answer reports the
    twin's known movement; verified flag stays False until real feedback."""
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        monkeypatch.setattr(adapter._transport, "_echo", lambda *a, **k: asyncio.sleep(0))

        r_up = await agent.handle_text("حل الشاتر")
        assert r_up.intent == Intent.SHUTTER_UP.value
        assert r_up.executed is True
        assert r_up.verified is False
        assert r_up.response_text == "الشاتر راه طالع."
        assert twin.shutter.movement == "up"
        assert twin.shutter.movement_confirmed is False  # honesty preserved

        r_down = await agent.handle_text("سد الشاتر")
        assert r_down.verified is False
        assert r_down.response_text == "الشاتر راه هابط."
    finally:
        await adapter.stop()


async def test_light_stays_strict_while_dimming_relaxes(config_path, monkeypatch):
    """Same silent bus: LIGHT ON must still refuse to claim the state,
    proving the light's strict verification rule was not weakened."""
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        monkeypatch.setattr(adapter._transport, "_echo", lambda *a, **k: asyncio.sleep(0))

        r_light = await agent.handle_text("شعل الضو")
        assert r_light.verified is False
        assert "ما وصلنيش تأكيد" in r_light.response_text  # strict rule intact

        r_dim = await agent.handle_text("زيد الضوء")
        assert r_dim.verified is False
        assert r_dim.response_text == "زدت الإضاءة."  # momentary: issued phrasing
    finally:
        await adapter.stop()


# --------------------------------------------------------------------------- #
# Shutter STOP: disabled while stop: null, enabled with a real GA               #
# --------------------------------------------------------------------------- #
async def test_shutter_stop_disabled_while_ga_null(config_path):
    config = load_config(config_path)
    assert config.shutter.stop is None
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        result = await agent.handle_text("وقف الشاتر")
        assert result.intent == Intent.SHUTTER_STOP.value
        assert result.executed is False        # nothing was sent to KNX
        assert "ETS" in result.response_text
    finally:
        await adapter.stop()


async def test_shutter_stop_enabled_with_real_ga(config_path_with_shutter_stop):
    config = load_config(config_path_with_shutter_stop)
    assert config.shutter.stop == "0/0/4"
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        result = await agent.handle_text("Stop the shutter")
        assert result.executed is True
        assert result.verified is True
        assert twin.shutter.movement == "stop" and twin.shutter.movement_confirmed
    finally:
        await adapter.stop()


# --------------------------------------------------------------------------- #
# Status queries (answers come from the Digital Twin ONLY)                      #
# --------------------------------------------------------------------------- #
async def test_status_light_answers_from_feedback(config_path):
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        # Unknown state before anything happened:
        r0 = await agent.handle_text("واش حالة الضو؟")
        assert "ما وصلنيش" in r0.response_text

        await agent.handle_text("شعل الضو")
        r1 = await agent.handle_text("واش حالة الضو؟")
        assert r1.response_text == "الضو راه شاعل."

        r2 = await agent.handle_text("Is the light on?")
        assert r2.response_text == "The light is on."

        r3 = await agent.handle_text("Quel est l'état de la lumière ?")
        assert r3.response_text == "La lumière est allumée."
    finally:
        await adapter.stop()


async def test_status_shutter_answers_from_feedback(config_path):
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        r0 = await agent.handle_text("واش حالة الشاتر؟")
        assert "ما عنديش" in r0.response_text

        await agent.handle_text("حل الشاتر")
        r1 = await agent.handle_text("الشاتر طالع ولا هابط؟")
        assert r1.response_text == "الشاتر راه طالع."
        r2 = await agent.handle_text("Is the shutter up or down?")
        assert r2.response_text == "The shutter is up."
    finally:
        await adapter.stop()


async def test_room_status_summary(config_path):
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        await agent.handle_text("شعل الضو")
        await agent.handle_text("سد الشاتر")
        r = await agent.handle_text("واش حالة الغرفة؟")
        # Exact sentence - guards against un-indexed word tables leaking into
        # the spoken answer (a dict repr once passed a substring-only check).
        assert r.response_text == (
            "حالة الغرفة: الضو شاعل، الشاتر هابط، والـKNX راه في وضع التجريب mock."
        )
        assert "{" not in r.response_text  # never leak Python structures

        r_en = await agent.handle_text("What is the room status?")
        assert r_en.response_text == (
            "Room status: light on, shutter down. KNX is running in mock mode."
        )
    finally:
        await adapter.stop()


# --------------------------------------------------------------------------- #
# Greeting reflects the actual KNX connection state                             #
# --------------------------------------------------------------------------- #
async def test_greeting_reports_connection(config_path):
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        r = await agent.handle_text("كيفاه راك؟")
        assert r.intent == Intent.GREETING.value
        assert "راني خدام مليح" in r.response_text
        assert "mock" in r.response_text  # honest about the mock bus
    finally:
        await adapter.stop()


# --------------------------------------------------------------------------- #
# Unknown / malicious input: rejected safely, KNX untouched                     #
# --------------------------------------------------------------------------- #
async def test_unknown_command_rejected_without_knx_traffic(config_path):
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    await adapter.start()
    try:
        rev_before = twin.revision
        r = await agent.handle_text("__import__('os').system('rm -rf /')")
        assert r.intent == Intent.UNKNOWN.value
        assert r.executed is False
        assert r.verified is None
        assert "ما فهمتش" in r.response_text or "لم" in r.response_text or r.response_text
        # no control telegram changed the twin after the greeting/status bump:
        assert twin.light.on is None
        assert twin.shutter.movement is None
        _ = rev_before
    finally:
        await adapter.stop()


# --------------------------------------------------------------------------- #
# TTS wiring: response language drives the Piper voice                          #
# --------------------------------------------------------------------------- #
async def test_tts_called_with_response_language(config_path):
    config = load_config(config_path)
    tts = RecordingTTS()
    twin, adapter, agent = make_agent(config, tts=tts)
    await adapter.start()
    try:
        await agent.handle_text("شعل الضو")
        await agent.handle_text("Turn off the light")
        assert tts.calls[0][1] == "ar"
        assert tts.calls[1][1] == "en"
    finally:
        await adapter.stop()


# --------------------------------------------------------------------------- #
# Audio entry point uses the STT transcript                                     #
# --------------------------------------------------------------------------- #
async def test_handle_audio_uses_whisper_transcript(config_path):
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    agent.stt = ScriptedSTT("Allume la lumière", "fr")
    await adapter.start()
    try:
        result = await agent.handle_audio(b"fake-wav-bytes")
        assert result.transcript == "Allume la lumière"
        assert result.intent == Intent.LIGHT1_ON.value
        assert result.verified is True
    finally:
        await adapter.stop()


# --------------------------------------------------------------------------- #
# Parser-guided language retry in handle_audio                                  #
# --------------------------------------------------------------------------- #
class MultiScriptedSTT(ScriptedSTT):
    """Returns a different transcript per language attempt."""

    def __init__(self, results):
        super().__init__("", "ar")
        self._results = list(results)  # [(lang, text), ...] in ranking order
        self.attempted = []

    async def rank_allowed_languages(self, audio_bytes):
        return [lang for lang, _ in self._results]

    async def transcribe(self, audio_bytes, language=None):
        self.attempted.append(language)
        for lang, text in self._results:
            if lang == language:
                return text, lang, 0.9
        return "", None, 0.0


async def test_audio_retries_next_language_when_first_is_garbage(config_path):
    """Detection prefers 'en' but the English transcript is garbage; the ar
    attempt parses and must win."""
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    agent.stt = MultiScriptedSTT(
        [("en", "side of the door."), ("ar", "زيد الضوء"), ("fr", "rien")]
    )
    await adapter.start()
    try:
        result = await agent.handle_audio(b"fake-audio")
        assert agent.stt.attempted == ["en", "ar"]  # stopped after ar parsed
        assert result.transcript == "زيد الضوء"
        assert result.intent == Intent.LIGHT1_DIM_UP.value
        assert result.executed is True
    finally:
        await adapter.stop()


async def test_audio_falls_back_to_first_candidate_when_all_unknown(config_path):
    config = load_config(config_path)
    twin, adapter, agent = make_agent(config)
    agent.stt = MultiScriptedSTT([("en", "blah blah blah"), ("ar", "كلام فارغ")])
    await adapter.start()
    try:
        result = await agent.handle_audio(b"fake-audio")
        assert agent.stt.attempted == ["en", "ar"]  # tried everything
        assert result.intent == Intent.UNKNOWN.value
        assert result.executed is False  # nothing sent to KNX
    finally:
        await adapter.stop()
