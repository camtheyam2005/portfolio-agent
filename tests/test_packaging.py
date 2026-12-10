"""Exercise the installed console entry point, not just Python imports."""
import os
from pathlib import Path
import subprocess
import sys


# Verify that installed entry point discovers checkout notes.
def test_installed_entry_point_discovers_checkout_notes():
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ)
    env.pop("PORTFOLIO_ROOT", None)
    env["PORTFOLIO_KNOWLEDGE_DIR"] = str(root / "examples/knowledge")
    executable = Path(sys.executable).parent / "portfolio-agent"
    result = subprocess.run([str(executable), "--list"], cwd=root, env=env,
                            text=True, capture_output=True, check=True)
    assert "fpga" in result.stdout
    assert "portfolio-agent" in result.stdout
