import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
INDEX_HTML = REPO_ROOT / "plc_tool" / "backend" / "static" / "index.html"
BUILD_SCRIPT = REPO_ROOT / "build.py"


def test_index_uses_compiled_tailwind_css():
    html = INDEX_HTML.read_text(encoding="utf-8")

    assert '/vendor/tailwind.css' in html
    assert "/vendor/tailwindcss.js" not in html


def test_offline_asset_scan_detects_remote_refs(tmp_path: Path):
    build = pytest.importorskip("build")

    bad_file = tmp_path / "bad.html"
    bad_file.write_text(
        '<script src="https://cdn.example.com/app.js"></script>\n'
        '<script src="/vendor/tailwindcss.js"></script>\n',
        encoding="utf-8",
    )

    violations = build.scan_offline_asset_refs([bad_file])

    assert len(violations) == 2
    assert "remote asset reference" in violations[0]
    assert "runtime Tailwind browser compiler" in violations[1]


def test_offline_only_command_passes_for_active_app():
    result = subprocess.run(
        [sys.executable, str(BUILD_SCRIPT), "--offline-only"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr or result.stdout
