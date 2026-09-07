"""Integration tests for the REAL Whisper + Piper models.

These run only when the models are actually available:
 * Piper voices under models/piper/
 * the Faster-Whisper model (downloaded to the HF cache)

They are skipped otherwise so the suite also passes on a bare checkout.
"""
from __future__ import annotations

import asyncio
import io
import shutil
import wave
from pathlib import Path

import pytest

from se7enx_knx.config import VoiceSttConfig, VoiceTtsConfig
from se7enx_knx.voice import FasterWhisperSTT, PiperTTS

ROOT = Path(__file__).resolve().parents[1]
PIPER_DIR = ROOT / "models" / "piper"


def _piper_voice_available(name: str) -> bool:
    return (PIPER_DIR / f"{name}.onnx").exists()


def _whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return False
    cache = Path.home() / ".cache" / "huggingface"
    return cache.exists() and any(cache.glob("hub/models--Systran--faster-whisper-*"))


# --------------------------------------------------------------------------- #
# Piper TTS                                                                     #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "lang,voice,text",
    [
        ("en", "en_US-lessac-medium", "The light is on."),
        ("fr", "fr_FR-siwis-medium", "La lumière est allumée."),
        ("ar", "ar_JO-kareem-medium", "الضو راه شاعل."),
    ],
)
async def test_piper_synthesizes_wav(lang, voice, text):
    if not _piper_voice_available(voice):
        pytest.skip(f"Piper voice {voice} not installed")
    tts = PiperTTS(
        VoiceTtsConfig(voices_dir=str(PIPER_DIR), voices={lang: voice, "en": voice})
    )
    audio = await tts.synthesize(text, lang)
    assert audio is not None
    assert audio[:4] == b"RIFF"
    with wave.open(io.BytesIO(audio)) as w:
        assert w.getnchannels() == 1
        assert w.getsampwidth() == 2
        assert w.getnframes() > 1000  # real speech, not silence


# --------------------------------------------------------------------------- #
# Faster-Whisper STT                                                            #
# --------------------------------------------------------------------------- #
async def test_whisper_transcribes_english_command():
    if not _whisper_available():
        pytest.skip("Faster-Whisper model not downloaded")
    if not _piper_voice_available("en_US-lessac-medium"):
        pytest.skip("Piper English voice not installed (used to generate the sample)")

    # Generate a spoken "turn on the light" with Piper, then transcribe it with
    # Whisper: a true STT-side end-to-end check of the voice pipeline.
    tts = PiperTTS(
        VoiceTtsConfig(
            voices_dir=str(PIPER_DIR),
            voices={"en": "en_US-lessac-medium"},
        )
    )
    audio = await tts.synthesize("Turn on the light.", "en")
    assert audio is not None

    stt = FasterWhisperSTT(VoiceSttConfig(model="base", device="cpu", compute_type="int8"))
    text, language, prob = await stt.transcribe(audio)
    assert language == "en"
    assert "light" in text.lower()

    from se7enx_knx.voice.intents import Intent, parse_intent

    assert parse_intent(text).intent == Intent.LIGHT1_ON
