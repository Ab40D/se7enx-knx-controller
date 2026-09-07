#!/usr/bin/env python3
"""Standalone KNX communication test (run BEFORE wiring up voice).

This exercises the KNX transport in isolation:

 1. Connect to the KNX/IP interface.
 2. Test Light ON/OFF, relative Dimming +/STOP/−, and Shutter UP/STOP/DOWN.
 3. Print the exact [KNX] log lines and the resulting Digital Twin state.

Usage:
  python -m se7enx_knx.cli_test                # uses config/knx.yaml
  python -m se7enx_knx.cli_test --mock         # simulated bus (no hardware)
  python -m se7enx_knx.cli_test --config path  # custom config
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _setup_logging(level: str) -> None:
    logger = logging.getLogger("knx")
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(level.upper())


async def run_tests(config, mock: bool) -> int:
    from se7enx_knx import DigitalTwin, KnxAdapter, ActionEngine, Action

    twin = DigitalTwin()
    adapter = KnxAdapter(config, twin, mock=mock)
    engine = ActionEngine(adapter)

    print("=" * 60)
    print("SE7ENX KNX communication test")
    print(f"  mode      : {'MOCK (no hardware)' if mock else 'REAL bus'}")
    print(f"  router_ip : {config.router_ip or '(none -> mock)'}")
    print(f"  light.sw  : {config.light.switch} (DPT 1.001)")
    print(f"  light.dim : {config.light.dimming} (DPT {config.light.dimming_dpt})")
    print(f"  dim step  : {config.light.dimming_step}")
    print("=" * 60)

    await adapter.start()
    try:
        # --- Light ------------------------------------------------------------
        print("\n--- LIGHT ON / OFF ---")
        r = await engine.execute(Action.LIGHT_ON)
        await asyncio.sleep(0.3)
        print(f"result: success={r.success} message={r.message}")
        r = await engine.execute(Action.LIGHT_OFF)
        await asyncio.sleep(0.3)
        print(f"result: success={r.success} message={r.message}")

        # --- Relative dimming -------------------------------------------------
        print("\n--- DIMMING + / STOP / − ---")
        r = await engine.execute(Action.DIMMING_INCREASE)
        await asyncio.sleep(0.3)
        print(f"result: success={r.success} message={r.message}")
        print(f"twin  : dimming_activity={twin.light.dimming_activity}")
        r = await engine.execute(Action.DIMMING_STOP)
        await asyncio.sleep(0.3)
        print(f"result: success={r.success} message={r.message}")
        print(f"twin  : dimming_activity={twin.light.dimming_activity}")
        r = await engine.execute(Action.DIMMING_DECREASE)
        await asyncio.sleep(0.3)
        print(f"result: success={r.success} message={r.message}")
        print(f"twin  : dimming_activity={twin.light.dimming_activity}")

        # --- Shutters (only if both GAs configured) ---------------------------
        if config.shutter.up_down and config.shutter.stop:
            print("\n--- SHUTTER UP / DOWN / STOP ---")
            for act in (Action.SHUTTER_UP, Action.SHUTTER_DOWN, Action.SHUTTER_STOP):
                r = await engine.execute(act)
                await asyncio.sleep(0.3)
                print(f"{act.value}: success={r.success} message={r.message}")
                print(f"  twin movement={twin.shutter.movement}")
        else:
            print("\n--- SHUTTERS SKIPPED (not configured) ---")
            print("Set knx.shutter.up_down (DPT 1.008) and knx.shutter.stop (DPT 1.010)")
            print("in config/knx.yaml to enable shutter testing.")

        print("\n" + "=" * 60)
        print("Final Digital Twin state:")
        print(twin.snapshot())
        print("=" * 60)
    finally:
        await adapter.stop()

    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Test KNX communication")
    parser.add_argument("--config", default=str(ROOT / "config" / "knx.yaml"))
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()

    _setup_logging(args.log_level)

    from se7enx_knx import load_config

    config = load_config(args.config)
    mock = args.mock or (not config.router_ip)
    sys.exit(asyncio.run(run_tests(config, mock=mock)))


if __name__ == "__main__":
    main()
