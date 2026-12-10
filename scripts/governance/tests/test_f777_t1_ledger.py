"""#777 T1 (PRD L1-L4; Tech Spec § Design T1) — the measurement ledger in `dia_profile`.

`dia_profile.ledger(feature, pr, *, client=None, repo_root=None)`
refreshes ONE machine-written section of ``Docs/features/<N>/ledger.md`` and
returns the figures it wrote:

* ``pushes`` — CI wall time per push: per head SHA, first job start to last job
  end, over every Actions run on the PR's head branch (pull_request AND push
  runs, so the A4 push workflow is measured);
* ``runnerMin`` — the sum of every job's duration on that branch, in minutes;
* ``categoryMin`` — the same minutes by the fixed job-name category map
  (root corpus, per-service (A4), always set (A4), CI Gate, lint/semgrep, other);
* ``productionChanges`` / ``perChangeMin`` — the Feature total divided by the
  number of integrated tasks (``merge: integrate #<task> …`` /
  ``merge: integrate T<k> #<task> …`` merges; a base sync is not a task) whose
  changes touch a non-documentation path.

#798 deleted the A6 selection shadow, so the ledger has no shadow-miss figure and
never downloads an ``a4-selection`` artifact (#798 Verify r1, review #802 F3).

Every figure that cannot be read is the explicit string ``unavailable`` — never
an exception and never a partial (fabricated) value. The rest of ``ledger.md`` is
the coordinator's hand-appended table (UTC time, kind, role, duration, note),
which a refresh never touches. Nothing decides on the ledger (L3, inv#74) and it
records no secret (inv#24).

The fixture is SYNTHETIC (see its ``description``); every expected number below
is derived by hand from the fixture's design, not from running the code. No
test touches the network: `FrozenGitHub` serves the frozen REST responses and
refuses anything but a GET.
"""

from __future__ import annotations

import copy
import importlib
import inspect
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "f777" / "ledger" / "actions.json"
sys.path.insert(0, str(GOV_DIR))

FEATURE, PR = 900, 7
HEAD_A, HEAD_B = "a" * 40, "b" * 40
UNAVAILABLE = "unavailable"
CATEGORIES = (
    "root corpus",
    "per-service (A4)",
    "always set (A4)",
    "CI Gate",
    "lint/semgrep",
    "other",
)
LEDGER_FIELDS = {
    "feature",
    "pr",
    "pushes",
    "runnerMin",
    "categoryMin",
    "productionChanges",
    "perChangeMin",
}
ACTIONS_FIELDS = ("pushes", "runnerMin", "categoryMin", "perChangeMin")
HAND_HEADER = re.compile(
    r"^\|\s*UTC time\s*\|\s*kind\s*\|\s*role\s*\|\s*duration\s*\|\s*note\s*\|\s*$",
    re.I | re.M,
)


def _profile():
    return importlib.import_module("dia_profile")


def _ledger_fn():
    dp = _profile()
    assert hasattr(dp, "ledger"), (
        "dia_profile.ledger does not exist — the pilot has no CI wall-time or runner-minute "
        "measure (#777 PRD L1)"
    )
    return dp.ledger


def _fixture(*, drop_a4=False, doc_only=False) -> dict:
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if drop_a4:
        doc["runs"] = [r for r in doc["runs"] if not r["path"].endswith("push-ci.yml")]
    if doc_only:
        for commit in doc["commits"]:
            commit["files"] = [f"Docs/features/900/notes-{commit['sha'][:4]}.md"]
    return doc


class FrozenGitHub:
    """A stand-in for `dia_gh.DiaGh`: serves the frozen REST responses by
    endpoint shape, records every call, and refuses anything but a GET."""

    def __init__(self, fixture: dict, *, fail: bool = False, fail_paths=()):
        self.repository = fixture["repository"]
        self._fx = fixture
        self._fail = fail
        self._fail_paths = tuple(fail_paths)
        self.calls: list[tuple] = []

    def gh_json(self, *args):
        self.calls.append(args)
        if self._fail:
            raise RuntimeError("github API unavailable")
        assert args[:3] == ("api", "--method", "GET"), f"non-GET call {args}"
        assert len(args) == 4, f"unexpected extra arguments {args}"
        endpoint = args[3]
        if any(p in endpoint for p in self._fail_paths):
            raise RuntimeError(f"github API error for {endpoint}")
        return copy.deepcopy(self._route(endpoint))

    @staticmethod
    def _page(items, query):
        per_page = int(query.get("per_page", 30))
        page = int(query.get("page", 1))
        return items[(page - 1) * per_page : page * per_page]

    def _commit(self, sha):
        return next((c for c in self._fx["commits"] if c["sha"] == sha), None)

    @staticmethod
    def _commit_view(c):
        return {
            "sha": c["sha"],
            "commit": {
                "message": c["message"],
                "author": {"name": "Fixture Author", "email": "fixture-author@example.invalid"},
            },
            "author": {"login": "fixture-user"},
            "parents": [{"sha": p} for p in c["parents"]],
        }

    def _route(self, endpoint: str):
        path, _, raw_query = endpoint.partition("?")
        query = {k: unquote(v[0]) for k, v in parse_qs(raw_query).items()}
        prefix = f"repos/{self.repository}/"
        assert path.startswith(prefix), f"unexpected endpoint {endpoint}"
        rest = path[len(prefix) :]
        if rest == f"pulls/{PR}":
            return self._fx["pull"]
        if rest == f"pulls/{PR}/commits":
            return self._page([self._commit_view(c) for c in self._fx["commits"]], query)
        match = re.fullmatch(r"commits/([0-9a-f]{40})", rest)
        if match and self._commit(match.group(1)):
            c = self._commit(match.group(1))
            files = [{"filename": f, "status": "modified"} for f in c["files"]]
            return {**self._commit_view(c), "files": files}
        match = re.fullmatch(r"compare/([0-9a-f]{40})\.\.\.([0-9a-f]{40})", rest)
        if match and self._commit(match.group(2)):
            c = self._commit(match.group(2))
            assert match.group(1) == c["parents"][0], f"compare base is not the first parent {rest}"
            return {"files": [{"filename": f, "status": "modified"} for f in c["files"]]}
        if rest == "actions/runs":
            runs = [
                r
                for r in self._fx["runs"]
                if r["head_branch"] == query.get("branch", r["head_branch"])
                and r["event"] == query.get("event", r["event"])
                and r["head_sha"] == query.get("head_sha", r["head_sha"])
            ]
            return {"total_count": len(runs), "workflow_runs": self._page(runs, query)}
        match = re.fullmatch(r"actions/runs/(\d+)(?:/attempts/\d+)?/jobs", rest)
        if match and match.group(1) in self._fx["jobs"]:
            jobs = self._fx["jobs"][match.group(1)]
            return {"total_count": len(jobs), "jobs": jobs}
        match = re.fullmatch(r"actions/runs/(\d+)/artifacts", rest)
        if match:
            present = match.group(1) in self._fx["selections"]
            artifacts = [{"id": 1, "name": "a4-selection", "expired": False}] if present else []
            return {"total_count": len(artifacts), "artifacts": artifacts}
        match = re.fullmatch(r"actions/runs/(\d+)", rest)
        if match:
            return next(r for r in self._fx["runs"] if str(r["id"]) == match.group(1))
        raise AssertionError(f"unexpected endpoint {endpoint}")


def _run(tmp_path, fixture=None, **kwargs):
    fixture = fixture if fixture is not None else _fixture()
    client = kwargs.pop("client", None) or FrozenGitHub(fixture)
    doc = _ledger_fn()(FEATURE, PR, client=client, repo_root=tmp_path)
    return doc, client, None


def _ledger_md(tmp_path) -> Path:
    return tmp_path / "Docs" / "features" / str(FEATURE) / "ledger.md"


# ---------------------------------------------------------------------------
# AC2 — correct values over recorded Actions JSON (no network)
# ---------------------------------------------------------------------------


def test_ac2_per_push_wall_time_is_first_job_start_to_last_job_end_per_head(tmp_path):
    doc, client, _ = _run(tmp_path)
    # Head A: 09:59:50 (Push select) .. 10:15:40 (coverage); head B: 11:00:00 .. 11:05:10.
    # The feature/other run is a different branch and is never counted.
    assert doc["pushes"] == [
        {"head": HEAD_A, "wallSec": 950.0},
        {"head": HEAD_B, "wallSec": 310.0},
    ]
    assert all(call[:3] == ("api", "--method", "GET") for call in client.calls)


def test_ac2_runner_minutes_in_total_and_by_the_fixed_category_map(tmp_path):
    doc, _, _ = _run(tmp_path)
    # 2580 s at head A + 360 s at head B = 2940 s, pull_request AND push runs,
    # the cancelled A4 run's 60 s included (it consumed the runner).
    assert doc["runnerMin"] == 49.0
    categories = doc["categoryMin"]
    assert set(categories) == set(CATEGORIES)
    assert categories["CI Gate"] == 10.0
    assert categories["root corpus"] == 15.0  # Coverage ratchet
    assert categories["lint/semgrep"] == 2.0  # Semgrep
    assert categories["per-service (A4)"] >= 5.0  # Per-service suites
    # Push select/suites (15 min), K4 (5 min) and CI mode + doc gates (2 min) share the rest.
    rest = categories["per-service (A4)"] + categories["always set (A4)"] + categories["other"]
    assert rest == pytest.approx(22.0, abs=0.01)
    assert categories["other"] >= 2.0
    assert sum(categories.values()) == pytest.approx(49.0, abs=0.01)
    again, _, _ = _run(tmp_path)
    assert json.dumps(again, sort_keys=True) == json.dumps(doc, sort_keys=True)


def test_ac2_runner_minutes_per_merged_production_change(tmp_path):
    doc, _, _ = _run(tmp_path)
    # Integrations: #901 (scripts/governance, production), #902 (Docs + skills only),
    # T3 #903 (services/, production). The base sync and the direct Verify commit
    # are not integrated tasks. 49.0 / 2 = 24.5.
    assert doc["productionChanges"] == 2
    assert doc["perChangeMin"] == 24.5


def test_798_the_ledger_has_no_shadow_miss_figure_and_never_fetches_the_shadow(tmp_path):
    # #798 deleted the A6 shadow: no figure reads it and no a4-selection download remains.
    dp = _profile()
    assert "download" not in inspect.signature(dp.ledger).parameters
    assert not hasattr(dp, "_download_selection")
    source = Path(dp.__file__).read_text(encoding="utf-8")
    for dangling in ("shadowMisses", '["shadow"]', "a4-selection"):
        assert dangling not in source, f"dia_profile still reads the deleted shadow: {dangling}"
    doc, _, _ = _run(tmp_path)
    assert "shadowMisses" not in doc
    assert "shadowMisses" not in _ledger_md(tmp_path).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# AC3 — an unreadable figure is ``unavailable``: never an exception, never invented
# ---------------------------------------------------------------------------


def test_ac3_a_failing_actions_api_yields_unavailable_never_an_exception(tmp_path):
    fixture = _fixture()
    doc, _, _ = _run(tmp_path, fixture, client=FrozenGitHub(fixture, fail=True))
    assert (doc["feature"], doc["pr"]) == (FEATURE, PR)
    for field in LEDGER_FIELDS - {"feature", "pr"}:
        assert doc[field] == UNAVAILABLE, f"{field} = {doc[field]!r} after an API failure"
    assert UNAVAILABLE in _ledger_md(tmp_path).read_text(encoding="utf-8")


def test_ac3_one_unreadable_job_listing_is_unavailable_not_a_partial_sum(tmp_path):
    fixture = _fixture()
    client = FrozenGitHub(fixture, fail_paths=("actions/runs/201/",))
    doc, _, _ = _run(tmp_path, fixture, client=client)
    for field in ACTIONS_FIELDS:
        assert doc[field] == UNAVAILABLE, f"{field} = {doc[field]!r} is a partial figure"
    assert doc["productionChanges"] == 2


def test_ac3_unreadable_commits_or_no_production_change_leave_per_change_unavailable(tmp_path):
    fixture = _fixture()
    client = FrozenGitHub(fixture, fail_paths=(f"pulls/{PR}/commits",))
    doc, _, _ = _run(tmp_path, fixture, client=client)
    assert (doc["productionChanges"], doc["perChangeMin"]) == (UNAVAILABLE, UNAVAILABLE)
    assert doc["runnerMin"] == 49.0
    doc_only, _, _ = _run(tmp_path, _fixture(doc_only=True))
    assert doc_only["productionChanges"] == 0
    assert doc_only["perChangeMin"] == UNAVAILABLE  # never a division by zero


# ---------------------------------------------------------------------------
# AC4 — the field set is closed and records no secret, token or DSN (inv#24)
# ---------------------------------------------------------------------------


def _keys(value, out):
    if isinstance(value, dict):
        for key, item in value.items():
            out.add(key)
            _keys(item, out)
    elif isinstance(value, list):
        for item in value:
            _keys(item, out)
    return out


def test_ac4_the_output_field_set_is_closed_and_records_no_secret(tmp_path):
    doc, _, _ = _run(tmp_path)
    assert set(doc) == LEDGER_FIELDS
    assert all(set(push) == {"head", "wallSec"} for push in doc["pushes"])
    assert set(doc["categoryMin"]) == set(CATEGORIES)
    banned = re.compile(r"token|secret|password|passwd|dsn|email|login|actor|env", re.I)
    assert not [k for k in _keys(doc, set()) if banned.search(k)]
    written = _ledger_md(tmp_path).read_text(encoding="utf-8")
    for text in (json.dumps(doc), written):
        for leak in (
            "ghs_fixtureplaceholder",
            "GH_TOKEN",
            "postgresql://",
            "fixture_pw",
            "fixture-author@example.invalid",
            "fixture-user",
            "Fixture Author",
            "fixture pull request title",
            "fixture-runner-host",
        ):
            assert leak not in text, f"the ledger recorded {leak!r}"


# ---------------------------------------------------------------------------
# L3 — one machine section refreshed in place; the hand table is never touched
# ---------------------------------------------------------------------------

HAND_LEDGER = (
    "# Ledger — #900\n"
    "\n"
    "| UTC time | kind | role | duration | note |\n"
    "|---|---|---|---|---|\n"
    "| 2026-10-07T10:00Z | agent pass | implementer | 12m | T1 RED |\n"
    "| 2026-10-07T11:00Z | stop | PO | 45m | waiting on the cap decision |\n"
)


def test_l3_the_machine_section_refreshes_in_place_and_keeps_the_hand_table(tmp_path):
    path = _ledger_md(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(HAND_LEDGER, encoding="utf-8")
    fixture = _fixture()
    _run(tmp_path, fixture, client=FrozenGitHub(fixture, fail=True))
    _run(tmp_path)
    first = path.read_text(encoding="utf-8")
    _run(tmp_path)
    assert path.read_text(encoding="utf-8") == first, "a refresh is not idempotent"
    assert first.startswith("# Ledger — #900\n")
    assert len(HAND_HEADER.findall(first)) == 1
    for row in HAND_LEDGER.splitlines()[4:]:
        assert first.count(row) == 1, f"hand row lost or duplicated: {row}"
    assert UNAVAILABLE not in first, "the stale section was appended, not replaced"
    for figure in ("950", "310", "24.5"):
        assert figure in first, f"{figure} missing from the machine section"
    last = [line for line in first.splitlines() if line.strip()][-1]
    assert last.startswith("|"), "the hand table must stay last so the coordinator can append"


def test_l3_a_new_ledger_gets_the_machine_section_and_the_hand_table_header(tmp_path):
    _run(tmp_path)
    text = _ledger_md(tmp_path).read_text(encoding="utf-8")
    assert len(HAND_HEADER.findall(text)) == 1
    assert "24.5" in text


def test_the_cli_ledger_command_exits_zero_and_writes_unavailable_on_failure(tmp_path, monkeypatch):
    dp = _profile()
    monkeypatch.setattr(dp, "_default_client", lambda: FrozenGitHub(_fixture(), fail=True))
    argv = ["ledger", "--feature", str(FEATURE), "--pr", str(PR), "--repo-root", str(tmp_path)]
    try:
        code = dp.main(argv)
    except SystemExit as exc:  # argparse refusal: the subcommand does not exist
        pytest.fail(f"`dia_profile.py ledger` is not a command (exit {exc.code})")
    assert code == 0
    assert UNAVAILABLE in _ledger_md(tmp_path).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# AC5 — the ledger is read by no decision; dia_profile stays exempt (inv#74)
# ---------------------------------------------------------------------------

_LEDGER_READ = re.compile(
    r"dia_profile\s*\.\s*ledger\b|from\s+dia_profile\s+import[^\n]*\bledger\b"
    r"|(?<![\w-])ledger\.md\b"
)


def _production_python():
    for base in ("scripts", "shared", "services"):
        for path in (ROOT / base).rglob("*.py"):
            parts = set(path.relative_to(ROOT).parts)
            if parts & {"tests", "node_modules", ".venv", "venv", "__pycache__"}:
                continue
            if path.name.startswith("test_") or path.name == "conftest.py":
                continue
            yield path


# The one non-gating reader beside dia_profile.py: #798 T7 attributes telemetry
# through the ledger (tech spec §10 item 4). It never decides anything: no
# non-telemetry governance module imports it (pinned by
# test_f798_t7_telemetry.py::test_ac7_no_non_telemetry_governance_module_imports_telemetry
# and re-asserted below).
_NON_GATING_LEDGER_READERS = {
    "scripts/governance/dia_telemetry.py",
    "scripts/governance/dia_config.py",  # names the per-Feature folder only; it reads no ledger
}


def test_ac5_no_module_outside_dia_profile_reads_the_ledger_and_it_stays_exempt():
    import dia_ci_mode

    assert "scripts/governance/dia_profile.py" in dia_ci_mode.CI_EXEMPT_PATHS
    offenders = [
        path.relative_to(ROOT).as_posix()
        for path in _production_python()
        if path.name != "dia_profile.py"
        and path.relative_to(ROOT).as_posix() not in _NON_GATING_LEDGER_READERS
        and _LEDGER_READ.search(path.read_text(encoding="utf-8", errors="replace"))
    ]
    assert not offenders, f"modules read the ledger: {offenders}"
    telemetry_import = re.compile(r"^\s*(?:import|from)\s+dia_telemetry\b", re.MULTILINE)
    gov = ROOT / "scripts" / "governance"
    importers = [
        p.name
        for p in gov.glob("*.py")
        if not p.name.startswith("dia_telemetry")
        and telemetry_import.search(p.read_text(encoding="utf-8", errors="replace"))
    ]
    assert not importers, f"a governance module imports the ledger-reading telemetry: {importers}"


# ---------------------------------------------------------------------------
# Scope 3 — one paragraph each in implement and verify
# ---------------------------------------------------------------------------


def _paragraphs(path: Path):
    return re.split(r"\n\s*\n", path.read_text(encoding="utf-8"))


def test_the_skills_tell_the_coordinator_to_append_rows_and_run_the_cli_at_verify():
    implement = [
        p
        for p in _paragraphs(ROOT / "skills" / "implement" / "SKILL.md")
        if "ledger.md" in p and "append" in p.lower()
    ]
    assert implement, "skills/implement/SKILL.md never tells the coordinator to append rows"
    verify = [
        p
        for p in _paragraphs(ROOT / "skills" / "verify" / "SKILL.md")
        if "dia_profile.py ledger" in p and "--feature" in p and "--pr" in p
    ]
    assert verify, "skills/verify/SKILL.md never runs `dia_profile.py ledger` at Verify"
