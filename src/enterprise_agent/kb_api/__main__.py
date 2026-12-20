"""Serve the KB API locally: ``python -m enterprise_agent.kb_api --port 8008``."""

from __future__ import annotations

import argparse

import uvicorn

from enterprise_agent.kb_api.app import create_app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8008)
    parser.add_argument("--token-ttl", type=float, default=300.0)
    args = parser.parse_args()
    uvicorn.run(create_app(token_ttl_s=args.token_ttl), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
