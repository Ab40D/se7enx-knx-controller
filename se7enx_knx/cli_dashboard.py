#!/usr/bin/env python3
"""Console entrypoint for the SE7ENX KNX test dashboard.

See ``run_dashboard.py`` at the project root (equivalent, self-contained).
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(description="SE7ENX KNX test dashboard")
    parser.add_argument("--config", default=str(ROOT / "config" / "knx.yaml"))
    parser.add_argument("--mock", action="store_true", help="Use the simulated bus")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()

    logging.basicConfig(level=args.log_level.upper())

    from se7enx_knx.server import create_app

    app = create_app(args.config, mock=args.mock)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
