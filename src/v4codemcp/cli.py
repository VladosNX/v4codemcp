from __future__ import annotations

import argparse
import asyncio
import sys

import yaml

from .auth import read_or_create_token, rotate_token, token_is_configured
from .config import CONFIG_PATH, TOKEN_PATH, ensure_config, load_config
from .server import serve


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="v4codemcp")
    parser.add_argument(
        "command",
        nargs="?",
        choices=("init", "token", "rotate-token", "config"),
        help="omit the command to run the MCP server in the foreground",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    try:
        if args.command == "init":
            ensure_config()
            token, created = read_or_create_token(TOKEN_PATH)
            print(f"Configuration: {CONFIG_PATH}")
            if created:
                print("Generated v4codemcp access token (shown once):")
                print(token)
            else:
                print("Configuration and token already exist.")
            return
        if args.command == "token":
            present = token_is_configured(TOKEN_PATH)
            print("Token is configured." if present else "Token is not configured.")
            return
        if args.command == "rotate-token":
            ensure_config()
            token = rotate_token(TOKEN_PATH)
            print("New v4codemcp access token:")
            print(token)
            return
        if args.command == "config":
            config = load_config()
            print(yaml.safe_dump(config.model_dump(mode="json"), sort_keys=False, allow_unicode=True), end="")
            return
        asyncio.run(serve())
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"v4codemcp: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
