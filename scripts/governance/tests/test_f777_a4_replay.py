"""#777 T2a (PRD CI6; Tech Spec § Design T2, "Facts the replay established") —
the historical replay proof of the A4 path rule.

The five changed-path lists were captured once with
``git diff --name-only --no-renames <range>`` into ``replay/*.txt`` (the #763 and
#690 commits are reachable only from non-integration refs, so the lists are
committed, not recomputed). For each case the rule (`dia_ci_select.select`) must:

* not fail closed — the guard is selected by a clause, never by the full corpus;
* select the tree each named guard lies in: its service, with a test tree, or
  the always set for ``platform_tests/``;
* leave each guard runnable by push CI: no module-level ``pytestmark`` the push
  expression excludes, and no quarantine entry of its service.

#763-T7 is selected **only** through D-1/A′: its diff touches ledger-executor
and documentation, nothing under orders-service and no fan-out path.

That the selected guards actually *execute* is T2b's one-time acceptance
artifact, not this test.

#798 T2 (PRD C7; tech spec §1 "Regression cases") extends the proof to R1-R18. R1-R5
are the five replays above and select exactly what they selected at ``a5efda96``.
R6a-R16 pin the selection the tech spec §1 tables state, including the cross-tree
reader rows, and each asserts the coverage-job branch: ``corpus`` is true only when a
code path (``service``, ``fan-out`` or a fail-closed ``full``) selected a service, and
otherwise the coverage job runs the always set. R17 and R18 make the completeness guard
(``test_f798_cross_tree_readers``) fail on an unmapped and on an unannotated reader.
"""

from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
CASES_DIR = Path(__file__).resolve().parent / "fixtures" / "f777" / "replay"
sys.path.insert(0, str(GOV_DIR))

_SHAPE = importlib.import_module("test_f777_t2_select")  # the synthetic repository shape, as a fixture
ROOT = _SHAPE.fixture_tree()


@pytest.fixture(autouse=True)
def _working_tree(monkeypatch):
    monkeypatch.setattr(importlib.import_module("dia_ci_select"), "ROOT", ROOT)


PUSH_EXCLUDED = re.compile(r"^pytestmark\s*=.*\b(integration|live_service|browser)\b", re.M)

ADMIN = "services/orders-service/tests/unit/"
EXECUTOR = "services/ledger-executor/tests/unit/"
CASES = {
    "763-T5": [
        ADMIN + "test_schema_supply.py",
        ADMIN + "test_profile_supply.py",
        ADMIN + "test_family_registry.py",
    ],
    "763-T3": [
        EXECUTOR + "test_safety_sweep.py",
        EXECUTOR + "test_refusal_taxonomy.py",
        EXECUTOR + "test_no_connector.py",
        EXECUTOR + "test_adversarial_suite.py",
    ],
    "763-T7": [ADMIN + "test_connector_state.py"],
    "690-T1": ["platform_tests/test_released_contracts.py"],
    "pricing-engine-only": [],
}
ALL = sorted(p.name for p in (ROOT / "services").iterdir() if p.is_dir())  # the fixture tree
# R1-R5: the selection at a5efda96, unchanged by #798.
EXPECTED_SERVICES = {
    "763-T5": ALL,
    "763-T3": ["ledger-executor", "orders-service"],
    "763-T7": ["ledger-executor", "orders-service"],
    "690-T1": ALL,
    "pricing-engine-only": ["pricing-engine"],
}


def _m():
    try:
        return importlib.import_module("dia_ci_select")
    except ModuleNotFoundError:
        pytest.fail("scripts/governance/dia_ci_select.py does not exist (#777 T2a, PRD CI6)")


def _changed(case: str) -> list:
    text = (CASES_DIR / f"{case}.txt").read_text(encoding="utf-8")
    paths = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    assert paths, f"replay case {case} has no changed paths"
    return paths


def _selected_tree(selection, guard: str) -> bool:
    status = {s["name"]: s["status"] for s in selection["services"]}
    parts = guard.split("/")
    if parts[0] == "services":
        return status.get(parts[1]) == "tests"
    return parts[0] == "platform_tests" and parts[-1].startswith("test_")


@pytest.mark.parametrize("case", sorted(CASES))
def test_replay_selects_every_named_guard(case):
    m = _m()
    sel = m.select(_changed(case))
    assert sel["full"] is False, f"{case}: selected only by failing closed"
    for guard in CASES[case]:
        path = ROOT / guard
        assert path.is_file(), f"{case}: guard {guard} is not in the tree"
        assert _selected_tree(sel, guard), f"{case}: {guard} lies in no selected tree"
        assert not PUSH_EXCLUDED.search(
            path.read_text(encoding="utf-8")
        ), f"{case}: {guard} carries a module-level marker push CI excludes"
        if guard.startswith("services/"):
            svc, rel = guard.split("/", 2)[1:]
            args = m.quarantine_args(svc)
            assert rel not in args and not [
                a for a in args if a.startswith(rel + "::")
            ], f"{case}: {guard} is quarantined"
    names = [s["name"] for s in sel["services"]]
    assert names == EXPECTED_SERVICES[case], f"{case}: the a5efda96 selection changed"
    if case == "pricing-engine-only":
        assert {s["status"] for s in sel["services"]} == {"tests"}
    assert sel["corpus"] is True, f"{case}: a code path keeps the coverage corpus"
    assert sel["frontend"] is False, f"{case}: no frontend path"


def test_763_t7_is_selected_through_d1_a_prime_only():
    m = _m()
    changed = _changed("763-T7")
    clauses = {m.classify(p) for p in changed}
    assert clauses <= {"service", "always"}, "no fan-out or fail-closed path in the diff"
    services = {p.split("/")[1] for p in changed if m.classify(p) == "service"}
    assert services == {"ledger-executor"}, "the diff touches no orders-service path"
    names = [s["name"] for s in m.select(changed)["services"]]
    assert names == ["ledger-executor", "orders-service"]


# ---------------------------------------------------------------------------
# #798 R6a-R16: the tech spec §1 regression cases
# ---------------------------------------------------------------------------

DE, ADMIN = "pricing-engine", "orders-service"
CIS, EXECUTOR = "identity-service", "ledger-executor"
INGEST = "ingest-service"
TSX = "frontend/src/features/chat/components/X.tsx"
NEW_PRD = "Docs/features/9999/PRD.md"  # a planning folder absent from the tree
NEW_SCRIPT = "Docs/features/9999/evidence/probe.sh"
CANONICAL = "Docs/codebase-state.md"

# case: (changed paths, services, frontend suite, coverage corpus)
R_CASES = {
    "R6a-frontend-ts": (["frontend/src/features/chat/store/x.ts"], [], True, False),
    "R6b-frontend-tsx": ([TSX], [ADMIN], True, False),
    "R7-tsx-and-new-planning-folder": ([TSX, NEW_PRD], [ADMIN], True, False),
    # the tracked-code enumerator skips Docs/; the tracked-config one does not.
    "R7b-new-planning-folder-script": ([NEW_SCRIPT], [EXECUTOR], False, False),
        "R8-794-shape": ([TSX, NEW_PRD, CANONICAL], [ADMIN], True, False),
    "R9-canonical-docs": (
        ["Docs/invariants.md", "Docs/glossary.md"],
        # ingest-service's invariants test reads Docs/invariants.md (its reader row).
        [INGEST],
        False,
        False,
    ),
    "R10-existing-feature-spec": (
        ["Docs/features/101/tech-spec.md"],
        [ADMIN],
        False,
        False,
    ),
    "R11-governance-docs-and-skills": (
        ["Docs/governance/x.md", "skills/implement/SKILL.md"],
        [],
        False,
        False,
    ),
    "R12-governance-code": (["scripts/governance/dia_lock.py"], [ADMIN, DE], False, False),
    "R13-python-only": (["services/orders-service/routes/x.py"], [ADMIN], False, True),
    "R14-mixed": (
        ["frontend/src/features/ops/pages/x.tsx", "services/pricing-engine/x.py", CANONICAL],
        [ADMIN, DE],
        True,
        True,
    ),
}


def _case(changed):
    sel = _m().select(changed)
    return sel, [s["name"] for s in sel["services"]]


@pytest.mark.parametrize("case", sorted(R_CASES))
def test_r6_to_r14_select_the_tech_spec_services_and_coverage_branch(case):
    changed, services, frontend, corpus = R_CASES[case]
    sel, names = _case(changed)
    assert sel["full"] is False, case
    assert names == services, case
    assert sel["frontend"] is frontend, case
    assert sel["corpus"] is corpus, f"{case}: the coverage-job branch"


def test_r7_an_ordinary_markdown_planning_change_adds_nothing():
    sel, names = _case([NEW_PRD])
    assert (names, sel["frontend"], sel["corpus"]) == ([], False, False)
    assert _case([TSX, NEW_PRD])[1] == _case([TSX])[1]


def test_r7b_a_new_folder_is_not_exempt():
    _sel, names = _case([NEW_SCRIPT])
    assert names, "a script in a new folder selects the services whose rows match it"


def test_r15_an_undeterminable_diff_is_the_full_corpus(tmp_path):
    m = _m()
    assert m.changed_paths(tmp_path, "HEAD") is None, "a git failure is undeterminable"
    for changed in (None, []):
        sel = m.select(changed)
        assert sel["full"] is True
        assert [s["name"] for s in sel["services"]] == ALL
        assert sel["frontend"] is True, "the full corpus includes the frontend suite"
        assert sel["corpus"] is True


def test_r15_a_fail_closed_path_beside_frontend_is_still_full():
    sel, names = _case([TSX, ".github/workflows/ci-cd.yml"])
    assert sel["full"] is True and names == ALL and sel["corpus"] is True


# R16: one path per reader row, matching that row alone (tech spec §1 table, as completed).
R16 = {
    "frontend/src/*.tsx": ("frontend/src/features/chat/components/Y.tsx", [ADMIN]),
    "frontend/src/api/orders/ordersApi.ts": ("frontend/src/api/orders/ordersApi.ts", [ADMIN]),
    "frontend/src/features/ingest/": ("frontend/src/features/ingest/types/runs.ts", [INGEST]),
    "frontend/e2e/": ("frontend/e2e/path-a.spec.ts", [DE]),
    "Docs/invariants.md": ("Docs/invariants.md", [INGEST]),
    "Docs/runbooks/": ("Docs/runbooks/operations.md", [DE]),
    "Docs/architecture/": ("Docs/architecture/x-companion-spec.md", [CIS, EXECUTOR, DE]),
    "Docs/features/101/": ("Docs/features/101/completion-record.md", [ADMIN]),
    "platform_tests/": ("platform_tests/test_released_contracts.py", [ADMIN, DE]),
    "scripts/ingest_migrate.": ("scripts/ingest_migrate.md", [INGEST, DE]),
    "pattern:scripts": ("scripts/governance/README.md", [DE]),
    "pattern:tracked-code": (".claude/hooks/x.py", [ADMIN]),
    "pattern:tracked-config": ("skills/x/run.sh", [EXECUTOR]),
}


def test_r16_every_reader_row_is_exercised():
    assert set(R16) == set(_m().CROSS_TREE_READERS), "R16 covers every reader row"


@pytest.mark.parametrize("row", sorted(R16))
def test_r16_each_row_alone_selects_exactly_its_services(row):
    m = _m()
    path, services = R16[row]
    assert m.readers(path) == [row], f"{path} must match {row!r} alone"
    sel, names = _case([path])
    assert sel["full"] is False and names == services, row
    assert sel["corpus"] is False, f"{row}: a reader-only selection runs the always set"
    assert all(row in s["reasons"] for s in sel["services"]), sel["services"]


def test_r16_reader_rows_never_apply_inside_services_shared_or_db():
    m = _m()
    for path in ("services/pricing-engine/x.py", "shared/x.py", "db/migrations/1.sql"):
        assert m.readers(path) == [], path


# ---------------------------------------------------------------------------
# R17 / R18: the completeness guard fails on a gap
# ---------------------------------------------------------------------------


def _guard():
    return importlib.import_module("test_f798_cross_tree_readers")


def test_r17_the_guard_fails_on_an_unmapped_reader():
    m, guard = _m(), _guard()
    path = "services/gateway-service/gateway_tests/test_reads_invariants.py"
    text = 'TEXT = (ROOT / "Docs/invariants.md").read_text()\n'
    annotated = {**m.CROSS_TREE_ANNOTATIONS, path: ("Docs/invariants.md",)}
    found = guard.violations({path: text}, annotated, m.CROSS_TREE_READERS)
    assert found and "does not select gateway-service" in found[0], found
    found = guard.violations({path: text}, m.CROSS_TREE_ANNOTATIONS, m.CROSS_TREE_READERS)
    assert found and "no annotation" in found[0], found


@pytest.mark.parametrize(
    "text",
    [
        'out = subprocess.run(["git", "ls-files"], capture_output=True)\n',
        'SRC = ROOT / "frontend" / "src"\n',
    ],
    ids=["git-ls-files", "frontend-token"],
)
def test_r18_the_guard_fails_on_an_unannotated_reader(text):
    m, guard = _m(), _guard()
    path = "services/orders-service/tests/unit/test_new_reader.py"
    found = guard.violations({path: text}, m.CROSS_TREE_ANNOTATIONS, m.CROSS_TREE_READERS)
    assert found and "no annotation" in found[0], found


# Review F3 (correction 1): sfdq/pin.py parses every tracked *.txt and *.in as a possible
# requirements surface (`_REQUIREMENT_SUFFIXES`), beside its script, Dockerfile and
# manifest suffixes; the row covers exactly those, and nothing broader.
TRACKED_CONFIG_READ = [
    "scripts/governance/requirements.txt",
    "Docs/features/9999/evidence/requirements.txt",
    "skills/x/notes.txt",
    "frontend/requirements-dev.txt",
    "scripts/governance/constraints.in",
    "skills/x/run.sh",
    "Docs/x/Dockerfile.ci",
    "skills/x/pyproject.toml",
]
TRACKED_CONFIG_NOT_READ = [
    "Docs/features/9999/notes.md",
    "frontend/src/data.json",
    "skills/x/config.toml",
    "Docs/x/report.csv",
    "skills/x/SKILL.md",
]


@pytest.mark.parametrize("path", TRACKED_CONFIG_READ)
def test_f3_tracked_config_covers_what_pin_survey_reads(path):
    m = _m()
    assert "pattern:tracked-config" in m.readers(path), path
    assert EXECUTOR in _case([path])[1], path


@pytest.mark.parametrize("path", TRACKED_CONFIG_NOT_READ)
def test_f3_tracked_config_is_no_broader_than_its_reader(path):
    assert "pattern:tracked-config" not in _m().readers(path), path
