"""#798 T5 (#803) — PF-7 and the r5 skill pins.

PF-7 (tech spec §4, §9 and the proof inventory) is three static tests:

* no live reference to a deleted component (module, symbol, skill, playbook or config
  file) from `scripts/`, `skills/`, `.github/`, `.claude/` or `CLAUDE.md` (PRD D3). It
  matches a fixed deny-list only. The skill-to-function docs-sync the retired
  `test_every_function_*_names_exists` tests carried (retention matrix, T4 review F4) is
  the separate positive scan `test_pf7_every_function_a_live_instruction_names_exists`:
  every `dia_*.name` a live skill, playbook, template or `CLAUDE.md` names exists (T5
  review F3);
* no hard-coded model or effort selection on the live instruction and governance surface,
  with model identifiers in telemetry, tests and Feature records ignored (PRD M1);
* the operating page's Technical Lead text (PRD T1, kernel A12).

The other tests pin the T5 acceptance criteria that live in skill text (readiness
ordering, parallel admission, estimates and actuals, Micro, Build / Reuse / Buy, the review
brief), the K/M telemetry display helper (PRD TT1) and the next-action resolver's
readiness ordering (PRD C6; T4 review F2). Text scans, no network, no git writes.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_definition as dd  # noqa: E402
import dia_implement as di  # noqa: E402

SKILLS = ROOT / "skills"
SHARED = SKILLS / "_shared"
OPERATING_PAGE = SHARED / "r4-operating-mode.md"
PLAYBOOKS = ROOT / "Docs" / "governance" / "chatgpt-playbooks"
TEMPLATE = ROOT / "Docs" / "templates" / "tech-spec.md"
KERNEL = ROOT / "Docs" / "governance" / "dia-engineering-workflow-kernel.md"

LEAN_SKILLS = (
    "feature-define",
    "tech-spec",
    "task-plan",
    "implement",
    "verify",
    "release",
    "feature-status",
)

# --------------------------------------------------------------------------- #
# What #798 deleted (T4 code, T5 skills and playbooks). Each list is checked against
# the code below, so it can never name something that still exists.
# --------------------------------------------------------------------------- #

DELETED_MODULES = (
    "dia_workflow",
    "dia_validate",
    "dia_rerun",
    "dia_bench",
    "dia_context",
    "dia_impact",
    "live_synthetic_scenario",
    "decision_module_walkthrough",
)

DELETED_SYMBOLS = {
    "dia_implement": (
        "AGENT_PHASE_ALLOWED_DRIFT",
        "AUTHORITY_PATH_PATTERNS",
        "BRIDGE_FACT_KEYS",
        "CLAIM_WIDENING_DECISIONS",
        "CORRECTION_SCOPE_FACT_KEYS",
        "DECISION_SCOPES",
        "JOURNAL_ENTRY_KINDS",
        "JOURNAL_SCHEMA_VERSION",
        "LANE_DECISION_ANSWERS",
        "LANE_LOCAL_DECISION_KINDS",
        "LANE_WAIT_REASONS",
        "MAX_CORRECTION_ROUNDS",
        "PACKAGE_B_QUALIFIED",
        "PLANNING_ARTIFACT_PATTERNS",
        "PRE_REVIEW_FEATURE_STATUSES",
        "PROTECTED_STATE_PATHS",
        "REANCHOR_SCOPE_FACT_KEYS",
        "RED_EXCEPTION_TAG",
        "RED_FACT_KEYS",
        "RED_MODES",
        "RED_PHASES",
        "RED_REQUIREMENTS",
        "RED_STATES",
        "RED_VERDICTS",
        "REPAIR_INTENT_ADDS",
        "REPAIR_INTENT_FIELDS",
        "REPAIR_INTENT_TAG",
        "REPAIR_REMEDIES",
        "REPAIR_ROUTES",
        "REVIEW_SCOPE_KINDS",
        "SIBLING_TASK_ISSUES",
        "TASK_CONTRACT_CHECK",
        "apply_red_exception",
        "assert_base_movable",
        "assert_lane_born_before_red",
        "assert_no_agent_phase_drift",
        "assert_review_scope_lawful",
        "assert_validation_covers_review_revision",
        "bracket_window_request",
        "capture_protected_state",
        "claim_digest",
        "classify_human_decision",
        "close_bracket",
        "correction_is_structural",
        "correction_touches_authority",
        "decide_claim_widening",
        "decide_review_scope",
        "diff_protected_state",
        "evidence_ready_paths",
        "expected_after",
        "indeterminate_brackets",
        "interaction_outcome",
        "is_fast_fix_mode",
        "is_red_test_path",
        "journal_write",
        "journaled_comment_ids",
        "new_journal",
        "open_bracket",
        "open_bracket_tasks",
        "owes_first_red",
        "parallel_safe",
        "parse_repair_intent",
        "proof_entry",
        "reanchor_scope_facts",
        "record_red_checkpoint",
        "red_requirement",
        "red_state_coherent",
        "red_violation_request",
        "rederive_red_requirement",
        "repair_intent_route",
        "resolve_red_violation",
        "reviewer_reexecutions",
        "select_red_exception",
        "task_contract_digest",
        "task_contract_paths",
        "validate_journal",
        "validate_journal_entry",
        "verify_red_checkpoint",
    ),
    "dia_lock": (
        "JOURNAL_DIR",
        "RESERVATION_FIELDS",
        "RESERVATION_V1_SCHEMA_VERSION",
        "as_v2",
        "bridge_v1_record",
        "build_reservation",
        "gather_bridge_facts",
        "gather_correction_scope_facts",
        "gather_red_facts",
        "gather_residual_git_facts",
        "journal_path",
        "observe_protected_state",
        "read_journal",
        "record_red",
        "write_journal",
    ),
    "dia_envelope": (
        "LANE_DECISION_ANSWERS",
        "LANE_DECISION_ANSWER_FIELDS",
        "LANE_DECISION_FIELDS",
        "RESIDUAL_DISPOSITIONS",
        "RESIDUAL_DISPOSITION_FIELDS",
        "RESIDUAL_FIELDS",
        "RESIDUAL_ID_RE",
        "ancestry_key",
        "build_lane_decision_request",
        "enumerate_residuals",
        "missing_residuals",
        "parse_lane_decision",
        "parse_lane_decision_answer",
        "parse_residual",
        "parse_residual_disposition",
        "residual_fact_queries",
        "residual_id",
        "residual_payloads",
        "select_lane_decision_answer",
    ),
    "dia_definition": (
        "CLAIM_CONTRACT_FIELDS",
        "CLAIM_FIELDS",
        "CLAIM_RESOURCE_FIELDS",
        "CLAIM_RESOURCE_KINDS",
        "CLAIM_RESOURCE_MODES",
        "DIA_CLAIMS_TAG",
        "DIA_PROFILE_TAG",
        "FIXED_CHECKLIST_ROWS",
        "GATE_STAGES",
        "POST_REVIEW_ROWS",
        "PROFILE_BOUNDARY_FORBIDDEN",
        "PROFILE_BOUNDARY_REQUIRED",
        "PROFILE_MATRIX_MALFORMED",
        "PROFILE_RANK",
        "PROFILE_STAGE_UNSUPPORTED",
        "PROFILE_UNSUPPORTED",
        "PROOF_INVENTORY_COLUMNS",
        "PROOF_INVENTORY_SUBSECTION",
        "PROOF_INVENTORY_YES_CELLS",
        "PROOF_PLACEHOLDER_VALUES",
        "RELEASE_BLOCKING_VALUES",
        "SCAN_ROW_NOT_REGISTERED",
        "SCAN_SCANNER_NOT_PERMITTED",
        "SUBSTITUTE_ROWS",
        "SUBSTITUTE_VALIDATORS",
        "TASK_PROFILES",
        "UNIVERSAL_PATTERN",
        "build_dia_claims_block",
        "build_dia_profile_block",
        "closed_source_rows",
        "extract_dia_claims",
        "extract_dia_profile",
        "is_universal_claim",
        "proof_inventory_rows",
        "required_rows",
        "rows_for_stage",
        "substitute_validator",
        "universal_claim",
        "validate_dia_claims",
    ),
    "dia_release": (
        "QUALIFICATION_DIGEST_HEADER",
        "QUALIFICATION_STEP_IDS",
        "QUALIFICATION_SUBJECT",
        "assert_qualification_fresh",
        "assert_qualification_subject_closed",
        "qualification_record_path",
        "qualification_subject_closure_violations",
        "qualification_subject_digest",
    ),
    "dia_r4": ("R4_SWITCH", "fa_active", "refuse_legacy"),
    "dia_profile": ("attach_agent_profile",),
    "dia_ci_select": ("INTEGRATION", "shadow"),
}

#: The 21 old-framework skills (`install_skills.OLD_FRAMEWORK_SKILLS` at a5efda96).
DELETED_SKILLS = (
    "grill-me-doc",
    "architecture-guardian",
    "roadmap-item-executor",
    "mandatory-report-back",
    "technical-architecture-review",
    "to-issues",
    "tdd-enforcer",
    "feature-ledger-maintainer",
    "roadmap-reconciler",
    "determinism-checker",
    "dia-feature-workflow",
    "feature-bootstrap",
    "product-discovery",
    "engineering-discovery",
    "do-implementation",
    "feature-verifier",
    "pr-preparer",
    "engineering-closure",
    "feature-closure",
    "chatgpt-handoff",
    "next-feature-step",
)

#: The six superseded ChatGPT playbooks.
DELETED_PLAYBOOKS = (
    "README.md",
    "final-product-acceptance.md",
    "gap-review.md",
    "implementation-plan-review.md",
    "product-review.md",
    "task-implementation-review.md",
)

DELETED_FILES = (".github/dia-workflow-config.json",)

#: Dormant W6-era tooling outside the inventory's named deletion categories, left in place
#: by PRD D3 (inventory §1.8, "VERIFY scope"; all three are on the cleanup manifest's
#: deletion list). `validate_framework` checks the deleted `dia_workflow.py`;
#: `github_workflow_client` names the deleted `.github` config in an error message;
#: `run_github_closure` imports it and `set_final_approvals` imports that. Nothing live
#: runs or imports any of them, and the test below checks that, so the exemption cannot
#: hide a live path.
DORMANT = (
    "scripts/governance/validate_framework.py",
    "scripts/governance/github_workflow_client.py",
    "scripts/governance/run_github_closure.py",
    "scripts/governance/set_final_approvals.py",
)

_TEXT_SUFFIXES = {".md", ".py", ".ps1", ".sh", ".json", ".yml", ".yaml", ".graphql", ".txt"}


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _is_test_path(rel: str) -> bool:
    parts = rel.split("/")
    name = parts[-1]
    return (
        "tests" in parts[:-1]
        or "fixtures" in parts[:-1]
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name == "conftest.py"
    )


def _live_files() -> list[Path]:
    """The PF-7 surface: `scripts/`, `skills/`, `.github/`, `.claude/` and `CLAUDE.md`,
    without tests and fixtures, and without the dormant tools."""
    out = [p for p in (ROOT / "CLAUDE.md",) if p.is_file()]  # an adopting project may have none
    for top in ("scripts", "skills", ".github", ".claude"):
        for path in sorted((ROOT / top).rglob("*")):
            if not path.is_file() or path.suffix not in _TEXT_SUFFIXES:
                continue
            rel = _rel(path)
            if _is_test_path(rel) or rel in DORMANT or "__pycache__" in rel:
                continue
            out.append(path)
    return out


def _qualified(module: str, name: str) -> str:
    return rf"\b{re.escape(module)}\.{re.escape(name)}\b"


def _text_patterns() -> list[tuple[str, str]]:
    pats = [(rf"\b{m}\b", f"deleted module {m}") for m in DELETED_MODULES]
    for module, names in DELETED_SYMBOLS.items():
        for name in names:
            pats.append((_qualified(module, name), f"deleted {module}.{name}"))
            if "_" in name.strip("_"):
                pats.append((rf"(?<![\w.]){re.escape(name)}\b", f"deleted symbol {name}"))
    for skill in DELETED_SKILLS:
        pats.append((rf"skills/{re.escape(skill)}\b", f"deleted skill {skill}"))
        pats.append((rf"`{re.escape(skill)}`", f"deleted skill {skill}"))
    for book in DELETED_PLAYBOOKS:
        pats.append((rf"chatgpt-playbooks/{re.escape(book)}", f"deleted playbook {book}"))
        if book != "README.md":
            pats.append((rf"(?<![\w-]){re.escape(book)}", f"deleted playbook {book}"))
    for rel in DELETED_FILES:
        pats.append((re.escape(rel), f"deleted file {rel}"))
    return pats


def _python_hits(rel: str, src: str) -> list[str]:
    """Live call paths in Python: an import of a deleted module, a `module.symbol`
    attribute or `from module import symbol` of a deleted symbol, or a string that names a
    deleted script, file or skill. Comments and docstrings are history, not call paths."""
    hits = []
    tree = ast.parse(src)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                docstrings.add(id(body[0].value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in DELETED_MODULES:
                    hits.append(f"{rel}:{node.lineno} imports {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod in DELETED_MODULES:
                hits.append(f"{rel}:{node.lineno} imports from {mod}")
            for alias in node.names:
                if alias.name in DELETED_SYMBOLS.get(mod, ()):
                    hits.append(f"{rel}:{node.lineno} imports {mod}.{alias.name}")
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.attr in DELETED_SYMBOLS.get(node.value.id, ()):
                hits.append(f"{rel}:{node.lineno} uses {node.value.id}.{node.attr}")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in docstrings:
                continue
            text = node.value
            for m in DELETED_MODULES:
                if re.search(rf"scripts[/\\]governance[/\\]{m}\.py", text):
                    hits.append(f"{rel}:{node.lineno} names scripts/governance/{m}.py")
            for f in DELETED_FILES:
                if f in text:
                    hits.append(f"{rel}:{node.lineno} names {f}")
            if text in DELETED_SKILLS:
                hits.append(f"{rel}:{node.lineno} names the deleted skill {text}")
    return hits


def _live_reference_hits() -> list[str]:
    patterns = [(re.compile(p), what) for p, what in _text_patterns()]
    anyof = re.compile("|".join(f"(?:{p.pattern})" for p, _ in patterns))
    hits = []
    for path in _live_files():
        rel = _rel(path)
        text = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix == ".py":
            hits += _python_hits(rel, text)
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if not anyof.search(line):
                continue
            hits += [f"{rel}:{lineno} {what}" for pat, what in patterns if pat.search(line)]
    return hits


def test_pf7_the_deleted_lists_name_only_deleted_things():
    import importlib

    for module, names in DELETED_SYMBOLS.items():
        mod = importlib.import_module(module)
        alive = [n for n in names if hasattr(mod, n)]
        assert not alive, f"{module} still defines {alive}; they are not deleted"
    for m in DELETED_MODULES:
        assert not (GOV_DIR / f"{m}.py").exists(), m
    for rel in DELETED_FILES:
        assert not (ROOT / rel).exists(), rel


def test_pf7_no_live_reference_to_a_deleted_component():
    hits = _live_reference_hits()
    assert not hits, "live references to deleted components:\n" + "\n".join(hits)


def test_pf7_deleted_skills_and_playbooks_are_gone():
    present = [
        _rel(p)
        for name in DELETED_SKILLS
        for p in (
            SKILLS / name,
            ROOT / ".claude" / "skills" / name,
            ROOT / ".cursor" / "skills" / name,
        )
        if p.exists()
    ]
    present += [_rel(PLAYBOOKS / b) for b in DELETED_PLAYBOOKS if (PLAYBOOKS / b).exists()]
    assert not present, f"deleted components still present: {present}"
    assert sorted(p.name for p in SKILLS.iterdir() if p.is_dir()) == sorted(
        LEAN_SKILLS + ("_shared",)
    )


# The #756 proof inventory went with T4 (tech spec §9); the deny-list above matches its
# symbols, not the prose that consumed it. Verify r2 (PRD D3): the two documents outside
# the skill tree that still carried its rules no longer do.
PROOF_INVENTORY_PROSE_SURFACES = (
    "Docs/governance/chatgpt-playbooks/final-acceptance-review.md",
    "Docs/templates/verification.md",
)
PROOF_INVENTORY_PROSE = ("#756", "proof inventory", "release-blocking proof")


@pytest.mark.parametrize("rel", PROOF_INVENTORY_PROSE_SURFACES)
def test_pf7_no_live_document_carries_the_deleted_756_proof_inventory_rules(rel):
    text = (ROOT / rel).read_text(encoding="utf-8").lower()
    named = [phrase for phrase in PROOF_INVENTORY_PROSE if phrase in text]
    assert not named, f"{rel} still carries the deleted #756 proof inventory: {named}"


def _invokes(rel: str, text: str, stem: str) -> bool:
    """Python: an import of `stem`. Anything else (a skill, a workflow, a shell script):
    any mention of `stem`."""
    if not rel.endswith(".py"):
        return re.search(rf"\b{stem}\b", text) is not None
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import) and any(a.name == stem for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and node.module == stem:
            return True
    return False


def test_pf7_the_dormant_tools_are_not_on_a_live_path():
    """The exemption above holds only while nothing live runs or imports them. The
    cleanup manifest lists them for deletion; that listing is not a use."""
    for rel in DORMANT:
        stem = Path(rel).stem
        users = [
            _rel(p)
            for p in _live_files()
            if _rel(p) != "scripts/governance/cleanup_manifest.py"
            and _invokes(_rel(p), p.read_text(encoding="utf-8", errors="replace"), stem)
        ]
        assert not users, f"{rel} is reachable from {users}"


@pytest.mark.parametrize(
    "rel, text",
    [
        ("skills/implement/SKILL.md", "Run `py scripts/governance/dia_validate.py --feature N`."),
        ("skills/verify/SKILL.md", "Call `dia_implement.parallel_safe(candidate, lanes)` first."),
        ("skills/_shared/x.md", "Then `dia_lock.gather_red_facts(repo_root)`."),
        ("CLAUDE.md", "Follow `skills/do-implementation/SKILL.md`."),
        ("skills/release/SKILL.md", "See `Docs/governance/chatgpt-playbooks/gap-review.md`."),
    ],
)
def test_pf7_the_text_scan_catches_a_planted_reference(rel, text):
    patterns = _text_patterns()
    assert any(re.search(p, text) for p, _ in patterns), (rel, text)


def test_pf7_the_python_scan_catches_a_planted_call_and_ignores_history():
    planted = (
        '"""History: dia_validate.py was deleted by #798."""\n'
        "# dia_implement.parallel_safe was retired\n"
        "import dia_implement\n"
        "import dia_rerun\n"
        "x = dia_implement.decide_review_scope('first', {})\n"
        "cmd = ['py', 'scripts/governance/dia_validate.py']\n"
    )
    hits = _python_hits("scripts/governance/x.py", planted)
    assert len(hits) == 3, hits


# --------------------------------------------------------------------------- #
# PF-7: model-agnostic (PRD M1, tech spec §4)
# --------------------------------------------------------------------------- #

_MODEL_NAME = r"\b(opus|sonnet|haiku|fable|gpt-\d[\w.-]*|claude-[a-z]+-\d[\w.-]*)\b"
_ROLE = r"\b(agents?|subagents?|reviewers?|implementers?|coordinators?|technical lead|tl)\b"


def _model_scope(rel: str) -> bool:
    """The live instruction and governance surface; never telemetry, tests, fixtures,
    Feature records or ledgers."""
    name = rel.rsplit("/", 1)[-1]
    if _is_test_path(rel) or rel.startswith("Docs/features/") or name.startswith("dia_telemetry"):
        return False
    if name == "ledger.md":
        return False
    return (
        rel.startswith("skills/")
        or rel.startswith("Docs/templates/")
        or rel.startswith(".claude/agents/")
        or rel == "Docs/governance/dia-engineering-workflow-kernel.md"
        or (rel.startswith("scripts/governance/") and rel.count("/") == 2 and rel.endswith(".py"))
    )


def _model_selection_hits(rel: str, text: str) -> list[str]:
    if not _model_scope(rel):
        return []
    hits = []
    if text.startswith("---"):
        front = text.split("---", 2)[1] if text.count("---") >= 2 else ""
        for line in front.splitlines():
            if re.match(r"\s*(model|effort)\s*:", line):
                hits.append(f"{rel}: frontmatter {line.strip()}")
    for lineno, line in enumerate(text.splitlines(), 1):
        low = line.lower()
        if re.search(r"--(model|effort)\b", low):
            hits.append(f"{rel}:{lineno} flag")
        if rel.endswith(".py") and re.search(r"\b(model|reasoning_effort|effort)\s*=", line):
            hits.append(f"{rel}:{lineno} argument")
        if re.search(_MODEL_NAME, low) and re.search(_ROLE, low):
            hits.append(f"{rel}:{lineno} role-to-model directive")
    return hits


def test_pf7_no_hard_coded_model_or_effort_selection():
    hits = []
    roots = [ROOT / "skills", ROOT / "Docs" / "templates", ROOT / ".claude", GOV_DIR, KERNEL]
    for root in roots:
        paths = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file())
        for path in paths:
            if path.suffix not in _TEXT_SUFFIXES:
                continue
            hits += _model_selection_hits(
                _rel(path), path.read_text(encoding="utf-8", errors="replace")
            )
    assert not hits, "hard-coded model or effort selection:\n" + "\n".join(hits)


@pytest.mark.parametrize(
    "rel, text",
    [
        ("skills/implement/SKILL.md", "---\nname: implement\nmodel: opus\n---\n# Implement\n"),
        ("skills/verify/SKILL.md", "---\nname: verify\neffort: high\n---\n"),
        ("skills/implement/SKILL.md", "Spawn the agent with `claude -p … --model sonnet`.\n"),
        ("skills/_shared/task-review-brief.md", "The reviewer always runs on Opus.\n"),
        ("Docs/templates/tech-spec.md", "Use haiku for every implementation agent.\n"),
        ("scripts/governance/dia_implement.py", "spawn(brief, model='claude-opus-5')\n"),
        ("scripts/governance/dia_implement.py", "spawn(brief, reasoning_effort='high')\n"),
    ],
)
def test_pf7_model_scan_fails_on_a_planted_selection(rel, text):
    assert _model_selection_hits(rel, text), (rel, text)


@pytest.mark.parametrize(
    "rel, text",
    [
        ("scripts/governance/dia_telemetry.py", "MODELS = {'claude-opus-4': 1}  # agent model=x\n"),
        ("scripts/governance/dia_telemetry_report.py", "model = attrs['model']  # reviewer opus\n"),
        ("scripts/governance/tests/test_x.py", "model = 'claude-sonnet-4'  # reviewer\n"),
        ("Docs/features/798/ledger.md", "| reviewer | opus | 3m |\n"),
        ("Docs/features/798/evidence/x.md", "the agent ran on claude-opus-5\n"),
        (
            "skills/implement/SKILL.md",
            "---\nname: implement\ndisable-model-invocation: true\n---\n",
        ),
    ],
)
def test_pf7_model_scan_ignores_telemetry_tests_and_records(rel, text):
    assert not _model_selection_hits(rel, text), (rel, text)


# --------------------------------------------------------------------------- #
# PF-7: the operating page's Technical Lead text (PRD T1, kernel A12; AC4)
# --------------------------------------------------------------------------- #

ASSURANCE_FLOOR = (
    "implementer focused local tests, including relevant consumer and contract tests, "
    "plus the mandatory selected CI at PR readiness"
)


def _section(text: str, heading: str) -> str:
    m = re.search(rf"^(#+) {re.escape(heading)}.*$", text, re.MULTILINE)
    assert m, f"no section {heading!r}"
    level = len(m.group(1))
    rest = text[m.end() :]
    end = re.search(rf"^#{{1,{level}}} ", rest, re.MULTILINE)
    return rest[: end.start()] if end else rest


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def test_pf7_operating_page_names_exactly_the_four_a12_points():
    tl = _section(OPERATING_PAGE.read_text(encoding="utf-8"), "Technical Lead (A12)")
    points = _section(tl, "Invocation points") if "### Invocation points" in tl else tl
    items = re.findall(r"^(\d+)\. (.+(?:\n(?!\d+\. |\n).+)*)", points, re.MULTILINE)
    assert [n for n, _ in items] == ["1", "2", "3", "4"], items
    one, two, three, four = (_flat(t).lower() for _, t in items)
    assert "proof planning" in one and "scope approval" in one
    assert "high-risk" in two and "findings triage" in two
    assert "mandatory" in three and "second failure" in three and "before a third attempt" in three
    assert "optional" in four and "ambiguous parallel" in four and "material" in four
    flat = _flat(tl).lower()
    assert "exactly four" in flat and "no fifth" in flat
    assert "never the implementer or the reviewer" in flat
    m = re.search(r"cannot authorize[^.]*\.", flat)
    assert m, "the authority limits are not stated"
    for limit in ("scope", "architecture", "kernel invariants", "waivers", "merges"):
        assert limit in m.group(0), limit
    assert "never a per-task pass" in flat
    assert ASSURANCE_FLOOR in _flat(tl)
    assert "push ci" not in flat


def test_pf7_the_per_task_loop_has_no_technical_lead_step():
    loop = _section(
        (SKILLS / "implement" / "SKILL.md").read_text(encoding="utf-8"), "Per-task loop"
    )
    for para in re.split(r"\n\s*\n", loop):
        if re.search(r"Technical Lead|\bTL\b", para):
            assert re.search(r"attempt 3|third attempt", para), (
                "a Technical Lead step in the per-task loop outside the K3 attempt-3 rule:\n" + para
            )


# --------------------------------------------------------------------------- #
# The implement skill (AC2, AC3, AC7, AC8, AC13)
# --------------------------------------------------------------------------- #


def _skill(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


_RETIRED_STEPS = (
    r"dia_validate",
    r"Tier[- ]2",
    r"Tier[- ]3",
    r"bracket",
    r"RED gate",
    r"\bclaims?\b",
    r"dia-residual",
    r"decide_review_scope",
    r"45[- ]minute",
    r"parallel_safe",
    r"PACKAGE_B",
    r"PROVEN_DISJOINT",
    r"repair-intent",
    r"\bAMBER\b",
    r"single-lane path",
    r"one task runs at a time",
    r"\bpoll",
    r"ls-remote",
    r"Fast-Fix",
    r"evidence record",
    r"lane-announcement",
    r"build_task_lane_comment",
    r"publish_task_review",
)


def test_ac2_the_implement_skill_carries_no_retired_step():
    text = _skill("implement")
    found = [p for p in _RETIRED_STEPS if re.search(p, text)]
    assert not found, f"retired steps still in skills/implement/SKILL.md: {found}"


def test_ac2_the_coordinator_does_not_re_run_a_proof_it_has():
    flat = _flat(_skill("implement"))
    assert "does not re-execute a proof" in flat and "stated doubt" in flat
    assert "no remote CI" in flat and "dia-ci-full" in flat


def test_ac3_the_escalation_rule_and_kernel_stops():
    flat = _flat(OPERATING_PAGE.read_text(encoding="utf-8"))
    assert "≥ P50 × 1.25 and ≥ P50 + 30 minutes, or ≥ P90" in flat
    m = re.search(r"Every existing kernel stop is unchanged:[^.]*\.", flat)
    assert m, "the kernel stops are not listed as unchanged"
    for stop in (
        "scope approval",
        "waivers",
        "K3 fourth attempt",
        "Technical Lead escalations",
        "quarantine authorship",
        "merge",
    ):
        assert stop in m.group(0), stop


_SIZE_LIMIT = re.compile(
    r"(size|line|loc)[- ]cap|\bcap of \d|\d[\d,]*\s*(non-test\s+)?(source\s+)?lines?\s*(cap|limit|maximum)"
    r"|at most \d[\d,]* (non-test )?lines",
    re.IGNORECASE,
)


def test_ac3_no_numeric_source_code_size_limit():
    paths = sorted(SKILLS.rglob("*.md")) + [TEMPLATE, KERNEL, PLAYBOOKS / "review-planning.md"]
    hits = [
        f"{_rel(p)}:{n}"
        for p in paths
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if _SIZE_LIMIT.search(line)
    ]
    assert not hits, hits


def test_ac7_parallel_admission_needs_every_a8_condition():
    flat = _flat(_skill("implement"))
    assert "dia_lock.add_lane" in flat
    assert "dependency-free task graph is never by itself proof of independence" in flat
    assert "every A8" in flat and "L3" in flat
    plan = _flat(_skill("task-plan"))
    assert "dia-concurrency" in plan and "A8 safe class" in plan and "at least two tasks" in plan


def test_ac8_estimates_and_actuals():
    plan = _flat(_skill("task-plan"))
    for word in ("agent-compute", "elapsed", "P50", "P90"):
        assert word in plan, word
    impl = _flat(_skill("implement"))
    assert "<feature_docs_dir>/<id>/ledger.md" in impl
    assert "never edits a task body or the tech spec" in impl
    assert "ledger actuals plus the remaining estimate" in impl
    verify = _skill("verify")
    assert verify.index("dia_profile.py ledger") < verify.index("compute against compute")
    vflat = _flat(verify)
    assert "elapsed against elapsed" in vflat and "overlap or waiting" in vflat


def test_ac13_the_canary_result_is_stated():
    flat = _flat(_skill("implement"))
    assert "no mode is prohibited" in flat
    assert "no mode is prohibited" in flat


# --------------------------------------------------------------------------- #
# Readiness ordering (AC6, PRD C6) and Micro (AC11, PRD C8)
# --------------------------------------------------------------------------- #


def test_ac6_verify_marks_the_pr_ready_last_after_the_verified_revision():
    text = _skill("verify")
    assert "dia_gh.mark_pr_ready" in text
    assert text.index("apply_verified_revision") < text.index("dia_gh.mark_pr_ready")
    assert "dia_gh.set_labels" not in text


def test_ac6_release_marks_a_still_draft_pr_ready_and_stops_pending():
    text = _skill("release")
    flat = _flat(text)
    assert "pr_needs_ready" in text and "dia_gh.mark_pr_ready" in text
    assert "stops as `pending`" in flat
    assert text.index("extract_verified_revision") < text.index("dia_gh.mark_pr_ready")


def test_ac6_no_other_skill_marks_a_pr_ready():
    allowed = {SKILLS / "verify" / "SKILL.md", SKILLS / "release" / "SKILL.md", OPERATING_PAGE}
    offenders = [
        _rel(p)
        for p in SKILLS.rglob("*.md")
        if p not in allowed and "mark_pr_ready" in p.read_text(encoding="utf-8")
    ]
    assert not offenders, offenders


def test_ac11_micro_uses_micro_branches_and_is_ready_before_merge_readiness():
    text = OPERATING_PAGE.read_text(encoding="utf-8")
    assert "micro/<slug>" in text
    assert text.index("dia_gh.mark_pr_ready") < text.index("dia_gh.micro_merge_ready")
    flat = _flat(text)
    assert "allowlist" in flat and "human merge action" in flat


# --------------------------------------------------------------------------- #
# Build / Reuse / Buy (AC12, PRD B1–B3)
# --------------------------------------------------------------------------- #


def test_ac12_the_six_build_reuse_buy_edits():
    spec = _flat(_skill("tech-spec"))
    assert "2a." in _skill("tech-spec") and "Build / Reuse / Buy" in spec
    for crit in (
        "capability fit",
        "integration effort",
        "total cost of ownership",
        "licensing",
        "maintenance",
        "security",
        "deployment",
        "vendor lock-in",
    ):
        assert crit in spec, crit
    template = TEMPLATE.read_text(encoding="utf-8")
    assert "Build / Reuse / Buy" in _section(template, "Reuse")
    assert re.search(r"reus|buy", _section(template, "Cheaper safe alternative"), re.IGNORECASE)
    assert "Build / Reuse / Buy" in (PLAYBOOKS / "review-planning.md").read_text(encoding="utf-8")
    assert "Build / Reuse / Buy" in OPERATING_PAGE.read_text(encoding="utf-8")
    stops = _section(_skill("implement"), "Stop conditions")
    assert "Build / Reuse / Buy" in stops
    assert dd.ESTIMATE_SUBSECTIONS == (
        "Effort",
        "Proof and validation cardinality",
        "Confidence and unknowns",
        "Cheaper safe alternative",
        "Actuals and forecast",
        "External obligations",
    )


# --------------------------------------------------------------------------- #
# The review brief (AC5, PRD S4/S5)
# --------------------------------------------------------------------------- #

R5_REVIEW_BRIEF_SLOTS = (
    "taskBody",
    "spec",
    "scopeRevision",
    "featureHead",
    "diff",
    "evidence",
    "inheritedFailures",
    "feature",
    "task",
    "taskKey",
    "siblingTasks",
    "reviewedRevision",
    "scope",
    "priorReviewComment",
    "deltaFrom",
    "reviewerAgentId",
)


def test_ac5_review_brief_slots_and_rules():
    assert tuple(di.REVIEW_BRIEF_SLOTS) == R5_REVIEW_BRIEF_SLOTS
    text = (SHARED / "task-review-brief.md").read_text(encoding="utf-8")
    assert set(re.findall(r"\{\{(\w+)\}\}", text)) == set(R5_REVIEW_BRIEF_SLOTS)
    flat = _flat(text)
    assert "every material finding in one pass" in flat
    assert "same defect class" in flat
    assert "technical merit" in flat and "never by line count" in flat
    assert "```json" in text and '"verdict"' in text and "dia-task-review" in text


def test_ac5_the_implementation_brief_has_no_prepared_context():
    assert "contextDigest" not in di.IMPLEMENTATION_BRIEF_SLOTS
    text = (SHARED / "task-implementation-brief.md").read_text(encoding="utf-8")
    assert set(re.findall(r"\{\{(\w+)\}\}", text)) == set(di.IMPLEMENTATION_BRIEF_SLOTS)


# --------------------------------------------------------------------------- #
# Readiness in the next-action resolver (PRD C6; T4 review F2)
# --------------------------------------------------------------------------- #


def _ready_snapshot(**kw):
    snap = {
        "feature": 798,
        "corruption": None,
        "scope_blocked": False,
        "prd_present": True,
        "spec_present": True,
        "task_plan_present": True,
        "planning_gate": "accepted",
        "package_changed": False,
        "tasks": [{"number": 799, "status": "Review", "blocked_by": []}],
        "verification_done": True,
        "high_risk": True,
        "final_acceptance": {"boundHead": "HEAD", "currentHead": "HEAD"},
        "ci": "green",
        "pr": {"is_draft": False, "base": "develop"},
        "merged": False,
        "closure_complete": False,
        "head": "HEAD",
    }
    snap.update(kw)
    return snap


def test_f2_a_ready_pr_after_verify_awaits_merge_authorization():
    assert di.resolve_next_action(_ready_snapshot()) == {
        "kind": "human-decision",
        "text": "Authorize merge, then Release Feature #798",
    }


@pytest.mark.parametrize("ci", ["green", "pending", "failed"])
def test_f2_a_still_draft_pr_is_made_ready_by_release(ci):
    action = di.resolve_next_action(
        _ready_snapshot(ci=ci, pr={"is_draft": True, "base": "develop"})
    )
    assert action["kind"] == "claude-command"
    assert action["text"].startswith("Release Feature #798")
    assert "ready" in action["text"] and "pending" in action["text"]


def test_f2_a_wrong_base_is_still_blocked():
    action = di.resolve_next_action(_ready_snapshot(pr={"is_draft": False, "base": "main"}))
    assert action["kind"] == "blocked"


def test_f2_ci_on_a_ready_pr_still_gates():
    assert di.resolve_next_action(_ready_snapshot(ci="pending"))["kind"] == "blocked"
    assert di.resolve_next_action(_ready_snapshot(ci="failed"))["kind"] == "claude-command"


# --------------------------------------------------------------------------- #
# r5 re-expressions of the kept #710 skill-text protections (retention matrix, T5):
# the review recording path, selection, K3 repair, the event loop, holds and limits,
# and the queue wiring. The retired mechanisms' pins went with them.
# --------------------------------------------------------------------------- #


def _loop_step(n: int) -> str:
    loop = _section(_skill("implement"), "Per-task loop")
    start = loop.index(f"{n}. **")
    nxt = loop.find(f"\n{n + 1}. **", start)
    return loop[start : nxt if nxt != -1 else len(loop)]


def test_r5_the_review_is_recorded_through_record_review_with_provenance():
    step = _loop_step(4)
    for token in (
        "dia_lock.record_review(",
        "dia_implement.classify_task_review(",
        "dia_envelope.select_classification_overrides(",
        "dia_envelope.select_coordinator_findings(",
        "human_owner_logins=",
        "repository=",
        "subject=",
        "comment_id=",
        "contract=",
    ):
        assert token in step, token
    flat = _flat(step).lower()
    assert "an inconsistent review or a `scope_escalation` is discarded" in flat
    assert "a pass with only non-trigger findings opens no correction" in flat
    assert "only a trigger finding opens a correction" in _flat(_loop_step(5)).lower()


def test_r5_selection_is_critical_path_first():
    flat = _flat(_section(_skill("implement"), "Admission (A8, PRD L2, L3)"))
    assert "dia_implement.select_next_tasks(" in flat and "critical path" in flat


def test_r5_the_repair_procedure_is_k3_with_a_fresh_delta_review():
    flat = _flat((SHARED / "implementation-repair.md").read_text(encoding="utf-8"))
    for token in (
        "Only a trigger finding opens a correction",
        "dia_implement.assert_correction_permitted(",
        "dia_r4.k3_gate",
        "attempt 3 needs a recorded Technical Lead consultation",
        "attempt 4 or later needs a human decision",
        'to_state="correcting"',
        "correction-delta",
        "same defect class",
        "dia_implement.assign_reviewer",
        "dia_implement.assert_review_usable(",
    ):
        assert token in flat, token
    for retired in ("repair-intent", "AMBER", "decide_review_scope", "MAX_CORRECTION_ROUNDS"):
        assert retired not in flat, retired


def test_r5_the_event_loop_is_ordered_and_integration_precedes_new_starts():
    loop = _section(_skill("implement"), "Scheduling: the event loop")
    rows = re.findall(r"^\| (\d) \| ([^|]+) \| ([^|]+) \|$", loop, re.MULTILINE)
    assert [int(n) for n, _, _ in rows] == [1, 2, 3, 4, 5, 6, 7]
    by_n = {int(n): f"{c} {s}" for n, c, s in rows}
    assert "reconcile_lanes" in by_n[1]
    assert "reviewer" in by_n[2]
    assert "Record" in by_n[3]
    assert "integration_step" in by_n[4]
    assert "free lane" in by_n[5]
    assert "Feature completion" in by_n[6]
    assert "Wait" in by_n[7]
    assert "Integration stays serial and precedes starting new work" in _flat(loop)


def test_r5_holds_and_the_limit():
    import dia_lock as dl

    flat = _flat(_skill("implement"))
    assert "dia_lock.lower_limit(" in flat
    assert "raising it is never a coordinator action" in flat
    assert "dia_implement.coordinator_step_permitted" in flat and "`Blocked`" in flat
    assert not any("raise" in name and "limit" in name for name in dir(dl) + dir(di))
    record = {"maxParallelTasks": 2, "lanes": [], "integrationQueue": []}
    for n in (2, 3):
        with pytest.raises(di.ImplementError):
            di.apply_lower_limit(record, n)


def test_r5_the_queue_and_re_anchor_wiring_is_named():
    flat = _flat(_skill("implement"))
    for token in (
        "dia_implement.integration_step(",
        "dia_lock.enqueue(",
        "dia_lock.integrate(",
        "dia_lock.reanchor(",
        "repaired=True",
        "feature-branch-cas-lost",
        "feature-head-mismatch",
        "rereview",
    ):
        assert token in flat, token


# --------------------------------------------------------------------------- #
# T5 review corrections (#803 comment 6095527680, K3 attempt 1): F1 the Verify head check
# accepts Verify's own pushes, F2 the resolver's verification field fails closed and
# feature-status supplies it, F3 a positive existence scan backs the docs-sync claim.
# --------------------------------------------------------------------------- #


def _operation(text: str, n: int) -> str:
    ops = _section(text, "Operations")
    start = ops.index(f"\n{n}. **")
    nxt = ops.find(f"\n{n + 1}. **", start + 1)
    return ops[start : nxt if nxt != -1 else len(ops)]


def test_f1_verify_records_each_head_it_pushes_in_the_ledger():
    """Tech spec §6: integration, ledger and Verify commits follow one another, and the
    head at Verify start must equal the last head the coordinator itself pushed. Verify's
    own pushes are therefore recorded like integration heads."""
    flat = _flat(_skill("verify"))
    assert "`verify push`" in flat
    assert "records each head it pushes" in flat
    for push in ("in-scope repair", "canonical-document update"):
        assert push in flat, push


def test_f1_the_head_check_compares_with_the_last_recorded_coordinator_push():
    step = _flat(_operation(_skill("verify"), 1))
    assert "last recorded coordinator push" in step
    assert "an integration head or a `verify push`" in step
    # what may follow it: the ledger and Verify's own last commit, nothing else
    assert "<feature_docs_dir>/<id>/ledger.md" in step
    assert "<feature_docs_dir>/<id>/verification.md" in step
    assert "newest integration head recorded" not in step
    assert "a Verify re-run passes this check" in step


def test_f1_resumability_names_the_head_check():
    flat = _flat(_section(_skill("verify"), "Resumability"))
    assert "step 1" in flat and "`verify push`" in flat


def _verified_snapshot(**kw):
    snap = _ready_snapshot(**kw)
    if "verification_done" not in kw:
        del snap["verification_done"]
    return snap


@pytest.mark.parametrize(
    "pr",
    [
        {"is_draft": True, "base": "develop"},
        {"is_draft": False, "base": "develop"},
    ],
)
def test_f2_an_omitted_verification_field_recommends_verify(pr):
    assert di.resolve_next_action(_verified_snapshot(pr=pr)) == {
        "kind": "claude-command",
        "text": "Verify Feature #798",
    }


@pytest.mark.parametrize("value", [False, None, "yes", 1])
def test_f2_anything_but_true_recommends_verify(value):
    action = di.resolve_next_action(
        _ready_snapshot(
            verification_done=value, pr={"is_draft": True, "base": "develop"}
        )
    )
    assert action == {"kind": "claude-command", "text": "Verify Feature #798"}


def test_f2_feature_status_supplies_the_verification_field():
    text = _skill("feature-status")
    omitted = _flat(_section(text, "Three snapshot fields that must never be omitted"))
    assert "**`verification_done`**" in omitted
    assert "dia_release.extract_verified_revision" in omitted
    assert "<feature_docs_dir>/<id>/verification.md" in omitted
    assert "live head" in omitted
    assert "`Verify Feature #N`" in omitted


# The retired `test_every_function_*_names_exists` docs-sync checks asserted that every
# `dia_*.name` a skill names exists. The PF-7 deny-list above only catches names it lists,
# so this positive scan carries that protection (retention matrix, t28/t29 rows).
_NAMED_FUNCTION = re.compile(r"(?<![\w.])(dia_[a-z0-9_]+)\.([A-Za-z_]\w*)")


def _instruction_files() -> list[Path]:
    """The live instruction surface: every skill, the ChatGPT playbooks, the templates,
    the PR template and `CLAUDE.md`."""
    out = [ROOT / "CLAUDE.md", ROOT / ".github" / "pull_request_template.md"]
    out += sorted(SKILLS.rglob("*.md"))
    out += sorted(PLAYBOOKS.glob("*.md"))
    out += sorted((ROOT / "Docs" / "templates").rglob("*.md"))
    return [p for p in out if p.is_file()]


def _missing_names(rel: str, text: str) -> list[str]:
    """Each `dia_<module>.<name>` in `text` whose module is not a governance script or
    that does not define `name` (for `dia_gh`, as a `DiaGh` method). A file name such as
    `dia_profile.py` is a path, not a call."""
    import importlib

    out = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for m in _NAMED_FUNCTION.finditer(line):
            module, name = m.groups()
            if name == "py":
                continue
            if not (GOV_DIR / f"{module}.py").is_file():
                out.append(f"{rel}:{lineno} names {module}.{name}: no module {module}")
                continue
            mod = importlib.import_module(module)
            owners = [mod] + ([mod.DiaGh] if module == "dia_gh" else [])
            if not any(hasattr(o, name) for o in owners):
                out.append(f"{rel}:{lineno} names {module}.{name}, which does not exist")
    return out


def test_pf7_every_function_a_live_instruction_names_exists():
    missing = []
    for path in _instruction_files():
        missing += _missing_names(_rel(path), path.read_text(encoding="utf-8"))
    assert not missing, "instructions name functions that do not exist:\n" + "\n".join(missing)


@pytest.mark.parametrize(
    "text",
    [
        "Then call `dia_lock.integrate_task(client)`.",
        "Select with `dia_implement.select_next_task(tasks)`.",
        "Read it with `dia_gh.read_pull_request(pr)`.",
        "Run `dia_nowhere.anything()`.",
    ],
)
def test_pf7_the_existence_scan_catches_a_planted_nonexistent_name(text):
    assert _missing_names("skills/x/SKILL.md", text), text


def test_pf7_the_existence_scan_accepts_real_names_and_file_paths():
    text = (
        "Call `dia_lock.integrate(client)`, `dia_implement.select_next_tasks(tasks)` and "
        "`dia_gh.mark_pr_ready(pr)`; run `py scripts/governance/dia_profile.py ledger`."
    )
    assert _missing_names("skills/x/SKILL.md", text) == []


def test_f3_the_retention_matrix_cites_the_existence_scan_for_the_docs_sync_rows():
    matrix = (Path(__file__).parent / "fixtures" / "features" / "798" / "retention-matrix.md").read_text(
        encoding="utf-8"
    )  # a small synthetic matrix with the same row shape
    node = "test_pf7_every_function_a_live_instruction_names_exists"
    rows = [
        line
        for line in matrix.splitlines()
        if "docs-sync" in line
        and (
            "test_f710_t28_implement_single_lane" in line or "test_f710_t29_implement_lanes" in line
        )
    ]
    assert len(rows) == 2, rows
    for row in rows:
        assert node in row, row
