"""Text-to-speech for the SE7ENX voice interface (Piper).

Uses the project's existing piper-tts setup with the voices stored under
``models/piper/``:

* Arabic/Darija  -> ar_JO-kareem-medium
* French         -> fr_FR-siwis-medium
* English        -> en_US-lessac-medium

Voices are loaded lazily per language and reused. Synthesis runs in a worker
thread so the event loop (dashboard + KNX feedback) is never blocked.

This module never touches KNX. It only turns the response text into audio.
"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import logging
import wave
from pathlib import Path
from typing import Dict, Optional

from ..config import VoiceTtsConfig

logger = logging.getLogger("voice.tts")


class TextToSpeech:
    """Interface: (text, language) -> WAV bytes (or None when unavailable)."""

    async def synthesize(self, text: str, language: Optional[str]) -> Optional[bytes]:
        raise NotImplementedError

    @property
    def available(self) -> bool:
        return False


class PiperTTS(TextToSpeech):
    """Piper TTS with per-language voice selection."""

    def __init__(self, config: VoiceTtsConfig) -> None:
        self.config = config
        self._voices: Dict[str, object] = {}
        self._missing: set = set()
        self.voices_dir = self._resolve_voices_dir(config.voices_dir)

    # -- discovery -----------------------------------------------------------
    @staticmethod
    def _resolve_voices_dir(voices_dir: str) -> Path:
        """Resolve the voices dir relative to the project root (fallback cwd)."""
        p = Path(voices_dir).expanduser()
        if p.is_absolute():
            return p
        # se7enx_knx/voice/tts.py -> project root is parents[2]
        root = Path(__file__).resolve().parents[2]
        candidate = root / p
        if candidate.exists():
            return candidate
        return Path.cwd() / p

    def voice_path(self, language: Optional[str]) -> Optional[Path]:
        """Locate the .onnx model for a language (falls back to English)."""
        lang = (language or "en").split("-")[0].lower()
        name = self.config.voices.get(lang) or self.config.voices.get("en")
        if not name:
            return None
        path = self.voices_dir / f"{name}.onnx"
        return path if path.exists() else None

    @property
    def available(self) -> bool:
        return (
            importlib.util.find_spec("piper") is not None
            and self.voice_path("en") is not None
        )

    # -- synthesis -------------------------------------------------------------
    def _get_voice(self, language: Optional[str]):
        lang = (language or "en").split("-")[0].lower()
        if lang not in self.config.voices:
            lang = "en" if "en" in self.config.voices else next(iter(self.config.voices))
        if lang in self._voices:
            return self._voices[lang]
        if lang in self._missing:
            return None
        path = self.voice_path(lang)
        if path is None:
            logger.warning("Piper voice for '%s' not found in %s", lang, self.voices_dir)
            self._missing.add(lang)
            return None
        try:
            from piper import PiperVoice

            logger.info("Loading Piper voice %s ...", path.name)
            voice = PiperVoice.load(str(path))
            self._voices[lang] = voice
            return voice
        except Exception as exc:  # noqa: BLE001
            logger.error("Piper voice %s failed to load: %s", path.name, exc)
            self._missing.add(lang)
            return None

    async def synthesize(self, text: str, language: Optional[str]) -> Optional[bytes]:
        if not text:
            return None
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(None, self._synthesize_sync, text, language)
        except Exception as exc:  # noqa: BLE001
            logger.error("Piper synthesis failed: %s", exc)
            return None

    def _synthesize_sync(self, text: str, language: Optional[str]) -> Optional[bytes]:
        voice = self._get_voice(language)
        if voice is None:
            return None
        buf = io.BytesIO()
        try:
            # piper-tts >= 1.2 API
            voice.synthesize_wav(text, buf)
            data = buf.getvalue()
            if data:
                return data
        except (AttributeError, TypeError):
            pass
        # Fallback: chunk API -> assemble WAV manually.
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wrote_first = False
            for chunk in voice.synthesize(text):
                sample_rate = getattr(chunk, "sample_rate", 22050)
                audio = getattr(chunk, "audio_int16_bytes", None)
                if audio is None:  # older piper builds
                    audio = getattr(chunk, "audio_int16_array", b"")
                    audio = bytes(audio)
                if not wrote_first:
                    wav_file.setframerate(int(sample_rate))
                    wrote_first = True
                wav_file.writeframes(audio)
        return buf.getvalue()


class NullTTS(TextToSpeech):
    """No-op TTS: answers stay text-only (used in tests / headless mode)."""

    async def synthesize(self, text: str, language: Optional[str]) -> Optional[bytes]:
        return None

    @property
    def available(self) -> bool:
        return False
