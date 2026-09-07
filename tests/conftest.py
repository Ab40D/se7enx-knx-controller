"""Shared fixtures for the SE7ENX test suite."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def config_path(tmp_path: Path) -> Path:
    """A knx.yaml copy that always runs on the MOCK bus (router_ip null)."""
    cfg = tmp_path / "knx.yaml"
    cfg.write_text(
        """
knx:
  router_ip: null
  router_port: 3671
  connection_mode: "tunneling"
  light:
    switch: "0/0/1"
    dimming: "0/0/3"
    dimming_dpt: "3.007"
    dimming_step: 1
    feedback_switch: null
  shutter:
    up_down: "0/0/2"
    up_down_dpt: "1.008"
    stop: null
    stop_dpt: "1.010"
  voice:
    enabled: true
    verify_timeout: 1.5
    stt:
      engine: "faster-whisper"
      model: "base"
    tts:
      engine: "piper"
      voices_dir: "models/piper"
      voices:
        ar: "ar_JO-kareem-medium"
        fr: "fr_FR-siwis-medium"
        en: "en_US-lessac-medium"
""",
        encoding="utf-8",
    )
    return cfg


@pytest.fixture()
def config_path_with_shutter_stop(tmp_path: Path) -> Path:
    """Same config but with a real-looking shutter STOP GA (DPT 1.010)."""
    cfg = tmp_path / "knx_stop.yaml"
    cfg.write_text(
        """
knx:
  router_ip: null
  light:
    switch: "0/0/1"
    dimming: "0/0/3"
    dimming_dpt: "3.007"
  shutter:
    up_down: "0/0/2"
    stop: "0/0/4"
  voice:
    enabled: true
    verify_timeout: 1.5
""",
        encoding="utf-8",
    )
    return cfg


@pytest.fixture()
async def knx_stack(config_path):
    """DigitalTwin + KnxAdapter(mock) + ActionEngine started on the mock bus."""
    from se7enx_knx import ActionEngine, DigitalTwin, KnxAdapter, load_config

    config = load_config(config_path)
    twin = DigitalTwin()
    adapter = KnxAdapter(config, twin, mock=True)
    engine = ActionEngine(adapter)
    await adapter.start()
    try:
        yield config, twin, adapter, engine
    finally:
        await adapter.stop()
