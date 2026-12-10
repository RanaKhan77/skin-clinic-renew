"""Serve a synthetic Release authority epoch from fixtures.

The Release-derived tests bind to a fixed authority epoch SHA and read the six
authority documents with ``git show <epoch>:<path>``. That commit does not exist
in any repository, so ``fake_epoch_git`` answers exactly those reads
(`rev-parse`, `cat-file -e`, `show` for that epoch) from the small synthetic
documents under ``fixtures/authority/epoch-5ee0c0de/``. Only reads against this
repository's own root are answered; every other git call, every other epoch and
the ``GIT_EXECUTABLE``-overridden paths fall through to the real ``_run_git``.

The documents are fictional. They define a handful of identifiers of every shape
the engine recognises (table first cell, heading, leading bold run) and the
near-miss cases (``R-1`` vs ``R-10``, ``TS-30`` vs ``TS-30a``, ``R5`` vs ``R-5``,
bare vs prefixed ``PRD-H03``). The reference config maps the six authority paths
and the eleven namespaces onto them.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

FIXTURE_EPOCH = "5ee0c0de5ee0c0de5ee0c0de5ee0c0de5ee0c0de"
REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "authority" / "epoch-5ee0c0de"


def _done(code: int, out: bytes = b"", err: bytes = b"") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], code, out, err)


@pytest.fixture
def fake_epoch_git(monkeypatch):
    import dia_definition as dd

    real = dd._run_git

    def fake(repo_root, args):
        if (
            dd.GIT_EXECUTABLE == "git"
            and Path(str(repo_root)).resolve() == REPO_ROOT
            and FIXTURE_EPOCH in " ".join(args)
        ):
            if args[0] == "rev-parse":
                return _done(0, FIXTURE_EPOCH.encode() + b"\n")
            if args[0] in ("cat-file", "show") and args[-1].startswith(FIXTURE_EPOCH + ":"):
                path = args[-1].split(":", 1)[1]
                target = FIXTURE_ROOT / path
                if target.is_file():
                    return _done(0, target.read_bytes() if args[0] == "show" else b"")
                return _done(128, b"", b"fatal: path does not exist")
        return real(repo_root, args)

    monkeypatch.setattr(dd, "_run_git", fake)
