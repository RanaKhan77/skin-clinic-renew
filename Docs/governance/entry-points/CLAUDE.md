<!-- engineering-workflow:begin -->
@AGENTS.md

## Engineering workflow: trigger phrases

Seven lean skills cover the full lifecycle: each is a leaf skill invoked directly by its trigger command, not routed through an orchestrator. All seven skills carry `disable-model-invocation: true`: they run only when a human types the exact trigger phrase, never by model inference. No procedure model-invokes a disabled skill, and no workflow skill automatically invokes another workflow stage.

These skills never auto-invoke. When the human gives a request that belongs to one of these phases without invoking it, name the skill as the recommended next action and ask the human to invoke it with their requirement (for example `/feature-define <requirement>`). Do not start the skill, do not read its `SKILL.md` to run it, and create no issue, branch, document or code first. After the human invokes a skill, execute only the explicitly invoked stage. On completion, report the result and, where appropriate, recommend the next human-invoked command without executing it.

| Command | Skill |
|---|---|
| `Define feature` / `Define feature --fast` / `Define feature --release-derived` | `feature-define` |
| `Convert feature #N to release-derived` | `feature-define` |
| `Write tech spec for #N` | `tech-spec` |
| `Plan tasks for #N` | `task-plan` |
| `Implement Feature #N` | `implement` |
| `Verify Feature #N` | `verify` |
| `Release Feature #N` | `release` |
| `Status of #N` | `feature-status` |

## Governance runtime

The skills run the governance engine in `scripts/governance/` and the `gh` CLI. They need Python 3.11 or newer (standard library only) and `gh` 2.48 or newer, as a runtime separate from this project's own. Governance runtime command (how to run Python and `gh` in this project): `<fill in at adoption, for example python3, py -3, or a project-specific wrapper>`. Run every engine and `gh` step through it.
<!-- engineering-workflow:end -->
