"""SE7ENX multilingual voice interface (Darija / Arabic / French / English).

Pipeline:  Microphone -> VAD -> Faster-Whisper -> intent parser
           -> existing ActionEngine -> KNX -> feedback verification -> Piper TTS

The voice layer NEVER implements KNX logic: it emits whitelisted intent names
that map onto the existing Action Engine actions. Group addresses and DPTs
remain exclusively in ``config/knx.yaml`` / :class:`KnxAdapter`.
"""
from .intents import (
    CONTROL_INTENTS,
    INTENT_TO_ACTION,
    SUPPORTED_LANGUAGES,
    Intent,
    ParseResult,
    normalize,
    parse_intent,
)
from . import responses
from .stt import SpeechToText, FasterWhisperSTT, ScriptedSTT
from .tts import TextToSpeech, PiperTTS, NullTTS
from .agent import VoiceAgent, VoiceResult

__all__ = [
    "CONTROL_INTENTS",
    "INTENT_TO_ACTION",
    "SUPPORTED_LANGUAGES",
    "Intent",
    "ParseResult",
    "normalize",
    "parse_intent",
    "responses",
    "SpeechToText",
    "FasterWhisperSTT",
    "ScriptedSTT",
    "TextToSpeech",
    "PiperTTS",
    "NullTTS",
    "VoiceAgent",
    "VoiceResult",
]
