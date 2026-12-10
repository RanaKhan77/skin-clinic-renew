"""#777 Verify repair r1 — two in-scope traceability gaps.

* 789-F1 (PO condition 3, #789 comment 6056049979): the Micro check is derived from the actual
  PR-head diff. The ``micro`` subcommand of ``dia_ci_select`` takes no ``--before``: it always
  computes ``merge-base(--base, --after)..--after``, so a Micro evidence document can never be
  computed over one push's delta. ``select`` and ``close`` keep ``--before``.

No git repository, subprocess or network: ``_git`` is faked in memory.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_ci_select as cs  # noqa: E402

HEAD = "f" * 40
PUSH_BEFORE = "a" * 40
MERGE_BASE = "b" * 40
BASE = "origin/develop"


def _fake_git(calls):
    """Every ref is an ancestor; the merge-base is ``MERGE_BASE``; the diff is one Micro path."""

    def fake(_root, *args):
        calls.append(args)
        out = {"merge-base": f"{MERGE_BASE}\n", "diff": "frontend/src/index.css\n"}
        stdout = "" if "--is-ancestor" in args else out.get(args[0], "")
        return subprocess.CompletedProcess(args, 0, stdout=stdout, stderr="")

    return fake


def _diff_ranges(calls):
    return [args[-1] for args in calls if args and args[0] == "diff"]


def test_micro_refuses_before(monkeypatch, capsys):
    calls = []
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(cs, "_git", _fake_git(calls))
    argv = ["micro", "--before", PUSH_BEFORE, "--after", HEAD, "--base", BASE]
    try:
        code = cs.main(argv)
    except SystemExit as exc:  # argparse refusal: unrecognized --before
        code = exc.code
    capsys.readouterr()
    assert code not in (0, None), "`micro --before` must be refused, never computed"
    assert f"{PUSH_BEFORE}..{HEAD}" not in _diff_ranges(calls), "a push delta is never Micro"


def test_micro_range_is_merge_base_to_after(monkeypatch, capsys):
    calls = []
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(cs, "_git", _fake_git(calls))
    code = cs.main(["micro", "--after", HEAD, "--base", BASE])
    doc = json.loads(capsys.readouterr().out)
    assert ("merge-base", BASE, HEAD) in calls, calls
    assert _diff_ranges(calls) == [f"{MERGE_BASE}..{HEAD}"], calls
    assert code == 0 and doc == {"micro": True, "refused": [], "head": HEAD}, doc


@pytest.mark.parametrize("cmd", ["select", "close"])
def test_select_and_close_keep_before(monkeypatch, capsys, cmd):
    calls = []
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(cs, "_git", _fake_git(calls))
    cs.main([cmd, "--before", PUSH_BEFORE, "--after", HEAD, "--base", BASE])
    capsys.readouterr()
    assert _diff_ranges(calls) == [f"{PUSH_BEFORE}..{HEAD}"], calls
