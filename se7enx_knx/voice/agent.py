"""Voice agent: the pipeline that connects voice to the EXISTING KNX layer.

    Microphone -> VAD -> Faster-Whisper -> intent parser -> ActionEngine
    -> KNX device -> KNX feedback (Digital Twin) -> Piper TTS -> answer

The agent NEVER talks to KNX directly. Control commands go through the
existing :class:`ActionEngine.execute(...)` - the same entry point the
dashboard uses - so there is never a second KNX implementation.

CRITICAL VERIFICATION RULE
--------------------------
A control command is only announced as done ("الضو راه شاعل.") when the
Digital Twin shows the expected value *confirmed by a real bus telegram*
(``on_confirmed`` / ``dimming_activity_confirmed`` / ``movement_confirmed``)
that arrived AFTER the command was sent. If the timeout elapses without
confirmation the agent answers honestly: "بعثت الأمر بصح ما وصلنيش تأكيد من
KNX." The Digital Twin (fed by the KnxAdapter feedback path) is the source
of truth - never the fact that a send did not raise.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

from ..action_engine import Action, ActionEngine
from ..config import KnxConfig
from ..state import DigitalTwin
from . import responses
from .intents import Intent, ParseResult, parse_intent
from .stt import SpeechToText
from .tts import TextToSpeech

logger = logging.getLogger("voice.agent")

# LIGHT_ON/OFF change a PERSISTENT device state that the bus confirms on the
# status/switch GA - the strict verification rule applies to them.
PERSISTENT_STATE_ACTIONS = frozenset({Action.LIGHT_ON, Action.LIGHT_OFF})

# Relative dimming (DPT 3.007) and shutter movement (DPT 1.008/1.010) are
# MOMENTARY control telegrams: the send IS the action and actuators normally do
# NOT echo these command-only GAs. For them a successful send + the twin's
# recorded activity/movement is the known state; we still listen briefly for
# optional feedback and report the verified flag honestly either way.
MOMENTARY_ACTIONS = frozenset(
    {
        Action.DIMMING_INCREASE,
        Action.DIMMING_DECREASE,
        Action.DIMMING_STOP,
        Action.SHUTTER_UP,
        Action.SHUTTER_DOWN,
        Action.SHUTTER_STOP,
    }
)


@dataclass
class VoiceResult:
    """Full outcome of one voice interaction (returned as JSON to the UI)."""

    transcript: str = ""
    language: str = "en"
    intent: str = Intent.UNKNOWN.value
    action: Optional[str] = None
    executed: bool = False
    verified: Optional[bool] = None  # None for non-control intents
    response_text: str = ""
    audio_b64: Optional[str] = None
    error: Optional[str] = None
    duration_ms: int = 0
    state_after: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "transcript": self.transcript,
            "language": self.language,
            "intent": self.intent,
            "action": self.action,
            "executed": self.executed,
            "verified": self.verified,
            "response_text": self.response_text,
            "audio_b64": self.audio_b64,
            "error": self.error,
            "duration_ms": self.duration_ms,
            "state_after": self.state_after,
        }


class VoiceAgent:
    """Orchestrates STT -> intent -> action -> KNX verification -> TTS."""

    def __init__(
        self,
        *,
        config: KnxConfig,
        twin: DigitalTwin,
        engine: ActionEngine,
        stt: Optional[SpeechToText] = None,
        tts: Optional[TextToSpeech] = None,
        broadcaster: Optional[Any] = None,
        verify_timeout: float = 3.0,
        momentary_verify_timeout: float = 1.2,
    ) -> None:
        self.config = config
        self.twin = twin
        self.engine = engine
        self.stt = stt
        self.tts = tts
        self.broadcaster = broadcaster
        self.verify_timeout = verify_timeout
        self.momentary_verify_timeout = momentary_verify_timeout
        self.last_result: Optional[VoiceResult] = None
        self.busy = False

    # ------------------------------------------------------------------ #
    # Status for the dashboard                                            #
    # ------------------------------------------------------------------ #
    def status(self) -> Dict[str, Any]:
        return {
            "enabled": True,
            "busy": self.busy,
            "stt": {
                "engine": "faster-whisper",
                "model": self.config.voice.stt.model,
                "available": bool(self.stt and self.stt.available),
                "model_loaded": bool(self.stt and self.stt.model_loaded),
            },
            "tts": {
                "engine": "piper",
                "available": bool(self.tts and self.tts.available),
                "voices_dir": str(getattr(self.tts, "voices_dir", "")),
                "voices": self.config.voice.tts.voices,
            },
            "verify_timeout": self.verify_timeout,
            "shutter_stop_configured": bool(self.config.shutter.stop),
            "last": self.last_result.to_dict() if self.last_result else None,
        }

    def _publish(self, stage: str, **payload: Any) -> None:
        logger.info("[VOICE] %s %s", stage, payload or "")
        if self.broadcaster is not None:
            try:
                self.broadcaster.publish_event("voice", {"stage": stage, **payload})
            except Exception:  # noqa: BLE001
                logger.exception("voice event publish failed")

    # ------------------------------------------------------------------ #
    # Entry points                                                        #
    # ------------------------------------------------------------------ #
    async def handle_audio(self, audio_bytes: bytes) -> VoiceResult:
        """Full pipeline: audio -> STT -> intent -> action -> verify -> TTS."""
        started = time.monotonic()
        if self.stt is None or not self.stt.available:
            return await self._finish(
                VoiceResult(
                    response_text=responses.stt_failed_text(None),
                    error="STT unavailable",
                ),
                started,
                lang=None,
            )
        self._publish("transcribing")
        try:
            # Parser-guided language retry: short commands are easily
            # misdetected (a Darija command heard as English produces garbage
            # that can never match the whitelist). Try the allowed languages
            # in detection order and keep the FIRST transcript that parses to
            # a known intent; otherwise fall back to the top candidate.
            try:
                ranking = await self.stt.rank_allowed_languages(audio_bytes)
            except Exception:  # noqa: BLE001
                ranking = []
            attempts = ranking[:3] if ranking else [None]
            transcript, whisper_lang = "", None
            for lang in attempts:
                text, wlang, _prob = await self.stt.transcribe(audio_bytes, language=lang)
                if not text.strip():
                    continue
                if not transcript:
                    transcript, whisper_lang = text, wlang  # first non-empty = fallback
                if parse_intent(text).intent != Intent.UNKNOWN:
                    transcript, whisper_lang = text, wlang
                    break
        except Exception as exc:  # noqa: BLE001
            logger.exception("STT failed")
            return await self._finish(
                VoiceResult(
                    response_text=responses.stt_failed_text(None),
                    error=f"STT error: {exc}",
                ),
                started,
                lang=None,
            )
        if not transcript.strip():
            return await self._finish(
                VoiceResult(
                    response_text=responses.stt_failed_text(whisper_lang),
                    error="empty transcript",
                ),
                started,
                lang=whisper_lang,
            )
        return await self.handle_text(
            transcript, lang=whisper_lang, started=started, transcript=transcript
        )

    async def handle_text(
        self,
        text: str,
        lang: Optional[str] = None,
        started: Optional[float] = None,
        transcript: Optional[str] = None,
    ) -> VoiceResult:
        """Pipeline from text onward (dashboard text box / tests / CLI)."""
        if started is None:
            started = time.monotonic()
        parsed: ParseResult = parse_intent(text)
        # Language priority: explicit hint -> Whisper detection -> parser match.
        language = responses._lang(lang or parsed.language)
        logger.info(
            "[VOICE] text=%r intent=%s lang=%s score=%d",
            text,
            parsed.intent.value,
            language,
            parsed.score,
        )

        result = VoiceResult(
            transcript=transcript if transcript is not None else text,
            language=language,
            intent=parsed.intent.value,
        )

        if parsed.intent == Intent.UNKNOWN:
            # Safely rejected: nothing is executed, nothing is sent to KNX.
            result.response_text = responses.unknown_text(language)
            return await self._finish(result, started, lang=language)

        self._publish("thinking", intent=parsed.intent.value)

        if parsed.intent in (
            Intent.STATUS_LIGHT,
            Intent.STATUS_SHUTTER,
            Intent.STATUS_ROOM,
            Intent.GREETING,
        ):
            result.response_text = self._answer_query(parsed.intent, language)
            return await self._finish(result, started, lang=language)

        # ---- control command ------------------------------------------------
        action = parsed.action
        result.action = action.value if action else None

        # SHUTTER_STOP stays disabled while knx.shutter.stop is null.
        if parsed.intent == Intent.SHUTTER_STOP and not self.config.shutter.stop:
            result.response_text = responses.shutter_stop_disabled_text(language)
            result.error = "shutter.stop is null in config/knx.yaml"
            return await self._finish(result, started, lang=language)

        sent_at = time.time()
        exec_result = await self.engine.execute(action)
        result.executed = bool(exec_result.success)
        if not exec_result.success:
            result.error = exec_result.error
            result.verified = False
            result.response_text = responses.send_failed_text(language)
            return await self._finish(result, started, lang=language)

        if action in PERSISTENT_STATE_ACTIONS:
            # LIGHT ON/OFF (persistent device state): the strict rule applies -
            # only claim the state when the bus confirmed it after our send.
            verified = await self._verify(action, sent_at, self.verify_timeout)
            result.verified = verified
            result.response_text = (
                responses.verified_text(parsed.intent, language)
                if verified
                else responses.unconfirmed_text(language)
            )
        else:
            # MOMENTARY controls (relative dimming DPT 3.007, shutter movement
            # DPT 1.008/1.010): the telegram IS the action and these command
            # GAs are usually not echoed by the actuator. The send succeeded,
            # so report the issued action / the twin's known movement; keep
            # listening briefly for optional feedback and record the honest
            # verified flag either way.
            verified = await self._verify(action, sent_at, self.momentary_verify_timeout)
            result.verified = verified
            result.response_text = (
                responses.verified_text(parsed.intent, language)
                if verified
                else responses.issued_text(parsed.intent, language)
            )
        return await self._finish(result, started, lang=language)

    # ------------------------------------------------------------------ #
    # Query answers (read-only, from the Digital Twin)                    #
    # ------------------------------------------------------------------ #
    def _answer_query(self, intent: Intent, language: str) -> str:
        snap = self.twin.snapshot()
        if intent == Intent.STATUS_LIGHT:
            return responses.light_status_text(snap, language)
        if intent == Intent.STATUS_SHUTTER:
            return responses.shutter_status_text(snap, language)
        if intent == Intent.STATUS_ROOM:
            return responses.room_status_text(snap, language)
        return responses.greeting_text(snap, language)

    # ------------------------------------------------------------------ #
    # KNX feedback verification                                           #
    # ------------------------------------------------------------------ #
    @staticmethod
    def _expectation(action: Action, sent_at: float) -> Callable[[Dict[str, Any]], bool]:
        """Predicate: has the bus CONFIRMED the expected state since sent_at?"""
        eps = 0.05  # clock granularity guard

        def _light(snap: Dict[str, Any], want: bool) -> bool:
            light = snap.get("light", {})
            return (
                light.get("on") is want
                and bool(light.get("on_confirmed"))
                and (light.get("updated_at") or 0) >= sent_at - eps
            )

        def _dimming(snap: Dict[str, Any], want: str) -> bool:
            light = snap.get("light", {})
            return (
                light.get("dimming_activity") == want
                and bool(light.get("dimming_activity_confirmed"))
                and (light.get("updated_at") or 0) >= sent_at - eps
            )

        def _shutter(snap: Dict[str, Any], want: str) -> bool:
            shutter = snap.get("shutter", {})
            return (
                shutter.get("movement") == want
                and bool(shutter.get("movement_confirmed"))
                and (shutter.get("updated_at") or 0) >= sent_at - eps
            )

        return {
            Action.LIGHT_ON: lambda s: _light(s, True),
            Action.LIGHT_OFF: lambda s: _light(s, False),
            Action.DIMMING_INCREASE: lambda s: _dimming(s, "increase"),
            Action.DIMMING_DECREASE: lambda s: _dimming(s, "decrease"),
            Action.DIMMING_STOP: lambda s: _dimming(s, "stop"),
            Action.SHUTTER_UP: lambda s: _shutter(s, "up"),
            Action.SHUTTER_DOWN: lambda s: _shutter(s, "down"),
            Action.SHUTTER_STOP: lambda s: _shutter(s, "stop"),
        }[action]

    async def _verify(self, action: Action, sent_at: float, timeout: Optional[float] = None) -> bool:
        """Wait for KNX bus feedback confirming ``action`` (source of truth)."""
        predicate = self._expectation(action, sent_at)
        wait = self.verify_timeout if timeout is None else timeout
        deadline = time.monotonic() + wait
        while True:
            if predicate(self.twin.snapshot()):
                logger.info("[VOICE] KNX feedback confirmed %s", action.value)
                return True
            if time.monotonic() >= deadline:
                logger.warning(
                    "[VOICE] No KNX confirmation for %s within %.1fs",
                    action.value,
                    wait,
                )
                return False
            await asyncio.sleep(0.05)

    # ------------------------------------------------------------------ #
    # TTS + finalisation                                                  #
    # ------------------------------------------------------------------ #
    async def _finish(
        self, result: VoiceResult, started: float, lang: Optional[str]
    ) -> VoiceResult:
        result.state_after = self.twin.snapshot()
        if self.tts is not None and result.response_text:
            self._publish("speaking", text=result.response_text)
            audio = await self.tts.synthesize(result.response_text, lang or result.language)
            if audio:
                result.audio_b64 = base64.b64encode(audio).decode("ascii")
        result.duration_ms = int((time.monotonic() - started) * 1000)
        self.last_result = result
        self._publish("idle", result={k: v for k, v in result.to_dict().items() if k != "audio_b64"})
        return result
