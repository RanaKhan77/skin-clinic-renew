"""Focused W2 tests for dia_envelope.py (#291): dia-review/dia-decision strict
validation, provenance, newest-authoritative-no-fallback selection, and the
consume_planning_decision gate (spec §5-§7; AC3-AC7, AC19)."""

from __future__ import annotations

import pytest

from dia_envelope import (
    EnvelopeError,
    GateError,
    consume_planning_decision,
    parse_dia_decision,
    parse_dia_review,
    select_authoritative_decision,
    select_authoritative_review,
    validate_decision_against_review,
)

REPO = "example-org/example-repo"
SUBJECT = 291
HUMAN = {"example-po"}


def _url(subject=SUBJECT, repo=REPO):
    return f"https://api.github.com/repos/{repo}/issues/{subject}"


def _review_block(review_type="planning", subject=SUBJECT, revision="sha-1", verdict="pass", suggestions=None):
    import json
    payload = {
        "v": 1, "reviewType": review_type, "subject": subject, "reviewedRevision": revision,
        "verdict": verdict, "suggestions": suggestions or [],
    }
    return f"```dia-review\n{json.dumps(payload)}\n```"


def _decision_block(review_comment_id, decision="accept", approved=None, rejected=None):
    import json
    payload = {
        "v": 1, "reviewCommentId": review_comment_id, "decision": decision,
        "approvedSuggestionIds": approved or [], "rejectedSuggestionIds": rejected or [],
    }
    return f"```dia-decision\n{json.dumps(payload)}\n```"


def _comment(id_, body, author="chatgpt-connector", created="2026-07-17T00:00:00Z", updated=None, subject=SUBJECT, repo=REPO):
    return {
        "id": id_, "body": body, "author_login": author,
        "issue_url": _url(subject, repo), "created_at": created, "updated_at": updated or created,
    }


# --- parse_dia_review strict validation --------------------------------------

def test_parse_dia_review_happy_path():
    body = _review_block(suggestions=[{"id": "S1", "classification": "optional"}])
    review = parse_dia_review(body)
    assert review["reviewType"] == "planning"
    assert review["suggestions"][0]["id"] == "S1"


def test_parse_dia_review_absent_returns_none():
    assert parse_dia_review("just prose") is None


@pytest.mark.parametrize("mutate,match", [
    (lambda p: p.update(v=2), "unsupported v"),
    (lambda p: p.update(reviewType="bogus"), "invalid reviewType"),
    (lambda p: p.update(subject="291"), "subject must be"),
    (lambda p: p.update(reviewedRevision=""), "reviewedRevision"),
    (lambda p: p.update(verdict="ok"), "invalid verdict"),
])
def test_parse_dia_review_rejects_invalid_fields(mutate, match):
    import json
    payload = {"v": 1, "reviewType": "planning", "subject": SUBJECT, "reviewedRevision": "sha",
               "verdict": "pass", "suggestions": []}
    mutate(payload)
    body = f"```dia-review\n{json.dumps(payload)}\n```"
    with pytest.raises(EnvelopeError, match=match):
        parse_dia_review(body)


def test_parse_dia_review_rejects_missing_field():
    body = '```dia-review\n{"v":1,"reviewType":"planning","subject":291,"verdict":"pass","suggestions":[]}\n```'
    with pytest.raises(EnvelopeError, match="fields must be exactly"):
        parse_dia_review(body)


def test_parse_dia_review_rejects_unknown_field():
    import json
    payload = {"v": 1, "reviewType": "planning", "subject": SUBJECT, "reviewedRevision": "sha",
               "verdict": "pass", "suggestions": [], "extra": "nope"}
    body = f"```dia-review\n{json.dumps(payload)}\n```"
    with pytest.raises(EnvelopeError, match="fields must be exactly"):
        parse_dia_review(body)


def test_parse_dia_review_rejects_duplicate_suggestion_id():
    body = _review_block(suggestions=[
        {"id": "S1", "classification": "optional"}, {"id": "S1", "classification": "blocking"},
    ])
    with pytest.raises(EnvelopeError, match="duplicate suggestion id"):
        parse_dia_review(body)


def test_parse_dia_review_rejects_invalid_suggestion_id_shape():
    body = _review_block(suggestions=[{"id": "one", "classification": "optional"}])
    with pytest.raises(EnvelopeError, match="invalid suggestion id"):
        parse_dia_review(body)


def test_parse_dia_review_rejects_invalid_classification():
    body = _review_block(suggestions=[{"id": "S1", "classification": "nice-to-have"}])
    with pytest.raises(EnvelopeError, match="invalid classification"):
        parse_dia_review(body)


# --- parse_dia_decision strict validation ------------------------------------

def test_parse_dia_decision_happy_path():
    body = _decision_block(123, approved=["S1"])
    decision = parse_dia_decision(body)
    assert decision["decision"] == "accept"
    assert decision["approvedSuggestionIds"] == ["S1"]


def test_parse_dia_decision_rejects_invalid_decision_value():
    import json
    payload = {"v": 1, "reviewCommentId": 1, "decision": "approve",
               "approvedSuggestionIds": [], "rejectedSuggestionIds": []}
    body = f"```dia-decision\n{json.dumps(payload)}\n```"
    with pytest.raises(EnvelopeError, match="invalid decision"):
        parse_dia_decision(body)


def test_parse_dia_decision_rejects_bad_id_shape():
    body = _decision_block(1, approved=["not-an-id"])
    with pytest.raises(EnvelopeError, match="invalid suggestion id"):
        parse_dia_decision(body)


# --- decision-vs-review id cross-check (§5, AC6) -----------------------------

def test_validate_decision_matches_exact_id_set():
    review = parse_dia_review(_review_block(suggestions=[
        {"id": "S1", "classification": "optional"}, {"id": "S2", "classification": "blocking"},
    ]))
    decision = parse_dia_decision(_decision_block(1, approved=["S1"], rejected=["S2"]))
    validate_decision_against_review(decision, review)  # no raise


def test_validate_decision_rejects_unknown_id():
    review = parse_dia_review(_review_block(suggestions=[{"id": "S1", "classification": "optional"}]))
    decision = parse_dia_decision(_decision_block(1, approved=["S1", "S9"]))
    with pytest.raises(EnvelopeError, match="unknown"):
        validate_decision_against_review(decision, review)


def test_validate_decision_rejects_missing_id():
    review = parse_dia_review(_review_block(suggestions=[
        {"id": "S1", "classification": "optional"}, {"id": "S2", "classification": "optional"},
    ]))
    decision = parse_dia_decision(_decision_block(1, approved=["S1"]))  # S2 unaccounted for
    with pytest.raises(EnvelopeError, match="missing"):
        validate_decision_against_review(decision, review)


def test_validate_decision_rejects_overlap():
    review = parse_dia_review(_review_block(suggestions=[{"id": "S1", "classification": "optional"}]))
    decision = parse_dia_decision(_decision_block(1, approved=["S1"], rejected=["S1"]))
    with pytest.raises(EnvelopeError, match="overlap"):
        validate_decision_against_review(decision, review)


def test_validate_decision_empty_review_empty_accept_is_valid():
    review = parse_dia_review(_review_block(suggestions=[]))
    decision = parse_dia_decision(_decision_block(1, decision="accept"))
    validate_decision_against_review(decision, review)  # no raise


# --- provenance & newest-authoritative selection (§6, AC19) ------------------

def test_select_review_prefers_newest_matching_type():
    older = _comment(100, _review_block(review_type="planning", revision="sha-old"))
    newer = _comment(200, _review_block(review_type="planning", revision="sha-new"))
    review, comment = select_authoritative_review([older, newer], REPO, SUBJECT, "planning")
    assert review["reviewedRevision"] == "sha-new"
    assert comment["id"] == 200


def test_select_review_ignores_wrong_type():
    planning = _comment(100, _review_block(review_type="planning"))
    task = _comment(200, _review_block(review_type="task"))
    review, comment = select_authoritative_review([planning, task], REPO, SUBJECT, "planning")
    assert comment["id"] == 100


def test_select_review_missing_raises_gateerror():
    with pytest.raises(GateError) as exc:
        select_authoritative_review([], REPO, SUBJECT, "planning")
    assert exc.value.reason == "missing"


def test_select_review_wrong_repository_fails_closed_not_silently_excluded():
    # Corrected behaviour: a comment that DECLARES reviewType=="planning" (so we
    # cannot rule out it was meant for our gate) but fails provenance must
    # fail closed (EnvelopeError), never be silently treated as "missing".
    wrong_repo = _comment(100, _review_block(), repo="someone-else/other-repo")
    with pytest.raises(EnvelopeError, match="provenance"):
        select_authoritative_review([wrong_repo], REPO, SUBJECT, "planning")


def test_select_review_wrong_subject_fails_closed_not_silently_excluded():
    wrong_subject = _comment(100, _review_block(subject=999), subject=999)
    with pytest.raises(EnvelopeError, match="provenance"):
        select_authoritative_review([wrong_subject], REPO, SUBJECT, "planning")


def test_select_review_truly_unrelated_comment_is_missing_not_error():
    # A comment with NO dia-review marker at all is simply irrelevant --
    # this is the genuine "missing" case, distinct from a marker-bearing
    # comment that fails provenance.
    with pytest.raises(GateError) as exc:
        select_authoritative_review([_comment(1, "just prose, no marker")], REPO, SUBJECT, "planning")
    assert exc.value.reason == "missing"


def test_select_review_newest_malformed_fails_closed_no_fallback_to_older_valid():
    older_valid = _comment(100, _review_block(review_type="planning", revision="sha-old"))
    # newest candidate claims reviewType=prd (loosely) but is missing a required field
    newer_malformed = _comment(200, '```dia-review\n{"v":1,"reviewType":"planning","subject":291}\n```')
    with pytest.raises(EnvelopeError):
        select_authoritative_review([older_valid, newer_malformed], REPO, SUBJECT, "planning")


def test_select_review_newest_edited_fails_closed():
    edited = _comment(100, _review_block(), created="2026-07-17T00:00:00Z", updated="2026-07-17T01:00:00Z")
    with pytest.raises(EnvelopeError, match="edited"):
        select_authoritative_review([edited], REPO, SUBJECT, "planning")


def test_select_review_ambiguous_two_blocks_in_newest_fails_closed():
    ambiguous_body = _review_block(review_type="planning") + "\n\n" + _review_block(review_type="planning", revision="other")
    ambiguous = _comment(100, ambiguous_body)
    with pytest.raises(EnvelopeError, match="ambiguous"):
        select_authoritative_review([ambiguous], REPO, SUBJECT, "planning")


# --- correction 2: genuine no-fallback adversarial suite ---------------------
# Each of these has a genuinely VALID older same-type review, and a newer
# comment broken in a distinct way. In every case the call must raise
# EnvelopeError (never silently return the older valid one).

def test_no_fallback_older_valid_plus_newer_syntactically_invalid_json():
    older_valid = _comment(100, _review_block(review_type="planning", revision="sha-old"))
    newer_broken = _comment(200, '```dia-review\n{this is not json at all\n```')
    with pytest.raises(EnvelopeError, match="cannot be safely ruled out"):
        select_authoritative_review([older_valid, newer_broken], REPO, SUBJECT, "planning")


def test_no_fallback_older_valid_plus_newer_duplicate_key_marker():
    older_valid = _comment(100, _review_block(review_type="planning", revision="sha-old"))
    dup_key_body = (
        '```dia-review\n{"v":1,"v":1,"reviewType":"planning","subject":291,'
        '"reviewedRevision":"sha-new","verdict":"pass","suggestions":[]}\n```'
    )
    newer_broken = _comment(200, dup_key_body)
    with pytest.raises(EnvelopeError, match="cannot be safely ruled out"):
        select_authoritative_review([older_valid, newer_broken], REPO, SUBJECT, "planning")


def test_no_fallback_older_valid_plus_newer_provenance_invalid():
    older_valid = _comment(100, _review_block(review_type="planning", revision="sha-old"))
    newer_wrong_repo = _comment(200, _review_block(review_type="planning", revision="sha-new"), repo="someone-else/x")
    with pytest.raises(EnvelopeError, match="provenance"):
        select_authoritative_review([older_valid, newer_wrong_repo], REPO, SUBJECT, "planning")


def test_no_fallback_older_valid_plus_newer_edited():
    older_valid = _comment(100, _review_block(review_type="planning", revision="sha-old"))
    newer_edited = _comment(
        200, _review_block(review_type="planning", revision="sha-new"),
        created="2026-07-17T00:00:00Z", updated="2026-07-17T02:00:00Z",
    )
    with pytest.raises(EnvelopeError, match="edited"):
        select_authoritative_review([older_valid, newer_edited], REPO, SUBJECT, "planning")


def test_no_fallback_older_valid_plus_newer_ambiguous_two_blocks():
    older_valid = _comment(100, _review_block(review_type="planning", revision="sha-old"))
    ambiguous_body = _review_block(review_type="planning") + "\n\n" + _review_block(review_type="planning", revision="x")
    newer_ambiguous = _comment(200, ambiguous_body)
    with pytest.raises(EnvelopeError, match="ambiguous"):
        select_authoritative_review([older_valid, newer_ambiguous], REPO, SUBJECT, "planning")


def test_no_fallback_decision_older_valid_plus_newer_syntactically_invalid_json():
    older_valid = _comment(100, _decision_block(500, decision="accept"), author="example-po")
    newer_broken = _comment(200, '```dia-decision\n{not json\n```', author="example-po")
    with pytest.raises(EnvelopeError, match="cannot be safely ruled out"):
        select_authoritative_decision([older_valid, newer_broken], REPO, SUBJECT, 500, HUMAN)


def test_no_fallback_decision_older_valid_plus_newer_duplicate_key():
    older_valid = _comment(100, _decision_block(500, decision="accept"), author="example-po")
    dup_key_body = (
        '```dia-decision\n{"v":1,"reviewCommentId":500,"reviewCommentId":500,"decision":"accept",'
        '"approvedSuggestionIds":[],"rejectedSuggestionIds":[]}\n```'
    )
    newer_broken = _comment(200, dup_key_body, author="example-po")
    with pytest.raises(EnvelopeError, match="cannot be safely ruled out"):
        select_authoritative_decision([older_valid, newer_broken], REPO, SUBJECT, 500, HUMAN)


def test_no_fallback_decision_older_valid_plus_newer_provenance_invalid():
    older_valid = _comment(100, _decision_block(500, decision="accept"), author="example-po")
    newer_wrong_repo = _comment(200, _decision_block(500, decision="reject"), author="example-po", repo="x/y")
    with pytest.raises(EnvelopeError, match="provenance"):
        select_authoritative_decision([older_valid, newer_wrong_repo], REPO, SUBJECT, 500, HUMAN)


# --- append-only self-correction: examine the COMPLETE stream, decide on the
# LAST relevant item (not the first invalid one encountered). Scenarios
# A/B/C: an older INVALID same-gate item is superseded by a later VALID one.
# Scenario D: an older VALID item is NOT enough to save a later INVALID one
# (still fails closed — no fallback either direction).

# A. older malformed JSON -> newer valid same-gate = newer valid selected.

def test_A_review_older_malformed_json_then_newer_valid_selects_newer():
    older_malformed = _comment(100, '```dia-review\n{this is not json at all\n```')
    newer_valid = _comment(200, _review_block(review_type="planning", revision="sha-new"))
    review, comment = select_authoritative_review([older_malformed, newer_valid], REPO, SUBJECT, "planning")
    assert review["reviewedRevision"] == "sha-new"
    assert comment["id"] == 200


def test_A_decision_older_malformed_json_then_newer_valid_selects_newer():
    older_malformed = _comment(100, '```dia-decision\n{not json\n```', author="example-po")
    newer_valid = _comment(200, _decision_block(500, decision="accept"), author="example-po")
    decision, comment = select_authoritative_decision(
        [older_malformed, newer_valid], REPO, SUBJECT, 500, HUMAN,
    )
    assert decision["decision"] == "accept"
    assert comment["id"] == 200


# B. older ambiguous marker -> newer valid same-gate = newer valid selected.

def test_B_review_older_ambiguous_then_newer_valid_selects_newer():
    ambiguous_body = _review_block(review_type="planning") + "\n\n" + _review_block(review_type="planning", revision="x")
    older_ambiguous = _comment(100, ambiguous_body)
    newer_valid = _comment(200, _review_block(review_type="planning", revision="sha-new"))
    review, comment = select_authoritative_review([older_ambiguous, newer_valid], REPO, SUBJECT, "planning")
    assert review["reviewedRevision"] == "sha-new"
    assert comment["id"] == 200


def test_B_decision_older_ambiguous_then_newer_valid_selects_newer():
    ambiguous_body = _decision_block(500, decision="accept") + "\n\n" + _decision_block(500, decision="reject")
    older_ambiguous = _comment(100, ambiguous_body, author="example-po")
    newer_valid = _comment(200, _decision_block(500, decision="accept"), author="example-po")
    decision, comment = select_authoritative_decision(
        [older_ambiguous, newer_valid], REPO, SUBJECT, 500, HUMAN,
    )
    assert decision["decision"] == "accept"
    assert comment["id"] == 200


# C. older edited/provenance-invalid same-gate -> newer valid = newer selected.

def test_C_review_older_edited_then_newer_valid_selects_newer():
    older_edited = _comment(
        100, _review_block(review_type="planning", revision="sha-old"),
        created="2026-07-17T00:00:00Z", updated="2026-07-17T01:00:00Z",
    )
    newer_valid = _comment(200, _review_block(review_type="planning", revision="sha-new"))
    review, comment = select_authoritative_review([older_edited, newer_valid], REPO, SUBJECT, "planning")
    assert review["reviewedRevision"] == "sha-new"
    assert comment["id"] == 200


def test_C_review_older_provenance_invalid_then_newer_valid_selects_newer():
    older_wrong_repo = _comment(100, _review_block(review_type="planning", revision="sha-old"), repo="someone-else/x")
    newer_valid = _comment(200, _review_block(review_type="planning", revision="sha-new"))
    review, comment = select_authoritative_review([older_wrong_repo, newer_valid], REPO, SUBJECT, "planning")
    assert review["reviewedRevision"] == "sha-new"
    assert comment["id"] == 200


def test_C_decision_older_edited_then_newer_valid_selects_newer():
    older_edited = _comment(
        100, _decision_block(500, decision="accept"), author="example-po",
        created="2026-07-17T00:00:00Z", updated="2026-07-17T01:00:00Z",
    )
    newer_valid = _comment(200, _decision_block(500, decision="accept"), author="example-po")
    decision, comment = select_authoritative_decision(
        [older_edited, newer_valid], REPO, SUBJECT, 500, HUMAN,
    )
    assert comment["id"] == 200


def test_C_decision_older_provenance_invalid_then_newer_valid_selects_newer():
    older_wrong_repo = _comment(100, _decision_block(500, decision="accept"), author="example-po", repo="x/y")
    newer_valid = _comment(200, _decision_block(500, decision="accept"), author="example-po")
    decision, comment = select_authoritative_decision(
        [older_wrong_repo, newer_valid], REPO, SUBJECT, 500, HUMAN,
    )
    assert comment["id"] == 200


# D. older valid -> newer malformed/ambiguous/edited/provenance-invalid =
# still fails closed (no fallback to the earlier valid item, either).

def test_D_review_older_valid_then_newer_malformed_fails_closed():
    older_valid = _comment(100, _review_block(review_type="planning", revision="sha-old"))
    newer_malformed = _comment(200, '```dia-review\n{not json\n```')
    with pytest.raises(EnvelopeError):
        select_authoritative_review([older_valid, newer_malformed], REPO, SUBJECT, "planning")


def test_D_review_older_valid_then_newer_ambiguous_fails_closed():
    older_valid = _comment(100, _review_block(review_type="planning", revision="sha-old"))
    ambiguous_body = _review_block(review_type="planning") + "\n\n" + _review_block(review_type="planning", revision="x")
    newer_ambiguous = _comment(200, ambiguous_body)
    with pytest.raises(EnvelopeError, match="ambiguous"):
        select_authoritative_review([older_valid, newer_ambiguous], REPO, SUBJECT, "planning")


def test_D_review_older_valid_then_newer_edited_fails_closed():
    older_valid = _comment(100, _review_block(review_type="planning", revision="sha-old"))
    newer_edited = _comment(
        200, _review_block(review_type="planning", revision="sha-new"),
        created="2026-07-17T00:00:00Z", updated="2026-07-17T02:00:00Z",
    )
    with pytest.raises(EnvelopeError, match="edited"):
        select_authoritative_review([older_valid, newer_edited], REPO, SUBJECT, "planning")


def test_D_review_older_valid_then_newer_provenance_invalid_fails_closed():
    older_valid = _comment(100, _review_block(review_type="planning", revision="sha-old"))
    newer_wrong_repo = _comment(200, _review_block(review_type="planning", revision="sha-new"), repo="someone-else/x")
    with pytest.raises(EnvelopeError, match="provenance"):
        select_authoritative_review([older_valid, newer_wrong_repo], REPO, SUBJECT, "planning")


def test_D_decision_older_valid_then_newer_malformed_fails_closed():
    older_valid = _comment(100, _decision_block(500, decision="accept"), author="example-po")
    newer_malformed = _comment(200, '```dia-decision\n{not json\n```', author="example-po")
    with pytest.raises(EnvelopeError):
        select_authoritative_decision([older_valid, newer_malformed], REPO, SUBJECT, 500, HUMAN)


def test_D_decision_older_valid_then_newer_provenance_invalid_fails_closed():
    older_valid = _comment(100, _decision_block(500, decision="accept"), author="example-po")
    newer_wrong_repo = _comment(200, _decision_block(500, decision="reject"), author="example-po", repo="x/y")
    with pytest.raises(EnvelopeError, match="provenance"):
        select_authoritative_decision([older_valid, newer_wrong_repo], REPO, SUBJECT, 500, HUMAN)


def test_select_decision_prefers_newest_matching_review_comment_id():
    stale = _comment(300, _decision_block(100, decision="reject"), author="example-po")
    fresh = _comment(400, _decision_block(100, decision="accept"), author="example-po")
    decision, comment = select_authoritative_decision([stale, fresh], REPO, SUBJECT, 100, HUMAN)
    assert decision["decision"] == "accept"
    assert comment["id"] == 400


def test_select_decision_ignores_wrong_review_comment_id():
    for_other_review = _comment(300, _decision_block(999), author="example-po")
    for_this_review = _comment(400, _decision_block(100), author="example-po")
    decision, comment = select_authoritative_decision(
        [for_other_review, for_this_review], REPO, SUBJECT, 100, HUMAN,
    )
    assert comment["id"] == 400


def test_select_decision_missing_raises_gateerror():
    with pytest.raises(GateError) as exc:
        select_authoritative_decision([], REPO, SUBJECT, 100, HUMAN)
    assert exc.value.reason == "missing"


def test_select_decision_wrong_author_fails_closed():
    wrong_author = _comment(300, _decision_block(100), author="some-random-user")
    with pytest.raises(EnvelopeError, match="not a configured human owner"):
        select_authoritative_decision([wrong_author], REPO, SUBJECT, 100, HUMAN)


def test_select_decision_edited_fails_closed():
    edited = _comment(300, _decision_block(100), created="2026-07-17T00:00:00Z", updated="2026-07-17T02:00:00Z")
    with pytest.raises(EnvelopeError, match="edited"):
        select_authoritative_decision([edited], REPO, SUBJECT, 100, HUMAN)


# --- consume_planning_decision — the full gate (§5.1, AC4-AC6) ---------------

def _happy_comments(revision="sha-1", suggestions=None):
    review_comment = _comment(500, _review_block(revision=revision, suggestions=suggestions or []))
    decision_comment = _comment(
        600,
        _decision_block(500, approved=[s["id"] for s in (suggestions or [])]),
        author="example-po",
    )
    return [review_comment, decision_comment]


def test_consume_planning_decision_happy_path_returns_only_approved_ids():
    suggestions = [
        {"id": "S1", "classification": "optional"},
        {"id": "S2", "classification": "optional"},
    ]
    review_comment = _comment(500, _review_block(revision="sha-1", suggestions=suggestions))
    # human approves S1 only, rejects S2
    decision_comment = _comment(600, _decision_block(500, approved=["S1"], rejected=["S2"]), author="example-po")
    result = consume_planning_decision([review_comment, decision_comment], REPO, SUBJECT, "planning", "sha-1", HUMAN)
    assert result["approved_suggestion_ids"] == ["S1"]
    assert "S2" not in result["approved_suggestion_ids"]
    assert result["review_comment_id"] == 500
    assert result["decision_comment_id"] == 600


def test_consume_planning_decision_missing_review_reason():
    with pytest.raises(GateError) as exc:
        consume_planning_decision([], REPO, SUBJECT, "planning", "sha-1", HUMAN)
    assert exc.value.reason == "missing"


def test_consume_planning_decision_missing_decision_reason():
    review_comment = _comment(500, _review_block(revision="sha-1"))
    with pytest.raises(GateError) as exc:
        consume_planning_decision([review_comment], REPO, SUBJECT, "planning", "sha-1", HUMAN)
    assert exc.value.reason == "missing"


def test_consume_planning_decision_stale_reason():
    comments = _happy_comments(revision="sha-OLD")
    with pytest.raises(GateError) as exc:
        consume_planning_decision(comments, REPO, SUBJECT, "planning", "sha-CURRENT", HUMAN)
    assert exc.value.reason == "stale"


def test_consume_planning_decision_rejected_reason():
    review_comment = _comment(500, _review_block(revision="sha-1"))
    decision_comment = _comment(600, _decision_block(500, decision="reject"), author="example-po")
    with pytest.raises(GateError) as exc:
        consume_planning_decision([review_comment, decision_comment], REPO, SUBJECT, "planning", "sha-1", HUMAN)
    assert exc.value.reason == "rejected"


def test_consume_planning_decision_malformed_review_reason():
    malformed = _comment(500, '```dia-review\n{"v":1,"reviewType":"planning","subject":291}\n```')
    with pytest.raises(GateError) as exc:
        consume_planning_decision([malformed], REPO, SUBJECT, "planning", "sha-1", HUMAN)
    assert exc.value.reason == "malformed"


def test_consume_planning_decision_malformed_decision_id_mismatch_reason():
    suggestions = [{"id": "S1", "classification": "optional"}]
    review_comment = _comment(500, _review_block(revision="sha-1", suggestions=suggestions))
    # decision omits S1 entirely (violates approved-union-rejected == review ids)
    decision_comment = _comment(600, _decision_block(500, approved=[], rejected=[]))
    with pytest.raises(GateError) as exc:
        consume_planning_decision([review_comment, decision_comment], REPO, SUBJECT, "planning", "sha-1", HUMAN)
    assert exc.value.reason == "malformed"


def test_consume_planning_decision_wrong_author_is_malformed_reason():
    review_comment = _comment(500, _review_block(revision="sha-1"))
    decision_comment = _comment(600, _decision_block(500), author="not-the-human-owner")
    with pytest.raises(GateError) as exc:
        consume_planning_decision([review_comment, decision_comment], REPO, SUBJECT, "planning", "sha-1", HUMAN)
    assert exc.value.reason == "malformed"


def test_consume_planning_decision_rejects_non_planning_review_type():
    with pytest.raises(ValueError):
        consume_planning_decision([], REPO, SUBJECT, "final-acceptance", "sha-1", HUMAN)


def test_closed_schema_review_types_are_exactly_the_four_v1_types():
    # The closed v1 schema must NOT be extended (e.g. no invented
    # `architecture` review type), and the three retired planning types
    # (`prd`, `tech-spec`, `task-plan`) are gone: one planning package gets one
    # review and one approval (#443, NR-8). The High-Risk architecture
    # authorization is an in-session human authorization bound to the tech-spec
    # commit SHA (analogous to Release), not a dia-review/dia-decision.
    from dia_envelope import PLANNING_REVIEW_TYPES, REVIEW_TYPES
    assert REVIEW_TYPES == {"planning", "task", "discovered-bugs", "final-acceptance"}
    assert PLANNING_REVIEW_TYPES == {"planning"}
    assert "architecture" not in REVIEW_TYPES
    for retired in ("prd", "tech-spec", "task-plan"):
        assert retired not in REVIEW_TYPES
