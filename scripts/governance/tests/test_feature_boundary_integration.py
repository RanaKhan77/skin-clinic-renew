"""T8 (#305) — validation harness & Feature-boundary integration.

Real producer->consumer tests across the hardening modules, plus a
behavior-exercising check that validate_workflow detects a broken hardening
helper (not a keyword-presence check). Maps AC1-AC5.

Feature #443 / R1 re-pointed the second boundary to the validation pass; #798
deletes that pass (`dia_validate`), so that boundary is retired with it.
"""

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dia_definition as dd  # noqa: E402
import dia_envelope as de  # noqa: E402
import dia_implement as di  # noqa: E402
import validate_workflow as vw  # noqa: E402

SHA = "a" * 40


def _task_body(key="T1", case="ordinary"):
    return "\n\n".join([dd.build_dia_task_block(key), dd.build_dia_risk_block(case)])


# --- AC2: producer->consumer, task body -> fingerprint -> package id -> review
def test_ac2_package_id_flows_into_review_envelope():
    body = _task_body("T1")
    fp = dd.compute_task_plan_fingerprint([{"n": 1, "key": "T1", "body": body}], [])
    package_id = dd.compute_planning_package_id("a" * 40, "b" * 40, fp)
    envelope = (
        "```dia-review\n"
        '{ "v": 1, "reviewType": "planning", "subject": 305, '
        f'"reviewedRevision": "{package_id}", "verdict": "pass", "suggestions": [] }}\n'
        "```"
    )
    parsed = de.parse_dia_review(envelope)  # ChatGPT-side consumer contract
    assert parsed["reviewedRevision"] == package_id  # the exact package id round-trips




# --- AC1: validate_workflow passes and includes the hardening checks --------
def test_ac1_validate_workflow_has_no_hardening_failures():
    failures = vw.run_checks()
    assert not [f for f in failures if f.startswith("[13]")], failures


# --- AC1/AC4: validate_workflow behaviorally DETECTS a broken helper --------
def test_check13_detects_a_broken_hardening_helper(monkeypatch):
    # break dia_definition.build_dia_risk_block so it no longer refuses a case
    # outside the closed set
    monkeypatch.setattr(dd, "build_dia_risk_block", lambda case: "")
    failures = vw.run_checks()
    assert any(f.startswith("[13]") for f in failures), "check 13 must catch a broken helper"


# --- AC5: check 13 exercises T4/T6 guard paths (non-vacuously) --------------
def test_check13_detects_broken_t6_escalation_guard(monkeypatch):
    # break the T6 escalation boundary so an exhausted budget no longer escalates
    monkeypatch.setattr(di, "should_escalate", lambda count, category=None: False)
    failures = vw.run_checks()
    assert any(
        f.startswith("[13]") for f in failures
    ), "check 13 must catch a broken escalation guard"


def test_check13_detects_broken_t4_classifier(monkeypatch):
    # break the T4 RED classifier so a collection error is called behavioral-red
    monkeypatch.setattr(di, "classify_test_outcome", lambda out, code: "behavioral-red")
    failures = vw.run_checks()
    assert any(
        f.startswith("[13]") for f in failures
    ), "check 13 must catch a broken RED classifier"
