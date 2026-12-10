"""#710 T8 / M7 (OBL) — external obligations by lifecycle stage.

* Y-M7-3 (AC20a): `dia_implement.open_implementation_obligations(spec_text)` is pure over
  `dia_definition.external_obligation_rows`; only an `open` obligation that blocks
  `implementation` stops the implement preflight (Preconditions step 2a, after
  `consume_planning_decision` and before preflight step 1, before any Status write or acquire).
* Y-M7-2 (AC20): Release states the `merge`/`implementation` stop and prints every stage, with
  `deployment` and `distribution` labelled "carried, not satisfied"; Verify step 5a lists every
  obligation with its stage and status.

Pure functions over fixture text and static skill text; no network, GitHub or clock.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "f710" / "r7"
sys.path.insert(0, str(GOV_DIR))

import dia_implement as di  # noqa: E402
import dia_release  # noqa: E402

HEADER = "| Id | Obligation | Owner | Evidence / status | Blocks |\n|---|---|---|---|---|\n"


def _open(text):
    fn = getattr(di, "open_implementation_obligations", None)
    assert callable(fn), "dia_implement.open_implementation_obligations does not exist (M7)"
    return fn(text)


def _spec(*rows):
    return (
        "# Spec\n\n## Estimate\n\n### Effort\n\nx\n\n### External obligations\n\n"
        + HEADER
        + "".join(rows)
        + "\n## Escalation\n\nNone.\n"
    )


def _row(ident, status, blocks, owner="Product Owner"):
    return f"| `{ident}` | An obligation | {owner} | {status} | {blocks} |\n"


def _norm(text):
    return " ".join(text.split())


def _read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Y-M7-3 — the implement preflight table
# ---------------------------------------------------------------------------


def test_y_m7_3_an_open_implementation_obligation_stops_the_preflight():
    found = _open(_spec(_row("EXT-9-1", "open", "implementation", owner="Legal")))
    assert [(r["Id"], r["Owner"], r["Evidence / status"]) for r in found] == [
        ("EXT-9-1", "Legal", "open")
    ]


@pytest.mark.parametrize(
    "row",
    [
        _row("EXT-9-1", "open", "merge"),
        _row("EXT-9-1", "open", "deployment"),
        _row("EXT-9-1", "open", "distribution"),
        _row("EXT-9-1", "open", "none"),
        _row("EXT-9-1", "met: licence approved, comment 1", "implementation"),
        _row("EXT-9-1", "`met: approved`", "`implementation`"),
    ],
)
def test_y_m7_3_every_other_row_lets_implementation_proceed(row):
    assert _open(_spec(row)) == []


def test_y_m7_3_no_table_lets_implementation_proceed():
    assert _open("# A pre-r7 spec\n\n## Rollback\n\nRevert.\n") == []
    assert _open(_spec()) == []


def test_y_m7_3_the_fixture_spec_names_exactly_its_implementation_blocker():
    text = (FIXTURES / "estimate_standard_spec.md").read_text(encoding="utf-8")
    assert [r["Id"] for r in _open(text)] == ["EXT-9001-1"]


def test_y_m7_3_the_check_is_pure_and_reads_no_estimate_value():
    text = _spec(_row("EXT-9-1", "open", "implementation"))
    assert _open(text) == _open(text)
    assert _open(text.replace("### Effort\n\nx", "### Effort\n\n| | P50 | P90 |")) == _open(text)


def test_y_m7_3_step_2a_sits_after_the_planning_gate_and_before_preflight_step_1():
    text = _norm(_read("skills", "implement", "SKILL.md"))
    gate = text.index("dia_envelope.consume_planning_decision(")
    step = text.index("2. **External obligations.**")
    preflight = text.index("### Preflight")
    assert gate < step < preflight
    body = text[step:preflight]
    assert "dia_implement.open_implementation_obligations(" in body
    assert "git show <spec_sha>:<feature_docs_dir>/<id>/tech-spec.md" in body
    assert "STOPS" in body
    assert "before any Status write" in body and "acquire" in body
    assert "every invocation" in body and "resume" in body
    stops = text[text.index("## Stop conditions") : text.index("## Resumability")]
    assert "open_implementation_obligations" in stops or "Preconditions step 2a" in stops


# ---------------------------------------------------------------------------
# Y-M7-2 — Release and Verify carry the stage
# ---------------------------------------------------------------------------


def test_y_m7_2_release_stops_on_an_unmet_merge_or_implementation_obligation():
    text = _norm(_read("skills", "release", "SKILL.md"))
    stops = text[text.index("## Stop conditions") : text.index("## Resumability")]
    assert (
        "an obligation listed in `verification.md` whose `Blocks` is `merge` or "
        "`implementation` and whose status is not `met:`"
    ) in stops
    merge = text[: text.index("### Merge (only after the gate passes)")]
    assert "dia_release.enumerate_external_obligations(" in merge


def test_y_m7_2_release_prints_every_stage_with_deployment_and_distribution_carried():
    text = _norm(_read("skills", "release", "SKILL.md"))
    summary = text[
        text.index("13. Post **one** concise closure summary") : text.index("## Outputs")
    ]
    assert "stage" in summary
    assert "`deployment` and `distribution`" in summary
    assert "carried, not satisfied" in summary


def test_y_m7_2_verify_step_5a_lists_every_obligation_with_its_stage_and_status():
    text = _norm(_read("skills", "verify", "SKILL.md"))
    step = text[text.index("7. **External obligations.**") : text.index("8. **Estimate")]
    assert "dia_definition.external_obligation_rows(" in step
    assert "dia_release.enumerate_external_obligations(" in step
    assert "Evidence / status" in step and "Blocks" in step
    assert "`implementation`" in step and "in-scope traceability gap" in step


def test_y_m7_2_release_reads_the_stage_from_the_enumerated_row():
    verification = (
        "## External obligations\n\n"
        "| Id | Obligation | Owner | Required before | Evidence / status | Blocks |\n"
        "|---|---|---|---|---|---|\n"
        "| `EXT-9-1` | A licence | PO | Merge | open | merge |\n"
        "| `EXT-9-2` | An image | Platform | Deploy | open | deployment |\n"
    )
    rows = dia_release.enumerate_external_obligations(verification, 9)
    assert [(r["Id"], r["Blocks"], r["Evidence / status"]) for r in rows] == [
        ("EXT-9-1", "merge", "open"),
        ("EXT-9-2", "deployment", "open"),
    ]
