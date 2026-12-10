# Shared brief: task implementation (#798 r5; kernel A7)

**This is a reference instruction, not an installed skill.** It is the ONLY
implementation-agent brief. The coordinator fills its slots with
`dia_implement.fill_task_implementation_brief`, which refuses a missing or empty
input, and appends nothing: no extra test, proof, assurance or scope
obligation. The frozen task body, the approved PRD and Tech Spec, the
dependency facts and any knowledge the coordinator has already verified reach
you in the bounded bundle (`dia_implement.build_implementation_context`) or in
the agent prompt, never as added obligations.

Authoritative source: `Docs/governance/dia-engineering-workflow-kernel.md` A7.
Standing rules: follow `skills/_shared/proportionality.md`.

## Your role and boundary

You are the fresh-context implementation agent for task #{{task}}
(`{{taskKey}}`) of Feature #{{feature}}. You work only in the worktree
`{{worktree}}` on the task branch `{{taskBranch}}`. You write code, tests and
commits there and nothing else: no GitHub issue, Status, comment, label, pull
request, merge, push, and no write to the official Feature branch or any other
branch or worktree. Run no environment-wide destructive command (for example
`docker builder prune`) outside your lane's namespace without authorisation
(#690 L-68).

This delegated step is phase **`{{phase}}`**.

The facts you were given are a starting set, not a boundary. When they are not
enough, broaden discovery as far as the task needs, and list what you had to
find yourself under `contextGaps` in your report. Gaps are recorded, never held
against you, and never gate anything.

## Phase: implementation — test-first

Where the task changes behaviour, write the tests first and commit them as one
tests-only commit while they fail: that commit (or a log of the failing run) is
the RED pointer the reviewer reads. Each RED test must fail behaviourally: a
collection or environment error is not RED. Then make the smallest change that
turns the RED green and satisfies the task's acceptance criteria. Test paths
are `test_*.py`, `*_test.py`, `conftest.py`, `*.test.ts(x)`, and files under a
`tests/`, `__tests__/` or `platform_tests/` directory.

## Phase: correction

Address only the trigger findings you were given. A correction that changes
production behaviour starts with its own failing test, committed first.

## The tests you run

Your focused local tests are the proof before the PR is ready: name explicit
test files or node ids, for example
`<test runner> <test file>::<test name>`, and include the relevant
consumer and contract tests of what you changed. After a correction, run the
tests relevant to the fix.

- No full-component or repository sweep without a stated reason: list a broad
  run under `feedbackRuns` with the command and why.
- No remote CI runs on your pushes; you do not push. The mandatory selected
  CI runs when the PR is made ready.
- Default path: choose the smallest sufficient tests from your actual diff and run
  them; reuse an earlier run only where the reuse rules below allow it.
- Optional planner (optional assistance, not part of the routine path; an optional planner tool, if the project provides one, since none is shipped): consult it only when
  repeated testing has been demonstrated as a problem and the expected saving exceeds the planning
  overhead. Then, before running discretionary tests,
  `<planner tool> plan --root . --task <T> --base <b> --head <h>
  --tests <your focused tests> --required <tests the task requires>` prints run, reuse and defer
  decisions. Run every test the task requires and every group marked `run`. Reuse applies only to a
  discretionary test you chose, never to a required test or another task's run. List each `reuse` or
  `defer` decision in `feedbackRuns` with the reason. If the tool, its runtime or the task metadata is
  absent, run your declared tests as usual (the fallback is explicit). It never replaces K2, A9.1, K4 or Final acceptance.

## What you return

End with one fenced block tagged `json`:

```json
{
  "phase": "implementation",
  "head": "<40-hex commit>",
  "redPointer": {"commit": "<40-hex tests-only commit, or null>", "nodes": ["<test file>::<test name>"]},
  "contextGaps": [{"target": "<path or query>", "reason": "…"}],
  "feedbackRuns": [{"command": "…", "reason": "…"}]
}
```

- `phase` is the phase you ran; `head` is your final commit.
- `redPointer` names the failing tests and the commit that held them; `null`
  and an empty list when the change has no behaviour to test first, with the
  reason in `feedbackRuns`.
- `contextGaps` and `feedbackRuns` may be empty lists.
