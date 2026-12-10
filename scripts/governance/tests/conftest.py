"""Test fixtures for DIA workflow governance tooling.

These tests exercise the governance modules under scripts/governance with
GitHub mutations mocked — no real issue, comment, or Project field is ever
touched by this suite.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]

if str(GOV_DIR) not in sys.path:
    sys.path.insert(0, str(GOV_DIR))

# The suite runs against the reference configuration (the DIA values the
# workflow was extracted from), never against the project's own config, so the
# tests are deterministic whatever a project writes into
# dia-workflow-config.json. Set before any governance module is imported.
os.environ.setdefault(
    "DIA_WORKFLOW_CONFIG", str(GOV_DIR / "tests" / "fixtures" / "config" / "reference-config.json")
)
