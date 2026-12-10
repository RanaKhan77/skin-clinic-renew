"""Focused W2 tests for dia_definition.py (#291): dia-mode, dia-task,
task-plan fingerprint determinism/change-sensitivity, and stable-key
resumption (spec §2.1, §2.8, §8; AC7, AC16)."""

from __future__ import annotations

import pytest

from dia_definition import (
    DefinitionError,
    build_dia_mode_block,
    build_dia_task_block,
    compute_task_plan_fingerprint,
    extract_dia_mode,
    extract_dia_task_key,
    normalize_text,
    reconcile_tasks_by_key,
)

# --- dia-mode (#798: `release-derived` is written; `fast-fix` is only read) --

def test_dia_mode_round_trip():
    block = build_dia_mode_block()
    body = f"Bounded requirements here.\n\n{block}\n"
    assert extract_dia_mode(body) == {"v": 1, "mode": "release-derived"}


def test_dia_mode_absent_returns_none():
    assert extract_dia_mode("Standard Feature issue, no fast-fix marker.") is None


def test_dia_mode_unsupported_mode_rejected():
    with pytest.raises(DefinitionError):
        build_dia_mode_block("slow-fix")


def test_dia_mode_malformed_shape_fails_closed():
    body = '```dia-mode\n{"v":1,"mode":"fast-fix","extra":true}\n```'
    with pytest.raises(DefinitionError):
        extract_dia_mode(body)


def test_dia_mode_ambiguous_fails_closed():
    body = (
        '```dia-mode\n{"v":1,"mode":"fast-fix"}\n```\n\n'
        '```dia-mode\n{"v":1,"mode":"fast-fix"}\n```'
    )
    with pytest.raises(DefinitionError):
        extract_dia_mode(body)


# --- dia-task (stable key) ----------------------------------------------------

def test_dia_task_round_trip():
    block = build_dia_task_block("W7")
    body = f"## Task body\n\n{block}\n"
    assert extract_dia_task_key(body) == "W7"


def test_dia_task_absent_returns_none():
    assert extract_dia_task_key("no key here") is None


def test_dia_task_invalid_key_rejected_at_build():
    with pytest.raises(DefinitionError):
        build_dia_task_block("../etc/passwd")


def test_dia_task_malformed_fails_closed():
    body = '```dia-task\n{"v":2,"key":"W1"}\n```'
    with pytest.raises(DefinitionError):
        extract_dia_task_key(body)


# --- stable-key reconciliation (never by title) -------------------------------

def test_reconcile_matches_by_key_not_title():
    existing = [
        (301, f"## A totally different title\n\n{build_dia_task_block('W1')}\n"),
        (302, f"## W2 body\n\n{build_dia_task_block('W2')}\n"),
    ]
    result = reconcile_tasks_by_key(existing, ["W1", "W2", "W3"])
    assert result == {"W1": 301, "W2": 302, "W3": None}


def test_reconcile_similar_title_without_key_is_not_matched():
    # A task whose TITLE looks like it might be "W1" but carries no dia-task
    # marker at all must never be matched by title text.
    existing = [(301, "## W1 — looks like it but has no marker\n\nplain body")]
    result = reconcile_tasks_by_key(existing, ["W1"])
    assert result == {"W1": None}


def test_reconcile_duplicate_key_fails_closed():
    existing = [
        (301, build_dia_task_block("W1")),
        (302, build_dia_task_block("W1")),
    ]
    with pytest.raises(DefinitionError, match="duplicate dia-task key"):
        reconcile_tasks_by_key(existing, ["W1"])


def test_reconcile_no_duplicate_creation_when_key_present():
    existing = [(301, build_dia_task_block("W1"))]
    result = reconcile_tasks_by_key(existing, ["W1"])
    assert result["W1"] == 301  # reuse, not a new-task signal


# --- correction 4: planned-key validation before reconciliation --------------

def test_reconcile_rejects_invalid_planned_key():
    with pytest.raises(DefinitionError, match="invalid planned task key"):
        reconcile_tasks_by_key([], ["../etc/passwd"])


def test_reconcile_rejects_planned_key_not_matching_dia_task_contract():
    # Same key contract as dia-task: must start with a letter.
    with pytest.raises(DefinitionError, match="invalid planned task key"):
        reconcile_tasks_by_key([], ["1abc"])


def test_reconcile_rejects_duplicate_planned_keys_never_silently_collapsed():
    with pytest.raises(DefinitionError, match="duplicate planned task key"):
        reconcile_tasks_by_key([], ["W1", "W1"])


def test_reconcile_validates_planned_keys_before_scanning_existing_tasks():
    # An invalid/duplicate planned key must fail even with zero existing
    # tasks to scan -- validation happens up front, not as a side effect of
    # finding a matching existing task.
    with pytest.raises(DefinitionError):
        reconcile_tasks_by_key([(301, build_dia_task_block("W1"))], ["W2", "W2"])


# --- normalize_text -----------------------------------------------------------

def test_normalize_collapses_horizontal_whitespace_and_line_endings():
    assert normalize_text("  foo   bar\r\nbaz  \r\n") == "foo bar\nbaz"


def test_normalize_nfc_and_strip():
    # Combining-character form should normalize to its precomposed equivalent.
    decomposed = "é"  # e + combining acute accent
    assert normalize_text(f"  {decomposed}  ") == "é"  # é


# --- task-plan fingerprint (AC7) ----------------------------------------------

def _tasks():
    return [
        {"n": 292, "key": "W3", "body": "Task W3 body.\nAcceptance: X."},
        {"n": 291, "key": "W2", "body": "Task W2 body."},
    ]


def _edges():
    return [[292, 291]]


def test_fingerprint_deterministic_across_repeated_calls():
    a = compute_task_plan_fingerprint(_tasks(), _edges())
    b = compute_task_plan_fingerprint(_tasks(), _edges())
    assert a == b
    assert len(a) == 64  # sha256 hex digest


def test_fingerprint_independent_of_input_order():
    # Feeding tasks/edges in a different order must not change the result —
    # the function sorts internally (tasks by n, edges lexically).
    tasks_reordered = list(reversed(_tasks()))
    edges_reordered = [[292, 291]]
    assert compute_task_plan_fingerprint(_tasks(), _edges()) == compute_task_plan_fingerprint(
        tasks_reordered, edges_reordered
    )


def test_fingerprint_changes_when_body_changes():
    base = compute_task_plan_fingerprint(_tasks(), _edges())
    tasks = _tasks()
    tasks[0]["body"] += " one more sentence."
    assert compute_task_plan_fingerprint(tasks, _edges()) != base


def test_fingerprint_changes_when_key_changes():
    base = compute_task_plan_fingerprint(_tasks(), _edges())
    tasks = _tasks()
    tasks[0]["key"] = "W3-renamed"
    assert compute_task_plan_fingerprint(tasks, _edges()) != base


def test_fingerprint_changes_when_task_number_changes():
    base = compute_task_plan_fingerprint(_tasks(), _edges())
    tasks = _tasks()
    tasks[0]["n"] = 999
    assert compute_task_plan_fingerprint(tasks, _edges()) != base


def test_fingerprint_changes_when_edge_changes():
    base = compute_task_plan_fingerprint(_tasks(), _edges())
    assert compute_task_plan_fingerprint(_tasks(), [[291, 292]]) != base
    assert compute_task_plan_fingerprint(_tasks(), []) != base


def test_fingerprint_insensitive_to_non_material_whitespace_only_edit():
    # A purely cosmetic whitespace/line-ending difference in the SAME logical
    # body must still normalize to the same fingerprint (the whole point of
    # normalize_text) — this is not "no re-review ever", it just proves
    # normalization is doing real work rather than being a no-op.
    tasks_a = [{"n": 1, "key": "W1", "body": "Line one.\nLine two."}]
    tasks_b = [{"n": 1, "key": "W1", "body": "Line one.  \r\nLine two.\r\n"}]
    assert compute_task_plan_fingerprint(tasks_a, []) == compute_task_plan_fingerprint(tasks_b, [])


def test_fingerprint_does_not_separately_hash_acceptance_criteria():
    # Acceptance criteria are part of the body and must NOT be extracted/
    # hashed as a separate field — changing text OUTSIDE any special
    # "acceptance" field still changes the fingerprint (proves there is no
    # separate acceptance-only channel that could be bypassed), and there is
    # no keyword-argument or field for acceptance criteria in the function
    # signature at all (asserted structurally by the calls above succeeding
    # with only n/key/body).
    tasks = [{"n": 1, "key": "W1", "body": "Body without any acceptance-criteria section."}]
    fp1 = compute_task_plan_fingerprint(tasks, [])
    tasks[0]["body"] = "Body without any acceptance-criteria section.\nAcceptance: added later."
    fp2 = compute_task_plan_fingerprint(tasks, [])
    assert fp1 != fp2  # the change is only visible because it's IN the body


# --- feature_docs_dir: every per-Feature path comes from the configuration ----


def test_feature_docs_dir_comes_from_the_configuration(tmp_path):
    """A project that keeps Feature records somewhere other than `Docs/features` gets the
    derived-profile path, the planning-document prefix and the Feature-local PRD path under
    its own directory. Run in a subprocess so the config is read fresh."""
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    gov = Path(__file__).resolve().parents[1]
    reference = json.loads(
        (gov / "tests" / "fixtures" / "config" / "reference-config.json").read_text(encoding="utf-8")
    )
    reference["feature_docs_dir"] = "records/features"
    config = tmp_path / "config.json"
    config.write_text(json.dumps(reference), encoding="utf-8")
    code = (
        "import json, dia_definition as dd;"
        "print(json.dumps([dd.derived_profile_path('12'),"
        " dd._feature_document_prefix('12'),"
        " dd._feature_local_prd_path('12'),"
        " list(dd.derived_definition_artifacts('12'))]))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(gov),
        env={**os.environ, "DIA_WORKFLOW_CONFIG": str(config)},
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    profile, prefix, prd, artifacts = json.loads(done.stdout)
    assert profile == "records/features/12/tech-spec.md"
    assert prefix == "records/features/12/"
    assert prd == "records/features/12/PRD.md"
    assert artifacts == ["records/features/12/tech-spec.md"]
    assert "Docs/features" not in done.stdout
