"""#777 T2a: the A4 push-CI path selector (kernel A3, A4, A9.1; PRD CI1-CI3, CI7, CI8).

Pure, path-only and stdlib-only. It uses no import, dependency or per-node analysis
(CI3): a coverage gap is closed by a path clause. (#798: the A6 selection shadow and
``dia_impact`` are deleted; the cross-tree reader rows below replace its purpose.)

#798 T2 (PRD C1-C5; tech spec §1-§3): the ``frontend`` clause, the static cross-tree
reader rows (a changed path outside the component tree and the fan-out roots also selects
every component whose tests read it), ``corpus`` for the coverage-job branch, and the
Vitest verdict over the A3 quarantine.

Layout and commands come from ``ci_selection`` (``components`` with ``paths``/``tests``/
``commands``, and/or ``component_roots``); nothing here assumes a language or a directory
name. A path under no component and no always/fan-out clause is fail-closed: the full set.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import dia_config

ROOT = Path(__file__).resolve().parents[2]


def _tuples(mapping) -> dict:
    return {key: tuple(value) for key, value in dict(mapping or {}).items()}


# Every project-specific value (the base branch, the component layout, the commands, the
# fan-out lists, the integration marker, the cross-tree reader rows, the Micro allowlist) is
# read from the ``ci_selection`` section of the workflow configuration; the code defaults are
# empty, so an unconfigured project fails closed (every path selects the full set).
_CFG = dia_config.section("ci_selection", {}) or {}
_BRANCH = dia_config.section("integration_branch", "")
BASE = f"{_CFG.get('base_remote', 'origin')}/{_BRANCH}"
CO_SELECT = _tuples(_CFG.get("co_select"))  # the fixed co-selection clauses
ALWAYS = tuple(dia_config.prefixes(_CFG.get("always")))
ALWAYS_DOC_SUFFIX = _CFG.get("always_doc_suffix", "")
COMPONENT_ROOTS = tuple(dia_config.component_roots())
FAN_OUT_ROOTS = tuple(dia_config.fan_out_prefixes(also=True))  # CI selection reads both lists
FAN_OUT_FILES = tuple(_CFG.get("fan_out_files", ()))
TEST_SUITE_ROOT = dia_config.norm_prefix(_CFG.get("test_suite_root", ""))
TEST_SUITE_COMMAND = _CFG.get("test_suite_command", "")
TEST_SUITE_FILE_GLOB = _CFG.get("test_suite_file_glob", "")  # empty: every suite file fans out
ROOT_COMMANDS = dict(_CFG.get("root_commands") or {})  # templates for component_roots entries
COMPONENT_TEST_GLOBS = tuple(_CFG.get("component_test_globs", ()))
_INTEGRATION = _CFG.get("integration", {}) or {}
INTEGRATION_GLOBS = tuple(_INTEGRATION.get("file_globs", ()))
QUARANTINE_FILE = _CFG.get("quarantine_file", "")
# The frontend suite's root: the first path of the first component flagged ``frontend``; empty
# when the project configures none (the Vitest verdict then applies to every quarantine node).
FRONTEND_ROOT = next(
    (c["paths"][0] for c in dia_config.ci_components() if c["frontend"] and c["paths"]), ""
)
_FRONTEND_PREFIX = f"{FRONTEND_ROOT}/" if FRONTEND_ROOT else ""
A3_FIELDS = {"node", "added", "issue", "evidence", "author"}
PO_COMMENT = re.compile(r"\b(?:PO|Product Owner)\b.*\b\d{9,}\b")  # the authoring comment
SHA = r"[0-9a-f]{7,40}"
MARKED = re.compile(_INTEGRATION["pattern"]) if _INTEGRATION.get("pattern") else None  # A11
# #798 review F1: Vitest's own unhandled-error report (the default reporter's summary and
# the github-actions reporter's annotation title); its JSON report omits them.
UNHANDLED = re.compile(r"unhandled errors? during the test run|title=Unhandled error", re.I)
ANSI = re.compile(r"\x1b\[[0-9;]*m")
# The github-actions reporter's `::error file=…,title=<file> > <suite path>…::` line; its
# property values escape `%`, CR, LF, `:` and `,`.
ANNOTATION = re.compile(r"^::error (?P<props>[^:\n]*)::", re.M)
# The default reporter's "Failed Suites" section (Vitest 4.1.4 printErrorsSummary): one
# ` FAIL  <file>[:line:col] > <suite path>` line per suite carrying its own error; a file
# line ends ` [ <file> ]`. The section ends at the Failed Tests or Unhandled Errors banner.
SUITES_BANNER = re.compile(r"^⎯*\s*Failed Suites \d+\s*⎯*$")
SECTION_END = re.compile(r"^⎯*\s*(?:Failed Tests \d+|Unhandled Errors?)\b|^\s*Test Files\s")
FAIL_LINE = re.compile(r"^\s*FAIL\s+(?P<name>\S.*?)(?:\s+\[ .* \])?\s*$")
# A5 Micro: a pure path/type allowlist; nothing is ever read.
_MICRO = _CFG.get("micro", {}) or {}
MICRO_ASSET_DIRS = tuple(_MICRO.get("asset_dirs", ()))
MICRO_ASSETS = tuple(_MICRO.get("asset_suffixes", ()))
MICRO_TEXT = tuple(_MICRO.get("text_suffixes", ()))
# per-Feature records (`feature_docs_dir`) are never Micro-eligible; derived, not configured
MICRO_EXCLUDED = (*_MICRO.get("excluded", ()), dia_config.feature_docs_dir() + "/")
MICRO_CANONICAL = tuple(_MICRO.get("canonical_files", ()))
MICRO_NESTED_CANONICAL = _MICRO.get("nested_canonical_name", "")

# #798 C5: the cross-tree reader rows, static data (not a closed vocabulary). A key is a
# ``pattern:`` predicate (``_PATTERNS``), a glob when it holds ``*`` (``fnmatch``: ``*``
# crosses ``/``), or else a path prefix. Every row is backed by the tests annotated in
# CROSS_TREE_ANNOTATIONS; scripts/governance/tests/test_f798_cross_tree_readers.py keeps
# the rows, the annotations and the component tests in step.
CROSS_TREE_READERS = _tuples(_CFG.get("cross_tree_readers"))
_PI = _CFG.get("pattern_inputs", {}) or {}
_SCRIPTS_ROOT = _PI.get("scripts_root", "")
# Scripts with their own reader row; pattern:scripts leaves them to it (one row per path).
_SCRIPT_ROWS = tuple(_PI.get("script_rows", ()))
_CODE_SUFFIXES = tuple(_PI.get("code_suffixes", ()))
_CODE_EXCLUDED_ROOTS = tuple(_PI.get("code_excluded_roots", ()))
_CONFIG_SUFFIXES = tuple(_PI.get("config_suffixes", ()))
_MANIFESTS = tuple(_PI.get("manifests", ()))


def _test_path(parts) -> bool:
    """A test path as the enumerating readers skip it: ``test_*`` or a ``*tests`` dir."""
    return parts[-1].startswith("test_") or any(
        p == "tests" or p.endswith("_tests") for p in parts[:-1]
    )



_PATTERNS = {
    # test_f644_t8 scans every non-test module under scripts/; the seeds, the replay and
    # quality-gate scripts and the smoke runners are read by name. _SCRIPT_ROWS are left to
    # their own rows.
    "pattern:scripts": lambda path, parts: parts[0] == _SCRIPTS_ROOT
    and not _test_path(parts)
    and not path.startswith(_SCRIPT_ROWS),
    # tracked code outside the excluded roots and tests (`git ls-files`).
    "pattern:tracked-code": lambda path, parts: path.endswith(_CODE_SUFFIXES)
    and parts[0] not in _CODE_EXCLUDED_ROOTS
    and "node_modules" not in parts
    and not _test_path(parts),
    # tracked_files (`git ls-files`): scripts, requirement surfaces (*.txt, *.in),
    # Dockerfiles and manifests, anywhere.
    "pattern:tracked-config": lambda path, parts: path.endswith(_CONFIG_SUFFIXES)
    or parts[-1].startswith("Dockerfile")
    or parts[-1] in _MANIFESTS,
}
CROSS_TREE_ANNOTATIONS = _tuples(_CFG.get("cross_tree_annotations"))


component_of = dia_config.component_of  # the one shared lookup (also used by dia_r4)
_SKIP_DIRS = {"node_modules", "vendor", ".git"}


def _in_component_tree(path) -> bool:
    return dia_config.under(path, COMPONENT_ROOTS) or component_of(path) is not None


def _derived(base: str, name: str) -> dict:
    path = f"{base}/{name}"
    return {
        "name": name,
        "paths": [path],
        "tests": [],
        "commands": {
            k: v.replace("{name}", name).replace("{path}", path)
            for k, v in ROOT_COMMANDS.items()
            if isinstance(v, str) and v
        },
        "frontend": False,
        "fan_out": True,
    }


def _components(root: Path) -> dict:
    """Every component by name: the configured ones, plus one per directory under each
    ``component_roots`` entry (a configured component of the same name wins)."""
    out = {}
    for base in COMPONENT_ROOTS:
        if (root / base).is_dir():
            for p in sorted((root / base).iterdir()):
                if p.is_dir():
                    out[p.name] = _derived(base, p.name)
    out.update({c["name"]: c for c in dia_config.ci_components()})
    return out


def _comp(name, comps) -> dict:
    if name in comps:
        return comps[name]
    if COMPONENT_ROOTS:
        return _derived(COMPONENT_ROOTS[0], name)
    return {"name": name, "paths": [name], "tests": [], "commands": {}, "frontend": False, "fan_out": True}


def _commands(comp) -> dict:
    """The component's configured ``focused`` / ``full`` / ``integration`` commands, with
    ``{tests}`` (its test prefixes, else its paths), ``{name}`` and ``{path}`` filled."""
    where = " ".join(comp["tests"] or comp["paths"])
    first = comp["paths"][0] if comp["paths"] else ""
    return {
        k: v.replace("{tests}", where).replace("{name}", comp["name"]).replace("{path}", first)
        for k, v in comp["commands"].items()
    }


def _scan_targets(root: Path, comp, *, tests_only=False) -> list:
    seen, out = set(), []
    for prefix in [*comp["tests"], *([] if tests_only else comp["paths"])]:
        if prefix not in seen and (root / prefix).exists():
            seen.add(prefix)
            out.append(root / prefix)
    return out


def _files(root: Path, comp, *, tests_only=False):
    """Every file under the component's test (and path) prefixes; vendored trees skipped."""
    for target in _scan_targets(root, comp, tests_only=tests_only):
        for f in [target] if target.is_file() else target.rglob("*"):
            if f.is_file() and not _SKIP_DIRS & set(f.relative_to(root).parts):
                yield f


def _glob_match(rel: str, patterns) -> bool:
    """``rel`` against file globs; a leading ``**/`` also matches a top-level file."""
    return any(
        fnmatch.fnmatchcase(rel, g) or fnmatch.fnmatchcase(rel, g.removeprefix("**/"))
        for g in patterns
    )


def classify(path) -> str:
    """The static clause table; the first match wins. Unparseable is fail-closed."""
    if not isinstance(path, str) or not path or "\x00" in path or path.startswith("/"):
        return "fail-closed"
    parts = path.split("/")
    if {"", ".", ".."} & set(parts):
        return "fail-closed"
    name = parts[-1]
    # fan-out outranks component ownership (`dia_r4.stale` also checks it first), so a fan-out
    # path nested under a component is fan-out, not that component's own change
    if dia_config.under(path, FAN_OUT_ROOTS):
        return "fan-out"
    owner = component_of(path)
    if owner is not None:  # #798 C1: a component flagged `frontend` is the frontend suite
        flagged = any(c["frontend"] and c["name"] == owner for c in dia_config.ci_components())
        return "frontend" if flagged else "service"
    if name in FAN_OUT_FILES:  # a named file (e.g. a lockfile) fans out only outside components
        return "fan-out"
    if TEST_SUITE_ROOT and dia_config.under(path, [TEST_SUITE_ROOT]) and path != TEST_SUITE_ROOT:
        shared_test = TEST_SUITE_FILE_GLOB and fnmatch.fnmatchcase(name, TEST_SUITE_FILE_GLOB)
        return "always" if shared_test else "fan-out"
    if dia_config.under(path, ALWAYS) or (
        ALWAYS_DOC_SUFFIX and name.endswith(ALWAYS_DOC_SUFFIX) and not _in_component_tree(path)
    ):
        return "always"
    return "always" if micro_ok(path) else "fail-closed"


def micro_ok(path) -> bool:
    """A5: one path is Micro-eligible by path and type alone."""
    if not isinstance(path, str) or "\x00" in path or {"", ".", ".."} & set(path.split("/")):
        return False
    if (
        path.startswith(MICRO_EXCLUDED)
        or path in MICRO_CANONICAL
        or (MICRO_NESTED_CANONICAL and path.endswith("/" + MICRO_NESTED_CANONICAL))
    ):
        return False
    if path.endswith(MICRO_TEXT):
        return True
    return path.startswith(MICRO_ASSET_DIRS) and path.lower().endswith(MICRO_ASSETS)


def micro(changed, *, head=None) -> dict:
    """The A5 Micro check over the diff at `head`; an empty or unread diff is never Micro."""
    refused = [p for p in changed or () if not micro_ok(p)]
    return {"micro": bool(changed) and not refused, "refused": refused, "head": head}


def _marked(file: Path, root: Path) -> bool:
    if not _glob_match(file.relative_to(root).as_posix(), INTEGRATION_GLOBS):
        return False
    return bool(MARKED.search(file.read_text(encoding="utf-8", errors="replace")))


def marked_services(changed, *, root=None) -> list:
    """A11: the changed components holding integration tests: a file matching
    ``ci_selection.integration.file_globs`` whose text matches ``integration.pattern``.
    No pattern means no marker detection (the other A11 triggers still apply)."""
    root = Path(root or ROOT)
    if MARKED is None or not INTEGRATION_GLOBS:
        return []
    comps = _components(root)
    names = {component_of(p) for p in changed or () if classify(p) in ("service", "frontend")}
    return sorted(
        n for n in names if any(_marked(f, root) for f in _files(root, _comp(n, comps)))
    )


def _has_tests(root: Path, comp) -> bool:
    """A component has tests when a ``tests`` prefix holds a file, or a file under its paths
    matches ``component_test_globs``; with neither configured it is assumed to (never dropped)."""
    if comp["tests"]:
        return any(True for _ in _files(root, comp, tests_only=True))
    if not COMPONENT_TEST_GLOBS:
        return True
    return any(
        fnmatch.fnmatchcase(f.name, g) for f in _files(root, comp) for g in COMPONENT_TEST_GLOBS
    )


def row_matches(row, path) -> bool:
    """One cross-tree reader row against one repository path."""
    if row in _PATTERNS:
        return _PATTERNS[row](path, path.split("/"))
    return fnmatch.fnmatchcase(path, row) if "*" in row else path.startswith(row)


def readers(path) -> list:
    """The reader rows a changed path outside the component tree and fan-out roots matches."""
    owner = component_of(path)
    frontend = {c["name"] for c in dia_config.ci_components() if c["frontend"]}
    if dia_config.under(path, COMPONENT_ROOTS) or (
        owner is not None and owner not in frontend
    ) or dia_config.under(path, FAN_OUT_ROOTS):
        return []
    return [row for row in CROSS_TREE_READERS if row_matches(row, path)]


def _command_list(comps, selected, full, kinds) -> list:
    """``[{component, kind, command}]``: fail-closed lists every component's ``full`` command;
    otherwise each selected component's ``kinds[name]`` command (default ``focused``), falling
    back to ``focused`` then ``full``. The shared test-suite command is appended when set."""
    out = []
    for name in sorted(comps if full else selected):
        cmds = _commands(comps[name])
        for pick in ("full" if full else kinds.get(name, "focused"), "focused", "full"):
            if cmds.get(pick):
                out.append({"component": name, "kind": pick, "command": cmds[pick]})
                break
    if TEST_SUITE_COMMAND and (full or selected):
        out.append({"component": TEST_SUITE_ROOT, "kind": "suite", "command": TEST_SUITE_COMMAND})
    return out


def _entry(root, comps, name, reasons) -> dict:
    comp = _comp(name, comps)
    return {
        "name": name,
        "status": "tests" if _has_tests(root, comp) else "no-tests",
        "reasons": sorted(reasons),
        "commands": _commands(comp),
    }


def _selection(changed, root: Path) -> tuple:
    """``(comps, reasons, full, frontend, why)``: ``why`` maps selected non-frontend component
    names to their reasons; ``frontend`` is the set of selected frontend components."""
    reasons = {p: classify(p) for p in changed or ()}
    clauses = set(reasons.values())
    full = not reasons or "fail-closed" in clauses
    comps = _components(root)
    tree = {n for n, c in comps.items() if not c["frontend"]}
    why: dict = {}
    if full or "fan-out" in clauses:
        for name in tree:
            why.setdefault(name, set()).add("full" if full else "fan-out")
    frontend = {n for n, c in comps.items() if c["frontend"]}
    if not full:
        frontend = {component_of(p) for p, c in reasons.items() if c == "frontend"}
        if "fan-out" in clauses:
            frontend |= {n for n, c in comps.items() if c["frontend"] and c["fan_out"]}
    for path, clause in reasons.items():
        if clause == "service":
            svc = component_of(path)
            why.setdefault(svc, set()).add("service")
            for name in CO_SELECT.get(svc, ()):
                why.setdefault(name, set()).add("co-select")
        elif clause != "fail-closed":
            for row in readers(path):
                for name in set(CROSS_TREE_READERS[row]) & tree:
                    why.setdefault(name, set()).add(row)
    return comps, reasons, full, frontend, why


def select(changed, *, root=None) -> dict:
    """``{full, frontend, corpus, components, services, commands, reasons}``. No paths or any
    fail-closed path is the full set: every component, the frontend suite and each component's
    ``full`` command. ``components`` (also under the older key ``services``) lists the selected
    non-frontend components with status, reasons and configured commands; ``commands`` is what
    to run. ``corpus``: a code path (``service``, ``fan-out`` or ``full``) selected a component,
    so the coverage job runs the corpus."""
    root = Path(root or ROOT)
    comps, reasons, full, frontend, why = _selection(changed, root)
    clauses = set(reasons.values())
    entries = [_entry(root, comps, n, r) for n, r in sorted(why.items())]
    picked = set(why) | {n for n in frontend if n in comps}
    return {
        "full": full,
        "frontend": full or bool(frontend),
        "corpus": full or bool(clauses & {"service", "fan-out"}),
        "components": entries,
        "services": entries,
        "commands": _command_list(comps, picked, full, {}),
        "reasons": reasons,
    }


def _git(root, *args) -> subprocess.CompletedProcess:
    cmd = ["git", "-C", str(root), "-c", "core.quotepath=off", *args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


def changed_paths(root, after, *, before=None, base=BASE):
    """``before..after`` when ``before`` is a non-zero ancestor of ``after``, otherwise
    ``merge-base(base, after)..after``. Any git failure is ``None`` (fail closed)."""
    try:
        ancestor = before and before.strip("0")
        if not (
            ancestor and not _git(root, "merge-base", "--is-ancestor", before, after).returncode
        ):
            merge_base = _git(root, "merge-base", base, after)
            if merge_base.returncode:
                return None
            before = merge_base.stdout.strip()
        diff = _git(root, "diff", "--name-only", "--no-renames", f"{before}..{after}")
    except OSError:
        return None
    return None if diff.returncode else diff.stdout.splitlines()


def _quarantined(prefix, root) -> list:
    """The admissible A3 entries whose node starts with ``prefix``; others are reported."""
    path = Path(root or ROOT) / QUARANTINE_FILE if QUARANTINE_FILE else None
    if path is None or not path.is_file():  # nothing is quarantined: every test runs
        return []
    nodes = []
    for entry in json.loads(path.read_text(encoding="utf-8")):
        node = entry["node"]
        if not node.startswith(prefix):
            continue
        if not admissible(entry):
            print(f"ci-quarantine: inadmissible entry not applied: {node}", file=sys.stderr)
        else:
            nodes.append(node)
    return nodes


def quarantine_args(svc, *, root=None) -> list:
    """``--deselect``/``--ignore`` for this component's admissible quarantine entries (A3),
    for a project whose CI runs pytest. ``--ignore`` is relative to the component's first
    path; a ``--deselect`` node id stays whole (repository-relative)."""
    comp = _comp(svc, _components(Path(root or ROOT)))
    prefix, args = (comp["paths"][0] + "/") if comp["paths"] else f"{svc}/", []
    for node in _quarantined(prefix, root):
        args += ["--deselect", node] if "::" in node else ["--ignore", node[len(prefix) :]]
    return args


def _frontend_file(name, root: Path) -> str:
    """A Vitest report file name as a repository-relative path (``<frontend root>/...``)."""
    text = str(name or "").replace(chr(92), "/")
    try:
        return Path(text).resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        cut = text.find(f"/{FRONTEND_ROOT}/") if FRONTEND_ROOT else -1
        return text[cut + 1 :] if cut >= 0 else text


def _read_exit_code(path):
    """Vitest's exit status as the workflow recorded it; anything unreadable is None."""
    try:
        return int(Path(path).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _read_log(path) -> str:
    """Vitest's console log; an unreadable log fails closed, as unhandled errors."""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "log unreadable: treated as unhandled errors during the test run"


def _annotated_titles(log) -> list:
    """The ``title`` of every github-actions ``::error`` annotation in Vitest's log."""
    titles = []
    for match in ANNOTATION.finditer(ANSI.sub("", log or "")):
        for prop in match["props"].split(","):
            key, _, value = prop.partition("=")
            if key == "title":
                for code, char in (("%0D", "\r"), ("%0A", "\n"), ("%3A", ":"), ("%2C", ",")):
                    value = value.replace(code, char)
                titles.append(value.replace("%25", "%"))
    return titles


def _failed_suites(log) -> list:
    """The suites the default reporter lists under "Failed Suites", as ``<file relative
    to frontend/> > <suite path>``: the one trace of a describe hook that throws a
    non-Error value (no stack, so no annotation, and no extra failed-suite count)."""
    names, inside = [], False
    for line in ANSI.sub("", log or "").splitlines():
        if SUITES_BANNER.match(line.strip()):
            inside = True
        elif inside and SECTION_END.match(line):
            inside = False
        elif inside and (fail := FAIL_LINE.match(line)):
            file, _, path = fail["name"].partition(" > ")
            names.append(" > ".join(filter(None, [re.sub(r":\d+:\d+$", "", file), path])))
    return names


def vitest_verdict(report, *, exit_code, log, root=None) -> dict:
    """#798 C3: the frontend verdict over Vitest's JSON report, Vitest's own exit status
    and its console log, and the A3 quarantine.

    An identity is ``<file> > <suite path> > <test name>``, or the file alone for a
    failure outside any test: a file whose report carries an error ``message`` (import,
    collection, a file-level hook), or a failed file with no failing test. A failing
    identity passes only when an admissible entry names it, or names its file. A missing
    or unreadable report, an unknown exit status, a run with no test, a failed run (by the
    report or by the exit status) with no failing test, and unhandled errors in the log
    all fail, and no entry excuses them: Vitest's JSON report omits unhandled errors.

    A failure Vitest records on a describe (a describe-level hook, an empty describe)
    leaves the file ``message`` empty and skips the describe's tests. The report's
    ``numFailedTestSuites`` (files and describes) is checked against the suites the
    failing identities explain; any excess fails unless every failed file is excused
    whole. A describe the github-actions reporter annotates with its own error is its
    own failing identity, excused only by an entry naming that suite or its file; so is a
    suite listed in the default reporter's "Failed Suites" section of the log, which alone
    shows a describe hook throwing a non-Error value. ``log`` is required.
    Only identities and counts are reported, never a failure message (inv#24)."""
    root = Path(root or ROOT)
    errors: list = []
    failing: list = []
    if not isinstance(exit_code, int):
        errors.append("Vitest's exit status is unknown")
    if UNHANDLED.search(ANSI.sub("", log or "")):
        errors.append("Vitest reported unhandled errors")
    try:
        doc = json.loads(Path(report).read_text(encoding="utf-8"))
        results = doc["testResults"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        doc, results = {}, None
        errors.append(f"unreadable Vitest report: {type(exc).__name__}")
    if results is not None and not isinstance(results, list):
        errors.append("unreadable Vitest report: testResults is not a list")
    if not isinstance(results, list):
        return {"ok": False, "failing": [], "excused": [], "unexcused": [], "errors": errors}
    total, explained, failed_files = 0, set(), []
    for result in results:
        rel = _frontend_file(result.get("name"), root)
        tests = result.get("assertionResults") or []
        total += len(tests)
        bad = [t for t in tests if t.get("status") == "failed"]
        for test in bad:
            titles = [rel, *test.get("ancestorTitles", [])]
            failing.append(" > ".join([*titles, test.get("title", "")]))
            explained |= {" > ".join(titles[:i]) for i in range(1, len(titles) + 1)}
        if result.get("message") or (result.get("status") == "failed" and not bad):
            failing.append(rel)
        if result.get("status") == "failed":
            failed_files.append(rel)
            explained.add(rel)
    for title in [*_annotated_titles(log), *_failed_suites(log)]:
        identity = _FRONTEND_PREFIX + title
        if title != "Unhandled error" and identity not in failing:
            failing.append(identity)  # a suite carrying its own error
            parts = identity.split(" > ")
            explained |= {" > ".join(parts[:i]) for i in range(1, len(parts) + 1)}
    nodes = set(_quarantined(_FRONTEND_PREFIX, root))
    excused = [i for i in failing if i in nodes or i.split(" > ", 1)[0] in nodes]
    unexcused = [i for i in failing if i not in excused]
    failed_suites = doc.get("numFailedTestSuites")
    if not isinstance(failed_suites, int):
        errors.append("unreadable Vitest report: no numFailedTestSuites")
    elif failed_suites > len(explained) and not set(failed_files) <= nodes:
        errors.append(f"{failed_suites - len(explained)} failed suite(s) outside any identity")
    if not total:
        errors.append("no test ran")
    if (doc.get("success") is False or exit_code not in (0, None)) and not failing:
        errors.append("the run failed with no failing test")
    ok = not unexcused and not errors
    return {
        "ok": ok,
        "failing": failing,
        "excused": excused,
        "unexcused": unexcused,
        "errors": errors,
    }


def admissible(entry) -> bool:
    """PRD CI8 / Tech Spec U1: the closed A3 fields, an author citing a PO comment, one
    owning issue, and inherited base and head proof."""
    if not isinstance(entry, dict) or set(entry) != A3_FIELDS or not all(entry.values()):
        return False
    e = {k: str(v) for k, v in entry.items()}
    if not (PO_COMMENT.search(e["author"]) and re.fullmatch(r"#\d+", e["issue"])):
        return False
    return all(re.search(rf"\b{side} {SHA}\b", e["evidence"]) for side in ("base", "head"))


def close(changed, *, root=None) -> dict:
    """The A9.1 bounded set: changed components run their ``integration`` command (else
    ``focused``); fan-out-only components keep their ``focused`` command; the quarantine
    applies. Fail-closed lists every component's ``full`` command under ``commands``."""
    root = Path(root or ROOT)
    comps, reasons, full, frontend, why = _selection(changed, root)
    changed_svcs = {component_of(p) for p, c in reasons.items() if c == "service"}
    sel = select(changed, root=root)
    kinds = {n: "integration" for n in changed_svcs}
    suites = {}
    for s in sel["components"]:
        cmds = s["commands"]
        pick = "integration" if s["name"] in changed_svcs and cmds.get("integration") else "focused"
        if s["status"] == "tests":
            suites[s["name"]] = {
                "command": cmds.get(pick) or cmds.get("focused") or cmds.get("full", ""),
                "args": quarantine_args(s["name"], root=root),
            }
    if TEST_SUITE_ROOT:
        suites[TEST_SUITE_ROOT] = {"command": TEST_SUITE_COMMAND, "args": []}
    picked = set(why) | {n for n in frontend if n in comps}
    return {
        "full": sel["full"],
        "frontend": sel["frontend"],
        "suites": suites,
        "commands": _command_list(comps, picked, full, kinds),
    }


def ci_selection_config_problems(config: dict) -> list:
    """Problems in ``config["ci_selection"]``; an empty list is valid. Checks: components are
    well formed (unique non-empty names, non-empty string paths, string commands), the
    ``fan_out*`` / ``component_roots`` lists hold strings, the integration pattern compiles,
    and no two components claim the same or a nested path (reported, since the longest
    prefix then wins silently)."""
    sel = (config or {}).get("ci_selection")
    if sel is None:
        return ["ci_selection: section is missing"]
    if not isinstance(sel, dict):
        return ["ci_selection: must be an object"]
    problems: list = []
    for key in ("component_roots", "fan_out", "fan_out_also", "fan_out_files"):
        value = sel.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
            problems.append(f"ci_selection.{key}: must be a list of non-empty strings")
    components = sel.get("components", [])
    names: set = set()
    claimed: list = []
    if not isinstance(components, list):
        problems.append("ci_selection.components: must be a list")
        components = []
    for i, row in enumerate(components):
        where = f"ci_selection.components[{i}]"
        if not isinstance(row, dict):
            problems.append(f"{where}: must be an object")
            continue
        name = row.get("name")
        if not isinstance(name, str) or not name:
            problems.append(f"{where}.name: must be a non-empty string")
        elif name in names:
            problems.append(f"{where}.name: duplicate component name {name!r}")
        else:
            names.add(name)
        for key in ("paths", "tests"):
            value = row.get(key, [])
            if not isinstance(value, list) or not all(dia_config.norm_prefix(v) for v in value):
                problems.append(f"{where}.{key}: must be a list of non-empty path prefixes")
        if not dia_config.prefixes(row.get("paths")):
            problems.append(f"{where}.paths: must not be empty")
        commands = row.get("commands", {})
        if not isinstance(commands, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in commands.items()
        ):
            problems.append(f"{where}.commands: must map names to command strings")
        for flag in ("frontend", "selected_by_fan_out"):
            if flag in row and not isinstance(row[flag], bool):
                problems.append(f"{where}.{flag}: must be true or false")
        claimed += [(p, name) for p in dia_config.prefixes(row.get("paths"))]
    for i, (p, n) in enumerate(claimed):
        for q, m in claimed[i + 1 :]:
            if n != m and (p == q or p.startswith(q + "/") or q.startswith(p + "/")):
                problems.append(f"ci_selection.components: {n!r} ({p}) overlaps {m!r} ({q})")
    integration = sel.get("integration", {})
    if not isinstance(integration, dict):
        problems.append("ci_selection.integration: must be an object")
    else:
        globs = integration.get("file_globs", [])
        if not isinstance(globs, list) or not all(isinstance(g, str) for g in globs):
            problems.append("ci_selection.integration.file_globs: must be a list of strings")
        pattern = integration.get("pattern", "")
        if not isinstance(pattern, str):
            problems.append("ci_selection.integration.pattern: must be a string")
        else:
            try:
                re.compile(pattern)
            except re.error as exc:
                problems.append(f"ci_selection.integration.pattern: does not compile ({exc})")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("select", "close", "micro"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--after", required=True)
        if name != "micro":  # Micro is always merge-base(base, after)..after (#777 PO c3)
            cmd.add_argument("--before")
        cmd.add_argument("--base", default=BASE)
    sub.add_parser("quarantine-args").add_argument("--service", required=True)
    verdict_cmd = sub.add_parser("vitest-verdict")
    for flag in ("--report", "--exit-code-file", "--log"):
        verdict_cmd.add_argument(flag, required=True)
    args = parser.parse_args(argv)
    if args.cmd == "vitest-verdict":
        verdict = vitest_verdict(
            args.report, exit_code=_read_exit_code(args.exit_code_file), log=_read_log(args.log)
        )
        for identity in verdict["unexcused"]:
            print(f"::error::frontend test failed: {identity}")
        for error in verdict["errors"]:
            print(f"::error::frontend verdict: {error}")
        print(json.dumps(verdict))
        return int(not verdict["ok"])
    if args.cmd == "quarantine-args":
        doc = quarantine_args(args.service)
    else:
        changed = changed_paths(ROOT, args.after, before=vars(args).get("before"), base=args.base)
        if args.cmd == "select":
            doc = select(changed)
        else:
            doc = micro(changed, head=args.after) if args.cmd == "micro" else close(changed)
    print(json.dumps(doc))
    if os.environ.get("GITHUB_OUTPUT"):
        outputs = doc if isinstance(doc, dict) else {"args": doc}
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.writelines(f"{key}={json.dumps(value)}\n" for key, value in outputs.items())
    return int(args.cmd == "micro" and not doc["micro"])


if __name__ == "__main__":
    raise SystemExit(main())
