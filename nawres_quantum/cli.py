"""Command line launcher: `nawres-quantum` or `python -m nawres_quantum`."""
from __future__ import annotations

import argparse
import socket
import threading
import webbrowser


def _free_port(host: str, start: int) -> int:
    for port in range(start, start + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    raise SystemExit(f"No free port between {start} and {start + 19}")


def main(argv=None):
    from . import __version__
    parser = argparse.ArgumentParser(prog="nawres-quantum", description="Nawres Quantum circuit builder")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = parser.parse_args(argv)

    import uvicorn
    port = _free_port(args.host, args.port)
    url = f"http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{port}"
    print(f"\n  Nawres Quantum {__version__}  ->  {url}\n  Press Ctrl+C to stop.\n")
    if not args.no_browser:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    uvicorn.run("nawres_quantum.app:app", host=args.host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
