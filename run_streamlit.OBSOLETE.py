from __future__ import annotations

import os
from pathlib import Path
import signal
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser

import uvicorn

HOST = "127.0.0.1"
PORT = 8000
URL = f"http://localhost:{PORT}"


def resource_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def configure_paths() -> None:
    root = resource_root()
    static_dir = root / "static" if getattr(sys, "frozen", False) else root / "plc_tool" / "backend" / "static"
    if not static_dir.exists():
        static_dir = root / "plc_tool" / "frontend"

    data_dir = Path.home() / ".plc_tool"
    data_dir.mkdir(parents=True, exist_ok=True)

    os.environ.setdefault("PLC_TOOL_STATIC_DIR", str(static_dir))
    os.environ.setdefault("PLC_TOOL_DB_PATH", str(data_dir / "plc_tool.db"))
    os.environ.setdefault("PLC_TOOL_TEMPLATE_DIR", str(root / "templates"))


def wait_for_startup(timeout_seconds: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with urlopen(URL, timeout=0.5):
                return True
        except URLError:
            time.sleep(0.2)
    return False


def open_when_ready() -> None:
    if wait_for_startup():
        webbrowser.open(URL)


def main() -> int:
    configure_paths()
    print(f"PLC Tool starting at {URL}")
    print(f"Database: {os.environ['PLC_TOOL_DB_PATH']}")

    from plc_tool.backend.main import app

    config = uvicorn.Config(
        app,
        host=HOST,
        port=PORT,
        reload=False,
        log_level="info",
    )
    server = uvicorn.Server(config)

    opener = threading.Thread(target=open_when_ready, daemon=True)
    opener.start()

    def stop_server(signum, frame):  # noqa: ANN001
        server.should_exit = True

    signal.signal(signal.SIGINT, stop_server)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, stop_server)

    try:
        server.run()
    except KeyboardInterrupt:
        server.should_exit = True
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
