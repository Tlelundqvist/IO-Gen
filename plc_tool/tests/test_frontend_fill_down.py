import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend utility tests")
def test_fill_down_frontend_utility():
    repo_root = Path(__file__).resolve().parents[2]
    script = repo_root / "plc_tool" / "tests" / "frontend" / "test_fill_down.js"
    result = subprocess.run(
        ["node", str(script)],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout
