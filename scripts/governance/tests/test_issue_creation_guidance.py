"""Issue-creation guidance in the skills and the adoption playbook (Observation 19).

The corrections are wording only: the two skills say that ``DiaGh.create_issue`` returns one
integer and tell the agent to check for an already-created issue before retrying, and the
adoption playbook names the three labels and requires authorization before creating one.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SKILLS = ROOT / "skills"
PLAYBOOK = ROOT / "Docs" / "governance" / "adoption-playbook.md"


def _flat(path: Path) -> str:
    """File text with every whitespace run collapsed, so hard-wrapped prose still matches."""
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


def test_create_issue_really_returns_one_integer():
    """The wording is true: ``DiaGh.create_issue`` is annotated ``-> int`` and returns an int."""
    tree = ast.parse((ROOT / "scripts" / "governance" / "dia_gh.py").read_text(encoding="utf-8"))
    method = next(
        n
        for c in ast.walk(tree)
        if isinstance(c, ast.ClassDef) and c.name == "DiaGh"
        for n in c.body
        if isinstance(n, ast.FunctionDef) and n.name == "create_issue"
    )
    assert ast.unparse(method.returns) == "int"
    # the documented call form `create_issue(title, body=..., labels=[...])` matches the signature
    params = [a.arg for a in method.args.args]
    assert params[:2] == ["self", "title"] and {"body", "labels"} <= set(params)
    assert any(
        isinstance(n, ast.Return) and "int(" in ast.unparse(n.value) for n in ast.walk(method)
    )


def test_both_skills_state_the_call_and_its_single_integer_return():
    for skill in ("feature-define", "task-plan"):
        text = _flat(SKILLS / skill / "SKILL.md")
        assert "DiaGh.from_config().create_issue(...)" in text, skill
        assert "one integer issue number" in text, skill


def test_feature_define_checks_exact_title_and_context_and_stops_on_several_candidates():
    text = _flat(SKILLS / "feature-define" / "SKILL.md")
    assert "fails or its outcome is ambiguous" in text
    assert (
        'gh issue list --state all --search "<title>" --json number,title,body,labels,createdAt'
        in text
    )
    assert "before retrying" in text
    assert "title matches the exact title and its body and labels match the Feature" in text
    assert "If more than one issue is a candidate, stop for reconciliation" in text
    assert "do not pick one, and do not create another" in text
    assert "Never create a second issue for the same Feature" in text


def test_task_plan_reuses_its_existing_key_reconciliation_before_retrying():
    """No new mechanism: the retry check is the step 2 reconciliation the skill already has."""
    text = _flat(SKILLS / "task-plan" / "SKILL.md")
    assert "fails or its outcome is ambiguous" in text
    assert "repeat the step 2 key reconciliation against the live issues" in text
    assert "match by the stable key, never by title" in text
    assert "stop on a duplicate key" in text
    assert "reconcile_tasks_by_key" in text  # the existing step 2 check, unchanged


def test_playbook_names_the_three_labels_and_requires_authorization_to_create_one():
    text = _flat(PLAYBOOK)
    for label in ("`governance`", "`enhancement`", "`implementation-task`"):
        assert label in text, label
    assert "gh label list" in text
    assert "could not add label" in text
    assert "create it only with the PO's explicit authorization" in text
    assert "do not create labels on your own" in text


def test_playbook_records_the_plain_text_request_limitation_without_a_new_mechanism():
    text = _flat(PLAYBOOK)
    assert "Known limitation: a plain-text request" in text
    assert "instruction-compliance limitation shared with DIA" in text
    assert "this package adds none" in text


def test_skill_invocation_settings_are_unchanged():
    for name in (
        "feature-define",
        "tech-spec",
        "task-plan",
        "implement",
        "verify",
        "release",
        "feature-status",
    ):
        frontmatter = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8").split("\n---", 1)[0]
        assert "disable-model-invocation: true" in frontmatter, name
