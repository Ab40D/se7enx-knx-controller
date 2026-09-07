#!/usr/bin/env python3
"""Voice pipeline CLI - test the multilingual voice stack without a microphone.

Usage:
  python -m se7enx_knx.voice.cli --text "شعل الضو" --mock
  python -m se7enx_knx.voice.cli --text "Allume la lumière" --mock --out reponse.wav
  python -m se7enx_knx.voice.cli --text "Is the light on?" --mock
  python -m se7enx_knx.voice.cli --audio commande.wav --mock   # WAV -> Whisper

The command goes through the SAME pipeline as the dashboard microphone:
intent parser -> ActionEngine -> KNX (mock or real) -> feedback verification
-> Piper TTS. The result is printed as JSON; ``--out`` saves the spoken answer.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


async def run(args) -> int:
    from se7enx_knx import load_config, DigitalTwin, KnxAdapter, ActionEngine
    from se7enx_knx.voice import VoiceAgent, FasterWhisperSTT, PiperTTS

    config = load_config(args.config)
    twin = DigitalTwin()
    adapter = KnxAdapter(config, twin, mock=args.mock)
    engine = ActionEngine(adapter)
    stt = FasterWhisperSTT(config.voice.stt)
    tts = PiperTTS(config.voice.tts)
    agent = VoiceAgent(
        config=config,
        twin=twin,
        engine=engine,
        stt=stt,
        tts=tts,
        verify_timeout=config.voice.verify_timeout,
        momentary_verify_timeout=config.voice.momentary_verify_timeout,
    )

    await adapter.start()
    try:
        if args.audio:
            audio_bytes = Path(args.audio).read_bytes()
            result = await agent.handle_audio(audio_bytes)
        else:
            result = await agent.handle_text(args.text, lang=args.lang)
    finally:
        await adapter.stop()

    payload = result.to_dict()
    audio_b64 = payload.pop("audio_b64", None)
    print(json.dumps(payload, ensure_ascii=False, indent=2))

    if audio_b64 and args.out:
        import base64

        Path(args.out).write_bytes(base64.b64decode(audio_b64))
        print(f"\nSpoken answer written to {args.out}", file=sys.stderr)
    elif not audio_b64:
        print("\n(no TTS audio - check models/piper/ voices)", file=sys.stderr)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="SE7ENX voice pipeline test")
    parser.add_argument("--config", default=str(ROOT / "config" / "knx.yaml"))
    parser.add_argument("--mock", action="store_true", help="Use the simulated KNX bus")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--text", help="Typed command (skips Whisper)")
    group.add_argument("--audio", help="Path to a WAV file (full Whisper pipeline)")
    parser.add_argument("--lang", default=None, help="Force language: ar | fr | en")
    parser.add_argument("--out", default=None, help="Write the spoken answer WAV here")
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()

    logging.basicConfig(
        level=args.log_level.upper(),
        format="[%(levelname)7s] %(name)s · %(message)s",
    )
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
