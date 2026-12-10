"""#710 T3 / absorbed T11 (A11, A12, A13, B11; AR7, AQ3, AQ4; DD13-DD15) — the CI
workflows, verified statically.

Every file in `.github/workflows/` is parsed. For every event a file declares
(and every CI mode `dia_ci_mode.decide` can return for it), the jobs that event
can start are enumerated by evaluating each job's `if:` and `needs:` with a
small evaluator of the GitHub expression subset these files use. It asserts:

- Y-AR7 / Y8: exactly one job in exactly one file (`ci-cd.yml` `coverage`)
  runs the `pyproject.toml` corpus, on a heavy event, and none on an economy or
  noop event; no other job invokes pytest; `deploy` needs it; nothing passes
  `--cov-fail-under` or `--override-ini` (inv#34); `lint.yml` has no pytest
  job.
- Y9: a `compat` job can start only on an integration push or a dispatch.
- Y10: PR runs share one group per PR and cancel; a noise label has its own
  group; push runs never share a group and are never cancelled; heavy jobs
  `needs: ci-mode` with the mode `if`.
- The `CI mode` job, its three marker steps, 3.11, the pip cache, the
  `htmlcov/` upload, the lighter setup, and unchanged check names.

Static only: no Actions run is triggered here. Real-Actions qualification is
QA Q1-Q12 (T7).
"""

from __future__ import annotations

import itertools
import re
import sys
from pathlib import Path

import pytest
import yaml

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
CI_ROOT = Path(__file__).resolve().parent / "fixtures" / "ci"  # the reference CI workflows (DIA's, copied)
if str(GOV_DIR) not in sys.path:
    sys.path.insert(0, str(GOV_DIR))

import dia_ci_mode  # noqa: E402

WORKFLOWS = CI_ROOT / ".github" / "workflows"
INTEGRATION = "develop"
DEFAULT_PR_TYPES = ("opened", "synchronize", "reopened")


# ---------------------------------------------------------------------------
# A small evaluator for the GitHub expression subset the workflows use:
# literals, context references, ==, !=, !, &&, ||, parentheses, format() and
# contains() (#798 T2: the draft condition reads the PR's label names).
# Anything else raises, so a workflow cannot quietly outgrow the analysis.
# ---------------------------------------------------------------------------

_TOKEN = re.compile(
    r"\s*(?:(?P<str>'(?:[^']|'')*')|(?P<num>\d+)|(?P<op>==|!=|&&|\|\||[!(),])"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_.\-*]*))"
)


def _tokens(text):
    pos, out = 0, []
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise ValueError(f"unsupported expression syntax at {text[pos:]!r}")
        pos = m.end()
        kind = m.lastgroup
        value = m.group(kind)
        if kind == "str":
            value = value[1:-1].replace("''", "'")
        out.append((kind, value))
    return out


def _truthy(v):
    return v not in (None, False, "", 0)


def _eq(a, b):
    if isinstance(a, str) and isinstance(b, str):
        return a.lower() == b.lower()
    return a == b


class _Parser:
    def __init__(self, text, ctx):
        self.toks = _tokens(text)
        self.i = 0
        self.ctx = ctx

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def take(self, value=None):
        tok = self.peek()
        if value is not None and tok[1] != value:
            raise ValueError(f"expected {value!r}, got {tok!r}")
        self.i += 1
        return tok

    def parse(self):
        v = self.or_()
        if self.i != len(self.toks):
            raise ValueError(f"trailing tokens {self.toks[self.i:]}")
        return v

    def or_(self):
        v = self.and_()
        while self.peek()[1] == "||":
            self.take()
            rhs = self.and_()
            v = v if _truthy(v) else rhs
        return v

    def and_(self):
        v = self.cmp()
        while self.peek()[1] == "&&":
            self.take()
            rhs = self.cmp()
            v = rhs if _truthy(v) else v
        return v

    def cmp(self):
        v = self.unary()
        while self.peek()[1] in ("==", "!="):
            op = self.take()[1]
            rhs = self.unary()
            v = _eq(v, rhs) if op == "==" else not _eq(v, rhs)
        return v

    def unary(self):
        if self.peek()[1] == "!":
            self.take()
            return not _truthy(self.unary())
        return self.atom()

    def atom(self):
        kind, value = self.take()
        if kind == "str":
            return value
        if kind == "num":
            return int(value)
        if value == "(":
            v = self.or_()
            self.take(")")
            return v
        if kind == "name":
            if self.peek()[1] == "(":
                self.take("(")
                args = []
                if self.peek()[1] != ")":
                    args.append(self.or_())
                    while self.peek()[1] == ",":
                        self.take()
                        args.append(self.or_())
                self.take(")")
                return self.call(value, args)
            if value in ("true", "false"):
                return value == "true"
            if value not in self.ctx:
                raise KeyError(f"context {value!r} is not modelled")
            return self.ctx[value]
        raise ValueError(f"unexpected token {value!r}")

    def call(self, name, args):
        if name == "format":
            return re.sub(r"\{(\d+)\}", lambda m: str(args[1 + int(m.group(1))]), args[0])
        if name in ("success", "always"):
            return True
        if name == "contains":
            haystack, needle = args
            if isinstance(haystack, (list, tuple)):
                return any(_eq(item, needle) for item in haystack)
            return str(needle).lower() in str(haystack).lower()
        raise ValueError(f"function {name}() is not modelled")


def evaluate(expr, ctx):
    """Evaluate a job `if:` (bare or `${{ }}`) or a string that may embed
    `${{ }}` segments, the way GitHub Actions does for these files."""
    if isinstance(expr, bool):
        return expr
    text = str(expr).strip()
    if "${{" not in text:
        return _Parser(text, ctx).parse()
    parts = re.split(r"\$\{\{(.*?)\}\}", text, flags=re.S)
    if len(parts) == 3 and parts[0] == "" and parts[2] == "":
        return _Parser(parts[1], ctx).parse()
    out = []
    for index, part in enumerate(parts):
        out.append(str(_Parser(part, ctx).parse()) if index % 2 else part)
    return "".join(out)


# ---------------------------------------------------------------------------
# Workflow model
# ---------------------------------------------------------------------------


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _on(doc) -> dict:
    trigger = doc.get("on", doc.get(True))
    if isinstance(trigger, str):
        return {trigger: None}
    if isinstance(trigger, list):
        return dict.fromkeys(trigger)
    return dict(trigger or {})


def _files():
    return sorted(WORKFLOWS.glob("*.yml")) + sorted(WORKFLOWS.glob("*.yaml"))


def _events(doc):
    """Every (event, ctx) the file's `on:` can deliver."""
    on = _on(doc)
    out = []
    push = on.get("push", False)
    if "push" in on:
        branches = (push or {}).get("branches") or ["main", INTEGRATION, "feature/x"]
        for branch in branches:
            out.append(("push", None, f"refs/heads/{branch}"))
    if "pull_request" in on:
        types = tuple(((on["pull_request"] or {}).get("types")) or DEFAULT_PR_TYPES)
        for action in types:
            out.append(("pull_request", action, "refs/pull/7/merge"))
    if "workflow_dispatch" in on:
        out.append(("workflow_dispatch", None, "refs/heads/main"))
    return out


def _ctx(
    event, action, ref, mode, *, label="ci-full", run_id=1001, number=7, draft=False, labels=()
):
    """A non-draft PR by default (#798 T2): a draft PR without `ci-full` starts no
    CI/CD or Lint job, which `test_f798_trigger_policy.py` proves."""
    pr = event == "pull_request"
    return {
        "github.event_name": event,
        "github.ref": ref,
        "github.run_id": run_id,
        "github.event.action": action or "",
        "github.event.label.name": label if action == "labeled" else "",
        "github.event.pull_request.number": number if pr else "",
        "github.event.pull_request.draft": draft if pr else None,
        "github.event.pull_request.labels.*.name": list(labels) if pr else [],
        "github.base_ref": INTEGRATION if event == "pull_request" else "",
        "needs.ci-mode.outputs.mode": mode,
    }


def _modes(event, action):
    """Every mode `dia_ci_mode.decide` can return for this event and action."""
    return {
        dia_ci_mode.decide(event, action, draft, labels, added, delta, prior)
        for draft, labels, added, delta, prior in itertools.product(
            (True, False),
            ([], ["ci-full"]),
            (None, "ci-full", "noise"),
            (None, ["Docs/a.md"], [".github/workflows/ci-cd.yml"]),
            (True, False),
        )
    }


def _needs(job) -> list[str]:
    needs = job.get("needs") or []
    return [needs] if isinstance(needs, str) else list(needs)


def _startable(doc, ctx) -> list[str]:
    jobs = doc.get("jobs") or {}
    started: dict[str, bool] = {}

    def starts(key):
        if key not in started:
            job = jobs[key]
            ok = all(starts(n) for n in _needs(job))
            if ok and "if" in job:
                ok = _truthy(evaluate(job["if"], ctx))
            started[key] = ok
        return started[key]

    return [key for key in jobs if starts(key)]


_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _pytest_args(line):
    """The arguments of a pytest invocation on this shell line, or None. A
    command is pytest when it starts with `pytest`/`py.test` (after any
    `VAR=value` prefixes) or carries `-m pytest` (`python -m pytest`,
    `coverage run -m pytest`, ...). `pip install pytest` is not an invocation."""
    for command in re.split(r"&&|\|\||[;|]", line):
        tokens = command.split()
        while tokens and _ASSIGNMENT.match(tokens[0]):
            tokens.pop(0)
        if not tokens:
            continue
        if tokens[0] in ("pytest", "py.test"):
            return tokens[1:]
        for index in range(len(tokens) - 1):
            if tokens[index] == "-m" and tokens[index + 1] in ("pytest", "py.test"):
                return tokens[index + 2 :]
    return None


def _run_lines(job):
    for step in job.get("steps") or []:
        yield from str(step.get("run") or "").splitlines()


def _invokes_pytest(job) -> bool:
    return any(_pytest_args(line) is not None for line in _run_lines(job))


def _is_corpus(job) -> bool:
    """A pytest invocation with no explicit test path runs the whole corpus."""
    for line in _run_lines(job):
        args = _pytest_args(line)
        if args is not None and all(a.startswith("-") for a in args):
            return True
    return False


def _all_jobs():
    for path in _files():
        doc = _load(path)
        for key, job in (doc.get("jobs") or {}).items():
            yield path.name, key, job


def _ci():
    return _load(WORKFLOWS / "ci-cd.yml")


def _lint():
    return _load(WORKFLOWS / "lint.yml")


# ---------------------------------------------------------------------------
# AC5 — Y-AR7 / Y8: one authoritative corpus job for every event (inv#34)
# ---------------------------------------------------------------------------


def test_y_ar7_exactly_one_job_anywhere_invokes_pytest_and_it_is_ci_cd_coverage():
    invokers = [(f, k) for f, k, job in _all_jobs() if _invokes_pytest(job)]
    assert invokers == [("ci-cd.yml", "coverage")], invokers
    job = _ci()["jobs"]["coverage"]
    assert _is_corpus(job), "the one pytest job must run the pyproject corpus, no explicit path"


def test_y_ar7_every_event_starts_the_corpus_once_when_heavy_and_never_otherwise():
    # The mode belongs to the CI/CD run the event starts; an event CI/CD does
    # not subscribe to (a dispatch of another workflow) starts no corpus at all.
    ci_events = {(e, a, r) for e, a, r in _events(_ci())}
    by_event: dict[tuple, dict[str, int]] = {}
    all_events = {(e, a, r) for path in _files() for e, a, r in _events(_load(path))}
    for event, action, ref in sorted(all_events, key=str):
        for mode in _modes(event, action):
            ctx = _ctx(event, action, ref, mode)
            count = 0
            for path in _files():
                doc = _load(path)
                if (event, action, ref) not in set(_events(doc)):
                    continue
                count += sum(1 for key in _startable(doc, ctx) if _is_corpus(doc["jobs"][key]))
            by_event.setdefault((event, action, ref), {})[mode] = count
    assert len(by_event) > 5
    for key, modes in by_event.items():
        for mode, count in modes.items():
            want = 1 if (mode == "heavy" and key in ci_events) else 0
            assert count == want, (key, mode, count)
    # Every push (main and the integration sentinel) is heavy: the corpus runs.
    assert by_event[("push", None, "refs/heads/main")] == {"heavy": 1}
    assert by_event[("push", None, f"refs/heads/{INTEGRATION}")] == {"heavy": 1}
    synchronize = by_event[("pull_request", "synchronize", "refs/pull/7/merge")]
    assert synchronize == {"heavy": 1, "economy": 0, "noop": 0}


def test_y_ar7_deploy_needs_the_corpus_job_and_ci_gate():
    deploy = _ci()["jobs"]["deploy"]
    assert set(_needs(deploy)) == {"ci", "coverage"}


def test_y_ar7_deploy_never_starts_on_a_pull_request_or_integration_push():
    doc = _ci()
    for event, action, ref in _events(doc) + [("workflow_dispatch", None, "refs/heads/main")]:
        for mode in ("heavy", "economy", "noop"):
            started = "deploy" in _startable(doc, _ctx(event, action, ref, mode))
            want = event == "push" and ref == "refs/heads/main" and mode == "heavy"
            assert started is want, (event, action, ref, mode)


def test_y_ar7_nothing_passes_cov_fail_under_or_override_ini():
    for path in _files():
        doc = _load(path)
        envs = [doc.get("env") or {}]
        for _key, job in (doc.get("jobs") or {}).items():
            envs.append(job.get("env") or {})
            for step in job.get("steps") or []:
                envs.append(step.get("env") or {})
                run = str(step.get("run") or "")
                assert "--cov-fail-under" not in run, (path.name, run)
                assert "--override-ini" not in run, (path.name, run)
                assert "testpaths" not in run, (path.name, run)
        for env in envs:
            assert "PYTEST_ADDOPTS" not in env, path.name


def test_y_ar7_dia_lint_declares_no_pytest_job():
    for key, job in _lint()["jobs"].items():
        assert not _invokes_pytest(job), key
    assert "coverage" not in _lint()["jobs"]


def test_y_ar7_the_analysis_is_not_vacuous():
    # A second corpus job on the same event must be counted.
    doc = _ci()
    doc["jobs"]["dup"] = {"runs-on": "x", "steps": [{"run": "pytest -q"}]}
    ctx = _ctx("push", None, "refs/heads/main", "heavy")
    assert sum(1 for k in _startable(doc, ctx) if _is_corpus(doc["jobs"][k])) == 2
    assert _is_corpus({"steps": [{"run": "python -m pytest -v"}]})
    assert not _is_corpus({"steps": [{"run": "python -m pytest scripts/governance/tests -q"}]})
    assert _invokes_pytest({"steps": [{"run": "python -m pytest scripts/governance/tests -q"}]})
    assert _is_corpus({"steps": [{"run": "cd x && CI=1 coverage run -m pytest"}]})
    assert not _invokes_pytest({"steps": [{"run": "pip install pytest pytest-cov"}]})
    with pytest.raises(ValueError):
        evaluate("fromJSON('x')", {})


# ---------------------------------------------------------------------------
# AC6 — Y9: compatibility jobs only on integration push or dispatch (AQ3)
# ---------------------------------------------------------------------------

ALL_EVENTS = [
    ("push", None, "refs/heads/main"),
    ("push", None, f"refs/heads/{INTEGRATION}"),
    ("workflow_dispatch", None, "refs/heads/main"),
] + [("pull_request", a, "refs/pull/7/merge") for a in dia_ci_mode.PR_ACTIONS]


def _compat_violations(doc):
    bad = []
    for key in doc.get("jobs") or {}:
        if not key.startswith("compat"):
            continue
        for event, action, ref in ALL_EVENTS:
            for mode in ("heavy", "economy", "noop"):
                if key in _startable(doc, _ctx(event, action, ref, mode)):
                    allowed = event == "workflow_dispatch" or (
                        event == "push" and ref == f"refs/heads/{INTEGRATION}"
                    )
                    if not allowed:
                        bad.append((key, event, action, ref, mode))
    return bad


def test_y9_compat_jobs_start_only_on_integration_push_or_dispatch():
    for path in _files():
        assert _compat_violations(_load(path)) == [], path.name


def test_y9_compat_versions_stay_empty_by_default_so_no_compat_job_exists():
    compat = [(f, k) for f, k, _job in _all_jobs() if k.startswith("compat")]
    assert compat == []
    text = (WORKFLOWS / "ci-cd.yml").read_text(encoding="utf-8")
    assert "3.12" not in text
    assert "3.12" not in (WORKFLOWS / "lint.yml").read_text(encoding="utf-8")


def test_y9_the_compat_check_is_not_vacuous():
    per_pr = {"jobs": {"compat": {"runs-on": "x"}}}
    assert _compat_violations(per_pr)
    gated = {
        "jobs": {
            "compat": {
                "runs-on": "x",
                "if": (
                    "github.event_name == 'workflow_dispatch' || (github.event_name == 'push'"
                    f" && github.ref == 'refs/heads/{INTEGRATION}')"
                ),
            }
        }
    }
    assert _compat_violations(gated) == []


# ---------------------------------------------------------------------------
# AC7 — Y10: concurrency, cancellation scope, heavy needs/if
# ---------------------------------------------------------------------------


def _group(doc, event, action, *, label="ci-full", run_id=1001, number=7, ref=None):
    ref = ref or ("refs/pull/7/merge" if event == "pull_request" else "refs/heads/main")
    ctx = _ctx(event, action, ref, "heavy", label=label, run_id=run_id, number=number)
    conc = doc["concurrency"]
    return evaluate(conc["group"], ctx), _truthy(evaluate(conc["cancel-in-progress"], ctx))


@pytest.mark.parametrize("name,prefix", [("ci-cd.yml", "ci-cd"), ("lint.yml", "lint")])
def test_y10_pr_runs_share_one_group_per_pr_and_cancel(name, prefix):
    doc = _load(WORKFLOWS / name)
    a = _group(doc, "pull_request", "synchronize", run_id=1)
    b = _group(doc, "pull_request", "opened", run_id=2)
    assert a == b == (f"{prefix}-pr-7", True)
    other = _group(doc, "pull_request", "synchronize", number=8)
    assert other[0] != a[0]


@pytest.mark.parametrize("name", ["ci-cd.yml", "lint.yml"])
@pytest.mark.parametrize("branch", ["main", INTEGRATION])
def test_y10_push_runs_are_never_cancelled_or_replaced(name, branch):
    doc = _load(WORKFLOWS / name)
    ref = f"refs/heads/{branch}"
    first = _group(doc, "push", None, run_id=1, ref=ref)
    second = _group(doc, "push", None, run_id=2, ref=ref)
    assert first[1] is False and second[1] is False
    # No two push runs share a group, so GitHub never replaces a pending one.
    assert first[0] != second[0]
    assert ref in first[0]
    assert first[0] != _group(doc, "pull_request", "synchronize")[0]


def test_y10_a_noise_label_cannot_cancel_a_heavy_run():
    doc = _ci()
    heavy = _group(doc, "pull_request", "synchronize")
    full = _group(doc, "pull_request", "labeled", label="ci-full")
    noise = _group(doc, "pull_request", "labeled", label="qualification-noise")
    assert full[0] == heavy[0] == "ci-cd-pr-7"
    assert noise[0].startswith("ci-cd-pr-7-label-noise")
    assert noise[0] != heavy[0]


def test_y10_a_noise_run_can_never_be_cancelled():
    # A cancelled noise run has no CI mode marker, so A11a would read it as
    # proof-bearing and failed, superseding a heavy success. No later event of
    # any kind may therefore share a cancelling group with a noise run.
    doc = _ci()
    first = _group(doc, "pull_request", "labeled", label="noise-a", run_id=1)
    later = [
        _group(doc, "pull_request", "labeled", label="noise-b", run_id=2),
        _group(doc, "pull_request", "labeled", label="ci-full", run_id=3),
        _group(doc, "pull_request", "synchronize", run_id=4),
        _group(doc, "pull_request", "opened", run_id=5),
    ]
    for group, cancel in later:
        assert not (cancel and group == first[0]), (first, group)


def test_y10_dia_lint_subscribes_to_the_ci_cd_pr_types():
    """#798 T2 (tech spec §2): `ready_for_review` and `labeled` re-run Lint."""
    pr = _on(_lint())["pull_request"] or {}
    assert tuple(pr["types"]) == dia_ci_mode.PR_ACTIONS


def test_y10_ci_cd_pr_types_are_exactly_the_decided_actions():
    pr = _on(_ci())["pull_request"]
    assert tuple(pr["types"]) == dia_ci_mode.PR_ACTIONS
    assert tuple(pr["types"]) == (
        "opened",
        "synchronize",
        "reopened",
        "ready_for_review",
        "labeled",
    )


@pytest.mark.parametrize("key", ["ci", "coverage"])
def test_y10_heavy_jobs_need_ci_mode_and_run_only_when_heavy(key):
    doc = _ci()
    job = doc["jobs"][key]
    assert _needs(job) == ["ci-mode"]
    assert str(job["if"]).strip() == "needs.ci-mode.outputs.mode == 'heavy'"
    for mode in ("heavy", "economy", "noop"):
        ctx = _ctx("pull_request", "synchronize", "refs/pull/7/merge", mode)
        assert (key in _startable(doc, ctx)) is (mode == "heavy")


def _starts_when(job, event, draft, labels):
    ref = "refs/pull/7/merge" if event == "pull_request" else "refs/heads/main"
    ctx = _ctx(event, None, ref, "heavy", draft=draft, labels=labels)
    return _truthy(evaluate(job.get("if", True), ctx))


def _draft_gated(job, *, pull_request_only=False):
    """#798 T2 (tech spec §2): the job runs on push (unless PR-only), and on a PR only
    when it is non-draft or carries `ci-full`."""
    for draft, labels in itertools.product((True, False), ([], ["x"], ["ci-full", "x"])):
        want = draft is False or "ci-full" in labels
        if _starts_when(job, "pull_request", draft, labels) is not want:
            return False
    return _starts_when(job, "push", None, []) is (not pull_request_only)


def test_y10_the_codebase_state_gate_is_unconditional_on_the_mode():
    job = _ci()["jobs"]["check-docs"]
    assert _needs(job) == []
    assert "needs.ci-mode" not in str(job["if"])
    assert _draft_gated(job, pull_request_only=True)


def test_y10_dia_lint_jobs_run_on_every_event_without_a_mode_job():
    doc = _lint()
    assert "ci-mode" not in doc["jobs"]
    for key, job in doc["jobs"].items():
        assert _needs(job) == [], key
        assert _draft_gated(job, pull_request_only=key == "check-docs"), key


def test_y10_push_triggers_are_main_plus_the_aq4_integration_sentinel():
    for doc in (_ci(), _lint()):
        assert _on(doc)["push"]["branches"] == ["main", INTEGRATION]
        assert "pull_request_target" not in _on(doc)
        assert "workflow_run" not in _on(doc)


# ---------------------------------------------------------------------------
# The CI mode job and its marker steps (A11, DD15)
# ---------------------------------------------------------------------------


def test_ci_mode_job_runs_the_decision_and_exposes_exactly_one_marker():
    job = _ci()["jobs"]["ci-mode"]
    assert job["name"] == dia_ci_mode.CI_MODE_JOB
    assert _needs(job) == [] and _draft_gated(job)
    assert job["outputs"]["mode"] == "${{ steps.decide.outputs.mode }}"
    steps = job["steps"]
    decide = [s for s in steps if s.get("id") == "decide"]
    assert len(decide) == 1
    assert decide[0]["run"].strip() == "python scripts/governance/dia_ci_mode.py"
    assert decide[0]["env"]["GH_TOKEN"] == "${{ github.token }}"
    markers = [s for s in steps if str(s.get("name", "")).startswith("CI mode:")]
    assert tuple(s["name"] for s in markers) == dia_ci_mode.MARKER_STEPS
    for step, mode in zip(markers, dia_ci_mode.MODES, strict=True):
        assert str(step["if"]).strip() == f"steps.decide.outputs.mode == '{mode}'"
        for other in dia_ci_mode.MODES:
            ctx = {"steps.decide.outputs.mode": other}
            assert _truthy(evaluate(step["if"], ctx)) is (other == mode)


def test_ci_mode_job_has_full_history_and_read_only_actions_access():
    job = _ci()["jobs"]["ci-mode"]
    checkout = [s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/checkout")]
    assert checkout and checkout[0]["with"]["fetch-depth"] == 0
    assert job["permissions"] == {"contents": "read", "actions": "read"}


# ---------------------------------------------------------------------------
# A12 / A13 / AQ3 — the authoritative job, the lighter CI Gate, cheap dia-lint
# ---------------------------------------------------------------------------


def _step(job, predicate):
    found = [s for s in job.get("steps") or [] if predicate(s)]
    assert len(found) == 1, found
    return found[0]


def test_a12_the_authoritative_job_sets_python_from_the_one_workflow_env():
    doc = _ci()
    assert doc["env"]["PYTHON_VERSION"] == "3.11"
    job = doc["jobs"]["coverage"]
    assert job["name"] == "Coverage ratchet"
    setup = _step(job, lambda s: str(s.get("uses", "")).startswith("actions/setup-python"))
    assert setup["with"]["python-version"] == "${{ env.PYTHON_VERSION }}"


def test_a13_ci_gate_runs_no_pytest_and_no_postgres():
    job = _ci()["jobs"]["ci"]
    assert job["name"] == "CI Gate"
    assert not _invokes_pytest(job)
    assert "services" not in job


def test_a13_history_dependent_jobs_keep_full_depth():
    for doc, key in ((_ci(), "check-docs"), (_lint(), "check-docs")):
        job = doc["jobs"][key]
        checkout = _step(job, lambda s: str(s.get("uses", "")).startswith("actions/checkout"))
        assert checkout["with"]["fetch-depth"] == 0, key


# ---------------------------------------------------------------------------
# No check name changes
# ---------------------------------------------------------------------------


def test_check_names_are_unchanged_plus_the_ci_mode_job():
    ci = {key: job["name"] for key, job in _ci()["jobs"].items()}
    assert ci == {
        "ci-mode": "CI mode",
        "ci": "CI Gate",
        "check-docs": "Docs Gate",
        "coverage": "Coverage ratchet",
        "per-service-suites": "Per-service suites",  # #777 T2b: the one added check
        "deploy": "Deploy",
    }
    lint = {key: job["name"] for key, job in _lint()["jobs"].items()}
    assert lint == {
        "semgrep": "Static analysis",
        "import-linter": "Python import boundaries",
        "eslint": "Frontend import boundaries",
        "check-docs": "Docs updated",
    }
    assert _ci()["name"] == "CI/CD"
    assert _lint()["name"] == "Lint"
