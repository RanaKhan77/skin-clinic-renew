"""The human planning-review guide stays true to the real envelope consumer.

The examples shown in `planning-review-guide.md` are extracted and driven through the real
`dia_envelope` parser and planning gate, so a guide that shows an envelope the engine would
reject, or that misdescribes the gate, fails here.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
PLAYBOOKS = ROOT / "Docs" / "governance" / "chatgpt-playbooks"
GUIDE = PLAYBOOKS / "planning-review-guide.md"

sys.path.insert(0, str(GOV_DIR))

from dia_envelope import (  # noqa: E402
    GateError,
    consume_planning_decision,
    parse_dia_decision,
    parse_dia_review,
    validate_decision_against_review,
)

REPO = "example-org/example-repo"
OWNER = {"example-po"}


def _text() -> str:
    return GUIDE.read_text(encoding="utf-8").replace("\r\n", "\n")


def _flat() -> str:
    return re.sub(r"\s+", " ", _text())


def _text_blocks() -> list[str]:
    """The four-backtick `text` blocks of the guide (they contain inner fences)."""
    return re.findall(r"````text\n(.*?)\n````", _text(), re.S)


def _block_with(marker: str) -> str:
    hits = [b for b in _text_blocks() if marker in b]
    assert len(hits) == 1, f"expected exactly one example containing {marker!r}, found {len(hits)}"
    return hits[0]


def _comment(id_: int, body: str, author: str, subject: int = 9) -> dict:
    return {
        "id": id_,
        "body": body,
        "author_login": author,
        "issue_url": f"https://api.github.com/repos/{REPO}/issues/{subject}",
        "created_at": "2026-11-12T00:00:00Z",
        "updated_at": "2026-11-12T00:00:00Z",
    }


def _review() -> dict:
    return parse_dia_review(_block_with("```dia-review"))


def _decision() -> dict:
    return parse_dia_decision(_block_with("```dia-decision"))


def _comments() -> list[dict]:
    decision = _decision()
    return [
        _comment(decision["reviewCommentId"], _block_with("```dia-review"), "chatgpt-connector"),
        _comment(decision["reviewCommentId"] + 1, _block_with("```dia-decision"), "example-po"),
    ]


def test_the_guide_exists_and_names_its_authoritative_sources():
    flat = _flat()
    for source in ("review-planning.md", "README-lean.md", "dia_envelope.py"):
        assert source in flat, source
    assert "ChatGPT never posts, decides or merges" in flat


def test_the_shown_review_is_accepted_by_the_real_parser_and_binds_a_package_id():
    review = _review()
    assert review["reviewType"] == "planning"
    assert re.fullmatch(r"[0-9a-f]{64}", review["reviewedRevision"])


def test_the_shown_decision_is_accepted_and_reconciles_every_suggestion_id():
    review, decision = _review(), _decision()
    validate_decision_against_review(decision, review)  # exact coverage, disjoint
    assert {s["id"] for s in review["suggestions"]} == set(decision["approvedSuggestionIds"]) | set(
        decision["rejectedSuggestionIds"]
    )
    assert set(decision["approvedSuggestionIds"]) and set(decision["rejectedSuggestionIds"])


def test_the_shown_pair_clears_the_real_planning_gate_for_the_bound_package():
    review = _review()
    result = consume_planning_decision(
        _comments(), REPO, 9, "planning", review["reviewedRevision"], OWNER
    )
    assert result["decision"]["decision"] == "accept"


def test_a_changed_package_is_stale_and_needs_a_fresh_review():
    with pytest.raises(GateError) as err:
        consume_planning_decision(_comments(), REPO, 9, "planning", "f" * 64, OWNER)
    assert err.value.reason == "stale"
    flat = _flat()
    assert "fresh review and a fresh decision" in flat and "`stale`" in flat


def test_the_decision_must_come_from_a_human_owner():
    comments = _comments()
    comments[1]["author_login"] = "chatgpt-connector"
    with pytest.raises(GateError):
        consume_planning_decision(comments, REPO, 9, "planning", _review()["reviewedRevision"], OWNER)


def test_the_gate_does_not_read_the_verdict_so_a_pass_is_not_the_approval():
    """The guide says the verdict is only a recommendation; the engine really ignores it."""
    review = _review()
    assert review["verdict"] == "changes-requested"  # the example is not a pass
    consume_planning_decision(_comments(), REPO, 9, "planning", review["reviewedRevision"], OWNER)
    flat = _flat()
    assert "A ChatGPT `pass` verdict does not replace this decision" in flat
    assert "A blocking suggestion is never to be accepted past" in flat
    assert "applies no suggestion itself" in flat
    assert "The planning gate does not read it" in flat


def test_the_request_template_gives_chatgpt_the_package_id_and_the_closed_schema():
    template = _block_with("Review planning for #<N>")
    for needle in (
        "reviewedRevision",
        "<package-id>",
        "review-only independent reviewer",
        "PLAYBOOK",
        "SHARED CONTRACT",
        '"reviewType": "planning"',
        '"suggestions"',
        "ONE comment",
    ):
        assert needle in template, needle


def test_the_request_names_the_only_valid_verdicts_and_the_recovery_from_an_invalid_review():
    template = _block_with("Review planning for #<N>")
    assert "exactly one of the three strings pass, changes-requested or blocked" in template
    assert "such as approved" in template
    flat = _flat()
    assert "if a review is invalid" in flat and "the newest valid review is the one that counts" in flat


def test_an_invalid_verdict_is_rejected_and_a_newer_valid_review_supersedes_it():
    """The guide's recovery advice is true: 'approved' is malformed, a newer valid review wins."""
    review_comment = _block_with("```dia-review")
    bad = review_comment.replace('"verdict": "changes-requested"', '"verdict": "approved"')
    assert bad != review_comment
    with pytest.raises(Exception):
        parse_dia_review(bad)
    decision = _decision()
    good_id = decision["reviewCommentId"]
    comments = [
        _comment(good_id - 5, bad, "chatgpt-connector"),
        _comment(good_id, review_comment, "chatgpt-connector"),
        _comment(good_id + 1, _block_with("```dia-decision"), "example-po"),
    ]
    result = consume_planning_decision(
        comments, REPO, 9, "planning", _review()["reviewedRevision"], OWNER
    )
    assert result["review_comment_id"] == good_id


def test_the_collection_and_posting_commands_are_shown():
    text = _text()
    for needle in (
        "review-planning.md",
        "README-lean.md",
        "PRD.md",
        "tech-spec.md",
        "/sub_issues",
        "/dependencies/blocked_by",
        "gh issue comment <N> -R <owner/repo> --body-file review_reply.md",
        "gh issue comment <N> -R <owner/repo> --body-file decision.md",
        "gh api repos/<owner/repo>/issues/<N>/comments",
        "Status of #<N>",
    ):
        assert needle in text, needle
    assert "do not edit, reformat or trim it" in _flat()


def test_the_guide_adds_no_automation_or_mutating_engine_calls():
    text = _text()
    assert "dia_gh." not in text
    assert "```python" not in text and ".py " not in text.replace("dia_envelope.py", "")


@pytest.mark.parametrize("name", ["review-planning.md", "README-lean.md"])
def test_the_existing_planning_docs_point_to_the_guide(name):
    assert "planning-review-guide.md" in (PLAYBOOKS / name).read_text(encoding="utf-8")


def test_the_readme_lists_the_guide():
    assert "planning-review-guide.md" in (ROOT / "README.md").read_text(encoding="utf-8")
