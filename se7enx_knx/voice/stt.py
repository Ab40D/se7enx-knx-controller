"""Speech-to-text for the SE7ENX voice interface (Faster-Whisper + VAD).

Keeps the project's existing VAD + Whisper architecture: audio in, transcript
out. The model is loaded lazily on first use (inside a worker thread) so the
dashboard starts instantly even before the model is downloaded.

Supported languages: Arabic/Darija (ar), French (fr), English (en) - Whisper
auto-detects. If the detected language is outside ``config.voice.stt.languages``
the transcript is still returned, but the interface answers in the closest
supported language.

This module never touches KNX. It only produces text for the intent parser.
"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import logging
from typing import Optional, Tuple

from ..config import VoiceSttConfig

logger = logging.getLogger("voice.stt")


class SpeechToText:
    """Interface: audio bytes -> (transcript, language, confidence).

    ``language`` forces the transcription language (used by the agent's
    parser-guided retry); ``None`` lets the implementation decide within its
    configured language whitelist.
    """

    async def transcribe(
        self, audio_bytes: bytes, language: Optional[str] = None
    ) -> Tuple[str, Optional[str], float]:
        raise NotImplementedError

    async def rank_allowed_languages(self, audio_bytes: bytes) -> list:
        """Allowed language codes ordered by detection probability (best first).

        Implementations that cannot rank return [] and the caller falls back
        to a single auto/whitelisted transcription.
        """
        return []

    @property
    def available(self) -> bool:
        return False

    @property
    def model_loaded(self) -> bool:
        return False


class FasterWhisperSTT(SpeechToText):
    """Faster-Whisper STT with the built-in Silero VAD filter."""

    def __init__(self, config: VoiceSttConfig) -> None:
        self.config = config
        self._model = None
        self._load_failed: Optional[str] = None

    @property
    def available(self) -> bool:
        return (
            importlib.util.find_spec("faster_whisper") is not None
            and self._load_failed is None
        )

    @property
    def model_loaded(self) -> bool:
        return self._model is not None

    def _load(self) -> None:
        if self._model is not None or self._load_failed:
            return
        try:
            from faster_whisper import WhisperModel

            logger.info(
                "Loading Faster-Whisper model '%s' (device=%s, compute=%s)...",
                self.config.model,
                self.config.device,
                self.config.compute_type,
            )
            self._model = WhisperModel(
                self.config.model,
                device=self.config.device,
                compute_type=self.config.compute_type,
            )
            logger.info("Faster-Whisper model ready.")
        except Exception as exc:  # noqa: BLE001
            self._load_failed = str(exc)
            logger.error("Faster-Whisper unavailable: %s", exc)

    async def transcribe(
        self, audio_bytes: bytes, language: Optional[str] = None
    ) -> Tuple[str, Optional[str], float]:
        if not self.available:
            raise RuntimeError(
                self._load_failed
                or "faster-whisper is not installed (pip install faster-whisper)."
            )
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._transcribe_sync, audio_bytes, language)

    async def rank_allowed_languages(self, audio_bytes: bytes) -> list:
        if not self.available:
            return []
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._rank_allowed_languages_sync, audio_bytes)

    def _rank_allowed_languages_sync(self, audio_bytes: bytes) -> list:
        """Allowed language codes ordered by detection probability (best first)."""
        self._load()
        if self._model is None:
            return []
        allowed = {str(l).strip().lower()[:2] for l in self.config.languages if l}
        if not allowed:
            return []
        try:
            from faster_whisper.audio import decode_audio

            audio = decode_audio(io.BytesIO(audio_bytes), sampling_rate=16000)
            _lang, _prob, all_probs = self._model.detect_language(audio)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Language ranking failed: %s", exc)
            return []
        ranked = sorted(
            ((str(l).strip().lower()[:2], float(p)) for l, p in (all_probs or []) if str(l).strip().lower()[:2] in allowed),
            key=lambda lp: -lp[1],
        )
        return [lang for lang, _p in ranked]

    def _transcribe_sync(
        self, audio_bytes: bytes, language: Optional[str] = None
    ) -> Tuple[str, Optional[str], float]:
        self._load()
        if self._model is None:
            raise RuntimeError(f"Faster-Whisper failed to load: {self._load_failed}")

        from faster_whisper.audio import decode_audio

        # decode_audio (PyAV) accepts WAV/webm/ogg at any sample rate and
        # resamples to 16 kHz internally, so the browser can send its native rate.
        audio = decode_audio(io.BytesIO(audio_bytes), sampling_rate=16000)

        # CRITICAL: constrain language detection to the configured languages
        # (knx.yaml voice.stt.languages). Whisper's full auto-detect (~99
        # languages) routinely mistakes short Darija/French commands for
        # unrelated languages ("زيد الضوء" -> Japanese), and the resulting
        # garbage can never match the intent whitelist. An explicitly forced
        # language (parser-guided retry) always wins.
        forced = language or self._detect_allowed_language(audio)
        segments, info = self._model.transcribe(
            audio,
            language=forced,
            vad_filter=self.config.vad_filter,
            beam_size=1,
        )
        text = " ".join(segment.text for segment in segments).strip()
        logger.info(
            "[VOICE] STT lang=%s (forced=%s) prob=%.2f text=%r",
            info.language,
            forced,
            info.language_probability,
            text,
        )
        return text, info.language, float(info.language_probability)

    def _detect_allowed_language(self, audio) -> Optional[str]:
        """Pick the most probable language among ``config.languages``.

        Returns ``None`` (plain auto-detect) when detection is unavailable or
        none of the allowed languages is plausible - never raises.
        """
        allowed = {str(l).strip().lower()[:2] for l in self.config.languages if l}
        if not allowed:
            return None
        try:
            _lang, _prob, all_probs = self._model.detect_language(audio)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Language detection failed (%s) - using auto-detect.", exc)
            return None
        best_lang: Optional[str] = None
        best_prob = -1.0
        for lang, prob in all_probs or []:
            code = str(lang).strip().lower()[:2]
            if code in allowed and prob > best_prob:
                best_lang, best_prob = code, float(prob)
        if best_lang is not None:
            logger.info("STT language constrained to '%s' (p=%.2f).", best_lang, best_prob)
        return best_lang


class ScriptedSTT(SpeechToText):
    """Test double: returns a fixed transcript (used by the automated tests)."""

    def __init__(self, transcript: str, language: str = "ar") -> None:
        self.transcript = transcript
        self.language = language
        self.calls = 0

    @property
    def available(self) -> bool:
        return True

    @property
    def model_loaded(self) -> bool:
        return True

    async def transcribe(
        self, audio_bytes: bytes, language: Optional[str] = None
    ) -> Tuple[str, Optional[str], float]:
        self.calls += 1
        return self.transcript, language or self.language, 1.0

    async def rank_allowed_languages(self, audio_bytes: bytes) -> list:
        return [self.language]
