"""The AGENTS.md / CLAUDE.md entry-point templates and their adoption.

DIA's workflow is the reference for human invocation. The templates therefore carry DIA's exact
trigger phrases and DIA's own sentences (the complete kernel A6 paragraph, K5, K6 and the release
authorization), state that
all seven skills carry ``disable-model-invocation: true`` and run only when a human types the exact
trigger phrase, and contain no routing language: no natural-language interpretation, no reading a
SKILL.md to run a skill, no automatic start of another stage. They stay lightweight, name the
governance runtime requirement without any machine-specific path, and the adoption playbook installs
them without overwriting a project's own instructions.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ENTRY = ROOT / "Docs" / "governance" / "entry-points"
AGENTS = (ENTRY / "AGENTS.md").read_text(encoding="utf-8")
CLAUDE = (ENTRY / "CLAUDE.md").read_text(encoding="utf-8")
PLAYBOOK = (ROOT / "Docs" / "governance" / "adoption-playbook.md").read_text(encoding="utf-8")
BEGIN, END = "<!-- engineering-workflow:begin -->", "<!-- engineering-workflow:end -->"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("**", "")).strip()


KERNEL = _norm((ROOT / "Docs/governance/dia-engineering-workflow-kernel.md").read_text(encoding="utf-8"))
GUIDE = _norm((ROOT / "Docs/dia-lean-workflow-guide.md").read_text(encoding="utf-8"))
SPEC = _norm((ROOT / "Docs/governance/dia-workflow-lean-technical-spec.md").read_text(encoding="utf-8"))
RELEASE = _norm((ROOT / "skills/release/SKILL.md").read_text(encoding="utf-8"))
SKILLS = sorted(p.name for p in (ROOT / "skills").iterdir() if p.is_dir() and p.name != "_shared")

# DIA's exact trigger phrases (CLAUDE.md "Short-command workflow" and guide section 7).
TRIGGERS = {
    "`Define feature` / `Define feature --fast` / `Define feature --release-derived`": "feature-define",
    "`Convert feature #N to release-derived`": "feature-define",
    "`Write tech spec for #N`": "tech-spec",
    "`Plan tasks for #N`": "task-plan",
    "`Implement Feature #N`": "implement",
    "`Verify Feature #N`": "verify",
    "`Release Feature #N`": "release",
    "`Status of #N`": "feature-status",
}

# DIA's own sentences, quoted verbatim by AGENTS.md; each must also be in its source document.
KERNEL_QUOTES = [
    "The workflow in this kernel is the default.",
    "The Product Owner may explicitly direct a shorter execution path for a change, up to direct "
    "execution with no PRD, tech spec, task plan, planning review or final acceptance.",
    "The Product Owner names the path; the coordinator does not assemble one from combinations of stages.",
    "The coordinator may recommend a path and name material risks; the Product Owner decides.",
    "No agent acts on human authority without that human's explicit instruction.",
    "One explicit human merge action per merge, bound to the head. There is no exception, "
    "Micro Changes included.",
]
RELEASE_QUOTES = [
    "with the human's explicit in-session merge authorization",
    "Without that in-session authorization, do not proceed; a ChatGPT `verdict` or a native "
    "`APPROVED` review is never authorization.",
]


def _trigger_table() -> dict[str, str]:
    rows = {}
    for line in CLAUDE.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 2 and cells[0] not in ("Command", "---"):
            rows[cells[0]] = cells[1].strip("`")
    return rows


def test_both_templates_are_one_marked_block():
    for text in (AGENTS, CLAUDE):
        assert text.count(BEGIN) == 1 and text.count(END) == 1
        assert text.strip().startswith(BEGIN) and text.strip().endswith(END)


def test_templates_stay_lightweight():
    assert len(AGENTS.splitlines()) <= 20
    assert len(CLAUDE.splitlines()) <= 40


def test_claude_lists_exactly_dias_trigger_phrases_for_the_seven_skills():
    assert _trigger_table() == TRIGGERS
    assert set(TRIGGERS.values()) == set(SKILLS) and len(SKILLS) == 7
    for name in SKILLS:
        assert (ROOT / "skills" / name / "SKILL.md").is_file()


def test_the_trigger_phrases_are_dias_own_guide_commands():
    # each command text is in the guide's command table (the package copy of DIA's section 7)
    for command in TRIGGERS:
        for part in command.split(" / "):
            assert part in GUIDE, part


def test_no_invented_trigger_phrase():
    for invented in (
        "Create technical specification",
        "Write technical specification",
        "Plan Feature #N",
        "Feature status",
        "new feature",
    ):
        assert invented not in CLAUDE and invented not in AGENTS, invented


def test_all_seven_skills_are_human_invoked_only_in_the_skills_and_in_the_template():
    for name in SKILLS:
        for path in (
            ROOT / "skills" / name / "SKILL.md",
            ROOT / ".claude" / "skills" / name / "SKILL.md",
        ):
            front = path.read_text(encoding="utf-8").replace("\r\n", "\n").split("\n---\n")[0]
            assert re.search(r"^disable-model-invocation: true$", front, re.M), path
    assert "All seven skills carry `disable-model-invocation: true`" in CLAUDE
    assert "they run only when a human types the exact trigger phrase, never by model inference" in CLAUDE
    assert "run only when a human types the exact trigger phrase, never by model inference" in GUIDE


def test_leaf_skills_and_no_automatic_start_of_another_stage():
    assert (
        "each is a leaf skill invoked directly by its trigger command, not routed through an orchestrator"
        in CLAUDE
    )
    assert "No procedure model-invokes a disabled skill" in CLAUDE
    assert "no workflow skill automatically invokes another workflow stage" in CLAUDE
    # DIA's own statement of the same rule
    assert "no procedure model-invokes a disabled skill" in SPEC.lower() or (
        "never cause the model to auto-invoke a disabled skill" in SPEC
    )


def test_no_routing_language_that_bypasses_the_invocation_restriction():
    forbidden = (
        "natural",
        "in any wording",
        "interpret",
        "intent",
        "open the file",
        "read the named",
        "read and follow",
        "follow it exactly",
        "yourself",
        "any other request",
        "ask the po",
        "which path it takes",
    )
    for text in (AGENTS, CLAUDE):
        low = text.lower()
        for phrase in forbidden:
            assert phrase not in low, phrase


CLARIFICATION = (
    "These skills never auto-invoke. When the human gives a request that belongs to one of these "
    "phases without invoking it, name the skill as the recommended next action and ask the human to "
    "invoke it with their requirement (for example `/feature-define <requirement>`). Do not start the "
    "skill, do not read its `SKILL.md` to run it, and create no issue, branch, document or code first. "
    "After the human invokes a skill, execute only the explicitly invoked stage. On completion, report "
    "the result and, where appropriate, recommend the next human-invoked command without executing it."
)
STATEMENT = "no workflow skill automatically invokes another workflow stage."


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", _norm(text)) if s.strip()]


def _norm_keep_paragraphs(text: str) -> str:
    # collapse whitespace inside a paragraph, keep the blank line between paragraphs
    return "\n\n".join(re.sub(r"\s+", " ", p).strip() for p in text.split("\n\n"))


def test_clarification_follows_the_no_automatic_stage_statement_verbatim():
    assert CLARIFICATION in _norm(CLAUDE)
    raw = CLAUDE.replace("\r\n", "\n")
    assert STATEMENT + "\n\n" + CLARIFICATION in _norm_keep_paragraphs(raw)  # the very next paragraph
    assert raw.index(STATEMENT) < raw.index("These skills never auto-invoke") < raw.index("| Command | Skill |")


def test_clarification_uses_dias_terminology():
    for term in ("leaf skill", "never auto-invoke", "recommended next action", "disable-model-invocation"):
        assert term in CLAUDE, term
    # the two phrases DIA's own guide uses
    assert "never auto-invoke" in GUIDE
    assert "recommended next action" in GUIDE


def test_slash_commands_appear_only_as_the_human_entered_example():
    found = re.findall(
        r"(?<![\w/`])`?/(?:feature-define|tech-spec|task-plan|implement|verify|release|feature-status)\b",
        CLAUDE,
    )
    assert len(found) == 1
    (sentence,) = [s for s in _sentences(CLAUDE) if "/feature-define" in s]
    assert "ask the human to invoke it" in sentence and "for example" in sentence
    assert "/feature-define <requirement>" in CLAUDE
    # AGENTS.md carries no slash command at all
    assert not re.search(
        r"(?<![\w/`])`?/(?:feature-define|tech-spec|task-plan|implement|verify|release|feature-status)\b", AGENTS
    )


def test_skill_md_is_mentioned_only_in_language_that_prohibits_bypass():
    for text in (AGENTS, CLAUDE):
        for sentence in _sentences(text):
            if re.search(r"skill\.md|skill file", sentence, re.I):
                assert "do not" in sentence.lower(), sentence


def test_no_instruction_to_read_a_skill_file_and_execute_it_as_a_workaround():
    action = re.compile(r"\b(read|open|load|execute|run|follow)\b", re.I)
    target = re.compile(r"skill\.md|skill file|`skills/[\w<>-]+", re.I)
    for text in (AGENTS, CLAUDE):
        for sentence in _sentences(text):
            if action.search(sentence) and target.search(sentence):
                assert "do not" in sentence.lower(), sentence
    # and nothing tells the assistant to run a skill after a refusal or on its own judgement
    for text in (AGENTS, CLAUDE):
        low = text.lower()
        for phrase in ("if the skill tool refuses", "run it directly", "run the workflow directly", "fall back"):
            assert phrase not in low, phrase


def test_recommendation_only_and_no_automatic_transition():
    for part in (
        "name the skill as the recommended next action and ask the human to invoke it",
        "Do not start the skill",
        "create no issue, branch, document or code first",
        "execute only the explicitly invoked stage",
        "recommend the next human-invoked command without executing it",
    ):
        assert part in CLAUDE, part
    for text in (AGENTS, CLAUDE):
        low = text.lower()
        for phrase in ("then run", "proceed to", "continue with", "next phase", "automatically proceed", "auto-run"):
            assert phrase not in low, phrase


def test_agents_quotes_dias_a6_k5_k6_and_release_authorization_verbatim():
    agents = _norm(AGENTS)
    for sentence in KERNEL_QUOTES:
        assert sentence in agents, sentence
        assert sentence in KERNEL, f"not in the kernel: {sentence}"
    for sentence in RELEASE_QUOTES:
        assert sentence in agents, sentence
        assert sentence in RELEASE, f"not in the release skill: {sentence}"


def _kernel_a6_paragraph() -> str:
    """The kernel's whole A6 paragraph (DIA's kernel carries it word for word)."""
    raw = (ROOT / "Docs/governance/dia-engineering-workflow-kernel.md").read_text(encoding="utf-8")
    (line,) = [ln for ln in raw.splitlines() if ln.startswith("**Product Owner–directed path.**")]
    return _norm(line.removeprefix("**Product Owner–directed path.**"))


# The Direct-execution safeguards of A6, named one by one so none can be dropped silently.
A6_SAFEGUARDS = [
    "The decision is recorded where it is stable and linkable (an issue or PR comment)",
    "the PR links it.",
    "K1–K6 always apply",
    "K2 a fresh agent reviews the diff against the decision;",
    "K4 the PR is made ready and the exact-head CI is green;",
    "K5 focused tests run, still-valid evidence is reused, and anything not run is stated as not run;",
    "K6 the Product Owner merges.",
    "If the work becomes materially different from what was approved, the coordinator stops and asks.",
    "a directed path does not invoke the skills for the omitted stages, and no omitted stage is "
    "reimposed through another gate.",
    "Direct execution uses the same primitives as the standard path: an isolated worktree, a "
    "fresh-context reviewer, `dia_gh.create_draft_pr` and `dia_gh.mark_pr_ready`, and the generic "
    "PR merge (as for Micro).",
]


def test_agents_quotes_the_complete_kernel_a6_paragraph_verbatim():
    paragraph = _kernel_a6_paragraph()
    assert paragraph.startswith("The workflow in this kernel is the default.")
    assert paragraph.endswith("the generic PR merge (as for Micro).")
    assert paragraph in _norm(AGENTS)


def test_agents_keeps_every_direct_execution_safeguard_of_a6():
    agents = _norm(AGENTS)
    for safeguard in A6_SAFEGUARDS:
        assert safeguard in KERNEL, f"not in the kernel: {safeguard}"
        assert safeguard in agents, safeguard


def test_agents_adds_no_policy_of_its_own():
    # only the quoted sentences and the pointer paragraph: no extra rule about which path a change takes
    body = [ln for ln in AGENTS.splitlines() if ln.strip() and not ln.startswith("<!--")]
    assert len(body) <= 6
    assert "PO which path" not in AGENTS and "Phases are started" not in AGENTS


def test_runtime_requirement_is_stated_and_the_command_is_a_placeholder():
    assert "Python 3.11" in CLAUDE and "2.48" in CLAUDE
    assert "Governance runtime command" in CLAUDE and "<fill in at adoption" in CLAUDE


def test_no_machine_specific_paths_or_pilot_names():
    for text in (AGENTS, CLAUDE):
        assert not re.search(r"\b[A-Za-z]:[\\/]", text), "a drive-letter path"
        assert not re.search(r"/(?:Users|home)/", text)
        for word in ("pilot", "_gov", "gov.sh", "workflow-pilot"):
            assert word not in text, word


def test_no_new_mechanism_or_script_is_introduced():
    for text in (AGENTS, CLAUDE):
        assert ".py" not in text.replace("scripts/governance/", "")
        assert "hook" not in text.lower()


def test_playbook_installs_the_entry_points_without_overwriting():
    assert "Docs/governance/entry-points/AGENTS.md" in PLAYBOOK
    assert BEGIN in PLAYBOOK and END in PLAYBOOK
    assert "Never overwrite a project's own instructions" in PLAYBOOK
    assert "append the block after the existing content" in PLAYBOOK
    assert "@AGENTS.md" in PLAYBOOK
    assert "Governance runtime command" in PLAYBOOK


def test_playbook_documents_the_runtime_requirements_without_hardcoding_a_command():
    assert "Python 3.11 or newer" in PLAYBOOK and "2.48" in PLAYBOOK
    assert "governance runtime command" in PLAYBOOK
    assert "do not install software without authorization" in PLAYBOOK
    assert not re.search(r"\b[A-Za-z]:[\\/]", PLAYBOOK)
