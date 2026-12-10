"""#798 T2 (PRD C5; tech spec §1 "The completeness guard") — the cross-tree reader guard.

Service tests read repository files outside their own service: documents, frontend
sources, scripts, ``platform_tests`` and whole-repository enumerations. A4 selects
those services through the static rows ``dia_ci_select.CROSS_TREE_READERS``. This guard
keeps the rows honest. It is deliberately a text scan plus explicit, reviewed
annotations (``dia_ci_select.CROSS_TREE_ANNOTATIONS``): nothing here analyses imports
or dependencies (kernel A14.1).

For every test or test-helper file under ``services/`` (a ``test_*.py``, ``*_test.py``
or ``conftest.py``, or any ``.py`` inside a ``tests`` or ``*_tests`` directory):

1. a quoted repository-root token (``Docs``, ``CLAUDE.md``, ``frontend``, ``scripts``,
   ``skills``, ``.claude``, ``platform_tests``) or a repository enumeration
   (``git ls-files``, ``git grep``) requires an annotation naming the rows it reads;
   an empty annotation is a reviewed statement that the token names no repository
   path outside ``services/`` (its own ``scripts/``, a configuration value);
2. every annotated row exists and selects that file's service;
3. a quoted literal file path under one of those roots is covered by an annotated row.

The table side is checked too: every row is backed by at least one annotation, every
row names real service directories, and every annotation names a file that exists.
"""

from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV_DIR))

# The service tests the guard scans are synthetic: the package carries no ``services/`` tree,
# so the scan runs over the reduced copy in fixtures/ci_select/repo_shape.json (each
# service test file that names a repository path, reduced to the lines the guard reads).
ROOT = importlib.import_module("test_f777_t2_select").fixture_tree()

_ROOTS = r"(?:Docs|CLAUDE\.md|frontend|scripts|skills|\.claude|platform_tests)"
TOKEN = re.compile(rf"""["']{_ROOTS}(?:/[^"'\n]*)?["']""")
ENUMERATION = re.compile(r"""\bls-files\b|["']grep["']|\bgit grep\b""")
LITERAL = re.compile(
    r"""["']((?:Docs|frontend|scripts|skills|\.claude|platform_tests)/[\w.\-/]+|CLAUDE\.md)["']"""
)


def _m():
    try:
        return importlib.import_module("dia_ci_select")
    except ModuleNotFoundError:
        pytest.fail("scripts/governance/dia_ci_select.py does not exist")


def is_service_test(path: str) -> bool:
    parts = path.split("/")
    if parts[0] != "services" or len(parts) < 3 or not parts[-1].endswith(".py"):
        return False
    name = parts[-1]
    if name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py":
        return True
    return any(p == "tests" or p.endswith("_tests") for p in parts[2:-1])


def violations(files: dict, annotations: dict, readers: dict) -> list:
    """Every guard finding for ``{path: text}`` against the annotations and the rows."""
    m = _m()
    found = []
    for path, text in sorted(files.items()):
        service = path.split("/")[1]
        rows = annotations.get(path)
        if rows is None:
            if TOKEN.search(text) or ENUMERATION.search(text):
                found.append(f"{path}: reads a repository path but has no annotation")
            continue
        for row in rows:
            if row not in readers:
                found.append(f"{path}: annotated row {row!r} is not a reader row")
            elif service not in readers[row]:
                found.append(f"{path}: row {row!r} does not select {service}")
        for literal in sorted(set(LITERAL.findall(text))):
            if "." not in literal.rsplit("/", 1)[-1]:
                continue  # a directory or a prefix, not a file
            if not any(row in readers and m.row_matches(row, literal) for row in rows):
                found.append(f"{path}: literal {literal!r} is covered by no annotated row")
    return found


def _service_tests() -> dict:
    files = {}
    for file in (ROOT / "services").rglob("*.py"):
        rel = file.relative_to(ROOT).as_posix()
        if "node_modules" in rel.split("/") or not is_service_test(rel):
            continue
        files[rel] = file.read_text(encoding="utf-8", errors="replace")
    return files


def test_the_guard_passes_on_the_repository():
    m = _m()
    found = violations(_service_tests(), m.CROSS_TREE_ANNOTATIONS, m.CROSS_TREE_READERS)
    assert found == [], "\n".join(found)


def test_every_annotation_names_an_existing_service_test():
    m = _m()
    for path in m.CROSS_TREE_ANNOTATIONS:
        assert is_service_test(path), f"{path} is not a service test or test helper"
        assert (ROOT / path).is_file(), f"stale annotation: {path} does not exist"


def test_every_reader_row_is_backed_by_an_annotated_test():
    m = _m()
    named = {row for rows in m.CROSS_TREE_ANNOTATIONS.values() for row in rows}
    assert set(m.CROSS_TREE_READERS) - named == set(), "rows with no reading test"


def test_every_reader_row_names_real_services():
    m = _m()
    services = {p.name for p in (ROOT / "services").iterdir() if p.is_dir()}
    for row, names in m.CROSS_TREE_READERS.items():
        assert names and set(names) <= services, (row, names)
        assert list(names) == sorted(set(names)), f"{row}: services are sorted and unique"


def test_the_guard_flags_each_kind_of_gap():
    """Not vacuous: each rule fires on a synthetic file."""
    m = _m()
    readers = m.CROSS_TREE_READERS
    path = "services/gateway-service/gateway_tests/test_new.py"
    cases = {
        "no annotation": ({}, 'ROOT / "Docs" / "x.md"'),
        "enumeration": ({}, 'subprocess.run(["git", "ls-files"])'),
        "grep": ({}, 'subprocess.run(["git", "grep", "-l", "x("])'),
        "unknown row": ({path: ("Docs/nowhere/",)}, '"Docs"'),
        "row lacks the service": ({path: ("Docs/glossary.md",)}, '"Docs/glossary.md"'),
        "uncovered literal": ({path: ()}, 'open("Docs/invariants.md")'),
    }
    for name, (annotated, text) in cases.items():
        assert violations({path: text}, annotated, readers), name
    assert violations({path: "x = 1\n"}, {}, readers) == []
