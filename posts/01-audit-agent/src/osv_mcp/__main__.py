"""Run the server: ``osv-mcp`` (stdio) or ``osv-mcp --http`` (streamable HTTP)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from osv_mcp.server import build_server


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="osv-mcp", description=__doc__)
    parser.add_argument("--http", action="store_true", help="serve streamable HTTP, not stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)

    server = build_server()
    if args.http:
        print(f"osv-mcp: serving http://{args.host}:{args.port}/mcp", flush=True)
        server.run("streamable-http", host=args.host, port=args.port)
    else:
        server.run()  # stdio: nothing else may print to stdout
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
