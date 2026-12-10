"""Non-vacuity tests for validate_workflow.py (W6 / #295, spec §13.4).

The validator runs against the REAL repository inputs. Each guard is proven
non-vacuous by transiently reintroducing a representative defect (via a
reversible file edit or an attribute monkeypatch) and confirming the matching
`[n]` failure appears — then the state is restored. The happy-path test proves
the real repository currently satisfies every invariant.
"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path

GOV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_config  # noqa: E402
import install_skills as inst  # noqa: E402
import validate_workflow as vw  # noqa: E402


@contextmanager
def temp_text(path: Path, new_text: str):
    """Reversibly replace a file's text for the duration of the block."""
    original = path.read_text(encoding="utf-8")
    path.write_text(new_text, encoding="utf-8", newline="\n")
    try:
        yield
    finally:
        path.write_text(original, encoding="utf-8", newline="\n")


def _codes(failures: list[str]) -> set[str]:
    import re

    return {m.group(0) for f in failures for m in [re.match(r"\[[\w/]+\]", f)] if m}


def test_happy_path_real_repo_passes():
    assert vw.run_checks() == []


def test_guard1_catalogue_size(monkeypatch):
    monkeypatch.setattr(inst, "SKILLS", vw.SEVEN_LEAN[:-1])
    assert "[1]" in _codes(vw.run_checks())


def test_guard2_disable_model_invocation():
    skill = vw.SKILLS_DIR / "verify" / "SKILL.md"
    broken = skill.read_text(encoding="utf-8").replace(
        "disable-model-invocation: true", "disable-model-invocation: false"
    )
    with temp_text(skill, broken):
        assert "[2]" in _codes(vw.run_checks())


def test_guard3_shared_procedure_installed(monkeypatch):
    monkeypatch.setattr(inst, "SKILLS", vw.SEVEN_LEAN + ["apply-review"])
    assert "[3]" in _codes(vw.run_checks())


def test_guard4_statuses(monkeypatch, tmp_path):
    bad = tmp_path / "cfg.json"
    bad.write_text('{"statuses": ["Backlog","Done"], "merge_method": "squash"}', encoding="utf-8")
    monkeypatch.setattr(vw, "CONFIG_PATH", bad)
    assert "[4]" in _codes(vw.run_checks())


def test_guard5_merge_method(monkeypatch, tmp_path):
    import json

    good = json.loads((GOV_DIR / "dia-workflow-config.json").read_text(encoding="utf-8"))
    good["merge_method"] = "merge"
    bad = tmp_path / "cfg.json"
    bad.write_text(json.dumps(good), encoding="utf-8")
    monkeypatch.setattr(vw, "CONFIG_PATH", bad)
    assert "[5]" in _codes(vw.run_checks())


def test_guard6_no_main_guard(monkeypatch, tmp_path):
    stub = tmp_path / "dia_gh_stub.py"
    stub.write_text("def create_draft_pr(): pass\ndef squash_merge(): pass\n", encoding="utf-8")
    monkeypatch.setattr(vw, "DIA_GH_PATH", stub)
    assert "[6]" in _codes(vw.run_checks())


def test_guard7_generic_set_status_skill_installed(monkeypatch):
    # A generic set-status command must never be part of the installed surface.
    monkeypatch.setattr(inst, "SKILLS", vw.SEVEN_LEAN + ["set-status"])
    assert "[7]" in _codes(vw.run_checks())


def test_guard7_generic_set_status_command_in_a_trigger():
    # A skill whose Trigger exposes a generic "Set status of #N" command trips [7].
    skill = vw.SKILLS_DIR / "feature-status" / "SKILL.md"
    text = skill.read_text(encoding="utf-8")
    injected = text.replace("## Trigger", "## Trigger\n\nSet status of #N to any value.\n", 1)
    assert injected != text, "expected a ## Trigger section to inject into"
    with temp_text(skill, injected):
        assert "[7]" in _codes(vw.run_checks())


def test_guard8_unapproved_status_mutator(monkeypatch):
    # Drop `implement` from the approved set: it genuinely contains
    # dia_gh.set_status, so the guard must now flag it.
    monkeypatch.setattr(vw, "APPROVED_STATUS_MUTATORS", {"release"})
    assert "[8]" in _codes(vw.run_checks())


def test_guard9_feature_status_mutation_free():
    skill = vw.SKILLS_DIR / "feature-status" / "SKILL.md"
    injected = (
        skill.read_text(encoding="utf-8")
        + "\n\nThen call dia_gh.set_status(n, 'Review', 'Done').\n"
    )
    with temp_text(skill, injected):
        assert "[9]" in _codes(vw.run_checks())


def test_guard9_playbook_mutation_free():
    pb = vw.PLAYBOOK_DIR / "README-lean.md"
    injected = pb.read_text(encoding="utf-8") + "\n\nChatGPT then runs dia_gh.squash_merge(pr).\n"
    with temp_text(pb, injected):
        assert "[9]" in _codes(vw.run_checks())


def test_guard10_template_set():
    skill = vw.SKILLS_DIR / "verify" / "SKILL.md"
    injected = (
        skill.read_text(encoding="utf-8")
        + "\n\nSee Docs/templates/feature-plan.md for the old format.\n"
    )
    with temp_text(skill, injected):
        assert "[10]" in _codes(vw.run_checks())


def test_guard11_old_adapter_consumed():
    stale = vw.CLAUDE_ADAPTERS / "grill-me-doc"
    stale.mkdir(parents=True, exist_ok=False)
    try:
        (stale / "SKILL.md").write_text("stale", encoding="utf-8")
        assert "[11]" in _codes(vw.run_checks())
    finally:
        import shutil

        shutil.rmtree(stale)


def test_guard12_a_stray_skill_source_fails():
    """#798: `skills/` holds exactly the seven lean skills and `_shared`; a retired or
    stray skill source directory fails check 12."""
    stray = vw.SKILLS_DIR / "stray-old-skill"
    stray.mkdir(parents=True, exist_ok=False)
    try:
        (stray / "SKILL.md").write_text("stray", encoding="utf-8")
        assert "[12]" in _codes(vw.run_checks())
    finally:
        import shutil

        shutil.rmtree(stray)


def test_guard14_an_unresolvable_invariant_citation_on_a_live_skill():
    """Check 14 is now the live invariant-reference check that replaced the
    canonical-document audit wiring (#443, NR-10). A skill citing an `inv#N`
    that is not DEFINED in the configured invariants document fails it, and therefore CI."""
    skill = vw.SKILLS_DIR / "verify" / "SKILL.md"
    text = skill.read_text(encoding="utf-8")
    with temp_text(skill, text + "\n<!-- upholds inv#NOPE-999 -->\n"):
        failures = vw.run_checks()
    assert "[14]" in _codes(failures)
    assert any("inv#NOPE-999" in f for f in failures), failures


def test_guard14_the_inv_n_placeholder_is_not_treated_as_a_citation():
    """`inv#N` is the documented placeholder the instructions use when they
    talk about citing an invariant in general. It is not a citation and must
    not fail the check - while a real bad id that merely STARTS with it still
    does."""
    assert vw.validate_invariant_refs(["cite the applicable inv#N"],
                                      vw._read(vw.ROOT / dia_config.section("canonical_documents")["invariants_path"])).ok is False
    skill = vw.SKILLS_DIR / "verify" / "SKILL.md"
    with temp_text(skill, skill.read_text(encoding="utf-8") + "\napplicable `inv#N`\n"):
        assert "[14]" not in _codes(vw.run_checks())


def test_guard14_the_retired_audit_wiring_is_not_reintroduced():
    """The audit wiring check is gone and nothing imports the deleted module.
    Naming it in the relocation comment is deliberate and stays allowed — the
    ban is on executable wiring, not on recording where the code came from."""
    src = (vw.GOV_DIR / "validate_workflow.py").read_text(encoding="utf-8")
    for retired in ("_check_canonical_doc_wiring", "CANON_WIRED_SKILLS",
                    "CANON_REFERENCE_TOKENS", "import dia_canon_audit"):
        assert retired not in src, retired
    assert not hasattr(vw, "_check_canonical_doc_wiring")


def test_main_returns_zero_on_real_repo(capsys):
    assert vw.main() == 0
    assert "PASSED" in capsys.readouterr().out
