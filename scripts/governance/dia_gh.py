"""dia_gh.py — the single, lean GitHub helper for the DIA lean workflow (W1 / #289).

Trimmed from `github_workflow_client.py`, preserving ONLY the approved hardened
behaviour and adding the minimal operations the frozen technical specification
(`Docs/governance/dia-workflow-lean-technical-spec.md` §4) requires:

Preserved hardened behaviour
  * UTF-8-strict `gh` subprocess handling (`errors="strict"`).
  * Scalar-only GraphQL variables (dict/list rejected — they transport as a
    JSON *string* through `gh api graphql -f` and the server rejects them).
  * Repository- and configured-Project-scoped reads/writes.
  * Fail-closed on malformed / empty responses.
  * No-`main` safeguards on PR creation and merge.

Deliberately NOT carried over: the old 13-state lifecycle, evidence markers,
reconciliation, approval-field machinery, and any state derivation. This module
is thin wrappers only — no lifecycle logic and no orchestration engine.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import dia_config
import dia_envelope
from dia_ci_mode import CI_MODE_JOB, heavy_marker, order_distinct_runs

ROOT = Path(__file__).resolve().parents[2]

# The job-level release requirement (#710 A11a, AR8). A closed constant keyed by
# the required workflow's `(name, path)`, mapping to `(required_jobs,
# heavy_jobs)`. `ci_conclusion` may report 'success' only when, for EVERY entry,
# the authoritative run at the PR's current head holds every required job at
# `success` in its latest attempt.
#
# Identity is `(workflow path, name)`, never the name alone. A workflow file's
# `name:` is author-controlled and not unique — this repo's Dependabot runs
# already carry arbitrary names — so matching on name alone let a run defined in
# any other file claim to be "DIA Invariants" and produce a false green (#318 C5
# / C5-N1). A job is only ever read from its own run's jobs listing, so the same
# job name in another workflow file can never satisfy a requirement.
_REQUIRED_CI = dia_config.section("required_ci", {})
K4_JOB = _REQUIRED_CI.get("k4_job", "")  # #777 K4: the reported check name (inv#74)
REQUIRED_CI_JOBS: dict[tuple[str, str], tuple[tuple[str, ...], tuple[str, ...]]] = {
    (w["name"], w["path"]): (tuple(w["required_jobs"]), tuple(w["heavy_jobs"]))
    for w in _REQUIRED_CI.get("workflows", ())
}
_PUSH_RUN = _REQUIRED_CI.get("push_run") or {}
A4_RUN = (  # the A4 push-CI run (K4, A5)
    _PUSH_RUN.get("name", ""),
    _PUSH_RUN.get("path", ""),
    _PUSH_RUN.get("event", "push"),
)
# Derived views of the one table above (C9): the required workflows by name.
REQUIRED_CI_WORKFLOW_PATHS: dict[str, str] = dict(REQUIRED_CI_JOBS.keys())
REQUIRED_CI_WORKFLOWS: tuple[str, ...] = tuple(REQUIRED_CI_WORKFLOW_PATHS)

# A job whose status is one of these has not concluded.
_UNFINISHED_JOB_STATUSES = frozenset({"queued", "in_progress", "waiting", "pending", "requested"})
# The runs listing is read across every page up to this bound; a listing still
# full at the bound cannot be proven complete and fails closed.
_MAX_RUN_PAGES = 20
_MAX_JOB_PAGES = 10


class DiaGhError(RuntimeError):
    """Any failure in a dia_gh operation. Callers fail closed on this."""


class RefExistsError(DiaGhError):
    """A `create_ref` lost the create-if-absent race: the ref already exists
    (GitHub answers HTTP 422 "Reference already exists").

    This is not an incidental error type — it is the OBSERVABLE FORM of the
    only mutual-exclusion guarantee in the reservation design (Feature #318,
    PRD R35/R36). `dia_lock.acquire` distinguishes it from every other
    transport failure, so a network error can never be mistaken for "someone
    else holds the lock", nor vice-versa."""


class RefCasError(DiaGhError):
    """A `cas_update_ref` lost the compare-and-swap: the ref did not point at
    the expected old OID when `receive-pack` checked it, server-side and
    atomically, so the push was rejected with `(stale info)`.

    Distinct from `RefExistsError` on purpose, and neither is a subclass of the
    other. Losing a CREATE means someone else holds the reservation; losing a
    CAS means the reservation moved under a holder that thought it still owned
    the OID it read. The operator response differs, and `dia_lock` must never
    conflate them — nor mistake either for an ordinary transport failure
    (Feature #318, PRD R35/R36)."""


def utc_now_iso() -> str:
    """An ISO-8601 UTC stamp for audit fields (`acquiredAt`, `clearedAt`).

    The clock lives HERE, in the transport layer, next to the subprocess calls
    — never in `dia_implement` or `dia_lock`. Those modules must be provably
    free of any clock reference, because the reservation is non-expiring (PRD
    R40, R42-R44): no decision anywhere may depend on elapsed time. A stamp
    written into an audit field is inert data; a stamp a decision reads is an
    expiry mechanism. Keeping the only clock on this side of the boundary is
    what makes that distinction mechanically checkable."""
    import datetime as _dt

    return _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# `ci_conclusion` run and attempt selection (#710 A11a, AR8, AR14) — pure over
# frozen run/job JSON. `select_ci_verdict` never touches the transport: the
# caller supplies the runs listed at the head and a `read_jobs(run_id,
# run_attempt)` reader for a run's latest attempt. The marker reader and the
# `(created_at, id)` ordering are `dia_ci_mode`'s, shared with rule 3 (C9); the
# GitHub timestamps compared are API data, and no clock is consulted.
# ---------------------------------------------------------------------------


def _positive_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _job_outcomes(jobs: list[dict]) -> dict[str, str]:
    """`{job name: conclusion}` of one attempt, for the diagnostics. An
    unfinished job reports its status."""
    out: dict[str, str] = {}
    for job in jobs:
        status = job.get("status")
        value = status if status in _UNFINISHED_JOB_STATUSES else job.get("conclusion")
        out[str(job.get("name"))] = str(value)
    return out


def _evaluate_workflow(head_sha, runs, read_jobs, name, path, required, heavy) -> dict:
    """A11a steps 1-5 for ONE required workflow. Returns its diagnostics with
    `verdict` in success | failure | pending | missing."""
    result: dict[str, Any] = {
        "path": path,
        "verdict": None,
        "reason": None,
        "candidates": [],
        "authoritative": None,
        "superseded": [],
        "ignored": [],
    }
    # 1. Candidates: this workflow's pull_request runs at the exact head.
    candidates = [
        r
        for r in runs
        if (r.get("path") or "") == path
        and (r.get("name") or "") == name
        and r.get("event") == "pull_request"
        and (r.get("head_sha") or "") == head_sha
    ]
    result["candidates"] = [r.get("id") for r in candidates]

    def fail(reason):
        result.update(verdict="failure", reason=reason, authoritative=None, superseded=[])
        return result

    jobs_of: dict[Any, list[dict]] = {}
    proof = []
    for run in candidates:
        if not _positive_int(run.get("id")) or not _positive_int(run.get("run_attempt")):
            return fail("ambiguous")
        # 2-3. Latest attempt only; economy and noop runs are not proof-bearing.
        if heavy and run.get("status") == "completed":
            jobs = read_jobs(run["id"], run["run_attempt"])
            jobs_of[run["id"]] = jobs
            if heavy_marker(jobs) is False:
                result["ignored"].append(run["id"])
                continue
        proof.append(run)

    if not proof:
        result.update(verdict="missing", reason="no-proof-bearing-run")
        return result

    # 4. Distinct runs by immutable (created_at, id); ambiguity fails closed.
    ordered = order_distinct_runs(proof)
    if ordered is None:
        return fail("ambiguous")
    authoritative = ordered[-1]
    result["superseded"] = [run["id"] for run in ordered[:-1]]

    # Within the authoritative run: its latest attempt only.
    jobs = jobs_of.get(authoritative["id"])
    if jobs is None:
        jobs = read_jobs(authoritative["id"], authoritative["run_attempt"])
    result["authoritative"] = {
        "id": authoritative["id"],
        "created_at": authoritative.get("created_at"),
        "run_attempt": authoritative["run_attempt"],
        "status": authoritative.get("status"),
        "jobs": _job_outcomes(jobs),
    }

    # 5. Verdict. Jobs are never combined across runs.
    by_name: dict[str, list[dict]] = {}
    for job in jobs:
        by_name.setdefault(str(job.get("name")), []).append(job)
    if authoritative.get("status") != "completed" or any(
        job.get("status") in _UNFINISHED_JOB_STATUSES
        for job_name in required
        for job in by_name.get(job_name, [])
    ):
        result.update(verdict="pending", reason="in-progress")
        return result
    for job_name in required:
        found = by_name.get(job_name)
        if not found:
            result.update(verdict="failure", reason=f"missing-job: {job_name}")
            return result
        bad = [j.get("conclusion") for j in found if j.get("conclusion") != "success"]
        if bad:
            result.update(verdict="failure", reason=f"job-not-success: {job_name}={bad[0]}")
            return result
    result.update(verdict="success", reason=None)
    return result


def select_ci_verdict(head_sha: str, runs: list[dict], read_jobs) -> dict:
    """The frozen A11a run and attempt selection, pure over frozen JSON.

    Returns ``{"conclusion", "headSha", "workflows": {name: diagnostics}}``.
    `conclusion` is ``success | failure | pending | none``, or ``unconfigured`` when no
    required workflow is configured (never ``success``: only the explicit
    `required_ci.no_ci` path, with valid evidence, may stand in, and it is not CI):

    - ``success`` iff every required workflow is success;
    - ``failure`` if any is failure (``ambiguous`` included), or if a
      heavy-bearing workflow has no heavy proof at the head (an economy-only
      head is never releasable);
    - ``pending`` if any is pending, or a workflow without heavy jobs has no
      run yet;
    - ``none`` only if no candidate run exists for any required workflow.

    Each workflow's diagnostics carry the authoritative run's ``id``,
    ``created_at`` and ``run_attempt``, the per-job conclusions of that
    attempt, and the ids of the proof-bearing runs it superseded and of the
    economy/noop runs it ignored. The run's start time is not used anywhere.
    """
    if not REQUIRED_CI_JOBS:
        # No required workflow is configured: an empty list never authorises anything.
        return {"conclusion": "unconfigured", "headSha": head_sha, "workflows": {}}
    workflows = {}
    for (name, path), (required, heavy) in REQUIRED_CI_JOBS.items():
        workflows[name] = _evaluate_workflow(head_sha, runs, read_jobs, name, path, required, heavy)

    verdicts = {name: wf["verdict"] for name, wf in workflows.items()}
    heavy_missing = any(
        verdicts[name] == "missing" and heavy
        for (name, _path), (_required, heavy) in REQUIRED_CI_JOBS.items()
    )
    if not any(wf["candidates"] for wf in workflows.values()):
        conclusion = "none"
    elif all(v == "success" for v in verdicts.values()):
        conclusion = "success"
    elif heavy_missing or "failure" in verdicts.values():
        conclusion = "failure"
    else:
        conclusion = "pending"
    return {"conclusion": conclusion, "headSha": head_sha, "workflows": workflows}


def micro_merge_ready(
    head_sha: str, micro_check, runs: list[dict], read_jobs, no_ci_evidence=None
) -> dict:
    """A5: `dia_ci_select micro` evidence at this head, every non-heavy required job and, when a
    push run is configured, the push run green at the exact head. With no required workflow the
    only alternative is valid no-CI evidence (`no_ci_evidence`, from
    `dia_envelope.select_no_ci_evidence`) and only when `required_ci.no_ci.enabled`. It only
    reports; the merge stays one human action (K6)."""
    check = micro_check if isinstance(micro_check, dict) else {}
    evidence = (check.get("head"), check.get("micro"), check.get("refused"))
    reasons = [] if evidence == (head_sha, True, []) else ["micro-check: missing, stale or failed"]
    if not REQUIRED_CI_JOBS:
        no_ci = dia_envelope.no_ci_settings(_REQUIRED_CI)
        try:
            if not no_ci_evidence:
                raise dia_envelope.EnvelopeError("no no-CI evidence for the head")
            dia_envelope.check_no_ci_evidence(no_ci_evidence, head_sha, no_ci)
        except dia_envelope.EnvelopeError as exc:
            reasons.append(
                f"no required CI is configured and required_ci.no_ci is not satisfied: {exc}"
            )
    for (name, path), (required, heavy) in REQUIRED_CI_JOBS.items():
        light = tuple(job for job in required if job not in heavy)
        wf = _evaluate_workflow(head_sha, runs, read_jobs, name, path, light, ())
        if wf["verdict"] != "success":
            reasons.append(f"{name}: {wf['reason'] or wf['verdict']}")
    if _PUSH_RUN:
        key = ("name", "path", "event", "head_sha")
        a4 = order_distinct_runs([r for r in runs if tuple(map(r.get, key)) == (*A4_RUN, head_sha)])
        if not a4 or (a4[-1].get("status"), a4[-1].get("conclusion")) != ("completed", "success"):
            reasons.append("A4: no green push run at the head")
    return {"ready": not reasons, "reasons": reasons}


def required_ci_config_problems(config: dict) -> list[str]:
    """Problems in a config's `required_ci` section; an empty list means valid. `config` is the
    whole workflow config (its `required_ci` key is read)."""
    section = (config or {}).get("required_ci")
    if not isinstance(section, dict):
        return ["required_ci must be an object"]
    problems: list[str] = []
    workflows = section.get("workflows", [])
    if not isinstance(workflows, list):
        problems.append("required_ci.workflows must be a list")
        workflows = []
    for i, w in enumerate(workflows):
        if not isinstance(w, dict):
            problems.append(f"required_ci.workflows[{i}] must be an object")
            continue
        for key in ("name", "path"):
            value = w.get(key)
            if not isinstance(value, str) or not value.strip():
                problems.append(f"required_ci.workflows[{i}].{key} must be a non-empty string")
        for key in ("required_jobs", "heavy_jobs"):
            jobs = w.get(key)
            if not isinstance(jobs, list) or not all(isinstance(j, str) and j for j in jobs):
                problems.append(f"required_ci.workflows[{i}].{key} must be a list of job names")
        if isinstance(w.get("required_jobs"), list) and not w["required_jobs"]:
            problems.append(f"required_ci.workflows[{i}].required_jobs must not be empty")
    push = section.get("push_run")
    if push is not None and not (
        isinstance(push, dict)
        and all(isinstance(push.get(k), str) and push.get(k) for k in ("name", "path", "event"))
    ):
        problems.append("required_ci.push_run must be null or {name, path, event}")
    no_ci = section.get("no_ci", {"enabled": False, "approved": "", "checks": []})
    if not isinstance(no_ci, dict) or not isinstance(no_ci.get("enabled"), bool):
        problems.append("required_ci.no_ci must be {enabled: bool, approved: str, checks: [str]}")
        return problems
    checks = no_ci.get("checks", [])
    if (
        not isinstance(no_ci.get("approved", ""), str)
        or not isinstance(checks, list)
        or not all(isinstance(c, str) and c.strip() for c in checks)
    ):
        problems.append("required_ci.no_ci.approved must be a string and checks a list of names")
        checks = []
    if no_ci["enabled"]:
        if workflows or push:
            problems.append(
                "required_ci.no_ci.enabled together with a required workflow or push_run: "
                "no-CI evidence must never stand in for configured CI"
            )
        if not str(no_ci.get("approved") or "").strip():
            problems.append("required_ci.no_ci.enabled needs `approved` (where the PO approved it)")
        if not checks:
            problems.append("required_ci.no_ci.enabled needs at least one named check in `checks`")
    return problems


class DiaGh:
    """Configuration-driven GitHub REST/GraphQL client for the lean workflow.

    Construct via `DiaGh.from_config()` — never with literal repository/Project
    values inline in calling code.
    """

    def __init__(self, config: dict):
        repo = config["repository"]
        if "/" not in repo:
            raise DiaGhError(f"repository must be 'owner/name', got {repo!r}")
        self.config = config
        self.repository = repo
        self._owner, self._name = repo.split("/", 1)
        self._project_id = (config.get("github_project") or {}).get("node_id")
        self.main_branch = config["main_branch"]
        self.integration_branch = config["integration_branch"]
        self._actor_cache: str | None = None
        self._field_registry_cache: dict[str, dict[str, Any]] | None = None

    @classmethod
    def from_config(cls, path: str | Path | None = None) -> DiaGh:
        return cls(dia_config.load_config(path))

    # ------------------------------------------------------------------
    # Low-level gh execution (hardened transport — preserved verbatim)
    # ------------------------------------------------------------------

    def gh_json(self, *args: str) -> Any:
        """Run a read-only `gh` command and parse its JSON output.

        `gh` always emits UTF-8, so stdout is decoded strictly as UTF-8 rather
        than the process locale default (cp1252 on Windows raised
        UnicodeDecodeError on em dashes / smart quotes). JSON handling stays
        STRICT so genuinely malformed bytes surface loudly. Missing stdout
        fails closed with a clear error.
        """
        result = subprocess.run(
            ["gh", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
        if result.returncode != 0:
            stderr = (result.stderr or "").strip()
            stdout = (result.stdout or "").strip()
            raise DiaGhError(f"gh {' '.join(args)} failed: {stderr or stdout}")
        if not (result.stdout or "").strip():
            # Fail closed: empty/whitespace-only stdout is NEVER a valid result.
            # Callers must not be able to read it as "no dependencies", "no PR",
            # or any other empty-but-valid value.
            raise DiaGhError(f"gh {' '.join(args)} succeeded but produced no JSON stdout.")
        try:
            return json.loads(result.stdout)
        except ValueError as exc:  # json.JSONDecodeError is a ValueError
            raise DiaGhError(f"gh {' '.join(args)} returned malformed JSON: {exc}")

    def gh_graphql(
        self, query: str, variables: dict | None = None, headers: list[str] | None = None
    ) -> dict:
        """Execute a GraphQL query/mutation via `gh api graphql`.

        Boolean and integer variables are sent via `-F` (real GraphQL
        Boolean/Int — `gh` type-converts a recognized literal such as
        `true`/`false` or a bare number); other scalars via `-f` (always a
        JSON string). W2/#291 discovered-bug fix: an `Int!`-typed variable
        (e.g. an issue number) sent via `-f` transports as a plain string,
        which the GraphQL server rejects outright ("Could not coerce value
        ... to Int") — there is no server-side string-to-Int coercion for a
        non-null Int variable. This was a pre-existing, never-live-exercised
        defect in every `dia_gh.py` method that passes an issue number as a
        GraphQL variable (`issue_id`, `get_parent_issue`,
        `list_sub_issue_states`, `project_item_id`, `read_field_value`); all
        prior W1 tests mocked `gh_graphql` and never caught it. dict/list
        variables are REJECTED — `gh api graphql -f` transports them as a
        JSON *string*, which the server rejects for typed object/list
        inputs. Callers must flatten structured inputs into scalar variables
        and build the object inside the mutation body.
        """
        with tempfile.NamedTemporaryFile(
            "w", suffix=".graphql", delete=False, encoding="utf-8"
        ) as f:
            f.write(query)
            qpath = f.name
        cmd = ["gh", "api", "graphql", "-F", f"query=@{qpath}"]
        if headers:
            for h in headers:
                cmd.extend(["-H", h])
        if variables:
            for key, val in variables.items():
                if isinstance(val, bool):
                    cmd.extend(["-F", f"{key}={'true' if val else 'false'}"])
                elif isinstance(val, (dict, list)):
                    Path(qpath).unlink(missing_ok=True)
                    raise DiaGhError(
                        f"gh_graphql: variable {key!r} is a {type(val).__name__} — dict/list "
                        "GraphQL variables are rejected (they transport as a JSON string, not a "
                        "real object/array). Flatten into scalar variables and build the object "
                        "inside the mutation body."
                    )
                elif isinstance(val, int):
                    cmd.extend(["-F", f"{key}={val}"])
                else:
                    cmd.extend(["-f", f"{key}={val}"])
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="strict",
                cwd=ROOT,
            )
        finally:
            Path(qpath).unlink(missing_ok=True)
        if result.returncode != 0:
            raise DiaGhError(result.stderr or result.stdout)
        if not (result.stdout or "").strip():
            raise DiaGhError("gh api graphql produced no stdout.")
        data = json.loads(result.stdout)
        if "errors" in data:
            raise DiaGhError(json.dumps(data["errors"]))
        return data

    # ------------------------------------------------------------------
    # Git object / ref plumbing (Feature #318 — thin REST wrappers only; ALL
    # lock semantics live in `dia_lock.py`, none of them here)
    # ------------------------------------------------------------------

    def _gh_raw(self, args: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["gh", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )

    @staticmethod
    def _short_ref(ref: str) -> str:
        """`refs/dia/reservation/318` -> `dia/reservation/318` (the REST
        `git/ref/*` and `git/refs/*` paths omit the leading `refs/`)."""
        return ref[len("refs/") :] if ref.startswith("refs/") else ref

    def _write_local_blob(self, content: str) -> str:
        """Write `content` into the LOCAL object store and return its SHA.

        Fed as BYTES deliberately. In text mode Python's stdin wrapper
        translates ``\\n`` to ``os.linesep``, so on Windows the local object
        would hash different bytes than the REST route posted and the two SHAs
        would silently diverge — the exact class of mismatch this whole fix is
        about. Encoding is pinned to UTF-8, matching `encoding=utf-8` on the
        REST call.
        """
        result = subprocess.run(
            ["git", "hash-object", "-w", "--stdin"],
            cwd=ROOT,
            input=content.encode("utf-8"),
            capture_output=True,
            check=False,
        )
        stdout = (result.stdout or b"").decode("utf-8", "replace").strip()
        if result.returncode != 0 or not stdout:
            detail = (result.stderr or b"").decode("utf-8", "replace").strip()
            raise DiaGhError(f"create_blob could not write the object locally: {detail}")
        return stdout

    def create_blob(self, content: str) -> str:
        """Create a Git blob and return its SHA.

        The blob is written by BOTH routes, and that is not redundancy — it is
        the fix for a defect that made the entire durable write path unusable
        against the real service (Feature #318 / T3, correction round 4):

        * `create_ref` / `delete_ref` are REST calls, so the object must exist
          **server-side**;
        * `cas_update_ref` is `git push` from this checkout, so the object must
          exist **locally**. Creating it only server-side produced
          ``fatal: bad object <sha>`` on every `transition`, with the ref
          correctly left untouched.

        Git objects are content-addressed, so writing the same bytes by both
        routes yields the same SHA — but that is a claim about ENCODING, so it
        is CHECKED rather than trusted. A divergence means the two routes saw
        different bytes, which must be loud: silently returning one SHA while
        having pushed the other is precisely how this defect stayed invisible.

        No test stub can prove this end of it, because a stub gives both routes
        one store; see the opt-in real-boundary test in `tests/test_dia_gh.py`.
        """
        local_sha = self._write_local_blob(content)
        result = self._gh_raw(
            [
                "api",
                "-X",
                "POST",
                f"repos/{self.repository}/git/blobs",
                "-f",
                f"content={content}",
                "-f",
                "encoding=utf-8",
                "--jq",
                ".sha",
            ]
        )
        if result.returncode != 0 or not (result.stdout or "").strip():
            raise DiaGhError(f"create_blob failed: {(result.stderr or result.stdout).strip()}")
        remote_sha = result.stdout.strip()
        if local_sha != remote_sha:
            raise DiaGhError(
                f"create_blob wrote sha {local_sha} locally but the API returned {remote_sha}. "
                "Git objects are content-addressed, so identical content cannot hash "
                "differently — the two routes saw different bytes (an encoding or newline "
                "difference). Refusing to proceed with a sha that only one of them can resolve."
            )
        return remote_sha

    def create_ref(self, ref: str, sha: str) -> None:
        """Create `ref` pointing at `sha`. **Create-if-absent**: if the ref
        already exists GitHub answers 422 and this raises `RefExistsError`.

        This single call IS the atomic acquisition primitive (PRD R35). There
        is deliberately no read before it — a check-then-create sequence would
        reintroduce exactly the race this exists to eliminate."""
        result = self._gh_raw(
            [
                "api",
                "-X",
                "POST",
                f"repos/{self.repository}/git/refs",
                "-f",
                f"ref={ref}",
                "-f",
                f"sha={sha}",
            ]
        )
        if result.returncode == 0:
            return
        detail = f"{result.stderr or ''}\n{result.stdout or ''}"
        lowered = detail.lower()
        if "422" in detail or "already exists" in lowered:
            raise RefExistsError(
                f"create_ref {ref} lost the create-if-absent race: {detail.strip()}"
            )
        raise DiaGhError(f"create_ref {ref} failed: {detail.strip()}")

    def _git_raw(self, args: list[str]) -> subprocess.CompletedProcess:
        """Run one `git` command in the repository root, capturing output.

        The REST API is deliberately NOT used to move a ref: probed live,
        `PATCH /git/refs/{ref}` with `force=false` moved a `refs/dia/*` ref
        BACKWARDS to its own parent — it exposes no expected-old-value
        parameter and enforces no fast-forward outside `refs/heads`. Only the
        git wire protocol offers a real compare-and-swap."""
        return subprocess.run(
            ["git", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

    def cas_update_ref(self, ref: str, new_sha: str, expected_old_sha: str) -> None:
        """Move `ref` to `new_sha`, but ONLY if it currently points at
        `expected_old_sha` — a genuine compare-and-swap.

        `receive-pack` performs the old-OID check server-side and atomically,
        so a concurrent write can never be clobbered. `(stale info)` on stderr
        is the observable CAS failure and raises `RefCasError`; every other
        failure is an ordinary `DiaGhError`, so a network fault is never read
        as a lost race.

        Transport only. This function contains no reservation semantics, takes
        no lifecycle argument, and never retries: whether a lost CAS is
        recoverable is `dia_lock`'s decision, not the transport's."""
        result = self._git_raw(
            [
                "push",
                "origin",
                f"{new_sha}:{ref}",
                f"--force-with-lease={ref}:{expected_old_sha}",
            ]
        )
        if result.returncode == 0:
            return
        detail = f"{result.stderr or ''}\n{result.stdout or ''}"
        if "stale info" in detail.lower():
            raise RefCasError(
                f"cas_update_ref {ref} lost the compare-and-swap against "
                f"{expected_old_sha}: {detail.strip()}"
            )
        raise DiaGhError(f"cas_update_ref {ref} failed: {detail.strip()}")

    def read_ref(self, ref: str) -> str | None:
        """The OID `ref` points at, or None when the ref does not exist."""
        result = self._gh_raw(
            [
                "api",
                f"repos/{self.repository}/git/ref/{self._short_ref(ref)}",
                "--jq",
                ".object.sha",
            ]
        )
        if result.returncode != 0:
            detail = f"{result.stderr or ''}{result.stdout or ''}"
            if "404" in detail or "Not Found" in detail:
                return None
            raise DiaGhError(f"read_ref {ref} failed: {detail.strip()}")
        return (result.stdout or "").strip() or None

    def read_blob(self, sha: str) -> str:
        """The UTF-8 text of a blob."""
        import base64

        data = self.gh_json("api", f"repos/{self.repository}/git/blobs/{sha}")
        if not isinstance(data, dict) or "content" not in data:
            raise DiaGhError(f"read_blob {sha}: malformed response")
        if data.get("encoding") == "base64":
            return base64.b64decode(data["content"]).decode("utf-8")
        return data["content"]

    def delete_ref(self, ref: str) -> None:
        result = self._gh_raw(
            ["api", "-X", "DELETE", f"repos/{self.repository}/git/refs/{self._short_ref(ref)}"]
        )
        if result.returncode != 0:
            detail = f"{result.stderr or ''}{result.stdout or ''}"
            if "404" in detail or "Not Found" in detail:
                return
            raise DiaGhError(f"delete_ref {ref} failed: {detail.strip()}")

    def matching_refs(self, prefix: str) -> list[dict]:
        """Every ref under `prefix` as `[{"ref", "oid"}, ...]`."""
        try:
            rows = self.gh_json(
                "api", f"repos/{self.repository}/git/matching-refs/{self._short_ref(prefix)}"
            )
        except DiaGhError:
            return []
        return [
            {"ref": r.get("ref"), "oid": (r.get("object") or {}).get("sha")} for r in rows or []
        ]

    def read_branch_oid(self, branch: str) -> str | None:
        return self.read_ref(f"refs/heads/{branch}")

    # ------------------------------------------------------------------
    # Protected-surface reads (Feature #318 R11 — see
    # `dia_implement.capture_protected_state`, which is the PURE consumer)
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # No-main guard
    # ------------------------------------------------------------------

    def _reject_main(self, base: str) -> None:
        # The guard protects a main branch that is NOT the integration branch. A single-branch
        # project (integration_branch == main_branch) targets main by design; the base is then
        # still required to equal the integration branch by every caller.
        if base == self.main_branch and self.main_branch != self.integration_branch:
            raise DiaGhError(
                f"Refusing a PR/merge targeting {self.main_branch!r} — the lean workflow "
                f"targets only the integration branch ({self.integration_branch!r})."
            )

    # ------------------------------------------------------------------
    # Issues
    # ------------------------------------------------------------------

    def read_issue(self, n: int) -> dict:
        data = self.gh_json(
            "issue",
            "view",
            str(n),
            "--repo",
            self.repository,
            "--json",
            "number,title,state,url,body,assignees,labels",
        )
        # Normalize labels to a plain list of names for convenience (the raw
        # gh objects remain under "labels"); consumers (dia_visibility) read
        # `label_names`. Additive — existing fields are unchanged.
        data["label_names"] = [
            lb.get("name") for lb in (data.get("labels") or []) if isinstance(lb, dict)
        ]
        return data

    def set_labels(self, n: int, labels: list[str]) -> None:
        """Add the given labels to an issue (Feature #305 / T3). Idempotent
        server-side; used to enforce the visibility convention."""
        if not labels:
            return
        result = subprocess.run(
            [
                "gh",
                "issue",
                "edit",
                str(n),
                "--repo",
                self.repository,
                "--add-label",
                ",".join(labels),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
        if result.returncode != 0:
            raise DiaGhError(f"gh issue edit --add-label failed: {result.stderr.strip()}")

    def create_issue(
        self,
        title: str,
        body_file: str | None = None,
        body: str | None = None,
        assignee: str | None = None,
        labels: list[str] | None = None,
    ) -> int:
        cmd = ["gh", "issue", "create", "--repo", self.repository, "--title", title]
        if body_file:
            cmd += ["--body-file", body_file]
        elif body is not None:
            cmd += ["--body", body]
        else:
            raise DiaGhError("create_issue requires body_file or body")
        if assignee:
            cmd += ["--assignee", assignee]
        if labels:
            cmd += ["--label", ",".join(labels)]
        result = subprocess.run(
            cmd,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
        if result.returncode != 0:
            raise DiaGhError(f"gh issue create failed: {result.stderr.strip()}")
        return int(result.stdout.strip().rstrip("/").rsplit("/", 1)[-1])

    def comment_on_issue(
        self, n: int, body_file: str | None = None, body: str | None = None
    ) -> str:
        cmd = ["gh", "issue", "comment", str(n), "--repo", self.repository]
        if body_file:
            cmd += ["--body-file", body_file]
        elif body is not None:
            cmd += ["--body", body]
        else:
            raise DiaGhError("comment_on_issue requires body_file or body")
        result = subprocess.run(
            cmd,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
        if result.returncode != 0:
            raise DiaGhError(f"gh issue comment failed: {result.stderr.strip()}")
        return result.stdout.strip()

    def update_issue_comment(
        self, comment_id: int, body: str | None = None, body_file: str | None = None
    ) -> None:
        """Edit an existing issue/PR comment in place (PATCH the comment by id).

        Additive helper (Feature: token-telemetry MVP) used only by the
        best-effort telemetry publisher to UPDATE its single marked comment on
        reruns instead of duplicating it. It moves no OID and changes no
        existing behaviour of this module; nothing in the lifecycle depends on
        it. `body` is passed as a real argument via `-F body=@file` semantics
        (a temp file) so newlines/UTF-8 transport intact.
        """
        if body_file is None and body is None:
            raise DiaGhError("update_issue_comment requires body_file or body")
        args = ["api", "-X", "PATCH", f"repos/{self.repository}/issues/comments/{comment_id}"]
        tmp_path: str | None = None
        if body_file is not None:
            args += ["-F", f"body=@{body_file}"]
        else:
            with tempfile.NamedTemporaryFile(
                "w", suffix=".md", delete=False, encoding="utf-8"
            ) as f:
                f.write(body or "")
                tmp_path = f.name
            args += ["-F", f"body=@{tmp_path}"]
        try:
            result = self._gh_raw(args)
        finally:
            if tmp_path is not None:
                Path(tmp_path).unlink(missing_ok=True)
        if result.returncode != 0:
            detail = f"{result.stderr or ''}{result.stdout or ''}"
            raise DiaGhError(f"update_issue_comment {comment_id} failed: {detail.strip()}")

    def close_issue(self, n: int, reason: str = "completed") -> None:
        result = subprocess.run(
            ["gh", "issue", "close", str(n), "--repo", self.repository, "--reason", reason],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
        if result.returncode != 0:
            raise DiaGhError(f"gh issue close failed: {result.stderr.strip()}")

    def issue_id(self, n: int) -> str:
        data = self.gh_graphql(
            "query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r)"
            "{issue(number:$n){id}}}",
            {"o": self._owner, "r": self._name, "n": n},
        )
        node = data["data"]["repository"]["issue"]
        if not node:
            raise DiaGhError(f"Issue #{n} not found in {self.repository}")
        return node["id"]

    def list_issue_comments(self, n: int) -> list[dict]:
        """Every comment on an issue/PR, oldest-first, fully paginated and
        genuinely DEDUPLICATED by comment ID, as {id, body, author_login,
        issue_url, created_at, updated_at}. Field projection is done in
        Python (— `--slurp` is incompatible with `--jq`). Provenance fields
        (`issue_url`, `updated_at`) support §6 checks.

        Fails closed (DiaGhError) on: a comment with no `id` at all (cannot
        be deduplicated safely); the same id appearing twice across pages
        with CONFLICTING content (never silently picks one). An identical
        repeat of the same id (a legitimate pagination-boundary overlap) is
        emitted exactly once, preserving oldest-first order by first
        occurrence.
        """
        try:
            pages = self.gh_json(
                "api",
                f"repos/{self.repository}/issues/{n}/comments",
                "--paginate",
                "--slurp",
            )
        except ValueError as exc:
            raise DiaGhError(f"list_issue_comments: malformed JSON for #{n}: {exc}")
        seen: dict[int, dict] = {}
        order: list[int] = []
        for page in pages or []:
            for c in page or []:
                cid = c.get("id")
                if cid is None:
                    raise DiaGhError(
                        f"list_issue_comments: a comment on #{n} has no id — cannot deduplicate safely"
                    )
                record = {
                    "id": cid,
                    "body": c.get("body"),
                    "author_login": (c.get("user") or {}).get("login"),
                    "issue_url": c.get("issue_url"),
                    "created_at": c.get("created_at"),
                    "updated_at": c.get("updated_at"),
                }
                if cid in seen:
                    if seen[cid] != record:
                        raise DiaGhError(
                            f"list_issue_comments: comment id {cid} on #{n} appears more than once "
                            "with CONFLICTING content across pages — refusing to silently pick one"
                        )
                    continue  # identical repeat (pagination-boundary overlap); already recorded
                seen[cid] = record
                order.append(cid)
        return [seen[cid] for cid in order]

    def read_comment(self, comment_id: int) -> dict:
        """Read a single comment by ID with repository/issue provenance, as
        {id, body, author_login, issue_url, created_at, updated_at}. `issue_url`
        is GitHub's own comment->issue association (never a constructed URL), so
        callers can verify the comment belongs to the configured repo + expected
        issue/PR. Fails closed on a missing/foreign comment."""
        try:
            c = self.gh_json("api", f"repos/{self.repository}/issues/comments/{comment_id}")
        except DiaGhError:
            raise
        if not isinstance(c, dict) or c.get("id") is None:
            raise DiaGhError(f"Comment {comment_id} not found in {self.repository}.")
        return {
            "id": c.get("id"),
            "body": c.get("body"),
            "author_login": (c.get("user") or {}).get("login"),
            "issue_url": c.get("issue_url"),
            "created_at": c.get("created_at"),
            "updated_at": c.get("updated_at"),
        }

    # ------------------------------------------------------------------
    # Sub-issues and native dependencies
    # ------------------------------------------------------------------

    def link_sub_issues(self, parent_id: str, child_ids: list[str]) -> list[str]:
        """Link each child under parent via addSubIssue (flattened scalars +
        sub_issues feature header). Returns the list of child ids that failed."""
        errors: list[str] = []
        query = (
            "mutation($issueId:ID!,$subIssueId:ID!,$replaceParent:Boolean){"
            "addSubIssue(input:{issueId:$issueId,subIssueId:$subIssueId,replaceParent:$replaceParent}){"
            "subIssue{number}}}"
        )
        for child in child_ids:
            try:
                self.gh_graphql(
                    query,
                    {"issueId": parent_id, "subIssueId": child, "replaceParent": True},
                    headers=["GraphQL-Features: sub_issues"],
                )
            except DiaGhError:
                errors.append(child)
        return errors

    def get_parent_issue(self, n: int) -> int | None:
        data = self.gh_graphql(
            "query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r)"
            "{issue(number:$n){parent{number}}}}",
            {"o": self._owner, "r": self._name, "n": n},
            headers=["GraphQL-Features: sub_issues"],
        )
        issue = data["data"]["repository"]["issue"]
        if not issue:
            raise DiaGhError(f"Issue #{n} not found in {self.repository}")
        parent = issue.get("parent")
        return parent["number"] if parent else None

    def list_sub_issue_states(self, parent_n: int) -> list[dict]:
        """Every native sub-issue of `parent_n` as {number, title, state,
        parent_number}, live from GitHub. `state` is OPEN/CLOSED; frontier
        computation reads Project Status separately via read_field_value."""
        data = self.gh_graphql(
            "query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r)"
            "{issue(number:$n){subIssues(first:50){nodes{number title state parent{number}}}}}}",
            {"o": self._owner, "r": self._name, "n": parent_n},
            headers=["GraphQL-Features: sub_issues"],
        )
        issue = data["data"]["repository"]["issue"]
        if not issue:
            raise DiaGhError(f"Issue #{parent_n} not found in {self.repository}")
        out = []
        for node in issue["subIssues"]["nodes"]:
            out.append(
                {
                    "number": node["number"],
                    "title": node.get("title", ""),
                    "state": node.get("state", ""),
                    "parent_number": (node.get("parent") or {}).get("number"),
                }
            )
        return out

    def link_blocked_by(self, blocked_issue: int, blocking_issue: int) -> None:
        """Create a native blocked-by dependency: `blocked_issue` is blocked by
        `blocking_issue` (idempotent server-side)."""
        self.gh_graphql(
            "mutation($i:ID!,$b:ID!){addBlockedBy(input:{issueId:$i,blockingIssueId:$b}){issue{number}}}",
            {"i": self.issue_id(blocked_issue), "b": self.issue_id(blocking_issue)},
        )

    def read_blocked_by(self, n: int) -> list[int]:
        """Native blocked-by issue numbers for a single issue (fully paginated)."""
        pages = self.gh_json(
            "api",
            f"repos/{self.repository}/issues/{n}/dependencies/blocked_by",
            "--paginate",
            "--slurp",
        )
        nums: list[int] = []
        for page in pages or []:
            for dep in page or []:
                if dep.get("number") is not None:
                    nums.append(dep["number"])
        return sorted(set(nums))

    def read_dependency_edges(self, feature_n: int) -> list[list[int]]:
        """Normalized directed [blocked, blocking] edges across a Feature's task
        graph, computed from each task's native blocked-by list. Sorted for
        determinism (feeds the task-plan fingerprint, spec §8)."""
        edges: list[list[int]] = []
        for task in self.list_sub_issue_states(feature_n):
            blocked = task["number"]
            for blocking in self.read_blocked_by(blocked):
                edges.append([blocked, blocking])
        return sorted(edges)

    # ------------------------------------------------------------------
    # Project items and fields (configured Project only)
    # ------------------------------------------------------------------

    def _require_project_id(self) -> str:
        if not self._project_id:
            raise DiaGhError("No Project ID configured — set github_project.node_id.")
        return self._project_id

    def project_item_id(self, n: int) -> str:
        pid = self._require_project_id()
        data = self.gh_graphql(
            "query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r)"
            "{issue(number:$n){projectItems(first:10){nodes{id project{id}}}}}}",
            {"o": self._owner, "r": self._name, "n": n},
        )
        for node in data["data"]["repository"]["issue"]["projectItems"]["nodes"]:
            if (node.get("project") or {}).get("id") == pid:
                return node["id"]
        added = self.gh_graphql(
            "mutation($pid:ID!,$cid:ID!){addProjectV2ItemById(input:{projectId:$pid,contentId:$cid}){item{id}}}",
            {"pid": pid, "cid": self.issue_id(n)},
        )
        return added["data"]["addProjectV2ItemById"]["item"]["id"]

    def field_registry(self, force_refresh: bool = False) -> dict[str, dict[str, Any]]:
        """Live {field_name: {"id", "options": {name: id} | None}} — never
        hardcoded, so a Project schema change needs no code edit."""
        if self._field_registry_cache is not None and not force_refresh:
            return self._field_registry_cache
        pid = self._require_project_id()
        data = self.gh_graphql(
            "query($pid:ID!){node(id:$pid){... on ProjectV2{fields(first:50){nodes{"
            "... on ProjectV2Field{id name}"
            "... on ProjectV2SingleSelectField{id name options{id name}}}}}}}",
            {"pid": pid},
        )
        registry: dict[str, dict[str, Any]] = {}
        for node in data["data"]["node"]["fields"]["nodes"]:
            if not node or "name" not in node:
                continue
            options = node.get("options")
            registry[node["name"]] = {
                "id": node["id"],
                "options": {o["name"]: o["id"] for o in options} if options else None,
            }
        self._field_registry_cache = registry
        return registry

    def status_field_options(self) -> list[dict]:
        """Current Status single-select options as [{id, name}] (live)."""
        entry = self.field_registry(force_refresh=True).get("Status")
        if not entry or entry["options"] is None:
            raise DiaGhError("No single-select 'Status' field found on the configured Project.")
        return [{"id": oid, "name": name} for name, oid in entry["options"].items()]

    def _set_single_select(self, item_id: str, field_id: str, option_id: str) -> None:
        pid = self._require_project_id()
        self.gh_graphql(
            "mutation($pid:ID!,$iid:ID!,$fid:ID!,$opt:String!){updateProjectV2ItemFieldValue(input:"
            "{projectId:$pid,itemId:$iid,fieldId:$fid,value:{singleSelectOptionId:$opt}}){projectV2Item{id}}}",
            {"pid": pid, "iid": item_id, "fid": field_id, "opt": option_id},
        )

    def set_field_by_name(self, n: int, field_name: str, value: str) -> None:
        """Set a Project single-select field by name, resolving field + option
        IDs live. Fails closed on an unknown field or unknown option."""
        registry = self.field_registry()
        if field_name not in registry:
            raise DiaGhError(f"Unknown Project field {field_name!r} — known: {sorted(registry)}")
        entry = registry[field_name]
        if entry["options"] is None:
            raise DiaGhError(f"{field_name!r} is not a single-select field.")
        if value not in entry["options"]:
            raise DiaGhError(
                f"{value!r} is not a valid option for {field_name!r}: {sorted(entry['options'])}"
            )
        self._set_single_select(self.project_item_id(n), entry["id"], entry["options"][value])

    def read_field_value(self, n: int, field_name: str) -> str | None:
        """Read a Project field for an issue, scoped to the CONFIGURED Project
        only. Fails closed if the issue has no item in the configured Project; a
        genuinely unset field returns None."""
        pid = self._require_project_id()
        data = self.gh_graphql(
            "query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){issue(number:$n)"
            "{projectItems(first:50){nodes{project{id} fieldValues(first:50){nodes{"
            "... on ProjectV2ItemFieldTextValue{text field{... on ProjectV2FieldCommon{name}}}"
            "... on ProjectV2ItemFieldSingleSelectValue{name field{... on ProjectV2FieldCommon{name}}}"
            "}}}}}}}",
            {"o": self._owner, "r": self._name, "n": n},
        )
        issue = data["data"]["repository"]["issue"]
        if issue is None:
            raise DiaGhError(f"Issue #{n} not found in {self.repository}")
        configured = None
        for item in issue["projectItems"]["nodes"]:
            if (item.get("project") or {}).get("id") == pid:
                configured = item
                break
        if configured is None:
            raise DiaGhError(
                f"Issue #{n} has no item in the configured Project ({pid}) — refusing to read "
                f"{field_name!r} from any other Project."
            )
        for fv in configured["fieldValues"]["nodes"]:
            if fv and fv.get("field", {}).get("name") == field_name:
                return fv.get("text") if "text" in fv else fv.get("name")
        return None

    def export_project_items(self) -> list[dict]:
        """Read-only export of every configured-Project item as
        {item_id, content_number, status_name}. Fully paginated. Used only by
        the one-time W1 cutover (export + post-authorization reassignment)."""
        pid = self._require_project_id()
        out: list[dict] = []
        cursor: str | None = None
        while True:
            data = self.gh_graphql(
                "query($pid:ID!,$after:String){node(id:$pid){... on ProjectV2{items(first:100,after:$after){"
                "pageInfo{hasNextPage endCursor} nodes{id "
                "content{... on Issue{number} ... on PullRequest{number}} "
                'fieldValueByName(name:"Status"){... on ProjectV2ItemFieldSingleSelectValue{name}}}}}}}',
                {"pid": pid} if cursor is None else {"pid": pid, "after": cursor},
            )
            items = data["data"]["node"]["items"]
            for node in items["nodes"]:
                content = node.get("content") or {}
                status = node.get("fieldValueByName") or {}
                out.append(
                    {
                        "item_id": node["id"],
                        "content_number": content.get("number"),
                        "status_name": status.get("name"),
                    }
                )
            page = items["pageInfo"]
            if not page["hasNextPage"]:
                break
            cursor = page["endCursor"]
        return out

    def set_status(self, issue: int, expected_current: str | None, new_status: str) -> None:
        """Narrow internal Status write with optimistic concurrency.

        Reads the live configured-Project Status first; if it does not equal
        `expected_current`, fails closed (never overwrites a concurrent change).
        `new_status` must be a configured option (set_field_by_name validates
        membership and fails closed on an unknown option). This is NOT a
        user-facing command; only approved skill instructions call it.
        """
        live = self.read_field_value(issue, "Status")
        if live != expected_current:
            raise DiaGhError(
                f"set_status optimistic-concurrency failure on #{issue}: expected "
                f"{expected_current!r}, live is {live!r} — refusing to overwrite."
            )
        self.set_field_by_name(issue, "Status", new_status)

    # ------------------------------------------------------------------
    # Status field schema (one-time W1 cutover primitives)
    # ------------------------------------------------------------------

    def status_field(self) -> dict:
        """Live Status single-select field as {id, options:[{id,name}, ...]} in
        the Project's own option order. Fails closed if absent."""
        pid = self._require_project_id()
        data = self.gh_graphql(
            'query($pid:ID!){node(id:$pid){... on ProjectV2{field(name:"Status"){'
            "... on ProjectV2SingleSelectField{id name options{id name}}}}}}",
            {"pid": pid},
        )
        field = (data["data"]["node"] or {}).get("field")
        if not field or "options" not in field:
            raise DiaGhError("No single-select 'Status' field found on the configured Project.")
        return {
            "id": field["id"],
            "options": [{"id": o["id"], "name": o["name"]} for o in field["options"]],
        }

    def replace_status_options(self, field_id: str, options: list[dict]) -> None:
        """DESTRUCTIVE: replace the Status field's option set with exactly
        `options` (each {name, color, description}); omitted options are removed
        and items referencing them become unset (callers reassign afterwards).

        `singleSelectOptions` is a LIST of objects and cannot be transported
        through `gh api graphql -f` (dict/list variables are rejected), so the
        option list is built literally inside the mutation body from the
        configured, non-user-supplied option names. Only `fieldId` is a
        variable.
        """
        valid_colors = {"GRAY", "BLUE", "GREEN", "YELLOW", "ORANGE", "RED", "PINK", "PURPLE"}
        parts = []
        for o in options:
            name, color, desc = o["name"], o["color"], o.get("description", "")
            if color not in valid_colors:
                raise DiaGhError(
                    f"Invalid option color {color!r} for {name!r}: {sorted(valid_colors)}"
                )
            if '"' in name or '"' in desc:
                raise DiaGhError(f"Refusing to inline an option with a double-quote: {name!r}")
            parts.append('{name:"%s",color:%s,description:"%s"}' % (name, color, desc))
        mutation = (
            "mutation($fid:ID!){updateProjectV2Field(input:{fieldId:$fid,singleSelectOptions:["
            + ",".join(parts)
            + "]}){projectV2Field{... on ProjectV2SingleSelectField{id}}}}"
        )
        self.gh_graphql(mutation, {"fid": field_id})

    def refresh_status_options(self) -> dict:
        """Re-read the Status field after a schema change; returns {name: id}."""
        field = self.status_field()
        return {o["name"]: o["id"] for o in field["options"]}

    def set_item_status(self, item_id: str, field_id: str, option_id: str) -> None:
        """Set one Project item's Status directly by item ID + option ID."""
        self._set_single_select(item_id, field_id, option_id)

    # ------------------------------------------------------------------
    # Pull requests (no-main guarded)
    # ------------------------------------------------------------------

    def find_feature_pr(self, head_branch: str) -> int | None:
        """Locate the Feature PR by head branch (newest first); None if absent."""
        rows = self.gh_json(
            "pr",
            "list",
            "--repo",
            self.repository,
            "--head",
            head_branch,
            "--state",
            "all",
            "--json",
            "number",
            "--limit",
            "20",
        )
        return rows[0]["number"] if rows else None

    def read_pr(self, pr_number: int) -> dict:
        """{number, state, is_draft, merged, head_sha, base_ref, mergeable,
        merge_state} — resume/release metadata. `mergeable` is GitHub's
        MERGEABLE | CONFLICTING | UNKNOWN (None if absent); `merge_state` is
        its `mergeStateStatus`."""
        d = self.gh_json(
            "pr",
            "view",
            str(pr_number),
            "--repo",
            self.repository,
            "--json",
            "number,state,isDraft,mergedAt,headRefOid,baseRefName,mergeable,mergeStateStatus",
        )
        return {
            "number": d["number"],
            "state": d["state"],
            "is_draft": d["isDraft"],
            "merged": d.get("mergedAt") is not None,
            "head_sha": d.get("headRefOid"),
            "base_ref": d.get("baseRefName"),
            "mergeable": d.get("mergeable"),
            "merge_state": d.get("mergeStateStatus"),
        }

    def read_pr_settled(
        self, pr_number: int, attempts: int = 5, gap_s: float = 3.0, sleep=time.sleep
    ) -> dict:
        """`read_pr`, re-read while GitHub has not computed mergeability
        (`mergeable == "UNKNOWN"`): at most `attempts` reads, `gap_s` apart,
        returning the last read. A conflict or a mergeable PR is returned at
        once; a still-UNKNOWN result is returned as UNKNOWN (never as mergeable)."""
        pr = self.read_pr(pr_number)
        for _ in range(max(attempts, 1) - 1):
            if pr.get("mergeable") != "UNKNOWN":
                break
            sleep(gap_s)
            pr = self.read_pr(pr_number)
        return pr

    def create_draft_pr(self, head: str, base: str, title: str, body_file: str) -> int:
        """Create ONE draft PR. `base` MUST equal the integration branch —
        `main`, any other branch, and an empty/missing base are all rejected."""
        if not base:
            raise DiaGhError("create_draft_pr: base is required (empty/missing base rejected).")
        self._reject_main(base)
        if base != self.integration_branch:
            raise DiaGhError(
                f"create_draft_pr: base {base!r} must equal the integration branch "
                f"{self.integration_branch!r}."
            )
        result = subprocess.run(
            [
                "gh",
                "pr",
                "create",
                "--repo",
                self.repository,
                "--draft",
                "--base",
                base,
                "--head",
                head,
                "--title",
                title,
                "--body-file",
                body_file,
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
        if result.returncode != 0:
            raise DiaGhError(f"gh pr create failed: {result.stderr.strip()}")
        return int(result.stdout.strip().rstrip("/").rsplit("/", 1)[-1])

    def mark_pr_ready(self, pr_number: int) -> None:
        result = subprocess.run(
            ["gh", "pr", "ready", str(pr_number), "--repo", self.repository],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
        if result.returncode != 0:
            raise DiaGhError(f"gh pr ready failed: {result.stderr.strip()}")

    def mark_pr_draft(self, pr_number: int) -> None:
        """Return a PR to draft (`gh pr ready --undo`); changes no content and no head."""
        result = subprocess.run(
            ["gh", "pr", "ready", str(pr_number), "--repo", self.repository, "--undo"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
        if result.returncode != 0:
            raise DiaGhError(f"gh pr ready --undo failed: {result.stderr.strip()}")

    def squash_merge(self, pr_number: int) -> None:
        """Squash-merge. Re-reads the PR base and refuses base != integration
        branch (and never main)."""
        base = self.read_pr(pr_number)["base_ref"]
        self._reject_main(base)
        if base != self.integration_branch:
            raise DiaGhError(
                f"Refusing to merge PR #{pr_number}: base {base!r} != integration branch "
                f"{self.integration_branch!r}."
            )
        result = subprocess.run(
            ["gh", "pr", "merge", str(pr_number), "--repo", self.repository, "--squash"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            check=False,
        )
        if result.returncode != 0:
            raise DiaGhError(f"gh pr merge failed: {result.stderr.strip()}")

    def no_ci_evidence(self, pr_number: int) -> dict:
        """The no-CI verification state at the live PR head: `{"valid", "reason", "evidence",
        "label"}`. Valid only when `required_ci.no_ci` is enabled and the newest `dia-no-ci`
        comment passes `dia_envelope.select_no_ci_evidence`. It is not CI and never says so."""
        head = (self.read_pr(pr_number).get("head_sha") or "").strip()
        try:
            evidence, _comment = dia_envelope.select_no_ci_evidence(
                self.list_issue_comments(pr_number), self.repository, pr_number, head, _REQUIRED_CI
            )
        except (dia_envelope.EnvelopeError, dia_envelope.GateError) as exc:
            return {"valid": False, "reason": str(exc), "evidence": None, "label": None}
        return {"valid": True, "reason": None, "evidence": evidence, "label": dia_envelope.NO_CI_LABEL}

    def ci_conclusion(self, pr_number: int) -> str:
        """CI conclusion for the PR head: 'success' | 'failure' | 'pending' | 'none', or
        'unconfigured' when no required workflow is configured (see `select_ci_verdict`).

        The job-level release gate (#710 A11a): `ci_conclusion_report(pr)`'s
        conclusion. 'success' requires, for EVERY workflow in
        `REQUIRED_CI_JOBS`, that the authoritative run at the PR's exact current
        head SHA holds every required job at `success` in its latest attempt. A
        skipped heavy job, an economy-only head, a run defined in some other
        file, a run at a stale SHA, and jobs combined across runs are never
        success. Everything else fails closed (#318 C5).

        This deliberately does not aggregate `statusCheckRollup`: that mixes in
        third-party checks, so a PR whose only check was CodeRabbit reported
        'success' with zero GitHub Actions runs — a false green on the release
        gate in `dia_release.assert_release_preflight`.

        The return vocabulary is unchanged, so `dia_release` is unaffected: it
        only treats 'success' as green and fails closed on the rest.
        """
        return self.ci_conclusion_report(pr_number)["conclusion"]

    def ci_conclusion_report(self, pr_number: int) -> dict:
        """`select_ci_verdict` over the live PR head (`headRefOid`, read at call
        time), with every page of the Actions runs listed at that SHA and each
        candidate's latest-attempt jobs read on demand (GET only). The release
        report records its per-workflow diagnostics."""
        pr = self.gh_json(
            "pr", "view", str(pr_number), "--repo", self.repository, "--json", "headRefOid"
        )
        head_sha = (pr.get("headRefOid") or "").strip()
        if not head_sha:
            raise DiaGhError(f"PR #{pr_number} returned no headRefOid; cannot evaluate CI.")

        runs: list[dict] = []
        for page in range(1, _MAX_RUN_PAGES + 1):
            doc = self.gh_json(
                "api",
                f"repos/{self.repository}/actions/runs?head_sha={head_sha}"
                f"&per_page=100&page={page}",
            )
            batch = doc.get("workflow_runs") or []
            runs.extend(batch)
            if len(batch) < 100:
                break
        else:
            raise DiaGhError(
                f"more than {_MAX_RUN_PAGES * 100} Actions runs at {head_sha}; the listing "
                "cannot be proven complete, so CI is not evaluated (fail closed)."
            )

        def read_jobs(run_id: int, run_attempt: int) -> list[dict]:
            jobs: list[dict] = []
            base = f"repos/{self.repository}/actions/runs/{int(run_id)}/attempts/{int(run_attempt)}"
            for page in range(1, _MAX_JOB_PAGES + 1):
                doc = self.gh_json("api", f"{base}/jobs?per_page=100&page={page}")
                batch = doc.get("jobs") or []
                jobs.extend(batch)
                if len(batch) < 100:
                    return jobs
            raise DiaGhError(f"run {run_id} attempt {run_attempt} lists too many jobs")

        return select_ci_verdict(head_sha, runs, read_jobs)
