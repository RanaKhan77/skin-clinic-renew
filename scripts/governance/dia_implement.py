"""dia_implement.py — deterministic decision core for the `implement` skill
(W3 / #292, spec §2.4, §2.8, §9, §10, §13.1).

The `implement` skill itself performs real work (writing code, running
tests, spawning a fresh-context review) that cannot be mechanized. This
module holds the SMALL, PURE, high-correctness-risk decisions the skill
relies on: which tasks are newly unblocked, which task to work on next
(honoring resume-in-progress and skip-Review), whether to reuse or create
the Feature's single draft PR, whether a Fast-Fix Feature's actual surface
has become High-Risk, and the per-problem implementation-repair correction
budget. None of these functions perform any I/O — every GitHub read/write
still goes through `dia_gh` (W1) exactly as before.
"""

from __future__ import annotations

import json as _json
import re as _re

import dia_config
import dia_envelope as _de
import dia_r4


class ImplementError(RuntimeError):
    """A W3 task-graph assembly or draft-PR validation failed closed."""


class LifecycleIntegrityError(ImplementError):
    """A pre-merge lifecycle invariant was violated — e.g. a child task is
    already `Done` while the Feature PR has not yet merged. Task closure /
    `Done` is owned solely by `release` (W4), post-merge only, so a `Done`
    child during `implement` means the state has been corrupted or a step
    was skipped; `implement` must stop rather than proceed on it."""


# ---------------------------------------------------------------------------
# Dependency frontier (spec §9: Planning -> Ready on newly-unblocked;
# AC8: a predecessor's Status **Review** — never closure and never `Done` —
# satisfies a dependency; Backlog is deferred/not-admitted work and is never
# auto-promoted).
#
# During `implement` (pre-merge) the ONLY status that satisfies a dependency
# is `Review`. `Done` is never a normal implementation status: a task is set
# `Done` only by `release`, after the Feature PR merges. `check_pre_merge_
# lifecycle()` fails closed if any task is `Done` during implementation, so a
# `Done` value never reaches this function as a "satisfied" predecessor.
# ---------------------------------------------------------------------------

_DEPENDENCY_SATISFYING_STATUSES = ("Review",)


def compute_newly_unblocked(tasks: list[dict]) -> list[int]:
    """`tasks`: [{"number": int, "status": str, "blocked_by": list[int]}, ...]
    for a Feature's native sub-issues (as produced by `assemble_task_graph`).

    Returns the task numbers currently in **Planning** whose entire
    `blocked_by` set is satisfied — i.e. every predecessor's Status is
    exactly `Review` (closure/merge is explicitly NOT required, and `Done`
    does NOT count — a `Done` predecessor pre-merge is a lifecycle-integrity
    violation caught earlier by `check_pre_merge_lifecycle`). Only `Planning`
    tasks are ever candidates: a task already `Ready`/`In Progress`/`Review`
    is never "promoted" again, and a `Backlog` task (deferred, not admitted
    to the active plan) is NEVER included even if its dependencies are fully
    satisfied. Deterministic, ascending order."""
    status_by_number = {t["number"]: t["status"] for t in tasks}
    out = []
    for t in tasks:
        if t["status"] != "Planning":
            continue
        if all(
            status_by_number.get(dep) in _DEPENDENCY_SATISFYING_STATUSES for dep in t["blocked_by"]
        ):
            out.append(t["number"])
    return sorted(out)


# ---------------------------------------------------------------------------
# Real task-graph assembly from the live DiaGh boundary (spec §9, §13.1).
#
# This is the SINGLE production path `implement` uses to build the task
# snapshot every other decision function consumes. It reads task IDENTITY
# from native sub-issues, each task's Status from the CONFIGURED PROJECT
# (via read_field_value — NOT the issue's OPEN/CLOSED `state`, which
# list_sub_issue_states carries but which is NOT the workflow Status), and
# dependency edges from the native blocked-by graph, then validates and
# joins them, failing closed on any malformed/inconsistent input.
# ---------------------------------------------------------------------------


def assemble_task_graph(client, feature_number: int) -> list[dict]:
    """Build `[{"number","status","blocked_by"}, ...]` for `feature_number`'s
    native sub-issues from the real `DiaGh` API, sorted by task number.

    - `client.list_sub_issue_states(feature_number)` supplies task IDENTITY
      (the native sub-issue numbers). Its per-task `state` field is the
      issue's OPEN/CLOSED lifecycle state and is DELIBERATELY IGNORED here —
      it is never the workflow Status.
    - `client.read_field_value(number, "Status")` supplies each task's actual
      configured-Project Status (the value the eight-status board holds).
    - `client.read_dependency_edges(feature_number)` supplies directed
      `[blocked, blocking]` edges, joined into each task's `blocked_by` list.

    Fails closed (`ImplementError`) on: duplicate task numbers; a Status that
    is missing/unset (`None`) or not one of the configured `statuses`; or a
    dependency endpoint (either side of an edge) that is not part of this
    Feature's task set. Underlying `DiaGhError`s propagate unchanged (already
    fail-closed)."""
    valid_statuses = set(client.config["statuses"])

    subs = client.list_sub_issue_states(feature_number)
    numbers = [s["number"] for s in subs]
    if len(numbers) != len(set(numbers)):
        raise ImplementError(
            f"Feature #{feature_number} has duplicate task numbers in its sub-issue set: {numbers}"
        )
    task_set = set(numbers)

    status_by_number: dict[int, str] = {}
    for n in numbers:
        status = client.read_field_value(n, "Status")
        if status is None:
            raise ImplementError(
                f"task #{n} has no configured-Project Status (unset) — failing closed"
            )
        if status not in valid_statuses:
            raise ImplementError(
                f"task #{n} has unknown Status {status!r} (not in configured statuses {sorted(valid_statuses)})"
            )
        status_by_number[n] = status

    blocked_by: dict[int, list[int]] = {n: [] for n in numbers}
    for edge in client.read_dependency_edges(feature_number):
        blocked, blocking = edge
        if blocked not in task_set:
            raise ImplementError(
                f"dependency edge {edge} has a 'blocked' endpoint #{blocked} outside Feature "
                f"#{feature_number}'s task set {sorted(task_set)}"
            )
        if blocking not in task_set:
            raise ImplementError(
                f"dependency edge {edge} has a 'blocking' endpoint #{blocking} outside Feature "
                f"#{feature_number}'s task set {sorted(task_set)}"
            )
        blocked_by[blocked].append(blocking)

    return [
        {"number": n, "status": status_by_number[n], "blocked_by": sorted(blocked_by[n])}
        for n in sorted(numbers)
    ]


def check_pre_merge_lifecycle(tasks: list[dict]) -> None:
    """Fail closed (`LifecycleIntegrityError`) if any task is `Done` — a task
    is set `Done` only by `release` after the Feature PR merges, so a `Done`
    child during `implement` means the pre-merge lifecycle has been violated.
    `implement` calls this on the freshly-assembled snapshot before selecting
    or promoting any task."""
    done = sorted(t["number"] for t in tasks if t["status"] == "Done")
    if done:
        raise LifecycleIntegrityError(
            f"pre-merge lifecycle violation: task(s) {done} are already 'Done' before the Feature "
            "PR merged — task closure/Done is owned solely by `release` (post-merge). Stopping."
        )


def feature_is_complete(tasks: list[dict]) -> bool:
    """True only when EVERY child task is exactly `Review` (never Review-or-
    Done). An empty task set is not "complete". This is the gate for the
    Feature `In Progress -> Review` transition — implementation is done when
    all tasks rest in `Review`, awaiting verification/release (W4)."""
    return bool(tasks) and all(t["status"] == "Review" for t in tasks)


# ---------------------------------------------------------------------------
# Resumable next-task selection (spec §13.1: resume In Progress, skip
# Review; §10: a Blocked Feature halts all further task selection while a
# scope-change/human decision is pending).
# ---------------------------------------------------------------------------


#: A task at one of these statuses is finished for scheduling: it can no longer
#: lengthen a chain or count as a descendant (A7, "over unfinished tasks").
_FINISHED_STATUSES = ("Review", "Done")


def _unfinished_dependents(tasks: list[dict]) -> dict:
    """``{task: sorted unfinished direct dependents}`` over the committed graph."""
    unfinished = {t["number"] for t in tasks if t["status"] not in _FINISHED_STATUSES}
    dependents: dict = {t["number"]: set() for t in tasks}
    for t in tasks:
        if t["number"] not in unfinished:
            continue
        for dep in t.get("blocked_by") or ():
            dependents.setdefault(dep, set()).add(t["number"])
    return {task: sorted(found) for task, found in dependents.items()}


def _exposes_decision(schedule_facts, task) -> bool:
    fact = (schedule_facts or {}).get(task)
    return isinstance(fact, dict) and fact.get("exposesDecision") is True


def rank_ready_tasks(tasks: list[dict], *, schedule_facts) -> list[dict]:
    """The lawful Ready tasks in DD5 order, each with its rank and key (A7).

    The key is ``(-chainLength, -descendants, -exposesDecision, number)``:

    * ``chain`` — the longest path from the task to a sink over UNFINISHED
      tasks, counting the task itself, with unit weights;
    * ``descendants`` — the number of unfinished transitive dependents;
    * ``exposesDecision`` — the task body's optional `dia-schedule` block
      (`schedule_facts[task]["exposesDecision"]`); anything but ``True`` is
      False;
    * the task number, last, so the order is total.

    Pure over the committed graph and the task bodies: no clock and no
    duration estimate (DD5). Returns ``[{"task", "rank", "key"}]``."""
    dependents = _unfinished_dependents(tasks)
    chain: dict = {}

    def length(task, path=()):
        if task in path:
            raise ImplementError(f"the task graph has a cycle through {task}")
        if task not in chain:
            chain[task] = 1 + max(
                (length(d, (*path, task)) for d in dependents.get(task, ())), default=0
            )
        return chain[task]

    def descendants(task) -> int:
        seen, stack = set(), list(dependents.get(task, ()))
        while stack:
            dep = stack.pop()
            if dep not in seen:
                seen.add(dep)
                stack.extend(dependents.get(dep, ()))
        return len(seen)

    keyed = []
    for task in sorted(t["number"] for t in tasks if t["status"] == "Ready"):
        key = {
            "chain": length(task),
            "descendants": descendants(task),
            "exposesDecision": _exposes_decision(schedule_facts, task),
        }
        keyed.append((-key["chain"], -key["descendants"], -int(key["exposesDecision"]), task, key))
    keyed.sort(key=lambda entry: entry[:4])
    return [{"task": e[3], "rank": i, "key": e[4]} for i, e in enumerate(keyed, start=1)]


def select_next_tasks(
    tasks: list[dict], feature_status: str, *, schedule_facts, lanes, limit, safe=None
) -> list[int]:
    """The tasks the coordinator works on next (A7): every task already
    holding a lane first (resume, in lane order — that is the lane state
    machine, not selection), then up to `limit` new Ready tasks in DD5 order
    (:func:`rank_ready_tasks`).

    `limit` is the number of FREE lane slots. `safe(task, chosen)` is the
    injectable admission predicate B4 plugs into: it is asked about each
    candidate in rank order, with the new tasks already chosen by this call,
    and a candidate it refuses is skipped rather than ending the walk. With no
    `safe`, every candidate is admissible (one lane is always safe).

    A `Blocked` Feature returns ``[]``: a pending Feature-scope decision
    starts and resumes nothing (HD). Pure and deterministic."""
    if feature_status == "Blocked":
        return []
    resumed = []
    for lane in lanes or ():
        task = lane.get("task") if isinstance(lane, dict) else None
        if task is not None and task not in resumed:
            resumed.append(task)
    chosen: list = []
    for entry in rank_ready_tasks(tasks, schedule_facts=schedule_facts):
        if len(chosen) >= max(int(limit or 0), 0):
            break
        task = entry["task"]
        if task in resumed:
            continue
        if safe is not None and not safe(task, tuple(chosen)):
            continue
        chosen.append(task)
    return resumed + chosen


def next_task_to_run(tasks: list[dict], feature_status: str) -> int | None:
    """The one-lane thin wrapper over :func:`select_next_tasks` (A7): the
    first candidate, or None if there is nothing to do right now.

    - A `Blocked` Feature (a scope-change or human decision is pending)
      returns None unconditionally.
    - An `In Progress` task holds the one lane, so it is RESUMED ahead of any
      `Ready` task (the lowest-numbered, should the snapshot ever show two).
    - Otherwise the first `Ready` task in DD5 order: the longest unfinished
      chain first, then the most descendants, then a declared decision, then
      the lowest number. It reads no `dia-schedule` block, so
      `exposesDecision` is False for every task here.
    - `Review`, `Done`, `Backlog`, and `Planning` tasks are never selected."""
    in_progress = sorted(t["number"] for t in tasks if t["status"] == "In Progress")
    picked = select_next_tasks(
        tasks,
        feature_status,
        schedule_facts={},
        lanes=[{"task": task} for task in in_progress[:1]],
        limit=1,
    )
    return picked[0] if picked else None


_TASK_LANE_TAG = "dia-task-lane"


def task_lane_record(*, feature, task, base_revision, ranked, max_parallel_tasks) -> dict:
    """The `dia-task-lane` reason record for a lane start (A7): the task's
    rank, the whole ranked frontier, its DD5 key, the base it is anchored on
    and the concurrency limit. It refuses anything it cannot state truthfully:
    a task outside `ranked` (the output of :func:`rank_ready_tasks`), a base
    that is not a 40-hex commit, or a limit outside 1..3."""
    entry = next((e for e in ranked or () if e.get("task") == task), None)
    if entry is None:
        raise ImplementError(f"task {task!r} is not on the ranked frontier")
    if not isinstance(base_revision, str) or not _re.fullmatch(r"[0-9a-f]{40}", base_revision):
        raise ImplementError(f"baseRevision {base_revision!r} is not a 40-hex commit")
    if (
        not isinstance(max_parallel_tasks, int)
        or isinstance(max_parallel_tasks, bool)
        or not 1 <= max_parallel_tasks <= MAX_PARALLEL_TASKS_CEILING
    ):
        raise ImplementError(f"maxParallelTasks {max_parallel_tasks!r} is outside 1..3")
    return {
        "v": 1,
        "feature": feature,
        "task": task,
        "baseRevision": base_revision,
        "rank": entry["rank"],
        "frontier": [e["task"] for e in ranked],
        "key": dict(entry["key"]),
        "maxParallelTasks": max_parallel_tasks,
    }


def build_task_lane_comment(record: dict) -> str:
    """The comment body carrying one `dia-task-lane` block."""
    from dia_markers import build_marker

    return build_marker(_TASK_LANE_TAG, record)


# ---------------------------------------------------------------------------
# Draft-PR reuse (spec §12, §13.1: one draft PR per Feature; a resumed run
# must reuse the existing PR by head branch, never create a second one).
# ---------------------------------------------------------------------------


def resolve_draft_pr_action(existing_pr: int | None) -> str:
    """Given the result of `dia_gh.find_feature_pr(head_branch)`, returns
    `"create"` if no draft PR exists yet, or `"reuse"` if one already does —
    `implement` must never call `create_draft_pr` when a PR is already
    present for this Feature's head branch. When this returns `"reuse"` the
    caller MUST first call `validate_reusable_draft_pr` before trusting the
    existing PR."""
    return "reuse" if existing_pr is not None else "create"


def validate_reusable_draft_pr(client, pr_number: int) -> dict:
    """Confirm an existing Feature PR is safe to reuse, failing closed
    (`ImplementError`) otherwise — the caller must NOT reuse it and must NOT
    silently create a second PR instead; it stops.

    Reads `client.read_pr(pr_number)` and requires all of: `state == "OPEN"`,
    `merged is False`, and `base_ref == integration branch`. A closed, merged
    or wrong-base PR is each rejected. Draft or not does not matter (#798, PRD
    C6 readiness ordering): r5 Verify marks the PR ready, and implement must
    still resume on it. (`create_draft_pr`'s own no-main / integration-base
    enforcement remains unchanged and is not duplicated here.) Returns the
    validated PR dict on success."""
    pr = client.read_pr(pr_number)
    if pr.get("state") != "OPEN":
        raise ImplementError(
            f"PR #{pr_number} is not OPEN (state={pr.get('state')!r}) — refusing to reuse"
        )
    if pr.get("merged") is not False:
        raise ImplementError(
            f"PR #{pr_number} is already merged (merged={pr.get('merged')!r}) — refusing to reuse"
        )
    if pr.get("base_ref") != client.integration_branch:
        raise ImplementError(
            f"PR #{pr_number} base {pr.get('base_ref')!r} != integration branch "
            f"{client.integration_branch!r} — refusing to reuse"
        )
    return pr


# ---------------------------------------------------------------------------
# Fast-Fix High-Risk-surface classification (spec §11: "escalation is
# automatic when a guarded/shared surface is touched" — classification is
# driven by the ACTUAL diff surface, never file count alone).
#
# Trigger prefixes map directly to the frozen plan's named High-Risk
# categories: governance-workflow code, security/authorization, tenancy
# (the tenant data plane, per the project's dual-session
# architecture), migrations, and shared cross-cutting architecture.
# ---------------------------------------------------------------------------

#: The project's High-Risk path prefixes, read from the `high_risk_paths` key of
#: `dia-workflow-config.json` (a list of repository-relative prefixes).
HIGH_RISK_PATH_PREFIXES = tuple(dia_config.section("high_risk_paths", []) or [])


def _integration_branch() -> str:
    """The configured integration branch (`integration_branch` in the config)."""
    return dia_config.load_config()["integration_branch"]


def classify_change_surface(changed_paths: list[str]) -> str:
    """Returns `"high-risk"` if ANY changed path falls under a known
    High-Risk trigger surface, else `"standard"`. A Fast-Fix Feature whose
    actual diff classifies as `"high-risk"` must STOP and convert to
    Standard/High-Risk rather than continuing in the Fast-Fix path."""
    for path in changed_paths:
        normalized = path.replace("\\", "/")
        if any(normalized.startswith(prefix) for prefix in HIGH_RISK_PATH_PREFIXES):
            return "high-risk"
    return "standard"


# ---------------------------------------------------------------------------
# Risk-case resolution (Feature #443, NR-1)
#
# Pure and MONOTONE UPWARD ONLY. It lives here, beside the classifier and the
# prefix tuple it reuses, rather than in a `dia_risk.py` of its own: four
# constants and one function are not a module.
# ---------------------------------------------------------------------------

#: The closed risk-case set. Deliberately duplicated from
#: `dia_definition.RISK_CASES` (this module imports no other governance module
#: by design); a governance test asserts the two stay identical.
RISK_CASES = ("docs-config", "ordinary", "high-risk")

#: The ONLY paths the cheap `docs-config` lane may contain. Deliberately
#: conservative: everything outside this clearly-inert set — `.github/workflows/`,
#: `pyproject.toml`, `.semgrep/`, and config of every other kind — falls through
#: to `ordinary` and pays for focused tests, so a change weakening the CI gate
#: cannot buy lint-only assurance. It is consulted ONLY in rule 4's downward
#: check, never to raise a case.
#: Read from the `docs_config_paths` key of the config: an entry ending in `/` is a
#: path prefix, an entry starting with `*` is a filename suffix pattern.
DOCS_CONFIG_PATHS = tuple(dia_config.section("docs_config_paths", []) or [])


def _is_docs_config_path(path) -> bool:
    if not isinstance(path, str):
        return False
    normalized = path.replace("\\", "/").strip()
    if not normalized:
        return False
    for entry in DOCS_CONFIG_PATHS:
        if entry.startswith("*"):
            if normalized.endswith(entry[1:]):
                return True
        elif normalized.startswith(entry):
            return True
    return False


def resolve_risk_case(declared, changed_paths) -> str:
    """Resolve the obligations case for a task from its declaration and its
    ACTUAL diff. Returns one of :data:`RISK_CASES`.

    The rules, in order (NR-1):

    1. any changed path under :data:`HIGH_RISK_PATH_PREFIXES` -> ``high-risk``;
    2. else ``declared == "high-risk"`` -> ``high-risk``;
    3. else ``declared`` missing, unparseable or out-of-set -> ``ordinary``;
    4. else ``declared == "docs-config"`` **and** every changed path matches
       :data:`DOCS_CONFIG_PATHS` -> ``docs-config``;
    5. else -> ``ordinary``.

    Rule 1 outranks every declaration, so a task can never declare its way
    DOWN off the fail-closed security/identity/tenant/authorization surface.
    Rule 4 makes the declaration necessary but never sufficient: the diff must
    agree. Rule 2 resolves genuine ambiguity upward by declaration — the
    reviewer, not this function, decides ambiguity.

    An EMPTY change set never reaches rule 4 either. `all([])` is vacuously
    true, so an uncomputed or lost diff would otherwise buy the cheapest lane
    — the same absence-buys-nothing principle as rule 3, applied to the other
    input."""
    paths = list(changed_paths or [])
    if classify_change_surface(paths) == "high-risk":
        return "high-risk"
    if declared == "high-risk":
        return "high-risk"
    if not isinstance(declared, str) or declared not in RISK_CASES:
        return "ordinary"
    if declared == "docs-config" and paths and all(_is_docs_config_path(p) for p in paths):
        return "docs-config"
    return "ordinary"


# ---------------------------------------------------------------------------
# dia-mode detection (spec §2.1, §2.8)
# ---------------------------------------------------------------------------


def is_release_derived_mode(dia_mode: dict | None) -> bool:
    """`dia_mode` is the result of `dia_definition.extract_dia_mode(feature_body)`
    (None if absent). Returns True only for the exact validated Release-derived
    shape; any other/no marker selects a different path."""
    return bool(dia_mode) and dia_mode.get("mode") == "release-derived"


# ---------------------------------------------------------------------------
# Per-problem implementation-repair correction budget (spec §10, AC9: at
# most 2 consecutive attempts on the SAME material problem before
# escalation; a distinct problem has its own independent budget — never a
# single global counter for the whole task/Feature).
# ---------------------------------------------------------------------------


#: At most two CONSECUTIVE attempts on the same material problem before
#: escalation. One number, used by both budgets below.
MAX_CORRECTION_ATTEMPTS = 2


class CorrectionBudget:
    """The **verification-repair** budget only (`skills/verify/SKILL.md` step 2,
    spec §10) — at most two consecutive repair attempts per distinct
    traceability gap.

    `verify` runs against a finished Feature and holds **no reservation**, so it
    has no durable record to carry a budget in; this in-memory tally is the only
    one available to it and is scoped to a single `verify` run.

    It is deliberately NOT the `implement` correction budget any more (#443,
    NR-5). That one lives in the reservation itself, as the durable pair
    `correctionProblemId` + `correctionAttempts`, and
    :func:`assert_correction_permitted` reads it from there. Keeping this class
    on that path would have been a second, in-memory source of truth for a fact
    a resumed coordinator can only learn from the ref.
    """

    MAX_ATTEMPTS = MAX_CORRECTION_ATTEMPTS

    def __init__(self) -> None:
        self._attempts: dict[str, int] = {}

    def may_attempt(self, problem_id: str) -> bool:
        return self._attempts.get(problem_id, 0) < self.MAX_ATTEMPTS

    def record_attempt(self, problem_id: str) -> None:
        self._attempts[problem_id] = self._attempts.get(problem_id, 0) + 1

    def exhausted(self, problem_id: str) -> bool:
        return self._attempts.get(problem_id, 0) >= self.MAX_ATTEMPTS


# ---------------------------------------------------------------------------
# TDD evidence primitives (Feature #305 / T4). Pure analysis helpers that the
# completion gate (T5) relies on. Their governance authority is exercised only
# through that gate, but each is a critical guard in its own right and carries
# a non-vacuity mutation proof (task #309, contracts C1-C4).
#
# ---------------------------------------------------------------------------

_COLLECTION_MARKERS = (
    "error during collection",
    "errors during collection",
    "error collecting",
    "cannot collect",
    "interrupted:",
)
_ENV_MARKERS = ("error at setup of", "error at teardown of", "fixture", "conftest")


def classify_test_outcome(stdout: str, exit_code: int) -> str:
    """Classify a pytest run as ``green`` | ``behavioral-red`` |
    ``collection-error`` | ``env-error`` from its output + exit code (AC1).
    A collection/import or setup/fixture failure must NEVER be reported as a
    behavioral RED — only a genuine test-body failure counts as test-first
    evidence. Priority: green > collection-error > env-error > behavioral-red;
    an unknown non-zero exit is conservatively ``env-error`` (never a clean
    behavioral RED)."""
    if exit_code == 0:
        return "green"
    text = (stdout or "").lower()
    if exit_code == 2 or any(m in text for m in _COLLECTION_MARKERS):
        return "collection-error"
    if any(m in text for m in _ENV_MARKERS):
        return "env-error"
    if "failed" in text or "assert" in text:
        return "behavioral-red"
    return "env-error"


def _assert_count(src: str) -> int:
    return len(_re.findall(r"^\s*assert\b", src or "", _re.MULTILINE))


def _has_skip_or_xfail(src: str) -> bool:
    return bool(
        _re.search(r"@pytest\.mark\.(skip|xfail)\b(?!if)", src or "")
        or _re.search(r"\bpytest\.skip\s*\(", src or "")
    )


def detect_uncited_test_weakening(old_src: str, new_src: str, citations) -> list:
    """Return a list of weakening findings introduced by ``new_src`` relative
    to ``old_src`` that are NOT justified by a citation (AC3). A material
    weakening is: an assertion removed, or an unconditional skip/xfail added.
    If ``citations`` is non-empty (naming an approved requirement/acceptance
    criterion), the weakening is justified and no finding is returned."""
    if citations:
        return []
    findings = []
    if _assert_count(new_src) < _assert_count(old_src):
        findings.append("assertion-removed")
    if _has_skip_or_xfail(new_src) and not _has_skip_or_xfail(old_src):
        findings.append("skip-or-xfail-added")
    return findings


_PLACEHOLDER_PATTERNS = [  # placeholder-ok: these are the scanner's own detection literals
    ("not-implemented", _re.compile(r"raise\s+NotImplementedError")),  # placeholder-ok: pattern
    ("todo", _re.compile(r"\bTODO\b")),  # placeholder-ok: pattern
    ("fixme", _re.compile(r"\bFIXME\b")),  # placeholder-ok: pattern
    ("placeholder-assert", _re.compile(r"assert\s+(True|1)\b")),  # placeholder-ok: pattern
    ("unconditional-skip", _re.compile(r"@pytest\.mark\.skip\b(?!if)|pytest\.skip\s*\(")),
    ("xfail", _re.compile(r"@pytest\.mark\.xfail\b")),
]


def scan_placeholders(files: dict) -> list:
    """Scan ``{path: content}`` for unresolved placeholders / incomplete paths
    (AC4). Detected kinds: not-implemented, todo/fixme, placeholder-assert,
    empty-stub (a sole ellipsis body), and unconditional skip/xfail.  # placeholder-ok: doc
    Each finding is ``{path, line, kind, text, explained}``; ``explained`` is
    True when the line carries a ``# placeholder-ok`` note, so a legitimate,
    documented match is distinguished from an unresolved one."""
    findings = []
    for path, content in (files or {}).items():
        for i, line in enumerate((content or "").splitlines(), 1):
            stripped = line.strip()
            explained = "placeholder-ok" in line
            if stripped == "...":
                findings.append(
                    {
                        "path": path,
                        "line": i,
                        "kind": "empty-stub",
                        "text": stripped,
                        "explained": explained,
                    }
                )
                continue
            for kind, pat in _PLACEHOLDER_PATTERNS:
                if pat.search(line):
                    findings.append(
                        {
                            "path": path,
                            "line": i,
                            "kind": kind,
                            "text": stripped,
                            "explained": explained,
                        }
                    )
                    break
    return findings


# ---------------------------------------------------------------------------
# Lifecycle next-action resolver (Feature #305 / T7). Deterministic
# DiaGh->snapshot->resolver->renderer: resolve_next_action selects EXACTLY ONE
# action or one explicit blocked reason from a read-only snapshot. Ambiguity /
# genuine drift fails closed to a blocked reason, never a plausible guess.
# NextAction kinds map 1:1 to PRD req 16's five outputs.
#
# ---------------------------------------------------------------------------

NEXT_ACTION_KINDS = ("claude-command", "chatgpt-review", "human-decision", "blocked", "complete")


def _na(kind: str, text: str, revision: str | None = None) -> dict:
    out = {"kind": kind, "text": text}
    if revision is not None:
        out["revision"] = revision
    return out


#: The one planning review command (#443, NR-8). `Review PRD`,
#: `Review technical specification` and `Review task plan` are retired: the
#: requirements, the design and the task plan are one package, reviewed once
#: and approved once.
PLANNING_REVIEW_COMMAND = "Review planning"


def _planning_gate_action(gate: str, review_cmd: str, revision, feature: int) -> dict | None:
    """Map the planning gate's state to its one action, or None if the gate is
    already accepted (so the resolver falls through to the next precedence
    level)."""
    if gate in ("missing", "stale"):
        return _na("chatgpt-review", f"{review_cmd} for #{feature}", revision)
    if gate == "changes-requested":
        return _na(
            "human-decision", f"Post a dia-decision reply for the {review_cmd} on #{feature}"
        )
    if gate == "accepted-not-applied":
        return _na("claude-command", f"Apply the accepted {review_cmd} suggestions for #{feature}")
    return None  # accepted -> fall through


def resolve_next_action(snapshot: dict) -> dict:
    """Return EXACTLY ONE ``NextAction`` (``{"kind","text","revision"?}``) for
    the Feature's live snapshot, by strict precedence (highest first). A
    genuine inconsistency is ``blocked``; a merely stale review/fingerprint is
    a fresh review command (never ``blocked``). Kinds map 1:1 to PRD req 16."""
    s, feat = snapshot, snapshot.get("feature", 305)
    tasks = s.get("tasks") or []

    # 1. Genuine drift/corruption -> blocked (fail closed).
    if s.get("corruption"):
        return _na("blocked", f"Inconsistent state — resolve before proceeding: {s['corruption']}")
    # 2. Blocked / scope decision pending -> the exact human decision.
    if s.get("scope_blocked"):
        return _na(
            "human-decision", f"A scope decision is required for #{feat} (see scope-change table)"
        )
    # 3. Missing-artifact drafting states -> the correct Claude command.
    #
    # Mode-awareness (Feature #431 / FR-14). The Feature mode arrives in the
    # snapshot exactly like every other gate field: this function stays PURE
    # and never discovers it. `feature-status` resolves it ONCE, through the
    # single existing marker contract in `dia_definition`, and supplies the
    # parsed value as `dia_mode` — so the predicate below is the only mode
    # decision made here, and there is no second parser and no heuristic.
    #
    # A Release-derived Feature has NO Feature-local `PRD.md` by design
    # (FR-5), so reporting one missing is a false action; its single
    # definition-time artifact is the derived profile at `tech-spec.md`,
    # written by `Define feature --release-derived` and never by `tech-spec`,
    # which refuses that subject. Only these two drafting branches are
    # mode-aware; the precedence order is otherwise unchanged. (#798: the
    # Fast-Fix lane and the separate High-Risk architecture stop are retired;
    # A6 has one planning stop.)
    release_derived = is_release_derived_mode(s.get("dia_mode"))
    if not release_derived and not s.get("prd_present"):
        return _na("claude-command", f"Define feature (no PRD yet for #{feat})")
    if not s.get("spec_present"):
        if release_derived:
            return _na(
                "claude-command",
                f"Define feature --release-derived for #{feat} (no derived profile yet)",
            )
        return _na("claude-command", f"Write tech spec for #{feat}")
    if not s.get("task_plan_present"):
        return _na("claude-command", f"Plan tasks for #{feat}")
    # 3/4. The ONE planning gate (#443, NR-8), bound to the planning package id
    # — requirements, design and task plan reviewed together, approved once.
    # It is resolved HERE, after the task plan exists, because the package is
    # not complete before then; a changed package id is normal stale-review
    # recovery, never corruption.
    if s.get("package_changed"):
        return _na(
            "chatgpt-review",
            f"{PLANNING_REVIEW_COMMAND} for #{feat}",
            s.get("planning_package_id"),
        )
    act = _planning_gate_action(
        s.get("planning_gate", "accepted"),
        PLANNING_REVIEW_COMMAND,
        s.get("planning_package_id"),
        feat,
    )
    if act:
        return act
    # Merged Feature: closure resume or Done. Placed HERE (Feature #315, PRD
    # req 8b) — after the accepted task-plan gate, before the implement frontier
    # — because everything below is a PRE-merge concern: implementation,
    # verification, final acceptance, CI, unsafe-ready-state and release
    # authorization. Post-merge every child task is `Done`, so the pre-merge
    # frontier at level 6 would otherwise intercept a finished Feature and
    # answer "Implement" forever. The branch is guarded solely by `merged`, so
    # no pre-merge snapshot can reach it and all pre-merge precedence is
    # unchanged; corruption, scope decisions and every planning gate above
    # still outrank it.
    if s.get("merged"):
        if s.get("closure_complete"):
            return _na("complete", "Feature complete — no workflow action remains.")
        return _na("claude-command", f"Release Feature #{feat} (finish post-merge closure)")
    # 6. Implement / resume frontier.
    if tasks and not feature_is_complete(tasks):
        return _na("claude-command", f"Implement Feature #{feat}")
    # 7. Verification. Fail closed (#798 T5 review F2): only an explicit True, which
    # `feature-status` derives from the verified revision at the live head, counts as
    # verified; an absent or any other value recommends Verify.
    if s.get("verification_done") is not True:
        return _na("claude-command", f"Verify Feature #{feat}")
    # 8. Readiness ordering (#798, PRD C6). Verify's last step marks the PR ready, and
    # readiness starts the mandatory exact-head CI, so a non-draft PR is the normal state
    # from here on. A draft integration-based PR after Verify has no exact-head proof (a
    # skipped draft run never counts), so its next step is readiness, ahead of acceptance
    # and CI: `release` marks it ready and stops as pending.
    pr = s.get("pr") or {}
    if pr.get("is_draft") is True and pr.get("base") == _integration_branch():
        return _na(
            "claude-command",
            f"Release Feature #{feat} (marks the still-draft PR ready and stops as pending; "
            "the exact-head CI then runs)",
        )
    # 9-13. Final-acceptance / CI / release states (pre-merge). A11: Final
    # Acceptance only when `dia_r4.fa_required` (High-Risk or unknown, or more
    # than one task).
    fa = s.get("final_acceptance")
    skip_fa = not dia_r4.fa_required(s.get("high_risk"), len(tasks))
    if not skip_fa and fa == "changes-requested":
        return _na(
            "claude-command", f"Correct the flagged work, then re-run acceptance for #{feat}"
        )
    head = s.get("head")
    if not skip_fa and (
        not isinstance(fa, dict) or fa.get("boundHead") != head or fa.get("currentHead") != head
    ):
        # no PASS bound to the CURRENT head (incl. a stale older-head PASS)
        return _na("chatgpt-review", f"Final acceptance review for #{feat}", head)
    # a PASS is bound to the live head; now the release invariants.
    if s.get("ci") == "pending":
        return _na("blocked", f"Required CI in progress on {head} — waiting")
    if s.get("ci") in ("failed", "failure"):
        return _na("claude-command", f"Correct the CI failure on #{feat}, then re-run acceptance")
    if s.get("ci") == "unconfigured":
        # No required CI is configured: only the explicit, PO-enabled no-CI path may stand in.
        if (dia_config.section("required_ci", {}).get("no_ci") or {}).get("enabled") is True:
            return _na(
                "human-decision",
                f"Post the no-CI evidence (`dia-no-ci`, Product Owner attestation of independent verification) for the current head "
                f"{head} of #{feat}",
            )
        return _na(
            "blocked",
            f"No required CI is configured for #{feat} and required_ci.no_ci is not enabled — "
            "enable it (Product Owner decision) or configure a required workflow",
        )
    if pr.get("is_draft") is not False or pr.get("base") != _integration_branch():
        return _na(
            "blocked",
            f"PR for #{feat} is missing or does not target the integration branch — "
            "unsafe before authorization",
        )
    # 12. Release authorization pending (PASS bound to head, CI green at the ready PR head).
    return _na("human-decision", f"Authorize merge, then Release Feature #{feat}")


# The consumed-attempt count is the reservation's own durable pair
# `correctionProblemId` + `correctionAttempts` (#443, NR-5). `rehydrate_budget`,
# `reconcile_reservations` and their `BudgetError` are deleted with no
# replacement: reconstructing the count from durable checkpoint history could
# itself fail, and a budget that could not be rebuilt was one more way to block
# progress on an inability to READ history. The pair needs no reconstruction —
# it IS the current consecutive problem and its count, and it dies with the
# reservation at release.


# Categories that always escalate to the human regardless of the correction
# budget (PRD req 13). Everything else is auto-corrected within the budget.
ESCALATION_CATEGORIES = ("scope", "architecture", "destructive", "external-blocker")


def should_escalate(budget_count: int, category: str | None = None) -> bool:
    """AC6 / PRD req 13: attempts 1..MAX are auto-corrected WITHOUT human
    escalation; escalation happens ONLY when the two-attempt budget is
    exhausted (``budget_count >= MAX_ATTEMPTS``) OR the problem is in an
    approved escalation category (product/scope/architecture, destructive
    action, external blocker). A routine in-scope defect below budget never
    escalates."""
    if category in ESCALATION_CATEGORIES:
        return True
    return budget_count >= MAX_CORRECTION_ATTEMPTS


def build_status_snapshot(client, feature, head_branch, *, gates=None):
    """Read-only DiaGh -> snapshot assembly for the next-action resolver
    (Feature #305 / T7, production boundary M7). Assembles the fields derivable
    from the live GitHub state — Feature Status, the task graph, pre-merge
    corruption, and the draft-PR head/base/merged/draft — then overlays any
    caller-supplied planning-gate fields (`gates`). Performs NO mutation.

    The live PR merged state is read BEFORE the pre-merge lifecycle assertion
    (Feature #315 / T1): `check_pre_merge_lifecycle` is a pre-merge-only
    invariant, but post-merge every child task IS `Done` by design (`release`
    owns that transition), so applying it unconditionally reported the normal
    terminal state as corruption and starved :func:`resolve_next_action`'s
    completion branch. An unconfirmed merge is never assumed: an absent, open,
    or closed-unmerged PR all leave `merged` False and stay fail-closed, and a
    `find_feature_pr`/`read_pr` transport failure propagates rather than being
    caught and assumed in either direction.

    Returns a snapshot dict consumable by :func:`resolve_next_action`.
    """
    tasks = assemble_task_graph(client, feature)
    feature_status = client.read_field_value(feature, "Status")
    pr = {}
    merged = False
    head = None
    pr_number = client.find_feature_pr(head_branch)
    if pr_number is not None:
        prd = client.read_pr(pr_number)
        pr = {"is_draft": prd.get("is_draft"), "base": prd.get("base_ref")}
        merged = bool(prd.get("merged"))
        head = prd.get("head_sha")
    corruption = None
    if not merged:  # absent / open / closed-unmerged all fail closed here
        try:
            check_pre_merge_lifecycle(tasks)
        except LifecycleIntegrityError as exc:
            corruption = str(exc)
    snapshot = {
        "feature": feature,
        "feature_status": feature_status,
        "tasks": tasks,
        "corruption": corruption,
        "pr": pr,
        "merged": merged,
        "head": head,
    }
    if gates:
        snapshot.update(gates)
    return snapshot


# ---------------------------------------------------------------------------
# Feature #318 / T2 — coordinator authority, isolated agent execution, and the
# R11 protected-state boundary.
#
# Everything below is PURE: no I/O, no clock, no network. All transport lives
# in `dia_gh` / `dia_lock`. Under the approved trusted-but-fallible threat
# model (PRD R42-R44) DETECTION is the enforceable guarantee and prevention is
# best-effort, so these functions must never be described as preventing a
# determined same-credential process from mutating anything.
#
# No function here consults elapsed time, and none may. The reservation is
# non-expiring: there is no lease term, no renewal, no grace period, no
# reclamation of an abandoned holder, and no automatic takeover at any age
# (PRD R40). A governance test scans this module's executable tokens to keep
# that true.
# ---------------------------------------------------------------------------


class IsolationError(ImplementError):
    """A coordinator/agent isolation invariant failed closed (PRD R26, R27).

    Carries a machine-readable `.reason` so each fail-closed condition is
    distinguishable — a single generic error would make "isolation could not
    be established" indistinguishable from "the agents were not distinct", and
    the operator response differs.
    """

    def __init__(self, reason: str, message: str | None = None):
        self.reason = reason
        super().__init__(message or FAIL_CLOSED_REASONS.get(reason, reason))


# Each R26 condition gets its OWN reason. Sharing one would collapse distinct
# operator responses (install the capability / fix the workspace / re-record
# identities / resolve a duplicate reservation) into one unactionable message.
R26_FAIL_CLOSED_REASONS = (
    "subagent-capability-unavailable",
    "worktree-unavailable",
    "agent-identity-unrecordable",
    "multiple-active-reservations",
    "roles-not-distinct",
    "fresh-reviewer-unavailable",
    "evidence-not-reconstructable",
)

FAIL_CLOSED_REASONS = {
    "subagent-capability-unavailable": (
        "the required sub-agent capability is not available in this runtime, so no isolated "
        "implementation agent can be created"
    ),
    "worktree-unavailable": (
        "an isolated worktree could not be established for the task, so the agent would run "
        "in the coordinator's own checkout"
    ),
    "agent-identity-unrecordable": (
        "an agent role identifier is absent or malformed, so role separation cannot be "
        "recorded or proven"
    ),
    "multiple-active-reservations": (
        "more than one active task reservation exists for this Feature, so serialisation is "
        "already broken"
    ),
    "roles-not-distinct": (
        "the implementation agent and the reviewer are not demonstrably distinct"
    ),
    "fresh-reviewer-unavailable": (
        "the required fresh-context reviewer could not be created, so the adversarial review "
        "cannot happen"
    ),
    "evidence-not-reconstructable": (
        "coordinator validation could not reconstruct the completion evidence from durable "
        "Git state"
    ),
    "no-active-reservation": (
        "no active task reservation exists, so there is nothing authorising this task to run"
    ),
    # Feature #443 / NR-5: liveness is established TRANSIENTLY, at the moment
    # release, recovery, clearing or reassignment needs it, and is never
    # stored. Both of these stop the CURRENT attempt only.
    "worker-active": (
        "a worker for this reservation is still clearly running, so nothing may clear it, "
        "claim it or replace it"
    ),
    "worker-liveness-indeterminate": (
        "whether a worker for this reservation is still running could not be established, "
        "so this attempt stops; the condition is recoverable - the next attempt may "
        "establish the fact and proceed, and nothing about it is written down"
    ),
    "human-authorization-required": (
        "explicit human destructive authorization is required and was not given"
    ),
    "actor-required": (
        "a named human actor is required to record who performed the destructive action"
    ),
    # Feature #318 / T3.
    "review-not-usable": (
        "the recorded task review cannot be relied on: it did not pass, or it was performed "
        "against a different task revision than the one now on the branch"
    ),
    "reservation-not-attributable": (
        "the reservation record cannot be attributed, or the observed world contradicts it, "
        "so re-entry is refused rather than guessed at"
    ),
    "coordinator-validation-required": (
        "coordinator validation has not completed, so neither integration into the Feature "
        "branch nor the move to Review may proceed"
    ),
}


def _fail_closed(reason: str, detail: str = "") -> None:
    message = FAIL_CLOSED_REASONS[reason]
    raise IsolationError(reason, f"{reason}: {message}{(' - ' + detail) if detail else ''}")


# ---------------------------------------------------------------------------
# R26 preflight
# ---------------------------------------------------------------------------

_PREFLIGHT_BOOLEAN_CHECKS = (
    ("subagent_capability", "subagent-capability-unavailable"),
    ("worktree_created", "worktree-unavailable"),
    ("agent_identities_recorded", "agent-identity-unrecordable"),
)

_PREFLIGHT_TRAILING_CHECKS = (
    ("roles_distinct", "roles-not-distinct"),
    ("fresh_reviewer_available", "fresh-reviewer-unavailable"),
    ("evidence_reconstructed", "evidence-not-reconstructable"),
)


def assert_isolation_preflight(capabilities: dict) -> None:
    """Fail closed with a DISTINCT reason for every PRD R26 condition.

    An unreported capability is treated as unsatisfied — never as satisfied by
    default. Isolation is non-waivable (PRD R27): this function takes no
    override, no permissive mode, and no argument that would let a caller
    proceed in the coordinator's own context. The only permitted responses to a
    failure are to pause, to abort, or to correct the environment or scope.
    """
    caps = capabilities or {}
    for key, reason in _PREFLIGHT_BOOLEAN_CHECKS:
        if caps.get(key) is not True:
            _fail_closed(reason, f"{key}={caps.get(key)!r}")
    count = caps.get("active_reservation_count")
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        _fail_closed("no-active-reservation", f"active_reservation_count={count!r}")
    if count > 1:
        _fail_closed("multiple-active-reservations", f"active_reservation_count={count!r}")
    for key, reason in _PREFLIGHT_TRAILING_CHECKS:
        if caps.get(key) is not True:
            _fail_closed(reason, f"{key}={caps.get(key)!r}")


# ---------------------------------------------------------------------------
# R14 / R15 role distinctness
# ---------------------------------------------------------------------------

AGENT_ROLE_KEYS = ("coordinatorId", "implementationAgentId", "reviewerAgentId")

_AGENT_ID_PATTERN = _re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/+-]{2,127}$")


def validate_agent_roles(record: dict) -> dict:
    """Fail closed unless the coordinator, implementation-agent and reviewer
    identifiers are all present, well-formed and PAIRWISE distinct (AC4).

    Distinctness is judged CASE-FOLDED (correction round 2, N2). This is the
    function that PROVES R15, so it of all of them must not treat two spellings
    of one identity as two people: `coordinatorId='coord-1'` with
    `implementationAgentId='Coord-1'` previously passed as distinct roles. The
    returned identifiers keep their original casing — folding is for comparison
    only.

    Honest limitation: this proves that three different identifiers were
    recorded and validated. It cannot prove that three genuinely independent
    model contexts existed — nothing available in this environment can — and no
    claim to the contrary may be made from it.
    """
    rec = record or {}
    values = {}
    for key in AGENT_ROLE_KEYS:
        value = rec.get(key)
        if not isinstance(value, str) or not _AGENT_ID_PATTERN.match(value.strip()):
            _fail_closed("agent-identity-unrecordable", f"{key}={value!r}")
        values[key] = value
    for i, first in enumerate(AGENT_ROLE_KEYS):
        for second in AGENT_ROLE_KEYS[i + 1 :]:
            if values[first].strip().casefold() == values[second].strip().casefold():
                _fail_closed(
                    "roles-not-distinct",
                    f"{first}={values[first]!r} and {second}={values[second]!r} are the same "
                    "identity in different case",
                )
    return {key: values[key] for key in AGENT_ROLE_KEYS}


# ---------------------------------------------------------------------------
# R8 / R9 bounded implementation context
# ---------------------------------------------------------------------------

IMPLEMENTATION_CONTEXT_KEYS = (
    "prdRevision",
    "prdBody",
    "techSpecRevision",
    "techSpecBody",
    "taskBody",
    "fingerprint",
    "dependencyFacts",
    "repositoryPaths",
    "checkpoint",
    "worktree",
    "taskBranch",
)


def build_implementation_context(
    *,
    prd_revision,
    prd_body,
    tech_spec_revision,
    tech_spec_body,
    task_body,
    fingerprint,
    dependency_facts,
    repository_paths,
    checkpoint,
    worktree,
    task_branch,
) -> dict:
    """Return the EXACT payload handed to the implementation agent (AC5).

    The coordinator's conversational history is never part of it. The signature
    is closed — every input is mandatory and keyword-only, and there is no
    ``**kwargs`` — so a future leak of coordinator reasoning into the bundle is
    a signature change that fails a test, not a silent addition.

    `checklist`, `matrix` and `criticalContracts` are gone (#443): the task-body
    sections they carried are retired, their builders are deleted, and every
    caller was passing `None`. A key whose only possible value is `None` is not
    a contract.
    """
    return {
        "prdRevision": prd_revision,
        "prdBody": prd_body,
        "techSpecRevision": tech_spec_revision,
        "techSpecBody": tech_spec_body,
        "taskBody": task_body,
        "fingerprint": fingerprint,
        "dependencyFacts": dependency_facts,
        "repositoryPaths": repository_paths,
        "checkpoint": checkpoint,
        "worktree": worktree,
        "taskBranch": task_branch,
    }


# ---------------------------------------------------------------------------
# R31 rollout eligibility (evaluated against DURABLE HISTORY)
# ---------------------------------------------------------------------------

ROLLOUT_APPLICABLE_RISKS = ("standard", "high-risk")
ROLLOUT_ELIGIBLE_STATUSES = ("Planning", "Ready")

ROLLOUT_INELIGIBILITY_REASONS = (
    "not-standard-or-high-risk",
    "status-not-planning-or-ready",
    "previously-in-progress",
    "prior-reservation",
    "implementation-checkpoint-exists",
    "evidence-checkpoint-exists",
    "incomplete-history-record",
)

_ROLLOUT_HISTORY_KEYS = (
    "risk",
    "status",
    "everInProgress",
    "priorReservation",
    "implCheckpointSha",
    "evidenceCheckpointSha",
)


def rollout_ineligibility_reasons(task: dict) -> list:
    """Every reason ``task`` is out of R31 rollout scope; empty when eligible.

    PRD R31b is the load-bearing part: clauses 3-5 are HISTORICAL FACTS. Moving
    a previously-started task back to `Ready` does not make it newly eligible,
    because its history still records that it ran. A record that cannot answer
    those questions fails closed rather than being assumed clean.
    """
    rec = task or {}
    missing = [k for k in _ROLLOUT_HISTORY_KEYS if k not in rec]
    if missing:
        return ["incomplete-history-record"]
    reasons = []
    if rec.get("risk") not in ROLLOUT_APPLICABLE_RISKS:
        reasons.append("not-standard-or-high-risk")
    if rec.get("status") not in ROLLOUT_ELIGIBLE_STATUSES:
        reasons.append("status-not-planning-or-ready")
    if rec.get("everInProgress"):
        reasons.append("previously-in-progress")
    if rec.get("priorReservation"):
        reasons.append("prior-reservation")
    if rec.get("implCheckpointSha"):
        reasons.append("implementation-checkpoint-exists")
    if rec.get("evidenceCheckpointSha"):
        reasons.append("evidence-checkpoint-exists")
    return reasons


def is_rollout_eligible(task: dict) -> bool:
    """True only when every one of the five R31 clauses holds."""
    return not rollout_ineligibility_reasons(task)


# ---------------------------------------------------------------------------
# NR-5 worker liveness: established TRANSIENTLY, never stored
# ---------------------------------------------------------------------------
#
# What this replaces, and why. `workerTermination` was a RECORD FIELD: written
# `unconfirmed` at acquisition, read as unconfirmed when absent or unparseable,
# and checked unconditionally BEFORE authorization inside
# `authorize_destructive_clear`. A coordinator that died therefore left a
# reservation nobody could release, clear or replace - the system blocked
# forever on its own inability to RECORD a fact, which is the one failure NR-5
# forbids.
#
# Liveness is now a QUESTION ASKED AT THE MOMENT IT MATTERS - when release,
# recovery, clearing or reassignment needs to know whether an older worker is
# still running - and the answer is used and discarded. Nothing persisted
# replaces the deleted field: no heartbeat, no worker registry, no stored proof
# of any kind. An indeterminate answer may stop progress now, but because it is
# never written down it can never become a permanent wedge.

LIVENESS_ACTIVE = "active"
LIVENESS_INACTIVE = "inactive"
LIVENESS_INDETERMINATE = "indeterminate"

#: The three, and only three, outcomes of a liveness observation.
LIVENESS_OUTCOMES = (LIVENESS_ACTIVE, LIVENESS_INACTIVE, LIVENESS_INDETERMINATE)


def classify_worker_liveness(observed) -> str:
    """Classify ONE transient observation into exactly one of
    :data:`LIVENESS_OUTCOMES`.

    `observed` is what the caller actually saw just now - the spawned worker's
    terminal status, the absence of a live task worktree - spelled ``"active"``
    or ``"inactive"``. It is never read off the reservation, because the
    reservation carries no such field.

    Anything else is INDETERMINATE: an absent observation, ``None``, an empty
    or unrecognised string, or a value of the wrong type. That is the whole
    safety property - "we could not tell" and "it is not running" must never be
    the same input.
    """
    if isinstance(observed, str):
        value = observed.strip().casefold()
        if value == LIVENESS_ACTIVE:
            return LIVENESS_ACTIVE
        if value == LIVENESS_INACTIVE:
            return LIVENESS_INACTIVE
    return LIVENESS_INDETERMINATE


def assert_worker_not_live(observed, action: str) -> str:
    """Gate ONE attempt at `action` on a transient liveness observation, and
    return the outcome when it is clearly inactive.

    * clearly **active** -> STOP. No clear, no takeover, no replacement.
    * clearly **inactive** -> the caller's existing authorized path proceeds.
    * **indeterminate** -> STOP THIS ATTEMPT, as a recoverable condition.

    "Recoverable" means the NEXT attempt may establish the fact and proceed. It
    does not mean a human may authorise past an unresolved possibility that
    another writer is live - see :func:`authorize_destructive_clear`, which
    evaluates this first and unconditionally.
    """
    outcome = classify_worker_liveness(observed)
    if outcome == LIVENESS_ACTIVE:
        _fail_closed("worker-active", f"refusing {action!r}; the reservation is retained")
    if outcome == LIVENESS_INDETERMINATE:
        _fail_closed(
            "worker-liveness-indeterminate",
            f"refusing {action!r} on this attempt; observe liveness again and retry",
        )
    return outcome


def authorize_destructive_clear(
    record: dict, *, human_authorization, actor, worker_liveness
) -> dict:
    """Clear a held reservation. Two conditions, in this order:

    1. a TRANSIENT liveness observation that is clearly **inactive**;
    2. explicit human destructive authorization, from a named actor.

    The order is the contract (R2-CC2). Liveness is evaluated first and
    unconditionally, so authorization can never buy past a live worker OR past
    an indeterminate answer - no matter who grants it. The answer to
    "indeterminate" is to retry or investigate until the real-world
    single-writer condition is actually established.

    Nothing is written: `clearedBy` and `clearedAt` are deleted from the
    schema, and no liveness or termination fact is persisted in their place.
    The record is returned unchanged so a caller can report what it removed.
    """
    assert_worker_not_live(worker_liveness, "clear")
    if human_authorization is not True:
        _fail_closed("human-authorization-required", f"human_authorization={human_authorization!r}")
    if not isinstance(actor, str) or not actor.strip():
        _fail_closed("actor-required", f"actor={actor!r}")
    return dict(record or {})


# ---------------------------------------------------------------------------
# The reservation LIFECYCLE, review invalidation, reviewer assignment, the
# correction-budget gate, resume reconciliation and the integration gate.
#
# Feature #443 / NR-5 collapsed this. It used to be a nine-state machine with a
# transition table, a guarded-field registry, a second durable write path
# (`apply_guarded_write`), guarded-field drift detection, a durable reviewer
# retirement list and a persisted worker-termination blocker. All of that
# policed a lifecycle whose extra states recorded nothing a decision read: the
# checkpoint SHAs, `coordinatorRerunResult` and `officialStateSnapshot` had no
# reader left once NR-3 cut the integration gate to two conditions.
#
# Every function here is PURE - no I/O, no network and (as everywhere in this
# module) no clock. The CAS write that persists a transition lives in
# `dia_lock.transition`.
# ---------------------------------------------------------------------------

#: The whole lifecycle: `active -> correcting -> active -> released`. Declared
#: here, in the pure module, and re-exported by `dia_lock`, so what a
#: reservation may do is a decision rather than a transport detail, and the two
#: modules cannot drift.
RESERVATION_STATES = ("active", "correcting", "released")

# Identity is fixed at acquisition. A transition that could rewrite the
# implementing agent, the worktree or the task branch would make "duplicates no
# agent or worktree" unprovable, because the record itself could have been
# rewritten to agree with whatever actually happened.
RESERVATION_IMMUTABLE_FIELDS = (
    "v",
    "feature",
    "task",
    "taskKey",
    "coordinatorId",
    "implementationAgentId",
    "sessionId",
    "owner",
    "acquiredAt",
    "worktree",
    "taskBranch",
)

# What a transition MAY carry. An update outside this set fails closed rather
# than being written, so the closed schema cannot be widened by a caller.
#
# `correctionProblemId`, `correctionAttempts` and `state` are deliberately
# absent: `state` is the transition's own argument, and the durable budget PAIR
# is written ONLY by the `correcting` edge, from its own `problem_id` argument,
# so the pair cannot diverge through a neighbouring edge that resets or forges
# either half.
#
# The three fields that ARE updatable are computed by pure validating functions
# - `assign_reviewer` and `record_review_outcome` - which a coordinator calls
# before persisting. Be accurate about what that is worth: with
# `apply_guarded_write` deleted (NR-5) those functions are the INTENDED way to
# compute these values, not the only reachable one. This is the same honest
# bound the rest of the workflow states under the trusted-but-fallible threat
# model: prevention is best-effort, detection is the guarantee, and the
# integration gate still refuses unless the review passed AND covered the
# revision now on the branch.
RESERVATION_UPDATABLE_FIELDS = (
    "reviewerAgentId",
    "reviewPassed",
    "reviewedTaskRevision",
)

# The exact facts `reconcile_reservation` consumes. All are REQUIRED: an
# unreported fact is never treated as satisfied, because "we could not observe
# it" and "it is true" must never be the same input.
RECONCILE_OBSERVED_KEYS = (
    "reservationRefExists",
    "worktreeExists",
    "taskBranchExists",
    "activeReservationCount",
)


def _legal_next_states(from_state) -> tuple:
    """The whole state machine, as three lines of code rather than a table.

    `active -> active` is a SELF-STEP, and it is what a clean round-0 review
    outcome is written on (correction round 2). `reviewPassed` and
    `reviewedTaskRevision` are durable fields whose only write channel is a
    transition's `updates`, so without this edge a task that was never
    corrected had nowhere to record a passing review: it could not reach
    `Review`, and the only way through was `active -> correcting -> active`,
    which mislabels a clean pass as a correction, clears the reviewer and burns
    half the budget. That is precisely the deadlock NR-5 forbids - no progress
    may be blocked by an inability to RECORD something.

    It changes no state and grants no new authority: `updates` still refuses
    every field outside `RESERVATION_UPDATABLE_FIELDS`, identity is still
    immutable, and only the `correcting` edge touches the durable budget pair.
    """
    if from_state == "active":
        return ("active", "correcting", "released")
    if from_state == "correcting":
        return ("active",)
    if from_state == "released":
        return ()
    raise ImplementError(
        f"unknown reservation state {from_state!r} - the legal states are "
        f"{list(RESERVATION_STATES)}"
    )


def apply_reservation_transition(
    record: dict, to_state: str, updates: dict | None = None, *, problem_id: str | None = None
) -> dict:
    """Advance a reservation one legal step and return a NEW record.

    An illegal step raises `ImplementError`; so does an update naming an
    immutable identity field or a field outside
    :data:`RESERVATION_UPDATABLE_FIELDS`.

    The `correcting` edge is the load-bearing one. It requires the
    ``problem_id`` the correction is for, and UNCONDITIONALLY - after any
    caller-supplied updates, so nothing can override it:

    * sets ``reviewPassed`` to False;
    * sets ``reviewerAgentId`` to None;
    * writes the durable budget pair: ``correctionAttempts`` is INCREMENTED
      when ``correctionProblemId`` already names this problem, and otherwise
      ``correctionProblemId`` becomes this problem with ``correctionAttempts``
      reset to 1.

    So a correction cannot leave a usable review behind, and the count it
    advances is always the count of the problem it is actually correcting
    (#443, NR-5). A `correcting` edge with no problem is refused: a count with
    no identity cannot tell attempt 2 of the same problem from attempt 1 of a
    new one, which is the defect the pair exists to remove.

    The pair is the CURRENT CONSECUTIVE problem and budget only. It is not
    correction history - switching problems overwrites it, and it disappears
    with the reservation at release.

    What this edge no longer does is retire the outgoing reviewer: NR-5 drops
    retirement history entirely, and nothing replaces it. A later round may
    appoint the same identity - the reviewer is fresh-context regardless, so a
    reused identifier carries no reused state.
    """
    rec = dict(record or {})
    targets = _legal_next_states(rec.get("state"))
    if to_state not in targets:
        raise ImplementError(
            f"illegal reservation transition {rec.get('state')!r} -> {to_state!r}; "
            f"the legal next states are {list(targets)}"
        )
    changes = dict(updates or {})
    immutable = sorted(set(changes) & set(RESERVATION_IMMUTABLE_FIELDS))
    if immutable:
        raise ImplementError(
            f"a transition may not rewrite identity field(s) {immutable} - agent, worktree and "
            "task-branch identity are fixed at acquisition"
        )
    unknown = sorted(set(changes) - set(RESERVATION_UPDATABLE_FIELDS))
    if unknown:
        raise ImplementError(
            f"a transition may not write field(s) {unknown}; the updatable set is "
            f"{sorted(RESERVATION_UPDATABLE_FIELDS)}"
        )
    out = dict(rec)
    out.update(changes)
    out["state"] = to_state
    if to_state == "correcting":
        if not isinstance(problem_id, str) or not problem_id.strip():
            raise ImplementError(
                f"a correcting transition must name the problem it corrects, got "
                f"{problem_id!r}; the durable budget is a PAIR (problem + count), and a "
                "count with no identity cannot distinguish a second attempt at the same "
                "problem from a first attempt at a new one"
            )
        out["reviewerAgentId"] = None
        out["reviewPassed"] = False
        if rec.get("correctionProblemId") == problem_id:
            out["correctionAttempts"] = int(rec.get("correctionAttempts") or 0) + 1
        else:
            out["correctionProblemId"] = problem_id
            out["correctionAttempts"] = 1
    return out


def assert_review_usable(record: dict, *, current_task_revision) -> None:
    """A recorded task review may be relied on ONLY when it passed AND it was
    performed against the revision now on the branch (AC1, PRD R16).

    A changed reviewed revision makes the prior review unusable — not weaker,
    not advisory, unusable — because it was a review of different code. Fails
    closed; there is no "probably still fine" outcome.
    """
    rec = record or {}
    if rec.get("reviewPassed") is not True:
        _fail_closed("review-not-usable", f"reviewPassed={rec.get('reviewPassed')!r}")
    reviewed = rec.get("reviewedTaskRevision")
    if not isinstance(reviewed, str) or not reviewed.strip():
        _fail_closed("review-not-usable", f"reviewedTaskRevision={reviewed!r}")
    if reviewed != current_task_revision:
        _fail_closed(
            "review-not-usable",
            f"the review covered revision {reviewed!r} but the task is now at "
            f"{current_task_revision!r}",
        )


def assign_reviewer(record: dict, reviewer_id) -> dict:
    """Record the reviewer identity on the reservation, or fail closed.

    Rejected: a malformed identifier; the coordinator; and the implementation
    agent for the current round. That is the whole of it. NR-5 drops the
    retirement list, so a reviewer who reviewed an earlier round of this task
    may be appointed again - the PRD makes that call, and the reviewer is
    fresh-context regardless, so the reused identity carries no reused state.

    Case-folded on BOTH sides: `_AGENT_ID_PATTERN` admits mixed case, so `REV-1`
    and `rev-1` are two spellings of one identity under every naming scheme this
    workflow uses, and an exact `==` would treat them as different people.

    Honest limitation, unchanged from `validate_agent_roles`: this proves a
    different identifier was recorded and validated. It cannot prove a genuinely
    independent model context existed, and no claim to that effect may be made
    from it.
    """
    rec = record or {}
    if not isinstance(reviewer_id, str) or not _AGENT_ID_PATTERN.match(reviewer_id.strip()):
        _fail_closed("agent-identity-unrecordable", f"reviewerAgentId={reviewer_id!r}")
    candidate = reviewer_id.strip()
    folded = candidate.casefold()
    for key in ("coordinatorId", "implementationAgentId"):
        other = rec.get(key)
        if isinstance(other, str) and folded == other.strip().casefold():
            _fail_closed("roles-not-distinct", f"{key} == reviewerAgentId == {candidate!r}")
    out = dict(rec)
    out["reviewerAgentId"] = candidate
    return out


def assert_reviewer_assigned(record: dict) -> str:
    """Fail closed unless the record carries an ACTUAL reviewer, and return it.

    The three role identifiers must be present, well-formed and pairwise
    distinct (`validate_agent_roles` - which also covers "no reviewer at all",
    because `None` is not a well-formed identifier). Nothing else: this is an
    identity check, not a verdict check.

    Why re-check here rather than trusting appointment: a correction clears the
    reviewer, and no code path can force a successor to be appointed - that is a
    step a coordinator performs. So the only place the absence can be caught
    reliably is where the absence would do harm.
    """
    return validate_agent_roles(record)["reviewerAgentId"]


def _review_target(record: dict, task) -> tuple:
    """The lane a review is recorded on: ``(out, lane)`` where `out` is a copy
    of `record` and `lane` the dict inside it to write. A v2 record names the
    lane by `task`; a flat lane view (the single-lane v1 shape) is its own
    lane and must be for `task`."""
    if isinstance(record, dict) and isinstance(record.get("lanes"), list):
        out = _copy_record(record)
        return out, out["lanes"][_lane_index(out, task)]
    out = _json.loads(_json.dumps(record or {}))
    if out.get("task", task) != task:
        raise ImplementError(f"the record is task {out.get('task')!r}, not {task!r}")
    return out, out


def record_review_outcome(
    record: dict,
    *,
    task,
    outcome: dict,
    comment_id,
    contract: dict,
) -> dict:
    """The ONE review-recording authority (#710 A3; F1). It is the only writer
    of `reviewPassed` / `reviewedTaskRevision` / `reviewCommentId`, and a lane
    transition cannot write them. Returns a new record; never mutates.

    `outcome` is `classify_task_review(body, overrides=…)` for the posted
    `dia-task-review` comment `comment_id`; `record` is the v2 reservation (or
    a flat lane view) and `task` its lane. In order, it refuses:

    1. an unusable review — no block, an inconsistent envelope (for example a
       PASS carrying a trigger) or a scope escalation. It is discarded, opens
       no correction and spends no budget (D4);
    2. a review of another Feature, task or task key than `contract`
       (``{"feature", "taskKey"}``), or an unusable comment id;
    3. a lane with no assigned, pairwise-distinct reviewer, or an envelope
       whose `reviewerAgentId` is not distinct from the lane's coordinator and
       implementation agent.

    Then it binds, as one fact: ``reviewPassed`` = (effective verdict ==
    PASS), ``reviewedTaskRevision`` = the review's ``reviewedRevision``,
    ``reviewCommentId`` = `comment_id`. Non-trigger findings are not recorded
    here: Verify triages them (kernel A9.3). `assert_review_usable` and
    `assert_integration_permitted` are unchanged: two conditions (NR-3)."""
    review = (outcome or {}).get("review")
    if review is None or outcome.get("verdict") not in ("PASS", "CHANGES_REQUIRED"):
        raise ImplementError(
            "only a PASS or CHANGES_REQUIRED task review is recorded; an inconsistent review "
            "or a scope escalation is discarded, spends no budget, and a fresh reviewer is "
            "appointed"
        )
    contract = contract if isinstance(contract, dict) else {}
    if (review["feature"], review["task"], review["taskKey"]) != (
        contract.get("feature"),
        task,
        contract.get("taskKey"),
    ):
        raise ImplementError(
            f"the review is of #{review['feature']} task {review['task']} "
            f"({review['taskKey']!r}), not the lane being recorded"
        )
    if not isinstance(comment_id, int) or isinstance(comment_id, bool) or comment_id <= 0:
        raise ImplementError(f"a recorded review binds its comment id, got {comment_id!r}")
    out, lane = _review_target(record, task)
    view = {**out, **lane} if lane is not out else out
    assert_reviewer_assigned(view)
    assign_reviewer(view, review["reviewerAgentId"])
    lane["reviewPassed"] = outcome["verdict"] == "PASS"
    lane["reviewedTaskRevision"] = review["reviewedRevision"]
    lane["reviewCommentId"] = comment_id
    return out


def assert_correction_permitted(
    record: dict, *, problem_id: str, tl_record=None, human_decision=None
) -> int:
    """Decide whether a correction attempt for `problem_id` may proceed, and
    return the attempt number the ensuing `correcting` transition will record
    (kernel K3, per problem; `dia_r4.k3_gate`).

    Two things are enforced, in this order:

    1. the reservation must be in a state from which a correction is a legal
       transition — a correction is a lifecycle step, not a free action;
    2. K3 for the CURRENT problem: attempts 1 and 2 are ordinary, attempt 3
       needs a recorded Technical Lead consultation (`tl_record`, a comment
       id) and attempt 4 or later a human decision (`human_decision`, a
       comment id); otherwise `IsolationError("k3-bound")` and NO repair is
       attempted. The stop raises; it never deadlocks.

    **The durable pair is the only authority.** The consumed count is
    `record["correctionAttempts"]` *when* `record["correctionProblemId"]` names
    this problem, and zero otherwise — so a different problem is always attempt
    1, however much the previous one spent. There is no in-memory budget
    dictionary: a resumed coordinator has only the ref, and a gate that read a
    second, process-local tally would decide from something the durable record
    does not say.

    **Reserve before repairing.** The attempt is reserved by persisting the
    `correcting` transition (which writes the pair), and that must happen BEFORE
    the repair, so a crash mid-repair still consumes it. This function decides;
    `apply_reservation_transition(..., problem_id=…)` records.
    """
    rec = record or {}
    if "correcting" not in _legal_next_states(rec.get("state")):
        raise ImplementError(f"a correction is not a legal step from state {rec.get('state')!r}")
    if not isinstance(problem_id, str) or not problem_id.strip():
        raise ImplementError(f"a correction must name the problem it corrects, got {problem_id!r}")
    consumed = (
        int(rec.get("correctionAttempts") or 0)
        if rec.get("correctionProblemId") == problem_id
        else 0
    )
    return dia_r4.k3_gate(consumed + 1, tl_record=tl_record, human_decision=human_decision)


def reconcile_reservation(record: dict, observed_world: dict) -> dict:
    """Return the deterministic re-entry plan for an interrupted task (AC4).

    PURE and deterministic in the sense PRD R38 requires: the same record plus
    the same observed facts always yield the same conclusion, independent of
    timing, of ordering, and of which session performs the reconciliation. The
    plan is a function of the record and the world — never of the caller.

    Resume REUSES what the record already holds: the implementation agent, the
    reviewer (or `freshReviewerRequired` when a correction retired it), the
    worktree and the task branch. It states explicitly that no `create_ref`, no
    second worktree, no second implementation agent and no new task are
    required or permitted, so a resumed run cannot duplicate any of them.

    Fails closed (`IsolationError("reservation-not-attributable")`) on a record
    that cannot be attributed, or an observed world that contradicts it — a
    missing worktree, an absent reservation ref, or more than one active
    reservation. Ambiguity is never resolved by guessing.

    The re-entry plan's key set is no longer declared as a constant
    (`RESERVATION_RESUME_PLAN_KEYS` is deleted with no replacement, NR-5):
    the shape is the return statement below, and asserting on a second
    declaration of it was proof about proof.
    """
    rec = record if isinstance(record, dict) else {}
    world = observed_world if isinstance(observed_world, dict) else {}

    unreported = [key for key in RECONCILE_OBSERVED_KEYS if key not in world]
    if unreported:
        _fail_closed(
            "reservation-not-attributable",
            f"the observed world does not report {unreported}; an unobserved fact is never "
            "assumed satisfied",
        )
    if rec.get("state") not in RESERVATION_STATES:
        _fail_closed("reservation-not-attributable", f"state={rec.get('state')!r}")
    for key in ("implementationAgentId", "worktree", "taskBranch"):
        value = rec.get(key)
        if not isinstance(value, str) or not value.strip():
            _fail_closed("reservation-not-attributable", f"{key}={value!r}")
    for key in ("reservationRefExists", "worktreeExists", "taskBranchExists"):
        if world.get(key) is not True:
            _fail_closed(
                "reservation-not-attributable",
                f"the record describes a live task but {key}={world.get(key)!r}",
            )
    count = world.get("activeReservationCount")
    if not isinstance(count, int) or isinstance(count, bool) or count != 1:
        _fail_closed(
            "reservation-not-attributable", f"activeReservationCount={count!r} (exactly 1 required)"
        )

    reviewer = rec.get("reviewerAgentId")
    reviewer_recorded = isinstance(reviewer, str) and bool(reviewer.strip())
    return {
        "action": "resume",
        "resumeState": rec["state"],
        "implementationAgentId": rec["implementationAgentId"],
        "reviewerAgentId": reviewer if reviewer_recorded else None,
        "worktree": rec["worktree"],
        "taskBranch": rec["taskBranch"],
        "createRefRequired": False,
        "newWorktreeRequired": False,
        "newImplementationAgentRequired": False,
        "newTaskPermitted": False,
        "freshReviewerRequired": not reviewer_recorded,
    }


def assert_integration_permitted(record: dict, *, current_task_revision) -> None:
    """Gate BOTH the integration of a task branch into the official Feature
    branch AND the task's move to `Review` (Feature #443, NR-3).

    EXACTLY TWO conditions, in full:

    * ``record["reviewPassed"] is True``, and
    * ``record["reviewedTaskRevision"] == current_task_revision``.

    Not three. The `coordinator-validated` state, the `coordinatorRerunResult`
    field and the printout obligation are deleted: the implementer's focused
    tests ran before the reviewer saw anything, and exact-head CI is the
    release gate, so re-asserting a validation after review is proof about
    proof.

    One gate still covers both actions deliberately: a separate check for the
    Status write would be a second place to forget, and `Review` reached around
    this gate is indistinguishable from `Review` reached through it. The
    executable Status path is `dia_lock.move_task_to_review`, which calls this
    before writing.

    Binding the second condition to the revision NOW on the branch is what
    makes a repair made without a lifecycle transition block integration: a
    changed revision blocks it whether or not the reservation was ever
    transitioned."""
    rec = record or {}
    if rec.get("reviewPassed") is not True:
        _fail_closed("review-not-usable", f"reviewPassed={rec.get('reviewPassed')!r}")
    reviewed = rec.get("reviewedTaskRevision")
    if not isinstance(reviewed, str) or not reviewed.strip() or reviewed != current_task_revision:
        # One condition, guarded against its own degenerate form: an absent or
        # empty `reviewedTaskRevision` binds no revision at all, so it can never
        # satisfy "the review covered the revision now present" — not even
        # against an equally absent `current_task_revision`. The guard only ever
        # fails MORE closed; it adds no second thing to be true.
        _fail_closed(
            "review-not-usable",
            f"the review covered revision {reviewed!r} but the task "
            f"is now at {current_task_revision!r}",
        )


# ---------------------------------------------------------------------------
# #710 B1 — the reservation v2 lane state machine (pure).
#
# The reservation stays ONE ref per Feature (DD6). Its v2 record holds a
# `lanes` list; every lane operation is one compare-and-swap on that ref, so
# every record-wide invariant is checked atomically in one validated record
# (`dia_lock.validate_reservation_record`). These functions decide; they never
# write. Each returns a NEW record and never mutates its input.
#
# At one lane (the default for every Feature, D1) this reduces exactly to the
# serial lifecycle above: a lane is born `active`, `correcting` writes the
# durable budget pair through `apply_reservation_transition` (the one budget
# authority), and the pure gates read `lane_view(record)`, which has the v1
# shape they were written for (C4).
# ---------------------------------------------------------------------------

#: The ceiling any authorised limit may reach (D1).
MAX_PARALLEL_TASKS_CEILING = 3

#: Lane states (inv#74; narrowed by #798): the lifecycle's `active` and
#: `correcting`. A lane is never `released`: the last lane is removed by
#: deleting the ref, and any other by `apply_remove_lane`.
LANE_STATES = ("active", "correcting")

#: Fixed at lane acquisition.
LANE_IDENTITY_FIELDS = ("task", "taskKey", "implementationAgentId", "worktree", "taskBranch")

#: What a lane transition MAY carry. The review OUTCOME fields
#: (`reviewPassed`, `reviewedTaskRevision`, `reviewCommentId`) are absent on
#: purpose: they are written only by :func:`record_review_outcome`, the one
#: review-recording authority (F1). The state and budget pair are the edge's
#: own business.
LANE_UPDATABLE_FIELDS = ("reviewerAgentId", "baseRevision")

_LANE_EDGES = {
    "active": ("active", "correcting"),
    "correcting": ("active",),
}

_RECORD_IDENTITY_FIELDS = ("feature", "coordinatorId", "sessionId", "owner", "acquiredAt")

_BUDGET_VIEW_FIELDS = (
    "state",
    "implementationAgentId",
    "reviewerAgentId",
    "correctionProblemId",
    "correctionAttempts",
    "reviewPassed",
    "reviewedTaskRevision",
)

#: What the `correcting` edge of `apply_reservation_transition` decides for a
#: lane: the review clearing and the durable budget pair.
_BUDGET_WRITE_BACK = (
    "reviewerAgentId",
    "reviewPassed",
    "correctionProblemId",
    "correctionAttempts",
)


def _copy_record(record) -> dict:
    if not isinstance(record, dict) or not isinstance(record.get("lanes"), list):
        raise ImplementError("a lane operation needs a v2 reservation record with a lanes list")
    return _json.loads(_json.dumps(record))


def _lane_index(record: dict, task) -> int:
    matches = [i for i, lane in enumerate(record["lanes"]) if lane.get("task") == task]
    if len(matches) != 1:
        raise ImplementError(f"the reservation holds no single lane for task {task!r}")
    return matches[0]


def _is_limit(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def effective_parallel_limit(record: dict) -> int:
    """How many lanes may be held now: ``maxParallelTasks`` (0 when unusable)."""
    limit = (record or {}).get("maxParallelTasks")
    return limit if _is_limit(limit) and limit >= 1 else 0


def effective_authorized_limit(record: dict) -> int:
    """``authorizedMaxParallelTasks`` (0 when unusable)."""
    limit = (record or {}).get("authorizedMaxParallelTasks")
    return limit if _is_limit(limit) and limit >= 1 else 0


def lane_view(record: dict, task=None) -> dict:
    """The flat, v1-shaped projection of one lane — the record identity plus
    the lane's own fields — that the pure lifecycle gates
    (`assign_reviewer`, `assert_review_usable`, `assert_integration_permitted`,
    `assert_correction_permitted`) read. It is a projection, never written.
    With no `task`, the record must hold exactly one lane."""
    if not isinstance(record, dict) or not isinstance(record.get("lanes"), list):
        raise ImplementError("lane_view needs a v2 reservation record")
    if task is None:
        if len(record["lanes"]) != 1:
            raise ImplementError(
                f"the reservation holds {len(record['lanes'])} lanes; name the task to view"
            )
        lane = record["lanes"][0]
    else:
        lane = record["lanes"][_lane_index(record, task)]
    view = {key: record.get(key) for key in _RECORD_IDENTITY_FIELDS}
    view.update(_json.loads(_json.dumps(lane)))
    return view


def _clear_lane_review(lane: dict) -> None:
    """The v2 review-clearing step (B1): a re-anchor, and another lane's
    integration that makes this one stale (A8, :func:`apply_delta_rereview`), each make
    the prior review unusable and require a fresh reviewer. It clears; it can
    never record a pass."""
    lane["reviewPassed"] = False
    lane["reviewCommentId"] = None
    lane["reviewerAgentId"] = None


def _dequeue(record: dict, task) -> None:
    record["integrationQueue"] = [t for t in record["integrationQueue"] if t != task]


def apply_lane_transition(
    record: dict,
    task,
    to_state: str,
    updates: dict | None = None,
    *,
    problem_id: str | None = None,
) -> dict:
    """Advance one lane one legal edge (B1) and return a NEW record.

    ============================  ==================================================
    ``active -> active``          self-step: records a reviewer, or re-anchors via
                                  ``baseRevision`` (which clears the review and keeps
                                  the queue position)
    ``active -> correcting``      requires `problem_id`; the budget pair and the
                                  review clearing come from
                                  :func:`apply_reservation_transition`; leaves the
                                  queue
    ``correcting -> active``      unchanged from today
    ============================  ==================================================

    Every other edge raises `ImplementError`, as does an update outside
    :data:`LANE_UPDATABLE_FIELDS` or naming an identity field. Record-wide
    invariants are checked when the record is written
    (`dia_lock.validate_reservation_record`)."""
    out = _copy_record(record)
    lane = out["lanes"][_lane_index(out, task)]
    start = lane.get("state")
    if start not in _LANE_EDGES:
        raise ImplementError(f"unknown lane state {start!r}; the lane states are {LANE_STATES}")
    if to_state not in _LANE_EDGES[start]:
        raise ImplementError(
            f"illegal lane transition {start!r} -> {to_state!r}; the legal next states are "
            f"{list(_LANE_EDGES[start])}"
        )
    changes = dict(updates or {})
    identity = sorted(set(changes) & set(LANE_IDENTITY_FIELDS))
    if identity:
        raise ImplementError(f"a lane transition may not rewrite identity field(s) {identity}")
    unknown = sorted(set(changes) - set(LANE_UPDATABLE_FIELDS))
    if unknown:
        raise ImplementError(
            f"a lane transition may not write field(s) {unknown}; the updatable set is "
            f"{list(LANE_UPDATABLE_FIELDS)}"
        )
    reanchor = "baseRevision" in changes and changes["baseRevision"] != lane.get("baseRevision")
    lane.update(changes)
    if changes.get("reviewerAgentId") is not None:
        assign_reviewer(lane_view(out, task), changes["reviewerAgentId"])
    if to_state == "correcting":
        view = {key: lane.get(key) for key in _BUDGET_VIEW_FIELDS}
        view["coordinatorId"] = out.get("coordinatorId")
        budget = apply_reservation_transition(view, "correcting", problem_id=problem_id)
        lane.update({key: budget[key] for key in _BUDGET_WRITE_BACK})
        lane.update(reviewCommentId=None)
        _dequeue(out, task)
    elif start == "active" and reanchor:
        _clear_lane_review(lane)
    lane.update(state=to_state)
    return out


#: What a lane is born with for its review (F1): nothing. Only
#: :func:`record_review_outcome` ever writes these.
_UNREVIEWED = {"reviewPassed": False, "reviewedTaskRevision": None, "reviewCommentId": None}


def assert_lane_born_unreviewed(lane: dict) -> None:
    """Refuse a lane that is being CREATED with any review outcome (#714
    residual F1): ``reviewPassed`` must be False and ``reviewedTaskRevision``
    and ``reviewCommentId`` None, on both creation paths (`dia_lock.acquire`
    and `apply_add_lane`). The one review-recording authority,
    :func:`record_review_outcome`, is then the only way a lane can come to
    satisfy :func:`assert_integration_permitted`."""
    lane = lane if isinstance(lane, dict) else {}
    carried = {k: lane.get(k) for k in _UNREVIEWED if lane.get(k) != _UNREVIEWED[k]}
    if carried or lane.get("reviewPassed") is not False:
        raise ImplementError(
            f"lane {lane.get('task')!r} must be born unreviewed, but carries {carried}; a review "
            "is recorded only by record_review_outcome / dia_lock.record_review"
        )


def apply_add_lane(record: dict, lane: dict) -> dict:
    """Add a lane (B1; #798 r5): born unreviewed
    (:func:`assert_lane_born_unreviewed`), a free slot within
    ``maxParallelTasks``, the task absent and the new lane `active`. Whether
    two tasks may run in parallel at all is the coordinator's A8 judgement,
    stated in the lane's first commit message; no proof or claim is recorded."""
    assert_lane_born_unreviewed(lane)
    out = _copy_record(record)
    new = _json.loads(_json.dumps(lane))
    if any(existing.get("task") == new.get("task") for existing in out["lanes"]):
        raise ImplementError(f"task {new.get('task')!r} already holds a lane")
    if len(out["lanes"]) >= effective_parallel_limit(out):
        raise ImplementError(
            f"no free lane: {len(out['lanes'])} lane(s) held, limit "
            f"{effective_parallel_limit(out)} (maxParallelTasks={out.get('maxParallelTasks')})"
        )
    if new.get("state") != "active":
        raise ImplementError("a lane is added `active`")
    out["lanes"].append(new)
    return out


def apply_remove_lane(record: dict, task) -> dict:
    """Remove a non-last lane after integration or a human-authorised clear.
    The last lane is removed by deleting the ref (`dia_lock.release`)."""
    out = _copy_record(record)
    index = _lane_index(out, task)
    if len(out["lanes"]) == 1:
        raise ImplementError("the last lane is removed by releasing the reservation, not here")
    del out["lanes"][index]
    _dequeue(out, task)
    return out


def lanes_needing_rereview(integrated_paths, lane_paths: dict) -> list:
    """Kernel A8 / D4 mechanical staleness, decided by `dia_r4.stale`: the lanes
    whose own changed paths share a component directory with the integrated
    change, or where either side touches a configured fan-out path. It is a path comparison,
    never a clock. `lane_paths` maps each other lane's task to its changed
    paths; a side git could not list (None) fails closed (needs re-review).
    Returns the tasks, sorted."""
    return sorted(
        task
        for task, paths in lane_paths.items()
        if integrated_paths is None or paths is None or dia_r4.stale(integrated_paths, paths)
    )


def apply_delta_rereview(record: dict, tasks) -> dict:
    """After another lane's integration (kernel A8 / D4), each named lane's
    review is cleared and it leaves the integration queue, so it receives a
    delta re-review against the new Feature head before it integrates. Returns
    a NEW record."""
    out = _copy_record(record)
    for task in tasks:
        _clear_lane_review(out["lanes"][_lane_index(out, task)])
        _dequeue(out, task)
    return out


def current_result(result, *, result_head, current_head):
    """A result (an agent run, a review or a CI run) is accepted only for the
    head it was produced at (PRD L5): `result` when `result_head` is the
    40-hex `current_head`, else None. A result for a superseded or
    unidentifiable head is discarded, never acted on."""
    if isinstance(result_head, str) and _HEX40.match(result_head) and result_head == current_head:
        return result
    return None


def apply_enqueue(record: dict, task) -> dict:
    """Enqueue a lane whose review passed (B1, B5): queue order is enqueue
    order. Membership is an ordering fact, never an authorisation."""
    out = _copy_record(record)
    lane = out["lanes"][_lane_index(out, task)]
    if lane.get("state") != "active" or lane.get("reviewPassed") is not True:
        raise ImplementError(f"only an active lane with a passed review is enqueued ({task})")
    if task in out["integrationQueue"]:
        raise ImplementError(f"lane {task} is already queued")
    out["integrationQueue"].append(task)
    return out


def apply_dequeue(record: dict, task) -> dict:
    out = _copy_record(record)
    if task not in out["integrationQueue"]:
        raise ImplementError(f"lane {task} is not queued")
    _dequeue(out, task)
    return out


def assert_queue_head(record: dict, task) -> None:
    """Only the head of ``integrationQueue`` integrates (B5)."""
    queue = (record or {}).get("integrationQueue") or []
    if not queue or queue[0] != task:
        raise ImplementError(
            f"lane {task} is not the head of the integration queue {queue}; only the head "
            "integrates, one integration at a time"
        )


#: What `integration_step` may decide (closed).
INTEGRATION_ACTIONS = ("none", "integrate", "reanchor")


def integration_step(record: dict, *, busy_tasks, feature_head, feature_status) -> dict:
    """The coordinator's integration decision (B5, B6; event-loop step 5). Pure.

    Only the head of ``integrationQueue`` is considered, and only while it is
    idle (not in `busy_tasks`: no agent and no validation running for it) and
    the Feature is `In Progress` (HD: a Feature-scope hold stops every re-anchor
    and integration). A head anchored on the current `feature_head` integrates;
    a head whose base moved is re-anchored first — never integrated directly.
    Returns ``{"action", "task"}`` with the action in
    :data:`INTEGRATION_ACTIONS`. At one lane no other task integrates while the
    lane is live, so its base is always the Feature head and it never re-anchors
    (C4)."""
    queue = (record or {}).get("integrationQueue") or []
    none = {"action": "none", "task": None}
    if not queue or not coordinator_step_permitted("integrate", feature_status=feature_status):
        return none
    head = queue[0]
    if head in set(busy_tasks or ()):
        return none
    lane = record["lanes"][_lane_index(record, head)]
    if lane.get("baseRevision") != feature_head:
        return {"action": "reanchor", "task": head}
    return {"action": "integrate", "task": head}


def apply_lower_limit(record: dict, n) -> dict:
    """The operational kill switch (B10): ``1 <= n < maxParallelTasks``.

    There is no raising edge (D1). Lanes beyond the new limit are not
    preempted; no lane is added until the count falls below it."""
    out = _copy_record(record)
    current = out.get("maxParallelTasks")
    if not _is_limit(n) or not _is_limit(current) or not 1 <= n < current:
        raise ImplementError(
            f"lower_limit needs an integer 1 <= n < maxParallelTasks={current!r}, got {n!r}; the "
            "limit can only be lowered"
        )
    out["maxParallelTasks"] = n
    return out


# ---------------------------------------------------------------------------
# #710 HD (AR2) — the Feature-scope hold over the coordinator's steps (pure).
# ---------------------------------------------------------------------------


#: The coordinator's official steps, closed.
COORDINATOR_STEPS = (
    "start-lane",
    "reanchor",
    "appoint-reviewer",
    "enqueue",
    "integrate",
    "record-review",
    "park",
)

#: What still happens while a Feature-scope decision holds the Feature: a
#: running agent finishes its delegated run, the lane parks with its work
#: preserved, and a review already under way may be recorded — never enqueued
#: or integrated.
_STEPS_WHILE_HELD = ("record-review", "park")


def coordinator_step_permitted(step, *, feature_status) -> bool:
    """The Feature-scope hold (HD), as today's fail-closed `Blocked`
    semantics, unchanged by concurrency: every step while the Feature is `In
    Progress`; while it is anything else — `Blocked` above all — only
    finishing, parking and recording a review under way. No
    lane starts, no re-anchor, no review appointment, no enqueue and no
    integration, so the Feature-branch head cannot move. An unknown step is
    never permitted."""
    if step not in COORDINATOR_STEPS:
        return False
    if feature_status == "In Progress":
        return True
    return step in _STEPS_WHILE_HELD


# ---------------------------------------------------------------------------
# #710 B1 — crash re-entry per lane (pure).
# ---------------------------------------------------------------------------


#: The Feature-level facts `reconcile_lanes` consumes; every one is required.
RECONCILE_LANES_WORLD_KEYS = (
    "reservationRefExists",
    "activeReservationCount",
    "activeLaneCount",
    "tasksInProgress",
    "lanes",
)

#: The per-lane facts; every one is required.
RECONCILE_LANE_FACT_KEYS = ("worktreeExists", "taskBranchExists", "taskStatus", "workerLiveness")

_LANE_REENTRY = {
    LIVENESS_INACTIVE: "respawn",
    LIVENESS_ACTIVE: "running",
    LIVENESS_INDETERMINATE: "observe-again",
}


def _not_attributable(detail: str) -> None:
    _fail_closed("reservation-not-attributable", detail)


def reconcile_lanes(record: dict, observed_world: dict) -> dict:
    """The deterministic per-lane re-entry plan after a crash (B1, cases 7
    and 8). Pure: the same record and observed world always give the same plan,
    whichever session computes it.

    Required for the Feature: the ref exists and is the only one; the observed
    ``activeLaneCount`` equals ``len(lanes)``; and no task is `In Progress`
    without a lane. Required per lane: its worktree and task branch exist, and
    its task Status is `In Progress`. Any contradiction, and any unreported fact, raises
    `IsolationError("reservation-not-attributable")`: it never guesses, and no
    integration may happen until every lane has reconciled.

    Each lane's worker liveness is observed transiently, never read from the
    record: a clearly inactive agent is re-spawned under its RECORDED identity
    in its RECORDED worktree (case 7); a running one is left alone; an
    indeterminate one is observed again. Nothing is duplicated: no ref, no
    worktree, no implementation agent and no task is created."""
    world = observed_world if isinstance(observed_world, dict) else {}
    lanes = (record or {}).get("lanes")
    if not isinstance(lanes, list) or not lanes:
        _not_attributable("the record holds no lanes")
    unreported = [key for key in RECONCILE_LANES_WORLD_KEYS if key not in world]
    if unreported:
        _not_attributable(f"the observed world does not report {unreported}")
    if world["reservationRefExists"] is not True or world["activeReservationCount"] != 1:
        _not_attributable(
            f"reservationRefExists={world['reservationRefExists']!r}, "
            f"activeReservationCount={world['activeReservationCount']!r} (exactly one ref)"
        )
    if world["activeLaneCount"] != len(lanes):
        _not_attributable(
            f"activeLaneCount={world['activeLaneCount']!r} but the record holds {len(lanes)} lanes"
        )
    tasks = {lane.get("task") for lane in lanes}
    orphans = sorted(set(world["tasksInProgress"] or []) - tasks)
    if orphans:
        _not_attributable(f"task(s) {orphans} are In Progress without a lane")
    facts_by_task = {
        int(key): value for key, value in dict(world["lanes"]).items() if str(key).isdigit()
    }
    plan = []
    for lane in lanes:
        task = lane.get("task")
        facts = facts_by_task.get(task)
        if not isinstance(facts, dict) or any(k not in facts for k in RECONCILE_LANE_FACT_KEYS):
            _not_attributable(f"lane {task} facts {RECONCILE_LANE_FACT_KEYS} were not observed")
        for key in ("implementationAgentId", "worktree", "taskBranch"):
            if not isinstance(lane.get(key), str) or not lane[key].strip():
                _not_attributable(f"lane {task} {key}={lane.get(key)!r}")
        for key in ("worktreeExists", "taskBranchExists"):
            if facts[key] is not True:
                _not_attributable(f"lane {task} is recorded but {key}={facts[key]!r}")
        if facts["taskStatus"] != "In Progress":
            _not_attributable(
                f"lane {task} ({lane.get('state')}) has task Status {facts['taskStatus']!r}; "
                "expected 'In Progress'"
            )
        reviewer = lane.get("reviewerAgentId")
        recorded = isinstance(reviewer, str) and bool(reviewer.strip())
        plan.append(
            {
                "task": task,
                "state": lane.get("state"),
                "agent": _LANE_REENTRY[classify_worker_liveness(facts["workerLiveness"])],
                "implementationAgentId": lane["implementationAgentId"],
                "reviewerAgentId": reviewer if recorded else None,
                "worktree": lane["worktree"],
                "taskBranch": lane["taskBranch"],
                "createRefRequired": False,
                "newWorktreeRequired": False,
                "newImplementationAgentRequired": False,
                "freshReviewerRequired": not recorded,
            }
        )
    return {"action": "resume", "lanes": plan, "reconciled": sorted(tasks)}


def assert_lane_preflight(capabilities: dict, *, record: dict, task) -> None:
    """The R26 preflight with lane semantics (B1): every
    :func:`assert_isolation_preflight` condition — `active_reservation_count`
    still counts the Feature's ONE ref, whatever the number of lanes — and then
    the task must hold a lane in the durable record, within the
    effective authorised limit. Fails closed with the existing reasons."""
    assert_isolation_preflight(capabilities)
    lanes = (record or {}).get("lanes")
    if not isinstance(lanes, list):
        _fail_closed("no-active-reservation", "the reservation record holds no lanes")
    lane = next((entry for entry in lanes if entry.get("task") == task), None)
    if lane is None:
        _fail_closed("no-active-reservation", f"task {task!r} holds no lane")
    if len(lanes) > effective_authorized_limit(record):
        _fail_closed(
            "multiple-active-reservations",
            f"{len(lanes)} lanes exceed the effective authorised limit",
        )


# ---------------------------------------------------------------------------
# #710 A3 / D4 — what a task review means (pure).
#
# The envelope is parsed and validated by `dia_envelope.parse_task_review`.
# These functions decide what the coordinator does with it. Correction opens
# only on a trigger: a PASS with non-trigger findings is a pass, and each such
# finding becomes a residual (D3). An inconsistent envelope is not a
# correction: it is discarded, and a fresh reviewer is appointed with no budget
# spent. Nothing here reads a comment stream, a clock or Git.
# ---------------------------------------------------------------------------

#: The closed set of coordinator actions a review outcome may name.
TASK_REVIEW_ACTIONS = ("record-pass", "open-correction", "reappoint-reviewer")


def _review_outcome(verdict, *, problem_ids=(), residuals=(), requested_scope=None, **extra):
    action = {
        "PASS": "record-pass",
        "CHANGES_REQUIRED": "open-correction",
    }.get(verdict, "reappoint-reviewer")
    opens = verdict == "CHANGES_REQUIRED"
    out = {
        "verdict": verdict,
        "usable": verdict == "PASS",
        "opensCorrection": opens,
        "consumesBudget": opens,
        "problemIds": list(problem_ids),
        "problemId": problem_ids[0] if problem_ids else None,
        "residualFindings": [dict(f) for f in residuals],
        "requestedScope": requested_scope,
        "action": action,
    }
    out.update(extra)
    return out


def effective_review_outcome(review: dict, overrides=None, *, coordinator_findings=()) -> dict:
    """The verdict the coordinator acts on, after Product Owner overrides and
    coordinator findings (D4). Pure over its inputs.

    * `overrides` is ``{findingId: trigger-or-None}`` as returned by
      `dia_envelope.select_classification_overrides` (owner-only, newest-wins).
      An override for an id the review does not carry changes nothing.
    * `coordinator_findings` are validated `dia-coordinator-finding` payloads
      for this revision. Each ADDS the problem ``coordinator:<id>``; none can
      remove a reviewer's trigger.

    The effective verdict is CHANGES_REQUIRED iff any problem remains, and PASS
    otherwise. Problem ids are ``<trigger>:<finding id>`` in envelope order,
    then ``coordinator:<id>`` in comment order, kept for reporting.
    ``problemId`` is what the correction budget is keyed by: #710 r7 (M4) makes
    it the TRIGGER CLASS of the highest-ranked trigger (ranked by
    `dia_envelope.CORRECTION_TRIGGERS`) — a coordinator finding contributes its
    own trigger — so renumbered findings never reset it. Non-trigger findings are
    returned as ``residualFindings``: a trigger finding downgraded by the
    Product Owner had no owner, so Verify owns its residual. A
    SCOPE_ESCALATION carries no findings; it is not usable, opens no
    correction and spends no budget, unless a coordinator finding adds a
    trigger at this revision."""
    overrides = overrides or {}
    problems: list = []
    classes: list = []
    residuals: list = []
    for finding in review["findings"]:
        trigger = overrides.get(finding["id"], finding["trigger"])
        if trigger is not None:
            problems.append(f"{trigger}:{finding['id']}")
            classes.append(trigger)
            continue
        owner = finding["owner"] if finding["owner"] is not None else "verify"
        residuals.append({**finding, "trigger": None, "owner": owner})
    problems += [f"coordinator:{c['id']}" for c in coordinator_findings]
    classes += [c["trigger"] for c in coordinator_findings]
    if review["verdict"] == "SCOPE_ESCALATION" and not problems:
        return _review_outcome("SCOPE_ESCALATION", requested_scope=review["requestedScope"])
    verdict = "CHANGES_REQUIRED" if problems else "PASS"
    outcome = _review_outcome(verdict, problem_ids=problems, residuals=residuals)
    if classes:
        outcome["problemId"] = min(classes, key=_de.trigger_rank)
    return outcome


def classify_task_review(
    body: str, *, lane: dict | None = None, overrides=None, coordinator_findings=()
) -> dict:
    """Parse a returned review and decide what it means, in one pure step.

    A body with no `dia-task-review` block, or one that fails strict
    validation (for example PASS with a trigger), is **unusable**: the outcome
    names ``reappoint-reviewer`` with the reason, opens no correction and
    consumes no budget — D4's "escalate the review as inconsistent". Every
    other body yields :func:`effective_review_outcome` plus the parsed
    ``review`` and its ``warnings`` (`dia_envelope.task_review_warnings`): a
    non-essential formatting limit, such as an over-long finding summary, is
    reported there and never voids the review (#798, PRD S5)."""
    try:
        review = _de.parse_task_review(body, lane=lane)
    except _de.EnvelopeError as exc:
        return _review_outcome(
            None, review=None, reason=f"inconsistent or malformed: {exc}", warnings=[]
        )
    if review is None:
        return _review_outcome(
            None, review=None, reason="no dia-task-review block was returned", warnings=[]
        )
    outcome = effective_review_outcome(review, overrides, coordinator_findings=coordinator_findings)
    outcome["review"] = review
    outcome["reason"] = None
    outcome["warnings"] = _de.task_review_warnings(review)
    return outcome


_HEX40 = _re.compile(r"^[0-9a-f]{40}$")


# ---------------------------------------------------------------------------
# #710 r7 (OBL) — an open External obligation blocks implementation (pure).
# ---------------------------------------------------------------------------


def open_implementation_obligations(spec_text: str) -> list:
    """#710 r7 (OBL): every External obligation of the approved spec that
    blocks ``implementation`` and is not met — the rows of the `## Estimate`
    table (`dia_definition.external_obligation_rows`, the shared parser) whose
    ``Blocks`` is ``implementation`` and whose ``Evidence / status`` does not
    begin with ``met:``. Pure. `merge`, `deployment`, `distribution` and `none`
    rows never stop implementation, and a spec with no table (pre-r7, C3)
    yields none. `implement` Preconditions step 2a stops on a non-empty
    result, before any Status write or acquire."""
    import dia_definition  # lazy: the Estimate table's owner

    found = []
    for row in dia_definition.external_obligation_rows(spec_text):
        blocks = row["Blocks"].strip().strip("`*").strip()
        status = row["Evidence / status"].strip().strip("`*").strip()
        if blocks == "implementation" and not status.startswith("met:"):
            found.append(dict(row))
    return found


# ---------------------------------------------------------------------------
# #710 A4 — the canonical review brief and reviewer duplication (pure).
#
# `skills/_shared/task-review-brief.md` is the ONLY reviewer brief. The
# coordinator fills its slots here and appends nothing: a delegation brief
# transmits authority and facts, never extra obligations (proportionality.md).
# ---------------------------------------------------------------------------

REVIEW_BRIEF_PATH = "skills/_shared/task-review-brief.md"

#: Every slot of the canonical brief (kernel A7.2, r5): the task body, the approved
#: authority and its scope SHA, the Feature head, the diff, the evidence (the
#: implementer's recorded test runs and any knowledge the coordinator has already
#: verified), the inherited failures, then the identity and scope the returned
#: `dia-task-review` must echo. Each is required; a slot with nothing to report is
#: filled with an explicit "none". (#798: the retired validation-pass, bridge, guard
#: and residual slots are gone.)
REVIEW_BRIEF_SLOTS = (
    "taskBody",
    "spec",
    "scopeRevision",
    "featureHead",
    "diff",
    "evidence",
    "inheritedFailures",
    "feature",
    "task",
    "taskKey",
    "siblingTasks",
    "reviewedRevision",
    "scope",
    "priorReviewComment",
    "deltaFrom",
    "reviewerAgentId",
)

_BRIEF_SLOT = _re.compile(r"\{\{(\w+)\}\}")


def _fill_brief(template: str, inputs: dict, slots: tuple, role: str) -> str:
    """Fill a canonical delegation brief whose slots are exactly `slots`,
    refusing a missing, unknown or empty input. One pass: a value that itself
    contains ``{{…}}`` is inserted verbatim, never re-filled."""
    found = set(_BRIEF_SLOT.findall(template or ""))
    if found != set(slots):
        raise ImplementError(
            f"the brief template's slots {sorted(found)} are not exactly the canonical "
            f"{sorted(slots)}"
        )
    supplied = set(inputs or {})
    missing = sorted(set(slots) - supplied)
    unknown = sorted(supplied - set(slots))
    if missing or unknown:
        raise ImplementError(
            f"the {role} brief needs exactly its slots — missing {missing or 'none'}, "
            f"unknown {unknown or 'none'}; a coordinator never appends an obligation"
        )
    empty = sorted(
        slot for slot in slots if not isinstance(inputs[slot], str) or not inputs[slot].strip()
    )
    if empty:
        raise ImplementError(
            f"{role} brief input(s) {empty} are empty; state 'none' explicitly where there is "
            "nothing to report"
        )
    return _BRIEF_SLOT.sub(lambda match: inputs[match.group(1)], template)


def fill_task_review_brief(template: str, inputs: dict) -> str:
    """Fill the canonical reviewer brief, refusing anything incomplete (TA-14a).

    Refuses (`ImplementError`) a template whose slots are not exactly
    :data:`REVIEW_BRIEF_SLOTS`, an input set that misses a slot or names one
    the brief does not have, and an input that is not a non-empty string. The
    substitution is one pass, so a value that itself contains ``{{…}}`` (a
    diff of this very template, say) is inserted verbatim, never re-filled."""
    return _fill_brief(template, inputs, REVIEW_BRIEF_SLOTS, "reviewer")


#: The canonical implementation-agent brief (#710 A8, A9, A10): the ONLY one.
IMPLEMENTATION_BRIEF_PATH = "skills/_shared/task-implementation-brief.md"

#: Every slot of the implementation brief: the task identity, where the agent
#: works, and which delegated step this is (`red`, `implementation` or
#: `correction`). The frozen task body, PRD and spec travel in the bounded bundle
#: (`build_implementation_context`); knowledge the coordinator has already verified
#: travels in its `dependencyFacts` and `repositoryPaths` or in the agent prompt
#: (#798, PRD S2). The prepared-context digest is gone with its module.
IMPLEMENTATION_BRIEF_SLOTS = (
    "feature",
    "task",
    "taskKey",
    "worktree",
    "taskBranch",
    "phase",
)


def fill_task_implementation_brief(template: str, inputs: dict) -> str:
    """Fill the canonical implementation brief with exactly
    :data:`IMPLEMENTATION_BRIEF_SLOTS`, refusing anything incomplete; the
    coordinator appends no obligation of its own (A10 Tier 1)."""
    return _fill_brief(template, inputs, IMPLEMENTATION_BRIEF_SLOTS, "implementation")


# ---------------------------------------------------------------------------
# Release-derived: the delegation-bundle authority mapping (FR-13, tech spec
# S2).
#
# The implement-time DECISION-ORDERING gate that used to open this section is
# deleted (#443, NR-8). It existed because planning had three separate reviews:
# a pre-conversion `task-plan` approval could survive a conversion untouched,
# since `compute_task_plan_fingerprint` hashes task bodies and edges only and a
# conversion need change neither. One planning package identity closes that by
# construction — `compute_planning_package_id` binds the PRD slot and the
# design slot as well, and a conversion necessarily moves both (the
# Feature-local PRD becomes the literal `"none"` under precondition 5, and the
# derived profile occupies the design slot). A pre-conversion approval
# therefore covers a different package id and can never authorize
# post-conversion implementation, with no comment timestamps compared and no
# workflow history proven. `CONVERSION_PRECONDITIONS` condition 10 stays what
# it always was: a `task-plan` skill-instruction obligation that no machine
# check can observe.
# ---------------------------------------------------------------------------


class AuthorityMappingError(ImplementError):
    """The Release-derived delegation-bundle authority mapping refused. Raised
    INSTEAD of populating a mandatory bundle slot with a value whose meaning is
    undefined: the bundle contract is closed, so a missing authority is a
    refusal, never a `None`."""

    def __init__(self, reason: str, message: str | None = None):
        self.reason = reason
        super().__init__(message or reason)


#: The four authority INPUTS `build_implementation_context` takes. The BUILDER
#: and `IMPLEMENTATION_CONTEXT_KEYS` are byte-unchanged (tech spec S2): only the
#: coordinator's CHOICE of inputs is mode-aware, so nothing about the closed
#: bundle contract moves.
IMPLEMENTATION_AUTHORITY_INPUT_KEYS = (
    "prd_revision",
    "prd_body",
    "tech_spec_revision",
    "tech_spec_body",
)

#: The derived profile carries no `dia-derived` block, so no Release authority
#: is bound and there is nothing to read.
AUTHORITY_BINDING_ABSENT = "derived-profile-carries-no-binding"

#: A required authority input is absent or empty. Refused rather than bundled.
AUTHORITY_INPUTS_UNAVAILABLE = "authority-inputs-unavailable"

#: A historical Fast-Fix Feature (the marker is still read, never written; #798)
#: has no delegation bundle at all, so it has no authority mapping either.
AUTHORITY_MAPPING_NOT_APPLICABLE = "authority-mapping-not-applicable"


def release_derived_authority_inputs(*, profile_revision, profile_body, authority_reader):
    """The four authority inputs for a Release-derived Feature's delegation
    bundle (tech spec S2): `prd_revision` is the bound Release authority epoch,
    `prd_body` is the configured product requirements document read AT that exact epoch, and
    `tech_spec_*` are the current approved derived profile.

    This preserves the bundle's existing meaning rather than reinterpreting it:
    `prd*` has always carried the governing product authority and `techSpec*`
    the Feature's implementation authority. For a Release-derived Feature the
    governing product authority simply lives upstream at the frozen epoch
    instead of in a Feature-local copy, which is the whole point of the mode.
    No bundle key is added, removed, repurposed or left undefined.

    The epoch is NOT an argument: it is read out of the profile's own
    `dia-derived` block through the existing `dia_definition.extract_dia_derived`
    parser, so it cannot disagree with the profile, a malformed binding is never
    treated as absent, and there is no second parser here.

    `authority_reader(binding, path) -> str`. Wire it to
    `dia_definition.read_authority_at_epoch(repo_root, binding, path)`, which
    revalidates the binding and reads only at the epoch the binding bound —
    there is no argument by which a caller could ask for the repository tip
    instead (FR-17). This module performs no I/O itself, so the reader is
    injected rather than called for.
    """
    import dia_definition

    if not isinstance(profile_revision, str) or not profile_revision.strip():
        raise AuthorityMappingError(
            AUTHORITY_INPUTS_UNAVAILABLE,
            f"the approved derived-profile revision is required, got {profile_revision!r}",
        )
    if not isinstance(profile_body, str) or not profile_body.strip():
        raise AuthorityMappingError(
            AUTHORITY_INPUTS_UNAVAILABLE,
            "the approved derived-profile body is required, and an empty profile is never "
            f"bundled, got {profile_body!r}",
        )
    if not callable(authority_reader):
        raise AuthorityMappingError(
            AUTHORITY_INPUTS_UNAVAILABLE,
            "an authority_reader bound to the epoch is required: the master product "
            "authority is never read at the repository tip, and never read by this module "
            f"itself, got {authority_reader!r}",
        )

    binding = dia_definition.extract_dia_derived(profile_body)
    if binding is None:
        raise AuthorityMappingError(
            AUTHORITY_BINDING_ABSENT,
            "the approved derived profile carries no dia-derived block, so no Release "
            "authority epoch is bound and the delegation bundle has no product authority "
            "to carry; this is refused rather than bundled without one",
        )

    body = authority_reader(binding, dia_definition.MVP_PRD_PATH)
    if not isinstance(body, str) or not body.strip():
        raise AuthorityMappingError(
            AUTHORITY_INPUTS_UNAVAILABLE,
            f"the authority reader returned {type(body).__name__} for "
            f"{dia_definition.MVP_PRD_PATH!r} at the bound epoch; an empty or non-text "
            "product authority is refused, never placed in a mandatory bundle slot",
        )

    return {
        "prd_revision": binding["authorityEpoch"],
        "prd_body": body,
        "tech_spec_revision": profile_revision,
        "tech_spec_body": profile_body,
    }


def implementation_authority_inputs(
    *,
    dia_mode,
    prd_revision=None,
    prd_body=None,
    tech_spec_revision=None,
    tech_spec_body=None,
    authority_reader=None,
):
    """The four authority inputs to splat into `build_implementation_context`,
    chosen by Feature mode. The builder, its closed keyword-only signature and
    `IMPLEMENTATION_CONTEXT_KEYS` are all byte-unchanged.

    * Standard/High-Risk (no marker): exactly today's inputs, returned
      unchanged, and no Release authority is read at all.
    * Release-derived: delegated to `release_derived_authority_inputs`.
    * a historical Fast-Fix marker: refused. The retired Fast-Fix lane built no
      delegation bundle, so a request for one is a caller error rather than a
      mode to accommodate — and a Release-derived Feature is never routed down
      it (FR-13).
    """
    if is_release_derived_mode(dia_mode):
        return release_derived_authority_inputs(
            profile_revision=tech_spec_revision,
            profile_body=tech_spec_body,
            authority_reader=authority_reader,
        )
    if (dia_mode or {}).get("mode") == "fast-fix":
        raise AuthorityMappingError(
            AUTHORITY_MAPPING_NOT_APPLICABLE,
            "a fast-fix Feature is the single implementation work item and has no "
            "delegation bundle, so it has no authority mapping; a release-derived Feature "
            "is a governed Feature and is never routed here",
        )
    supplied = (
        ("prd_revision", prd_revision),
        ("prd_body", prd_body),
        ("tech_spec_revision", tech_spec_revision),
        ("tech_spec_body", tech_spec_body),
    )
    absent = [name for name, value in supplied if value is None]
    if absent:
        raise AuthorityMappingError(
            AUTHORITY_INPUTS_UNAVAILABLE,
            f"a standard/high-risk Feature supplies all four authority inputs from its own "
            f"approved PRD and tech spec; {absent} were not supplied",
        )
    return dict(supplied)
