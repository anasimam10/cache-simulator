"""
Fast standalone Windows executable launcher for CacheLab (Exact Next.js UI + FastAPI).

Features:
- Immediate unbuffered console output (never looks blank/frozen)
- Automatic free-port fallback if 8080 is already in use
- Opens default browser automatically once /health returns 200 OK
- Keeps console open on error so any message is visible
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser

import uvicorn


def _find_free_port(preferred: int = 8080) -> int:
    for p in (preferred, 8081, 8082, 8083, 8084, 8085):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _open_when_ready(url: str) -> None:
    def _poll() -> None:
        health_url = f"{url}/health"
        deadline = time.time() + 20.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(health_url, timeout=0.5) as resp:
                    if resp.status == 200:
                        print(f"\n  [OK] Server ready! Opening {url} in browser...", flush=True)
                        webbrowser.open(url)
                        return
            except Exception:
                time.sleep(0.15)

    threading.Thread(target=_poll, daemon=True).start()


def main() -> None:
    try:
        print("Starting CacheLab (Exact Next.js UI + FastAPI)...", flush=True)
        from app import app

        host = os.environ.get("HOST", "127.0.0.1")
        preferred_port = int(os.environ.get("PORT", "8080"))
        port = _find_free_port(preferred_port)
        url = f"http://{host}:{port}"

        print("=" * 60, flush=True)
        print("  CacheLab — Configurable Cache Simulator", flush=True)
        print(f"  Web UI       : {url}", flush=True)
        print(f"  Swagger Docs : {url}/docs", flush=True)
        if port != preferred_port:
            print(f"  (Port {preferred_port} was busy, using {port})", flush=True)
        print("  Close this window (or press Ctrl+C) to stop.", flush=True)
        print("=" * 60, flush=True)

        if os.environ.get("NO_BROWSER") != "1":
            _open_when_ready(url)

        uvicorn.run(app, host=host, port=port, log_level="info")
    except Exception:
        print("\n[ERROR] CacheLab failed to start:", flush=True)
        traceback.print_exc()
        if sys.stdin and sys.stdin.isatty():
            input("\nPress Enter to close...")
        sys.exit(1)


if __name__ == "__main__":
    main()
