"""Regression tests for the EXISTING KNX layer (reconstructed from the PDFs).

These cover the parts the voice layer builds on: DPT codecs, config validation,
the mock transport feedback loop and the Action Engine mapping.
"""
from __future__ import annotations

import asyncio

import pytest

from se7enx_knx import (
    Action,
    ActionEngine,
    DigitalTwin,
    KnxAdapter,
    KnxConfig,
    KnxError,
    load_config,
)
from se7enx_knx import dpt as dptmod


# --------------------------------------------------------------------------- #
# DPT codec                                                                     #
# --------------------------------------------------------------------------- #
def test_dpt_switch_roundtrip():
    assert dptmod.to_bytes("1.001", True) == b"\x01"
    assert dptmod.to_bytes("1.001", False) == b"\x00"
    assert dptmod.from_bytes("1.001", b"\x01") == 1
    assert dptmod.from_bytes("1.001", b"\x00") == 0


def test_dpt_updown_and_start():
    assert dptmod.to_bytes("1.008", True) == b"\x01"   # DOWN
    assert dptmod.to_bytes("1.010", False) == b"\x00"  # STOP


def test_dimming_control_bytes():
    # increase step 1 -> bit3 set | step 1 = 0b1001
    assert dptmod.dimming_control("increase", 1) == 0b1001
    # decrease step 1 -> 0b0001
    assert dptmod.dimming_control("decrease", 1) == 0b0001
    # stop/break -> 0
    assert dptmod.dimming_control("stop") == 0
    decoded = dptmod.decode_dimming_control(0b1001)
    assert decoded == {"direction": "increase", "step": 1}


def test_dimming_control_rejects_unknown_direction():
    with pytest.raises(ValueError):
        dptmod.dimming_control("sideways")


def test_unsupported_dpt_rejected():
    with pytest.raises(ValueError):
        dptmod.to_bytes("5.001", 50)  # absolute dimming is NOT supported


# --------------------------------------------------------------------------- #
# Config validation                                                             #
# --------------------------------------------------------------------------- #
def test_load_config_from_yaml(config_path):
    config = load_config(config_path)
    assert config.light.switch == "0/0/1"
    assert config.light.dimming == "0/0/3"
    assert config.light.dimming_dpt == "3.007"
    assert config.shutter.up_down == "0/0/2"
    assert config.shutter.stop is None
    assert config.voice.enabled is True


def test_invalid_group_address_rejected():
    with pytest.raises(Exception):
        KnxConfig.model_validate({"light": {"switch": "not-a-ga"}})


def test_absolute_dimming_dpt_rejected():
    with pytest.raises(Exception):
        KnxConfig.model_validate(
            {"light": {"dimming": "0/0/3", "dimming_dpt": "5.001"}}
        )


def test_voice_defaults_when_section_missing():
    config = KnxConfig.model_validate({})
    assert config.voice.enabled is True
    assert config.voice.stt.engine == "faster-whisper"
    assert config.voice.tts.voices["ar"] == "ar_JO-kareem-medium"


# --------------------------------------------------------------------------- #
# Adapter + mock bus feedback loop                                              #
# --------------------------------------------------------------------------- #
async def test_light_on_confirmed_by_mock_bus(knx_stack):
    config, twin, adapter, engine = knx_stack
    result = await engine.execute(Action.LIGHT_ON)
    assert result.success

    # Right after the send the state is NOT yet confirmed (command path only).
    assert twin.light.on is True

    # The mock bus echoes the telegram back -> confirmed by "bus".
    await asyncio.sleep(0.4)
    assert twin.light.on is True
    assert twin.light.on_confirmed is True


async def test_shutter_up_feedback_sets_movement_confirmed(knx_stack):
    config, twin, adapter, engine = knx_stack
    result = await engine.execute(Action.SHUTTER_UP)
    assert result.success
    await asyncio.sleep(0.4)
    assert twin.shutter.movement == "up"
    assert twin.shutter.movement_confirmed is True


async def test_shutter_stop_raises_when_ga_null(knx_stack):
    config, twin, adapter, engine = knx_stack
    assert config.shutter.stop is None
    result = await engine.execute(Action.SHUTTER_STOP)
    assert result.success is False
    assert "not configured" in (result.error or "")


async def test_unknown_action_rejected_by_engine(knx_stack):
    config, twin, adapter, engine = knx_stack
    result = await engine.execute("DROP_TABLES")
    assert result.success is False
    assert "Unknown action" in (result.error or "")


async def test_dimming_feedback_activity(knx_stack):
    config, twin, adapter, engine = knx_stack
    await engine.execute(Action.DIMMING_INCREASE)
    await asyncio.sleep(0.4)
    assert twin.light.dimming_activity == "increase"
    assert twin.light.dimming_activity_confirmed is True
