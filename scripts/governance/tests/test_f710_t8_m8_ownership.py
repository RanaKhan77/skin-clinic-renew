"""#710 T8 / M8 — learning ownership, and the remaining r7 skill wiring.

* The one-line environment-hygiene rule in `task-implementation-brief.md` (#690 L-68), which still
  fills with exactly its slots.
* Verify's *Trajectory* lines (Tech Spec r7 A3 reporting).

Static text only; no network, GitHub or clock.
"""

from __future__ import annotations

import sys
from pathlib import Path

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_implement as di  # noqa: E402


def _read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def _norm(text):
    return " ".join(text.split())


def test_m8_the_implementation_brief_carries_the_environment_hygiene_line():
    text = _norm(_read("skills", "_shared", "task-implementation-brief.md"))
    assert (
        "Run no environment-wide destructive command (for example `docker builder prune`) "
        "outside your lane's namespace without authorisation (#690 L-68)."
    ) in text
    template = _read("skills", "_shared", "task-implementation-brief.md")
    filled = di.fill_task_implementation_brief(
        template, {slot: f"<{slot}>" for slot in di.IMPLEMENTATION_BRIEF_SLOTS}
    )
    assert "docker builder prune" in filled
