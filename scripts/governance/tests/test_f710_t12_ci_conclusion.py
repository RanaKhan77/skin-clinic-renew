"""#710 T3 / absorbed T12 (A11a, AR8, AR14; TC-9, TC-12) — `ci_conclusion` run
and attempt selection.

`dia_gh.REQUIRED_CI_JOBS` maps each required workflow `(name, path)` to its
`(required_jobs, heavy_jobs)`. For the live PR head `H`, each workflow is
evaluated independently by the frozen A11a algorithm:

1. candidates: runs at `H` whose path, name and `pull_request` event match;
2. only each run's latest attempt is read;
3. CI/CD runs are proof-bearing unless completed with `CI mode` succeeding on
   the economy or noop marker; every Lint run is proof-bearing;
4. distinct runs are ordered by `(created_at, id)`; the newest is
   authoritative; a missing or unparseable `created_at`, or an order that
   disagrees with `id` order, fails closed as `ambiguous`;
5. success iff every required job exists at `success` in the authoritative
   run's latest attempt; jobs are never combined across runs;
6. aggregation keeps the vocabulary `success | failure | pending | none`, and a
   head without heavy proof is `failure`.

Every case is a synthetic, sanitised frozen fixture under
`fixtures/f710/actions/`. The transport is replaced by a frozen responder that
refuses any endpoint the fixture does not hold, which proves what is never
read. No network, GitHub or clock.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
CI_ROOT = Path(__file__).resolve().parent / "fixtures" / "ci"  # the reference CI workflows (DIA's, copied)
if str(GOV_DIR) not in sys.path:
    sys.path.insert(0, str(GOV_DIR))

import dia_ci_mode  # noqa: E402
import dia_gh  # noqa: E402
from dia_gh import DiaGh, DiaGhError  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "f710" / "actions"
VOCABULARY = {"success", "failure", "pending", "none"}

CONFIG = {
    "repository": "fixture-owner/fixture-repo",
    "integration_branch": "develop",
    "main_branch": "main",
    "merge_method": "squash",
    "github_project": {"node_id": "PVT_test"},
    "statuses": ["Backlog", "Ready", "In Progress", "Review", "Done"],
}


def _fixtures():
    return sorted(FIXTURES.glob("*.json"))


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


class FrozenGh(DiaGh):
    """`DiaGh` whose transport serves one frozen fixture. An endpoint the
    fixture does not hold raises, so a test proves what is never read."""

    def __init__(self, fixture):
        super().__init__(dict(CONFIG))
        self.fixture = fixture
        self.calls: list[tuple] = []

    def gh_json(self, *args):
        self.calls.append(args)
        if args[:2] == ("pr", "view"):
            assert str(self.fixture["pr"]) == args[2]
            return {"headRefOid": self.fixture["head"]}
        assert args[0] == "api" and len(args) == 2, f"unexpected gh call {args}"
        endpoint = args[1]
        responses = self.fixture["responses"]
        if endpoint in responses:
            return json.loads(json.dumps(responses[endpoint]))
        split = urlsplit(endpoint)
        if split.path.endswith("/actions/runs"):
            # Tolerate query-parameter spelling for the runs listing only.
            query = parse_qs(split.query)
            page = int(query.get("page", ["1"])[0])
            for key, value in responses.items():
                ks = urlsplit(key)
                if ks.path == split.path and parse_qs(ks.query).get("page", ["1"]) == [str(page)]:
                    if parse_qs(ks.query)["head_sha"] == query.get("head_sha"):
                        return json.loads(json.dumps(value))
            return {"total_count": 0, "workflow_runs": []}
        raise AssertionError(f"endpoint not in the fixture (must never be read): {endpoint}")


def _runs(fixture):
    runs = []
    for value in fixture["responses"].values():
        if "workflow_runs" in value:
            runs.extend(value["workflow_runs"])
    return runs


def _reader(fixture):
    def read_jobs(run_id, attempt):
        pattern = re.compile(rf"/actions/runs/{run_id}/attempts/{attempt}/jobs\?")
        for key, value in fixture["responses"].items():
            if pattern.search(key):
                return value["jobs"]
        raise AssertionError(f"jobs of run {run_id} attempt {attempt} must never be read")

    return read_jobs


def _check(report, expected):
    assert report["conclusion"] == expected["conclusion"]
    for name, want in expected["workflows"].items():
        got = report["workflows"][name]
        assert got["verdict"] == want["verdict"], (name, got)
        auth = got["authoritative"]
        assert (auth["id"] if auth else None) == want["authoritative"], (name, got)
        assert got["superseded"] == want["superseded"], (name, got)
        assert got["ignored"] == want["ignored"], (name, got)
        if "reason" in want:
            assert got["reason"] == want["reason"], (name, got)
        if "runAttempt" in want:
            assert auth["run_attempt"] == want["runAttempt"], (name, got)


# ---------------------------------------------------------------------------
# AC10-AC21 — the frozen A11a fixtures (TC-9 Y-AR8-1...8, TC-12 Y-AR14-1...5)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", _fixtures(), ids=lambda p: p.stem)
def test_ci_conclusion_matches_every_frozen_fixture(path):
    fixture = _load(path)
    assert FrozenGh(fixture).ci_conclusion(fixture["pr"]) == fixture["expected"]["conclusion"]


@pytest.mark.parametrize("path", _fixtures(), ids=lambda p: p.stem)
def test_ci_conclusion_report_carries_the_a11a_diagnostics(path):
    fixture = _load(path)
    report = FrozenGh(fixture).ci_conclusion_report(fixture["pr"])
    _check(report, fixture["expected"])
    assert report["headSha"] == fixture["head"]
    for wf in report["workflows"].values():
        auth = wf["authoritative"]
        if auth is not None:
            assert set(auth) >= {"id", "created_at", "run_attempt", "jobs"}
            assert isinstance(auth["jobs"], dict)


@pytest.mark.parametrize("path", _fixtures(), ids=lambda p: p.stem)
def test_the_selection_is_pure_over_frozen_run_and_job_json(path):
    fixture = _load(path)
    report = dia_gh.select_ci_verdict(fixture["head"], _runs(fixture), _reader(fixture))
    _check(report, fixture["expected"])


def test_the_fixture_set_covers_every_named_case():
    ids = {_load(p)["id"] for p in _fixtures()}
    for n in range(1, 9):
        assert any(i == f"Y-AR8-{n}" or i.startswith(f"Y-AR8-{n}-") for i in ids), n
    for n in range(1, 6):
        assert any(i == f"Y-AR14-{n}" or i.startswith(f"Y-AR14-{n}-") for i in ids), n


def test_fixtures_are_synthetic_and_sanitised():
    for path in _fixtures():
        text = path.read_text(encoding="utf-8")
        doc = json.loads(text)
        assert doc["repository"] == "fixture-owner/fixture-repo", path.name
        for banned in ("example-po", "token", "secret", "password", "@", "http"):
            assert banned not in text.lower(), (path.name, banned)


def test_the_return_vocabulary_is_unchanged():
    for path in _fixtures():
        assert _load(path)["expected"]["conclusion"] in VOCABULARY


def test_label_noise_after_success_stays_success():
    fixture = _load(FIXTURES / "y_ar8_1.json")
    report = FrozenGh(fixture).ci_conclusion_report(7)
    assert report["conclusion"] == "success"
    assert report["workflows"]["CI/CD"]["ignored"] == [102, 103]


def test_the_impostor_and_older_sha_runs_are_never_read():
    for name, never in (("y_ar8_4.json", "/runs/200/"), ("y_ar8_6.json", "/runs/100/")):
        client = FrozenGh(_load(FIXTURES / name))
        client.ci_conclusion(7)
        assert not any(never in " ".join(map(str, c)) for c in client.calls), name


def test_only_the_latest_attempt_is_read():
    client = FrozenGh(_load(FIXTURES / "y_ar8_3.json"))
    assert client.ci_conclusion(7) == "success"
    job_calls = [c[1] for c in client.calls if c[0] == "api" and "/jobs" in c[1]]
    assert any("/runs/100/attempts/2/jobs" in c for c in job_calls)
    assert not any("/attempts/1/jobs" in c and "/runs/100/" in c for c in job_calls)


def test_every_runs_page_is_read():
    client = FrozenGh(_load(FIXTURES / "paginated_runs.json"))
    assert client.ci_conclusion(7) == "success"
    pages = [c[1] for c in client.calls if c[0] == "api" and "actions/runs?" in c[1]]
    assert any("page=2" in p for p in pages), pages


def test_an_unbounded_runs_listing_fails_closed(monkeypatch):
    client = DiaGh(dict(CONFIG))
    full = {"workflow_runs": [{"id": k, "name": "x", "path": "x"} for k in range(100)]}

    def gh_json(*args):
        if args[:2] == ("pr", "view"):
            return {"headRefOid": "a" * 40}
        return full

    monkeypatch.setattr(client, "gh_json", gh_json)
    with pytest.raises(DiaGhError):
        client.ci_conclusion(7)


def test_run_started_at_is_never_used():
    tree = ast.parse((GOV_DIR / "dia_gh.py").read_text(encoding="utf-8"))
    constants = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)}
    assert "run_started_at" not in constants


# ---------------------------------------------------------------------------
# REQUIRED_CI_JOBS — the closed constant, keyed by (name, path), against the
# real workflow files
# ---------------------------------------------------------------------------


def test_required_ci_jobs_is_the_frozen_a11a_table():
    assert dia_gh.REQUIRED_CI_JOBS == {
        ("CI/CD", ".github/workflows/ci-cd.yml"): (
            (
                "CI mode",
                "Docs Gate",
                "CI Gate",
                "Coverage ratchet",
                "Per-service suites / Push suites",  # #777 T4b K4 (inv#74)
            ),
            ("CI Gate", "Coverage ratchet", "Per-service suites / Push suites"),
        ),
        ("Lint", ".github/workflows/lint.yml"): (
            (
                "Static analysis",
                "Python import boundaries",
                "Frontend import boundaries",
                "Docs updated",
            ),
            (),
        ),
    }
    # The older constants are derived from it (one authority, C9).
    assert dia_gh.REQUIRED_CI_WORKFLOW_PATHS == dict(dia_gh.REQUIRED_CI_JOBS.keys())
    assert dia_gh.REQUIRED_CI_JOBS[("CI/CD", ".github/workflows/ci-cd.yml")][0][0] == (
        dia_ci_mode.CI_MODE_JOB
    )


def _resolves(job_name: str, jobs: dict) -> bool:
    """A job of this workflow, or `caller / callee`: GitHub's name for job `callee` of the local
    reusable workflow that job `caller` of this workflow `uses:` (#777 T4b K4)."""
    if job_name in jobs:
        return True
    caller, _, callee = job_name.partition(" / ")
    uses = str(jobs.get(caller, {}).get("uses", ""))
    if not callee or not uses.startswith("./.github/workflows/"):
        return False
    called = yaml.safe_load((CI_ROOT / uses[2:]).read_text(encoding="utf-8"))
    return callee in {job.get("name") for job in called["jobs"].values()}


def test_required_ci_jobs_name_real_jobs_and_the_heavy_ones_are_mode_gated():
    for (name, path), (required, heavy) in dia_gh.REQUIRED_CI_JOBS.items():
        doc = yaml.safe_load((CI_ROOT / path).read_text(encoding="utf-8"))
        assert doc["name"] == name
        jobs = {job["name"]: job for job in doc["jobs"].values()}
        assert all(_resolves(j, jobs) for j in required), [
            j for j in required if not _resolves(j, jobs)
        ]
        assert set(heavy) <= set(required)
        gated = {
            n
            for n, job in jobs.items()
            if str(job.get("if", "")).strip() == "needs.ci-mode.outputs.mode == 'heavy'"
        }
        # A reusable-workflow job is gated through its caller job (#777 T4b K4).
        assert gated == {h.partition(" / ")[0] for h in heavy}, (path, gated)


K4_CHECK = "Per-service suites / Push suites"


@pytest.mark.parametrize(
    "mutate, reason",
    [
        (lambda jobs: [j for j in jobs if j["name"] != K4_CHECK], f"missing-job: {K4_CHECK}"),
        (
            lambda jobs: [
                {**j, "name": "Per-service suites / Push suites (misnamed)"} if j["name"] == K4_CHECK else j
                for j in jobs
            ],
            f"missing-job: {K4_CHECK}",
        ),
        (
            lambda jobs: [
                {**j, "conclusion": "skipped"} if j["name"] == K4_CHECK else j for j in jobs
            ],
            f"job-not-success: {K4_CHECK}=skipped",
        ),
        (
            lambda jobs: [
                {**j, "conclusion": "failure"} if j["name"] == K4_CHECK else j for j in jobs
            ],
            f"job-not-success: {K4_CHECK}=failure",
        ),
    ],
    ids=["missing", "misnamed", "skipped", "failed"],
)
def test_the_k4_check_fails_closed_at_a_heavy_head(mutate, reason):
    """#777 T4b K4: a heavy head without the K4 check green is never success."""
    fixture = _load(FIXTURES / "base_heavy_success.json")
    key = next(k for k in fixture["responses"] if "/runs/100/attempts/1/jobs" in k)
    fixture["responses"][key]["jobs"] = mutate(fixture["responses"][key]["jobs"])
    report = dia_gh.select_ci_verdict(fixture["head"], _runs(fixture), _reader(fixture))
    assert report["conclusion"] == "failure"
    assert report["workflows"]["CI/CD"]["reason"] == reason


def test_a_misnamed_or_unreal_required_job_does_not_resolve():
    """The `caller / callee` admission is exact: neither half may be invented."""
    doc = yaml.safe_load((CI_ROOT / ".github/workflows/ci-cd.yml").read_text(encoding="utf-8"))
    jobs = {job["name"]: job for job in doc["jobs"].values()}
    assert _resolves("Per-service suites / Push suites", jobs)
    for bad in (
        "Per-service suites / Push select-typo",
        "Per-service suites (K5) / Push suites",
        "CI Gate / Push suites",
        "Per-service suites/Push suites",
        "Push suites",
    ):
        assert not _resolves(bad, jobs), bad


# ---------------------------------------------------------------------------
# T1 carry-forward (#713 comment 5891597406) — dia_profile.HEAVY_CI_JOBS
# derives from REQUIRED_CI_JOBS, keyed by the A11a (path, name) identity
# ---------------------------------------------------------------------------


def _profile():
    import dia_profile

    return dia_profile


def test_profile_heavy_jobs_derive_from_required_ci_jobs_by_path_and_name():
    derived = frozenset(
        (path, job)
        for (_name, path), (_required, heavy) in dia_gh.REQUIRED_CI_JOBS.items()
        for job in heavy
    )
    assert _profile().HEAVY_CI_JOBS == derived
    src = (GOV_DIR / "dia_profile.py").read_text(encoding="utf-8")
    assert '("CI Gate", "Coverage ratchet")' not in src


class _ProfileClient:
    repository = "fixture-owner/fixture-repo"

    def __init__(self, runs, jobs):
        self._runs, self._jobs = runs, jobs

    def gh_json(self, *args):
        endpoint = args[3]
        if endpoint.endswith("/pulls/7"):
            return {"head": {"ref": "feature/x"}}
        if "/actions/runs?" in endpoint:
            return {"workflow_runs": self._runs}
        run_id = int(re.search(r"/runs/(\d+)/", endpoint).group(1))
        return {"jobs": self._jobs[run_id]}


def test_profile_counts_a_same_named_job_in_another_workflow_as_cheap():
    runs = [
        {"id": 1, "name": "CI/CD", "path": ".github/workflows/ci-cd.yml", "event": "pull_request",
         "head_sha": "a" * 40, "created_at": "2026-09-29T10:00:00Z", "run_attempt": 1},
        {"id": 2, "name": "CI/CD", "path": ".github/workflows/impostor.yml",
         "event": "pull_request", "head_sha": "a" * 40, "created_at": "2026-09-29T10:01:00Z",
         "run_attempt": 1},
    ]  # fmt: skip
    window = {"started_at": "2026-09-29T10:00:00Z", "completed_at": "2026-09-29T10:01:00Z"}
    jobs = {1: [{"name": "CI Gate", **window}], 2: [{"name": "CI Gate", **window}]}
    doc = _profile().collect_ci(7, client=_ProfileClient(runs, jobs))
    head = doc["heads"][0]
    assert (head["heavySec"], head["cheapSec"]) == (60.0, 60.0)
