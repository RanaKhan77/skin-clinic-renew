"""#798 T2 (PRD C1-C4; tech spec §2, §3) — the frontend clause, the Vitest verdict, the
A4 frontend steps and the coverage-job branch.

* ``classify`` gains exactly one value, ``frontend`` (inv#74): every path under
  ``frontend/`` classifies to it. ``select`` and ``close`` report ``frontend`` (the
  frontend suite runs) and ``select`` reports ``corpus`` (a code path selected a
  service, or the diff fails closed: the coverage job runs the corpus).
* ``vitest_verdict(report, *, exit_code, log, root=None)`` reads Vitest's JSON
  report, Vitest's own exit status and its console log. It fails on a missing or
  unreadable report, an unknown exit status, a run with no test, a failed run (by the
  report or by the exit status) with no failing test, unhandled errors in the log, and
  any failing identity (``<file> > <suite path> > <test name>``, or the file alone for
  a failure outside any test: a file whose report carries an error ``message``, or a
  failed file with no failing test) that no admissible A3 entry excuses. An identity
  entry excuses only that identity; an entry naming the file alone excuses every
  identity in that file. The CLI is ``vitest-verdict --report <path> --exit-code-file
  <path> --log <path>``; it exits 1 unless the verdict is ok (#798 T2 review F1, F2).

Synthetic reports are built in ``tmp_path``; nothing runs Node or a test suite.
"""

from __future__ import annotations

import contextlib
import importlib
import io
import json
import re
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

PO = "Product Owner under PRD C3, #798 comment 6079999999"
FILE = "frontend/src/features/chat/__tests__/Chat.test.tsx"


def _m():
    try:
        return importlib.import_module("dia_ci_select")
    except ModuleNotFoundError:
        pytest.fail("scripts/governance/dia_ci_select.py does not exist")


# --------------------------------------------------------------- the clause


@pytest.mark.parametrize(
    "path",
    [
        "frontend/src/App.tsx",
        "frontend/src/main.ts",
        "frontend/package.json",
        "frontend/vite.config.ts",
        "frontend/src/index.css",
        "frontend/README.md",
        "frontend/e2e/t13fix/path-a-resource-readiness.spec.ts",
    ],
)
def test_every_frontend_path_classifies_frontend(path):
    assert _m().classify(path) == "frontend"


def test_classify_has_exactly_five_values():
    m = _m()
    samples = ["services/a/x.py", "shared/x.py", "Docs/a.md", "frontend/x.ts", "pyproject.toml"]
    assert {m.classify(p) for p in samples} == {
        "service",
        "fan-out",
        "always",
        "frontend",
        "fail-closed",
    }


def test_a_frontend_only_diff_never_selects_the_full_corpus():
    sel = _m().select(["frontend/src/features/chat/store/x.ts", "frontend/package-lock.json"])
    assert sel["full"] is False and sel["services"] == []
    assert sel["frontend"] is True and sel["corpus"] is False


def test_close_reports_the_frontend_suite(tmp_path):
    (tmp_path / "services" / "alpha" / "tests").mkdir(parents=True)
    got = _m().close(["frontend/src/x.ts"], root=tmp_path)
    assert got["frontend"] is True and got["full"] is False
    assert set(got["suites"]) == {"platform_tests"}
    assert _m().close(["Docs/a.md"], root=tmp_path)["frontend"] is False


def test_the_cli_select_output_carries_frontend_and_corpus(tmp_path, monkeypatch, capsys):
    m = _m()
    out = tmp_path / "gh_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setattr(m, "changed_paths", lambda *_a, **_k: ["frontend/src/x.ts"])
    assert m.main(["select", "--after", "f" * 40]) == 0
    capsys.readouterr()
    lines = dict(ln.split("=", 1) for ln in out.read_text(encoding="utf-8").splitlines())
    assert lines["frontend"] == "true" and lines["corpus"] == "false"


# --------------------------------------------------------- the Vitest verdict


def _test(title, status, ancestors=("Chat",)):
    return {"ancestorTitles": list(ancestors), "title": title, "status": status}


def _propagated_failed_suites(results, root) -> int:
    """Vitest's numFailedTestSuites when no describe carries its own error: every failed
    file, plus every describe path above a failed test (@vitest/runner hasFailed)."""
    suites = set()
    for r in results:
        rel = Path(r["name"]).relative_to(root).as_posix()
        if r["status"] == "failed":
            suites.add(rel)
        for t in r["assertionResults"]:
            if t["status"] == "failed":
                titles = t["ancestorTitles"]
                suites |= {" > ".join([rel, *titles[:i]]) for i in range(len(titles) + 1)}
    return len(suites)


def _report(
    tmp_path, files, success=None, name="vitest.json", messages=None, failed_suites=None
) -> Path:
    results = []
    for rel, tests, *status in files:
        failed = any(t["status"] == "failed" for t in tests)
        results.append(
            {
                "name": str(tmp_path / rel),
                "status": status[0] if status else ("failed" if failed else "passed"),
                "message": (messages or {}).get(rel, ""),
                "assertionResults": tests,
            }
        )
    if success is None:
        success = all(r["status"] == "passed" for r in results)
    if failed_suites is None:
        failed_suites = _propagated_failed_suites(results, tmp_path)
    doc = {
        "success": success,
        "numTotalTests": 0,
        "numFailedTestSuites": failed_suites,
        "testResults": results,
    }
    path = tmp_path / name
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def _quarantine(tmp_path, entries):
    path = tmp_path / _m().QUARANTINE_FILE  # the configured quarantine file, under the test root
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries), encoding="utf-8")


def _entry(node, **over):
    entry = {
        "node": node,
        "added": "2026-10-09",
        "issue": "#9001",
        "evidence": "fails identically in CI run 123 at head 1234567 and locally at base abcdef1",
        "author": PO,
    }
    return {**entry, **over}


def _exit_code(report) -> int:
    """Vitest's own status for a fixture: 1 when any file or test failed."""
    try:
        doc = json.loads(Path(report).read_text(encoding="utf-8"))
        return int(any(r["status"] == "failed" for r in doc["testResults"]))
    except (OSError, ValueError, KeyError, TypeError):
        return 1


def _verdict(tmp_path, report, exit_code=None, log=""):
    code = _exit_code(report) if exit_code is None else exit_code
    return _m().vitest_verdict(report, exit_code=code, log=log, root=tmp_path)


def test_a_green_report_is_ok(tmp_path):
    _quarantine(tmp_path, [])
    report = _report(tmp_path, [(FILE, [_test("renders", "passed"), _test("x", "skipped")])])
    got = _verdict(tmp_path, report)
    assert got["ok"] is True and got["unexcused"] == [] and got["errors"] == []


@pytest.mark.parametrize("kind", ["missing", "not-json", "no-results", "results-not-a-list"])
def test_a_missing_or_unreadable_report_fails(tmp_path, kind):
    _quarantine(tmp_path, [])
    path = tmp_path / "vitest.json"
    if kind == "not-json":
        path.write_text("{not json", encoding="utf-8")
    elif kind == "no-results":
        path.write_text(json.dumps({"success": True}), encoding="utf-8")
    elif kind == "results-not-a-list":
        path.write_text(json.dumps({"success": True, "testResults": {}}), encoding="utf-8")
    got = _verdict(tmp_path, path)
    assert got["ok"] is False and got["errors"], got


def test_a_run_with_no_test_fails(tmp_path):
    _quarantine(tmp_path, [])
    got = _verdict(tmp_path, _report(tmp_path, []))
    assert got["ok"] is False and got["errors"]


def test_a_failed_run_with_no_failing_test_fails(tmp_path):
    _quarantine(tmp_path, [])
    report = _report(tmp_path, [(FILE, [_test("renders", "passed")])], success=False)
    got = _verdict(tmp_path, report)
    assert got["ok"] is False and got["errors"]


def test_a_failing_identity_without_an_entry_fails(tmp_path):
    _quarantine(tmp_path, [])
    report = _report(tmp_path, [(FILE, [_test("renders", "failed", ("Chat", "store"))])])
    got = _verdict(tmp_path, report)
    assert got["ok"] is False
    assert got["unexcused"] == [f"{FILE} > Chat > store > renders"]


def test_a_failure_outside_any_test_is_the_file_identity(tmp_path):
    _quarantine(tmp_path, [])
    got = _verdict(tmp_path, _report(tmp_path, [(FILE, [], "failed")]))
    assert got["ok"] is False and got["unexcused"] == [FILE]


def test_an_admissible_identity_entry_excuses_only_that_identity(tmp_path):
    identity = f"{FILE} > Chat > renders"
    _quarantine(tmp_path, [_entry(identity)])
    report = _report(tmp_path, [(FILE, [_test("renders", "failed"), _test("ok", "passed")])])
    got = _verdict(tmp_path, report)
    assert got["ok"] is True and got["excused"] == [identity]


def test_a_whole_file_entry_excuses_every_identity_in_that_file(tmp_path):
    _quarantine(tmp_path, [_entry(FILE)])
    report = _report(tmp_path, [(FILE, [_test("a", "failed"), _test("b", "failed")])])
    assert _verdict(tmp_path, report)["ok"] is True
    other = ("frontend/src/Other.test.tsx", [_test("ok", "passed")])
    file_level = _report(tmp_path, [(FILE, [], "failed"), other], success=False)
    assert _verdict(tmp_path, file_level)["ok"] is True


def test_a_new_failing_test_planted_beside_quarantined_ones_fails(tmp_path):
    """Adversarial (AC 6): the quarantine never hides a failure it does not name."""
    _quarantine(tmp_path, [_entry(f"{FILE} > Chat > known")])
    planted = "frontend/src/features/chat/__tests__/Planted.test.tsx"
    report = _report(
        tmp_path,
        [(FILE, [_test("known", "failed")]), (planted, [_test("planted", "failed", ())])],
    )
    got = _verdict(tmp_path, report)
    assert got["ok"] is False and got["unexcused"] == [f"{planted} > planted"]


@pytest.mark.parametrize(
    "change",
    [
        {"author": "dia-f798-t2-impl"},
        {"issue": "9001"},
        {"evidence": "flaky locally"},
        {"state": "open"},
    ],
    ids=["agent-author", "bare-issue", "no-base-head-proof", "extra-field"],
)
def test_an_inadmissible_frontend_entry_excuses_nothing(tmp_path, change):
    identity = f"{FILE} > Chat > renders"
    _quarantine(tmp_path, [_entry(identity, **change)])
    report = _report(tmp_path, [(FILE, [_test("renders", "failed")])])
    assert _verdict(tmp_path, report)["ok"] is False


def test_admissible_accepts_a_frontend_identity():
    m = _m()
    assert m.admissible(_entry(f"{FILE} > Chat > renders")) is True
    assert m.admissible(_entry(FILE)) is True


def test_a_frontend_entry_never_reaches_a_python_suite(tmp_path):
    _quarantine(tmp_path, [_entry(FILE)])
    (tmp_path / "services" / "orders-service").mkdir(parents=True)
    assert _m().quarantine_args("orders-service", root=tmp_path) == []


def test_a_still_failing_test_after_retry_fails(tmp_path):
    """`--retry=2` leaves the final status; a test still failing after retries is failed."""
    _quarantine(tmp_path, [])
    report = _report(tmp_path, [(FILE, [_test("flaky", "failed")])])
    assert _verdict(tmp_path, report)["ok"] is False


def _cli(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = _m().main(argv)
    return code, out.getvalue()


def _cli_args(tmp_path, report, code="0", log="", exit_file=True, log_file=True):
    exit_path, log_path = tmp_path / "vitest.exit", tmp_path / "vitest.log"
    exit_path.unlink(missing_ok=True)
    log_path.unlink(missing_ok=True)
    if exit_file:
        exit_path.write_text(f"{code}\n", encoding="utf-8")
    if log_file:
        log_path.write_text(log, encoding="utf-8")
    return ["vitest-verdict", "--report", str(report), "--exit-code-file", str(exit_path)] + [
        "--log",
        str(log_path),
    ]


def test_the_cli_exit_status_follows_the_verdict(tmp_path, monkeypatch):
    m = _m()
    monkeypatch.setattr(m, "ROOT", tmp_path)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    _quarantine(tmp_path, [])
    green = _report(tmp_path, [(FILE, [_test("a", "passed")])], name="green.json")
    red = _report(tmp_path, [(FILE, [_test("a", "failed")])], name="red.json")
    assert _cli(_cli_args(tmp_path, green))[0] == 0
    code, text = _cli(_cli_args(tmp_path, red, code="1"))
    assert code == 1 and f"::error::frontend test failed: {FILE} > Chat > a" in text
    assert _cli(_cli_args(tmp_path, tmp_path / "absent.json", code="1"))[0] == 1


@pytest.mark.parametrize(
    "kwargs",
    [{"exit_file": False}, {"code": "not-a-number"}, {"code": ""}, {"log_file": False}],
    ids=["no-exit-file", "garbled-exit", "empty-exit", "no-log"],
)
def test_the_cli_fails_closed_without_vitests_status_or_log(tmp_path, monkeypatch, kwargs):
    """F1: Vitest's own failure signal is never discarded: no status, no pass."""
    m = _m()
    monkeypatch.setattr(m, "ROOT", tmp_path)
    _quarantine(tmp_path, [])
    green = _report(tmp_path, [(FILE, [_test("a", "passed")])])
    assert _cli(_cli_args(tmp_path, green, **kwargs))[0] == 1


def test_the_verdict_never_prints_a_failure_message(tmp_path, monkeypatch):
    """inv#24: identities and counts only; a test's failure message is never echoed."""
    m = _m()
    monkeypatch.setattr(m, "ROOT", tmp_path)
    _quarantine(tmp_path, [])
    report = _report(tmp_path, [(FILE, [_test("a", "failed")])])
    doc = json.loads(report.read_text(encoding="utf-8"))
    doc["testResults"][0]["message"] = "SECRET-VALUE-123"
    doc["testResults"][0]["assertionResults"][0]["failureMessages"] = ["SECRET-VALUE-123"]
    report.write_text(json.dumps(doc), encoding="utf-8")
    assert "SECRET-VALUE-123" not in _cli(_cli_args(tmp_path, report, code="1"))[1]


# ---------------------------------------------------- review F1 / F2 (correction 1)

UNHANDLED_LOGS = [
    "::error title=Unhandled error,file=src/x.ts::TypeError: boom\n",
    "\x1b[31mVitest caught 1 unhandled error during the test run.\x1b[39m\n",
    "Vitest caught 3 unhandled errors during the test run.\n",
]


def test_f1_a_failed_exit_status_with_every_test_passing_fails(tmp_path):
    """Vitest 4's JSON reporter keeps success:true on unhandled errors; its exit does not."""
    _quarantine(tmp_path, [])
    report = _report(tmp_path, [(FILE, [_test("a", "passed")])], success=True)
    got = _verdict(tmp_path, report, exit_code=1)
    assert got["ok"] is False and got["errors"], got


@pytest.mark.parametrize("log", UNHANDLED_LOGS, ids=["annotation", "coloured", "plural"])
def test_f1_unhandled_errors_in_the_log_fail_even_beside_quarantined_failures(tmp_path, log):
    identity = f"{FILE} > Chat > known"
    _quarantine(tmp_path, [_entry(identity)])
    report = _report(tmp_path, [(FILE, [_test("known", "failed")])])
    assert _verdict(tmp_path, report, exit_code=1)["ok"] is True, "the control is clean"
    got = _verdict(tmp_path, report, exit_code=1, log=log)
    assert got["ok"] is False and got["errors"], got


def test_f1_unhandled_errors_fail_a_green_report_with_a_zero_exit(tmp_path):
    _quarantine(tmp_path, [])
    report = _report(tmp_path, [(FILE, [_test("a", "passed")])])
    assert _verdict(tmp_path, report, exit_code=0, log=UNHANDLED_LOGS[2])["ok"] is False


def test_f1_an_unknown_exit_status_fails(tmp_path):
    _quarantine(tmp_path, [])
    report = _report(tmp_path, [(FILE, [_test("a", "passed")])])
    got = _m().vitest_verdict(report, exit_code=None, log="", root=tmp_path)
    assert got["ok"] is False and got["errors"]


def test_f2_a_file_level_error_beside_an_excused_test_fails(tmp_path):
    """Reproduces the review: an afterAll failure beside a quarantined identity."""
    identity = f"{FILE} > Chat > known"
    _quarantine(tmp_path, [_entry(identity)])
    report = _report(
        tmp_path,
        [(FILE, [_test("known", "failed"), _test("ok", "passed")])],
        messages={FILE: "afterAll hook failed"},
    )
    got = _verdict(tmp_path, report)
    assert got["ok"] is False
    assert got["excused"] == [identity] and got["unexcused"] == [FILE], got


def test_f2_a_file_level_error_in_a_passing_file_fails(tmp_path):
    _quarantine(tmp_path, [_entry(f"{FILE} > Chat > a")])
    report = _report(tmp_path, [(FILE, [_test("a", "passed")])], messages={FILE: "import failed"})
    got = _verdict(tmp_path, report)
    assert got["ok"] is False and got["unexcused"] == [FILE], got


def test_f2_only_a_whole_file_entry_excuses_a_file_level_error(tmp_path):
    _quarantine(tmp_path, [_entry(FILE)])
    report = _report(
        tmp_path,
        [(FILE, [_test("known", "failed")])],
        messages={FILE: "afterAll hook failed"},
    )
    got = _verdict(tmp_path, report)
    assert got["ok"] is True and got["unexcused"] == [], got


# ------------------------------------------- review 2 F1: describe-level failures (corr. 2)
#
# Vitest 4.1.4 (@vitest/runner runSuite) records a failing describe-level beforeAll /
# afterAll / aroundAll, and an empty describe ("No test found in suite"), on the describe
# task only: the file `message` stays "", a failing beforeAll marks the describe's tests
# `skipped`, and the JSON report's `numFailedTestSuites` counts that describe. The
# github-actions reporter annotates a failed task that has a stack frame with
# `title=<file relative to frontend/> > <describe path>`.

SETUP_TITLE = "src/features/chat/__tests__/Chat.test.tsx > Setup"
KNOWN = f"{FILE} > Chat > known"


def _describe_failure(tmp_path, extra_suites=1, setup_tests=True):
    tests = [_test("known", "failed")]
    if setup_tests:
        tests += [_test("a", "skipped", ("Setup",)), _test("b", "skipped", ("Setup",))]
    base = 2  # the file and its Chat describe, failing through the quarantined test
    return _report(tmp_path, [(FILE, tests)], failed_suites=base + extra_suites)


def _annotation(title):
    title = title.replace("%", "%25").replace(":", "%3A").replace(",", "%2C")
    return f"\n::error file=/w/frontend/src/x.test.tsx,title={title},line=3,column=5::boom\n"


def test_r2_f1_a_describe_hook_failure_beside_a_quarantined_test_fails(tmp_path):
    """The review's reproduction: beforeAll in a describe skips two tests, exit 1."""
    _quarantine(tmp_path, [_entry(KNOWN)])
    got = _verdict(tmp_path, _describe_failure(tmp_path), exit_code=1)
    assert got["ok"] is False and got["errors"], got


def test_r2_f1_the_annotated_describe_is_its_own_failing_identity(tmp_path):
    _quarantine(tmp_path, [_entry(KNOWN)])
    got = _verdict(tmp_path, _describe_failure(tmp_path), exit_code=1, log=_annotation(SETUP_TITLE))
    assert got["ok"] is False
    assert got["excused"] == [KNOWN] and got["unexcused"] == [f"{FILE} > Setup"], got


def test_r2_f1_an_afterall_failure_in_the_quarantined_tests_own_describe_fails(tmp_path):
    """The describe already fails through the quarantined test, so only the annotation
    shows its own error."""
    _quarantine(tmp_path, [_entry(KNOWN)])
    report = _report(tmp_path, [(FILE, [_test("known", "failed")])])
    title = "src/features/chat/__tests__/Chat.test.tsx > Chat"
    got = _verdict(tmp_path, report, exit_code=1, log=_annotation(title))
    assert got["ok"] is False and got["unexcused"] == [f"{FILE} > Chat"], got


def test_r2_f1_an_empty_describe_beside_a_quarantined_test_fails(tmp_path):
    _quarantine(tmp_path, [_entry(KNOWN)])
    got = _verdict(tmp_path, _describe_failure(tmp_path, setup_tests=False), exit_code=1)
    assert got["ok"] is False and got["errors"], got


def test_r2_f1_an_entry_naming_that_exact_suite_excuses_it(tmp_path):
    _quarantine(tmp_path, [_entry(KNOWN), _entry(f"{FILE} > Setup")])
    got = _verdict(tmp_path, _describe_failure(tmp_path), exit_code=1, log=_annotation(SETUP_TITLE))
    assert got["ok"] is True and got["unexcused"] == [], got


def test_r2_f1_an_entry_naming_another_suite_does_not(tmp_path):
    _quarantine(tmp_path, [_entry(KNOWN), _entry(f"{FILE} > Other")])
    got = _verdict(tmp_path, _describe_failure(tmp_path), exit_code=1, log=_annotation(SETUP_TITLE))
    assert got["ok"] is False


@pytest.mark.parametrize("log", ["", _annotation(SETUP_TITLE)], ids=["no-log", "annotated"])
def test_r2_f1_a_whole_file_entry_excuses_its_suite_failures(tmp_path, log):
    _quarantine(tmp_path, [_entry(FILE)])
    got = _verdict(tmp_path, _describe_failure(tmp_path), exit_code=1, log=log)
    assert got["ok"] is True, got


def test_r2_f1_a_report_without_the_failed_suite_count_fails(tmp_path):
    _quarantine(tmp_path, [_entry(KNOWN)])
    report = _report(tmp_path, [(FILE, [_test("known", "failed")])])
    doc = json.loads(report.read_text(encoding="utf-8"))
    del doc["numFailedTestSuites"]
    report.write_text(json.dumps(doc), encoding="utf-8")
    got = _verdict(tmp_path, report, exit_code=1)
    assert got["ok"] is False and got["errors"], got


def test_r2_f1_the_quarantined_control_still_passes(tmp_path):
    """No suite-level failure: the quarantined identity alone is excused."""
    _quarantine(tmp_path, [_entry(KNOWN)])
    report = _report(tmp_path, [(FILE, [_test("known", "failed")])])
    got = _verdict(tmp_path, report, exit_code=1, log=_annotation(KNOWN.removeprefix("frontend/")))
    assert got["ok"] is True and got["excused"] == [KNOWN], got


# ------------------------- amendment: the non-Error throw (T2 third review, F1)
#
# An `afterAll` in an ancestor describe of a quarantined test that throws a stackless
# value: the describe already fails through the quarantined test, so the report counts
# no extra failed suite, and the github-actions reporter writes no annotation (no stack
# frame). Only the default reporter's "Failed Suites" section lists that describe, as
# Vitest 4.1.4 `printErrorsSummary` prints it (stderr, captured by `2>&1 | tee`).

NESTED = f"{FILE} > Outer > Inner > known"
REL = FILE.removeprefix("frontend/")


def _banner(text):
    return f"\x1b[31m⎯⎯⎯⎯⎯⎯\x1b[39m\x1b[1m\x1b[41m {text} \x1b[49m\x1b[22m\x1b[31m⎯⎯⎯⎯⎯⎯\x1b[39m"


def _fail_line(*names):
    return "\x1b[41m\x1b[1m FAIL \x1b[22m\x1b[49m " + "\x1b[2m > \x1b[22m".join(names)


def _default_log(suites, tests=(NESTED.removeprefix("frontend/").split(" > "),)):
    lines = [" Test Files  1 failed (1)", ""]
    total, n = len(suites) + len(tests), 0
    if suites:
        lines += ["", _banner(f"Failed Suites {len(suites)}"), ""]
        for names in suites:
            n += 1
            lines += [_fail_line(*names), "\x1b[31mUnknown Error: teardown\x1b[39m"]
            lines += [f"\x1b[31m\x1b[2m⎯⎯⎯⎯[{n}/{total}]⎯\x1b[22m\x1b[39m", ""]
    if tests:
        lines += ["", _banner(f"Failed Tests {len(tests)}"), ""]
        for names in tests:
            n += 1
            lines += [_fail_line(*names), "AssertionError: expected 1 to be 2"]
            lines += [f"\x1b[31m\x1b[2m⎯⎯⎯⎯[{n}/{total}]⎯\x1b[22m\x1b[39m", ""]
    return "\n".join(lines) + "\n"


def _nested_report(tmp_path):
    return _report(tmp_path, [(FILE, [_test("known", "failed", ("Outer", "Inner"))])])


def test_amend_a_non_error_throw_in_an_ancestor_describe_fails(tmp_path):
    """RED first: the suite appears only in the default reporter's Failed Suites."""
    _quarantine(tmp_path, [_entry(NESTED)])
    report = _nested_report(tmp_path)
    assert _verdict(tmp_path, report, exit_code=1, log=_default_log([]))["ok"] is True
    got = _verdict(tmp_path, report, exit_code=1, log=_default_log([(REL, "Outer")]))
    assert got["ok"] is False
    assert got["excused"] == [NESTED] and got["unexcused"] == [f"{FILE} > Outer"], got


def test_amend_an_entry_naming_that_suite_or_its_file_excuses_it(tmp_path):
    log = _default_log([(REL, "Outer")])
    _quarantine(tmp_path, [_entry(NESTED), _entry(f"{FILE} > Outer")])
    assert _verdict(tmp_path, _nested_report(tmp_path), exit_code=1, log=log)["ok"] is True
    _quarantine(tmp_path, [_entry(FILE)])
    assert _verdict(tmp_path, _nested_report(tmp_path), exit_code=1, log=log)["ok"] is True
    _quarantine(tmp_path, [_entry(NESTED), _entry(f"{FILE} > Other")])
    assert _verdict(tmp_path, _nested_report(tmp_path), exit_code=1, log=log)["ok"] is False


def test_amend_a_failed_suite_with_a_location_or_an_uncoloured_log_is_read(tmp_path):
    _quarantine(tmp_path, [_entry(NESTED)])
    plain = re.sub(r"\x1b\[[0-9;]*m", "", _default_log([(f"{REL}:3:1", "Outer")]))
    got = _verdict(tmp_path, _nested_report(tmp_path), exit_code=1, log=plain)
    assert got["ok"] is False and got["unexcused"] == [f"{FILE} > Outer"], got


def test_amend_failed_tests_are_not_read_as_failed_suites(tmp_path):
    """The Failed Tests section lists the quarantined test itself: it stays excused."""
    _quarantine(tmp_path, [_entry(NESTED)])
    got = _verdict(tmp_path, _nested_report(tmp_path), exit_code=1, log=_default_log([]))
    assert got["ok"] is True and got["unexcused"] == [], got


def test_amend_log_is_a_required_argument(tmp_path):
    _quarantine(tmp_path, [])
    report = _report(tmp_path, [(FILE, [_test("a", "passed")])])
    with pytest.raises(TypeError):
        _m().vitest_verdict(report, exit_code=0, root=tmp_path)
