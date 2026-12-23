"""Runs one portal. See settings.py for what to set."""

import argparse
import os

import uvicorn

from inference_portal.app import create_app
from inference_portal.settings import SettingsError, load


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m inference_portal")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8002)
    args = parser.parse_args()
    try:
        app = create_app(load(os.environ))
    except SettingsError as exc:
        raise SystemExit(f"error: {exc}") from None
    # FORWARDED_ALLOW_IPS names the proxy that may say where a request came from.
    uvicorn.run(app, host=args.host, port=args.port, access_log=False, server_header=False)


if __name__ == "__main__":
    main()
