#!/usr/bin/env python3
"""Run the SE7ENX KNX test dashboard.

Usage:
  python run_dashboard.py        # uses config/knx.yaml
  python run_dashboard.py --config cfg.yaml
  python run_dashboard.py --mock # force the simulated bus (no hardware)
  python run_dashboard.py --host 0.0.0.0 --port 8081
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def setup_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    fmt = logging.Formatter("[%(levelname)7s] %(name)s · %(message)s")

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    root.addHandler(console)


def main() -> None:
    parser = argparse.ArgumentParser(description="SE7ENX KNX test dashboard")
    parser.add_argument("--config", default=str(ROOT / "config" / "knx.yaml"))
    parser.add_argument("--mock", action="store_true", help="Use the simulated bus")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--log-level", default="INFO")
    parser.add_argument("--print-config", action="store_true", help="Print loaded KNX config and exit")
    args = parser.parse_args()

    setup_logging(args.log_level)

    from se7enx_knx import load_config
    from se7enx_knx.server import create_app

    config = load_config(args.config)
    if args.print_config:
        print(config.model_dump_json(indent=2))
        return

    app = create_app(args.config, mock=args.mock)
    logging.getLogger("se7enx").info(
        "Starting KNX dashboard on %s:%s (config=%s, mock=%s)",
        args.host, args.port, args.config, args.mock,
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
