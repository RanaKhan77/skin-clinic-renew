"""T2 (#318) — coordinator ownership, isolated agent execution, and the R11
protected-state boundary.

These are the PURE additions to `dia_implement` (it performs no I/O — all
transport stays in `dia_gh`/`dia_lock`):

* `capture_protected_state` / `diff_protected_state` — the canonical R11
  snapshot and its pure diff. Detection is the enforceable guarantee (PRD R44),
  so any protected surface omitted from the snapshot is an undetectable
  mutation. The agent phase allows an EMPTY drift set.
* `validate_agent_roles` — coordinator / implementation-agent / reviewer must
  be present, well-formed and pairwise distinct, or execution fails closed.
* `build_implementation_context` — the exact, bounded payload handed to the
  implementation agent; no coordinator conversational history.
* the R31 rollout-eligibility predicate, evaluated against durable history.
* the R26 fail-closed conditions, each with a DISTINCT reason.

Plus the static invariants: no clock/expiry/staleness/takeover code path
(AC2/M4) and no waiver, flag or prompt offering coordinator-context
implementation (AC7/R27/M13).

Maps to AC2-AC9 / matrix rows M4, M5, M6, M7, M8, M9, M10, M11, M12, M13, M14.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import inspect
import random
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_implement as di  # noqa: E402

SKILL = ROOT / "skills" / "implement" / "SKILL.md"


def _dl():
    assert (
        importlib.util.find_spec("dia_lock") is not None
    ), "scripts/governance/dia_lock.py does not exist"
    return importlib.import_module("dia_lock")


# ---------------------------------------------------------------------------
# AC2 / M4: no clock, expiry, staleness or takeover code path exists.
#
# The scan is over EXECUTABLE source only — identifiers, attribute names,
# keywords and non-docstring string constants, gathered with `ast`. Docstrings
# and comments are excluded deliberately: the modules must be free to DOCUMENT
# that no TTL/heartbeat/takeover exists without the scanner tripping over its
# own subject matter. (This test file's own fixtures are never scanned.)
# ---------------------------------------------------------------------------

# Exact-token bans catch a clock imported or referenced by bare name
# (`from time import monotonic`); substring bans catch everything else.
BANNED_EXACT_TOKENS = ("time", "datetime", "monotonic", "perf_counter", "clock", "utcnow")

BANNED_TEMPORAL_TOKENS = (
    "time.",
    "datetime",
    "perf_counter",
    "sleep",
    "expire",
    "expiry",
    "ttl",
    "heartbeat",
    "renew",
    "reclaim",
    "takeover",
    "take_over",
    "stale",
    "grace",
    "deadline",
    "timeout",
    # T3 / D9. The T2 scan was defeatable by reaching a clock THROUGH the
    # client: `client.utc_now_iso()` yields the tokens `utc_now_iso` and
    # `client.utc_now_iso`, and neither matches `time.`, `datetime`, or the
    # exact token `utcnow`. A decision could therefore have come to depend on
    # elapsed time with the guard still green. These close that: the transport
    # may own the clock, but no scanned module may reach it by any spelling.
    "utc_now",
    "now_iso",
    "elapsed",
    "timestamp",
    "since_",
    "age_seconds",
)

# Every module T2 introduced or extended, except `dia_gh.py`. That exemption is
# deliberate and narrow: `dia_gh` legitimately OWNS the only clock in the design
# (`utc_now_iso`), because audit stamps have to come from somewhere and the
# transport layer is where I/O already lives. (`dia_validate.py` was scanned
# until #798 deleted it.)
SCANNED_MODULES = ("dia_implement.py", "dia_lock.py")

# Pre-existing, unrelated occurrences, allow-listed explicitly rather than by
# weakening the scan. `"stale"` in `dia_implement` is the #305/T7 planning-gate
# review-staleness value (`prd_gate == "stale"` -> re-run the ChatGPT review);
# it has nothing to do with reservations. `"dia_r4.stale"` (#798) is kernel
# A8 / D4 MECHANICAL staleness, a path comparison with no clock (`dia_r4.stale`
# compares service directories and `shared/**`), called by the pure
# `lanes_needing_rereview`. `dia_lock` — the module that owns the reservation —
# carries NO allowance at all.
PRE_EXISTING_ALLOWED = {
    "dia_implement.py": {"stale", "dia_r4.stale"},
    "dia_lock.py": set(),
}


def _executable_tokens(path: Path) -> set[str]:
    """Every identifier / attribute / keyword / non-docstring string constant
    appearing in real code. Docstrings and comments are excluded."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstring_nodes = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(body, list):
            continue
        # A bare string expression statement is a docstring or a
        # comment-by-convention; either way it is not executable code.
        for stmt in body:
            if (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                docstring_nodes.add(id(stmt.value))

    tokens: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            tokens.add(node.id)
        elif isinstance(node, ast.Attribute):
            tokens.add(node.attr)
            if isinstance(node.value, ast.Name):
                tokens.add(f"{node.value.id}.{node.attr}")
        elif isinstance(node, ast.arg):
            tokens.add(node.arg)
        elif isinstance(node, ast.keyword) and node.arg:
            tokens.add(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            tokens.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.ImportFrom) and node.module:
                tokens.add(node.module)
            for alias in node.names:
                tokens.add(alias.name)
                if alias.asname:
                    tokens.add(alias.asname)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in docstring_nodes:
                tokens.add(node.value)
    return tokens


@pytest.mark.parametrize("module", SCANNED_MODULES)
def test_m4_no_clock_expiry_staleness_or_takeover_code_path_exists(module):
    path = GOV_DIR / module
    assert path.is_file(), f"missing {path}"
    allowed = PRE_EXISTING_ALLOWED[module]
    tokens = {t.lower() for t in _executable_tokens(path)} - allowed
    for banned in BANNED_TEMPORAL_TOKENS:
        offenders = sorted(t for t in tokens if banned in t)
        assert not offenders, (
            f"{module}: banned temporal/takeover token {banned!r} appears in executable "
            f"code: {offenders}. The reservation is non-expiring (PRD R40, R42-R44)."
        )
    for banned in BANNED_EXACT_TOKENS:
        assert banned not in tokens, (
            f"{module}: banned clock token {banned!r} is referenced by bare name — "
            "no code path may consult a clock (PRD R40)."
        )


def test_m4_the_allowance_list_is_minimal_and_excludes_the_lock_module():
    # The allowance must never grow silently, and the reservation module itself
    # must be scanned with no allowance whatsoever.
    assert PRE_EXISTING_ALLOWED["dia_lock.py"] == set()
    assert PRE_EXISTING_ALLOWED["dia_implement.py"] == {"stale", "dia_r4.stale"}
    # Non-vacuity: the allowed tokens really are the planning-gate value and the
    # one A8 path-comparison call, and dia_r4.stale reads no clock.
    src = (GOV_DIR / "dia_implement.py").read_text(encoding="utf-8")
    assert '("missing", "stale")' in src
    assert src.count("dia_r4.stale(") == 1
    r4 = {t.lower() for t in _executable_tokens(GOV_DIR / "dia_r4.py")}
    for banned in ("time.", "datetime", "utc_now", "elapsed", "timestamp", "monotonic"):
        assert not [t for t in r4 if banned in t], banned


def test_m4_the_scanner_is_not_vacuous():
    # Non-vacuity: the scanner really does see executable tokens and really
    # would trip on a banned one.
    tokens = _executable_tokens(GOV_DIR / "dia_implement.py")
    assert "resolve_risk_case" in tokens
    banned_present = {t for t in {"expiresAt", "ttlSeconds"} if t in tokens}
    assert not banned_present


def test_m4_the_scanner_would_catch_a_reintroduced_expiry(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text(
        '"""A docstring saying ttl and heartbeat must stay excluded."""\n'
        "import time\n"
        "def f(record):\n"
        "    return record['expiresAt'] < time.time()\n",
        encoding="utf-8",
    )
    tokens = {t.lower() for t in _executable_tokens(probe)}
    assert any("expire" in t for t in tokens)
    assert any("time." in t or t == "time" for t in tokens)


def test_d9_the_scanner_catches_a_clock_reached_through_the_client(tmp_path):
    """T3 / D9 — non-vacuity of the strengthening itself.

    The probe below is EXACTLY what the T2 scan let through: no `time` import,
    no `datetime`, no bare `utcnow` — just a clock reached through the injected
    client. The old token set is asserted to miss it and the current one to
    catch it, so this test proves the fix rather than restating it."""
    probe = tmp_path / "probe_client_clock.py"
    probe.write_text(
        "def stamp(client, record):\n"
        "    return client.utc_now_iso()\n"
        "def older_than(client, record):\n"
        "    return client.utc_now_iso() > record['acquiredAt']\n",
        encoding="utf-8",
    )
    tokens = {t.lower() for t in _executable_tokens(probe)}
    old_tokens = ("time.", "datetime", "perf_counter", "sleep", "ttl", "heartbeat")
    assert not any(
        banned in t for banned in old_tokens for t in tokens
    ), "the probe must be invisible to the OLD token set, or it proves nothing"
    assert not any(t == banned for banned in BANNED_EXACT_TOKENS for t in tokens)
    assert any(
        banned in t for banned in BANNED_TEMPORAL_TOKENS for t in tokens
    ), "the strengthened scan must catch a clock reached through the client"


def test_d9_no_scanned_module_reaches_a_clock_through_any_object():
    """The behavioural half of D9: applied to the real modules, not a probe."""
    for module in SCANNED_MODULES:
        tokens = {t.lower() for t in _executable_tokens(GOV_DIR / module)}
        offenders = sorted(
            t for t in tokens if any(k in t for k in ("utc_now", "now_iso", "elapsed", "timestamp"))
        )
        assert not offenders, f"{module}: reaches a clock via {offenders}"


def test_m4_docstrings_are_excluded_so_the_module_may_document_the_absence(tmp_path):
    probe = tmp_path / "probe_doc.py"
    probe.write_text(
        '"""There is no TTL, heartbeat, grace period, stale reclamation or takeover."""\n'
        "def f():\n"
        '    """No expiry is consulted here."""\n'
        "    return 1\n",
        encoding="utf-8",
    )
    tokens = {t.lower() for t in _executable_tokens(probe)}
    for banned in ("ttl", "heartbeat", "grace", "stale", "takeover", "expiry"):
        assert not any(banned in t for t in tokens), banned


def test_m4_dia_implement_stays_pure_no_io():
    # Frozen contract 6: the decision core performs no I/O.
    assert not hasattr(di, "subprocess")
    assert not hasattr(di, "requests")
    tokens = _executable_tokens(GOV_DIR / "dia_implement.py")
    for io_token in ("subprocess", "urllib", "socket", "requests", "open"):
        assert io_token not in tokens, f"dia_implement must perform no I/O ({io_token})"


# ---------------------------------------------------------------------------
# M5: deterministic frontier selection under shuffled input ordering.
# ---------------------------------------------------------------------------


class _GraphClient:
    """Minimal DiaGh-shaped stub for `assemble_task_graph`."""

    def __init__(self, tasks, edges, order):
        self.config = {
            "statuses": ["Backlog", "Planning", "Ready", "In Progress", "Review", "Done", "Blocked"]
        }
        self._tasks = tasks
        self._edges = edges
        self._order = order

    def list_sub_issue_states(self, feature):
        return [{"number": n, "state": "OPEN"} for n in self._order]

    def read_field_value(self, n, field):
        return self._tasks[n]

    def read_dependency_edges(self, feature):
        return list(self._edges)


def test_m5_frontier_selection_is_deterministic_under_shuffled_input_ordering():
    tasks = {101: "Review", 102: "Ready", 103: "Ready", 104: "Planning", 105: "Planning"}
    edges = [[104, 102], [105, 101]]
    rng = random.Random(20260721)
    answers = set()
    unblocked = set()
    graphs = []
    for _ in range(40):
        order = list(tasks)
        rng.shuffle(order)
        shuffled_edges = list(edges)
        rng.shuffle(shuffled_edges)
        graph = di.assemble_task_graph(_GraphClient(tasks, shuffled_edges, order), 318)
        graphs.append(graph)
        answers.add(di.next_task_to_run(graph, "In Progress"))
        unblocked.add(tuple(di.compute_newly_unblocked(graph)))
    assert answers == {102}, f"non-deterministic frontier: {answers}"
    assert unblocked == {(105,)}, f"non-deterministic unblocking: {unblocked}"
    # The assembled snapshot itself is order-independent.
    assert all(g == graphs[0] for g in graphs)


def test_m5_in_progress_resumes_ahead_of_ready_under_shuffling():
    tasks = {201: "Ready", 202: "In Progress", 203: "Ready"}
    rng = random.Random(7)
    answers = set()
    for _ in range(20):
        order = list(tasks)
        rng.shuffle(order)
        graph = di.assemble_task_graph(_GraphClient(tasks, [], order), 318)
        answers.add(di.next_task_to_run(graph, "In Progress"))
    assert answers == {202}


# ---------------------------------------------------------------------------
# AC4 / M9: pairwise-distinct agent identifiers or fail closed.
# ---------------------------------------------------------------------------


def _roles(**over):
    rec = {
        "coordinatorId": "coordinator-session-1",
        "implementationAgentId": "impl-agent-1",
        "reviewerAgentId": "reviewer-agent-1",
    }
    rec.update(over)
    return rec


def test_m9_a_well_formed_pairwise_distinct_triple_validates():
    out = di.validate_agent_roles(_roles())
    assert out == _roles()


@pytest.mark.parametrize("key", ["coordinatorId", "implementationAgentId", "reviewerAgentId"])
def test_m9_a_missing_identifier_fails_closed(key):
    rec = _roles()
    del rec[key]
    with pytest.raises(di.IsolationError) as exc:
        di.validate_agent_roles(rec)
    assert exc.value.reason == "agent-identity-unrecordable"


@pytest.mark.parametrize("bad", [None, "", "  ", 7, [], "a", "x" * 200, "bad id with spaces"])
def test_m9_a_malformed_identifier_fails_closed(bad):
    with pytest.raises(di.IsolationError) as exc:
        di.validate_agent_roles(_roles(reviewerAgentId=bad))
    assert exc.value.reason == "agent-identity-unrecordable"


@pytest.mark.parametrize(
    "pair",
    [
        ("coordinatorId", "implementationAgentId"),
        ("coordinatorId", "reviewerAgentId"),
        ("implementationAgentId", "reviewerAgentId"),
    ],
)
def test_m9_any_two_equal_identifiers_fail_closed(pair):
    a, b = pair
    rec = _roles()
    rec[b] = rec[a]
    with pytest.raises(di.IsolationError) as exc:
        di.validate_agent_roles(rec)
    assert exc.value.reason == "roles-not-distinct"


def test_m9_distinctness_is_pairwise_not_merely_two_of_three():
    rec = _roles(coordinatorId="same", implementationAgentId="same", reviewerAgentId="same")
    with pytest.raises(di.IsolationError) as exc:
        di.validate_agent_roles(rec)
    assert exc.value.reason == "roles-not-distinct"


def test_m9_validation_is_pure_and_does_not_mutate_the_record():
    rec = _roles()
    snapshot = dict(rec)
    di.validate_agent_roles(rec)
    assert rec == snapshot


# ---------------------------------------------------------------------------
# AC5 / M10: the implementation context key set is exactly bounded.
# ---------------------------------------------------------------------------

EXPECTED_CONTEXT_KEYS = (
    "prdRevision",
    "prdBody",
    "techSpecRevision",
    "techSpecBody",
    "taskBody",
    "fingerprint",
    "dependencyFacts",
    "repositoryPaths",
    "checkpoint",
    "worktree",
    "taskBranch",
)


def _context():
    return di.build_implementation_context(
        prd_revision="45af40c7",
        prd_body="PRD text",
        tech_spec_revision="deadbeef",
        tech_spec_body="spec text",
        task_body="frozen task body",
        fingerprint="sha256:abc",
        dependency_facts=[{"task": 1, "status": "Review"}],
        repository_paths=["scripts/governance/"],
        checkpoint={"state": "acquired", "redSha": None, "implSha": None},
        worktree="C:/dia-wt/t2",
        task_branch="task/318-t2",
    )


def test_m10_context_key_set_is_exactly_bounded():
    assert tuple(di.IMPLEMENTATION_CONTEXT_KEYS) == EXPECTED_CONTEXT_KEYS
    assert set(_context()) == set(EXPECTED_CONTEXT_KEYS)


def test_m10_context_carries_no_coordinator_conversational_history():
    ctx = _context()
    joined = " ".join(k.lower() for k in ctx)
    for banned in ("history", "conversation", "transcript", "messages", "session", "coordinator"):
        assert banned not in joined, f"context key set leaks {banned!r}"


def test_m10_the_builder_cannot_accept_arbitrary_extra_context():
    sig = inspect.signature(di.build_implementation_context)
    assert not any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    ), "build_implementation_context must not accept **kwargs — that is a history leak"
    assert not any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
    with pytest.raises(TypeError):
        di.build_implementation_context(coordinator_history="everything I was told")


def test_m10_every_required_input_is_mandatory():
    sig = inspect.signature(di.build_implementation_context)
    for name, param in sig.parameters.items():
        assert param.default is inspect.Parameter.empty, f"{name} must be mandatory"
        assert param.kind is inspect.Parameter.KEYWORD_ONLY, f"{name} must be keyword-only"


def test_m10_context_values_round_trip_unchanged():
    ctx = _context()
    assert ctx["prdRevision"] == "45af40c7"
    assert ctx["dependencyFacts"] == [{"task": 1, "status": "Review"}]
    assert ctx["taskBranch"] == "task/318-t2"


# ---------------------------------------------------------------------------
# AC6 / M11: R31 eligibility evaluated against DURABLE HISTORY.
# ---------------------------------------------------------------------------


def _task(**over):
    task = {
        "number": 320,
        "risk": "high-risk",
        "status": "Ready",
        "everInProgress": False,
        "priorReservation": False,
        "implCheckpointSha": None,
        "evidenceCheckpointSha": None,
    }
    task.update(over)
    return task


def test_m11_a_fresh_standard_or_high_risk_task_is_eligible():
    for risk in ("standard", "high-risk"):
        for status in ("Planning", "Ready"):
            assert di.is_rollout_eligible(_task(risk=risk, status=status)) is True


def test_m11_a_task_moved_back_to_ready_that_once_ran_stays_ineligible():
    # PRD R31b — the decisive case. Status says Ready; durable history says it
    # already ran. History wins.
    restarted = _task(status="Ready", everInProgress=True)
    assert di.is_rollout_eligible(restarted) is False
    assert "previously-in-progress" in di.rollout_ineligibility_reasons(restarted)


def test_m11_a_task_moved_back_to_ready_with_an_impl_checkpoint_stays_ineligible():
    restarted = _task(status="Ready", implCheckpointSha="a" * 40)
    assert di.is_rollout_eligible(restarted) is False
    assert "implementation-checkpoint-exists" in di.rollout_ineligibility_reasons(restarted)


def test_m11_a_task_moved_back_to_ready_with_an_evidence_checkpoint_stays_ineligible():
    restarted = _task(status="Ready", evidenceCheckpointSha="b" * 40)
    assert "evidence-checkpoint-exists" in di.rollout_ineligibility_reasons(restarted)


def test_m11_a_task_moved_back_to_ready_with_a_prior_reservation_stays_ineligible():
    restarted = _task(status="Ready", priorReservation=True)
    assert "prior-reservation" in di.rollout_ineligibility_reasons(restarted)


@pytest.mark.parametrize("status", ["In Progress", "Review", "Done", "Backlog", "Blocked"])
def test_m11_non_planning_ready_statuses_are_out_of_scope(status):
    assert di.is_rollout_eligible(_task(status=status)) is False
    assert "status-not-planning-or-ready" in di.rollout_ineligibility_reasons(_task(status=status))


def test_m11_fast_fix_is_out_of_rollout_scope():
    assert "not-standard-or-high-risk" in di.rollout_ineligibility_reasons(_task(risk="fast-fix"))


@pytest.mark.parametrize(
    "missing",
    [
        "risk",
        "status",
        "everInProgress",
        "priorReservation",
        "implCheckpointSha",
        "evidenceCheckpointSha",
    ],
)
def test_m11_an_incomplete_history_record_fails_closed(missing):
    task = _task()
    del task[missing]
    assert di.is_rollout_eligible(task) is False
    assert "incomplete-history-record" in di.rollout_ineligibility_reasons(task)


def test_m11_an_eligible_task_has_no_reasons():
    assert di.rollout_ineligibility_reasons(_task()) == []


def test_m11_all_five_clauses_are_represented_and_reasons_are_distinct():
    reasons = set(di.ROLLOUT_INELIGIBILITY_REASONS)
    assert reasons == {
        "not-standard-or-high-risk",
        "status-not-planning-or-ready",
        "previously-in-progress",
        "prior-reservation",
        "implementation-checkpoint-exists",
        "evidence-checkpoint-exists",
        "incomplete-history-record",
    }
    assert len(di.ROLLOUT_INELIGIBILITY_REASONS) == len(reasons)


def test_m11_the_predicate_is_pure():
    task = _task(status="Ready", everInProgress=True)
    snapshot = dict(task)
    di.is_rollout_eligible(task)
    di.rollout_ineligibility_reasons(task)
    assert task == snapshot


# ---------------------------------------------------------------------------
# AC7 / M12: every R26 fail-closed condition has a DISTINCT reason.
# ---------------------------------------------------------------------------

R26_CONDITIONS = {
    "subagent-capability-unavailable": {"subagent_capability": False},
    "worktree-unavailable": {"worktree_created": False},
    "agent-identity-unrecordable": {"agent_identities_recorded": False},
    "multiple-active-reservations": {"active_reservation_count": 2},
    "roles-not-distinct": {"roles_distinct": False},
    "fresh-reviewer-unavailable": {"fresh_reviewer_available": False},
    "evidence-not-reconstructable": {"evidence_reconstructed": False},
}


def _capabilities(**over):
    caps = {
        "subagent_capability": True,
        "worktree_created": True,
        "agent_identities_recorded": True,
        "active_reservation_count": 1,
        "roles_distinct": True,
        "fresh_reviewer_available": True,
        "evidence_reconstructed": True,
    }
    caps.update(over)
    return caps


def test_m12_the_seven_r26_reasons_are_declared_and_distinct():
    assert set(di.R26_FAIL_CLOSED_REASONS) == set(R26_CONDITIONS)
    assert len(di.R26_FAIL_CLOSED_REASONS) == 7 == len(set(di.R26_FAIL_CLOSED_REASONS))
    # Each reason has its own explanatory text; no two share one.
    texts = [di.FAIL_CLOSED_REASONS[r] for r in di.R26_FAIL_CLOSED_REASONS]
    assert len(set(texts)) == 7


def test_m12_a_fully_capable_environment_passes_preflight():
    di.assert_isolation_preflight(_capabilities())  # must not raise


@pytest.mark.parametrize("reason", sorted(R26_CONDITIONS))
def test_m12_each_r26_condition_raises_its_own_distinct_reason(reason):
    with pytest.raises(di.IsolationError) as exc:
        di.assert_isolation_preflight(_capabilities(**R26_CONDITIONS[reason]))
    assert exc.value.reason == reason


def test_m12_missing_subagent_capability_and_uncreatable_worktree_are_distinct():
    with pytest.raises(di.IsolationError) as a:
        di.assert_isolation_preflight(_capabilities(subagent_capability=False))
    with pytest.raises(di.IsolationError) as b:
        di.assert_isolation_preflight(_capabilities(worktree_created=False))
    assert a.value.reason != b.value.reason
    assert str(a.value) != str(b.value)


def test_m12_an_unreported_capability_fails_closed_rather_than_defaulting_true():
    caps = _capabilities()
    del caps["worktree_created"]
    with pytest.raises(di.IsolationError) as exc:
        di.assert_isolation_preflight(caps)
    assert exc.value.reason == "worktree-unavailable"


def test_m12_zero_reservations_is_not_a_multiple_reservation_error():
    # Zero is a different problem (nothing acquired) and must not be reported
    # as "more than one active reservation".
    with pytest.raises(di.IsolationError) as exc:
        di.assert_isolation_preflight(_capabilities(active_reservation_count=0))
    assert exc.value.reason != "multiple-active-reservations"


# ---------------------------------------------------------------------------
# AC7 / R27 / M13: no waiver, flag or prompt offers coordinator-context work.
# ---------------------------------------------------------------------------

WAIVER_TOKENS = (
    "allow_coordinator",
    "allowcoordinator",
    "coordinator_context",
    "coordinatorcontext",
    "skip_isolation",
    "skipisolation",
    "no_isolation",
    "noisolation",
    "isolation_waiver",
    "waive",
    "waiver",
    "--allow-coordinator-context",
    "--no-isolation",
    "--skip-isolation",
    "force_coordinator",
    "fallback_to_coordinator",
)


@pytest.mark.parametrize("module", ("dia_implement.py", "dia_lock.py"))
def test_m13_no_module_exposes_a_waiver_flag_option_or_prompt(module):
    path = GOV_DIR / module
    assert path.is_file(), f"missing {path}"
    tokens = {t.lower() for t in _executable_tokens(path)}
    for banned in WAIVER_TOKENS:
        offenders = sorted(t for t in tokens if banned in t)
        assert not offenders, (
            f"{module}: isolation is NON-WAIVABLE (PRD R27) but {banned!r} appears in "
            f"executable code: {offenders}"
        )


def test_m13_the_skill_offers_no_coordinator_context_fallback():
    text = SKILL.read_text(encoding="utf-8")
    lowered = " ".join(text.lower().split())
    for banned in (
        "--allow-coordinator-context",
        "--no-isolation",
        "--skip-isolation",
        "may be waived",
        "can be waived",
        "waive isolation",
        "fall back to coordinator-context",
        "fall back to the coordinator context",
        "implement in the coordinator context",
    ):
        assert banned not in lowered, f"SKILL.md offers a forbidden fallback: {banned!r}"


def test_m13_the_skill_states_isolation_is_non_waivable_with_the_three_choices():
    lowered = " ".join(SKILL.read_text(encoding="utf-8").lower().split())
    assert "non-waivable" in lowered or "not waivable" in lowered
    for choice in ("pause", "abort", "correct the environment"):
        assert choice in lowered, f"SKILL.md must offer {choice!r} as a permitted choice"


def test_m13_no_isolation_error_reason_offers_a_fallback():
    for reason, text in di.FAIL_CLOSED_REASONS.items():
        lowered = f"{reason} {text}".lower()
        assert "waive" not in lowered
        assert "fallback" not in lowered


# ---------------------------------------------------------------------------
# NR-5 / M14 (pure half): liveness decided transiently, fail-closed, and never
# written down.
#
# The `workerTermination` field this block used to drive is deleted (#443,
# NR-5). It was written `unconfirmed` at acquisition, read as unconfirmed when
# absent or unparseable, and checked unconditionally before authorization, so a
# dead coordinator left a reservation nobody could release, clear or replace.
# The three outcomes below carry the same safety with nothing persisted.
# ---------------------------------------------------------------------------


def _reservation(**over):
    rec = {
        "coordinatorId": "coordinator-session-1",
        "implementationAgentId": "impl-agent-1",
        "reviewerAgentId": "reviewer-agent-1",
        "state": "active",
        "correctionAttempts": 0,
    }
    rec.update(over)
    return rec


def test_m14_the_three_liveness_outcomes_are_exactly_the_declared_set():
    assert set(di.LIVENESS_OUTCOMES) == {"active", "inactive", "indeterminate"}


@pytest.mark.parametrize("observed", ["active", "ACTIVE", "  Active  "])
def test_m14_a_clearly_active_worker_is_classified_active(observed):
    assert di.classify_worker_liveness(observed) == "active"


@pytest.mark.parametrize("observed", ["inactive", "INACTIVE", " inactive "])
def test_m14_a_clearly_inactive_worker_is_classified_inactive(observed):
    assert di.classify_worker_liveness(observed) == "inactive"


@pytest.mark.parametrize(
    "observed", [None, "", "   ", "maybe", "assumed", "confirmed", True, False, 0, 1, {}, []]
)
def test_m14_anything_that_is_not_definite_is_indeterminate(observed):
    """"We could not tell" and "it is not running" must never be the same
    input, so everything outside the two definite spellings falls here -
    including the old `confirmed` / `unconfirmed` vocabulary, which no longer
    means anything."""
    assert di.classify_worker_liveness(observed) == "indeterminate"


@pytest.mark.parametrize("action", ["release", "clear", "replace", "start-task", "start-worker"])
def test_m14_a_live_worker_stops_every_action_that_asks(action):
    with pytest.raises(di.IsolationError) as exc:
        di.assert_worker_not_live("active", action)
    assert exc.value.reason == "worker-active"


@pytest.mark.parametrize("action", ["release", "clear", "replace", "start-task", "start-worker"])
def test_m14_an_inactive_worker_permits_every_action_that_asks(action):
    assert di.assert_worker_not_live("inactive", action) == "inactive"


def test_m14_an_indeterminate_result_stops_this_attempt_and_says_it_is_recoverable():
    with pytest.raises(di.IsolationError) as exc:
        di.assert_worker_not_live(None, "release")
    assert exc.value.reason == "worker-liveness-indeterminate"
    assert "recoverable" in str(exc.value).lower()


def test_m14_liveness_is_a_pure_classification_that_writes_nothing():
    rec = _reservation()
    snapshot = dict(rec)
    di.assert_worker_not_live("inactive", "release")
    assert rec == snapshot
    assert "workerTermination" not in rec


def test_m14_authorization_alone_can_never_override_a_live_worker():
    with pytest.raises(di.IsolationError) as exc:
        di.authorize_destructive_clear(
            _reservation(),
            human_authorization=True,
            actor="example-po",
            worker_liveness="active",
        )
    assert exc.value.reason == "worker-active"


def test_m14_authorization_alone_can_never_override_an_indeterminate_result():
    """R2-CC2. The one outcome a human must not be able to buy past: an
    unresolved possibility that a second writer is live."""
    with pytest.raises(di.IsolationError) as exc:
        di.authorize_destructive_clear(
            _reservation(),
            human_authorization=True,
            actor="example-po",
            worker_liveness="probably finished",
        )
    assert exc.value.reason == "worker-liveness-indeterminate"


def test_m14_an_inactive_worker_alone_is_not_enough_either():
    with pytest.raises(di.IsolationError) as exc:
        di.authorize_destructive_clear(
            _reservation(),
            human_authorization=False,
            actor="example-po",
            worker_liveness="inactive",
        )
    assert exc.value.reason == "human-authorization-required"


def test_m14_both_conditions_together_clear_and_persist_nothing():
    rec = _reservation()
    out = di.authorize_destructive_clear(
        rec, human_authorization=True, actor="example-po", worker_liveness="inactive"
    )
    assert out == rec
    assert out is not rec
    for key in out:
        assert "liveness" not in key.lower() and "termination" not in key.lower()


def test_m14_clearing_requires_a_named_human_actor():
    for bad in (None, "", "   "):
        with pytest.raises(di.IsolationError):
            di.authorize_destructive_clear(
                _reservation(),
                human_authorization=True,
                actor=bad,
                worker_liveness="inactive",
            )


def test_m14_the_liveness_observation_is_injected_never_read_from_the_record():
    sig = inspect.signature(di.authorize_destructive_clear)
    assert "worker_liveness" in sig.parameters
    assert sig.parameters["worker_liveness"].default is inspect.Parameter.empty
    # And it is not a stamp either: nothing here records when it was observed.
    assert "cleared_at" not in sig.parameters


# ---------------------------------------------------------------------------
# AC8: the SKILL.md loop is coordinator-only orchestration.
# ---------------------------------------------------------------------------


def test_ac8_skill_declares_the_coordinator_per_task_loop_in_order():
    # #798 r5: the per-task loop is start → delegate → review → record → correct →
    # integrate (the Tier-2 Validate phase is retired with `dia_validate`).
    text = SKILL.read_text(encoding="utf-8")
    loop = text[text.index("### Per-task loop") : text.index("### Scheduling")]
    steps = (
        "1. **Start the lane.**",
        "2. **Delegate.**",
        "3. **Review (K2).**",
        "4. **Record the review.**",
        "5. **Correct (K3).**",
        "6. **Integrate.**",
    )
    positions = [loop.index(step) for step in steps]
    assert positions == sorted(positions)


def test_ac8_skill_names_the_executable_reservation_and_isolation_functions():
    text = SKILL.read_text(encoding="utf-8")
    # #798: the protected-state bracket is retired (detection is `integrate`'s moved-head
    # refusal, Verify and the release preflight); the last lane is released by
    # `dia_lock.integrate`.
    for symbol in (
        "dia_lock.acquire",
        "dia_lock.add_lane",
        "dia_lock.integrate",
        "dia_implement.validate_agent_roles",
        "dia_implement.build_implementation_context",
        "dia_implement.assert_lane_preflight",
        "dia_implement.assert_isolation_preflight",
    ):
        assert symbol in text, f"SKILL.md does not invoke {symbol}"


def test_ac8_skill_states_only_the_coordinator_mutates_official_state():
    lowered = " ".join(SKILL.read_text(encoding="utf-8").lower().split())
    assert "only the coordinator" in lowered
    assert "the implementation agent" in lowered


def test_ac8_the_implementation_agent_never_mutates_github_in_the_skill():
    # PRD R2/R11: every mutating dia_gh call in the skill belongs to the
    # coordinator. The delegation block must contain none.
    text = SKILL.read_text(encoding="utf-8")
    start = text.find("2. **Delegate.**")
    end = text.find("3. **Review (K2).**")
    assert start != -1 and end > start, "SKILL.md has no delegation phase to inspect"
    delegate = text[start:end]
    for marker in (
        "dia_gh.set_status",
        "dia_gh.create_draft_pr",
        "dia_gh.mark_pr_ready",
        "dia_gh.squash_merge",
        "dia_gh.close_issue",
        "dia_gh.comment_on_issue",
        "dia_gh.set_labels",
    ):
        assert marker not in delegate, f"the delegation phase must not mutate GitHub ({marker})"


# ---------------------------------------------------------------------------
# Correction round 1, item 5 — no mid-file imports in the T2 modules.
#
# `import hashlib as _hashlib` was appended in the middle of `dia_implement.py`
# (ruff E402). `scripts/` is not covered by `scripts/lint.sh`, so nothing would
# have caught it; this test is the local substitute for that missing CI gate,
# and it also keeps the M4 token scan honest — an import buried mid-file is
# exactly where a clock would be smuggled back in.
# ---------------------------------------------------------------------------

T2_MODULES = ("dia_implement.py", "dia_lock.py")


@pytest.mark.parametrize("module", T2_MODULES)
def test_item5_every_import_sits_at_the_top_of_the_module(module):
    tree = ast.parse((GOV_DIR / module).read_text(encoding="utf-8"))
    seen_non_import = None
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            assert seen_non_import is None, (
                f"{module}: `{ast.unparse(node)}` on line {node.lineno} is a mid-file import "
                f"(first non-import statement was on line {seen_non_import}) — ruff E402"
            )
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # module docstring
        rendered = ast.unparse(node)
        if rendered.startswith("sys.path.insert"):
            # The repository-wide convention for making `scripts/governance`
            # importable (see `tests/conftest.py`); ruff exempts it too.
            continue
        if seen_non_import is None:
            seen_non_import = node.lineno
