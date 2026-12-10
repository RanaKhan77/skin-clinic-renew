"""#710 T1 / absorbed T14 (A14, A10 Tier-1 detection, Y14) — `dia_profile` telemetry collectors.

`dia_profile` is NON-AUTHORITATIVE: nothing that decides anything reads its
outputs, and a collector failure is a warning plus ``status: missing`` that never
changes an exit status or a verdict.

* `profile_agent(transcript_jsonl)` classifies a Claude subagent transcript
  deterministically: calls by class, the time before the first write, the
  pytest invocations (focused/RED, authoritative-equivalent, broad, diagnosis)
  and background runs. The fixture is SYNTHETIC and sanitised, shaped like the
  #690 T6 run the PRD describes (E1/E2): 71 calls before the first write at
  14.7 min, 67 of them reads; 39 blocking pytest runs; two background suites.
* `collect_ci(pr)` reads Actions runs and jobs with GET only. The fixture is a
  frozen, synthetic set of run/job responses; no test touches the network.

Every expected number below is derived by hand from the fixture's design (see the
fixture descriptions), not from running the implementation.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "f710" / "profile"
sys.path.insert(0, str(GOV_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import dia_ci_mode  # noqa: E402
from test_coordinator_isolation import _executable_tokens  # noqa: E402

# The telemetry non-authority scan (#710 A2/A14), re-expressed here from the deleted
# `test_f710_t1_validation_runner` (#798 retention matrix): no decision module reads a
# telemetry output. The exempt set is derived from its one authority,
# `dia_ci_mode.CI_EXEMPT_PATHS`.
TELEMETRY_EXEMPT = {Path(p).name for p in dia_ci_mode.CI_EXEMPT_PATHS}
# #798 T7: the session-registry hook belongs to the telemetry mechanism (tech spec
# §10 item 2a) but stays CI-sensitive (CI_EXEMPT_PATHS is a closed set, inv#74), so
# it is classified here explicitly. It never decides: only telemetry modules import
# it (test_f798_t7_telemetry.py::test_ac7_no_non_telemetry_governance_module_imports_telemetry).
NON_GATING_TELEMETRY = {"dia_session_hook.py"}
EXEMPT_MODULE_PATHS = {p.lower() for p in dia_ci_mode.CI_EXEMPT_PATHS}
EXEMPT_PATH_NAMER = "dia_ci_mode.py"


def _telemetry_offenders(path: Path) -> list[str]:
    tokens = {t.lower() for t in _executable_tokens(path)}
    offenders = []
    for token in sorted(tokens):
        if path.name == EXEMPT_PATH_NAMER and token in EXEMPT_MODULE_PATHS:
            continue
        if "telemetry" in token or "reviews.json" in token or token == "dia_profile":
            offenders.append(token)
    return offenders


def _decision_modules():
    skip = TELEMETRY_EXEMPT | NON_GATING_TELEMETRY
    return sorted(p for p in GOV_DIR.glob("*.py") if p.name not in skip and p.is_file())


def test_no_decision_module_reads_telemetry_and_the_scan_is_not_vacuous(tmp_path):
    modules = _decision_modules()
    assert GOV_DIR / "dia_implement.py" in modules
    for module in modules:
        assert not _telemetry_offenders(module), module.name
    probe = tmp_path / "probe_decision.py"
    probe.write_text(
        "from pathlib import Path\n"
        "def decide(root):\n"
        "    return Path(root) / 'telemetry/ci/pr-1.json', Path(root) / 'reviews.json'\n",
        encoding="utf-8",
    )
    assert {"telemetry/ci/pr-1.json", "reviews.json"} <= set(_telemetry_offenders(probe))
    named = tmp_path / "probe_namer.py"
    named.write_text('SOURCE = "scripts/governance/dia_telemetry_report.py"\n', encoding="utf-8")
    assert _telemetry_offenders(named) == ["scripts/governance/dia_telemetry_report.py"]
    assert _telemetry_offenders(GOV_DIR / "dia_ci_mode.py") == []


TRANSCRIPT = FIXTURES / "t6_shape.jsonl"
CI_FIXTURE = FIXTURES / "ci_pr7.json"


def _profile():
    """The module under test, imported lazily so its absence is a per-test failure."""
    assert importlib.util.find_spec("dia_profile") is not None, (
        "scripts/governance/dia_profile.py does not exist — agent and CI costs are not "
        "durable without transcript archaeology (A14)"
    )
    return importlib.import_module("dia_profile")


# ---------------------------------------------------------------------------
# AC15 — the #690-T6-shaped transcript profile
# ---------------------------------------------------------------------------

EXPECTED_CALLS = {"read/search": 82, "write/edit": 19, "test": 41, "lint": 6, "other": 5}
EXPECTED_PHASES = {
    "pre-write": {"read/search": 67, "write/edit": 0, "test": 0, "lint": 0, "other": 4},
    "post-write": {"read/search": 15, "write/edit": 19, "test": 41, "lint": 6, "other": 1},
}
EXPECTED_PYTEST = {
    "focused/RED": {"runs": 16, "blockingSec": 834.0},
    "authoritative-equivalent": {"runs": 2, "blockingSec": 186.0},
    "broad": {"runs": 11, "blockingSec": 1440.0},
    "diagnosis": {"runs": 12, "blockingSec": 894.0},
}


def test_ac15_the_t6_shaped_profile_reproduces_phase_and_class_counts():
    profile = _profile().profile_agent(TRANSCRIPT)
    assert profile["status"] == "complete"
    assert profile["calls"] == EXPECTED_CALLS
    assert profile["phases"] == EXPECTED_PHASES
    assert sum(profile["phases"]["pre-write"].values()) == 71
    assert profile["firstWriteSec"] == 882.0  # 14.7 min
    assert profile["pytest"] == EXPECTED_PYTEST
    assert sum(c["runs"] for c in profile["pytest"].values()) - 2 == 39  # 39 blocking
    assert profile["background"] == {"runs": 2}
    assert profile["spanSec"] == 4552.0
    assert profile["unparsedLines"] == 0
    _profile().validate_agent_profile(profile)


def test_ac15_the_profile_is_deterministic():
    first = json.dumps(_profile().profile_agent(TRANSCRIPT), sort_keys=True)
    second = json.dumps(_profile().profile_agent(str(TRANSCRIPT)), sort_keys=True)
    assert first == second


def test_ac15_pytest_invocation_classes_follow_the_closed_rules(tmp_path):
    dp = _profile()
    own = "C:/wt/scripts/governance/tests/test_mine.py"
    other_own = "C:/wt/scripts/governance/tests/test_mine_too.py"
    lines = [{"type": "user", "timestamp": "2026-09-20T10:00:00Z", "message": {"content": "go"}}]
    calls = [
        ("Write", {"file_path": own, "content": "x"}),
        ("Write", {"file_path": other_own, "content": "x"}),
        ("Bash", {"command": "py -3 -m pytest scripts/governance/tests/test_mine.py::test_a -q"}),
        (
            "Bash",
            {
                "command": "py -3 -m pytest scripts/governance/tests/test_mine.py "
                "scripts/governance/tests/test_mine_too.py -q"
            },
        ),
        ("Bash", {"command": "py -3 scripts/governance/dia_validate.py --feature 1 --task T"}),
        ("Bash", {"command": "py -3 -m pytest scripts/governance/tests/ -q"}),
        ("Bash", {"command": "pytest -q"}),
        ("Bash", {"command": "py -3 -m pytest -k relation scripts/governance/tests/test_x.py"}),
        ("PowerShell", {"command": "py -3 -m pytest -m '' scripts/governance/tests/test_x.py"}),
    ]
    for index, (name, inp) in enumerate(calls):
        tid = f"t{index}"
        lines.append(
            {
                "type": "assistant",
                "timestamp": f"2026-09-20T10:0{index}:00Z",
                "message": {
                    "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]
                },
            }
        )
        lines.append(
            {
                "type": "user",
                "timestamp": f"2026-09-20T10:0{index}:30Z",
                "message": {"content": [{"type": "tool_result", "tool_use_id": tid}]},
            }
        )
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    profile = dp.profile_agent(path)
    runs = {k: v["runs"] for k, v in profile["pytest"].items()}
    assert runs == {
        "focused/RED": 1,
        "authoritative-equivalent": 2,
        "broad": 2,
        "diagnosis": 2,
    }
    assert profile["pytest"]["focused/RED"]["blockingSec"] == 30.0


# ---------------------------------------------------------------------------
# AC16 — collect_ci on frozen run JSON, GET only
# ---------------------------------------------------------------------------


class FrozenActions:
    """A stand-in for `dia_gh.DiaGh`: serves the frozen responses and records
    every call, so a test can prove the collector only ever issues GETs."""

    def __init__(self, fixture: dict, *, fail: bool = False):
        self.repository = fixture["repository"]
        self._responses = fixture["responses"]
        self.calls: list[tuple] = []
        self._fail = fail

    def gh_json(self, *args):
        self.calls.append(args)
        if self._fail:
            raise RuntimeError("actions API unavailable")
        assert args[:3] == ("api", "--method", "GET"), f"non-GET call {args}"
        endpoint = args[3]
        assert len(args) == 4, f"unexpected extra arguments {args}"
        if endpoint not in self._responses:
            raise AssertionError(f"unexpected endpoint {endpoint}")
        return json.loads(json.dumps(self._responses[endpoint]))


def _fixture():
    return json.loads(CI_FIXTURE.read_text(encoding="utf-8"))


def test_ac16_collect_ci_reproduces_modes_durations_and_duplicates():
    client = FrozenActions(_fixture())
    doc = _profile().collect_ci(7, client=client)
    assert doc["status"] == "complete"
    assert doc["pr"] == 7
    heads = {h["head"]: h for h in doc["heads"]}
    a, b, c = heads["a" * 40], heads["b" * 40], heads["c" * 40]
    assert [h["head"] for h in doc["heads"]] == ["a" * 40, "b" * 40, "c" * 40]
    # Per-head mode (the strongest marker that concluded success at that head).
    assert (a["mode"], b["mode"], c["mode"]) == ("heavy", "economy", "heavy")
    # Heavy = CI Gate + Coverage ratchet; cheap = every other job.
    assert (a["heavySec"], a["cheapSec"]) == (1260.0, 375.0)
    assert (b["heavySec"], b["cheapSec"]) == (0.0, 295.0)
    assert (c["heavySec"], c["cheapSec"]) == (1495.0, 375.0)
    assert (a["runs"], b["runs"], c["runs"]) == (3, 2, 3)  # the push run is ignored
    assert (c["setupSec"], c["testSec"]) == (269.0, 1266.0)
    assert a["testSec"] == 1080.0
    # Head C ran the broad suite twice (the pre-A12 duplicate); a cancelled run counts 0.
    assert (a["broadSuiteRuns"], b["broadSuiteRuns"], c["broadSuiteRuns"]) == (0, 0, 2)
    assert a["cancelledRuns"] == 1
    totals = doc["totals"]
    assert totals["duplicateSuites"] == 1
    assert totals["heavySec"] == 2755.0
    assert totals["cheapSec"] == 1045.0
    assert totals["runnerMin"] == 63.333
    assert totals["cancellations"] == 1
    assert totals["supersededMin"] == 7.0
    assert totals["heads"] == 3
    assert totals["runs"] == 8
    _profile().validate_ci_profile(doc)


def test_ac16_collect_ci_issues_only_gets_and_never_reads_the_push_run():
    client = FrozenActions(_fixture())
    _profile().collect_ci(7, client=client)
    assert client.calls, "the collector made no call"
    assert all(call[:3] == ("api", "--method", "GET") for call in client.calls)
    assert not [c for c in client.calls if "/runs/999/" in c[3]]


def test_ac16_collect_ci_is_deterministic():
    first = _profile().collect_ci(7, client=FrozenActions(_fixture()))
    second = _profile().collect_ci(7, client=FrozenActions(_fixture()))
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


# ---------------------------------------------------------------------------
# AC17 — any collector failure: a warning and status missing, nothing else (Y14)
# ---------------------------------------------------------------------------


def test_ac17_an_unreadable_transcript_is_missing_with_a_warning(tmp_path, capsys):
    profile = _profile().profile_agent(tmp_path / "absent.jsonl")
    assert profile["status"] == "missing"
    assert "dia-profile: WARNING telemetry missing" in capsys.readouterr().out
    _profile().validate_agent_profile(profile)


def test_ac17_a_failing_actions_read_is_missing_with_a_warning(capsys):
    doc = _profile().collect_ci(7, client=FrozenActions(_fixture(), fail=True))
    assert doc["status"] == "missing"
    assert doc["heads"] == []
    assert "dia-profile: WARNING telemetry missing" in capsys.readouterr().out
    _profile().validate_ci_profile(doc)


def test_ac17_the_cli_exits_zero_on_success_and_on_failure(tmp_path, monkeypatch):
    dp = _profile()
    review = ["review", "--feature", "710", "--task", "F710-T1", "--role", "reviewer"]
    ok = dp.main([*review, "--transcript", str(TRANSCRIPT), "--repo-root", str(tmp_path)])
    absent = str(tmp_path / "absent")
    bad = dp.main([*review, "--transcript", absent, "--repo-root", str(tmp_path)])
    monkeypatch.setattr(dp, "_default_client", lambda: FrozenActions(_fixture(), fail=True))
    ci_bad = dp.main(["ci", "--pr", "7", "--feature", "710", "--repo-root", str(tmp_path)])
    assert (ok, bad, ci_bad) == (0, 0, 0)
    ci_path = tmp_path / "Docs" / "features" / "710" / "telemetry" / "ci" / "pr-7.json"
    assert json.loads(ci_path.read_text(encoding="utf-8"))["status"] == "missing"


def test_ac17_review_profiles_append_to_reviews_json(tmp_path):
    dp = _profile()
    profile = dp.profile_agent(TRANSCRIPT)
    dp.append_review_profile(tmp_path, 710, "F710-T1", "reviewer", profile)
    dp.append_review_profile(tmp_path, 710, "F710-T1", "correction", profile)
    path = tmp_path / "Docs" / "features" / "710" / "telemetry" / "reviews.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert [(r["taskKey"], r["role"]) for r in doc["reviews"]] == [
        ("F710-T1", "reviewer"),
        ("F710-T1", "correction"),
    ]
    with pytest.raises(ValueError):
        dp.append_review_profile(tmp_path, 710, "F710-T1", "approver", profile)


# ---------------------------------------------------------------------------
# AC18 — the non-authority scan covers telemetry/ci/ and reviews.json; no
# secret or environment value is recorded (inv#24)
# ---------------------------------------------------------------------------


def test_ac18_no_decision_module_reads_profile_outputs():
    for module in _decision_modules():
        offenders = _telemetry_offenders(module)
        assert not offenders, f"{module.name} reads telemetry outputs {offenders}"
    assert "dia_profile.py" not in {m.name for m in _decision_modules()}
    assert (GOV_DIR / "dia_profile.py").is_file()


def test_ac18_the_scan_catches_ci_and_review_telemetry_readers(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import dia_profile\n"
        "def gate(root):\n"
        "    ci = open(root + '/Docs/features/1/telemetry/ci/pr-7.json').read()\n"
        "    rv = open(root + '/reviews.json').read()\n"
        "    return dia_profile, ci, rv\n",
        encoding="utf-8",
    )
    offenders = _telemetry_offenders(probe)
    assert "dia_profile" in offenders
    assert "/docs/features/1/telemetry/ci/pr-7.json" in offenders
    assert "/reviews.json" in offenders


def test_ac18_no_secret_command_text_or_identity_is_recorded():
    dp = _profile()
    agent_text = json.dumps(dp.profile_agent(TRANSCRIPT))
    for leak in (
        "placeholder-not-a-secret",
        "FIXTURE_TOKEN",
        "fixture_pw",
        "postgresql://",
        "py -3 -m",
        "--no-cov",
        "tests/unit",
        "fixture-wt",
    ):
        assert leak not in agent_text, f"the agent profile recorded {leak!r}"
    ci_text = json.dumps(dp.collect_ci(7, client=FrozenActions(_fixture())))
    for leak in ("fixture-user", "example.invalid", "fixture pull request title", "runner"):
        assert leak not in ci_text.replace("runnerMin", ""), f"the CI profile recorded {leak!r}"
