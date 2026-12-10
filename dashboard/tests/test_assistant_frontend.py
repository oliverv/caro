"""Assistant consumer regressions; no browser, microphone or upstream needed."""

from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]






@pytest.mark.skipif(shutil.which("node") is None, reason="Node is required for JavaScript consumer regressions")
def test_assistant_javascript_consumers():
    # Separate .js files avoid Python escape processing of browser code.
    sources = [
        ROOT / "tests/assistant_browser_env.js",
        ROOT / "app/static/carolina/portal.js",
        ROOT / "tests/assistant_frontend_cases.js",
    ]
    result = subprocess.run(
        [shutil.which("node"), "-"],
        input="\n".join(path.read_text() for path in sources),
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
