from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = ROOT / "plc_tool" / "frontend"
STATIC_DIR = ROOT / "plc_tool" / "backend" / "static"
DIST_DIR = ROOT / "dist"

VENDOR_FILES = {
    FRONTEND_DIR / "vendor" / "alpine.min.js": "https://unpkg.com/alpinejs@3.14.9/dist/cdn.min.js",
    FRONTEND_DIR / "vendor" / "tailwindcss.js": "https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.1.5/dist/index.global.js",
}


def ensure_vendor_assets() -> None:
    for target, url in VENDOR_FILES.items():
        if target.exists() and target.stat().st_size > 0:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {url} -> {target}")
        request = Request(url, headers={"User-Agent": "Mozilla/5.0 PLC Tool Builder"})
        with urlopen(request, timeout=30) as response:
            target.write_bytes(response.read())


def copy_frontend() -> None:
    ensure_vendor_assets()
    if STATIC_DIR.exists():
        shutil.rmtree(STATIC_DIR)
    shutil.copytree(FRONTEND_DIR, STATIC_DIR, ignore=shutil.ignore_patterns("__pycache__"))
    print(f"Copied frontend to {STATIC_DIR}")


def pyinstaller_command(windowed: bool) -> list[str]:
    separator = ";" if os.name == "nt" else ":"
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--clean",
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(ROOT / "build"),
        "--specpath",
        str(ROOT / "build"),
        "--add-data",
        f"{STATIC_DIR}{separator}static",
        "--add-data",
        f"{ROOT / 'templates'}{separator}templates",
        "--name",
        "PLCTool",
    ]
    if windowed:
        command.append("--windowed")
    command.append(str(ROOT / "run.py"))
    return command


def run_pyinstaller(windowed: bool) -> None:
    command = pyinstaller_command(windowed=windowed)
    print("Running PyInstaller:")
    print(" ".join(f'"{part}"' if " " in part else part for part in command))
    subprocess.run(command, cwd=ROOT, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build PLC Tool distribution.")
    parser.add_argument("--skip-pyinstaller", action="store_true", help="Only copy frontend/static assets.")
    parser.add_argument("--console", action="store_true", help="Keep console window on Windows.")
    args = parser.parse_args()

    copy_frontend()
    if not args.skip_pyinstaller:
        run_pyinstaller(windowed=(os.name == "nt" and not args.console))
    print(f"Build output: {DIST_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
