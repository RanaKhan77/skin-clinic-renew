"""W5 contract tests for the ChatGPT review playbooks (#294).

These tests extract the ACTUAL envelope examples shown in the playbook files
and drive them through the REAL W2 `dia_envelope` producer/consumer and
`dia_markers` parser — never a second competing parser, and never a copied
dictionary disconnected from the authoritative path. If a playbook's shown
envelope would be rejected by the real consumer, the test fails.

Scope: W5 owns the playbooks; the parser/selector under test is W2's, unchanged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
PLAYBOOK_DIR = ROOT / "Docs" / "governance" / "chatgpt-playbooks"

sys.path.insert(0, str(GOV_DIR))

from dia_markers import find_fenced_blocks, strict_json_loads  # noqa: E402
from dia_envelope import (  # noqa: E402
    EnvelopeError,
    GateError,
    consume_planning_decision,
    parse_dia_decision,
    parse_dia_review,
    select_authoritative_review,
    validate_decision_against_review,
)
from dia_release import assert_release_preflight  # noqa: E402 (real final-acceptance consumer)

REPO = "example-org/example-repo"
HUMAN = {"example-po"}

# command reviewType -> (filename, is_planning_gate). #443/NR-8 replaced the
# three planning playbooks with one: the requirements, the design and the task
# plan are ONE package, reviewed once and approved once.
PLAYBOOKS = {
    "planning": ("review-planning.md", True),
    "task": ("review-implementation-task.md", False),
    "discovered-bugs": ("review-discovered-bugs.md", False),
    "final-acceptance": ("final-acceptance-review.md", False),
}


def _read(name: str) -> str:
    p = PLAYBOOK_DIR / name
    assert p.is_file(), f"missing playbook: {p}"
    return p.read_text(encoding="utf-8")


def _one_block(name: str, tag: str) -> str:
    blocks = find_fenced_blocks(_read(name), tag)
    assert len(blocks) == 1, f"{name} must contain exactly one {tag!r} block, found {len(blocks)}"
    return blocks[0]


def _review_example(review_type: str) -> dict:
    return parse_dia_review("```dia-review\n" + _one_block(PLAYBOOKS[review_type][0], "dia-review") + "\n```")


def _comment(id_, body, author="chatgpt-connector", subject=289, repo=REPO,
             created="2026-07-17T00:00:00Z", updated=None):
    return {
        "id": id_, "body": body, "author_login": author,
        "issue_url": f"https://api.github.com/repos/{repo}/issues/{subject}",
        "created_at": created, "updated_at": updated or created,
    }


def _fenced(tag: str, obj: dict) -> str:
    return f"prose\n\n```{tag}\n{json.dumps(obj)}\n```"


# --- schema conformance of every playbook's shown envelope --------------------

@pytest.mark.parametrize("review_type", list(PLAYBOOKS))
def test_every_playbook_has_exactly_one_dia_review_example(review_type):
    name = PLAYBOOKS[review_type][0]
    assert len(find_fenced_blocks(_read(name), "dia-review")) == 1


@pytest.mark.parametrize("review_type", list(PLAYBOOKS))
def test_every_playbook_dia_review_example_is_accepted_by_real_parser(review_type):
    review = _review_example(review_type)  # parse_dia_review raises if non-conformant
    assert review["reviewType"] == review_type


@pytest.mark.parametrize("review_type", ["planning"])
def test_planning_playbook_decision_conforms_and_covers_review_ids(review_type):
    name = PLAYBOOKS[review_type][0]
    review = _review_example(review_type)
    decision = parse_dia_decision("```dia-decision\n" + _one_block(name, "dia-decision") + "\n```")
    validate_decision_against_review(decision, review)  # exact id coverage, disjoint -> no raise


@pytest.mark.parametrize("review_type", ["task", "discovered-bugs", "final-acceptance"])
def test_non_planning_playbook_has_no_dia_decision(review_type):
    name = PLAYBOOKS[review_type][0]
    assert find_fenced_blocks(_read(name), "dia-decision") == []


# --- malformed / duplicate / multiple-envelope rejection (real parser) -------

def test_unknown_key_in_example_is_rejected():
    obj = _review_example("planning")
    obj["extra"] = "nope"
    with pytest.raises(EnvelopeError, match="fields must be exactly"):
        parse_dia_review(_fenced("dia-review", obj))


def test_missing_key_in_example_is_rejected():
    obj = _review_example("planning")
    del obj["verdict"]
    with pytest.raises(EnvelopeError, match="fields must be exactly"):
        parse_dia_review(_fenced("dia-review", obj))


def test_duplicate_json_key_rejected():
    # Build a body with a literal duplicate key (json.dumps can't) and confirm
    # the real strict parser rejects it.
    body = ('```dia-review\n{"v":1,"v":1,"reviewType":"planning","subject":289,'
            '"reviewedRevision":"sha","verdict":"pass","suggestions":[]}\n```')
    with pytest.raises(EnvelopeError, match="not valid JSON|duplicate"):
        parse_dia_review(body)


def test_multiple_envelopes_in_one_comment_rejected():
    obj = _review_example("planning")
    two = _fenced("dia-review", obj) + "\n\n```dia-review\n" + json.dumps(obj) + "\n```"
    c = _comment(100, two, subject=obj["subject"])
    with pytest.raises(EnvelopeError, match="ambiguous"):
        select_authoritative_review([c], REPO, obj["subject"], "planning")


# --- provenance rejection via the real selector (playbook fixtures) ----------

def test_wrong_repository_rejected():
    obj = _review_example("planning")
    c = _comment(100, _fenced("dia-review", obj), repo="someone-else/other", subject=obj["subject"])
    with pytest.raises(EnvelopeError, match="provenance"):
        select_authoritative_review([c], REPO, obj["subject"], "planning")


def test_wrong_subject_rejected():
    obj = _review_example("planning")  # subject 289
    c = _comment(100, _fenced("dia-review", obj), subject=999)  # comment lives on #999
    with pytest.raises(EnvelopeError, match="provenance"):
        select_authoritative_review([c], REPO, obj["subject"], "planning")


def test_edited_timestamp_rejected():
    obj = _review_example("planning")
    c = _comment(100, _fenced("dia-review", obj), subject=obj["subject"],
                 created="2026-07-17T00:00:00Z", updated="2026-07-17T01:00:00Z")
    with pytest.raises(EnvelopeError, match="edited"):
        select_authoritative_review([c], REPO, obj["subject"], "planning")


# --- authoritative selection: no-fallback + correction + gate isolation -------

def test_older_valid_plus_newer_invalid_blocks_fallback():
    obj = _review_example("planning")
    older_valid = _comment(100, _fenced("dia-review", obj), subject=obj["subject"])
    newer_invalid = _comment(200, '```dia-review\n{not json\n```', subject=obj["subject"])
    with pytest.raises(EnvelopeError):
        select_authoritative_review([older_valid, newer_invalid], REPO, obj["subject"], "planning")


def test_older_invalid_plus_newer_valid_correction_succeeds():
    obj = _review_example("planning")
    older_invalid = _comment(100, '```dia-review\n{not json\n```', subject=obj["subject"])
    newer_valid = _comment(200, _fenced("dia-review", obj), subject=obj["subject"])
    review, comment = select_authoritative_review([older_invalid, newer_valid], REPO, obj["subject"], "planning")
    assert comment["id"] == 200
    assert review["reviewType"] == "planning"


def test_different_gate_types_do_not_contaminate_selection():
    planning = _review_example("planning")
    subject = planning["subject"]
    task = dict(_review_example("task"), subject=subject)
    comments = [
        _comment(100, _fenced("dia-review", planning), subject=subject),
        _comment(200, _fenced("dia-review", task), subject=subject),
    ]
    review, comment = select_authoritative_review(comments, REPO, subject, "planning")
    assert comment["id"] == 100 and review["reviewType"] == "planning"
    review2, comment2 = select_authoritative_review(comments, REPO, subject, "task")
    assert comment2["id"] == 200 and review2["reviewType"] == "task"


# --- dia-decision provenance via the real planning gate ----------------------

def _planning_comments(review_type, *, decision_author="example-po", review_comment_id=500,
                       decision_ref=None, decision_override=None):
    review = _review_example(review_type)
    subject = review["subject"]
    review_comment = _comment(review_comment_id, _fenced("dia-review", review), subject=subject)
    decision = decision_override or parse_dia_decision(
        "```dia-decision\n" + _one_block(PLAYBOOKS[review_type][0], "dia-decision") + "\n```"
    )
    decision = dict(decision)
    decision["reviewCommentId"] = decision_ref if decision_ref is not None else review_comment_id
    decision_comment = _comment(review_comment_id + 1, _fenced("dia-decision", decision),
                                author=decision_author, subject=subject)
    return [review_comment, decision_comment], review, subject


def test_planning_decision_happy_path_consumes():
    comments, review, subject = _planning_comments("planning")
    result = consume_planning_decision(comments, REPO, subject, "planning", review["reviewedRevision"], HUMAN)
    assert result["decision"]["decision"] == "accept"


def test_wrong_decision_author_rejected():
    comments, review, subject = _planning_comments("planning", decision_author="not-the-owner")
    with pytest.raises(GateError) as exc:
        consume_planning_decision(comments, REPO, subject, "planning", review["reviewedRevision"], HUMAN)
    assert exc.value.reason == "malformed"


def test_incorrect_review_comment_id_rejected():
    # The decision references a review comment id that does not exist.
    comments, review, subject = _planning_comments("planning", review_comment_id=500, decision_ref=999999)
    with pytest.raises(GateError) as exc:
        consume_planning_decision(comments, REPO, subject, "planning", review["reviewedRevision"], HUMAN)
    assert exc.value.reason == "missing"  # no decision references the actual review


def test_incomplete_suggestion_decision_rejected():
    # The planning review has S1,S2; a decision that omits S2 fails the
    # exact-coverage rule.
    review = _review_example("planning")
    bad = {"v": 1, "reviewCommentId": 500, "decision": "accept",
           "approvedSuggestionIds": ["S1"], "rejectedSuggestionIds": []}
    comments, review, subject = _planning_comments("planning", decision_override=bad)
    with pytest.raises(GateError) as exc:
        consume_planning_decision(comments, REPO, subject, "planning", review["reviewedRevision"], HUMAN)
    assert exc.value.reason == "malformed"


def test_overlapping_suggestion_decision_rejected():
    bad = {"v": 1, "reviewCommentId": 500, "decision": "accept",
           "approvedSuggestionIds": ["S1"], "rejectedSuggestionIds": ["S1", "S2"]}
    comments, review, subject = _planning_comments("planning", decision_override=bad)
    with pytest.raises(GateError) as exc:
        consume_planning_decision(comments, REPO, subject, "planning", review["reviewedRevision"], HUMAN)
    assert exc.value.reason == "malformed"


# --- final acceptance: bound to PR head, no dia-decision ----------------------

def test_final_acceptance_example_binds_to_pr_head_via_real_release_consumer():
    review = _review_example("final-acceptance")
    head = review["reviewedRevision"]
    pr = {"number": 296, "state": "OPEN", "is_draft": True, "merged": False,
          "head_sha": head, "base_ref": "develop", "mergeable": "MERGEABLE"}
    # real release consumer accepts the playbook's final-acceptance review bound to the head
    assert assert_release_preflight(
        pr, "success", review, "Review",
        main_branch="main", integration_branch="develop",
        feature=296, verified_revision="c0ffee12" * 5,
        changed_since_verified=["Docs/features/296/verification.md"],
    ) is None


def test_final_acceptance_stale_when_head_moves():
    from dia_release import ReleaseError
    review = _review_example("final-acceptance")
    pr = {"number": 296, "state": "OPEN", "is_draft": True, "merged": False,
          "head_sha": "different-head", "base_ref": "develop",
          "mergeable": "MERGEABLE"}
    with pytest.raises(ReleaseError, match="stale|head|revision"):
        assert_release_preflight(pr, "success", review, "Review",
                                 main_branch="main", integration_branch="develop",
                                 feature=296, verified_revision="c0ffee12" * 5,
                                 changed_since_verified=[])


# --- static: review-only, no mutation instructions ---------------------------

_MUTATION_MARKERS = [
    "dia_gh.set_status", "dia_gh.create_issue", "dia_gh.comment_on_issue",
    "dia_gh.close_issue", "dia_gh.create_draft_pr", "dia_gh.squash_merge",
    "dia_gh.mark_pr_ready", "dia_gh.set_field_by_name", "dia_gh.link_sub_issues",
    "dia_gh.link_blocked_by", "dia_gh.set_item_status", "dia_gh.replace_status_options",
]

_ALL_PLAYBOOK_DOCS = [name for name, _ in PLAYBOOKS.values()] + ["README-lean.md"]


@pytest.mark.parametrize("name", _ALL_PLAYBOOK_DOCS)
def test_playbook_contains_no_mutation_instruction(name):
    text = _read(name)
    for marker in _MUTATION_MARKERS:
        assert marker not in text, f"{name} must not instruct a mutating call {marker!r}"


@pytest.mark.parametrize("name", _ALL_PLAYBOOK_DOCS)
def test_playbook_declares_review_only_authority(name):
    normalized = " ".join(_read(name).lower().split())
    assert "review-only" in normalized or "review only" in normalized
    assert "never" in normalized and "merge" in normalized


def test_all_four_playbooks_and_readme_exist():
    for name, _ in PLAYBOOKS.values():
        assert (PLAYBOOK_DIR / name).is_file()
    assert (PLAYBOOK_DIR / "README-lean.md").is_file()


# --- #443 / R5: review boundaries and proportionality (NR-12 / NR-13) --------
#
# NR-12 is enforced by WHAT THE REVIEWER IS TOLD - a reviewer is a model
# reading a playbook, and a checklist artifact would be the very accretion
# NR-12 forbids. These are static string assertions over the playbook text and
# add no further reviewer, approval, registry, score or proof record.

PROPORTIONALITY_REL = "skills/_shared/proportionality.md"


def _norm(text: str) -> str:
    for src, dst in (("\u2019", "'"), ("\u2018", "'"), ("\u201c", '"'),
                     ("\u201d", '"'), ("\u2014", "-"), ("\u2013", "-")):
        text = text.replace(src, dst)
    return " ".join(text.lower().split())


_GOVERNING_DESIGN_RULE = (
    "Any control or mechanism this review proposes is subject to the governing "
    "design rule - it must materially reduce recurring development effort or "
    "prevent a meaningful engineering risk at proportionate cost; formal "
    "completeness is not sufficient justification."
)

_NO_DEFAULT_OPTIONAL_SUGGESTIONS = (
    "Optional suggestions are not generated by default: a review with no qualifying "
    "finding returns `verdict: pass`, `suggestions: []`."
)

# AC2 - the two review playbooks that are lifecycle phase files in their own
# right also link the shared page and carry their single operative sentence.
PLAYBOOK_OPERATIVE_SENTENCES = {
    "review-planning.md": (
        "Blocking scope limited to the four Product defects; design questions belong "
        "to the design axis; no default optional suggestions."
    ),
    "review-implementation-task.md": (
        "Verify requirement and safety correctness, and actively reject unnecessary "
        "complexity the implementation introduced; testing is risk-proportionate, "
        "not exhaustive by default."
    ),
    "final-acceptance-review.md": (
        "Assess the committed outcome, UX and required safety/correctness; do not "
        "demand unapproved governance, maturity, edge-case or scaling work."
    ),
}

_REVIEW_PLAYBOOKS = [name for name, _ in PLAYBOOKS.values()]


@pytest.mark.parametrize("name", _REVIEW_PLAYBOOKS)
def test_r5_ac3_every_review_playbook_carries_the_governing_design_rule(name):
    assert _norm(_GOVERNING_DESIGN_RULE) in _norm(_read(name)), (
        f"{name} must state the governing design rule for any control it proposes"
    )


@pytest.mark.parametrize("name", _REVIEW_PLAYBOOKS)
def test_r5_ac3_every_review_playbook_refuses_default_optional_suggestions(name):
    assert _norm(_NO_DEFAULT_OPTIONAL_SUGGESTIONS) in _norm(_read(name)), (
        f"{name} must state that a review with no qualifying finding returns "
        f"verdict: pass with an empty suggestions list"
    )


@pytest.mark.parametrize("name", sorted(PLAYBOOK_OPERATIVE_SENTENCES))
def test_r5_ac2_review_phase_playbook_links_the_shared_proportionality_page(name):
    assert PROPORTIONALITY_REL in _read(name)


@pytest.mark.parametrize("name", sorted(PLAYBOOK_OPERATIVE_SENTENCES))
def test_r5_ac2_review_phase_playbook_carries_its_operative_sentence(name):
    assert _norm(PLAYBOOK_OPERATIVE_SENTENCES[name]) in _norm(_read(name))
