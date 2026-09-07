"""SE7ENX KNX configuration loading.

Group addresses and DPTs are NEVER hardcoded in source. They all come from a
YAML file that you can edit without touching any code.
"""
from __future__ import annotations

import re
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

# e.g. "0/0/1", "1/1/5", "2/1/100"
GROUP_ADDRESS_RE = re.compile(r"^\d{1,3}/\d{1,3}/\d{1,3}$")

# Only the DPTs actually used by SE7ENX are accepted. Dimming is RELATIVE (3.007).
SUPPORTED_DPTS = {"1.001", "1.008", "1.010", "3.007"}


class ConnectionMode(str, Enum):
    TUNNELING = "tunneling"
    ROUTING = "routing"


def _validate_ga(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    value = value.strip()
    if not GROUP_ADDRESS_RE.match(value):
        raise ValueError(
            f"Invalid KNX group address '{value}'. Expected format 'M/S/S' e.g. '0/0/1'."
        )
    return value


def _validate_dpt(value: str) -> str:
    value = value.strip()
    if value not in SUPPORTED_DPTS:
        raise ValueError(f"Unsupported DPT '{value}'. Supported: {sorted(SUPPORTED_DPTS)}")
    return value


class LightConfig(BaseModel):
    """Light / dimming group addresses."""

    switch: Optional[str] = Field(
        default=None, description="DPT 1.001 - ON/OFF group address (e.g. 0/0/1)"
    )
    dimming: Optional[str] = Field(
        default=None,
        description="DPT 3.007 - RELATIVE dimming control group address (e.g. 0/0/2)",
    )
    dimming_dpt: str = Field(
        default="3.007",
        description="DPT for the dimming GA. SE7ENX only supports RELATIVE 3.007.",
    )
    dimming_step: int = Field(
        default=1,
        ge=1,
        le=7,
        description="Relative dim step size (1-7) sent on each +/-(brighten/darken) press.",
    )
    # Optional separate status address for the on/off switch (DPT 1.001). If left
    # null we also accept bus telegrams arriving on `switch` as feedback.
    feedback_switch: Optional[str] = Field(
        default=None, description="Optional separate status GA for the switch."
    )

    @field_validator("switch", "dimming", "feedback_switch")
    @classmethod
    def _val_ga(cls, v: Optional[str]) -> Optional[str]:
        return _validate_ga(v)

    @field_validator("dimming_dpt")
    @classmethod
    def _val_dpt(cls, v: str) -> str:
        return _validate_dpt(v)

    @model_validator(mode="after")
    def _require_relative_dimming(self) -> "LightConfig":
        if self.dimming is not None and self.dimming_dpt != "3.007":
            raise ValueError(
                "SE7ENX controls dimming RELATIVE only. "
                f"light.dimming_dpt must be '3.007' but got '{self.dimming_dpt}'."
            )
        return self


class ShutterConfig(BaseModel):
    """Shutter / blind group addresses."""

    up_down: Optional[str] = Field(
        default=None,
        description="DPT 1.008 - up/down movement GA (0=up, 1=down).",
    )
    stop: Optional[str] = Field(
        default=None,
        description="DPT 1.010 - stop/start GA (0=stop, 1=start).",
    )

    @field_validator("up_down", "stop")
    @classmethod
    def _val_ga(cls, v: Optional[str]) -> Optional[str]:
        return _validate_ga(v)


# --------------------------------------------------------------------------- #
# Voice configuration (ADDED for the multilingual voice interface).            #
# Everything stays in knx.yaml - the single source of truth.                   #
# --------------------------------------------------------------------------- #
class VoiceSttConfig(BaseModel):
    """Faster-Whisper speech-to-text settings."""

    engine: str = Field(default="faster-whisper")
    model: str = Field(
        default="base",
        description="Whisper model size (tiny/base/small/medium/large-v3) or local path.",
    )
    device: str = Field(default="cpu")
    compute_type: str = Field(default="int8")
    vad_filter: bool = Field(
        default=True, description="Enable the Silero VAD filter inside faster-whisper."
    )
    languages: List[str] = Field(
        default_factory=lambda: ["ar", "fr", "en"],
        description="Accepted language codes (Darija/Arabic, French, English).",
    )

    @field_validator("engine")
    @classmethod
    def _val_engine(cls, v: str) -> str:
        if v != "faster-whisper":
            raise ValueError("Only the 'faster-whisper' STT engine is supported.")
        return v


class VoiceTtsConfig(BaseModel):
    """Piper text-to-speech settings."""

    engine: str = Field(default="piper")
    voices_dir: str = Field(
        default="models/piper",
        description="Directory containing the Piper .onnx/.onnx.json voice files.",
    )
    voices: Dict[str, str] = Field(
        default_factory=lambda: {
            "ar": "ar_JO-kareem-medium",
            "fr": "fr_FR-siwis-medium",
            "en": "en_US-lessac-medium",
        },
        description="language code -> Piper voice name (without .onnx).",
    )

    @field_validator("engine")
    @classmethod
    def _val_engine(cls, v: str) -> str:
        if v != "piper":
            raise ValueError("Only the 'piper' TTS engine is supported.")
        return v


class VoiceConfig(BaseModel):
    """Voice interface settings (STT + intent parsing + TTS + verification)."""

    enabled: bool = Field(default=True)
    verify_timeout: float = Field(
        default=3.0,
        ge=0.5,
        le=30.0,
        description="Seconds to wait for KNX bus feedback before reporting 'unconfirmed'.",
    )
    momentary_verify_timeout: float = Field(
        default=1.2,
        ge=0.2,
        le=10.0,
        description=(
            "Shorter feedback wait for MOMENTARY controls (relative dimming "
            "DPT 3.007, shutter movement DPT 1.008/1.010). Actuators usually "
            "do not echo these command-only GAs; after this wait the agent "
            "reports the issued action instead of 'unconfirmed'."
        ),
    )
    stt: VoiceSttConfig = Field(default_factory=VoiceSttConfig)
    tts: VoiceTtsConfig = Field(default_factory=VoiceTtsConfig)


class KnxConfig(BaseModel):
    """Top-level KNX configuration. Mirrors the YAML structure."""

    # MTN680329 (KNX/IP Router REG-K) connection details.
    router_ip: Optional[str] = Field(
        default=None, description="IP address of the KNX/IP interface (MTN680329)."
    )
    router_port: int = Field(default=3671, ge=1, le=65535)
    local_ip: Optional[str] = Field(
        default=None, description="Local source IP for the tunnel (usually null = auto)."
    )
    connection_mode: ConnectionMode = Field(default=ConnectionMode.TUNNELING)
    auto_reconnect: bool = Field(default=True)
    auto_reconnect_wait: int = Field(default=3, ge=1, le=60)
    individual_address: Optional[str] = Field(
        default=None,
        description="Optional KNX individual address for this client (e.g. 1.1.250).",
    )
    log_level: str = Field(default="INFO")

    light: LightConfig = Field(default_factory=LightConfig)
    shutter: ShutterConfig = Field(default_factory=ShutterConfig)
    # Voice interface (Whisper STT + Piper TTS) - additive, defaults keep the
    # KNX-only behaviour if the section is absent from knx.yaml.
    voice: VoiceConfig = Field(default_factory=VoiceConfig)

    @field_validator("router_ip")
    @classmethod
    def _val_ip(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        if v == "":
            return None
        parts = v.split(".")
        if len(parts) != 4:
            raise ValueError(f"Invalid router IP '{v}'.")
        for p in parts:
            if not p.isdigit() or not (0 <= int(p) <= 255):
                raise ValueError(f"Invalid router IP '{v}'.")
        return v

    @field_validator("individual_address")
    @classmethod
    def _val_ia(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        if not re.match(r"^\d{1,3}(\.\d{1,3}){2}$", v):
            raise ValueError(f"Invalid individual address '{v}'.")
        return v


def load_config(path) -> KnxConfig:
    """Load and validate a KNX YAML config into a :class:`KnxConfig`."""
    p = Path(path).expanduser().resolve()
    if not p.exists():
        raise FileNotFoundError(f"KNX config file not found: {p}")
    with p.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    knx = raw.get("knx", raw)
    return KnxConfig.model_validate(knx)
