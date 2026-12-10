# Playbook: adopt the workflow in a project

**Purpose.** An assistant follows this to install the workflow in a GitHub repository. The only project-specific file it populates is `scripts/governance/dia-workflow-config.json`; every key has a `$note` that documents it. Besides the two entry-point files (step 2.4), nothing else is edited per project, and no skill, script or discovery engine is added.

**Started by** a human: "adopt the engineering workflow in this repository from <path or URL of the package>, version <tag>".

**Rule for every value.** Record only what is found in the repository, its documents or its CI. Write `?` for a value that cannot be discovered, and settle it with the Product Owner (PO). Never invent a command, a check name or a path.

## 1. Preconditions

Stop and report if any fails:

- the repository is on GitHub (`gh repo view`);
- `gh auth status` succeeds and the token has the `project` scope (needed to read and write the GitHub Project Status), and `gh --version` is 2.48 or newer (the engine uses `gh api --slurp`);
- the working tree is clean;
- Python 3.11 or newer and `gh` 2.48 or newer are available as a separate governance runtime (the engine is standard-library only; the project's own runtime is unaffected). Find the command that runs them in this project (for example `python3`, `py -3`, or a wrapper that starts a container with both) and record it as the **governance runtime command**; step 2.4 writes it into `CLAUDE.md`. If no available interpreter or `gh` meets the versions, report it to the PO and stop: do not install software without authorization;
- `git worktree` works (implementation lanes use isolated worktrees).

## 2. Branch and copy

1. `git switch -c adopt/engineering-workflow` from the default branch.
2. Copy the package files at identical paths: `skills/`, `scripts/governance/`, `.claude/`, `.cursor/` (only if wanted), `Docs/governance/`, `Docs/templates/`, `Docs/dia-lean-workflow-guide.md`, and the neutral documents `Docs/Architecture.summary.md`, `Docs/invariants.md`, `Docs/glossary.md`, `Docs/codebase-state.md`. Where `AGENTS.md` or `CLAUDE.md` already exists, append the workflow section rather than replacing the file.
3. Do not edit the kernel, the skills or the engine. Run the installer (`scripts/governance/install_skills.ps1` or `.sh`) only as the package documents.
4. **Entry points.** The templates are `Docs/governance/entry-points/AGENTS.md` and `CLAUDE.md`; each is one block between `<!-- engineering-workflow:begin -->` and `<!-- engineering-workflow:end -->`. Never overwrite a project's own instructions. If the root `AGENTS.md` or `CLAUDE.md` does not exist, create it from the template. If it exists, append the block after the existing content and leave everything else untouched (replace only a previous block between the markers on re-adoption). If a pre-existing `CLAUDE.md` does not import `AGENTS.md`, the appended block's `@AGENTS.md` line does. Replace the placeholder in the block's `Governance runtime command` line with the command found in section 1. Keep the files lightweight: do not copy playbook logic into them.

## 3. Discovery: populate the config

Each row names a top-level key of `dia-workflow-config.json` (or a nested key) and where to look. All reads are read-only.

| Config key | Where to look |
|---|---|
| `repository` | `gh repo view --json nameWithOwner` |
| `integration_branch`, `main_branch` | `gh repo view --json defaultBranchRef`; the base of recent merged PRs (`gh pr list --state merged --limit 20 --json baseRefName`). A single-branch project sets both to the same branch: the "never target main" guard then does not apply, and PRs must still target that branch |
| `merge_method` | `gh api repos/<owner>/<repo>` fields `allow_squash_merge`, `allow_merge_commit`, `allow_rebase_merge`; recent merged PRs |
| `human_owner_github_logins` | `CODEOWNERS`; branch protection (read-only, may need admin rights); who merges recent PRs |
| `github_project` (`title`, `number`, `node_id`) | `gh project list --owner <owner>`; `gh project view`; GraphQL `projectV2` for the node id |
| `statuses`, `status_colors` | The Project's Status field options (`gh project field-list`). The eight statuses (Backlog, Planning, Ready, In Progress, Review, Blocked, Ready to Merge, Done) must all exist. Report any that are missing; do **not** create or rename them |
| `ci_selection.components` | Top-level layout, build manifests, workspaces (`packages/`, `apps/`, `services/`, `composer.json`, `package.json` workspaces, `go.mod`, `pom.xml`). Existing test directories mapped to the component that owns them (the `tests` field) |
| `ci_selection.components[].commands` | **focused** (a command taking `{tests}`), **full**, and **integration** commands per component, from build manifest scripts, a `Makefile` or the CI configuration. Never invent one; use `?` |
| build / lint / typecheck commands | The same sources; record them in the component `commands` or the project's own documents, not as new config keys |
| `ci_selection.fan_out`, `fan_out_also`, `fan_out_files` | Shared code, schema, migration or build-configuration paths that every component depends on. `fan_out` also makes review staleness true; `fan_out_also` affects CI selection only |
| `ci_selection.integration` | How integration tests are marked: a path glob and a text pattern (for example a `@group integration` annotation, `describe.integration`, `//go:build integration`). Empty pattern means no marker detection |
| `ci_selection.micro` | Stylesheets, static assets and documentation folders only; never code or configuration |
| `ci_selection.quarantine_file` | Keep the shipped `scripts/governance/ci-quarantine.json` (`[]`) |
| `required_ci.workflows` | Required checks: branch protection's required status checks, else the check names on recent PRs (`gh pr checks <pr>`). For each required workflow record `name`, `path` and the required job names (`.github/workflows/*.yml`); mark long-running jobs in `heavy_jobs` |
| `required_ci.push_run` | Only if a push-triggered run exists and Micro should require it; otherwise leave `null` |
| `required_ci.no_ci` | Only when the project has no CI; see section 5 |
| `high_risk_paths` | The governance folder `scripts/governance/` plus authentication, permissions, migrations, schemas, public API definitions and infrastructure folders |
| `docs_config_paths` | Keep the neutral default unless the project documents its policy otherwise |
| `canonical_documents.paths`, `invariants_path` | The project's own architecture summary, invariants, glossary and current-state documents if they exist; else the neutral templates copied in step 2 |
| `release_authority` | Leave the placeholders and empty `namespaces` unless the project uses Release-derived mode; the mode then refuses with `unknown-implements-namespace` |
| `feature_docs_dir` | Where Feature specifications and records live (default `Docs/features`) |

## 4. CI trigger compatibility check

The engine needs a `pull_request` run at the PR head. Verify marks the PR ready as its last step, so the required run must also start on that event.

For each required workflow, read its `on:` block:

- no `pull_request` trigger: report it as an incompatibility; the engine cannot read a run at the PR head;
- `pull_request.types` is explicit and lacks `ready_for_review`: report it as an incompatibility with the options: the project adds the type itself, or accepts that marking the PR ready will not start CI (the run must then be started another way before release);
- `types` absent (default `opened`, `synchronize`, `reopened`): report that marking the PR ready starts no run; the same two options apply.

Do **not** edit the workflow and do **not** impose `ready_for_review` on every project. Report the finding and the options to the PO.

## 5. No CI at all

If the project has no CI, leave `required_ci.workflows` empty and propose `required_ci.no_ci` as a PO decision: `checks` is the list of named checks run at the exact head, taken from the project's own documented commands (test, build, lint). The PO attests, in one `dia-no-ci` comment, that the verification was performed independently of the implementation, and the comment names the actual verifier (a person, or a fresh-context agent or session); account membership does not by itself prove independence (a login can be shared), so without genuine independent verification the release is blocked. Set `enabled` to true only after the PO confirms, with `approved` pointing at that decision or the adoption PR. This is verification evidence, never labelled as CI. An empty workflow list without this path blocks release.

## 6. Inherited failures

If the required checks fail on the target branch today, list the failing tests and recommend a quarantine baseline. Do not create it: `ci-quarantine.json` ships `[]` and an entry needs a human author.

## 7. Confirm with the PO

1. Show the drafted config and the list of unresolved (`?`) values, **one at a time**, each with a recommended answer.
2. The PO confirms every unresolved value (and the CI incompatibilities and any `no_ci` proposal) **before the config is committed**.
3. Run `py -3 scripts/governance/validate_workflow.py --adopter` and fix the config until it passes. Check 15 rejects any remaining placeholder.
4. **Labels.** The skills apply `governance` and `enhancement` to Feature issues and `implementation-task` to task issues. Check that each exists (`gh label list`). A missing label makes the issue-creation call fail (`could not add label`). Report every missing label to the PO and create it only with the PO's explicit authorization; do not create labels on your own.

## 8. Commit and merge

After the PO approves, make one adoption commit and open one PR:

```bash
git add skills scripts/governance .claude Docs AGENTS.md CLAUDE.md
git commit -m "Adopt the engineering workflow <tag>"
git push -u origin adopt/engineering-workflow
gh pr create --title "Adopt the engineering workflow <tag>" --body "<what was added; each resolved value and its answer>"
```

The human merges the adoption PR. The workflow governs changes from the next one onward.

## Known limitation: a plain-text request

The seven skills never auto-invoke. DIA enforces this only through the human typing the trigger and the instruction text in `AGENTS.md` and `CLAUDE.md`; no hook or guard in DIA tells a human invocation from a model action, and this package adds none. In live tests a plain-text feature request with no typed trigger was sometimes acted on (the assistant explored the code and proposed an edit) although the instruction was loaded, while explicitly typed triggers behaved as designed. This is an instruction-compliance limitation shared with DIA. The control is the human typing the trigger and declining unrequested edits.

## Do not

- Create or modify GitHub resources: the Project, its status options, labels, branch protection, workflows or repository settings, without explicit authorization from the PO. Report what is missing instead.
- Create or change tests, test frameworks or CI.
- Edit the kernel, the skills or the engine. Only `scripts/governance/dia-workflow-config.json` and the entry-point blocks are project-specific.
- Add a quarantine entry without a human author.
- Invent a command, check name or path that was not found.
