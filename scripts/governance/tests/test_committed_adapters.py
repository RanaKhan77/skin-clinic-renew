"""Committed-adapter regression (W6 correction / #295, review S1).

The W6 cutover generates exactly the seven lean skill adapters in BOTH
`.claude/skills` and `.cursor/skills`. Because `.claude` is otherwise
gitignored, the `.claude/skills` adapters must be explicitly TRACKED so a clean
checkout has them WITHOUT running the installer. These tests read COMMITTED Git
state (`git ls-tree HEAD`), never the mutable working tree, so untracked
generated files cannot satisfy them.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

SEVEN = {"feature-define", "tech-spec", "task-plan", "implement", "verify", "release", "feature-status"}


def _committed_adapter_names(tree_dir: str) -> set[str]:
    """Adapter skill-dir names present in `tree_dir` at committed HEAD, from
    `git ls-tree` — committed state only, not the working tree."""
    out = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "HEAD", tree_dir],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="strict", check=True,
    ).stdout
    names: set[str] = set()
    for line in out.splitlines():
        parts = line.strip().split("/")
        if len(parts) >= 3 and parts[-1] == "SKILL.md":
            names.add(parts[-2])
    return names


def test_committed_claude_adapters_are_exactly_the_seven_lean_skills():
    assert _committed_adapter_names(".claude/skills") == SEVEN


def test_committed_cursor_adapters_are_exactly_the_seven_lean_skills():
    assert _committed_adapter_names(".cursor/skills") == SEVEN


def test_both_committed_trees_agree_exactly():
    assert _committed_adapter_names(".claude/skills") == _committed_adapter_names(".cursor/skills") == SEVEN
