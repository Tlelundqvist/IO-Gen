from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

import httpx
import pytest


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


@pytest.fixture()
def app_url(tmp_path: Path, repo_root: Path) -> Generator[str, None, None]:
    db_path = tmp_path / "plc_tool_e2e.db"
    port = _free_port()
    env = os.environ.copy()
    env["PLC_TOOL_DB_PATH"] = str(db_path)
    env["PYTHONPATH"] = str(repo_root) + os.pathsep + env.get("PYTHONPATH", "")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "plc_tool.backend.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=repo_root,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                response = httpx.get(f"{base_url}/favicon.ico", timeout=1.0)
                if response.status_code in {204, 200}:
                    yield base_url
                    return
            except httpx.HTTPError:
                time.sleep(0.2)
        raise RuntimeError("E2E server failed to start.")
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


@pytest.fixture(scope="session")
def browser() -> Generator[Any, None, None]:
    playwright_api = pytest.importorskip("playwright.sync_api")
    with playwright_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture()
def page(browser: Any) -> Generator[Any, None, None]:
    context = browser.new_context(viewport={"width": 1440, "height": 960})
    page = context.new_page()
    yield page
    context.close()


@pytest.fixture()
def api_client(app_url: str) -> Generator[httpx.Client, None, None]:
    with httpx.Client(base_url=app_url, timeout=10.0) as client:
        yield client


@pytest.fixture()
def seed_project(api_client: httpx.Client):
    def _seed(*, project_name: str = "E2E Project", signal_name: str = "DI_Start", include_signal: bool = True, include_card: bool = False) -> dict[str, int | str]:
        project = api_client.post("/api/projects/", json={"name": project_name, "notes": ""}).json()
        block = api_client.post(
            f"/api/gvl/projects/{project['id']}/gvl",
            json={"name": "GVL_IO", "gvl_type": "IO", "notes": ""},
        ).json()
        payload = {
            "project_id": project["id"],
            "project_name": project_name,
            "gvl_id": block["id"],
            "gvl_name": block["name"],
        }
        if include_signal:
            signal = api_client.post(
                f"/api/gvl/gvl/{block['id']}/signals",
                json={"name": signal_name, "signal_type": "DI", "plc_data_type": "BOOL"},
            ).json()
            payload["signal_id"] = signal["id"]
            payload["signal_name"] = signal_name
        if include_card:
            card = api_client.post(
                f"/api/hardware/gvl/{block['id']}/cards",
                json={"io_name": "A01", "card_type": "750-430", "channel_count": 1, "signal_type": "DI"},
            ).json()
            payload["card_id"] = card["id"]
        return payload

    return _seed
