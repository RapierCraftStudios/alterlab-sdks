"""``python -m alterlab``: the CLI when the scripts directory is not on PATH (#43086)."""

import sys

from alterlab.cli import main

sys.exit(main())
