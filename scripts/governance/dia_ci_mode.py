"""dia_ci_mode.py — the CI mode decision for `ci-cd.yml` (#710 A11, AR10, AR14).

The `CI mode` job of `.github/workflows/ci-cd.yml` runs this module. It decides,
deterministically, whether the run is `heavy` (the authoritative corpus and the
unique CI Gate checks run), `economy` (cheap jobs only) or `noop` (a proof
already exists, or a label that means nothing to CI was added). It writes the
mode to `$GITHUB_OUTPUT`, and exactly one of the three marker steps
`CI mode: heavy` / `CI mode: economy` / `CI mode: noop` then executes. Release
reads that marker from the jobs API (`dia_gh.ci_conclusion`, A11a), so a run's
mode is observed, never inferred.

`decide` is pure. Its rules, in order (Tech Spec A11):

1. `push` or `workflow_dispatch` -> heavy (covers `main` and the integration
   branch, AQ4);
2. a `labeled` event -> noop unless the added label is `dia-ci-full`;
3. `heavy_success_at_head` -> noop: a DIFFERENT CI/CD run already holds heavy
   proof at this exact head, so no second broad execution starts (AR7);
4. the PR is not draft, or it carries `dia-ci-full` -> heavy;
5. the delta touches the CI-sensitive set -> heavy;
6. the delta cannot be computed -> heavy;
7. otherwise -> economy.

Every input it cannot trust fails toward proof: an unknown event or action, a
non-boolean draft flag, malformed labels or an empty delta is heavy, and only
the literal `True` buys rule 3.

The CI-sensitive set (AR10) is closed and self-protecting: it contains this
module, which holds the exemption list, so no edit can move the escalation rule
into economy without that edit itself running heavy (Y-SP).

Standard library only. The one outbound read is `gh api --method GET` against
the Actions API with the run's own token (A11 rule 3); any failure there reads
as "no prior proof", which is heavy. No clock enters any decision.
"""

from __future__ import annotations

import datetime as _dt
import fnmatch
import json
import os
import re
import subprocess
import sys

import dia_config

MODES = ("heavy", "economy", "noop")
_REQUIRED_CI = dia_config.section("required_ci", {})
CI_MODE_JOB = _REQUIRED_CI.get("ci_mode_job", "")
FULL_CI_LABEL = _REQUIRED_CI.get("full_ci_label", "")


def marker_step(mode: str) -> str:
    """The name of the marker step that executes when the run is `mode`."""
    if mode not in MODES:
        raise ValueError(f"unknown CI mode {mode!r}")
    return f"{CI_MODE_JOB}: {mode}"


MARKER_STEPS = tuple(marker_step(mode) for mode in MODES)
HEAVY_MARKER_STEP = marker_step("heavy")

#: Events that are always heavy (rule 1).
HEAVY_EVENTS = ("push", "workflow_dispatch")
#: The `pull_request` activity types `ci-cd.yml` subscribes to (A11).
PR_ACTIONS = ("opened", "synchronize", "reopened", "ready_for_review", "labeled")

#: The closed exemption list (A11, AR10): non-authoritative telemetry code that
#: nothing reads to decide (the #710 benchmark is deleted, #798). Every other top-level
#: `scripts/governance` module is CI-sensitive, new ones included.
CI_EXEMPT_PATHS = tuple(_REQUIRED_CI.get("ci_exempt_paths", ()))

_SENSITIVE_PREFIXES = tuple(_REQUIRED_CI.get("sensitive_prefixes", ()))
_SENSITIVE_PATHS = tuple(_REQUIRED_CI.get("sensitive_paths", ()))
#: Basenames that are sensitive in any directory.
_SENSITIVE_NAMES = tuple(_REQUIRED_CI.get("sensitive_names", ()))
_GOVERNANCE_DIR = "scripts/governance/"
_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_MAX_RUN_PAGES = 10


def _normalise(path) -> str | None:
    if not isinstance(path, str):
        return None
    p = path.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    if not p or p.startswith("/") or ".." in p.split("/"):
        return None
    return p


def is_ci_sensitive(path) -> bool:
    """True iff `path` is in the closed CI-sensitive set (AR10). A path that
    cannot be recognised as a repository-relative path is sensitive."""
    p = _normalise(path)
    if p is None:
        return True
    if p in CI_EXEMPT_PATHS:
        return False
    name = p.rsplit("/", 1)[-1]
    if p.startswith(_SENSITIVE_PREFIXES) or p in _SENSITIVE_PATHS:
        return True
    if name in _SENSITIVE_NAMES or name.startswith("Dockerfile"):
        return True
    if fnmatch.fnmatchcase(name, "requirements*.txt"):
        return True
    if p == f"frontend/{name}" and fnmatch.fnmatchcase(name, "tsconfig*.json"):
        return True
    if p.startswith(_GOVERNANCE_DIR):
        rest = p[len(_GOVERNANCE_DIR) :]
        if "/" not in rest and rest.endswith((".py", ".json")):
            return True
    return False


def decide(event, action, draft, labels, label_added, delta_paths, heavy_success_at_head) -> str:
    """`heavy`, `economy` or `noop` by the seven ordered rules (module docstring)."""
    if event in HEAVY_EVENTS:
        return "heavy"
    if event != "pull_request" or action not in PR_ACTIONS:
        return "heavy"
    if action == "labeled" and label_added != FULL_CI_LABEL:
        return "noop"
    if heavy_success_at_head is True:
        return "noop"
    if not isinstance(draft, bool):
        return "heavy"
    if not isinstance(labels, (list, tuple)) or not all(isinstance(x, str) for x in labels):
        return "heavy"
    if draft is False or FULL_CI_LABEL in labels:
        return "heavy"
    if delta_paths is None or isinstance(delta_paths, (str, bytes)):
        return "heavy"
    try:
        delta = list(delta_paths)
    except TypeError:
        return "heavy"
    if not delta:
        return "heavy"
    if any(is_ci_sensitive(path) for path in delta):
        return "heavy"
    return "economy"


# ---------------------------------------------------------------------------
# Rule 3 — prior heavy proof at this head, excluding the current run (AR14)
# ---------------------------------------------------------------------------


def run_created_at(run):
    """A run's GitHub-supplied `created_at` as an aware datetime, or None when
    it is missing, unparseable or has no timezone. API data, never a clock."""
    value = run.get("created_at")
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def heavy_marker(jobs) -> bool | None:
    """Which marker one attempt's `CI mode` job concluded on: True for the heavy
    marker, False for another marker or a skipped job (#798 T2: a draft PR without
    `dia-ci-full` skips it, and that run is never proof), None if the job did not
    succeed (failed, cancelled, still running or absent). The one reader of the
    marker steps, shared by rule 3 and `dia_gh.ci_conclusion` (A11a)."""
    mode_jobs = [j for j in jobs if j.get("name") == CI_MODE_JOB]
    if len(mode_jobs) == 1 and mode_jobs[0].get("conclusion") == "skipped":
        return False
    if len(mode_jobs) != 1 or mode_jobs[0].get("conclusion") != "success":
        return None
    return any(
        s.get("name") == HEAVY_MARKER_STEP and s.get("conclusion") == "success"
        for s in mode_jobs[0].get("steps") or []
    )


def order_distinct_runs(runs):
    """Distinct runs ordered by their immutable `(created_at, id)`, ascending, so
    the last is the newest (A11a step 4, AR14). None when the order is
    ambiguous: a missing or unparseable `created_at`, an `id` that is not a
    positive integer, a duplicate `id`, or `created_at` order disagreeing with
    `id` order. GitHub assigns run ids monotonically, so disagreement is a data
    anomaly and is never guessed through."""
    keyed = []
    for run in runs:
        created, run_id = run_created_at(run), run.get("id")
        if created is None or not isinstance(run_id, int) or isinstance(run_id, bool):
            return None
        if run_id < 1:
            return None
        keyed.append((created, run_id, run))
    keyed.sort(key=lambda k: (k[0], k[1]))
    ids = [k[1] for k in keyed]
    if ids != sorted(ids) or len(set(ids)) != len(ids):
        return None
    return [k[2] for k in keyed]


def heavy_success_at_head(
    runs, read_jobs, *, head_sha, current_run_id, workflow_path, workflow_name
) -> bool:
    """True iff a DIFFERENT run of this workflow already holds heavy proof at
    `head_sha` (rule 3).

    Candidates are this workflow's `pull_request` runs at the head, by path and
    name, excluding `current_run_id`, so a re-run attempt of a heavy run
    re-evaluates as heavy. As in A11a, a candidate is proof-bearing unless it is
    completed with its `CI mode` job succeeding on the economy or noop marker,
    and the newest proof-bearing run by `(created_at, id)` decides: it must be
    completed, heavy, concluded `success`, and on its FIRST attempt.

    This module is standard-library only and so does not hold the required-job
    table (`dia_gh.REQUIRED_CI_JOBS`); it relies on the workflow-level
    conclusion instead. That is equivalent to "every required job at success"
    only for a full attempt: there the heavy jobs run exactly when the heavy
    marker does, and a skipped `deploy` cannot fail a run. A re-run attempt may
    be partial ("re-run failed jobs" lists only the re-run jobs, so A11a reads a
    missing required job as failure), so any newest run with `run_attempt > 1`
    is conservatively NOT prior proof. Anything unreadable, missing or
    ambiguous is False (heavy).
    """
    try:
        current = str(current_run_id)
        candidates = [
            r
            for r in runs
            if r.get("path") == workflow_path
            and r.get("name") == workflow_name
            and r.get("event") == "pull_request"
            and r.get("head_sha") == head_sha
            and str(r.get("id")) != current
        ]
        proof, heavy_by_id = [], {}
        for run in candidates:
            heavy = None
            if run.get("status") == "completed":
                heavy = heavy_marker(read_jobs(run["id"], run["run_attempt"]))
                if heavy is False:
                    continue
            proof.append(run)
            heavy_by_id[run.get("id")] = heavy
        ordered = order_distinct_runs(proof) if proof else None
        if not ordered:
            return False
        newest = ordered[-1]
        return (
            heavy_by_id[newest["id"]] is True
            and newest.get("run_attempt") == 1
            and newest.get("status") == "completed"
            and newest.get("conclusion") == "success"
        )
    except Exception:  # noqa: BLE001 - a failed lookup must read as "no proof"
        return False


# ---------------------------------------------------------------------------
# CLI — the `CI mode` job
# ---------------------------------------------------------------------------


def _gh_get(endpoint: str):
    result = subprocess.run(
        ["gh", "api", "--method", "GET", endpoint],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        check=False,
    )
    if result.returncode != 0 or not (result.stdout or "").strip():
        raise RuntimeError(f"gh api {endpoint} failed")
    return json.loads(result.stdout)


def _lookup_heavy_success(env, head_sha: str) -> bool:
    try:
        repo = env["GITHUB_REPOSITORY"]
        workflow_ref = env["GITHUB_WORKFLOW_REF"]
        prefix = f"{repo}/"
        if not workflow_ref.startswith(prefix) or "@" not in workflow_ref:
            return False
        workflow_path = workflow_ref[len(prefix) :].split("@", 1)[0]
        runs = []
        for page in range(1, _MAX_RUN_PAGES + 1):
            query = f"head_sha={head_sha}&event=pull_request&per_page=100&page={page}"
            batch = _gh_get(f"repos/{repo}/actions/runs?{query}").get("workflow_runs") or []
            runs.extend(batch)
            if len(batch) < 100:
                break
        else:
            return False

        def read_jobs(run_id, attempt):
            endpoint = f"repos/{repo}/actions/runs/{int(run_id)}/attempts/{int(attempt)}/jobs"
            return _gh_get(f"{endpoint}?per_page=100").get("jobs") or []

        return heavy_success_at_head(
            runs,
            read_jobs,
            head_sha=head_sha,
            current_run_id=env["GITHUB_RUN_ID"],
            workflow_path=workflow_path,
            workflow_name=env["GITHUB_WORKFLOW"],
        )
    except Exception:  # noqa: BLE001 - fail toward proof (A11 rule 3)
        return False


def _git_delta(spec: list[str]) -> list[str] | None:
    try:
        result = subprocess.run(
            ["git", "diff", "--name-only", "--no-renames", *spec],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
    except Exception:  # noqa: BLE001 - an uncomputable delta is heavy (rule 6)
        return None
    if result.returncode != 0:
        return None
    return [line for line in (result.stdout or "").splitlines() if line.strip()]


def _delta(action, payload) -> list[str] | None:
    """`before..after` for `synchronize`, `base...head` otherwise (A11 rule 5)."""
    pr = payload.get("pull_request") or {}
    if action == "synchronize":
        before, after = payload.get("before"), payload.get("after")
        shas, spec = (before, after), [str(before), str(after)]
    else:
        base = (pr.get("base") or {}).get("sha")
        head = (pr.get("head") or {}).get("sha")
        shas, spec = (base, head), [f"{base}...{head}"]
    if not all(isinstance(s, str) and _SHA40.match(s) for s in shas):
        return None
    if "0" * 40 in shas:  # a new branch or a deleted ref has no delta
        return None
    return _git_delta(spec)


def _load_event(path) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        return payload if isinstance(payload, dict) else {}
    except Exception:  # noqa: BLE001 - an unreadable payload decides heavy below
        return {}


def main(argv=None, environ=None) -> int:
    env = os.environ if environ is None else environ
    output = env.get("GITHUB_OUTPUT")
    if not output:
        print("dia_ci_mode: GITHUB_OUTPUT is not set; refusing to decide", file=sys.stderr)
        return 2
    event = env.get("GITHUB_EVENT_NAME", "")
    payload = _load_event(env.get("GITHUB_EVENT_PATH"))
    action = payload.get("action")
    pr = payload.get("pull_request") or {}
    draft = pr.get("draft")
    raw_labels = pr.get("labels")
    labels = (
        [lb.get("name") for lb in raw_labels if isinstance(lb, dict)]
        if isinstance(raw_labels, list)
        else None
    )
    label_added = (payload.get("label") or {}).get("name")

    delta = None
    prior = False
    if event == "pull_request":
        delta = _delta(action, payload)
        noise = action == "labeled" and label_added != FULL_CI_LABEL
        head_sha = (pr.get("head") or {}).get("sha")
        if not noise and isinstance(head_sha, str) and _SHA40.match(head_sha):
            prior = _lookup_heavy_success(env, head_sha)

    mode = decide(event, action, draft, labels, label_added, delta, prior)
    sensitive = sorted(p for p in delta or [] if is_ci_sensitive(p))
    print(
        f"dia_ci_mode: event={event} action={action} draft={draft} "
        f"full_label={FULL_CI_LABEL in (labels or [])} delta="
        f"{'uncomputable' if delta is None else len(delta)} "
        f"prior_heavy_success={prior} -> {mode}"
    )
    for path in sensitive[:20]:
        print(f"dia_ci_mode: CI-sensitive: {path}")
    with open(output, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(f"mode={mode}\n")
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised by the workflow
    raise SystemExit(main(sys.argv[1:]))
