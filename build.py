from __future__ import annotations

import argparse
import shutil
import re
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent
STATIC_DIR = REPO_ROOT / "plc_tool" / "backend" / "static"
VENDOR_DIR = STATIC_DIR / "vendor"
TAILWIND_INPUT = STATIC_DIR / "tailwind.input.css"
TAILWIND_OUTPUT = VENDOR_DIR / "tailwind.css"
TAILWIND_CLI = REPO_ROOT / "node_modules" / ".bin" / ("tailwindcss.cmd" if sys.platform.startswith("win") else "tailwindcss")
ALPINE_SOURCE = REPO_ROOT / "node_modules" / "alpinejs" / "dist" / "cdn.min.js"
ALPINE_OUTPUT = VENDOR_DIR / "alpine.min.js"
SCAN_EXTENSIONS = {".html", ".js", ".css"}
REMOTE_ASSET_PATTERN = re.compile(
    r"""(?ix)
    (?:
        \b(?:src|href)\s*=\s*["'](?:https?:)?//
        |
        \b(?:fetch|import)\s*\(\s*["'](?:https?:)?//
        |
        \burl\(\s*["']?(?:https?:)?//
    )
    """,
)


def iter_static_files(base_dir: Path = STATIC_DIR) -> list[Path]:
    return [
        path
        for path in sorted(base_dir.rglob("*"))
        if path.is_file() and path.suffix.lower() in SCAN_EXTENSIONS
    ]


def scan_offline_asset_refs(paths: list[Path] | None = None) -> list[str]:
    violations: list[str] = []
    for path in paths or iter_static_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        for line_number, line in enumerate(text.splitlines(), start=1):
            if REMOTE_ASSET_PATTERN.search(line):
                violations.append(f"{path}:{line_number}: remote asset reference")
            if "/vendor/tailwindcss.js" in line:
                violations.append(f"{path}:{line_number}: runtime Tailwind browser compiler")
    return violations


def ensure_offline_safe() -> None:
    missing = [path for path in (TAILWIND_INPUT, TAILWIND_OUTPUT, ALPINE_OUTPUT) if not path.exists()]
    if missing:
        missing_text = ", ".join(str(path) for path in missing)
        raise SystemExit(f"Missing required offline assets: {missing_text}")

    violations = scan_offline_asset_refs()
    if violations:
        raise SystemExit("Offline validation failed:\n" + "\n".join(violations))


def build_tailwind_css() -> None:
    if not TAILWIND_CLI.exists():
        raise SystemExit(
            "Tailwind CLI is not installed. Run `npm install` in the repo root first."
        )

    VENDOR_DIR.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            str(TAILWIND_CLI),
            "-i",
            str(TAILWIND_INPUT),
            "-o",
            str(TAILWIND_OUTPUT),
            "--minify",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or result.stdout.strip() or "Tailwind build failed")


def bundle_alpine() -> None:
    if not ALPINE_SOURCE.exists():
        raise SystemExit(
            "Alpine.js is not installed. Run `npm install` in the repo root first."
        )

    VENDOR_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ALPINE_SOURCE, ALPINE_OUTPUT)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and validate offline frontend assets.")
    parser.add_argument("--build-css", action="store_true", help="Regenerate compiled Tailwind CSS.")
    parser.add_argument("--offline-only", action="store_true", help="Only validate offline-safe asset references.")
    args = parser.parse_args()

    run_build = args.build_css or not args.offline_only
    if run_build:
        bundle_alpine()
        build_tailwind_css()

    ensure_offline_safe()
    print("Offline asset validation OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
