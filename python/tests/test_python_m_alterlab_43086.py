"""``python -m alterlab`` runs the CLI when the scripts dir is not on PATH (#43086)."""

import subprocess
import sys


def test_python_m_alterlab_login_help():
    proc = subprocess.run(
        [sys.executable, "-m", "alterlab", "login", "--help"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0
    assert "login" in proc.stdout
