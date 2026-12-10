"""#777 Verify repair r2 — OG-1 (PRD L1): a lettered task key is an integrated task.

The ledger's runner-minutes per merged production change counts the integrated tasks
(``merge: integrate #<task> …`` / ``merge: integrate T<k> #<task> …``). #777's own task keys
are lettered — "merge: integrate T2a #780 into #777 (…)", "T2b #781", "T4b #789" — and each
is an integrated task like T3. A base sync ("merge: integrate develop @ …") is
still not one.

Asserted through the public ``dia_profile.ledger`` path over the T1 synthetic fixture, with
lettered integrations appended; no network (the T1 ``FrozenGitHub`` serves GETs only).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

GOV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV_DIR))

_T1_PATH = Path(__file__).resolve().parent / "test_f777_t1_ledger.py"
_SPEC = importlib.util.spec_from_file_location("_f777_t1_ledger_helpers", _T1_PATH)
t1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(t1)

LAST = "d" * 40  # the fixture's last commit (the direct Verify repair)


def _commit(sha, parent, message, files):
    return {"sha": sha, "parents": [parent, "f" * 40], "message": message, "files": files}


def _lettered_fixture() -> dict:
    fixture = t1._fixture()
    fixture["commits"] += [
        _commit(
            "a1" * 20,
            LAST,
            "merge: integrate T2a #904 into #900 (ef7d56ff)",
            ["scripts/governance/dia_ci_select.py"],
        ),
        _commit(
            "a2" * 20,
            "a1" * 20,
            "merge: integrate develop @ 0b13fbd4 (#776 workflow r4)",
            ["services/other-svc/app.py"],
        ),
        _commit(
            "a3" * 20,
            "a2" * 20,
            "merge: integrate T4b #905 into #900 (12345678)",
            ["scripts/governance/dia_r4.py", "Docs/features/900/evidence/T4b.json"],
        ),
    ]
    return fixture


def test_og1_a_lettered_task_key_counts_as_a_merged_production_change(tmp_path):
    doc, _, _ = t1._run(tmp_path, _lettered_fixture())
    # T1 fixture: #901 and T3 #903 (2). Added: T2a #904 and T4b #905 (both touch production
    # paths); the second base sync is not an integrated task. 49.0 / 4 = 12.25.
    assert doc["productionChanges"] == 4, doc["productionChanges"]
    assert doc["perChangeMin"] == 12.25


def test_og1_the_task_merge_pattern_accepts_lettered_keys_and_still_refuses_base_syncs():
    task_merge = t1._profile()._TASK_MERGE
    for message in (
        "merge: integrate T2a #780 into #777 (ef7d56ff)",
        "merge: integrate T2b #781 into #777 (0123abcd)",
        "merge: integrate T4b #789 into #777 (89abcdef)",
        "merge: integrate T3 #903 into #900 (99999999)",
        "merge: integrate #901 into feature/fixture-900 (#900)",
    ):
        assert task_merge.match(message), message
    for message in (
        "merge: integrate develop @ 4b927790 (#572 F-B / M1)",
        "merge: integrate develop @ 0b13fbd4",
        "fix(#900): Verify repair on the Feature branch",
    ):
        assert not task_merge.match(message), message
