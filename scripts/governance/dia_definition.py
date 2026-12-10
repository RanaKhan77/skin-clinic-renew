"""dia_definition.py — Feature-mode marker, stable task-plan keys, the
task-plan fingerprint (W2 / #291, spec §2.1, §2.8, §8), and the
Release-derived `dia-derived` authority binding (#431, FR-7/FR-15/FR-17),
the definition-time Release-derived implementation profile
(#431, FR-5/FR-6/FR-8/FR-12), and the governed conversion entry path and its
ten fail-closed preconditions (#431, FR-4/FR-2/FR-19, S6).

This module owns Feature/task DECLARATION contracts: what a Feature or task
declares about itself, and whether that declaration is well-formed and
resolvable.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import unicodedata
from collections import namedtuple
from pathlib import Path

import dia_config

from dia_markers import MarkerError, build_marker, try_extract_marker


class DefinitionError(RuntimeError):
    """A dia-mode/dia-task marker, or a task-plan reconciliation, is invalid."""


# ---------------------------------------------------------------------------
# Feature-mode `dia-mode` marker (spec §2.1, §2.8)
#
# The vocabulary is CLOSED (inv#74): exactly `fast-fix` and `release-derived`,
# and nothing else. Widening it is an explicit governed edit, never incidental
# — every other value is refused on BOTH write and read, so a body carrying an
# unrecognised mode fails closed instead of silently selecting a path. The
# marker's wire shape `{"v":1,"mode":<value>}` is unchanged by the widening.
# The Fast-Fix lane is retired (#798, PO item 15): `fast-fix` is still READ, so
# released Fast-Fix Features stay readable, and is never written.
# ---------------------------------------------------------------------------

FAST_FIX_MODE = "fast-fix"
RELEASE_DERIVED_MODE = "release-derived"

#: The closed set of Feature modes. The absence of a marker (the normal
#: Standard/High-Risk case) is NOT a member — it is represented by None.
DIA_MODES = (FAST_FIX_MODE, RELEASE_DERIVED_MODE)


def build_dia_mode_block(mode: str = RELEASE_DERIVED_MODE) -> str:
    """The exact fenced block `feature-define --release-derived`
    (`release-derived`) embeds in the parent Feature issue body. Any value
    outside the closed `DIA_MODES` set is refused, and so is `fast-fix`: the
    retired lane's marker is read, never written (#798)."""
    if mode not in DIA_MODES:
        raise DefinitionError(f"unsupported dia-mode {mode!r}")
    if mode == FAST_FIX_MODE:
        raise DefinitionError("the Fast-Fix lane is retired (#798): its marker is never written")
    return build_marker("dia-mode", {"v": 1, "mode": mode})


def extract_dia_mode(issue_body: str) -> dict | None:
    """Returns the parsed `{'v':1,'mode':<value>}` marker if present — `<value>`
    being one of the closed `DIA_MODES` set — or None if the Feature issue
    carries no `dia-mode` block at all (the normal Standard/High-Risk case).
    Raises DefinitionError if a block IS present but ambiguous or does not
    match the exact supported shape, an unrecognised mode value included —
    resumability must never guess at a malformed mode marker."""
    try:
        obj = try_extract_marker(issue_body, "dia-mode")
    except MarkerError as exc:
        raise DefinitionError(str(exc)) from exc
    if obj is None:
        return None
    if set(obj) != {"v", "mode"} or obj.get("v") != 1 or obj.get("mode") not in DIA_MODES:
        raise DefinitionError(f"malformed dia-mode marker: {obj!r}")
    return obj


# ---------------------------------------------------------------------------
# Stable `dia-task` key (spec §8)
# ---------------------------------------------------------------------------

_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")


def build_dia_task_block(key: str) -> str:
    """The exact fenced block `task-plan` embeds in each created task's body."""
    if not isinstance(key, str) or not _KEY_RE.match(key):
        raise DefinitionError(f"invalid task key {key!r}")
    return build_marker("dia-task", {"v": 1, "key": key})


def extract_dia_task_key(issue_body: str) -> str | None:
    """Returns the stable key from a task issue's body, or None if absent
    (a task that hasn't been given a key yet). Raises DefinitionError on an
    ambiguous or malformed marker."""
    try:
        obj = try_extract_marker(issue_body, "dia-task")
    except MarkerError as exc:
        raise DefinitionError(str(exc)) from exc
    if obj is None:
        return None
    if (
        set(obj) != {"v", "key"}
        or obj.get("v") != 1
        or not isinstance(obj.get("key"), str)
        or not _KEY_RE.match(obj["key"])
    ):
        raise DefinitionError(f"malformed dia-task marker: {obj!r}")
    return obj["key"]


def reconcile_tasks_by_key(
    existing_tasks: list[tuple[int, str]],
    planned_keys: list[str],
) -> dict[str, int | None]:
    """Reconcile a planned set of stable task keys against the Feature's
    existing native sub-issues, by KEY ONLY — never by title text, so a
    re-run of `task-plan` never creates a duplicate task.

    `existing_tasks`: [(issue_number, issue_body), ...] for the Feature's
    current sub-issues (however many; may include tasks with no key yet).
    Every element must be such a pair (positive int, str); anything else
    raises DefinitionError; a dict is never accepted.
    `planned_keys`: the stable keys this task-plan run intends to create or
    reuse (e.g. ['W1', 'W2', ...]).

    Returns {key: issue_number_or_None} — None means no existing task carries
    this key, so `task-plan` must create a new one. Fails closed
    (DefinitionError) if:
    - a planned key does not satisfy the same key contract as `dia-task`
      (`_KEY_RE`);
    - `planned_keys` itself contains the same key twice (never silently
      collapsed into one dict entry — that would hide an ambiguous plan);
    - two EXISTING tasks carry the SAME key, since that can never be
      unambiguously reconciled."""
    seen_planned: set[str] = set()
    for key in planned_keys:
        if not isinstance(key, str) or not _KEY_RE.match(key):
            raise DefinitionError(f"invalid planned task key {key!r}")
        if key in seen_planned:
            raise DefinitionError(
                f"duplicate planned task key {key!r} — cannot reconcile an ambiguous plan"
            )
        seen_planned.add(key)

    # Materialize once: a generator or iterator would be consumed by the validation below and
    # the loop after it would see nothing, silently answering "no existing task".
    existing_tasks = list(existing_tasks)
    for item in existing_tasks:
        if not (isinstance(item, (tuple, list)) and len(item) == 2
                and isinstance(item[0], int) and not isinstance(item[0], bool)
                and item[0] > 0 and isinstance(item[1], str)):
            raise DefinitionError(
                "existing_tasks must be (issue_number, issue_body) pairs "
                "(positive int, str); got " + repr(item)[:80]
            )

    key_to_issue: dict[str, int] = {}
    for number, body in existing_tasks:
        key = extract_dia_task_key(body)
        if key is None:
            continue
        if key in key_to_issue:
            raise DefinitionError(
                f"duplicate dia-task key {key!r} on both #{key_to_issue[key]} and #{number} — "
                "cannot reconcile unambiguously"
            )
        key_to_issue[key] = number
    return {key: key_to_issue.get(key) for key in planned_keys}


# ---------------------------------------------------------------------------
# Task-plan fingerprint (spec §8) — deterministic normalization
# ---------------------------------------------------------------------------


def normalize_text(text: str) -> str:
    """§8 normalize(): normalize line endings to `\\n`; NFC Unicode; collapse
    runs of horizontal whitespace (space/tab) to a single space (newlines are
    NOT collapsed into spaces — line-ending normalization already reduced
    each one to a canonical single `\\n`); strip leading/trailing whitespace.
    Semantic case is preserved throughout."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    normalized = unicodedata.normalize("NFC", normalized)
    normalized = re.sub(r"[ \t\f\v]+", " ", normalized)
    normalized = re.sub(r" ?\n ?", "\n", normalized)
    return normalized.strip()


def _canonical_json_bytes(obj) -> bytes:
    # Self-contained (not imported from dia_cutover.py) to keep W2 modules
    # fully decoupled from W1 internals; the two implementations must still
    # agree byte-for-byte with the frozen spec's "UTF-8, sorted keys, no
    # insignificant whitespace" canonical form.
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def compute_task_plan_fingerprint(tasks: list[dict], edges: list[list[int]]) -> str:
    """§8 / AC7: sha256(canonical_json({tasks, edges})) where each task is
    exactly {n, key, body} — the task's issue number, stable key, and
    COMPLETE normalized issue body. Acceptance criteria are never separately
    extracted or hashed; they are already part of the canonical body.

    `tasks`: [{'n': int, 'key': str, 'body': str}, ...] — `body` is the RAW,
    complete issue body; normalization happens inside this function.
    `edges`: [[blockedIssue, blockingIssue], ...] directed dependency pairs.

    Tasks are ordered by issue number ascending; edges are sorted lexically.
    The fingerprint is stable across re-reads of unchanged tasks and changes
    if, and only if, a task number, stable key, normalized body, or a
    dependency edge changes."""
    norm_tasks = sorted(
        ({"n": t["n"], "key": t["key"], "body": normalize_text(t["body"])} for t in tasks),
        key=lambda t: t["n"],
    )
    norm_edges = sorted([int(a), int(b)] for a, b in edges)
    payload = {"tasks": norm_tasks, "edges": norm_edges}
    return hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()


# ---------------------------------------------------------------------------
# The planning package id (Feature #443, NR-8).
#
# A Feature's planning package is its requirements, its design and its task
# plan, reviewed together once and approved once. This is its identity: the
# `dia-review`'s `reviewedRevision` carries it at review time, and the gate
# compares that against the id computed now. Plain equality is the whole
# freshness model — there is no lineage trailer, no authorized-delta and no
# ancestry check, because a package the review did not cover simply has a
# different id.
#
# The task-plan component is the EXISTING `compute_task_plan_fingerprint`
# above, which is why this id binds task BODIES — they live in GitHub issues,
# so no git revision can see them.
# ---------------------------------------------------------------------------

#: The literal occupying a component slot the package genuinely does not have —
#: a Release-derived Feature's absent Feature-local PRD (NR-9), or a package
#: read before its task plan exists.
PACKAGE_COMPONENT_ABSENT = "none"


def compute_planning_package_id(prd_sha, spec_sha, task_plan_fingerprint) -> str:
    """NR-8: the sha256 of the three components, newline-joined in that fixed
    order, as 64 hex characters. An absent component is the literal
    :data:`PACKAGE_COMPONENT_ABSENT`.

    * `prd_sha` — the commit SHA of the Feature-local `PRD.md`, or `"none"`
      for a Release-derived Feature, whose absent Feature-local PRD is
      legitimate rather than a gap (NR-9).
    * `spec_sha` — the commit SHA of `tech-spec.md`; for a Release-derived
      Feature that file IS the derived profile, so the profile revision
      occupies this slot and Release-derived follows NR-8 through this same
      call with no branch of its own.
    * `task_plan_fingerprint` — the value
      :func:`compute_task_plan_fingerprint` returned over the Feature's
      current task bodies and dependency edges.

    The order is fixed so that two packages differing only in which document
    a revision belongs to can never collide.
    """
    components = [
        PACKAGE_COMPONENT_ABSENT if c is None else str(c)
        for c in (prd_sha, spec_sha, task_plan_fingerprint)
    ]
    return hashlib.sha256("\n".join(components).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Task-body markers. task-plan renders these INTO each task body before
# computing the task-plan fingerprint, so the existing fingerprint (spec §8) is
# their sole binding mechanism — any edit after approval changes the
# fingerprint and forces re-review. A task body declares ONE thing about its
# own assurance — its `dia-risk` case, below.
# ---------------------------------------------------------------------------


def _extract(body: str, tag: str):
    try:
        return try_extract_marker(body, tag)
    except MarkerError as exc:
        raise DefinitionError(f"malformed {tag} block: {exc}") from exc


# ---------------------------------------------------------------------------
# The `dia-risk` task-body declaration (Feature #443, NR-1).
#
# ONE marker, rendered by `task-plan` into each task body and read back through
# the EXISTING `dia_markers` parser. There is no second parser and no
# classification module: the declaration is an input to
# `dia_implement.resolve_risk_case`, which is where the resolution rules live,
# beside the `HIGH_RISK_PATH_PREFIXES` classifier they reuse.
#
# The vocabulary is CLOSED (inv#74), shaped on the `dia-mode` precedent at the
# top of this module: every value outside the set is refused on WRITE, and on
# READ an out-of-set value is surfaced verbatim so `resolve_risk_case` can
# apply its rule 3 to it rather than this module silently choosing a lane.
# ---------------------------------------------------------------------------

#: The closed risk-case set (NR-1). `dia_implement.RISK_CASES` carries the same
#: tuple so that pure module never has to import this one; a governance test
#: asserts the two stay identical.
RISK_CASES = ("docs-config", "ordinary", "high-risk")


def build_dia_risk_block(case) -> str:
    """Render the task body's single `dia-risk` marker. Refuses any value
    outside :data:`RISK_CASES` — a task cannot declare a case the workflow has
    no obligations for, and a typo cannot silently become a lighter lane."""
    if not isinstance(case, str) or case not in RISK_CASES:
        raise DefinitionError(
            f"unknown dia-risk case {case!r} — the closed set is {list(RISK_CASES)}"
        )
    return build_marker("dia-risk", {"v": 1, "case": case})


def extract_dia_risk(body: str) -> str | None:
    """Read the declared risk case back out of a task body, or None when there
    is no usable declaration.

    None covers all three of NR-1 rule 3's "unparseable" shapes — no marker at
    all, an ambiguous/invalid block, and a payload with no string `case` — and
    is deliberately NOT an error: `resolve_risk_case` maps a missing
    declaration to `ordinary`, so a broken marker lands on the safe lane rather
    than failing the run or, worse, being read as `docs-config`.

    An out-of-set but well-formed string (e.g. `"trivial"`) is returned
    VERBATIM. Laundering it into a known value here would move the closed-set
    decision away from the single place that makes it."""
    try:
        obj = _extract(body, "dia-risk")
    except DefinitionError:
        return None
    if obj is None:
        return None
    case = obj.get("case")
    return case if isinstance(case, str) else None


# ---------------------------------------------------------------------------
# #710 planning markers — `dia-schedule` (task body) and `dia-concurrency`
# (design slot) (A7, D1/B10). The `dia-claims` marker is retired (#798).
#
# Each is a CLOSED schema (inv#74 governed widening) read through the one
# `dia_markers` parser. Every value outside the schema is refused on WRITE. On
# READ, absence and malformation are the same thing and map to the fail-closed
# default: `exposesDecision: false`, and a concurrency limit of 1. A broken
# marker can therefore only ever serialise work, never authorise concurrency.
# ---------------------------------------------------------------------------

DIA_SCHEDULE_TAG = "dia-schedule"
DIA_CONCURRENCY_TAG = "dia-concurrency"


#: The closed set of authorised concurrency limits (D1). Absence means 1.
CONCURRENCY_LIMITS = (1, 2, 3)


def build_dia_schedule_block(exposes_decision) -> str:
    """Render the optional `dia-schedule` marker (A7); a non-boolean is refused."""
    if not isinstance(exposes_decision, bool):
        raise DefinitionError(
            f"dia-schedule: exposesDecision must be a boolean, got {exposes_decision!r}"
        )
    return build_marker(DIA_SCHEDULE_TAG, {"v": 1, "exposesDecision": exposes_decision})


def extract_dia_schedule(body: str) -> bool:
    """``exposesDecision``, or False when the block is absent or malformed."""
    try:
        obj = try_extract_marker(body or "", DIA_SCHEDULE_TAG)
    except MarkerError:
        return False
    if (
        obj is None
        or set(obj) != {"v", "exposesDecision"}
        or obj["v"] != 1
        or isinstance(obj["v"], bool)
        or not isinstance(obj["exposesDecision"], bool)
    ):
        return False
    return obj["exposesDecision"]


def _is_concurrency_limit(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value in CONCURRENCY_LIMITS


def build_dia_concurrency_block(max_parallel_tasks) -> str:
    """Render the design-slot `dia-concurrency` marker (D1); a limit outside
    ``{1, 2, 3}`` is refused."""
    if not _is_concurrency_limit(max_parallel_tasks):
        raise DefinitionError(
            f"dia-concurrency: maxParallelTasks must be one of {list(CONCURRENCY_LIMITS)}, "
            f"got {max_parallel_tasks!r}"
        )
    return build_marker(DIA_CONCURRENCY_TAG, {"v": 1, "maxParallelTasks": max_parallel_tasks})


def read_dia_concurrency(text: str) -> int:
    """The authorised ``maxParallelTasks`` in a design slot: 1 when no block is
    present, and `DefinitionError` when a block IS present but ambiguous or
    outside the closed schema — what lane acquisition refuses on (B1)."""
    try:
        obj = try_extract_marker(text or "", DIA_CONCURRENCY_TAG)
    except MarkerError as exc:
        raise DefinitionError(f"dia-concurrency: {exc}") from exc
    if obj is None:
        return 1
    if (
        set(obj) != {"v", "maxParallelTasks"}
        or obj["v"] != 1
        or isinstance(obj["v"], bool)
        or not _is_concurrency_limit(obj["maxParallelTasks"])
    ):
        raise DefinitionError(
            f"dia-concurrency: {obj!r} is outside the closed schema; maxParallelTasks is one of "
            f"{list(CONCURRENCY_LIMITS)}"
        )
    return obj["maxParallelTasks"]


def extract_dia_concurrency(text: str) -> int:
    """The authorised ``maxParallelTasks`` in a design slot, or 1 when the
    block is absent, ambiguous or malformed. Only 1, 2 or 3 is ever returned."""
    try:
        return read_dia_concurrency(text)
    except DefinitionError:
        return 1


# ---------------------------------------------------------------------------
# `dia-derived` authority binding + fail-closed Release-authority-epoch reader
# (Feature #431 / F431-T2 — FR-7, FR-15, FR-17, review item S8)
#
# A Release-derived Feature inherits its product authority from a FROZEN
# Release authority epoch instead of a Feature-local PRD. The binding is
# committed in git inside the derived profile
# (`<feature_docs_dir>/<id>/tech-spec.md`) and the issue-body `dia-mode` marker is
# the machine-locatable pointer to it; the two must agree, and disagreement
# fails closed.
#
# Two properties are structural rather than conventional:
#
# * EXACTLY ONE immutable epoch binds every authority. Authority entries carry
#   a path and what it governs — never their own pinned revision — so there is
#   no shape in which a per-document revision can be expressed.
# * Every failure mode fails CLOSED with a distinguishable reason. This is an
#   explicit DEPARTURE from the then-nearest in-repo precedent, the retired
#   `dia_canon_audit.commit_exists`, which returned ``None`` when git was
#   unavailable so its caller SKIPPED the check. FR-15's first machine-enforced
#   condition is exactly "a nonexistent or unresolvable Release authority
#   epoch", so a skipped check would silently satisfy it.
#
# Marker transport is `dia_markers` as-is — strict single-block,
# duplicate-key-rejecting JSON. No second marker parser exists.
# ---------------------------------------------------------------------------

DIA_DERIVED_TAG = "dia-derived"

#: The exact field set of a `dia-derived` block. Closed on both sides: a
#: missing field and an extra field are equally malformed, which is what makes
#: a smuggled per-document revision (`prdRevision`, `authorityEpochs`, ...)
#: impossible to express.
DERIVED_FIELDS = (
    "v",
    "release",
    "releaseFeature",
    "milestone",
    "authorityEpoch",
    "authorities",
    "implements",
    "escalations",
)

#: An authority entry declares WHERE authority lives and WHAT it governs. It
#: carries no revision of its own — the single `authorityEpoch` binds it.
AUTHORITY_FIELDS = ("path", "governs")

# Machine-distinguishable refusal reasons (FR-15 "the reported reason").
EPOCH_GIT_UNAVAILABLE = "git-unavailable"
EPOCH_GIT_ERROR = "git-error"
EPOCH_UNRESOLVABLE = "unresolvable-epoch"
EPOCH_PATH_ABSENT = "path-absent-at-epoch"
BINDING_MALFORMED = "malformed-derived-binding"
BINDING_MODE_DISAGREEMENT = "mode-binding-disagreement"
BINDING_OPEN_ESCALATIONS = "open-escalations"

#: Overridable so the git-unavailable path is drivable in a test without
#: stubbing this module's own logic.
GIT_EXECUTABLE = "git"
GIT_TIMEOUT_SECONDS = 30

_EPOCH_RE = re.compile(r"^[0-9a-f]{40}$")


class DerivedBindingError(DefinitionError):
    """A fail-closed refusal from the Release-derived authority binding.

    Carries a machine-distinguishable ``reason`` (one of the module's
    ``EPOCH_*`` / ``BINDING_*`` constants) so a caller can report WHICH
    condition refused, not merely that something did. It subclasses
    ``DefinitionError``, so every existing ``except DefinitionError`` site
    keeps working unchanged."""

    def __init__(self, reason: str, message: str):
        super().__init__(f"{reason}: {message}")
        self.reason = reason


def _nonempty_str(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _malformed(message: str):
    raise DerivedBindingError(BINDING_MALFORMED, message)


def _validate_derived_payload(obj):
    """Fail closed unless `obj` is exactly a well-formed `dia-derived` payload.
    Returns it unchanged on success. Namespace VALIDITY of the `implements`
    keys (the FR-15a registry) is a separate concern and is not decided here;
    this is the shape contract only."""
    if not isinstance(obj, dict):
        _malformed(f"dia-derived must be a JSON object, got {type(obj).__name__}")
    if set(obj) != set(DERIVED_FIELDS):
        _malformed(
            f"dia-derived must carry exactly the fields {list(DERIVED_FIELDS)}, got {sorted(obj)}"
        )
    if isinstance(obj["v"], bool) or obj["v"] != 1:
        _malformed(f"dia-derived v must be 1, got {obj['v']!r}")
    for field in ("release", "releaseFeature", "milestone"):
        if not _nonempty_str(obj[field]):
            _malformed(f"dia-derived {field} must be a non-empty string, got {obj[field]!r}")

    epoch = obj["authorityEpoch"]
    if not isinstance(epoch, str) or not _EPOCH_RE.match(epoch):
        _malformed(
            "dia-derived authorityEpoch must be exactly ONE immutable 40-hex commit "
            f"SHA (lowercase, unabbreviated), got {epoch!r}"
        )

    authorities = obj["authorities"]
    if not isinstance(authorities, list):
        _malformed(f"dia-derived authorities must be a list, got {type(authorities).__name__}")
    for entry in authorities:
        if not isinstance(entry, dict) or set(entry) != set(AUTHORITY_FIELDS):
            _malformed(
                f"each authority entry must carry exactly {list(AUTHORITY_FIELDS)} — one "
                f"epoch binds them all, so an entry never pins its own revision; got {entry!r}"
            )
        if not _nonempty_str(entry["path"]):
            _malformed(f"authority path must be a non-empty string, got {entry['path']!r}")
        governs = entry["governs"]
        if not isinstance(governs, list) or not all(_nonempty_str(g) for g in governs):
            _malformed(f"authority governs must be a list of non-empty strings, got {governs!r}")

    implements = obj["implements"]
    if not isinstance(implements, dict):
        _malformed(f"dia-derived implements must be a JSON object, got {implements!r}")
    for namespace, identifiers in implements.items():
        if not _nonempty_str(namespace):
            _malformed(f"implements namespace must be a non-empty string, got {namespace!r}")
        if not isinstance(identifiers, list) or not all(_nonempty_str(i) for i in identifiers):
            _malformed(
                f"implements[{namespace!r}] must be a list of non-empty identifier "
                f"strings, got {identifiers!r}"
            )

    escalations = obj["escalations"]
    if not isinstance(escalations, list) or not all(_nonempty_str(e) for e in escalations):
        _malformed(f"dia-derived escalations must be a list of strings, got {escalations!r}")
    return obj


def build_dia_derived_block(
    *,
    release: str,
    release_feature: str,
    milestone: str,
    authority_epoch: str,
    authorities,
    implements,
    escalations=(),
) -> str:
    """The exact fenced block `feature-define --release-derived` commits into
    the derived profile. Refuses anything the parser would refuse, so a
    malformed binding cannot be written in the first place.

    `escalations` MAY be non-empty here: recording an open escalation is
    legitimate. Proceeding with one is not — that is refused by
    `validate_derived_binding`."""
    payload = {
        "v": 1,
        "release": release,
        "releaseFeature": release_feature,
        "milestone": milestone,
        "authorityEpoch": authority_epoch,
        "authorities": list(authorities) if isinstance(authorities, tuple) else authorities,
        "implements": implements,
        "escalations": list(escalations) if isinstance(escalations, tuple) else escalations,
    }
    _validate_derived_payload(payload)
    return build_marker(DIA_DERIVED_TAG, payload)


def extract_dia_derived(profile_text: str) -> dict | None:
    """Returns the parsed `dia-derived` binding from a derived profile, or None
    if the profile carries no such block at all. Raises DerivedBindingError (a
    DefinitionError) if a block IS present but ambiguous — more than one block
    in one file — not valid JSON, carries a duplicate JSON key, or does not
    match the exact documented shape. A bad binding is never silently treated
    as absent."""
    try:
        obj = try_extract_marker(profile_text, DIA_DERIVED_TAG)
    except MarkerError as exc:
        raise DerivedBindingError(BINDING_MALFORMED, str(exc)) from exc
    if obj is None:
        return None
    return _validate_derived_payload(obj)


def validate_derived_binding(issue_body: str, profile_text: str) -> dict | None:
    """The FR-15 authority-binding gate.

    Returns the validated binding for a Release-derived Feature, or None for an
    ordinary Feature that declares neither a `release-derived` mode nor a
    binding block. Fails closed when:

    * the issue body declares `release-derived` but the profile carries no
      binding block, or the profile carries a binding block while the issue
      body does not declare `release-derived` — either way the two
      declarations disagree and the authoritative one cannot be determined;
    * the binding is malformed (via `extract_dia_derived`), or the `dia-mode`
      marker itself is malformed (via `extract_dia_mode`);
    * `escalations` is non-empty — an open escalation blocks the Feature."""
    mode = extract_dia_mode(issue_body)
    binding = extract_dia_derived(profile_text)
    declared = mode is not None and mode.get("mode") == RELEASE_DERIVED_MODE
    if declared and binding is None:
        raise DerivedBindingError(
            BINDING_MODE_DISAGREEMENT,
            "the issue body declares dia-mode release-derived but the profile carries "
            "no committed dia-derived binding block",
        )
    if binding is not None and not declared:
        raise DerivedBindingError(
            BINDING_MODE_DISAGREEMENT,
            "the profile carries a committed dia-derived binding block but the issue "
            f"body does not declare dia-mode {RELEASE_DERIVED_MODE!r} (got {mode!r})",
        )
    if binding is None:
        return None
    if binding["escalations"]:
        raise DerivedBindingError(
            BINDING_OPEN_ESCALATIONS,
            f"{len(binding['escalations'])} open escalation(s) must be resolved before "
            f"this Feature proceeds: {binding['escalations']!r}",
        )
    return binding


def _run_git(repo_root, args: list) -> subprocess.CompletedProcess:
    """Run one git command, translating every way the invocation itself can
    fail into a fail-closed refusal. Nothing here returns a sentinel the caller
    could mistake for success."""
    try:
        return subprocess.run(
            [GIT_EXECUTABLE, "-C", str(repo_root), *args],
            capture_output=True,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise DerivedBindingError(
            EPOCH_GIT_ERROR, f"git timed out after {GIT_TIMEOUT_SECONDS}s: {exc}"
        ) from exc
    except OSError as exc:
        raise DerivedBindingError(
            EPOCH_GIT_UNAVAILABLE,
            f"cannot run {GIT_EXECUTABLE!r}: {exc} — the Release authority epoch cannot "
            "be resolved, and an unresolvable epoch is refused, never skipped",
        ) from exc


def _stderr(proc: subprocess.CompletedProcess) -> str:
    return (proc.stderr or b"").decode("utf-8", "replace").strip()


def read_path_at_epoch(repo_root, epoch: str, path: str) -> str:
    """Read `path` as it stood at the immutable commit `epoch`, and at NO other
    revision. Returns the file's text.

    Reads are bound to the epoch, so advancing the integration tip — or a dirty
    worktree — cannot change what an already-bound Feature resolves. `epoch`
    must be an unabbreviated lowercase 40-hex SHA: a ref, a branch name or a
    ref expression is refused rather than resolved, because resolving one would
    be repository-tip tracking (FR-17).

    Every failure raises DerivedBindingError with a distinguishable `reason`:
    `unresolvable-epoch`, `path-absent-at-epoch`, `git-error`, or
    `git-unavailable`."""
    if not isinstance(epoch, str) or not _EPOCH_RE.match(epoch):
        raise DerivedBindingError(
            EPOCH_UNRESOLVABLE,
            f"{epoch!r} is not an immutable 40-hex commit SHA — a ref, branch or "
            "abbreviated id is never resolved, because the binding must not track the "
            "repository tip",
        )
    if not _nonempty_str(path):
        raise DerivedBindingError(EPOCH_PATH_ABSENT, f"invalid authority path {path!r}")

    verify = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"{epoch}^{{commit}}"])
    if verify.returncode == 1:
        raise DerivedBindingError(
            EPOCH_UNRESOLVABLE, f"{epoch} does not resolve to a commit in {repo_root}"
        )
    if verify.returncode != 0:
        raise DerivedBindingError(
            EPOCH_GIT_ERROR,
            f"git rev-parse failed with exit {verify.returncode} in {repo_root}: "
            f"{_stderr(verify)}",
        )

    exists = _run_git(repo_root, ["cat-file", "-e", f"{epoch}:{path}"])
    if exists.returncode != 0:
        raise DerivedBindingError(
            EPOCH_PATH_ABSENT, f"{path!r} does not exist at {epoch}: {_stderr(exists)}"
        )

    show = _run_git(repo_root, ["show", f"{epoch}:{path}"])
    if show.returncode != 0:
        raise DerivedBindingError(
            EPOCH_GIT_ERROR,
            f"git show failed with exit {show.returncode} for {path!r} at {epoch}: "
            f"{_stderr(show)}",
        )
    try:
        return show.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DerivedBindingError(
            EPOCH_GIT_ERROR, f"{path!r} at {epoch} is not valid UTF-8: {exc}"
        ) from exc


def read_authority_at_epoch(repo_root, binding: dict, path: str) -> str:
    """Read an authority document at the epoch the `binding` bound. The binding
    is revalidated first, so a half-checked dict cannot reach a read, and there
    is no argument by which a caller could ask for HEAD instead."""
    validated = _validate_derived_payload(binding)
    return read_path_at_epoch(repo_root, validated["authorityEpoch"], path)


# ---------------------------------------------------------------------------
# FR-15a / FR-15b namespace registry + epoch-bound identifier existence
# (Feature #431 / F431-T3 — review item S3)
#
# For every identifier a Release-derived Feature declares it consumes, this
# answers ONE question: does that identifier have an authoritative DEFINITION
# in its authoritative document, at the bound Release authority epoch? That is
# existence only. Whether a design complies with, weakens, redefines or
# supersedes what the identifier says is FR-16, and it belongs to the
# independent reviewer -- no such judgement is made, attempted or claimed here,
# and no LLM, document-dependency engine or corpus model exists in this path.
#
# TWO SIDES, DELIBERATELY ASYMMETRIC:
#
# * The REFERENCE side is STRUCTURED, never scraped. Consumed identifiers are
#   read from the `dia-derived` block's `implements` map, already grouped by
#   namespace key. Profile prose is never searched for identifiers.
# * Only the DEFINITION side parses a document, and it parses it structurally.
#
# DEFINITION VERSUS MENTION is reused from the invariant-reference check
# (`validate_workflow.validate_invariant_refs`, relocated there by #443/NR-10)
# as a DESIGN PATTERN, in shape only. Its definition-line regex is NOT copied:
# that regex models `inv#<id>` followed by `:`/em-dash/`(`, a shape none of
# these six documents use, so a validator built on it would fail closed on every
# valid reference here. It is neither imported nor called from here.
#
# The shape reused is "the identifier is the LEADING SUBJECT of a structural
# unit", generalised to the three structures the real documents actually use at
# the epoch (see DEFINITION_SHAPES). Because a definition can only ever be the
# LEADING token of its unit, the left-boundary hazard is closed by
# construction: `inv#DR-03` can never define `R-03`, and `FR-4` can never
# define `R-4`, because in each case something precedes the identifier. The
# right boundary is checked explicitly, so `R-10` never satisfies `R-1` and
# `TS-30a` never satisfies `TS-30`.
#
# `R-n` AND `Rn` ARE PERMANENTLY DISTINCT when a project configures both. `R-5` is a
# baseline decision in the capability baseline; `R5` is a responsibility in the
# target architecture. They live under different
# `implements` keys, match different patterns and resolve against different
# documents. The two namespaces never share a lookup.
#
# A REGISTRY PATH IS EXACT. A path "corrected" by dropping or adding a suffix the
# document does not carry names a path that does not exist at the epoch and is
# refused.
#
# OBSERVED-SHAPE NOTE (reported, not silently absorbed). Every path below was
# verified to resolve at the epoch. The tech spec's S3 table names one
# definition shape per namespace; reading the real documents at the epoch shows
# each corpus mixes the three shapes below -- `TS-nn` is defined by section
# headings as well as table rows, `RM-*` by bold-led list items, `Q*` by
# bold-led paragraphs and one heading. The registry therefore pins the PATH and
# the identifier FORM per namespace and applies the same three structural
# shapes to all of them. No namespace and no path is invented.
# ---------------------------------------------------------------------------

#: The six authority documents, at the paths verified to resolve at the bound
#: epoch (read from `release_authority.paths` in the configuration).
_RELEASE_AUTHORITY_CONFIG = dia_config.section("release_authority", {}) or {}
_AUTHORITY_PATHS = _RELEASE_AUTHORITY_CONFIG.get("paths", {})

MVP_PRD_PATH = _AUTHORITY_PATHS.get("mvp_prd", "")
ACCEPTANCE_JOURNEYS_PATH = _AUTHORITY_PATHS.get("acceptance_journeys", "")
REASONER_GATEWAY_TECH_SPEC_PATH = _AUTHORITY_PATHS.get("reasoner_gateway_tech_spec", "")
RELEASE_1_BASELINE_PATH = _AUTHORITY_PATHS.get("release_1_baseline", "")
TARGET_ARCHITECTURE_PATH = _AUTHORITY_PATHS.get("target_architecture", "")
PRODUCT_PRINCIPLES_PATH = _AUTHORITY_PATHS.get("product_principles", "")

RELEASE_AUTHORITY_PATHS = (
    MVP_PRD_PATH,
    ACCEPTANCE_JOURNEYS_PATH,
    REASONER_GATEWAY_TECH_SPEC_PATH,
    RELEASE_1_BASELINE_PATH,
    TARGET_ARCHITECTURE_PATH,
    PRODUCT_PRINCIPLES_PATH,
)

#: The three structural units in which an identifier can be the leading
#: subject. Anything else is a mention.
DEFINITION_SHAPES = (
    "table-first-cell",  # `| TS-31a | ... |` -- SOLE occupant of its own first cell
    "markdown-heading",  # `### AJ-01 - title`, `### 14.1 TS-30a - ...`
    "leading-bold-run",  # `**PRD-H03 - ...**`, `3. **RM-2 ...**`
)

# Machine-distinguishable refusal reasons (FR-15 "the reported reason").
NAMESPACE_UNKNOWN = "unknown-implements-namespace"
IDENTIFIER_OUTSIDE_NAMESPACE = "identifier-outside-namespace"
IDENTIFIER_UNDEFINED = "identifier-undefined-at-epoch"

#: One FR-15a namespace.
#:
#: ``name``            stable namespace name;
#: ``implements_key``  the `dia-derived` `implements` key it is declared under;
#: ``path``            its authoritative document at the bound epoch;
#: ``pattern``         the canonical identifier form;
#: ``bare_pattern``    an accepted non-canonical form, or None;
#: ``canonical_prefix`` what a bare form is prefixed with before lookup.
Namespace = namedtuple(
    "Namespace",
    ("name", "implements_key", "path", "pattern", "bare_pattern", "canonical_prefix"),
)


def _namespace(name, key, path, pattern, bare=None, prefix=""):
    return Namespace(
        name=name,
        implements_key=key,
        path=path,
        pattern=re.compile(pattern),
        bare_pattern=re.compile(bare) if bare else None,
        canonical_prefix=prefix,
    )


#: All eleven FR-15a/FR-15b namespaces. Nothing here is inferred: each path was
#: read at the bound epoch and each identifier form was taken from the real
#: document. Nothing outside this tuple is a validated namespace.
NAMESPACE_REGISTRY = tuple(
    _namespace(
        entry["name"],
        entry["implements_key"],
        entry["path"],
        entry["pattern"],
        bare=entry.get("bare_pattern"),
        prefix=entry.get("canonical_prefix", ""),
    )
    for entry in _RELEASE_AUTHORITY_CONFIG.get("namespaces", [])
)

#: A character that may not directly follow an identifier: without this,
#: `R-1` would be satisfied by `R-10` and `TS-30` by `TS-30a`.
_IDENTIFIER_RIGHT_BOUNDARY = re.compile(r"[0-9A-Za-z_-]")

#: Markdown emphasis/code decoration, removed before a unit is compared.
_MARKDOWN_DECORATION = re.compile(r"(\*\*|__|`|\*|_)")

#: An ordered or unordered list marker introducing a bold-led definition.
_LIST_MARKER = re.compile(r"^\s*(?:\d+\.|[-*+])\s+")

#: A markdown ATX heading and its content.
_HEADING_LINE = re.compile(r"^\s{0,3}#{1,6}\s+(.*)$")

#: A leading section number inside a heading (`14.1 `, `12A.5 `, `10.2a `).
_HEADING_SECTION_NUMBER = re.compile(r"^[0-9]+[0-9A-Za-z.]*\s+")


def _undecorated(text: str) -> str:
    return _MARKDOWN_DECORATION.sub("", text).strip()


def _is_leading_subject(text: str, identifier: str) -> bool:
    """True when `identifier` opens `text` and the character that follows it
    ends the identifier token. Nothing may precede it -- that is the
    left-boundary rule, enforced by position rather than by lookbehind."""
    if not text.startswith(identifier):
        return False
    remainder = text[len(identifier) :]
    return remainder == "" or not _IDENTIFIER_RIGHT_BOUNDARY.match(remainder[0])


def _defines_as_table_first_cell(line: str, identifier: str) -> bool:
    """`| TS-31a | ... |` defines TS-31a. The identifier must be the SOLE
    occupant of its own FIRST cell: a multi-id cell (`| TS-01, TS-31a/b, TS-32 |`)
    is a mapping row, and an id in a later cell (`RS-26` inside the `RS-12` row)
    is a mention."""
    stripped = line.strip()
    if not stripped.startswith("|"):
        return False
    cells = stripped.split("|")
    if len(cells) < 3:
        return False
    return _undecorated(cells[1]) == identifier


def _defines_as_heading(line: str, identifier: str) -> bool:
    """`### AJ-01 - title` defines AJ-01, and `### 14.1 TS-30a - ...` defines
    TS-30a: a leading section number is skipped, nothing else is."""
    match = _HEADING_LINE.match(line)
    if match is None:
        return False
    content = _undecorated(match.group(1))
    return _is_leading_subject(content, identifier) or _is_leading_subject(
        _HEADING_SECTION_NUMBER.sub("", content), identifier
    )


def _defines_as_leading_bold_run(line: str, identifier: str) -> bool:
    """`**PRD-H03 - Authorization**` and `3. **RM-2 ...**` define their
    identifier. The bold run must OPEN the line (after an optional list
    marker), so an identifier bolded mid-sentence stays a mention."""
    body = _LIST_MARKER.sub("", line.rstrip("\n")).lstrip()
    if not body.startswith("**"):
        return False
    return _is_leading_subject(_undecorated(body[2:]).lstrip(), identifier)


_DEFINITION_MATCHERS = (
    _defines_as_table_first_cell,
    _defines_as_heading,
    _defines_as_leading_bold_run,
)


def line_defines_identifier(line: str, identifier: str) -> bool:
    """True when this single line is an authoritative DEFINITION of
    `identifier` under one of DEFINITION_SHAPES. A passing mention is never a
    definition: the baseline's own "no R-10 exists" sentence does not define
    `R-10`, and the tech spec's "TS-09 and TS-29 unused" does not define
    those."""
    if not _nonempty_str(line) or not _nonempty_str(identifier):
        return False
    return any(matcher(line, identifier) for matcher in _DEFINITION_MATCHERS)


def document_defines_identifier(document_text: str, identifier: str) -> bool:
    """True when `document_text` defines `identifier` on at least one line.
    Existence only -- what the definition SAYS is never inspected."""
    if not isinstance(document_text, str):
        return False
    return any(line_defines_identifier(line, identifier) for line in document_text.splitlines())


def resolve_namespace(implements_key: str, identifier: str) -> Namespace:
    """Resolve the registry entry an identifier belongs to, given the
    `implements` key it was declared under. Both must agree: an unknown key and
    an identifier whose form does not belong to that key's namespaces are each
    refused, with distinct reasons.

    This is where `R-5` and `R5` are kept apart. `R-5` declared under
    `responsibilities` is refused outright -- it is never looked up in the
    target architecture -- and `R5` declared under `baselineDecisions` is
    refused likewise."""
    candidates = [ns for ns in NAMESPACE_REGISTRY if ns.implements_key == implements_key]
    if not candidates:
        known = sorted({ns.implements_key for ns in NAMESPACE_REGISTRY})
        raise DerivedBindingError(
            NAMESPACE_UNKNOWN,
            f"{implements_key!r} is not an FR-15a namespace key; the registry is closed at {known}",
        )
    if isinstance(identifier, str):
        for namespace in candidates:
            if namespace.pattern.fullmatch(identifier):
                return namespace
            if namespace.bare_pattern is not None and namespace.bare_pattern.fullmatch(identifier):
                return namespace
    raise DerivedBindingError(
        IDENTIFIER_OUTSIDE_NAMESPACE,
        f"{identifier!r} is not an identifier of any namespace declared under "
        f"{implements_key!r} ({', '.join(ns.name for ns in candidates)})",
    )


def canonical_identifier(namespace: Namespace, identifier: str) -> str:
    """The form an identifier is looked up in. The PRD is written in the
    prefixed form (`PRD-H03`); the bare form (`H03`) occurs only as a
    parenthetical reference, so a bare reference is canonicalised BEFORE
    lookup and a bare form is never itself a definition."""
    if namespace.bare_pattern is not None and namespace.bare_pattern.fullmatch(identifier):
        return namespace.canonical_prefix + identifier
    return identifier


def validate_identifier_existence(repo_root, binding: dict) -> dict:
    """The FR-15a/FR-15b structural gate.

    For every identifier in the binding's `implements` map, resolve its
    namespace and assert it has a definition in that namespace's authoritative
    document AT THE BOUND EPOCH. Returns ``{namespace name: [identifiers]}``
    for what resolved.

    Fails closed, always with a reported reason: `malformed-derived-binding`
    (the binding itself), `unknown-implements-namespace`,
    `identifier-outside-namespace`, `identifier-undefined-at-epoch`, and every
    epoch/read reason `read_path_at_epoch` raises. Nothing is skipped."""
    validated = _validate_derived_payload(binding)
    epoch = validated["authorityEpoch"]

    # Resolve every namespace first, so a malformed reference is refused before
    # any document is read.
    lookups = []
    for key in sorted(validated["implements"]):
        for identifier in validated["implements"][key]:
            namespace = resolve_namespace(key, identifier)
            lookups.append((namespace, canonical_identifier(namespace, identifier)))

    documents = {}
    resolved = {}
    undefined = []
    for namespace, identifier in lookups:
        if namespace.path not in documents:
            documents[namespace.path] = read_path_at_epoch(repo_root, epoch, namespace.path)
        if document_defines_identifier(documents[namespace.path], identifier):
            resolved.setdefault(namespace.name, []).append(identifier)
        else:
            undefined.append((namespace, identifier))

    if undefined:
        detail = "; ".join(
            f"{identifier} ({namespace.name}) has no definition in {namespace.path} at {epoch}"
            for namespace, identifier in undefined
        )
        raise DerivedBindingError(
            IDENTIFIER_UNDEFINED,
            f"{len(undefined)} referenced identifier(s) are absent from their authoritative "
            f"document at the bound epoch, searched as {list(DEFINITION_SHAPES)}: {detail}",
        )
    return {name: sorted(identifiers) for name, identifiers in resolved.items()}


# ---------------------------------------------------------------------------
# Definition-time Release-derived implementation profile
# (Feature #431 / F431-T4 — FR-5, FR-6, FR-8, FR-12)
#
# A newly-created Release-derived Feature NEVER later runs
# `Write tech spec for #N`: `Define feature --release-derived` has already
# written `<feature_docs_dir>/<id>/tech-spec.md`. That single definition-time write
# must therefore leave a REVIEW-READY profile -- the same standard the
# standalone `tech-spec` command must meet -- or the ONE planning review
# (#443, NR-8) would be reviewing a half-finished artifact. There is no
# separate Tech-Spec review gate for this mode, or for any other.
#
# NO FEATURE-LOCAL PRD, EVER (FR-5). `derived_definition_artifacts` is the
# CLOSED artifact set this mode writes, and it contains exactly the profile.
# `validate_derived_profile` additionally refuses at handoff if a
# `<feature_docs_dir>/<id>/PRD.md` exists at all: a Feature-local PRD standing
# beside the profile is a second authority, which is the duplication this mode
# exists to remove.
#
# NO CANONICAL-DOCUMENT AUDIT (#443, NR-10). The profile used to carry a
# `Canonical Document Impact Plan` section holding the canonical-audit marker,
# seeded and resolved in this one command. The audit is retired and NOTHING
# replaces it -- no smaller audit and no substitute proof system. The
# correctness it protected now lives where it always had to: the four canonical
# documents are read while designing, read again at Verify against the finished
# Feature, and materially stale documentation may be rejected at final
# acceptance.
#
# THE FLAG IS THE ONLY CREATION-TIME ENTRY PATH (FR-2/FR-3). Nothing in this
# module infers the mode from an artifact. The gate starts at
# `validate_derived_binding`, which requires the issue-body `dia-mode` marker
# and the committed `dia-derived` block to AGREE; a complete profile beside an
# unmarked issue is a disagreement, not a conversion, and an absent artifact
# never implies anything at all.
# ---------------------------------------------------------------------------

#: The profile's filename. It is deliberately the ordinary Feature tech-spec
#: name: that is what lets the design slot of the existing planning package id
#: and the freshness resolver bind to it with zero change.
DERIVED_PROFILE_FILENAME = "tech-spec.md"

SUBORDINATION_SECTION = "Subordination"
BINDING_SECTION = "Authority binding"
ESCALATION_SECTION = "Escalation"
#: #710 r7 (EST, A1): the Estimate is a closed profile section of its own.
ESTIMATE_SECTION = "Estimate"

#: The ORDERED required section set (FR-8). Order is part of the contract: the
#: subordination statement is first so nothing local is read before the
#: statement that bounds it.
DERIVED_PROFILE_SECTIONS = (
    SUBORDINATION_SECTION,
    BINDING_SECTION,
    "Must include",
    "Must not change",
    "Current runtime and code paths",
    "Local implementation resolutions",
    "Known runtime drift",
    "Approved bounded Product-Owner clarifications",
    "Testing and evidence",
    "Rollback",
    # #710 r7 (EST, A1): a governed inv#74 widening of this closed set — the
    # renderer emits it here and `validate_derived_profile` requires it; its
    # SHAPE is `validate_estimate_section`'s, at the definition seam.
    ESTIMATE_SECTION,
    ESCALATION_SECTION,
)

#: The sections whose body the author writes. The other two are generated: the
#: fixed subordination statement and the `dia-derived` block. The
#: `Canonical Document Impact Plan` section is retired with the audit itself
#: (#443, NR-10) and nothing replaces it.
DERIVED_PROFILE_PROSE_SECTIONS = tuple(
    name
    for name in DERIVED_PROFILE_SECTIONS
    if name not in (SUBORDINATION_SECTION, BINDING_SECTION)
)

#: FR-6, emitted verbatim so the declaration cannot be softened per Feature.
#: The line breaks are deliberate: each governed subject and each half of the
#: boundary stays on one line, so the statement reads the way a reviewer greps
#: it.
SUBORDINATION_STATEMENT = """\
This profile is **subordinate** to the frozen Release authority bound below.
Those authorities continue to govern this Feature's product requirements,
Acceptance Journeys, responsibility ownership and implementation architecture
exactly as they stand at the bound authority epoch.

The profile may narrow scope and resolve local implementation mechanics for
this bounded slice; it may not restate, weaken, override or supersede any of
them. A change that would do so is an upstream escalation — recorded in the
Escalation section below and in the binding's `escalations` field — never a
Feature-local decision.
"""

#: The elements the subordination statement must actually contain. Checked
#: against the whitespace-normalised section body, so re-wrapping the prose is
#: allowed and dropping an element is not.
SUBORDINATION_REQUIRED_PHRASES = (
    "product requirements",
    "acceptance journeys",
    "responsibility ownership",
    "implementation architecture",
    "narrow scope",
    "resolve local implementation mechanics",
    "may not restate, weaken, override or supersede",
)

# Machine-distinguishable refusal reasons (FR-15 "the reported reason").
PROFILE_BINDING_MISSING = "derived-profile-binding-missing"
PROFILE_PRD_PRESENT = "feature-local-prd-present"
PROFILE_SECTION_MISSING = "derived-profile-section-missing"
PROFILE_SECTION_EMPTY = "derived-profile-section-empty"
PROFILE_SUBORDINATION_NOT_FIRST = "subordination-not-first"
PROFILE_SUBORDINATION_INCOMPLETE = "subordination-incomplete"


class DerivedProfileError(DefinitionError):
    """A fail-closed refusal from the definition-time derived profile.

    A SIBLING of :class:`DerivedBindingError` rather than a subclass of it: a
    malformed AUTHORITY BINDING and an incomplete PROFILE are different
    conditions with different fixes, and collapsing them would report the
    wrong one. Both subclass ``DefinitionError``, so every existing
    ``except DefinitionError`` site keeps working unchanged, and both carry a
    machine-distinguishable ``reason``."""

    def __init__(self, reason: str, message: str):
        super().__init__(f"{reason}: {message}")
        self.reason = reason


def derived_profile_path(feature) -> str:
    """The one path a Release-derived definition writes."""
    name = str(feature).strip()
    if not name or "/" in name or "\\" in name:
        raise DerivedProfileError(
            BINDING_MALFORMED,
            f"a Feature id must be a single non-empty path segment, got {feature!r}",
        )
    return f"{dia_config.feature_docs_dir()}/{name}/{DERIVED_PROFILE_FILENAME}"


def derived_definition_artifacts(feature) -> tuple:
    """The CLOSED artifact set `Define feature --release-derived` writes: the
    profile, and nothing else. There is no branch of this mode that produces a
    Feature-local PRD, so there is no branch to disable."""
    return (derived_profile_path(feature),)


def _feature_local_prd_path(feature) -> str:
    """Where a Feature-local requirements document WOULD live. Used only to
    assert that it is absent."""
    return derived_profile_path(feature).rsplit("/", 1)[0] + "/PRD.md"


_PROFILE_HEADING_RE = re.compile(r"^##\s+(.*)$")


def _heading_is(heading: str, name: str) -> bool:
    """True when a `##` heading names `name`. A trailing qualifier is allowed
    (`## Subordination — ...`); a longer word is not (`## Rollbacks`)."""
    text = _undecorated(heading).lower()
    wanted = name.lower()
    if not text.startswith(wanted):
        return False
    remainder = text[len(wanted) :]
    return remainder == "" or not _IDENTIFIER_RIGHT_BOUNDARY.match(remainder[0])


def split_profile_sections(profile_text: str) -> list:
    """``[(heading, body), ...]`` for every `##` section, in document order.

    Fenced blocks are skipped, so a `##` line inside a code block is content,
    never a section boundary -- and the two marker blocks stay part of their
    section's body, which is what makes an emptied marker section detectable."""
    sections: list = []
    current = None
    fenced = False
    for line in (profile_text or "").splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            match = _PROFILE_HEADING_RE.match(line)
            if match is not None:
                current = [match.group(1).strip(), []]
                sections.append(current)
                continue
        if current is not None:
            current[1].append(line)
    return [(heading, "\n".join(body)) for heading, body in sections]


# ---------------------------------------------------------------------------
# #710 r7 (EST, OBL) — the Estimate section and its External obligations table.
#
# `## Estimate` lives inside `tech-spec.md` (the Standard spec, or the
# Release-derived profile, where it is a closed section), so it is inside the
# planning package id and the one planning review covers it. This module checks
# its PRESENCE and SHAPE only: no value in it (a P50, a P90, a confidence) is ever
# read by anything that decides. Three seams call `validate_estimate_section`
# and stop on a non-empty result: `tech-spec` before the High-Risk architecture
# handoff, `feature-define` step 7d before the Release-derived architecture
# handoff, and `task-plan` operation 6 before the package id of every new
# Standard-lifecycle and Release-derived package. Fast-Fix has no package, and
# packages approved before r7 are not re-checked (C3).
# ---------------------------------------------------------------------------

#: The required `###` subsections, headings exact.
ESTIMATE_SUBSECTIONS = (
    "Effort",
    "Proof and validation cardinality",
    "Confidence and unknowns",
    "Cheaper safe alternative",
    "Actuals and forecast",
    "External obligations",
)
#: Required only once any task of the Feature is past Ready.
ESTIMATE_REQUIRED_ONCE_STARTED = ("Actuals and forecast",)
EXTERNAL_OBLIGATIONS_SUBSECTION = "External obligations"
EXTERNAL_OBLIGATION_COLUMNS = ("Id", "Obligation", "Owner", "Evidence / status", "Blocks")
#: The closed `Blocks` vocabulary (inv#74): the lifecycle stage an open
#: obligation blocks.
OBLIGATION_BLOCKS = ("implementation", "merge", "deployment", "distribution", "none")

_SUBSECTION_RE = re.compile(r"^###\s+(.*?)\s*$")
_TABLE_SEPARATOR_RE = re.compile(r"^\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?$")
_OBLIGATION_ID_RE = re.compile(r"^EXT-[1-9]\d*-[1-9]\d*$")
_OBLIGATION_STATUS_RE = re.compile(r"^(?:met:\s*\S|open\b)")


def _estimate_body(spec_text: str):
    """The body of the `## Estimate` section, or None."""
    for heading, body in split_profile_sections(spec_text):
        if _heading_is(heading, ESTIMATE_SECTION):
            return body
    return None


def _estimate_subsections(body: str) -> dict:
    """``{subsection heading: body}`` for every `###` heading, fences skipped."""
    found: dict = {}
    current, fenced = None, False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            match = _SUBSECTION_RE.match(line)
            if match is not None:
                current = match.group(1)
                found.setdefault(current, [])
                continue
        if current is not None:
            found[current].append(line)
    return {name: "\n".join(lines) for name, lines in found.items()}


def _table_cells(line: str) -> list:
    inner = line.strip()
    inner = inner[1:] if inner.startswith("|") else inner
    inner = inner[:-1] if inner.endswith("|") else inner
    return [cell.strip() for cell in inner.split("|")]


def _first_table(body: str):
    """``(header cells, [row cells])`` of the first Markdown table, or ``(None, [])``."""
    lines = body.splitlines()
    for index in range(len(lines) - 1):
        line, separator = lines[index].strip(), lines[index + 1].strip()
        if line.startswith("|") and _TABLE_SEPARATOR_RE.match(separator):
            rows = []
            for row in lines[index + 2 :]:
                if not row.strip().startswith("|"):
                    break
                rows.append(_table_cells(row))
            return _table_cells(line), rows
    return None, []


def _unwrapped(cell: str) -> str:
    return cell.strip().strip("`*").strip()


def _obligations_body(spec_text: str):
    body = _estimate_body(spec_text)
    if body is None:
        return None
    return _estimate_subsections(body).get(EXTERNAL_OBLIGATIONS_SUBSECTION)


def _obligation_table_problems(body: str) -> list:
    header, rows = _first_table(body)
    columns = list(EXTERNAL_OBLIGATION_COLUMNS)
    where = f"### {EXTERNAL_OBLIGATIONS_SUBSECTION}"
    if header is None:
        return [f"{where}: no table with the columns {columns}"]
    problems = [f"{where}: missing column {c!r}" for c in columns if c not in header]
    problems += [f"{where}: unexpected column {c!r}" for c in header if c not in columns]
    if not problems and header != columns:
        problems.append(f"{where}: columns {header} are not in the order {columns}")
    if problems:
        return problems
    for number, row in enumerate(rows, start=1):
        if len(row) != len(columns):
            problems.append(f"{where}: row {number} has {len(row)} cells, not {len(columns)}")
            continue
        cells = dict(zip(columns, row, strict=True))
        ident = _unwrapped(cells["Id"])
        if not _OBLIGATION_ID_RE.match(ident):
            problems.append(f"{where}: row {number} Id {ident!r} is not EXT-<feature>-<k>")
        blocks = _unwrapped(cells["Blocks"])
        if blocks not in OBLIGATION_BLOCKS:
            problems.append(
                f"{where}: row {number} Blocks {blocks!r} is not one of {list(OBLIGATION_BLOCKS)}"
            )
        status = _unwrapped(cells["Evidence / status"])
        if not _OBLIGATION_STATUS_RE.match(status):
            problems.append(
                f"{where}: row {number} Evidence / status {status!r} must begin with "
                "'met:' and its evidence, or 'open'"
            )
    return problems


def validate_estimate_section(spec_text: str, *, implementation_started: bool = False) -> list:
    """The PRESENCE and SHAPE problems of the `## Estimate` section of a Tech
    Spec or Release-derived profile, as messages naming each missing or empty
    subsection, each bad External obligations column, each obligation row
    whose Id, `Blocks` or status prefix is outside the contract. Empty means
    the section is complete. Pure; no value is ever read. (#798: the #756
    proof-inventory table checks are retired; `### Proof and validation
    cardinality` is a required free-text subsection.)

    ``### Actuals and forecast`` is required once any task of the Feature is
    past Ready (``implementation_started``)."""
    body = _estimate_body(spec_text)
    if body is None:
        return [f"missing section: ## {ESTIMATE_SECTION}"]
    subsections = _estimate_subsections(body)
    problems = []
    for name in ESTIMATE_SUBSECTIONS:
        required = implementation_started or name not in ESTIMATE_REQUIRED_ONCE_STARTED
        if name not in subsections:
            if required:
                problems.append(f"missing subsection: ### {name}")
        elif not subsections[name].strip():
            problems.append(f"empty subsection: ### {name}")
    obligations = subsections.get(EXTERNAL_OBLIGATIONS_SUBSECTION)
    if obligations is not None and obligations.strip():
        problems += _obligation_table_problems(obligations)
    return problems


def external_obligation_rows(spec_text: str) -> list:
    """The rows of the `### External obligations` table of the `## Estimate`
    section, each as ``{column: cell}`` with the ``Id`` unwrapped — the shared
    parser of `validate_estimate_section` and
    `dia_implement.open_implementation_obligations`. A spec with no such table
    (pre-r7, C3), or one whose columns are not the contract's, yields none."""
    body = _obligations_body(spec_text)
    if not body:
        return []
    header, rows = _first_table(body)
    if header != list(EXTERNAL_OBLIGATION_COLUMNS):
        return []
    out = []
    for row in rows:
        if len(row) == len(header):
            cells = dict(zip(header, row, strict=True))
            cells["Id"] = _unwrapped(cells["Id"])
            out.append(cells)
    return out


def build_derived_profile(
    *,
    feature,
    title: str,
    release: str,
    release_feature: str,
    milestone: str,
    authority_epoch: str,
    authorities,
    implements,
    sections,
    escalations=(),
) -> str:
    """Render the definition-time Release-derived implementation profile.

    Refuses anything `validate_derived_profile` would refuse about the parts it
    controls -- a malformed binding, a missing or empty prose section, an
    unrecognised section -- so a non-review-ready profile is not written in the
    first place. Deterministic: identical inputs render identical bytes, so
    re-invoking definition never churns the file.

    The profile carries no canonical-document audit: it is retired with nothing
    in its place (#443, NR-10)."""
    binding_block = build_dia_derived_block(
        release=release,
        release_feature=release_feature,
        milestone=milestone,
        authority_epoch=authority_epoch,
        authorities=authorities,
        implements=implements,
        escalations=escalations,
    )

    if not isinstance(sections, dict):
        raise DerivedProfileError(
            PROFILE_SECTION_MISSING,
            f"sections must map each of {list(DERIVED_PROFILE_PROSE_SECTIONS)} to a body, "
            f"got {type(sections).__name__}",
        )
    unknown = [name for name in sections if name not in DERIVED_PROFILE_PROSE_SECTIONS]
    if unknown:
        raise DerivedProfileError(
            PROFILE_SECTION_MISSING,
            f"the derived profile section set is closed; unknown section(s) {sorted(unknown)} "
            f"-- the authored set is exactly {list(DERIVED_PROFILE_PROSE_SECTIONS)}",
        )
    missing = [name for name in DERIVED_PROFILE_PROSE_SECTIONS if name not in sections]
    if missing:
        raise DerivedProfileError(
            PROFILE_SECTION_MISSING, f"the derived profile has no body for section(s) {missing}"
        )
    empty = [name for name in DERIVED_PROFILE_PROSE_SECTIONS if not _nonempty_str(sections[name])]
    if empty:
        raise DerivedProfileError(
            PROFILE_SECTION_EMPTY,
            f"section(s) {empty} are present but empty; a review-ready profile answers each of "
            "them explicitly, including when the honest answer is 'none'",
        )
    if not _nonempty_str(title):
        raise DerivedProfileError(
            PROFILE_SECTION_MISSING, f"the profile needs a non-empty title, got {title!r}"
        )

    profile_path = derived_profile_path(feature)
    rendered = {
        SUBORDINATION_SECTION: SUBORDINATION_STATEMENT.strip(),
        BINDING_SECTION: binding_block,
    }
    for name in DERIVED_PROFILE_PROSE_SECTIONS:
        rendered[name] = str(sections[name]).strip()

    parts = [
        "<!--\n"
        "DIA lean workflow — Release-derived implementation profile (#431, FR-5/FR-6/FR-8).\n"
        "Written at definition time by `Define feature --release-derived` to\n"
        f"{profile_path}. This mode writes no Feature-local requirements document:\n"
        "the bound frozen Release authority below is the requirements authority.\n"
        "-->\n",
        f"\n# Release-derived implementation profile — {title} (#{feature})\n",
    ]
    for name in DERIVED_PROFILE_SECTIONS:
        parts.append(f"\n## {name}\n\n{rendered[name]}\n")
    return "".join(parts)


def validate_derived_profile(repo_root, feature, issue_body: str, profile_text: str) -> dict:
    """The pre-handoff, review-ready gate for a definition-time derived profile.

    Returns ``{"binding", "identifiers", "sections", "profile_path"}``
    when the profile may be handed off -- to the High-Risk architecture
    approval, then ``Plan tasks for #N``, then the ONE planning review and its
    one human ``dia-decision`` (#443, NR-8). Otherwise fails
    closed with a reported reason, in this order -- each condition checked
    before anything more expensive is attempted:

    1. the issue-body `dia-mode` marker and the committed `dia-derived` block
       agree, the binding is well-formed, and no escalation is open
       (`validate_derived_binding`);
    2. no `<feature_docs_dir>/<id>/PRD.md` exists (FR-5);
    3. every required section is present, the subordination statement is
       FIRST, no section is empty, and the statement carries every FR-6
       element;
    4. every consumed identifier is defined in its authoritative document AT
       THE BOUND EPOCH (`validate_identifier_existence`).

    There is no canonical-document audit condition: the audit is retired and
    nothing replaces it (#443, NR-10)."""
    binding = validate_derived_binding(issue_body, profile_text)
    if binding is None:
        raise DerivedProfileError(
            PROFILE_BINDING_MISSING,
            f"a Release-derived Feature must declare dia-mode {RELEASE_DERIVED_MODE!r} in its "
            "Feature issue body and carry a committed dia-derived binding block in the "
            "profile; neither is present, so this is not a Release-derived Feature",
        )

    root = Path(repo_root)
    prd_path = _feature_local_prd_path(feature)
    if (root / prd_path).exists():
        raise DerivedProfileError(
            PROFILE_PRD_PRESENT,
            f"{prd_path} exists: a Release-derived Feature has no Feature-local requirements "
            "document, and one standing beside the profile would be a second authority free "
            "to drift from the bound frozen Release authority",
        )

    sections = split_profile_sections(profile_text)
    headings = [heading for heading, _ in sections]
    missing = [
        name
        for name in DERIVED_PROFILE_SECTIONS
        if not any(_heading_is(heading, name) for heading in headings)
    ]
    if missing:
        raise DerivedProfileError(
            PROFILE_SECTION_MISSING,
            f"the profile is not review-ready: required section(s) {missing} are absent "
            f"(the required set is {list(DERIVED_PROFILE_SECTIONS)})",
        )
    if not _heading_is(headings[0], SUBORDINATION_SECTION):
        raise DerivedProfileError(
            PROFILE_SUBORDINATION_NOT_FIRST,
            f"the first section is {headings[0]!r}; the subordination statement must be the "
            "FIRST section, so nothing local is read before the statement that bounds it",
        )

    bodies = {
        name: next(body for heading, body in sections if _heading_is(heading, name))
        for name in DERIVED_PROFILE_SECTIONS
    }
    empty = [name for name in DERIVED_PROFILE_SECTIONS if not bodies[name].strip()]
    if empty:
        raise DerivedProfileError(
            PROFILE_SECTION_EMPTY,
            f"section(s) {empty} are present but empty; a heading with no content is not a "
            "review-ready answer, and that includes the escalation section",
        )

    statement = " ".join(bodies[SUBORDINATION_SECTION].split()).lower()
    absent = [phrase for phrase in SUBORDINATION_REQUIRED_PHRASES if phrase not in statement]
    if absent:
        raise DerivedProfileError(
            PROFILE_SUBORDINATION_INCOMPLETE,
            f"the subordination statement omits {absent}; FR-6 requires it to name every "
            "governed subject and both halves of the boundary it draws",
        )

    identifiers = validate_identifier_existence(root, binding)

    return {
        "binding": binding,
        "identifiers": identifiers,
        "sections": tuple(headings),
        "profile_path": derived_profile_path(feature),
    }


# ---------------------------------------------------------------------------
# Governed conversion entry (#431, FR-4 / FR-2 / FR-15 / FR-19, S6)
#
# Conversion is the ONLY non-creation entry into `release-derived`, and it is
# entered ONLY by an explicit human invocation. It is a third invocation on the
# EXISTING `feature-define` skill — the installed catalogue stays at exactly
# seven — because `feature-define` already carries the "act on an existing
# Feature" surface (an existing issue, an existing `dia-mode` marker) that
# conversion needs. A distinct verb was chosen over another `Define feature`
# flag because create and convert have different preconditions and different
# failure modes.
#
# Ten preconditions, each fail-closed and each refusing INDEPENDENTLY. Eight of
# them are decided here; conditions 9-10 (a pre-conversion task-plan approval
# may never authorize implementation, and the re-plan sequence may not be
# skipped) are a decision-ORDERING question at implement time and are enforced
# by F431-T7. They are declared here so nothing is silently dropped, and a
# satisfied preflight therefore never authorizes implementation.
# ---------------------------------------------------------------------------

#: The exact human invocation. Documented in `skills/feature-define/SKILL.md`.
CONVERSION_TRIGGER = "Convert feature #N to release-derived"

#: The invocation grammar. Anchored on the WHOLE stripped line: a sentence that
#: merely contains the words, a different verb, a missing `#`, or the
#: creation-time `--release-derived` flag are all NOT this command. Conversion
#: has exactly one door.
_CONVERSION_INVOCATION_RE = re.compile(
    r"^convert\s+feature\s+#(\d+)\s+to\s+release-derived$", re.IGNORECASE
)

# Machine-distinguishable refusal reasons — one per independently-refusing
# condition, so a caller reports WHICH precondition refused, never a generic
# "conversion refused".
CONVERT_NOT_AN_EXISTING_FEATURE = "not-an-existing-feature"
CONVERT_NO_EXPLICIT_INVOCATION = "no-explicit-invocation"
CONVERT_TASK_PAST_PLANNING = "task-past-planning"
CONVERT_RESERVATION_PRESENT = "reservation-ref-present"
CONVERT_IMPLEMENTATION_COMMIT = "implementation-commit-on-branch"
CONVERT_SIGNAL_UNREADABLE = "implementation-signal-unreadable"
CONVERT_IDENTITY_NOT_PRESERVED = "identity-not-preserved"
CONVERT_PRD_DELETED = "prd-deleted-not-moved"
CONVERT_PRD_SECOND_AUTHORITY = "prd-second-authority-retained"
CONVERT_MODE_NOT_ESTABLISHED = "release-derived-mode-not-established"
CONVERT_ARCHITECTURE_APPROVAL_MISSING = "architecture-approval-missing"
CONVERT_PRE_CONVERSION_TASK_PLAN = "pre-conversion-task-plan-approval"
CONVERT_REPLAN_SEQUENCE_INCOMPLETE = "replan-sequence-incomplete"

#: The three objective implementation-started signals (S6), in evaluation
#: order. Each is sufficient on its own.
CONVERSION_IMPLEMENTATION_SIGNALS = (
    CONVERT_TASK_PAST_PLANNING,
    CONVERT_RESERVATION_PRESENT,
    CONVERT_IMPLEMENTATION_COMMIT,
)

#: The only two configured statuses that are NOT "past Planning". `Backlog` is
#: before Planning, not after it; everything else on the eight-status board
#: means work has been authorized or started.
CONVERSION_PRE_IMPLEMENTATION_STATUSES = ("Backlog", "Planning")

#: The applicable risk lanes. Mode is orthogonal to risk (FR-19), so the lane
#: vocabulary here is the existing one and nothing about it moves.
CONVERSION_APPLICABLE_RISKS = ("standard", "high-risk")

#: Who decides a precondition. Conditions 9-10 are the implement-time
#: deferred preconditions. Condition 9 is now STRUCTURAL — a conversion moves
#: the package id's PRD slot to `none` and its design slot to the profile, so a
#: pre-conversion approval can never cover the post-conversion package. Condition
#: 10 is a `task-plan` skill-instruction obligation no machine check observes.
#: The implement-time ordering enforcer that used to own both is deleted (#443).
CONVERSION_PREFLIGHT_OWNER = "conversion-preflight"
CONVERSION_STRUCTURAL_OWNER = "planning-package-id"
CONVERSION_TASK_PLAN_OWNER = "task-plan-instruction"

ConversionPrecondition = namedtuple("ConversionPrecondition", "number name reasons enforced_by")


def _precondition(number, name, reasons, enforced_by=CONVERSION_PREFLIGHT_OWNER):
    return ConversionPrecondition(number, name, tuple(reasons), enforced_by)


#: All ten FR-4 preconditions, in the spec's order. Declared as data so the set
#: cannot quietly shrink: a condition that is not decided here still has to say
#: who decides it.
CONVERSION_PRECONDITIONS = (
    _precondition(1, "feature-exists", (CONVERT_NOT_AN_EXISTING_FEATURE,)),
    _precondition(2, "explicit-human-invocation", (CONVERT_NO_EXPLICIT_INVOCATION,)),
    _precondition(
        3,
        "implementation-not-started",
        CONVERSION_IMPLEMENTATION_SIGNALS + (CONVERT_SIGNAL_UNREADABLE,),
    ),
    _precondition(4, "identity-and-history-preserved", (CONVERT_IDENTITY_NOT_PRESERVED,)),
    _precondition(
        5,
        "prd-moved-never-deleted-never-duplicated",
        (CONVERT_PRD_DELETED, CONVERT_PRD_SECOND_AUTHORITY),
    ),
    _precondition(
        6,
        "mode-and-binding-agree",
        (
            BINDING_MODE_DISAGREEMENT,
            BINDING_MALFORMED,
            BINDING_OPEN_ESCALATIONS,
            CONVERT_MODE_NOT_ESTABLISHED,
        ),
    ),
    _precondition(7, "derived-tech-spec-decision", ("missing", "rejected", "malformed", "stale")),
    _precondition(8, "high-risk-architecture-approval", (CONVERT_ARCHITECTURE_APPROVAL_MISSING,)),
    _precondition(
        9,
        "prior-task-plan-approval-invalidated",
        (CONVERT_PRE_CONVERSION_TASK_PLAN,),
        CONVERSION_STRUCTURAL_OWNER,
    ),
    _precondition(
        10,
        "task-plan-re-run-and-re-decided",
        (CONVERT_REPLAN_SEQUENCE_INCOMPLETE,),
        CONVERSION_TASK_PLAN_OWNER,
    ),
)

#: The conditions this command decides, and the ones it delegates.
CONVERSION_PREFLIGHT_CONDITIONS = tuple(
    p for p in CONVERSION_PRECONDITIONS if p.enforced_by == CONVERSION_PREFLIGHT_OWNER
)
CONVERSION_DEFERRED_CONDITIONS = tuple(
    p for p in CONVERSION_PRECONDITIONS if p.enforced_by != CONVERSION_PREFLIGHT_OWNER
)


class ConversionError(DefinitionError):
    """One governed-conversion precondition refused. `reason` names WHICH one,
    and `condition` its number, so the refusal is reportable verbatim."""

    def __init__(self, reason: str, message: str | None = None, *, condition=None):
        self.reason = reason
        self.condition = condition
        super().__init__(message or reason)


# --- condition 2: explicit human invocation (the entry guard) ---------------


def parse_conversion_invocation(text):
    """The Feature number for an exact `Convert feature #N to release-derived`
    invocation, or None for ANYTHING else.

    This is the only door into conversion. `Define feature --release-derived`
    creates and never converts; a sentence that merely mentions conversion is
    not a command; and no artifact state — a missing `PRD.md`, a missing
    `tech-spec.md`, an absent marker — is an invocation (FR-2). Returning None
    is not a soft failure: `require_conversion_invocation` turns it into a
    refusal, and there is no other caller."""
    if not isinstance(text, str):
        return None
    match = _CONVERSION_INVOCATION_RE.match(text.strip())
    if match is None:
        return None
    return int(match.group(1))


def require_conversion_invocation(text) -> int:
    """Condition 2. The Feature number, or `ConversionError`. Evaluated FIRST
    and outermost: with no invocation nothing downstream is consulted, so no
    repository or GitHub state can ever be read as consent to convert."""
    feature = parse_conversion_invocation(text)
    if feature is None:
        raise ConversionError(
            CONVERT_NO_EXPLICIT_INVOCATION,
            f"conversion requires the exact invocation {CONVERSION_TRIGGER!r}; got "
            f"{text!r}. Conversion is never inferred — not from a missing PRD, a missing "
            "tech spec, or any other artifact absence (FR-2)",
            condition=2,
        )
    return feature


# --- condition 1: the Feature already exists --------------------------------


def assert_convertible_feature(client, feature: int) -> dict:
    """Condition 1. The parent Feature issue, or `ConversionError`.

    A Feature that does not exist is not converted into being: the caller is
    directed to the CREATION path instead. A read that fails for any reason
    refuses rather than assuming the Feature is there, and a TASK issue (one
    carrying a `dia-task` key) is not a Feature."""
    try:
        issue = client.read_issue(feature)
    except Exception as exc:  # noqa: BLE001 — any failure to read is a refusal
        raise ConversionError(
            CONVERT_NOT_AN_EXISTING_FEATURE,
            f"Feature #{feature} could not be read ({exc}); conversion acts only on an "
            f"existing Feature. To create a new Release-derived Feature run "
            f"`Define feature --release-derived`",
            condition=1,
        ) from exc
    if not isinstance(issue, dict) or not issue:
        raise ConversionError(
            CONVERT_NOT_AN_EXISTING_FEATURE,
            f"#{feature} is not an existing Feature. To create a new Release-derived "
            "Feature run `Define feature --release-derived`",
            condition=1,
        )
    if extract_dia_task_key(issue.get("body") or "") is not None:
        raise ConversionError(
            CONVERT_NOT_AN_EXISTING_FEATURE,
            f"#{feature} carries a dia-task key, so it is a TASK issue, not a Feature. "
            "Conversion acts on the parent Feature. To create a new Release-derived "
            "Feature run `Define feature --release-derived`",
            condition=1,
        )
    return issue


# --- condition 3: implementation has not started (S6) -----------------------

#: `git log` record separator. A path can contain neither a newline nor this
#: byte, so the commit boundaries are unambiguous.
_GIT_LOG_SEP = "\x01"


def _feature_document_prefix(feature) -> str:
    """`<feature_docs_dir>/<id>/` — the ONE prefix inside which ordinary planning
    documents live. The trailing slash is load-bearing: `<feature_docs_dir>/431x/`
    is a different directory and is OUTSIDE it."""
    return f"{dia_config.feature_docs_dir()}/{feature}/"


def _git_or_refuse(repo_root, args: list, what: str):
    proc = _run_git(repo_root, args)
    if proc.returncode != 0:
        raise ConversionError(
            CONVERT_SIGNAL_UNREADABLE,
            f"{what} could not be determined ({' '.join(args)} exited "
            f"{proc.returncode}: {_stderr(proc)}); an unreadable implementation signal is "
            "refused, never assumed clean",
            condition=3,
        )
    return proc.stdout.decode("utf-8", "replace")


def implementation_commits_outside_profile(
    repo_root, *, feature, feature_branch, integration_branch
) -> list:
    """S6 signal (c), stated objectively: every commit in
    ``merge-base(integration_branch, feature_branch)..feature_branch`` that
    touches a path OUTSIDE ``<feature_docs_dir>/<feature>/``.

    Returns ``[{"sha", "paths"}, ...]`` oldest-first, empty when the branch
    carries planning documents only. Ordinary PRD / tech-spec / evidence /
    canonical-audit commits live inside that prefix and therefore never count;
    any code, skill, test or governance-document commit does.

    The test is per COMMIT, not over the aggregate range diff, so work that was
    done and then reverted inside the range still proves implementation
    started. Every git failure refuses (`CONVERT_SIGNAL_UNREADABLE`)."""
    base = _git_or_refuse(
        repo_root,
        ["merge-base", str(integration_branch), str(feature_branch)],
        f"the merge base of {integration_branch!r} and {feature_branch!r}",
    ).strip()
    log = _git_or_refuse(
        repo_root,
        [
            "-c",
            "core.quotepath=false",
            "log",
            "--reverse",
            "--no-renames",
            f"--pretty=format:{_GIT_LOG_SEP}%H",
            "--name-only",
            f"{base}..{feature_branch}",
        ],
        f"the commit range {base}..{feature_branch}",
    )

    prefix = _feature_document_prefix(feature)
    offending = []
    for record in log.split(_GIT_LOG_SEP):
        lines = [line.strip() for line in record.splitlines() if line.strip()]
        if not lines:
            continue
        sha, paths = lines[0], lines[1:]
        outside = [p for p in paths if not p.startswith(prefix)]
        if outside:
            offending.append({"sha": sha, "paths": sorted(outside)})
    return offending


def _tasks_past_planning(client, feature) -> list:
    import dia_implement

    tasks = dia_implement.assemble_task_graph(client, feature)
    return [
        t["number"] for t in tasks if t.get("status") not in CONVERSION_PRE_IMPLEMENTATION_STATUSES
    ]


def conversion_implementation_signals(
    client,
    *,
    feature,
    repo_root,
    feature_branch,
    integration_branch,
    collect_all: bool = False,
) -> list:
    """Condition 3 as DATA: the S6 signals that say implementation has started.

    Empty means all three are clean. With ``collect_all`` every signal is
    evaluated; by default evaluation stops at the first, because each one is
    independently sufficient to refuse. The three primitives are the existing
    ones — `dia_implement.assemble_task_graph`, `dia_lock.reservation_ref` read
    through the client's `read_ref`, and the objective commit predicate above —
    reused rather than reimplemented."""
    import dia_lock

    found = []

    try:
        past = _tasks_past_planning(client, feature)
    except ConversionError:
        raise
    except Exception as exc:  # noqa: BLE001 — an unreadable graph is refused
        raise ConversionError(
            CONVERT_SIGNAL_UNREADABLE,
            f"the task graph for Feature #{feature} could not be read ({exc}); an "
            "unreadable implementation signal is refused, never assumed clean",
            condition=3,
        ) from exc
    if past:
        found.append(CONVERT_TASK_PAST_PLANNING)
        if not collect_all:
            return found

    ref = dia_lock.reservation_ref(feature)
    try:
        oid = client.read_ref(ref)
    except Exception as exc:  # noqa: BLE001 — an unreadable ref is refused
        raise ConversionError(
            CONVERT_SIGNAL_UNREADABLE,
            f"the reservation ref {ref} could not be read ({exc}); an unreadable "
            "implementation signal is refused, never assumed clean",
            condition=3,
        ) from exc
    if oid:
        found.append(CONVERT_RESERVATION_PRESENT)
        if not collect_all:
            return found

    commits = implementation_commits_outside_profile(
        repo_root,
        feature=feature,
        feature_branch=feature_branch,
        integration_branch=integration_branch,
    )
    if commits:
        found.append(CONVERT_IMPLEMENTATION_COMMIT)
    return found


def assert_implementation_not_started(
    client, *, feature, repo_root, feature_branch, integration_branch
) -> None:
    """Condition 3. Refuses on the FIRST S6 signal, naming it and the evidence:
    conversion after implementation has started is out of scope for v1."""
    try:
        past = _tasks_past_planning(client, feature)
    except ConversionError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ConversionError(
            CONVERT_SIGNAL_UNREADABLE,
            f"the task graph for Feature #{feature} could not be read ({exc}); an "
            "unreadable implementation signal is refused, never assumed clean",
            condition=3,
        ) from exc
    if past:
        raise ConversionError(
            CONVERT_TASK_PAST_PLANNING,
            f"task(s) {past} are past {CONVERSION_PRE_IMPLEMENTATION_STATUSES[-1]!r}: "
            "implementation has started, and conversion after that is out of scope for v1",
            condition=3,
        )

    import dia_lock

    ref = dia_lock.reservation_ref(feature)
    try:
        oid = client.read_ref(ref)
    except Exception as exc:  # noqa: BLE001
        raise ConversionError(
            CONVERT_SIGNAL_UNREADABLE,
            f"the reservation ref {ref} could not be read ({exc}); an unreadable "
            "implementation signal is refused, never assumed clean",
            condition=3,
        ) from exc
    if oid:
        raise ConversionError(
            CONVERT_RESERVATION_PRESENT,
            f"{ref} exists (at {oid}): a reservation means an implementation coordinator "
            "has held this Feature, so implementation has started",
            condition=3,
        )

    commits = implementation_commits_outside_profile(
        repo_root,
        feature=feature,
        feature_branch=feature_branch,
        integration_branch=integration_branch,
    )
    if commits:
        first = commits[0]
        raise ConversionError(
            CONVERT_IMPLEMENTATION_COMMIT,
            f"commit {first['sha']} touches {first['paths']}, outside "
            f"{_feature_document_prefix(feature)!r}: that is implementation, not a planning "
            f"document ({len(commits)} such commit(s) on {feature_branch})",
            condition=3,
        )


# --- condition 4: identity and Git history preserved ------------------------

_IDENTITY_FIELDS = ("feature", "branch", "tasks")


def _identity_record(record, label: str) -> dict:
    if not isinstance(record, dict):
        raise ConversionError(
            CONVERT_IDENTITY_NOT_PRESERVED,
            f"the {label} identity record is {record!r}; feature, branch and tasks must all "
            "be stated, because an identity that cannot be compared is never assumed equal",
            condition=4,
        )
    missing = [f for f in _IDENTITY_FIELDS if f not in record]
    if missing:
        raise ConversionError(
            CONVERT_IDENTITY_NOT_PRESERVED,
            f"the {label} identity record omits {missing}; feature, branch and tasks must "
            "all be stated, because an identity that cannot be compared is never assumed "
            "equal",
            condition=4,
        )
    return {
        "feature": record["feature"],
        "branch": record["branch"],
        "tasks": sorted(record["tasks"] or []),
    }


def assert_identity_preserved(before, after) -> dict:
    """Condition 4. The Feature issue number, the Feature branch and the task
    issue numbers must be exactly what they were: conversion reuses the
    existing Feature, so no new Feature is created, no new task is created, no
    task is orphaned and no branch is abandoned. Task ORDER is not identity.
    Returns the preserved identity."""
    lhs = _identity_record(before, "pre-conversion")
    rhs = _identity_record(after, "post-conversion")
    for field in _IDENTITY_FIELDS:
        if lhs[field] != rhs[field]:
            raise ConversionError(
                CONVERT_IDENTITY_NOT_PRESERVED,
                f"{field} changed across the conversion: {lhs[field]!r} -> {rhs[field]!r}. "
                "Conversion preserves the existing Feature, branch and task identity; it "
                "creates no new Feature and no new tasks",
                condition=4,
            )
    return lhs


# --- condition 5: the PRD is moved, never deleted, never duplicated ---------

PRD_MOVED = "moved"
PRD_DELETED = "deleted"
PRD_RETAINED = "retained"
PRD_ABSENT = "absent"


def _path_exists_at(repo_root, revision, path) -> bool:
    proc = _run_git(repo_root, ["cat-file", "-e", f"{revision}:{path}"])
    return proc.returncode == 0


def classify_prd_disposition(repo_root, *, feature, base, head) -> str:
    """What happened to `<feature_docs_dir>/<id>/PRD.md` between `base` and `head`.

    * `PRD_MOVED` — recorded as a RENAME into the derived profile, so
      `git log --follow` still reaches the PRD's original commits;
    * `PRD_DELETED` — it disappeared without a rename: its history no longer
      reaches the surviving document;
    * `PRD_RETAINED` — it still exists at `head` (or was renamed to something
      other than the profile), so two requirements documents stand side by side;
    * `PRD_ABSENT` — there was none to move.

    Rename detection runs per COMMIT, so a `git mv` followed by a later
    restructuring of the profile is still recognised as a move — and so is a
    PRD that was only ever created inside the examined range, which is the
    ordinary case when `base` is the Feature branch's merge base with the
    integration branch."""
    prd = _feature_document_prefix(feature) + "PRD.md"
    profile = derived_profile_path(feature)

    if _path_exists_at(repo_root, head, prd):
        return PRD_RETAINED

    log = _git_or_refuse(
        repo_root,
        [
            "-c",
            "core.quotepath=false",
            "log",
            "--reverse",
            "--find-renames",
            f"--pretty=format:{_GIT_LOG_SEP}%H",
            "--name-status",
            f"{base}..{head}",
        ],
        f"the disposition of {prd!r} in {base}..{head}",
    )
    # The LAST recorded change to the PRD path decides: a document that was
    # added and then moved was still moved, and a move recorded before a later
    # unrelated commit is still the move.
    outcome = None
    for record in log.split(_GIT_LOG_SEP):
        for line in record.splitlines()[1:]:
            fields = line.rstrip("\n").split("\t")
            if len(fields) < 2 or fields[1] != prd:
                continue
            status = fields[0]
            if status.startswith("R") and len(fields) >= 3:
                outcome = PRD_MOVED if fields[2] == profile else PRD_RETAINED
            elif status.startswith("D"):
                outcome = PRD_DELETED
    if outcome is not None:
        return outcome
    return PRD_DELETED if _path_exists_at(repo_root, base, prd) else PRD_ABSENT


def assert_prd_authority_singular(repo_root, *, feature, base, head) -> str:
    """Condition 5. An existing `PRD.md` MAY be moved/restructured into the
    derived profile via `git mv` — never deleted, and never left standing as a
    competing second requirements authority. Returns the disposition."""
    disposition = classify_prd_disposition(repo_root, feature=feature, base=base, head=head)
    prd = _feature_document_prefix(feature) + "PRD.md"
    if disposition == PRD_DELETED:
        raise ConversionError(
            CONVERT_PRD_DELETED,
            f"{prd} was deleted rather than moved: its history no longer reaches the "
            f"surviving document. Use `git mv {prd} {derived_profile_path(feature)}` so the "
            "history is preserved",
            condition=5,
        )
    if disposition == PRD_RETAINED:
        raise ConversionError(
            CONVERT_PRD_SECOND_AUTHORITY,
            f"{prd} still stands beside {derived_profile_path(feature)}: a Release-derived "
            "Feature has exactly one requirements authority — the bound frozen Release "
            "authority — and a retained or relocated Feature-local PRD is a second one, "
            "free to drift",
            condition=5,
        )
    return disposition


# --- condition 6: `dia-mode` and `dia-derived` agree ------------------------


def assert_mode_and_binding_agree(issue_body: str, profile_text: str) -> dict:
    """Condition 6. Delegates to `validate_derived_binding` (FR-15) unchanged,
    and additionally requires that the conversion actually ESTABLISHED the
    mode: a Feature that ends up declaring neither has not been converted, and
    saying nothing is not agreement."""
    binding = validate_derived_binding(issue_body, profile_text)
    if binding is None:
        raise ConversionError(
            CONVERT_MODE_NOT_ESTABLISHED,
            "the conversion left neither a release-derived dia-mode marker nor a committed "
            "dia-derived binding: nothing was converted, and mutual silence is not agreement",
            condition=6,
        )
    return binding


# --- condition 7: the one planning review + human decision -----------------


def assert_derived_tech_spec_decision(
    *,
    comments,
    repository,
    feature,
    profile_revision,
    human_owner_logins,
) -> dict:
    """Condition 7. The EXISTING single planning gate (#443, NR-8), bound to
    the planning package the derived profile forms at conversion time: the
    absent Feature-local PRD is the literal `"none"` (NR-9), the profile
    revision occupies the design slot, and no task plan has been re-planned
    yet. Absent, rejected, malformed and stale each raise
    `dia_envelope.GateError` with that reason and stop the conversion — no
    derived-only review type, gate or package identity exists."""
    import dia_envelope

    return dia_envelope.consume_planning_decision(
        comments,
        repository,
        feature,
        "planning",
        compute_planning_package_id(None, profile_revision, None),
        human_owner_logins,
    )


# --- condition 8: High-Risk architecture approval, unmoved ------------------


def assert_architecture_approval(*, risk, approved) -> None:
    """Condition 8 (FR-19). Mode is orthogonal to risk: selecting
    release-derived removes, weakens, relocates and alters NO risk-driven
    control, so a High-Risk conversion still requires the existing explicit
    human architecture-approval decision — positioned, exactly as today, after
    the design artifact exists and before task planning, and therefore before
    the one planning review and decision that approve the package (#443,
    NR-8). An unrecognised risk lane fails closed rather than being treated as
    Standard."""
    if risk not in CONVERSION_APPLICABLE_RISKS:
        raise ConversionError(
            CONVERT_ARCHITECTURE_APPROVAL_MISSING,
            f"unknown risk lane {risk!r} (expected one of {list(CONVERSION_APPLICABLE_RISKS)}); "
            "an unclassified Feature is never assumed Standard",
            condition=8,
        )
    if risk == "high-risk" and not approved:
        raise ConversionError(
            CONVERT_ARCHITECTURE_APPROVAL_MISSING,
            "a High-Risk Feature still requires the existing human architecture-approval "
            "decision after the derived profile exists and before task planning — and "
            "therefore before the one planning review and decision; release-derived "
            "is a mode, not a route around an orthogonal safety control (FR-19)",
            condition=8,
        )
    return None


# --- conditions 9-10: declared here, enforced by F431-T7 --------------------


def conversion_authorizes_implementation(preflight_result) -> bool:
    """Always False, by construction.

    A satisfied conversion preflight is an ENTRY permission, never an
    implementation permission. Conditions 9-10 — a pre-conversion task-plan
    approval may never authorize implementation, and the re-plan → reconcile by
    stable key → re-fingerprint → re-review → re-decide sequence may not be
    skipped — are a decision-ORDERING question evaluated at implement time and
    owned by F431-T7. Answering True here would be exactly the fail-open this
    Feature exists to close."""
    del preflight_result
    return False


# --- the composed preflight -------------------------------------------------


def conversion_preflight(
    client,
    *,
    invocation,
    repo_root,
    integration_branch,
    repository,
    issue_body,
    profile_text,
    profile_revision,
    comments,
    human_owner_logins,
    identity_before,
    identity_after,
    base_revision=None,
    head_revision=None,
    risk="standard",
    architecture_approved=False,
) -> dict:
    """Run the eight preflight conditions this command decides, in order, and
    report the two it delegates.

    The entry guard (condition 2) is evaluated FIRST and outermost — before the
    Feature is even read — so no repository or GitHub state can ever be read as
    consent to convert (FR-2). Everything after it follows the spec's order,
    which is also a cost order: cheap declarations before git, git before the
    review gate. Every condition refuses independently, and the FIRST refusal
    is raised verbatim; nothing is aggregated into a generic failure.

    `base_revision`/`head_revision` default to the Feature branch's merge base
    with `integration_branch` and its tip.

    Returns the preflight record. `authorizes_implementation` is always False —
    see `conversion_authorizes_implementation`."""
    feature = require_conversion_invocation(invocation)

    issue = assert_convertible_feature(client, feature)

    identity = _identity_record(identity_before, "pre-conversion")
    if identity["feature"] != feature:
        raise ConversionError(
            CONVERT_IDENTITY_NOT_PRESERVED,
            f"the invocation names Feature #{feature} but the pre-conversion identity "
            f"record is for #{identity['feature']}",
            condition=4,
        )
    feature_branch = identity["branch"]

    assert_implementation_not_started(
        client,
        feature=feature,
        repo_root=repo_root,
        feature_branch=feature_branch,
        integration_branch=integration_branch,
    )

    preserved = assert_identity_preserved(identity_before, identity_after)

    if base_revision is None:
        base_revision = _git_or_refuse(
            repo_root,
            ["merge-base", str(integration_branch), str(feature_branch)],
            f"the merge base of {integration_branch!r} and {feature_branch!r}",
        ).strip()
    if head_revision is None:
        head_revision = _git_or_refuse(
            repo_root,
            ["rev-parse", str(feature_branch)],
            f"the tip of {feature_branch!r}",
        ).strip()

    prd = assert_prd_authority_singular(
        repo_root, feature=feature, base=base_revision, head=head_revision
    )

    binding = assert_mode_and_binding_agree(issue_body, profile_text)

    gate = assert_derived_tech_spec_decision(
        comments=comments,
        repository=repository,
        feature=feature,
        profile_revision=profile_revision,
        human_owner_logins=human_owner_logins,
    )

    assert_architecture_approval(risk=risk, approved=architecture_approved)

    result = {
        "feature": feature,
        "issue": issue,
        "signals": [],
        "identity": preserved,
        "prd": prd,
        "binding": binding,
        "gate": gate,
        "risk": risk,
        "profile_path": derived_profile_path(feature),
        "conditions_satisfied": tuple(p.number for p in CONVERSION_PREFLIGHT_CONDITIONS),
        "deferred": list(CONVERSION_DEFERRED_CONDITIONS),
    }
    result["authorizes_implementation"] = conversion_authorizes_implementation(result)
    return result
