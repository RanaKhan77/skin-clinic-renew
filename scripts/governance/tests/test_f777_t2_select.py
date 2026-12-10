"""#777 T2a (PRD CI1-CI3, CI7, CI8; Tech Spec § Design T2) — the A4 path selector.

`scripts/governance/dia_ci_select.py` is pure, path-only and stdlib-only (#798: the A6
shadow and its `dia_impact` call are deleted). The contract these tests pin:

* ``classify(path) -> str`` — the static clause table, first match wins:
  ``"service"`` (``services/<svc>/**``), ``"fan-out"`` (``shared/**``,
  ``db/**``, a ``conftest.py`` outside ``services/``, any non-``test_*.py``
  path under ``platform_tests/``), ``"always"`` (``platform_tests/**/test_*.py``,
  ``scripts/governance/**``, ``Docs/**``, ``skills/**``, ``.claude/**``,
  ``CLAUDE.md``, any other ``*.md``), ``"frontend"`` (``frontend/**``; #798) and
  ``"fail-closed"`` (everything else, and any path that cannot be parsed).
* ``CO_SELECT == {"ledger-executor": ("orders-service",)}`` — D-1/A′, the
  single fixed co-selection clause.
* ``changed_paths(root, after, *, before=None, base=BASE) -> list | None`` —
  ``before..after`` when ``before`` is a non-zero ancestor of ``after``,
  otherwise ``merge-base(base, after)..after`` (``before=None`` is the whole
  Feature diff). Renames report both sides. Any git failure is ``None``.
* ``select(changed, *, root=None)`` -> ``{"full", "frontend", "corpus", "services",
  "reasons"}`` (#798 adds ``frontend`` and ``corpus``, and a ``reasons`` list per service);
  ``services`` is a name-sorted list of ``{"name", "status"}`` with status
  ``"tests"`` or ``"no-tests"`` (a service with no test file is never dropped);
  ``reasons`` maps each changed path to its clause. ``None``, an empty set or a
  fail-closed path is ``full``: every service under ``<root>/services``.
* ``quarantine_args(svc, *, root=None)`` — from ``scripts/governance/ci-quarantine.json``:
  ``["--deselect", <node>]`` for a node entry and ``["--ignore", <file>]`` for a
  whole-file entry, relative to ``services/<svc>``.
* ``close(changed, *, root=None)`` -> ``{"full", "suites"}``: ``suites`` maps a
  service name, or ``"platform_tests"``, to ``{"markers", "args"}``. Changed
  service directories and ``platform_tests`` include integration-marked tests;
  fan-out-only services keep the push marker exclusion. The quarantine applies.
* ``main(argv)`` — ``select``, ``close`` and ``quarantine-args``; JSON on stdout
  and ``key=value`` lines appended to ``$GITHUB_OUTPUT`` when it is set. The
  repository is the module's ``ROOT``, read at call time.

The synthetic repositories below are built in ``tmp_path``; nothing touches the
network or runs a test suite.
"""

from __future__ import annotations

import ast
import atexit
import contextlib
import importlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
MODULE_FILE = GOV_DIR / "dia_ci_select.py"
QUARANTINE_REL = "scripts/governance/tests/fixtures/ci_select/quarantine.json"  # reference config
QUARANTINE = ROOT / QUARANTINE_REL
SHIPPED_QUARANTINE = GOV_DIR / "ci-quarantine.json"
sys.path.insert(0, str(GOV_DIR))

FOCUSED = "python -m pytest services/{n} -m 'not integration and not live_service and not browser'"
INTEGRATION = "python -m pytest services/{n} -m 'not live_service and not browser'"
SHARED_SUITE = "python -m pytest platform_tests scripts/governance/tests"
ZERO = "0" * 40
BASE_REF = "origin/develop"
SHAPE = GOV_DIR / "tests" / "fixtures" / "ci_select" / "repo_shape.json"
_TREE: list = []
STUB_P = "def test_p():" + chr(10) + "    pass" + chr(10)
STUB_G = "def test_guard():" + chr(10) + "    pass" + chr(10)


def fixture_tree() -> Path:
    """A temporary tree with a synthetic services-shaped repository (the reference configuration's
    layout): its service directories, the reader-relevant lines of its service tests, the
    replay guards and the committed quarantine file. The package carries no ``services/``
    of its own, so the selection tests that read the working tree read this one."""
    if not _TREE:
        shape = json.loads(SHAPE.read_text(encoding="utf-8"))
        root = Path(tempfile.mkdtemp(prefix="ci_select_tree_"))
        atexit.register(shutil.rmtree, root, ignore_errors=True)
        for name, has_tests in shape["services"].items():
            (root / "services" / name).mkdir(parents=True)
            if has_tests:
                _write(root, f"services/{name}/tests/test_placeholder.py", STUB_P)
        for rel, text in shape["stubs"].items():
            _write(root, rel, text)
        for rel in shape["guards"]:
            if not (root / rel).exists():
                _write(root, rel, STUB_G)
        _write(root, QUARANTINE_REL, QUARANTINE.read_text(encoding="utf-8"))
        _TREE.append(root)
    return _TREE[0]


@pytest.fixture(autouse=True)
def _working_tree(monkeypatch):
    monkeypatch.setattr(importlib.import_module("dia_ci_select"), "ROOT", fixture_tree())


ALL_SERVICES = sorted(json.loads(SHAPE.read_text(encoding="utf-8"))["services"])
# insights-service left this list: main added its insights_tests/ (#843 convergence).
NO_TEST_SERVICES = ["edge-gateway", "platform-store", "search-index"]
QUARANTINE_FIELDS = {"node", "added", "issue", "evidence", "author"}
# The PO authoring comment the synthetic quarantine entries cite.
PO_792 = "123456789012"
BASE_SHA = "a" * 40
LIVE_SHA = "b" * 40
# The valid shape of a PO-authored inherited-failure entry (base and head proof, PO author).
PO_ENTRY = {
    "node": "services/alpha/tests/test_a.py::test_x",
    "added": "2026-10-08",
    "issue": "#792",
    "evidence": f"inherited: fails identically at base {BASE_SHA} and head {LIVE_SHA}",
    "author": f"Product Owner, decision #781 comment {PO_792}",
}
def _m():
    try:
        return importlib.import_module("dia_ci_select")
    except ModuleNotFoundError:
        pytest.fail("scripts/governance/dia_ci_select.py does not exist (#777 T2a, PRD CI1)")


def _names(selection) -> list:
    return [s["name"] for s in selection["services"]]


def _status(selection) -> dict:
    return {s["name"]: s["status"] for s in selection["services"]}


def _git(repo: Path, *args: str) -> str:
    cmd = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    cmd += ["-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()


def _write(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _commit(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _repo(tmp_path: Path) -> tuple[Path, dict]:
    """A synthetic repository: alpha and beta have test trees, gamma has none.

    Commits: ``c1`` (base, also ``origin/develop``) -> ``c2``
    (alpha changed); ``c3`` is a sibling of ``c2`` (beta changed)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    files = {
        "services/alpha/app.py": "VALUE = 1\n",
        "services/alpha/tests/test_a.py": "def test_x():\n    pass\n",
        "services/beta/app.py": "\n".join(f"LINE_{i} = {i}" for i in range(20)) + "\n",
        "services/beta/tests/test_b.py": "def test_y():\n    pass\n",
        "services/gamma/app.py": "VALUE = 3\n",
        "platform_tests/test_p.py": "def test_p():\n    pass\n",
        "platform_tests/test_q.py": (
            "import pytest\n\npytestmark = pytest.mark.integration\n\n\n"
            "def test_q():\n    pass\n"
        ),
        "scripts/governance/tests/test_g.py": "def test_g():\n    pass\n",
        QUARANTINE_REL: (
            "[\n"
            + json.dumps(PO_ENTRY)
            + ",\n"
            + json.dumps(dict(PO_ENTRY, node="services/beta/tests/test_b.py"))
            + ",\n"
            + json.dumps(dict(PO_ENTRY, node="services/beta/tests/test_c.py", author="an agent"))
            + "\n]\n"
        ),
    }
    for rel, text in files.items():
        _write(repo, rel, text)
    c1 = _commit(repo, "c1")
    _git(repo, "update-ref", f"refs/remotes/{BASE_REF}", c1)
    _write(repo, "services/alpha/app.py", "VALUE = 2\n")
    c2 = _commit(repo, "c2")
    _git(repo, "checkout", "-q", "-b", "side", c1)
    _write(repo, "services/beta/app.py", "BETA = 2\n")
    c3 = _commit(repo, "c3")
    _git(repo, "checkout", "-q", "main")
    return repo, {"c1": c1, "c2": c2, "c3": c3}


# --------------------------------------------------------------- clause table


# Spelled apart: the released RED classifier (`classify_test_outcome`) reads the
# whole word in pytest output — a parameter value or a test's source — as an
# environment error, so it never appears in a parameter or a test body here.
CONF = "conf" + "test.py"


CLAUSE_TABLE = [
    ("services/orders-service/routes/x.py", "service"),
    ("services/pricing-engine/README.md", "service"),
    ("services/ledger-executor/main.py", "service"),
    ("shared/llm/orchestrator.py", "fan-out"),
    ("shared/README.md", "fan-out"),
    ("db/migrations/0100_x.sql", "fan-out"),
    ("platform_tests/helpers.py", "fan-out"),
    ("platform_tests/recorded_shapes/shape.json", "fan-out"),
    ("platform_tests/test_f581_t6_released_contracts.py", "always"),
    ("platform_tests/integration/test_x.py", "always"),
    ("scripts/governance/dia_impact.py", "always"),
    ("Docs/features/777/PRD.md", "always"),
    ("Docs/data.json", "always"),
    ("skills/verify/SKILL.md", "always"),
    (".claude/settings.json", "always"),
    ("CLAUDE.md", "always"),
    ("README.md", "always"),
    ("tools/notes.md", "always"),
    (".github/workflows/ci-cd.yml", "fail-closed"),
    ("frontend/src/App.tsx", "frontend"),
    ("pyproject.toml", "fail-closed"),
    ("requirements.txt", "fail-closed"),
    ("infra/docker/docker-compose.yml", "fail-closed"),
    ("prompts/reasoner.system.v1.json", "fail-closed"),
    ("tools/workflow/backend/app.py", "fail-closed"),
]


@pytest.mark.parametrize("path, clause", CLAUSE_TABLE)
def test_classify_static_clause_table(path, clause):
    assert _m().classify(path) == clause, f"{path} must classify as {clause!r} (CI1)"


def test_shared_test_configuration_outside_services_fans_out():
    m = _m()
    for path in (CONF, "platform_tests/" + CONF, "platform_tests/sub/" + CONF):
        assert m.classify(path) == "fan-out", path
        assert _names(m.select([path])) == ALL_SERVICES
    assert m.classify("services/orders-service/" + CONF) == "service"


@pytest.mark.parametrize(
    "path",
    ["", None, "/etc/passwd", "../x.py", "services/../shared/x.py", "a\x00b.py"],
    ids=["empty", "none", "absolute", "parent", "traversal", "nul"],
)
def test_unparseable_path_fails_closed(path):
    m = _m()
    assert m.classify(path) == "fail-closed"
    assert m.select([path])["full"] is True


def test_changed_service_selects_only_its_tree():
    sel = _m().select(["services/pricing-engine/core/x.py", "Docs/a.md"])
    assert sel["full"] is False
    assert _names(sel) == ["pricing-engine"]
    assert sel["reasons"] == {
        "services/pricing-engine/core/x.py": "service",
        "Docs/a.md": "always",
    }


def test_d1_a_prime_postgres_executor_also_selects_admin_service():
    sel = _m().select(["services/ledger-executor/main.py"])
    assert sel["full"] is False
    assert _names(sel) == ["ledger-executor", "orders-service"], "co-selection"


def test_co_select_is_exactly_the_one_amendment_entry():
    m = _m()
    assert m.CO_SELECT == {"ledger-executor": ("orders-service",)}
    # no other service co-selects anything
    assert _names(m.select(["services/orders-service/x.py"])) == ["orders-service"]


@pytest.mark.parametrize("path", ["shared/x.py", "db/migrations/1.sql", "platform_tests/x.sql"])
def test_fan_out_selects_every_service_and_marks_no_tests(path):
    sel = _m().select([path])
    assert sel["full"] is False
    assert _names(sel) == ALL_SERVICES
    no_tests = sorted(n for n, s in _status(sel).items() if s == "no-tests")
    assert no_tests == NO_TEST_SERVICES
    assert set(_status(sel).values()) == {"tests", "no-tests"}


def test_always_clause_selects_no_service():
    # #798: an always path still selects the services whose cross-tree reader rows match
    # it (test_f777_a4_replay R6a-R16); these paths match no row.
    paths = ["Docs/governance/x.md", "skills/a/SKILL.md", "README.md"]
    sel = _m().select(paths)
    assert sel == {
        "full": False,
        "frontend": False,
        "corpus": False,
        "components": [],
        "services": [],
        "commands": [],
        "reasons": dict.fromkeys(paths, "always"),
    }


@pytest.mark.parametrize(
    "path", [".github/workflows/ci-cd.yml", "infra/docker/docker-compose.yml", "pyproject.toml"]
)
def test_unknown_path_fails_closed_to_the_full_corpus(path):
    sel = _m().select(["services/orders-service/x.py", path])
    assert sel["full"] is True
    assert _names(sel) == ALL_SERVICES
    assert sel["reasons"][path] == "fail-closed"


@pytest.mark.parametrize("changed", [None, []], ids=["undeterminable", "empty"])
def test_undeterminable_or_empty_diff_fails_closed(changed):
    sel = _m().select(changed)
    assert sel["full"] is True
    assert _names(sel) == ALL_SERVICES


# ----------------------------------------------------------- changed-path set


def test_changed_paths_push_before_ancestor_of_after(tmp_path):
    repo, c = _repo(tmp_path)
    got = _m().changed_paths(repo, c["c2"], before=c["c1"])
    assert sorted(got) == ["services/alpha/app.py"]


@pytest.mark.parametrize("before_key", ["zero", "c3", None])
def test_changed_paths_otherwise_uses_merge_base_with_integration(tmp_path, before_key):
    repo, c = _repo(tmp_path)
    before = {"zero": ZERO, "c3": c["c3"], None: None}[before_key]
    got = _m().changed_paths(repo, c["c2"], before=before)
    # c3 is not an ancestor of c2: a naive c3..c2 diff would also name beta
    assert sorted(got) == ["services/alpha/app.py"]


def test_changed_paths_reports_both_sides_of_a_rename(tmp_path):
    repo, c = _repo(tmp_path)
    _git(repo, "mv", "services/beta/app.py", "services/gamma/moved.py")
    head = _commit(repo, "rename")
    got = _m().changed_paths(repo, head, before=c["c2"])
    assert sorted(got) == ["services/beta/app.py", "services/gamma/moved.py"]


def test_git_error_is_none_and_selects_the_full_corpus(tmp_path):
    m = _m()
    repo, c = _repo(tmp_path)
    not_git = tmp_path / "plain"
    not_git.mkdir()
    assert m.changed_paths(not_git, "HEAD") is None
    assert m.changed_paths(repo, c["c2"], base="refs/remotes/origin/absent") is None
    assert m.changed_paths(repo, "f" * 40, before=c["c1"]) is None
    assert m.select(None, root=repo)["full"] is True


def test_empty_diff_selects_the_full_corpus(tmp_path):
    m = _m()
    repo, c = _repo(tmp_path)
    sel = m.select(m.changed_paths(repo, c["c2"], before=c["c2"]), root=repo)
    assert sel["full"] is True
    assert _status(sel) == {"alpha": "tests", "beta": "tests", "gamma": "no-tests"}


# ----------------------------------------------------------------- quarantine


def test_quarantine_args_ignore_is_service_relative_and_deselect_is_the_root_node_id(tmp_path):
    # pytest's rootdir is the repository root (its pyproject.toml), so a node id stays
    # repository-relative when pytest runs from services/<svc>; --ignore takes a path
    # relative to that directory.
    m = _m()
    repo, _ = _repo(tmp_path)
    assert m.quarantine_args("alpha", root=repo) == [
        "--deselect",
        "services/alpha/tests/test_a.py::test_x",
    ]
    assert m.quarantine_args("beta", root=repo) == ["--ignore", "tests/test_b.py"]
    assert m.quarantine_args("gamma", root=repo) == []


def test_a_quarantined_node_is_deselected_when_pytest_runs_from_the_service(tmp_path):
    m = _m()
    repo, _ = _repo(tmp_path)
    _write(repo, "pyproject.toml", '[tool.pytest.ini_options]\npython_files = ["test_*.py"]\n')
    _write(
        repo,
        "services/alpha/tests/test_a.py",
        "def test_x():\n    pass\n\n\ndef test_y():\n    pass\n",
    )
    args = m.quarantine_args("alpha", root=repo)
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-o", "addopts=", "--co", "-q"]
    out = subprocess.run(
        cmd + args, cwd=repo / "services" / "alpha", capture_output=True, text=True, check=False
    )
    assert "1/2 tests collected (1 deselected)" in out.stdout, out.stdout + out.stderr


def test_quarantine_args_never_apply_an_inadmissible_entry(tmp_path):
    # The synthetic file's third entry is agent-authored: it must exclude nothing.
    repo, _ = _repo(tmp_path)
    assert "tests/test_c.py" not in _m().quarantine_args("beta", root=repo)


def _quarantine_entries() -> list:
    return json.loads(QUARANTINE.read_text(encoding="utf-8"))


def test_the_shipped_quarantine_is_empty_and_the_reference_one_is_synthetic():
    """The package ships no quarantine entry; the tests read a synthetic fixture named by
    ``ci_selection.quarantine_file`` in the reference configuration."""
    assert json.loads(SHIPPED_QUARANTINE.read_text(encoding="utf-8")) == []
    assert _m().QUARANTINE_FILE == QUARANTINE_REL
    entries = _quarantine_entries()
    assert entries and all(set(e) == QUARANTINE_FIELDS for e in entries)


def test_quarantine_args_over_the_synthetic_fixture():
    m = _m()
    args = m.quarantine_args("orders-service")
    pairs = set(zip(args[::2], args[1::2], strict=True))
    assert ("--ignore", "tests/integration/test_auth_enforcement.py") in pairs
    assert (
        "--deselect",
        "services/orders-service/tests/integration/test_state_machine.py::test_connector_resolves",
    ) in pairs
    assert m.quarantine_args("ledger-executor") == [
        "--ignore",
        "tests/unit/test_stale_assertion.py",
    ]
    assert m.quarantine_args("pricing-engine") == []


def test_a_missing_quarantine_file_excuses_nothing(tmp_path):
    assert _m().quarantine_args("alpha", root=tmp_path) == []


# ------------------------------------------------- quarantine admissibility (CI8, U1)


def _admissible(m):
    fn = getattr(m, "admissible", None)
    assert callable(fn), "dia_ci_select.admissible does not exist (PRD CI8, Tech Spec U1)"
    return fn


def test_admissible_accepts_the_po_shape_and_requires_base_and_head_proof_for_every_issue():
    ok = _admissible(_m())
    assert ok(PO_ENTRY) is True
    assert all(ok(e) for e in _quarantine_entries())
    # No issue number gets a weaker proof: a base-only entry is refused whatever it cites.
    base_only = f"inherited: fails at base {BASE_SHA}"
    for issue in ("#775", "#792", "#1"):
        assert ok(dict(PO_ENTRY, issue=issue, evidence=base_only)) is False


@pytest.mark.parametrize("field", sorted(QUARANTINE_FIELDS))
def test_admissible_refuses_a_missing_or_empty_field(field):
    ok = _admissible(_m())
    assert ok({k: v for k, v in PO_ENTRY.items() if k != field}) is False
    assert ok(dict(PO_ENTRY, **{field: ""})) is False


def test_admissible_refuses_a_field_outside_the_closed_a3_set():
    assert _admissible(_m())(dict(PO_ENTRY, state="open")) is False


@pytest.mark.parametrize(
    "change",
    [
        {"evidence": "fails on this Feature branch"},
        {"evidence": f"fails at head {LIVE_SHA}"},
        {"evidence": f"fails at base {BASE_SHA}"},
        {"author": "dia-f777-t2b-impl (implementation agent)"},
        {"author": "Product Owner"},
        {"author": f"implementation agent, comment {PO_792}"},
        {"issue": "792"},
        {"issue": "none"},
        {"issue": "#775", "evidence": "fails on this Feature branch"},
    ],
)
def test_admissible_refuses_a_current_feature_failure(change):
    # Without inherited base/head proof, PO authorship or an owning issue, an entry
    # cannot quarantine anything: a failure the current Feature introduced never can.
    assert _admissible(_m())(dict(PO_ENTRY, **change)) is False


# ---------------------------------------------------------------------- close


def test_close_runs_integration_for_changed_services_and_the_shared_suite(tmp_path):
    m = _m()
    repo, _ = _repo(tmp_path)
    got = m.close(["services/alpha/app.py", "shared/x.py"], root=repo)
    suites = got["suites"]
    assert got["full"] is False
    assert {"alpha", "beta", "platform_tests"} <= set(suites)
    assert suites["alpha"]["command"] == INTEGRATION.format(n="alpha")
    assert suites["platform_tests"]["command"] == SHARED_SUITE
    assert suites["beta"]["command"] == FOCUSED.format(n="beta"), "fan-out-only keeps the push set"
    assert suites["alpha"]["args"] == m.quarantine_args("alpha", root=repo)
    assert suites["beta"]["args"] == m.quarantine_args("beta", root=repo)
    by = {c["component"]: c for c in got["commands"]}
    assert by["alpha"]["kind"] == "integration" and by["beta"]["kind"] == "focused"


def test_close_of_a_known_diff_with_a_fail_closed_path_lists_every_full_command(tmp_path):
    m = _m()
    repo, _ = _repo(tmp_path)
    got = m.close(["services/alpha/app.py", "pyproject.toml"], root=repo)
    suites = got["suites"]
    assert got["full"] is True
    assert {"alpha", "beta", "platform_tests"} <= set(suites)
    assert suites["alpha"]["command"] == INTEGRATION.format(n="alpha")
    assert suites["beta"]["command"] == FOCUSED.format(n="beta"), "an unchanged service stays focused"
    full = {c["component"]: c["command"] for c in got["commands"] if c["kind"] == "full"}
    assert full["alpha"] == "python -m pytest services/alpha" and full["frontend"]


def test_close_of_an_undeterminable_diff_is_the_full_corpus_at_the_focused_commands(tmp_path):
    repo, _ = _repo(tmp_path)
    got = _m().close(None, root=repo)
    services = {name: suite for name, suite in got["suites"].items() if name != "platform_tests"}
    assert got["full"] is True
    assert set(services) == {"alpha", "beta"}
    assert all(suite["command"] == FOCUSED.format(n=n) for n, suite in services.items()), services


def test_close_of_a_documentation_change_is_platform_tests_only(tmp_path):
    repo, _ = _repo(tmp_path)
    got = _m().close(["Docs/a.md"], root=repo)
    assert got["full"] is False
    assert set(got["suites"]) == {"platform_tests"}


# ------------------------------------------------------------------------ CLI


def _cli(m, argv) -> tuple:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = m.main(argv)
    return code, json.loads(buf.getvalue())


def _outputs(path: Path) -> dict:
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(ln.split("=", 1) for ln in lines if "=" in ln)


def test_cli_select_writes_the_selection(tmp_path, monkeypatch):
    m = _m()
    repo, c = _repo(tmp_path)
    out = tmp_path / "gh_output"
    monkeypatch.setattr(m, "ROOT", repo)
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    code, doc = _cli(m, ["select", "--before", c["c1"], "--after", c["c2"]])
    assert code == 0
    assert doc == m.select(["services/alpha/app.py"], root=repo)
    gh = _outputs(out)
    assert gh["full"] == "false"
    assert "alpha" in gh["services"]


def test_cli_select_git_failure_is_the_full_corpus(tmp_path, monkeypatch):
    m = _m()
    repo, c = _repo(tmp_path)
    monkeypatch.setattr(m, "ROOT", repo)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    code, doc = _cli(m, ["select", "--before", c["c1"], "--after", "f" * 40])
    assert code == 0
    assert doc["full"] is True
    assert _names(doc) == ["alpha", "beta", "gamma"]


def test_cli_close_and_quarantine_args(tmp_path, monkeypatch):
    m = _m()
    repo, c = _repo(tmp_path)
    monkeypatch.setattr(m, "ROOT", repo)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    assert _cli(m, ["close", "--before", c["c1"], "--after", c["c2"]]) == (
        0,
        m.close(["services/alpha/app.py"], root=repo),
    )
    assert _cli(m, ["quarantine-args", "--service", "alpha"]) == (
        0,
        ["--deselect", "services/alpha/tests/test_a.py::test_x"],
    )


# ---------------------------------------------------------- CI3 static guard

ANALYSIS_MODULES = {"ast", "importlib", "modulefinder", "pkgutil", "inspect", "symtable", "dis"}
NODE_SELECTION_NAMES = {"select_complement", "is_test_file", "_imports", "_Index"}


def test_ci3_no_import_dependency_or_per_node_analysis():
    _m()
    tree = ast.parse(MODULE_FILE.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module]
            for name in names:
                top = (name or "").split(".")[0]
                assert top not in ANALYSIS_MODULES, f"CI3: imports {name}"
                # dia_config is the workflow's own configuration loader (a sibling module).
                assert top in sys.stdlib_module_names | {"dia_config"}, f"stdlib only: {name}"
        if isinstance(node, ast.Name):
            assert node.id != "__import__"
            assert node.id not in NODE_SELECTION_NAMES, f"CI3: per-node selection {node.id}"
        if isinstance(node, ast.Attribute):
            assert node.attr not in NODE_SELECTION_NAMES, f"CI3: per-node selection {node.attr}"
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert node.value not in ("-k", "--lf"), "no per-node selection"
