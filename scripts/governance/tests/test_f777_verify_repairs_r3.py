"""#777 Verify repair r3 - residual 789-6057847932-F2.

Kernel A5 (Micro Change) excludes ``CLAUDE.md``, the agent-instruction authority file. The
exclusion must hold at any depth: every path whose basename is exactly ``CLAUDE.md`` is refused,
not only the repository-root file.

Pure: no git repository, subprocess or network.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_ci_select as cs  # noqa: E402


@pytest.mark.parametrize("path", ["tools/workflow/CLAUDE.md", "a/b/CLAUDE.md"])
def test_nested_claude_md_is_not_micro(path):
    assert cs.micro_ok(path) is False


def test_root_claude_md_stays_not_micro():
    assert cs.micro_ok("CLAUDE.md") is False


@pytest.mark.parametrize("path", ["README.md", "frontend/src/x.md", "docs-ish/NOTCLAUDE.md"])
def test_ordinary_markdown_stays_micro(path):
    assert cs.micro_ok(path) is True


def test_micro_refuses_a_nested_claude_md_diff():
    result = cs.micro(["tools/workflow/CLAUDE.md"], head="h")
    assert result == {"micro": False, "refused": ["tools/workflow/CLAUDE.md"], "head": "h"}
