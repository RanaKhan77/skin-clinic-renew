#!/usr/bin/env python3
"""Static, fail-closed validator for the DIA lean engineering workflow (spec §13.4).

This is a lightweight rewrite of the old `validate_framework.py`. It inspects
the REAL production inputs — the installer module, `dia-workflow-config.json`,
the canonical `skills/*` sources, the generated adapter trees, the ChatGPT
playbooks, and `dia_gh.py` — and fails closed on any violated invariant. It is
NOT a duplicated hard-coded model of those inputs: every check reads the same
files the workflow ships.

Run: `py -3 scripts/governance/validate_workflow.py` — exit 0 = all invariants
hold; exit 1 = one or more violations (each printed).

Checks (spec §13.4 + §13.3 static parts):
  1. exactly seven installed lean skills;
  2. every installed lean skill carries `disable-model-invocation: true`;
  3. the three shared procedures are NOT installed skills;
  4. config declares exactly the approved eight statuses;
  5. merge method is `squash`;
  6. no-`main` protections are present in `dia_gh.py`;
  7. no user-facing generic set-status command exists;
  8. only approved skill instructions contain a Status-mutation call;
  9. `feature-status` and the lean ChatGPT playbooks contain no mutation operation;
 10. the lean artifact/template set matches the frozen specification;
 11. the adapter trees hold exactly the seven lean skills;
 12. `skills/` holds exactly the seven lean skills and `_shared` (#798 deleted
     the 21 old-framework skills);
 13. the hardening helpers are present AND behave;
 14. every `inv#N` cited on the live workflow surface is DEFINED in the
     invariants document named by `canonical_documents.invariants_path`;
 15. the configuration is valid for an adopter (`--adopter` also rejects placeholders).
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

GOV_DIR = Path(__file__).resolve().parent
ROOT = GOV_DIR.parents[1]
SKILLS_DIR = ROOT / "skills"
SHARED_DIR = SKILLS_DIR / "_shared"
CLAUDE_ADAPTERS = ROOT / ".claude" / "skills"
CURSOR_ADAPTERS = ROOT / ".cursor" / "skills"
TEMPLATES_DIR = ROOT / "Docs" / "templates"
PLAYBOOK_DIR = ROOT / "Docs" / "governance" / "chatgpt-playbooks"
CONFIG_PATH = GOV_DIR / "dia-workflow-config.json"
DIA_GH_PATH = GOV_DIR / "dia_gh.py"

sys.path.insert(0, str(GOV_DIR))
import dia_config  # noqa: E402
import install_skills as inst  # noqa: E402

SEVEN_LEAN = [
    "feature-define",
    "tech-spec",
    "task-plan",
    "implement",
    "verify",
    "release",
    "feature-status",
]
SHARED_PROCEDURES = ["apply-review", "scope-change", "implementation-repair"]
APPROVED_EIGHT_STATUSES = [
    "Backlog",
    "Planning",
    "Ready",
    "In Progress",
    "Review",
    "Blocked",
    "Ready to Merge",
    "Done",
]
LEAN_TEMPLATES = {"PRD.md", "tech-spec.md", "verification.md"}

# Skills permitted to perform a Project Status mutation (spec §7, §13.3-status).
APPROVED_STATUS_MUTATORS = {"implement", "release"}
# Status-mutating dia_gh calls specifically (a Status write, not issue/PR/link
# creation, which are separate operations).
STATUS_MUTATION_MARKERS = [
    "dia_gh.set_status",
    "dia_gh.set_item_status",
    "dia_gh.replace_status_options",
    "dia_gh.refresh_status_options",
]
# Any mutating dia_gh call (used for the read-only / review-only guarantees).
ANY_MUTATION_MARKERS = STATUS_MUTATION_MARKERS + [
    "dia_gh.create_issue",
    "dia_gh.comment_on_issue",
    "dia_gh.close_issue",
    "dia_gh.create_draft_pr",
    "dia_gh.squash_merge",
    "dia_gh.mark_pr_ready",
    "dia_gh.mark_pr_draft",
    "dia_gh.link_sub_issues",
    "dia_gh.link_blocked_by",
    "dia_gh.set_field_by_name",
    "dia_gh.assign",
]
# The lean ChatGPT review surface (W5); #798 deleted the six superseded
# playbooks, so this directory holds only these.
LEAN_PLAYBOOKS = [
    "README-lean.md",
    "review-planning.md",
    "review-implementation-task.md",
    "review-discovered-bugs.md",
    "final-acceptance-review.md",
]


# --------------------------------------------------------------------------- #
# invariant identity — authoritative DEFINITIONS only.
#
# Relocated VERBATIM from the retired `dia_canon_audit.py` (#443, NR-10). The
# canonical-document impact AUDIT proved a process and is gone with nothing in
# its place; this one live correctness property is not: a cited `inv#N` that is
# not DEFINED in the configured invariants document must still fail CI. It does, through
# check 14 below and `test_validate_workflow.test_happy_path_real_repo_passes`,
# which both required CI workflows collect. No new CI job was added for it.
# --------------------------------------------------------------------------- #
_INV_REF_RE = re.compile(r"inv#[A-Za-z0-9][A-Za-z0-9.\-]*")
# An authoritative invariant DEFINITION line (not a prose reference):
#   "12. **ALWAYS** …"                        -> inv#12   (plain ordered rule)
_PLAIN_RULE_RE = re.compile(r"^\s*(\d+)\.\s+\*\*")
#   "inv#57: …", "**inv#C6R-01:** …", "- **inv#CRC-1** — …"
_DEF_LINE_RE = re.compile(
    r"^\s*(?:[-*]\s+)?\*{0,2}(inv#[A-Za-z0-9][A-Za-z0-9.\-]*)\*{0,2}\s*(?:[:(]|—|-|\*\*)"
)
# Inline-parenthetical bold-heading definition: "**Live smoke confirmation (inv#103a):**".
# Requires a bold-heading line whose parenthetical contains ONLY the id + a
# trailing colon, so a prose "(extends inv#21)" reference is NOT matched.
_PAREN_DEF_RE = re.compile(r"^\s*\*\*[^\n]*?\(\s*(inv#[A-Za-z0-9][A-Za-z0-9.\-]*)\s*\)\s*:")


@dataclass
class Problem:
    code: str
    message: str
    doc: str | None = None  # the canonical doc this problem is about (if any)

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"[{self.code}] {self.message}"


@dataclass
class AuditResult:
    ok: bool = True
    problems: list[Problem] = field(default_factory=list)

    def add(self, code: str, message: str, doc: str | None = None) -> None:
        self.problems.append(Problem(code, message, doc))
        self.ok = False


def valid_invariant_ids(invariants_text: str) -> set[str]:
    """Every invariant DEFINED in the configured invariants document — the plain ordered rules
    (``N. **…``) as ``inv#N`` plus explicit ``inv#…`` definition lines. A prose
    reference (``… extends inv#21``, an explanatory mention of a removed id) is
    NOT a definition and does not make a citation valid."""
    ids: set[str] = set()
    for line in (invariants_text or "").splitlines():
        m = _PLAIN_RULE_RE.match(line)
        if m:
            ids.add(f"inv#{m.group(1)}")
        m2 = _DEF_LINE_RE.match(line)
        if m2:
            ids.add(m2.group(1))
        m3 = _PAREN_DEF_RE.match(line)
        if m3:
            ids.add(m3.group(1))
    return ids


def validate_invariant_refs(refs: list[str], invariants_text: str) -> AuditResult:
    """Validate that inv#N citations in a task contract actually exist as
    definitions (used by task-planning / implementation)."""
    result = AuditResult()
    valid = valid_invariant_ids(invariants_text)
    for ref in refs:
        for token in _INV_REF_RE.findall(ref):
            if token not in valid:
                result.add("inv-invalid", f"cited invariant does not exist: {token}")
    return result


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _frontmatter(path: Path) -> str:
    text = _read(path)
    if not text.startswith("---\n"):
        return ""
    return text[4:].partition("\n---\n")[0]


_PLACEHOLDER_RE = re.compile(r"<[^<>\n]+>|\bowner/repo\b|your-github-login")
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
GOVERNANCE_DIR = "scripts/governance/"


def _unpopulated(value, path: str = "") -> list[str]:
    """Paths of every placeholder string left in the config (``$note`` keys are prose)."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if not str(key).startswith("$"):
                found += _unpopulated(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            found += _unpopulated(item, f"{path}[{i}]")
    elif isinstance(value, str) and (_PLACEHOLDER_RE.search(value) or value.strip() == "?"):
        found.append(f"{path}={value!r}")
    return found


def _component_problems(config: dict) -> list[str]:
    problems: list[str] = []
    comps = (config.get("ci_selection") or {}).get("components", [])
    if not isinstance(comps, list):
        return ["ci_selection.components must be a list"]
    names: set[str] = set()
    for i, comp in enumerate(comps):
        where = f"ci_selection.components[{i}]"
        if not isinstance(comp, dict):
            problems.append(f"{where} must be an object")
            continue
        name = comp.get("name")
        if not isinstance(name, str) or not name.strip():
            problems.append(f"{where}.name must be a non-empty string")
        elif name in names:
            problems.append(f"{where}.name {name!r} is duplicated")
        else:
            names.add(name)
        paths = comp.get("paths")
        if not isinstance(paths, list) or not paths or not all(
            isinstance(x, str) and x.strip() for x in paths
        ):
            problems.append(f"{where}.paths must be a non-empty list of path prefixes")
        if "tests" in comp and not isinstance(comp["tests"], list):
            problems.append(f"{where}.tests must be a list")
        cmds = comp.get("commands")
        if cmds is not None and (
            not isinstance(cmds, dict) or not all(isinstance(v, str) for v in cmds.values())
        ):
            problems.append(f"{where}.commands must map names to command strings")
    return problems


def config_problems(config: dict, root: Path = ROOT, adopter: bool = False) -> list[str]:
    """Why the configuration is not a valid adopter configuration (empty ⇒ valid).

    The default mode accepts the shipped template (its placeholders are well-formed values);
    ``adopter=True`` additionally reports every placeholder still left as unpopulated."""
    problems: list[str] = []
    repo = config.get("repository")
    if not isinstance(repo, str) or not _REPO_RE.match(repo):
        problems.append(f"repository must be 'owner/name'; got {repo!r}")
    for key in ("integration_branch", "main_branch"):
        if not isinstance(config.get(key), str) or not config[key].strip():
            problems.append(f"{key} must be a non-empty string")
    owners = config.get("human_owner_github_logins")
    if not isinstance(owners, list) or not owners or not all(
        isinstance(o, str) and o.strip() for o in owners
    ):
        problems.append("human_owner_github_logins must be a non-empty list of logins")
    if config.get("statuses") != APPROVED_EIGHT_STATUSES:
        problems.append(f"statuses must be exactly {APPROVED_EIGHT_STATUSES}")
    project = config.get("github_project")
    if not isinstance(project, dict) or not str(project.get("node_id") or "").strip():
        problems.append("github_project.node_id is required")
    risk = config.get("high_risk_paths")
    if not isinstance(risk, list) or not any(
        isinstance(p, str) and GOVERNANCE_DIR.startswith(p.replace("\\", "/").rstrip("/") + "/")
        for p in risk
    ):
        problems.append(f"high_risk_paths must include the governance folder {GOVERNANCE_DIR!r}")
    docs = (config.get("canonical_documents") or {}).get("paths")
    if not isinstance(docs, list) or not docs:
        problems.append("canonical_documents.paths must be a non-empty list")
    else:
        for rel in docs:
            if not isinstance(rel, str) or not (root / rel).is_file():
                problems.append(f"canonical document {rel!r} does not exist in the repository root")
    ci = config.get("required_ci") or {}
    no_ci = ci.get("no_ci") or {}
    if no_ci.get("enabled"):
        if ci.get("workflows") or ci.get("push_run"):
            problems.append(
                "required_ci.no_ci.enabled must not be set together with configured "
                "workflows or push_run (no-CI evidence never stands in for configured CI)"
            )
        if not str(no_ci.get("approved") or "").strip():
            problems.append("required_ci.no_ci.approved must link the decision that approved it")
    problems += _component_problems(config)
    for module, func in (
        ("dia_gh", "required_ci_config_problems"),
        ("dia_ci_select", "ci_selection_config_problems"),
    ):
        try:
            mod = __import__(module)
        except Exception as exc:  # an unimportable module is itself a failure
            problems.append(f"cannot import {module} to validate the configuration: {exc}")
            continue
        check = getattr(mod, func, None)
        if check is None:
            print(f"  (skipped: {module}.{func} is not available)", file=sys.stderr)
            continue
        problems += [str(p) for p in check(config)]
    if adopter:
        problems += [f"unpopulated placeholder: {item}" for item in _unpopulated(config)]
        if not ci.get("workflows") and not no_ci.get("enabled"):
            problems.append(
                "decide CI or no-CI: neither required CI (required_ci.workflows is empty) nor "
                "the explicit no-CI path (required_ci.no_ci.enabled) has been selected"
            )
    return problems


def run_checks(adopter: bool = False) -> list[str]:
    """Return a list of failure messages (empty ⇒ all invariants hold)."""
    failures: list[str] = []

    def fail(msg: str) -> None:
        failures.append(msg)

    # 1. exactly seven installed lean skills
    if inst.SKILLS != SEVEN_LEAN:
        fail(f"[1] installed catalogue must be exactly {SEVEN_LEAN}; got {inst.SKILLS}")

    # 2. every installed lean skill carries disable-model-invocation: true
    for name in inst.SKILLS:
        skill = SKILLS_DIR / name / "SKILL.md"
        if not skill.is_file():
            fail(f"[2] missing installed skill source: skills/{name}/SKILL.md")
            continue
        fm = _frontmatter(skill)
        if f"name: {name}" not in fm:
            fail(f"[2] skills/{name}/SKILL.md frontmatter missing `name: {name}`")
        if "disable-model-invocation: true" not in fm:
            fail(f"[2] skills/{name}/SKILL.md missing `disable-model-invocation: true`")

    # 3. the three shared procedures are NOT installed skills
    for name in SHARED_PROCEDURES:
        proc = SHARED_DIR / f"{name}.md"
        if not proc.is_file():
            fail(f"[3] missing shared procedure: skills/_shared/{name}.md")
            continue
        if _read(proc).startswith("---\n"):
            fail(f"[3] shared procedure {name}.md must not carry skill frontmatter")
        if name in inst.SKILLS:
            fail(f"[3] shared procedure {name} must not be an installed skill")
        if (CLAUDE_ADAPTERS / name).exists() or (CURSOR_ADAPTERS / name).exists():
            fail(f"[3] shared procedure {name} must not have a generated adapter")

    # config-based checks (4, 5)
    try:
        config = json.loads(_read(CONFIG_PATH))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"[4/5] cannot read dia-workflow-config.json: {exc}")
        config = {}

    # 4. config declares exactly the approved eight statuses
    if config.get("statuses") != APPROVED_EIGHT_STATUSES:
        fail(
            f"[4] config statuses must be exactly {APPROVED_EIGHT_STATUSES}; "
            f"got {config.get('statuses')}"
        )

    # 5. merge method is squash
    if config.get("merge_method") != "squash":
        fail(f"[5] config merge_method must be 'squash'; got {config.get('merge_method')!r}")

    # 15. the configuration is valid for an adopter (shape, owners, statuses, governance path,
    #     canonical documents, CI and selection config); `--adopter` also rejects placeholders.
    for problem in config_problems(config, ROOT, adopter) if config else []:
        fail(f"[15] config: {problem}")

    # 6. no-main protections present in dia_gh.py
    try:
        gh_src = _read(DIA_GH_PATH)
    except OSError as exc:
        fail(f"[6] cannot read dia_gh.py: {exc}")
        gh_src = ""
    if "def _reject_main" not in gh_src:
        fail("[6] dia_gh.py missing the `_reject_main` guard")
    # both destructive base operations must invoke the guard
    for fn in ("create_draft_pr", "squash_merge"):
        m = re.search(rf"def {fn}\(.*?(?=\n    def |\Z)", gh_src, re.DOTALL)
        body = m.group(0) if m else ""
        if "_reject_main" not in body:
            fail(f"[6] dia_gh.{fn} does not call _reject_main")
        if "integration_branch" not in body:
            fail(f"[6] dia_gh.{fn} does not assert base == integration_branch")

    # 7. no user-facing generic set-status command exists
    if "set-status" in inst.SKILLS or "set_status" in inst.SKILLS:
        fail("[7] a generic set-status skill must not be installed")
    for name in inst.SKILLS:
        skill = SKILLS_DIR / name / "SKILL.md"
        if not skill.is_file():
            continue
        m = re.search(r"^## Trigger\b(.*?)(?=^## )", _read(skill), re.DOTALL | re.MULTILINE)
        trigger = (m.group(1) if m else "").lower()
        if re.search(r"set[\s-]status of #", trigger) or "generic set-status" in trigger:
            fail(f"[7] skills/{name}/SKILL.md exposes a generic set-status command")

    # 8. only approved skill instructions contain a Status-mutation call
    for name in inst.SKILLS:
        skill = SKILLS_DIR / name / "SKILL.md"
        if not skill.is_file():
            continue
        text = _read(skill)
        if any(marker in text for marker in STATUS_MUTATION_MARKERS):
            if name not in APPROVED_STATUS_MUTATORS:
                fail(
                    f"[8] skills/{name}/SKILL.md contains a Status-mutation call "
                    f"but is not an approved mutator {sorted(APPROVED_STATUS_MUTATORS)}"
                )

    # 9. feature-status + lean ChatGPT playbooks contain no mutation operation
    fs = SKILLS_DIR / "feature-status" / "SKILL.md"
    if fs.is_file():
        fs_text = _read(fs)
        for marker in ANY_MUTATION_MARKERS:
            if marker in fs_text:
                fail(f"[9] feature-status must contain no mutation; found {marker!r}")
    for pb in LEAN_PLAYBOOKS:
        path = PLAYBOOK_DIR / pb
        if not path.is_file():
            fail(f"[9] missing lean ChatGPT playbook: {pb}")
            continue
        text = _read(path)
        for marker in ANY_MUTATION_MARKERS:
            if marker in text:
                fail(f"[9] ChatGPT playbook {pb} must contain no mutation; found {marker!r}")

    # 10. lean artifact/template set matches the frozen specification
    for tmpl in LEAN_TEMPLATES:
        if not (TEMPLATES_DIR / tmpl).is_file():
            fail(f"[10] missing lean template: Docs/templates/{tmpl}")
    referenced: set[str] = set()
    for name in inst.SKILLS:
        skill = SKILLS_DIR / name / "SKILL.md"
        if skill.is_file():
            referenced.update(re.findall(r"Docs/templates/([\w.-]+\.md)", _read(skill)))
    stray = referenced - LEAN_TEMPLATES
    if stray:
        fail(f"[10] lean skills reference non-lean templates: {sorted(stray)}")

    # 11. the adapter trees hold exactly the seven lean skills
    for tree, label in ((CLAUDE_ADAPTERS, "Claude"), (CURSOR_ADAPTERS, "Cursor")):
        if not tree.is_dir():
            fail(f"[11] missing adapter tree: {tree.relative_to(ROOT)}")
            continue
        live = sorted(p.name for p in tree.iterdir() if p.is_dir())
        if set(live) != set(SEVEN_LEAN):
            fail(f"[11] {label} adapters must be exactly the seven lean skills; got {live}")

    # 12. the canonical skill source is exactly the seven lean skills and `_shared`
    #     (#798, PRD D1: the 21 old-framework skills are deleted, not retained)
    sources = sorted(p.name for p in SKILLS_DIR.iterdir() if p.is_dir())
    if set(sources) != set(SEVEN_LEAN) | {"_shared"}:
        fail(f"[12] skills/ must hold exactly the seven lean skills and _shared; got {sources}")

    # 13. Feature #305 hardening helpers are present AND behave (exercised, not
    #     keyword-presence): freshness, task-body sections, completion gate,
    #     next-action resolver, correction budget, visibility parent-integrity.
    _check_hardening_helpers(fail)

    # 14. every inv#N cited on the live workflow surface is really defined.
    _check_live_invariant_citations(fail)

    return failures


# `inv#N` is the documented PLACEHOLDER the instructions use when they talk
# about citing an invariant in general ("record the applicable `inv#N`"). It is
# not a citation of anything and is the only token exempt here. The trailing
# guard matters: without it, stripping the literal would also eat the prefix of
# a REAL bad citation like `inv#NOPE-999` and hide it.
_INVARIANT_PLACEHOLDER_RE = re.compile(r"inv#N(?![A-Za-z0-9.\-])")


def _live_invariant_citation_files() -> list[Path]:
    """The files the LEAN workflow actually executes: the seven installed
    skills, the shared procedures they include, the lean ChatGPT playbooks and
    the lean templates.

    Deliberately excluded, and not by oversight: every historical Feature record —
    those cite the invariants that existed when they were written, and this
    check exists to stop a LIVE instruction pointing at an invariant that does
    not exist, not to rewrite history.
    """
    paths = [SKILLS_DIR / name / "SKILL.md" for name in inst.SKILLS]
    paths += sorted(SHARED_DIR.glob("*.md"))
    paths += [PLAYBOOK_DIR / pb for pb in LEAN_PLAYBOOKS]
    paths += [TEMPLATES_DIR / tmpl for tmpl in sorted(LEAN_TEMPLATES)]
    return [p for p in paths if p.is_file()]


def _check_live_invariant_citations(fail) -> None:
    """A cited `inv#N` that is not DEFINED in the configured invariants document fails, here
    and therefore in CI (#443, NR-10). This is the one live correctness property
    the retired canonical-document audit carried; `validate_invariant_refs`
    above is that module's own implementation, relocated verbatim and called
    as-is."""
    canonical = dia_config.section("canonical_documents")
    inv_rel = canonical.get("invariants_path") if isinstance(canonical, dict) else None
    if not inv_rel:
        fail("[14] dia-workflow-config.json has no `canonical_documents.invariants_path`")
        return
    try:
        invariants = _read(ROOT / inv_rel)
    except OSError as exc:
        fail(f"[14] cannot read {inv_rel}: {exc}")
        return
    for path in _live_invariant_citation_files():
        text = _INVARIANT_PLACEHOLDER_RE.sub("", _read(path))
        for problem in validate_invariant_refs([text], invariants).problems:
            fail(f"[14] {path.relative_to(ROOT).as_posix()}: {problem.message}")


def _check_hardening_helpers(fail) -> None:
    """Behaviorally exercise the Feature #305 hardening guards (PRD req 18 /
    task T8). Each helper is imported and CALLED with a minimal input; a
    missing helper or a wrong result is a `[13]` failure. This is the inverse
    of a keyword-presence check — a helper that exists but no longer fails
    closed is caught here."""
    try:
        import dia_definition as dd
        import dia_envelope as de
        import dia_implement as di
        import dia_visibility as vis
    except Exception as exc:  # pragma: no cover - import wiring
        fail(f"[13] cannot import a hardening module: {exc}")
        return

    # planning package identity: the review binds to the package it reviewed and
    # nothing else (#443, NR-8). The gate is plain equality on this id, so a
    # package whose components moved is a different package.
    try:
        same = dd.compute_planning_package_id("a", "b", "c")
        if same != dd.compute_planning_package_id("a", "b", "c"):
            fail("[13] compute_planning_package_id is not stable for identical components")
        if same == dd.compute_planning_package_id("b", "a", "c"):
            fail("[13] compute_planning_package_id ignores component order")
        if dd.compute_planning_package_id(None, "b", "c") != dd.compute_planning_package_id(
            "none", "b", "c"
        ):
            fail("[13] an absent package component is not the literal 'none'")
    except Exception as exc:
        fail(f"[13] compute_planning_package_id raised unexpectedly: {exc}")

    # the planning gate is the ONE planning review type, and a retired one is
    # refused rather than silently accepted
    try:
        if de.PLANNING_REVIEW_TYPES != {"planning"}:
            fail(f"[13] PLANNING_REVIEW_TYPES is not exactly {{'planning'}}: {de.PLANNING_REVIEW_TYPES}")
        try:
            de.consume_planning_decision([], "r/r", 1, "task-plan", "x", set())
            fail("[13] consume_planning_decision did NOT refuse a retired planning review type")
        except ValueError:
            pass
    except Exception as exc:
        fail(f"[13] the planning gate raised unexpectedly: {exc}")

    # dia-risk declaration: a case outside the closed set must fail closed on WRITE
    try:
        dd.build_dia_risk_block("trivial")
        fail("[13] build_dia_risk_block did NOT refuse a case outside the closed set")
    except dd.DefinitionError:
        pass
    except Exception as exc:
        fail(f"[13] build_dia_risk_block raised the wrong error type: {exc}")

    # risk resolution: a declaration can never LOWER the resolved case (#443, NR-1)
    try:
        if di.resolve_risk_case("docs-config", ["scripts/governance/dia_gh.py"]) != "high-risk":
            fail("[13] resolve_risk_case let a docs-config declaration lower a high-risk diff")
        if di.resolve_risk_case(None, ["Docs/a.md"]) != "ordinary":
            fail("[13] resolve_risk_case did not resolve an absent declaration to 'ordinary'")
    except Exception as exc:
        fail(f"[13] resolve_risk_case raised unexpectedly: {exc}")

    # next-action resolver: a fully-closed Feature resolves to 'complete'
    done_snapshot = {
        "prd_present": True,
        "spec_present": True,
        "arch_approved": True,
        "task_plan_present": True,
        "planning_gate": "accepted",
        "package_changed": False,
        "tasks": [],
        "verification_done": True,
        "merged": True,
        "closure_complete": True,
    }
    try:
        done = di.resolve_next_action(done_snapshot)
        if done.get("kind") != "complete":
            fail(f"[13] resolve_next_action(done) != 'complete' (got {done.get('kind')!r})")
    except Exception as exc:
        fail(f"[13] resolve_next_action raised unexpectedly: {exc}")

    # correction bound, K3 per problem (#798: K3-only). The durable PAIR is the
    # authority (#443, NR-5): a fresh reservation is attempt 1; attempt 3 on the
    # SAME problem needs a recorded Technical Lead consultation, attempt 4 a human
    # decision; a different problem starts over at 1.
    try:
        fresh = {"state": "active", "correctionProblemId": None, "correctionAttempts": 0}
        if di.assert_correction_permitted(fresh, problem_id="p") != 1:
            fail("[13] the first correction attempt is not reserved as attempt 1")
        spent = {"state": "active", "correctionProblemId": "p", "correctionAttempts": 2}
        try:
            di.assert_correction_permitted(spent, problem_id="p")
            fail("[13] attempt 3 on the same problem was NOT refused without a TL record")
        except di.IsolationError:
            pass
        if di.assert_correction_permitted(spent, problem_id="p", tl_record=1) != 3:
            fail("[13] attempt 3 with a recorded TL consultation was not permitted")
        third = {"state": "active", "correctionProblemId": "p", "correctionAttempts": 3}
        try:
            di.assert_correction_permitted(third, problem_id="p", tl_record=1)
            fail("[13] attempt 4 on the same problem was NOT refused without a human decision")
        except di.IsolationError:
            pass
        if di.assert_correction_permitted(spent, problem_id="other") != 1:
            fail("[13] a different problem did not start again at attempt 1")
    except Exception as exc:
        fail(f"[13] assert_correction_permitted raised unexpectedly: {exc}")

    # visibility: a task with no native parent must fail closed
    try:
        vis.verify_task_parent(1, 2, [])
        fail("[13] verify_task_parent did NOT fail closed on a task with no parent")
    except vis.VisibilityError:
        pass
    except Exception as exc:
        fail(f"[13] verify_task_parent raised the wrong error type: {exc}")

    # T4 guards (AC5): a collection/env error must NOT classify as behavioral-red,
    # and the placeholder scanner must flag an unexplained placeholder.
    try:
        if di.classify_test_outcome("errors during collection", 2) == "behavioral-red":
            fail("[13] classify_test_outcome misclassified a collection error as behavioral-red")
        if not any(f["kind"] == "todo" for f in di.scan_placeholders({"m.py": "# TODO: x\n"})):
            fail("[13] scan_placeholders did not flag an unexplained TODO")
    except Exception as exc:
        fail(f"[13] T4 guard exercise raised unexpectedly: {exc}")

    # T6 escalation boundary (AC5): attempts below MAX do not escalate; an
    # exhausted budget does; an approved category always does.
    try:
        if di.should_escalate(0) is not False:
            fail("[13] should_escalate escalated on the first attempt")
        if di.should_escalate(di.CorrectionBudget.MAX_ATTEMPTS) is not True:
            fail("[13] should_escalate did NOT escalate on an exhausted budget")
        if di.should_escalate(0, category="scope") is not True:
            fail("[13] should_escalate did NOT escalate on an approved category")
    except Exception as exc:
        fail(f"[13] T6 escalation-boundary exercise raised unexpectedly: {exc}")

    # Closed Feature-mode vocabulary (inv#74, Feature #431 / F431-T1; #798):
    # `release-derived` round-trips; the retired `fast-fix` is still READ but
    # never written; every other value fails closed on BOTH write and read.
    try:
        marker = {"v": 1, "mode": "release-derived"}
        if dd.extract_dia_mode(dd.build_dia_mode_block("release-derived")) != marker:
            fail("[13] dia-mode 'release-derived' does not round-trip through build/extract")
        if dd.extract_dia_mode('```dia-mode\n{"v":1,"mode":"fast-fix"}\n```') != {
            "v": 1,
            "mode": "fast-fix",
        }:
            fail("[13] extract_dia_mode no longer reads a historical fast-fix marker")
        try:
            dd.build_dia_mode_block("fast-fix")
            fail("[13] build_dia_mode_block wrote the retired fast-fix marker")
        except dd.DefinitionError:
            pass
        try:
            dd.build_dia_mode_block("slow-fix")
            fail("[13] build_dia_mode_block did NOT fail closed on an unknown dia-mode")
        except dd.DefinitionError:
            pass
        try:
            dd.extract_dia_mode('```dia-mode\n{"v":1,"mode":"slow-fix"}\n```')
            fail("[13] extract_dia_mode did NOT fail closed on an unknown dia-mode")
        except dd.DefinitionError:
            pass
        if di.is_release_derived_mode({"v": 1, "mode": "release-derived"}) is not True:
            fail("[13] is_release_derived_mode did not match a release-derived marker")
        if di.is_release_derived_mode({"v": 1, "mode": "fast-fix"}) is not False:
            fail("[13] is_release_derived_mode matched a fast-fix marker")
    except Exception as exc:
        fail(f"[13] closed dia-mode enum exercise raised unexpectedly: {exc}")

    # Governed conversion entry (FR-4, Feature #431 / F431-T5): the exact
    # invocation is the ONLY door into conversion, the creation-time flag never
    # opens it, artifact absence never implies it, and all ten preconditions
    # stay declared. Check 1 above already pins the catalogue at seven, so this
    # only has to prove the entry itself did not widen.
    try:
        if dd.parse_conversion_invocation("Convert feature #431 to release-derived") != 431:
            fail("[13] the exact conversion invocation is not recognised")
        for text in (
            None,
            "",
            "Define feature --release-derived",
            "Define feature --release-derived #431",
            "Convert feature 431 to release-derived",
            "Please Convert feature #431 to release-derived",
        ):
            if dd.parse_conversion_invocation(text) is not None:
                fail(f"[13] {text!r} was accepted as a conversion invocation")
        try:
            dd.require_conversion_invocation(None)
            fail("[13] require_conversion_invocation did NOT fail closed without an invocation")
        except dd.ConversionError as exc:
            if exc.reason != dd.CONVERT_NO_EXPLICIT_INVOCATION:
                fail(f"[13] absent conversion invocation refused with {exc.reason!r}")
        if len(dd.CONVERSION_PRECONDITIONS) != 10:
            fail(
                "[13] the FR-4 preflight must declare exactly ten preconditions; got "
                f"{len(dd.CONVERSION_PRECONDITIONS)}"
            )
        if dd.conversion_authorizes_implementation({}) is not False:
            fail("[13] a conversion preflight must never authorize implementation")
    except Exception as exc:
        fail(f"[13] governed conversion entry exercise raised unexpectedly: {exc}")


def main(argv: list[str] | None = None) -> int:
    try:
        dia_config.require_python()
    except RuntimeError as exc:
        print(f"VALIDATE WORKFLOW: FAILED: {exc}", file=sys.stderr)
        return 1
    adopter = "--adopter" in (sys.argv[1:] if argv is None else argv)
    failures = run_checks(adopter=adopter)
    if failures:
        print("VALIDATE WORKFLOW: FAILED")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("VALIDATE WORKFLOW: PASSED")
    print(f"  Installed lean skills: {len(inst.SKILLS)}")
    print(f"  Shared procedures (not installed): {len(SHARED_PROCEDURES)}")
    print(f"  Statuses: {len(APPROVED_EIGHT_STATUSES)}  merge: squash  no-main: guarded")
    print(f"  Lean templates: {sorted(LEAN_TEMPLATES)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
