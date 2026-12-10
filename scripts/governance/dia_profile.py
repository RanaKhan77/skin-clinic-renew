"""dia_profile.py — non-authoritative end-to-end telemetry collectors (#710 A14).

Nothing that decides anything reads these outputs: a governance test scans every
decision module for the telemetry paths and for this module's name. Every
collector is wrapped: a failure prints ``dia-profile: WARNING telemetry missing:
<reason>``, yields ``status: missing``, and never changes an exit status or a
verdict (Y14). The CLI always exits 0.

* :func:`profile_agent` parses a Claude subagent transcript (JSONL)
  deterministically: tool calls by class, calls before and after the first
  write, the time before the first write, pytest invocations by class with
  their blocking seconds, and background runs. It records counts and seconds
  only — never a command, a path, a result or an environment value (inv#24).
  Reviewer and correction profiles go into
  ``Docs/features/<id>/telemetry/reviews.json`` (:func:`append_review_profile`).
  (#798: the per-task validation telemetry sidecar is retired with
  `dia_rerun`, and with it the implementation-profile attachment.)
* :func:`collect_ci` reads a PR's GitHub Actions runs and jobs with **GET only**,
  through `dia_gh` (no new endpoint, inv#25), into
  ``Docs/features/<id>/telemetry/ci/pr-<n>.json``: the per-head mode, heavy and
  cheap job seconds, setup versus test step seconds, broad-suite executions and
  duplicates, cancellations and superseded minutes.

Pytest invocation classes (A10 Tier-1 detection; observational, never a gate):

``authoritative-equivalent``
    ``dia_validate.py`` itself, or one run over every test file the agent has
    written so far (two or more) — what the validation pass repeats anyway.
``broad``
    No explicit target, or any target that is a directory.
``focused/RED``
    Explicit files, all of them test files the agent wrote.
``diagnosis``
    Explicit files, some of them the agent did not write (for example a base
    failure being triaged, or a released guard being inspected).
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from datetime import datetime
from pathlib import Path, PurePosixPath
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dia_config  # noqa: E402
import dia_gh  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

PROFILE_VERSION = 1
CALL_CLASSES = ("read/search", "write/edit", "test", "lint", "other")
PHASES = ("pre-write", "post-write")
PYTEST_CLASSES = ("focused/RED", "authoritative-equivalent", "broad", "diagnosis")
AGENT_ROLES = ("implementation",)
REVIEW_ROLES = ("reviewer", "correction")
STATUSES = ("complete", "missing")

_WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
_READ_TOOLS = {"Read", "Grep", "Glob", "LS", "NotebookRead"}
_SHELL_TOOLS = {"Bash", "PowerShell"}
_READ_PROGRAMS = {
    "cat",
    "head",
    "tail",
    "grep",
    "rg",
    "find",
    "ls",
    "sed",
    "awk",
    "wc",
    "tree",
    "type",
    "dir",
    "get-content",
    "select-string",
    "get-childitem",
}
_READ_GIT = {"show", "log", "diff", "status", "grep", "ls-files", "ls-tree", "blame", "rev-parse"}
_LINT_MARKERS = (
    "black",
    "ruff",
    "mypy",
    "eslint",
    "flake8",
    "isort",
    "lint.sh",
    "validate_workflow",
)
_PYTEST_VALUE_OPTIONS = {
    "-k",
    "-m",
    "-p",
    "-c",
    "-o",
    "-n",
    "-W",
    "--tb",
    "--rootdir",
    "--deselect",
    "--ignore",
    "--maxfail",
    "--durations",
    "--basetemp",
    "--cov",
    "--cov-report",
    "--junit-xml",
    "--confcutdir",
    "--timeout",
}
_SEGMENT_SPLIT = re.compile(r"&&|\|\||;|\||\n")
_PROFILE_KEYS = (
    "v",
    "status",
    "calls",
    "phases",
    "firstWriteSec",
    "pytest",
    "background",
    "spanSec",
    "unparsedLines",
)


class ProfileError(ValueError):
    """A telemetry profile is outside its closed schema."""


def _warn(reason: str) -> None:
    print(f"dia-profile: WARNING telemetry missing: {reason}", flush=True)


def _reason(exc: BaseException) -> str:
    first = (str(exc).strip().splitlines() or [""])[0]
    return f"{type(exc).__name__}: {first}"[:300]


# ---------------------------------------------------------------------------
# Agent transcripts
# ---------------------------------------------------------------------------


def _empty_profile(status: str) -> dict:
    return {
        "v": PROFILE_VERSION,
        "status": status,
        "calls": dict.fromkeys(CALL_CLASSES, 0),
        "phases": {phase: dict.fromkeys(CALL_CLASSES, 0) for phase in PHASES},
        "firstWriteSec": None,
        "pytest": {cls: {"runs": 0, "blockingSec": 0.0} for cls in PYTEST_CLASSES},
        "background": {"runs": 0},
        "spanSec": 0.0,
        "unparsedLines": 0,
    }


def _when(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _segments(command: str) -> list[list[str]]:
    out = []
    for part in _SEGMENT_SPLIT.split(command or ""):
        try:
            words = shlex.split(part, posix=True)
        except ValueError:
            words = part.split()
        if words:
            out.append(words)
    return out


def _is_pytest_word(word: str) -> bool:
    return PurePosixPath(word.replace("\\", "/")).name in ("pytest", "pytest.exe")


def _is_pytest(words: list[str]) -> bool:
    return any(_is_pytest_word(w) for w in words)


def _pytest_targets(words: list[str]) -> list[str]:
    start = next(i for i, w in enumerate(words) if _is_pytest_word(w))
    targets, skip = [], False
    for word in words[start + 1 :]:
        if skip:
            skip = False
            continue
        if word.startswith("-"):
            skip = word in _PYTEST_VALUE_OPTIONS
            continue
        targets.append(word.replace("\\", "/"))
    return targets


def _is_test_name(path: str) -> bool:
    name = PurePosixPath(path).name
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def _owned(target: str, own_files: set[str]) -> bool:
    target = target.lower()
    while target.startswith("./"):
        target = target[2:]
    return any(f == target or f.endswith("/" + target) for f in own_files)


def _pytest_class(words: list[str], own_files: set[str]) -> str:
    targets = [t.split("::", 1)[0] for t in _pytest_targets(words)]
    if not targets or any(not t.endswith(".py") for t in targets):
        return "broad"
    if not all(_owned(t, own_files) for t in targets):
        return "diagnosis"
    own_tests = {f for f in own_files if _is_test_name(f)}
    covered = {f for f in own_tests if any(_owned(t, {f}) for t in targets)}
    if len(own_tests) >= 2 and covered == own_tests:
        return "authoritative-equivalent"
    return "focused/RED"


def _program(words: list[str]) -> tuple[str, str]:
    """``(program, git subcommand)`` of a segment, skipping ``VAR=value``
    assignments and interpreter prefixes."""
    index = 0
    while index < len(words) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[index]):
        index += 1
    program = PurePosixPath(words[index]).name.lower() if index < len(words) else ""
    sub = ""
    if program in ("git", "git.exe"):
        rest = words[index + 1 :]
        skip = False
        for word in rest:
            if skip:
                skip = False
                continue
            if word in ("-c", "-C"):
                skip = True
                continue
            if word.startswith("-"):
                continue
            sub = word
            break
    return program, sub


def _shell_class(command: str, own_files: set[str]) -> tuple[str, list[str]]:
    """``(call class, [pytest classes])`` for one shell command."""
    segments = _segments(command)
    pytest_classes = []
    for words in segments:
        if any(w.replace("\\", "/").endswith("dia_validate.py") for w in words):
            pytest_classes.append("authoritative-equivalent")
        elif _is_pytest(words):
            pytest_classes.append(_pytest_class(words, own_files))
    if pytest_classes:
        return "test", pytest_classes
    lowered = (command or "").lower()
    if any(marker in lowered for marker in _LINT_MARKERS):
        return "lint", []
    if segments:
        program, sub = _program(segments[0])
        if program in _READ_PROGRAMS or (program in ("git", "git.exe") and sub in _READ_GIT):
            return "read/search", []
    return "other", []


def _profile_lines(text: str) -> dict:
    profile = _empty_profile("complete")
    uses = []  # (when, tool name, input) in transcript order
    results = {}  # tool_use_id -> when
    first_when = last_when = None
    for raw in text.splitlines():
        if not raw.strip():
            continue
        try:
            entry = json.loads(raw)
        except ValueError:
            profile["unparsedLines"] += 1
            continue
        if not isinstance(entry, dict):
            profile["unparsedLines"] += 1
            continue
        when = _when(entry.get("timestamp"))
        if when is not None:
            first_when = first_when or when
            last_when = when
        content = (entry.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                uses.append((when, block.get("id"), block.get("name"), block.get("input") or {}))
            elif block.get("type") == "tool_result" and when is not None:
                results.setdefault(block.get("tool_use_id"), when)

    own_files: set[str] = set()
    phase = "pre-write"
    for when, use_id, name, inp in uses:
        pytest_classes: list[str] = []
        if name in _WRITE_TOOLS:
            cls = "write/edit"
            if phase == "pre-write":
                phase = "post-write"
                if when is not None and first_when is not None:
                    profile["firstWriteSec"] = round((when - first_when).total_seconds(), 3)
            path = inp.get("file_path") or inp.get("notebook_path") or ""
            if path:
                own_files.add(str(path).replace("\\", "/").lower())
        elif name in _READ_TOOLS:
            cls = "read/search"
        elif name in _SHELL_TOOLS:
            cls, pytest_classes = _shell_class(str(inp.get("command") or ""), own_files)
        else:
            cls = "other"
        profile["calls"][cls] += 1
        profile["phases"][phase][cls] += 1
        background = bool(inp.get("run_in_background"))
        if background:
            profile["background"]["runs"] += 1
        blocking = 0.0
        if not background and when is not None and use_id in results:
            blocking = max(0.0, (results[use_id] - when).total_seconds())
        for pytest_class in pytest_classes:
            slot = profile["pytest"][pytest_class]
            slot["runs"] += 1
            slot["blockingSec"] = round(slot["blockingSec"] + blocking / len(pytest_classes), 3)
    if first_when is not None and last_when is not None:
        profile["spanSec"] = round((last_when - first_when).total_seconds(), 3)
    return profile


def profile_agent(transcript_jsonl) -> dict:
    """The deterministic profile of one agent transcript. Never raises: an
    unreadable transcript is ``status: missing`` with a warning (Y14)."""
    try:
        text = Path(transcript_jsonl).read_text(encoding="utf-8", errors="replace")
        profile = _profile_lines(text)
        validate_agent_profile(profile)
        return profile
    except Exception as exc:  # a collector never breaks anything
        _warn(_reason(exc))
        return _empty_profile("missing")


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise ProfileError(message)


def _exact(obj, keys, where: str) -> None:
    _check(isinstance(obj, dict), f"{where} must be an object")
    _check(set(obj) == set(keys), f"{where} keys {sorted(obj)} != {sorted(keys)}")


def _nonneg_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _nonneg_num(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def validate_agent_profile(profile, *, role_key: str | None = None, roles=()) -> None:
    """Fail (`ProfileError`) unless ``profile`` is exactly the closed profile
    schema — optionally with one extra ``role_key`` whose value is in ``roles``."""
    keys = _PROFILE_KEYS + ((role_key,) if role_key else ())
    _exact(profile, keys, "profile")
    if role_key:
        _check(profile[role_key] in roles, f"{role_key} {profile[role_key]!r} not in {roles}")
    _check(profile["v"] == PROFILE_VERSION, "profile v")
    _check(profile["status"] in STATUSES, f"status {profile['status']!r}")
    _exact(profile["calls"], CALL_CLASSES, "calls")
    _check(all(_nonneg_int(v) for v in profile["calls"].values()), "calls counts")
    _exact(profile["phases"], PHASES, "phases")
    for phase in PHASES:
        _exact(profile["phases"][phase], CALL_CLASSES, f"phases.{phase}")
        _check(all(_nonneg_int(v) for v in profile["phases"][phase].values()), "phase counts")
    _check(profile["firstWriteSec"] is None or _nonneg_num(profile["firstWriteSec"]), "firstWrite")
    _exact(profile["pytest"], PYTEST_CLASSES, "pytest")
    for cls in PYTEST_CLASSES:
        slot = profile["pytest"][cls]
        _exact(slot, ("runs", "blockingSec"), f"pytest.{cls}")
        _check(_nonneg_int(slot["runs"]) and _nonneg_num(slot["blockingSec"]), f"pytest.{cls}")
    _exact(profile["background"], ("runs",), "background")
    _check(_nonneg_int(profile["background"]["runs"]), "background.runs")
    _check(_nonneg_num(profile["spanSec"]), "spanSec")
    _check(_nonneg_int(profile["unparsedLines"]), "unparsedLines")


#: The implementation agent's reported context gaps (#710 A8, Y2): where it had
#: to broaden discovery beyond the prepared context. Recorded, never a gate.
CONTEXT_GAPS_KEY = "contextGaps"
CONTEXT_GAP_FIELDS = ("target", "reason")
_CONTEXT_GAP_TARGET_CHARS = 300
_CONTEXT_GAP_REASON_CHARS = 500


def validate_context_gaps(gaps) -> None:
    """``[{"target": <path or query>, "reason"}]``, each a bounded non-empty string."""
    _check(isinstance(gaps, list), "contextGaps must be a list")
    for gap in gaps:
        _exact(gap, CONTEXT_GAP_FIELDS, "contextGaps entry")
        for key, limit in (
            ("target", _CONTEXT_GAP_TARGET_CHARS),
            ("reason", _CONTEXT_GAP_REASON_CHARS),
        ):
            value = gap[key]
            _check(
                isinstance(value, str) and value.strip() != "" and len(value) <= limit,
                f"contextGaps {key} must be a non-empty string of at most {limit} characters",
            )


def validate_agent_entry(entry) -> None:
    """One ``agents`` entry of a validation telemetry sidecar: an agent profile
    with its role, and optionally the implementation agent's ``contextGaps``."""
    if isinstance(entry, dict) and CONTEXT_GAPS_KEY in entry:
        validate_context_gaps(entry[CONTEXT_GAPS_KEY])
        entry = {k: v for k, v in entry.items() if k != CONTEXT_GAPS_KEY}
    validate_agent_profile(entry, role_key="role", roles=AGENT_ROLES)


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def reviews_path(repo_root, feature) -> Path:
    return Path(repo_root) / _FEATURE_DOCS_DIR / str(feature) / "telemetry" / "reviews.json"


def append_review_profile(repo_root, feature, task_key: str, role: str, profile) -> str:
    """Append a reviewer or correction profile to
    ``Docs/features/<id>/telemetry/reviews.json`` (written by Verify, after R).
    An unknown role is a caller error (`ValueError`); any I/O failure is a
    warning and ``missing``."""
    if role not in REVIEW_ROLES:
        raise ValueError(f"review role {role!r} is outside {REVIEW_ROLES}")
    try:
        path = reviews_path(repo_root, feature)
        doc = _read_json(path) if path.is_file() else {"v": PROFILE_VERSION, "reviews": []}
        _exact(doc, ("v", "reviews"), "reviews.json")
        entry = {"taskKey": str(task_key), "role": role, **profile}
        validate_agent_profile(
            {k: v for k, v in entry.items() if k != "taskKey"}, role_key="role", roles=REVIEW_ROLES
        )
        doc["reviews"].append(entry)
        _write_json(path, doc)
        return profile["status"]
    except Exception as exc:
        _warn(_reason(exc))
        return "missing"


# ---------------------------------------------------------------------------
# GitHub Actions — GET only
# ---------------------------------------------------------------------------

#: The heavy jobs, by the A11a job identity `(workflow path, job name)`, derived
#: from their one authority `dia_gh.REQUIRED_CI_JOBS` (C9). Every other job is
#: cheap. Descriptive telemetry only — `dia_gh` owns release.
HEAVY_CI_JOBS = frozenset(
    (path, job)
    for (_name, path), (_required, heavy) in dia_gh.REQUIRED_CI_JOBS.items()
    for job in heavy
)
#: The step that executes the broad `pyproject.toml` corpus in either job.
BROAD_SUITE_STEPS = ("Run tests with coverage",)
CI_MODES = ("heavy", "economy", "noop")
_MODE_ORDER = ("heavy", "economy", "noop", "unmarked")
_SETUP_STEP = re.compile(r"^(set ?up|checkout|install|cache|post |complete job)", re.I)
_TEST_STEP = re.compile(r"(pytest|^run tests)", re.I)
_MAX_RUN_PAGES = 20
_HEAD_KEYS = (
    "head",
    "firstRunAt",
    "mode",
    "runs",
    "cancelledRuns",
    "heavySec",
    "cheapSec",
    "setupSec",
    "testSec",
    "broadSuiteRuns",
)
_CI_TOTAL_KEYS = (
    "heads",
    "runs",
    "heavySec",
    "cheapSec",
    "setupSec",
    "testSec",
    "runnerMin",
    "duplicateSuites",
    "cancellations",
    "supersededMin",
)


def _default_client():
    import dia_gh

    return dia_gh.DiaGh.from_config()


def _get(client, endpoint: str):
    return client.gh_json("api", "--method", "GET", endpoint)


def _seconds(start, end) -> float:
    a, b = _when(start), _when(end)
    if a is None or b is None:
        return 0.0
    return max(0.0, (b - a).total_seconds())


def _empty_ci(pr: int, status: str) -> dict:
    return {
        "v": PROFILE_VERSION,
        "status": status,
        "pr": int(pr),
        "heads": [],
        "totals": {key: 0 if key in ("heads", "runs") else 0.0 for key in _CI_TOTAL_KEYS},
    }


def _collect(pr: int, client) -> dict:
    repo = client.repository
    pull = _get(client, f"repos/{repo}/pulls/{pr}")
    branch = quote(str(pull["head"]["ref"]), safe="")
    runs = []
    for page in range(1, _MAX_RUN_PAGES + 1):
        query = f"branch={branch}&event=pull_request&per_page=100&page={page}"
        listing = _get(client, f"repos/{repo}/actions/runs?{query}")
        batch = listing.get("workflow_runs") or []
        runs.extend(batch)
        if len(batch) < 100:
            break
    runs = [
        r
        for r in runs
        if r.get("event") == "pull_request"
        and (not r.get("pull_requests") or any(p.get("number") == pr for p in r["pull_requests"]))
    ]
    runs.sort(key=lambda r: (r.get("created_at") or "", r.get("id") or 0))

    heads: dict[str, dict] = {}
    job_windows: dict[str, list] = {}
    for run in runs:
        head = run.get("head_sha") or ""
        slot = heads.setdefault(
            head,
            {
                "head": head,
                "firstRunAt": run.get("created_at") or "",
                "modes": set(),
                "runs": 0,
                "cancelledRuns": 0,
                "heavySec": 0.0,
                "cheapSec": 0.0,
                "setupSec": 0.0,
                "testSec": 0.0,
                "broadSuiteRuns": 0,
            },
        )
        slot["runs"] += 1
        if run.get("conclusion") == "cancelled":
            slot["cancelledRuns"] += 1
        attempt = run.get("run_attempt") or 1
        endpoint = f"repos/{repo}/actions/runs/{run['id']}/attempts/{attempt}/jobs"
        jobs = _get(client, f"{endpoint}?per_page=100")
        for job in jobs.get("jobs") or []:
            duration = _seconds(job.get("started_at"), job.get("completed_at"))
            identity = (run.get("path"), job.get("name"))
            key = "heavySec" if identity in HEAVY_CI_JOBS else "cheapSec"
            slot[key] += duration
            window = (job.get("started_at"), job.get("completed_at"))
            job_windows.setdefault(head, []).append(window)
            for step in job.get("steps") or []:
                name = step.get("name") or ""
                step_sec = _seconds(step.get("started_at"), step.get("completed_at"))
                if name.startswith("CI mode: ") and step.get("conclusion") == "success":
                    mode = name[len("CI mode: ") :]
                    if mode in CI_MODES:
                        slot["modes"].add(mode)
                if _SETUP_STEP.match(name) or "install" in name.lower():
                    slot["setupSec"] += step_sec
                elif _TEST_STEP.search(name):
                    slot["testSec"] += step_sec
                if name in BROAD_SUITE_STEPS and step.get("conclusion") in ("success", "failure"):
                    slot["broadSuiteRuns"] += 1

    ordered = sorted(heads.values(), key=lambda h: (h["firstRunAt"], h["head"]))
    superseded = 0.0
    for index, slot in enumerate(ordered[:-1]):
        cutoff = _when(ordered[index + 1]["firstRunAt"])
        for start, end in job_windows.get(slot["head"], []):
            a, b = _when(start), _when(end)
            if cutoff is None or a is None or b is None or b <= cutoff:
                continue
            superseded += (b - max(a, cutoff)).total_seconds()

    out_heads = []
    for slot in ordered:
        mode = next(m for m in _MODE_ORDER if m in slot["modes"] or m == "unmarked")
        out_heads.append(
            {
                "head": slot["head"],
                "firstRunAt": slot["firstRunAt"],
                "mode": mode,
                "runs": slot["runs"],
                "cancelledRuns": slot["cancelledRuns"],
                "heavySec": round(slot["heavySec"], 3),
                "cheapSec": round(slot["cheapSec"], 3),
                "setupSec": round(slot["setupSec"], 3),
                "testSec": round(slot["testSec"], 3),
                "broadSuiteRuns": slot["broadSuiteRuns"],
            }
        )
    heavy = sum(h["heavySec"] for h in out_heads)
    cheap = sum(h["cheapSec"] for h in out_heads)
    return {
        "v": PROFILE_VERSION,
        "status": "complete",
        "pr": int(pr),
        "heads": out_heads,
        "totals": {
            "heads": len(out_heads),
            "runs": sum(h["runs"] for h in out_heads),
            "heavySec": round(heavy, 3),
            "cheapSec": round(cheap, 3),
            "setupSec": round(sum(h["setupSec"] for h in out_heads), 3),
            "testSec": round(sum(h["testSec"] for h in out_heads), 3),
            "runnerMin": round((heavy + cheap) / 60.0, 3),
            "duplicateSuites": sum(max(0, h["broadSuiteRuns"] - 1) for h in out_heads),
            "cancellations": sum(h["cancelledRuns"] for h in out_heads),
            "supersededMin": round(superseded / 60.0, 3),
        },
    }


def collect_ci(pr, *, client=None) -> dict:
    """The CI cost profile of PR ``pr`` from its Actions runs and jobs, read
    with GET only. Never raises: any failure is ``status: missing`` with a
    warning (Y14)."""
    try:
        doc = _collect(int(pr), client if client is not None else _default_client())
        validate_ci_profile(doc)
        return doc
    except Exception as exc:
        _warn(_reason(exc))
        return _empty_ci(int(pr), "missing")


def validate_ci_profile(doc) -> None:
    _exact(doc, ("v", "status", "pr", "heads", "totals"), "ci profile")
    _check(doc["v"] == PROFILE_VERSION and doc["status"] in STATUSES, "ci profile v/status")
    _check(_nonneg_int(doc["pr"]), "pr")
    _check(isinstance(doc["heads"], list), "heads")
    for head in doc["heads"]:
        _exact(head, _HEAD_KEYS, "head")
        _check(head["mode"] in _MODE_ORDER, f"mode {head['mode']!r}")
    _exact(doc["totals"], _CI_TOTAL_KEYS, "totals")
    _check(all(_nonneg_num(v) for v in doc["totals"].values()), "totals")


def ci_path(repo_root, feature, pr) -> Path:
    base = Path(repo_root) / _FEATURE_DOCS_DIR / str(feature) / "telemetry"
    return base / "ci" / f"pr-{pr}.json"


def write_ci_profile(repo_root, feature, doc) -> str:
    """Write ``telemetry/ci/pr-<n>.json``; a failure is a warning, never raised."""
    try:
        _write_json(ci_path(repo_root, feature, doc["pr"]), doc)
        return doc["status"]
    except Exception as exc:
        _warn(_reason(exc))
        return "missing"


# Ledger (#777 T1): read by no decision; unreadable figures are "unavailable" (no secrets, inv#24)
UNAVAILABLE = "unavailable"
_FIGURES = "pushes runnerMin categoryMin productionChanges perChangeMin".split()
LEDGER_CATEGORIES = ("root corpus", "per-service (A4)", "always set (A4)", "CI Gate")
LEDGER_CATEGORIES += ("lint/semgrep", "other")
_REQUIRED_CI = dia_config.section("required_ci", {})
_CATEGORY_PREFIXES = tuple(_REQUIRED_CI.get("ledger_category_prefixes", ()))  # in order
_TASK_MERGE = re.compile(r"^merge: integrate (T\d+[a-z]* )?#\d+")
def _doc_path_regex(spec: dict) -> re.Pattern:
    """``^(<doc prefixes>|<doc filenames>$|(?!<code prefixes>).*[.]md$)`` from the config."""
    alts = [re.escape(p) for p in spec.get("prefixes", ())]
    alts += [re.escape(name) + "$" for name in spec.get("filenames", ())]
    code = [re.escape(p) for p in spec.get("markdown_code_prefixes", ())]
    alts.append((f"(?!{'|'.join(code)})" if code else "") + r".*\.md$")
    return re.compile("^(" + "|".join(alts) + ")")


_FEATURE_DOCS_DIR = dia_config.feature_docs_dir()
_DOC_PATH = _doc_path_regex(_REQUIRED_CI.get("doc_path", {}))
_MARK = ("<!-- dia-profile ledger -->", "<!-- /dia-profile ledger -->\n")
_HAND_TABLE = "| UTC time | kind | role | duration | note |\n|---|---|---|---|---|\n"


def _pages(client, endpoint: str, key=None) -> list:
    items: list = []
    for page in range(1, _MAX_RUN_PAGES + 1):
        batch = _get(client, f"{endpoint}per_page=100&page={page}")
        batch = batch[key] if key else batch
        items += batch
        if len(batch) < 100:
            return items
    return items


def ledger(feature, pr, *, client=None, repo_root=None) -> dict:
    """Refresh the machine section of ``Docs/features/<feature>/ledger.md`` (GET only)."""
    doc = {"feature": int(feature), "pr": int(pr), **dict.fromkeys(_FIGURES, UNAVAILABLE)}
    try:  # Actions: every run on the head branch, pull_request and push alike
        client = client if client is not None else _default_client()
        repo = client.repository
        ref = quote(str(_get(client, f"repos/{repo}/pulls/{pr}")["head"]["ref"]), safe="")
        runs = _pages(client, f"repos/{repo}/actions/runs?branch={ref}&", "workflow_runs")
        minutes, spans = dict.fromkeys(LEDGER_CATEGORIES, 0.0), {}
        for run in runs:
            jobs = f"repos/{repo}/actions/runs/{run['id']}/attempts/{run.get('run_attempt') or 1}"
            for job in _get(client, f"{jobs}/jobs?per_page=100")["jobs"]:
                a, b = _when(job["started_at"]), _when(job["completed_at"])
                pairs = zip(_CATEGORY_PREFIXES, LEDGER_CATEGORIES[:5], strict=True)
                cat = next((c for p, c in pairs if job["name"].startswith(p)), "other")
                minutes[cat] += (b - a).total_seconds() / 60.0
                span = spans.setdefault(run["head_sha"], [a, b])
                span[:] = min(span[0], a), max(span[1], b)
        ordered = sorted(spans.items(), key=lambda item: item[1][0])
        doc["pushes"] = [{"head": h, "wallSec": (b - a).total_seconds()} for h, (a, b) in ordered]
        doc["runnerMin"] = round(sum(minutes.values()), 3)
        doc["categoryMin"] = {cat: round(value, 3) for cat, value in minutes.items()}
    except Exception as exc:
        _warn(_reason(exc))
    try:  # integrated tasks (not base syncs) that change a non-documentation path
        changes = 0
        for item in _pages(client, f"repos/{repo}/pulls/{pr}/commits?"):
            if _TASK_MERGE.match(item["commit"]["message"]):
                base = item["parents"][0]["sha"]
                files = _get(client, f"repos/{repo}/compare/{base}...{item['sha']}")["files"]
                changes += any(not _DOC_PATH.match(f["filename"]) for f in files)
        doc["productionChanges"] = changes
        doc["perChangeMin"] = round(doc["runnerMin"] / changes, 3) if changes else UNAVAILABLE
    except Exception as exc:
        _warn(_reason(exc))
    try:  # replace (or insert before the hand table) the one machine section
        path = Path(repo_root or ROOT) / _FEATURE_DOCS_DIR / str(feature) / "ledger.md"
        text = path.read_text(encoding="utf-8") if path.is_file() else f"# Ledger — #{feature}\n"
        text = text if "| UTC time" in text else text.rstrip("\n") + "\n\n" + _HAND_TABLE
        if _MARK[0] not in text:
            text = text.replace("| UTC time", f"{_MARK[0]}{_MARK[1]}\n| UTC time", 1)
        head, _, rest = text.partition(_MARK[0])
        body = f"{_MARK[0]}\n```json\n{json.dumps(doc, indent=1)}\n```\n{_MARK[1]}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(head + body + rest.partition(_MARK[1])[2], encoding="utf-8")
    except Exception as exc:
        _warn(_reason(exc))
    return doc


# ---------------------------------------------------------------------------
# CLI — always exits 0 (a collector never changes an exit status)
# ---------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Non-authoritative telemetry collectors (A14).")
    sub = parser.add_subparsers(dest="command", required=True)
    review = sub.add_parser("review", help="Profile a reviewer/correction transcript.")
    review.add_argument("--transcript", required=True)
    review.add_argument("--feature", required=True)
    review.add_argument("--task", required=True)
    review.add_argument("--role", required=True, choices=REVIEW_ROLES)
    review.add_argument("--repo-root", default=None)
    ci = sub.add_parser("ci", help="Collect a PR's GitHub Actions costs (GET only).")
    ci.add_argument("--pr", required=True, type=int)
    ci.add_argument("--feature", required=True)
    ci.add_argument("--repo-root", default=None)
    led = sub.add_parser("ledger", help="Refresh Docs/features/<N>/ledger.md (#777 T1).")
    led.add_argument("--feature", required=True, type=int)
    led.add_argument("--pr", required=True, type=int)
    led.add_argument("--repo-root", default=None)
    return parser


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "review":
            root = Path(args.repo_root) if args.repo_root else ROOT
            profile = profile_agent(args.transcript)
            status = append_review_profile(root, args.feature, args.task, args.role, profile)
        elif args.command == "ledger":
            status = ledger(args.feature, args.pr, repo_root=args.repo_root)["runnerMin"]
        else:
            root = Path(args.repo_root) if args.repo_root else ROOT
            status = write_ci_profile(root, args.feature, collect_ci(args.pr))
        print(f"dia-profile: {args.command} telemetry {status}")
    except Exception as exc:
        _warn(_reason(exc))
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
