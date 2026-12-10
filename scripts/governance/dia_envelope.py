"""dia_envelope.py — dia-review / dia-decision schemas, validation,
provenance, and the planning-gate consumption contract (W2 / #291, spec §5-§7).

ChatGPT posts one immutable `dia-review` comment; for the ONE planning gate
(Feature #443, NR-8 — requirements, design and task plan reviewed together as
a single package) the human posts a separate `dia-decision` reply. This module
is the sole strict, fail-closed parser and gate for both — gating facts are
read ONLY from these envelopes, never from prose.
"""

from __future__ import annotations

import re

from dia_markers import (
    MarkerError,
    find_fenced_blocks,
    strict_json_loads,
    try_extract_marker,
)

REVIEW_TYPES = {"planning", "task", "discovered-bugs", "final-acceptance"}
PLANNING_REVIEW_TYPES = {"planning"}  # the only type requiring a dia-decision
VERDICTS = {"pass", "changes-requested", "blocked"}
DECISIONS = {"accept", "reject"}
CLASSIFICATIONS = {"blocking", "scope-change", "optional"}
SUGGESTION_ID_RE = re.compile(r"^S\d+$")

REQUIRED_REVIEW_FIELDS = {
    "v",
    "reviewType",
    "subject",
    "reviewedRevision",
    "verdict",
    "suggestions",
}
REQUIRED_DECISION_FIELDS = {
    "v",
    "reviewCommentId",
    "decision",
    "approvedSuggestionIds",
    "rejectedSuggestionIds",
}


class EnvelopeError(RuntimeError):
    """A dia-review or dia-decision envelope, or its provenance, failed
    strict validation. Never silently ignored — always fails closed."""


class GateError(RuntimeError):
    """Raised by `consume_planning_decision`. `.reason` is exactly one of
    'missing' | 'rejected' | 'malformed' | 'stale' (spec §5.1 / AC5) — the
    caller (a skill) stops and reports this reason verbatim."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        if reason not in {"missing", "rejected", "malformed", "stale"}:
            raise ValueError(f"invalid GateError reason {reason!r}")
        self.reason = reason


def _check_fields(obj: dict, required: set, label: str) -> None:
    if set(obj) != required:
        missing = sorted(required - set(obj))
        extra = sorted(set(obj) - required)
        raise EnvelopeError(
            f"{label}: fields must be exactly {sorted(required)} — "
            f"missing {missing or 'none'}, extra {extra or 'none'}"
        )


# ---------------------------------------------------------------------------
# Strict envelope parsing (fields, enums, id shape — no provenance yet)
# ---------------------------------------------------------------------------


def parse_dia_review(body: str) -> dict | None:
    """Extract and strictly validate the `dia-review` envelope from a comment
    body. Returns None if no `dia-review` block is present at all. Raises
    EnvelopeError if a block is present but malformed (ambiguous, not JSON,
    wrong/missing fields, invalid enum values, invalid/duplicate suggestion
    ids)."""
    try:
        obj = try_extract_marker(body, "dia-review")
    except MarkerError as exc:
        raise EnvelopeError(str(exc)) from exc
    if obj is None:
        return None
    _check_fields(obj, REQUIRED_REVIEW_FIELDS, "dia-review")
    if obj["v"] != 1:
        raise EnvelopeError(f"dia-review: unsupported v={obj['v']!r}")
    if obj["reviewType"] not in REVIEW_TYPES:
        raise EnvelopeError(f"dia-review: invalid reviewType {obj['reviewType']!r}")
    if not isinstance(obj["subject"], int) or isinstance(obj["subject"], bool):
        raise EnvelopeError("dia-review: subject must be an integer issue number")
    if not isinstance(obj["reviewedRevision"], str) or not obj["reviewedRevision"]:
        raise EnvelopeError(
            "dia-review: reviewedRevision is required and must be a non-empty string"
        )
    if obj["verdict"] not in VERDICTS:
        raise EnvelopeError(f"dia-review: invalid verdict {obj['verdict']!r}")
    suggestions = obj["suggestions"]
    if not isinstance(suggestions, list):
        raise EnvelopeError("dia-review: suggestions must be a list")
    seen_ids: set = set()
    for s in suggestions:
        if not isinstance(s, dict) or set(s) != {"id", "classification"}:
            raise EnvelopeError(f"dia-review: malformed suggestion entry {s!r}")
        if not isinstance(s["id"], str) or not SUGGESTION_ID_RE.match(s["id"]):
            raise EnvelopeError(f"dia-review: invalid suggestion id {s['id']!r}")
        if s["id"] in seen_ids:
            raise EnvelopeError(f"dia-review: duplicate suggestion id {s['id']!r}")
        seen_ids.add(s["id"])
        if s["classification"] not in CLASSIFICATIONS:
            raise EnvelopeError(f"dia-review: invalid classification {s['classification']!r}")
    return obj


def parse_dia_decision(body: str) -> dict | None:
    """Extract and strictly validate the `dia-decision` envelope from a
    comment body. Returns None if absent; raises EnvelopeError if malformed."""
    try:
        obj = try_extract_marker(body, "dia-decision")
    except MarkerError as exc:
        raise EnvelopeError(str(exc)) from exc
    if obj is None:
        return None
    _check_fields(obj, REQUIRED_DECISION_FIELDS, "dia-decision")
    if obj["v"] != 1:
        raise EnvelopeError(f"dia-decision: unsupported v={obj['v']!r}")
    if not isinstance(obj["reviewCommentId"], int) or isinstance(obj["reviewCommentId"], bool):
        raise EnvelopeError("dia-decision: reviewCommentId must be an integer")
    if obj["decision"] not in DECISIONS:
        raise EnvelopeError(f"dia-decision: invalid decision {obj['decision']!r}")
    approved, rejected = obj["approvedSuggestionIds"], obj["rejectedSuggestionIds"]
    if not isinstance(approved, list) or not isinstance(rejected, list):
        raise EnvelopeError("dia-decision: approved/rejectedSuggestionIds must be lists")
    for id_ in approved + rejected:
        if not isinstance(id_, str) or not SUGGESTION_ID_RE.match(id_):
            raise EnvelopeError(f"dia-decision: invalid suggestion id {id_!r}")
    return obj


def validate_decision_against_review(decision: dict, review: dict) -> None:
    """§5: `approvedSuggestionIds ∪ rejectedSuggestionIds` must equal the
    review's suggestion-id set EXACTLY (no unknown id, no missing id); the
    two sets must be disjoint. A no-suggestion review requires both lists
    empty for an 'accept' decision — enforced by the same equality check."""
    review_ids = {s["id"] for s in review["suggestions"]}
    approved = set(decision["approvedSuggestionIds"])
    rejected = set(decision["rejectedSuggestionIds"])
    overlap = approved & rejected
    if overlap:
        raise EnvelopeError(f"dia-decision: approved/rejected overlap: {sorted(overlap)}")
    union = approved | rejected
    if union != review_ids:
        raise EnvelopeError(
            "dia-decision: approved∪rejected must equal the review's suggestion ids exactly — "
            f"unknown {sorted(union - review_ids) or 'none'}, missing {sorted(review_ids - union) or 'none'}"
        )


# ---------------------------------------------------------------------------
# Provenance (§6)
# ---------------------------------------------------------------------------


def _is_immutable(comment: dict) -> bool:
    """§6: a review/decision comment must have unchanged created/updated
    timestamps — an edited comment is never treated as valid."""
    return comment.get("created_at") is not None and comment.get("created_at") == comment.get(
        "updated_at"
    )


def _belongs_to(comment: dict, repository: str, subject: int) -> bool:
    """§6: provenance via the API's own comment->issue association
    (`issue_url`), never a constructed URL."""
    url = comment.get("issue_url") or ""
    return url.rstrip("/").endswith(f"/repos/{repository}/issues/{subject}")


def _is_definitely_a_different_review_type(blocks: list[str], review_type: str) -> bool:
    """The ONLY place this module uses anything short of full strict
    validation — and it is used EXCLUSIVELY to justify safely IGNORING a
    comment, never to exclude an undeterminable or malformed one. Returns
    True only when the fenced content is UNAMBIGUOUSLY (exactly one block,
    duplicate-key-free, well-formed JSON object) declaring a `reviewType`
    that provably differs from `review_type`. Any ambiguity, parse failure,
    or unreadable type returns False — meaning "cannot rule out relevance",
    which the caller must then treat as a fail-closed candidate, never a
    silently-skipped one."""
    if len(blocks) != 1:
        return False  # ambiguous (zero handled by caller; >1 here) -> cannot safely exclude
    try:
        obj = strict_json_loads(blocks[0])
    except ValueError:
        return False
    if not isinstance(obj, dict):
        return False
    declared = obj.get("reviewType")
    return isinstance(declared, str) and declared != review_type


def _is_definitely_a_different_review_target(blocks: list[str], review_comment_id: int) -> bool:
    """Decision-side counterpart of `_is_definitely_a_different_review_type`:
    True only when the fenced content unambiguously declares a
    `reviewCommentId` that provably differs from `review_comment_id`."""
    if len(blocks) != 1:
        return False
    try:
        obj = strict_json_loads(blocks[0])
    except ValueError:
        return False
    if not isinstance(obj, dict):
        return False
    declared = obj.get("reviewCommentId")
    return (
        isinstance(declared, int)
        and not isinstance(declared, bool)
        and declared != review_comment_id
    )


# ---------------------------------------------------------------------------
# Newest-authoritative selection, no silent fallback (§6)
#
# Examines the COMPLETE comment stream oldest-first — never stops early. A
# strictly-valid comment of a genuinely DIFFERENT type/target is ignored
# entirely (not "relevant"). Every other comment carrying the marker tag IS
# relevant — whether it turns out valid or invalid — and is recorded as the
# new LAST relevant item, overwriting whatever was recorded before it. Only
# once the full stream has been examined is a decision made: if the LAST
# relevant item is valid, it is authoritative even if an EARLIER relevant
# item was malformed/edited/ambiguous/provenance-invalid — an append-only
# comment stream is allowed to self-correct. If the LAST relevant item is
# itself invalid, the whole call fails closed; it never falls back to an
# earlier valid item.
# ---------------------------------------------------------------------------


def select_authoritative_review(
    comments: list[dict], repository: str, subject: int, review_type: str
) -> tuple[dict, dict]:
    """Return (validated_review, review_comment) governing `review_type` on
    `subject`. `comments` must already be the full, paginated, oldest-first,
    deduplicated comment list for `subject`.

    Raises EnvelopeError if the LAST relevant comment (the newest one that is
    or might be `reviewType == review_type`) fails strict validation,
    provenance, or immutability. Raises GateError('missing', ...) if no
    relevant comment is ever found."""
    last_relevant: tuple[str, object] | None = (
        None  # ("valid", (review, c)) | ("invalid", EnvelopeError)
    )
    for c in comments:
        blocks = find_fenced_blocks(c.get("body") or "", "dia-review")
        if not blocks:
            continue  # no dia-review marker in this comment at all
        try:
            review = parse_dia_review(c.get("body") or "")
        except EnvelopeError as exc:
            if _is_definitely_a_different_review_type(blocks, review_type):
                continue  # unambiguously someone else's gate; safe to ignore entirely
            last_relevant = (
                "invalid",
                EnvelopeError(
                    f"dia-review comment {c.get('id')} is malformed and its relevance to reviewType "
                    f"{review_type!r} cannot be safely ruled out — refusing to ignore it: {exc}"
                ),
            )
            continue
        # `blocks` is non-empty (checked above), and try_extract_marker/
        # find_fenced_blocks agree on the same pattern, so parse_dia_review
        # cannot return None here — it either raised (handled above) or
        # returned a fully validated dict.
        if review["reviewType"] != review_type:
            continue  # a strictly-valid review of a genuinely different gate; safe to ignore entirely
        if review["subject"] != subject or not _belongs_to(c, repository, subject):
            last_relevant = (
                "invalid",
                EnvelopeError(
                    f"dia-review comment {c.get('id')} declares reviewType {review_type!r} but fails "
                    "repository/subject provenance"
                ),
            )
            continue
        if not _is_immutable(c):
            last_relevant = (
                "invalid",
                EnvelopeError(f"dia-review comment {c.get('id')} was edited after posting"),
            )
            continue
        last_relevant = ("valid", (review, c))
    if last_relevant is None:
        raise GateError("missing", f"no dia-review of type {review_type!r} found for #{subject}")
    kind, payload = last_relevant
    if kind == "invalid":
        raise payload
    return payload


def _is_human_owner(comment: dict, human_owner_logins) -> bool:
    """The procedural author check shared by `dia-decision` and `dia-no-ci`: the comment's
    author is a login in `human_owner_github_logins`."""
    return comment.get("author_login") in set(human_owner_logins or ())


def select_authoritative_decision(
    comments: list[dict],
    repository: str,
    subject: int,
    review_comment_id: int,
    human_owner_logins: set,
) -> tuple[dict, dict]:
    """Return (validated_decision, decision_comment) governing
    `review_comment_id`. Same "examine the complete stream, decide on the
    last relevant item" discipline as review selection. Raises
    GateError('missing', ...) if no relevant comment is ever found."""
    last_relevant: tuple[str, object] | None = None
    for c in comments:
        blocks = find_fenced_blocks(c.get("body") or "", "dia-decision")
        if not blocks:
            continue
        try:
            decision = parse_dia_decision(c.get("body") or "")
        except EnvelopeError as exc:
            if _is_definitely_a_different_review_target(blocks, review_comment_id):
                continue
            last_relevant = (
                "invalid",
                EnvelopeError(
                    f"dia-decision comment {c.get('id')} is malformed and its relevance to review "
                    f"comment {review_comment_id} cannot be safely ruled out — refusing to ignore it: {exc}"
                ),
            )
            continue
        # Same reasoning as select_authoritative_review: parse_dia_decision
        # cannot return None here given `blocks` is already non-empty.
        if decision["reviewCommentId"] != review_comment_id:
            continue  # strictly-valid decision, but for a different review; safe to ignore entirely
        if not _belongs_to(c, repository, subject):
            last_relevant = (
                "invalid",
                EnvelopeError(
                    f"dia-decision comment {c.get('id')} fails repository/subject provenance"
                ),
            )
            continue
        if not _is_immutable(c):
            last_relevant = (
                "invalid",
                EnvelopeError(f"dia-decision comment {c.get('id')} was edited after posting"),
            )
            continue
        author = c.get("author_login")
        if not _is_human_owner(c, human_owner_logins):
            last_relevant = (
                "invalid",
                EnvelopeError(
                    f"dia-decision comment {c.get('id')} author {author!r} is not a configured human "
                    f"owner {sorted(human_owner_logins)} (procedural check — Claude and the human share "
                    "the same authenticated GitHub session; this is not cryptographic identity separation)"
                ),
            )
            continue
        last_relevant = ("valid", (decision, c))
    if last_relevant is None:
        raise GateError(
            "missing",
            f"no dia-decision referencing review comment {review_comment_id} found for #{subject}",
        )
    kind, payload = last_relevant
    if kind == "invalid":
        raise payload
    return payload


# ---------------------------------------------------------------------------
# The planning-gate consumption contract (§5.1)
# ---------------------------------------------------------------------------


def consume_planning_decision(
    comments: list[dict],
    repository: str,
    subject: int,
    review_type: str,
    current_package_id: str,
    human_owner_logins: set,
) -> dict:
    """The ONE planning gate every planning-consuming command (`implement`,
    `feature-status`, the Release-derived conversion) calls before proceeding
    (Feature #443, NR-8).

    `review_type` must be the single planning type `planning`;
    `current_package_id` is the caller's planning package id, computed now by
    `dia_definition.compute_planning_package_id(prd_sha, spec_sha,
    task_plan_fingerprint)`. `comments` must be the full, paginated,
    deduplicated comment list for `subject`.

    The gate establishes exactly two facts, both read from envelopes that
    already exist — no new field anywhere:

    * ``review["reviewedRevision"] == current_package_id`` — the standing
      review covers the package being consumed. This is plain equality and
      nothing else: a package the review did not cover can never be approved,
      and a correction that materially changes the package changes its id, so
      the corrected package gets its own review before its one approval.
    * an accepting ``dia-decision`` bound to THAT review's immutable comment
      id, via :func:`select_authoritative_decision` +
      :func:`validate_decision_against_review`.

    Because the gate consumes an **id** rather than an event count, the same
    package is never approved twice, and an ordinary correction made between
    the review and the approval needs no human decision of its own.

    Returns {'decision','review','review_comment_id','decision_comment_id',
    'approved_suggestion_ids'} on success (`decision['decision'] == 'accept'`
    is guaranteed). Raises GateError with `.reason` in
    {'missing','rejected','malformed','stale'} otherwise — the caller stops
    and reports the reason verbatim; it must never proceed on a caught
    exception."""
    if review_type not in PLANNING_REVIEW_TYPES:
        raise ValueError(
            f"consume_planning_decision is only for planning gates, got {review_type!r}"
        )

    try:
        review, review_comment = select_authoritative_review(
            comments, repository, subject, review_type
        )
    except EnvelopeError as exc:
        raise GateError("malformed", f"authoritative dia-review is invalid: {exc}") from exc

    if review["reviewedRevision"] != current_package_id:
        raise GateError(
            "stale",
            f"the standing planning review covers package "
            f"{review['reviewedRevision']!r} but the current planning package is "
            f"{current_package_id!r} — the changed package needs its own review "
            "and its own one final approval",
        )

    try:
        decision, decision_comment = select_authoritative_decision(
            comments,
            repository,
            subject,
            review_comment["id"],
            human_owner_logins,
        )
    except EnvelopeError as exc:
        raise GateError("malformed", f"authoritative dia-decision is invalid: {exc}") from exc

    try:
        validate_decision_against_review(decision, review)
    except EnvelopeError as exc:
        raise GateError(
            "malformed", f"dia-decision id set does not match the review: {exc}"
        ) from exc

    if decision["decision"] != "accept":
        raise GateError("rejected", f"human decision for #{subject} ({review_type}) is 'reject'")

    return {
        "decision": decision,
        "review": review,
        "review_comment_id": review_comment["id"],
        "decision_comment_id": decision_comment["id"],
        "approved_suggestion_ids": list(decision["approvedSuggestionIds"]),
    }


# ---------------------------------------------------------------------------
# #710 A3 / D4 / A5 — the independent task review, its triggers and the two
# blocks that may change its effect.
#
# These are NEW envelopes beside the released `dia-review` / `dia-decision`
# pair, which are untouched. The reviewer returns exactly one
# `dia-task-review`; the coordinator validates it here, strictly, and posts it
# verbatim on the task issue. A failure raises `EnvelopeError`, and the review
# is unusable: it is discarded, it opens no correction and it spends no budget
# (`dia_implement.classify_task_review`).
# ---------------------------------------------------------------------------

#: The closed trigger vocabulary (inv#74 governed widening). A finding carrying
#: one of these opens a correction; every other finding is a residual (D3).
CORRECTION_TRIGGERS = (
    "blocking",
    "production-correctness",
    "security-privacy",
    "unmet-acceptance-criterion",
    "invariant-violation",
    "architecture-contradiction",
    "false-evidence",
)

TASK_REVIEW_VERDICTS = ("PASS", "CHANGES_REQUIRED", "SCOPE_ESCALATION")

#: The closed review-scope set (A5), narrowest first within each kind.
REVIEW_SCOPES = ("full", "correction-delta", "reanchor-delta", "reanchor-interaction")

#: The scopes strictly wider than each scope. A reviewer may widen (verdict
#: `SCOPE_ESCALATION` with a `requestedScope` from this set), never narrow.
WIDER_REVIEW_SCOPES = {
    "full": (),
    "correction-delta": ("full",),
    "reanchor-delta": ("reanchor-interaction", "full"),
    "reanchor-interaction": ("full",),
}

#: A finding summary, an override reason or a coordinator finding's evidence is
#: a pointer, not prose to adjudicate — bounded so the record stays a record.
#: For a task-review finding summary the bound is a formatting limit only: it
#: warns (:func:`task_review_warnings`) and never voids the review (#798, S5).
MAX_SUMMARY_CHARS = 500

TASK_REVIEW_FIELDS = {
    "v",
    "feature",
    "task",
    "taskKey",
    "reviewedRevision",
    "scope",
    "basis",
    "verdict",
    "findings",
    "reexecuted",
    "reviewerAgentId",
}
_BASIS_FIELDS = {"priorReviewComment", "deltaFrom"}
_FINDING_FIELDS = {"id", "trigger", "owner", "summary"}
_REEXECUTED_FIELDS = {"node", "reason"}
COORDINATOR_FINDING_FIELDS = {"v", "feature", "task", "revision", "trigger", "evidence", "id"}
CLASSIFICATION_OVERRIDE_FIELDS = {"v", "reviewComment", "findingId", "trigger"}

FINDING_ID_RE = re.compile(r"^F[1-9]\d*$")
COORDINATOR_FINDING_ID_RE = re.compile(r"^C[1-9]\d*$")
_HEX40_RE = re.compile(r"^[0-9a-f]{40}$")

#: The lane facts `parse_task_review` binds a review to, when supplied.
TASK_REVIEW_LANE_KEYS = ("feature", "task", "siblingTasks", "currentTaskRevision", "record")


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_hex40(value) -> bool:
    return isinstance(value, str) and bool(_HEX40_RE.match(value))


def _bounded_text(value, label: str, *, bounded: bool = True) -> None:
    if not isinstance(value, str) or not value.strip():
        raise EnvelopeError(f"{label} must be a non-empty string")
    if bounded and len(value) > MAX_SUMMARY_CHARS:
        raise EnvelopeError(f"{label} is {len(value)} characters; the limit is {MAX_SUMMARY_CHARS}")


def task_review_warnings(review: dict) -> list:
    """The non-voiding formatting warnings of a parsed `dia-task-review`
    (#798, PRD S5): one per finding whose summary exceeds
    :data:`MAX_SUMMARY_CHARS`. A review whose substance is valid is recorded
    with these warnings, never discarded for them."""
    return [
        f"finding {f['id']} summary is {len(f['summary'])} characters; the limit is "
        f"{MAX_SUMMARY_CHARS} (warning only)"
        for f in (review or {}).get("findings") or []
        if isinstance(f.get("summary"), str) and len(f["summary"]) > MAX_SUMMARY_CHARS
    ]


def _extract(body: str, tag: str) -> dict | None:
    try:
        return try_extract_marker(body, tag)
    except MarkerError as exc:
        raise EnvelopeError(f"{tag}: {exc}") from exc


def _check_owner(owner, where: str) -> None:
    if owner == "verify":
        return
    if isinstance(owner, dict) and set(owner) == {"task"} and _is_int(owner["task"]):
        return
    raise EnvelopeError(
        f"{where}: owner must be {{'task': <issue number>}} or 'verify', got {owner!r}"
    )


def _check_finding(finding, seen: set) -> None:
    if not isinstance(finding, dict):
        raise EnvelopeError(f"dia-task-review: malformed finding {finding!r}")
    _check_fields(finding, _FINDING_FIELDS, "dia-task-review finding")
    fid = finding["id"]
    if not isinstance(fid, str) or not FINDING_ID_RE.match(fid):
        raise EnvelopeError(f"dia-task-review: invalid finding id {fid!r} (expected F<n>)")
    if fid in seen:
        raise EnvelopeError(f"dia-task-review: duplicate finding id {fid!r}")
    seen.add(fid)
    trigger = finding["trigger"]
    if trigger is not None and trigger not in CORRECTION_TRIGGERS:
        raise EnvelopeError(
            f"dia-task-review: finding {fid} trigger {trigger!r} is outside the closed set "
            f"{list(CORRECTION_TRIGGERS)}"
        )
    if trigger is not None and finding["owner"] is not None:
        raise EnvelopeError(f"dia-task-review: trigger finding {fid} must have owner null")
    if trigger is None:
        _check_owner(finding["owner"], f"dia-task-review: non-trigger finding {fid}")
    _bounded_text(finding["summary"], f"dia-task-review: finding {fid} summary", bounded=False)


def _check_basis(obj: dict) -> None:
    basis = obj["basis"]
    if not isinstance(basis, dict):
        raise EnvelopeError("dia-task-review: basis must be an object")
    _check_fields(basis, _BASIS_FIELDS, "dia-task-review basis")
    prior, delta = basis["priorReviewComment"], basis["deltaFrom"]
    if prior is not None and not _is_int(prior):
        raise EnvelopeError("dia-task-review: basis.priorReviewComment must be an integer or null")
    if delta is not None and not _is_hex40(delta):
        raise EnvelopeError("dia-task-review: basis.deltaFrom must be a 40-hex sha or null")
    if obj["scope"] == "full":
        if delta is not None:
            raise EnvelopeError("dia-task-review: a full review has no deltaFrom")
    elif prior is None or delta is None:
        raise EnvelopeError(
            f"dia-task-review: a {obj['scope']} review must name its priorReviewComment and "
            "deltaFrom"
        )


def _check_consistency(obj: dict) -> None:
    """D4 / A5: the verdict is a function of the findings, never a free choice."""
    verdict, findings = obj["verdict"], obj["findings"]
    triggers = [f["id"] for f in findings if f["trigger"] is not None]
    if verdict == "PASS" and triggers:
        raise EnvelopeError(
            f"dia-task-review: inconsistent — verdict PASS carries trigger finding(s) {triggers}"
        )
    if verdict == "CHANGES_REQUIRED" and not triggers:
        raise EnvelopeError(
            "dia-task-review: inconsistent — verdict CHANGES_REQUIRED carries no trigger finding"
        )
    if verdict == "SCOPE_ESCALATION":
        if findings:
            raise EnvelopeError(
                "dia-task-review: inconsistent — a SCOPE_ESCALATION carries no findings"
            )
        requested = obj.get("requestedScope")
        if requested not in WIDER_REVIEW_SCOPES[obj["scope"]]:
            raise EnvelopeError(
                f"dia-task-review: requestedScope {requested!r} is not strictly wider than "
                f"{obj['scope']!r}; a reviewer may widen, never narrow"
            )


def _check_lane(obj: dict, lane: dict) -> None:
    """Bind a structurally valid review to the lane it claims to review."""
    if lane.get("feature") is not None and obj["feature"] != lane["feature"]:
        raise EnvelopeError(f"dia-task-review: feature {obj['feature']} is not {lane['feature']}")
    if lane.get("task") is not None and obj["task"] != lane["task"]:
        raise EnvelopeError(f"dia-task-review: task {obj['task']} is not {lane['task']}")
    if "currentTaskRevision" in lane and obj["reviewedRevision"] != lane["currentTaskRevision"]:
        raise EnvelopeError(
            f"dia-task-review: reviewedRevision {obj['reviewedRevision']} is not the lane's "
            f"current task revision {lane['currentTaskRevision']!r}"
        )
    if "siblingTasks" in lane:
        siblings = {t for t in lane["siblingTasks"] if t != obj["task"]}
        for finding in obj["findings"]:
            owner = finding["owner"]
            if isinstance(owner, dict) and owner["task"] not in siblings:
                raise EnvelopeError(
                    f"dia-task-review: finding {finding['id']} owner task {owner['task']} is not "
                    "a sibling task of this Feature"
                )
    if "record" in lane:
        import dia_implement  # lazy: dia_implement imports this module

        try:
            dia_implement.assign_reviewer(lane["record"], obj["reviewerAgentId"])
        except dia_implement.ImplementError as exc:
            raise EnvelopeError(f"dia-task-review: reviewerAgentId refused — {exc}") from exc


def parse_task_review(body: str, *, lane: dict | None = None) -> dict | None:
    """Extract and strictly validate the one `dia-task-review` block (A3, D4, A5).

    Returns None when no block is present. Raises `EnvelopeError` for an
    ambiguous or malformed block, an unknown or missing field, an out-of-set
    enum, a bad or duplicate finding id, an empty summary, a re-execution
    without a reason, or an inconsistent verdict (a summary over 500
    characters is a warning, :func:`task_review_warnings`, never a refusal):

    * PASS iff no finding carries a trigger;
    * CHANGES_REQUIRED iff at least one does;
    * SCOPE_ESCALATION carries no findings and a `requestedScope` strictly
      wider than `scope` — the only verdict that carries that field.

    A trigger finding has owner null; a non-trigger finding is owned by
    ``{"task": N}`` or ``"verify"``. With `lane` (keys from
    :data:`TASK_REVIEW_LANE_KEYS`) the review is also bound to its lane: the
    feature and task, ``reviewedRevision == currentTaskRevision``, owner tasks
    among ``siblingTasks``, and ``reviewerAgentId`` distinct from the lane's
    coordinator and implementation agent (`dia_implement.assign_reviewer`)."""
    obj = _extract(body, "dia-task-review")
    if obj is None:
        return None
    required = set(TASK_REVIEW_FIELDS)
    if obj.get("verdict") == "SCOPE_ESCALATION":
        required.add("requestedScope")
    _check_fields(obj, required, "dia-task-review")
    if obj["v"] != 1:
        raise EnvelopeError(f"dia-task-review: unsupported v={obj['v']!r}")
    for key in ("feature", "task"):
        if not _is_int(obj[key]) or obj[key] <= 0:
            raise EnvelopeError(f"dia-task-review: {key} must be a positive issue number")
    if not isinstance(obj["taskKey"], str) or not obj["taskKey"].strip():
        raise EnvelopeError("dia-task-review: taskKey must be a non-empty string")
    if not _is_hex40(obj["reviewedRevision"]):
        raise EnvelopeError("dia-task-review: reviewedRevision must be a 40-hex sha")
    if obj["scope"] not in REVIEW_SCOPES:
        raise EnvelopeError(f"dia-task-review: invalid scope {obj['scope']!r}")
    if obj["verdict"] not in TASK_REVIEW_VERDICTS:
        raise EnvelopeError(f"dia-task-review: invalid verdict {obj['verdict']!r}")
    _check_basis(obj)
    if not isinstance(obj["findings"], list):
        raise EnvelopeError("dia-task-review: findings must be a list")
    seen: set = set()
    for finding in obj["findings"]:
        _check_finding(finding, seen)
    if not isinstance(obj["reexecuted"], list):
        raise EnvelopeError("dia-task-review: reexecuted must be a list")
    for entry in obj["reexecuted"]:
        if not isinstance(entry, dict):
            raise EnvelopeError(f"dia-task-review: malformed reexecuted entry {entry!r}")
        _check_fields(entry, _REEXECUTED_FIELDS, "dia-task-review reexecuted entry")
        if not isinstance(entry["node"], str) or not entry["node"].strip():
            raise EnvelopeError("dia-task-review: a reexecuted entry must name its node")
        _bounded_text(entry["reason"], f"dia-task-review: reexecuted {entry['node']} reason")
    if not isinstance(obj["reviewerAgentId"], str) or not obj["reviewerAgentId"].strip():
        raise EnvelopeError("dia-task-review: reviewerAgentId must be a non-empty string")
    _check_consistency(obj)
    if lane is not None:
        _check_lane(obj, lane)
    return obj


def parse_coordinator_finding(body: str) -> dict | None:
    """Strictly validate one `dia-coordinator-finding` block (D4), or None.

    A coordinator finding always carries a trigger: it can only ADD one, so a
    non-trigger (null) value is not expressible."""
    obj = _extract(body, "dia-coordinator-finding")
    if obj is None:
        return None
    _check_fields(obj, COORDINATOR_FINDING_FIELDS, "dia-coordinator-finding")
    if obj["v"] != 1:
        raise EnvelopeError(f"dia-coordinator-finding: unsupported v={obj['v']!r}")
    for key in ("feature", "task"):
        if not _is_int(obj[key]) or obj[key] <= 0:
            raise EnvelopeError(f"dia-coordinator-finding: {key} must be a positive issue number")
    if not _is_hex40(obj["revision"]):
        raise EnvelopeError("dia-coordinator-finding: revision must be a 40-hex sha")
    if obj["trigger"] not in CORRECTION_TRIGGERS:
        raise EnvelopeError(
            f"dia-coordinator-finding: trigger {obj['trigger']!r} must be one of "
            f"{list(CORRECTION_TRIGGERS)} — a coordinator finding can only add a trigger"
        )
    if not isinstance(obj["id"], str) or not COORDINATOR_FINDING_ID_RE.match(obj["id"]):
        raise EnvelopeError(f"dia-coordinator-finding: invalid id {obj['id']!r} (expected C<n>)")
    _bounded_text(obj["evidence"], "dia-coordinator-finding: evidence")
    return obj


def select_coordinator_findings(comments: list[dict], *, feature, task, revision) -> list[dict]:
    """Every coordinator finding on `task` bound to `revision`, oldest first.

    A malformed block raises: it may be a trigger, and a trigger is never
    silently dropped. A valid finding for another subject or revision does not
    apply to this one."""
    found: list[dict] = []
    ids: set = set()
    for c in comments:
        finding = parse_coordinator_finding(c.get("body") or "")
        if finding is None:
            continue
        if (finding["feature"], finding["task"], finding["revision"]) != (feature, task, revision):
            continue
        if finding["id"] in ids:
            continue
        ids.add(finding["id"])
        found.append(finding)
    return found


def parse_classification_override(body: str) -> dict | None:
    """Strictly validate one `dia-classification-override` block (D4), or None."""
    obj = _extract(body, "dia-classification-override")
    if obj is None:
        return None
    _check_fields(obj, CLASSIFICATION_OVERRIDE_FIELDS, "dia-classification-override")
    if obj["v"] != 1:
        raise EnvelopeError(f"dia-classification-override: unsupported v={obj['v']!r}")
    if not _is_int(obj["reviewComment"]):
        raise EnvelopeError("dia-classification-override: reviewComment must be an integer")
    if not isinstance(obj["findingId"], str) or not FINDING_ID_RE.match(obj["findingId"]):
        raise EnvelopeError(f"dia-classification-override: invalid findingId {obj['findingId']!r}")
    if obj["trigger"] is not None and obj["trigger"] not in CORRECTION_TRIGGERS:
        raise EnvelopeError(
            f"dia-classification-override: trigger {obj['trigger']!r} is outside the closed set"
        )
    return obj


def select_classification_overrides(
    comments: list[dict],
    *,
    review_comment_id: int,
    human_owner_logins: set,
    repository: str,
    subject: int,
) -> dict:
    """``{findingId: trigger-or-None}`` for review `review_comment_id` on task
    issue `subject`.

    Honoured only under the `dia-decision` provenance rule: an author in
    `human_owner_logins`, the API's own comment->issue association naming
    `repository` / `subject` (`_belongs_to`, #710 F4), and an unedited comment.
    Newest wins per (review, finding). A non-owner's or foreign comment is
    ignored whatever it contains, so no one else can wedge the review; a
    malformed block from an owner on this issue raises, because the owner meant
    something and it cannot be read."""
    effective: dict = {}
    for c in comments:
        body = c.get("body") or ""
        if not find_fenced_blocks(body, "dia-classification-override"):
            continue
        if c.get("author_login") not in human_owner_logins:
            continue
        if not _belongs_to(c, repository, subject):
            continue
        override = parse_classification_override(body)
        if override["reviewComment"] != review_comment_id:
            continue
        if not _is_immutable(c):
            continue
        effective[override["findingId"]] = override["trigger"]
    return effective


# ---------------------------------------------------------------------------
# #710 r7 (M4) — counted rounds and planning decisions (pure, reporting).
#
# Both counters read only authoritative comments under the existing provenance
# rules: an author the caller trusts (the coordinator identity or a human
# owner; a human owner for a decision), the API's own comment->issue
# association when `repository`/`subject` are given, and an unedited comment.
# The task-round count feeds `dia_implement.assert_correction_permitted`;
# a history that cannot be read raises here, and the caller then passes
# `rounds_on_task=None`, the stricter pre-r7 rule. Feature-level counts never
# gate anything.
# ---------------------------------------------------------------------------


def _authoritative(comment: dict, logins, repository, subject) -> bool:
    if comment.get("author_login") not in logins or not _is_immutable(comment):
        return False
    return repository is None or subject is None or _belongs_to(comment, repository, subject)


def trigger_rank(trigger: str) -> int:
    """A trigger's rank: its position in :data:`CORRECTION_TRIGGERS`."""
    return CORRECTION_TRIGGERS.index(trigger)


def count_task_review_rounds(
    comments: list[dict], *, trusted_logins, repository=None, subject=None
) -> dict:
    """``{"reviews", "changesRequired", "coordinatorFindings", "rounds",
    "byTrigger", "scopeEscalations"}`` over a task issue's comment stream.

    * ``reviews`` counts every valid `dia-task-review`; an inconsistent or
      malformed envelope is not a review (it was discarded) and not a round.
    * ``rounds = changesRequired + coordinatorFindings``. A
      ``SCOPE_ESCALATION`` is a review but never a round.
    * A coordinator finding counts once per ``(revision, id)``; a malformed one
      raises `EnvelopeError`, because it may be a trigger and is never dropped.
    * ``byTrigger`` counts each round under its class: a review's
      highest-ranked trigger (its `problemId`), a coordinator finding's own
      trigger; keys follow :data:`CORRECTION_TRIGGERS` order."""
    logins = set(trusted_logins or ())
    reviews = changes = escalations = 0
    findings: set = set()
    classes: list = []
    for comment in comments or ():
        if not _authoritative(comment, logins, repository, subject):
            continue
        body = comment.get("body") or ""
        if find_fenced_blocks(body, "dia-task-review"):
            try:
                review = parse_task_review(body)
            except EnvelopeError:
                review = None
            if review is not None and (subject is None or review["task"] == subject):
                reviews += 1
                if review["verdict"] == "CHANGES_REQUIRED":
                    changes += 1
                    triggers = [f["trigger"] for f in review["findings"] if f["trigger"]]
                    classes.append(min(triggers, key=trigger_rank))
                elif review["verdict"] == "SCOPE_ESCALATION":
                    escalations += 1
        finding = parse_coordinator_finding(body)
        if finding is not None and (subject is None or finding["task"] == subject):
            key = (finding["revision"], finding["id"])
            if key not in findings:
                findings.add(key)
                classes.append(finding["trigger"])
    by_trigger = {t: classes.count(t) for t in CORRECTION_TRIGGERS if t in classes}
    return {
        "reviews": reviews,
        "changesRequired": changes,
        "coordinatorFindings": len(findings),
        "rounds": changes + len(findings),
        "byTrigger": by_trigger,
        "scopeEscalations": escalations,
    }


def count_planning_decisions(
    comments: list[dict], *, repository: str, subject: int, human_owner_logins
) -> dict:
    """``{"reviews", "accepted"}`` over a Feature issue's planning envelopes:
    every valid, unedited ``planning`` `dia-review` on `subject`, and every
    valid, unedited accepting `dia-decision` by a human owner that answers one
    of those reviews. Malformed blocks are not counted. Reporting only."""
    owners = set(human_owner_logins or ())
    reviewed: set = set()
    reviews = accepted = 0
    for comment in comments or ():
        body = comment.get("body") or ""
        if not _is_immutable(comment) or not _belongs_to(comment, repository, subject):
            continue
        try:
            review = parse_dia_review(body)
            decision = parse_dia_decision(body)
        except EnvelopeError:
            continue
        if review is not None and review["reviewType"] in PLANNING_REVIEW_TYPES:
            if review["subject"] == subject:
                reviews += 1
                reviewed.add(comment.get("id"))
        if (
            decision is not None
            and decision["decision"] == "accept"
            and decision["reviewCommentId"] in reviewed
            and comment.get("author_login") in owners
        ):
            accepted += 1
    return {"reviews": reviews, "accepted": accepted}


# ---------------------------------------------------------------------------
# No-CI verification evidence (`required_ci.no_ci`). A project with no required CI
# may, when its Product Owner enabled the path at adoption, release on ONE `dia-no-ci`
# comment authored by a Product Owner (`human_owner_github_logins`, the same author check
# as `dia-decision`) attesting that the named verifier ran the checks independently of the
# implementation, bound to the exact PR head. Account membership does not by itself prove
# independence (a login can be shared): the PO's attestation does, and the engine enforces
# that it is present, true and made by the comment's author. It reuses this module's
# provenance, immutability and newest-authoritative-no-fallback rules; it is not a
# `dia-review` type and never stands in for configured CI (`dia_gh`/`dia_release` consult
# it only when no required workflow is configured).
# ---------------------------------------------------------------------------

# How a release on valid no-CI evidence is described: never as CI success.
NO_CI_LABEL = (
    "no-CI verification (verifier and PO attestation of independent verification at the "
    "exact head); not CI"
)
NO_CI_FIELDS = {
    "v", "head", "verifier", "checks", "verdict", "independentOfImplementation", "attestedBy",
}
NO_CI_CHECK_FIELDS = {"name", "command", "result", "detail"}
_HEX40_RE = re.compile(r"^[0-9a-f]{40}$")


def no_ci_settings(config: dict | None = None) -> dict:
    """The `required_ci.no_ci` settings from `config` (the `required_ci` section, or the
    `no_ci` dict itself); the loaded config when omitted. Absent means disabled."""
    if config is None:
        import dia_config

        config = dia_config.section("required_ci", {}) or {}
    inner = config.get("no_ci") if isinstance(config.get("no_ci"), dict) else config
    return inner if isinstance(inner, dict) and "enabled" in inner else {"enabled": False}


def parse_no_ci_evidence(body: str) -> dict | None:
    """The strictly validated `dia-no-ci` block of a comment body, None if absent."""
    try:
        obj = try_extract_marker(body, "dia-no-ci")
    except MarkerError as exc:
        raise EnvelopeError(str(exc)) from exc
    if obj is None:
        return None
    _check_fields(obj, NO_CI_FIELDS, "dia-no-ci")
    if obj["v"] != 1 or isinstance(obj["v"], bool):
        raise EnvelopeError(f"dia-no-ci: unsupported v={obj['v']!r}")
    if not isinstance(obj["head"], str) or not _HEX40_RE.match(obj["head"]):
        raise EnvelopeError("dia-no-ci: head must be a 40-hex commit SHA")
    if not isinstance(obj["verifier"], str) or not obj["verifier"].strip():
        raise EnvelopeError("dia-no-ci: verifier is required (name the actual verifier)")
    if obj["independentOfImplementation"] is not True:
        raise EnvelopeError(
            "dia-no-ci: independentOfImplementation must be the boolean true (the Product "
            "Owner attests the verification was independent of the implementation)"
        )
    if not isinstance(obj["attestedBy"], str) or not obj["attestedBy"].strip():
        raise EnvelopeError("dia-no-ci: attestedBy (the attesting Product Owner login) is required")
    if obj["verdict"] not in {"pass", "fail"}:
        raise EnvelopeError(f"dia-no-ci: invalid verdict {obj['verdict']!r}")
    if not isinstance(obj["checks"], list):
        raise EnvelopeError("dia-no-ci: checks must be a list")
    for check in obj["checks"]:
        if not isinstance(check, dict):
            raise EnvelopeError(f"dia-no-ci: malformed check {check!r}")
        _check_fields(check, NO_CI_CHECK_FIELDS, "dia-no-ci check")
        if not isinstance(check["name"], str) or not check["name"].strip():
            raise EnvelopeError("dia-no-ci: every check needs a name")
        if not isinstance(check["command"], str) or not isinstance(check["detail"], str):
            raise EnvelopeError("dia-no-ci: check command and detail must be strings")
        if check["result"] not in {"pass", "fail"}:
            raise EnvelopeError(f"dia-no-ci: invalid check result {check['result']!r}")
    return obj


def check_no_ci_evidence(evidence: dict, head: str, no_ci: dict) -> None:
    """Raise EnvelopeError unless `evidence` (already parsed) satisfies the no-CI policy for
    `head`: path enabled, the Product Owner's attestation of independent verification present
    and true, same head, verdict pass, at least one check, every check pass, and every
    configured check name present."""
    if no_ci.get("enabled") is not True:
        raise EnvelopeError(
            "no-CI verification is not enabled: set required_ci.no_ci.enabled (a Product Owner "
            "decision recorded in required_ci.no_ci.approved)"
        )
    if evidence.get("independentOfImplementation") is not True or not str(
        evidence.get("attestedBy") or ""
    ).strip():
        raise EnvelopeError(
            "no-CI evidence lacks the Product Owner's attestation of independent verification "
            "(independentOfImplementation true and attestedBy); without genuine independent "
            "verification the release is blocked"
        )
    if evidence.get("head") != head:
        raise EnvelopeError(
            f"no-CI evidence is for head {evidence.get('head')!r}, not the current PR head {head!r}"
        )
    checks = evidence.get("checks") or []
    if evidence.get("verdict") != "pass" or not checks or any(c.get("result") != "pass" for c in checks):
        raise EnvelopeError("no-CI evidence does not pass: verdict and every check must be 'pass'")
    missing = sorted(set(no_ci.get("checks") or []) - {c.get("name") for c in checks})
    if missing:
        raise EnvelopeError(f"no-CI evidence lacks the configured check(s): {missing}")


def select_no_ci_evidence(
    comments: list[dict],
    repository: str,
    subject: int,
    head: str,
    config: dict | None = None,
    human_owner_logins=None,
) -> tuple[dict, dict]:
    """Return (evidence, comment): the newest `dia-no-ci` comment on PR `subject`, valid for
    `head`, authored by a `human_owner_github_logins` account (the loaded config's when
    `human_owner_logins` is omitted) that is also the evidence's `attestedBy`. Same discipline as `select_authoritative_review`: the whole oldest-first stream is
    examined, every comment carrying the marker is relevant, the LAST one decides, and an
    invalid, edited, foreign-provenance, other-head, failed or incomplete newest one fails
    closed with no fallback to an earlier valid one. Raises GateError('missing') when there is
    none, EnvelopeError otherwise."""
    no_ci = no_ci_settings(config)
    if no_ci.get("enabled") is not True:
        check_no_ci_evidence({}, head, no_ci)  # raises the "not enabled" reason
    if human_owner_logins is None:
        import dia_config

        human_owner_logins = dia_config.section("human_owner_github_logins", []) or []
    last: tuple[str, object] | None = None
    for c in comments:
        if not find_fenced_blocks(c.get("body") or "", "dia-no-ci"):
            continue
        try:
            evidence = parse_no_ci_evidence(c.get("body") or "")
            if not _belongs_to(c, repository, subject):
                raise EnvelopeError(f"dia-no-ci comment {c.get('id')} fails repository/PR provenance")
            if not _is_immutable(c):
                raise EnvelopeError(f"dia-no-ci comment {c.get('id')} was edited after posting")
            author = c.get("author_login")
            if not _is_human_owner(c, human_owner_logins):
                raise EnvelopeError(
                    f"dia-no-ci comment {c.get('id')} author {author!r} is not a configured human "
                    "owner (human_owner_github_logins): only a Product Owner's attestation of "
                    "independent verification counts"
                )
            if evidence["attestedBy"] != author:
                raise EnvelopeError(
                    f"dia-no-ci comment {c.get('id')}: attestedBy {evidence['attestedBy']!r} is not "
                    f"the comment author {author!r}"
                )
            check_no_ci_evidence(evidence, head, no_ci)
        except EnvelopeError as exc:
            last = ("invalid", exc)
            continue
        last = ("valid", (evidence, c))
    if last is None:
        raise GateError("missing", f"no dia-no-ci evidence found on #{subject}")
    if last[0] == "invalid":
        raise last[1]
    return last[1]
