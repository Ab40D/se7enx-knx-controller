"""Unit tests for the STT language constraint (knx.yaml voice.stt.languages).

Whisper's full auto-detect (~99 languages) mistakes short Darija commands for
unrelated languages; the fix forces detection to stay inside the configured
whitelist. These tests use a fake model - no downloads needed.
"""
from __future__ import annotations

from se7enx_knx.config import VoiceSttConfig
from se7enx_knx.voice import FasterWhisperSTT


class FakeModel:
    """Mimics WhisperModel.detect_language returning all-language probs."""

    def __init__(self, probs):
        self._probs = probs

    def detect_language(self, audio):
        best = max(self._probs, key=lambda lp: lp[1])
        return best[0], best[1], self._probs


def _stt(languages=("ar", "fr", "en")):
    stt = FasterWhisperSTT(VoiceSttConfig(languages=list(languages)))
    return stt


def test_prefers_configured_language_over_global_winner():
    # Auto-detect would pick Japanese; the constraint must pick Arabic.
    stt = _stt()
    stt._model = FakeModel([("ja", 0.51), ("ar", 0.30), ("en", 0.10), ("fr", 0.05)])
    assert stt._detect_allowed_language(None) == "ar"


def test_picks_best_among_allowed():
    stt = _stt()
    stt._model = FakeModel([("fr", 0.62), ("ar", 0.20), ("en", 0.10)])
    assert stt._detect_allowed_language(None) == "fr"


def test_returns_none_when_no_allowed_language_plausible():
    stt = _stt()
    stt._model = FakeModel([("ja", 0.9), ("de", 0.05)])
    # none of ja/de is allowed -> None (plain auto-detect fallback)
    assert stt._detect_allowed_language(None) is None


def test_detect_failure_falls_back_to_auto():
    class Broken:
        def detect_language(self, audio):
            raise RuntimeError("no features")

    stt = _stt()
    stt._model = Broken()
    assert stt._detect_allowed_language(None) is None
