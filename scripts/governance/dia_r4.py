"""The kernel's small deterministic rules (#777, #798 r5): K3, A11 Final Acceptance, A8
staleness and A9.1 close activation."""

from __future__ import annotations

import dia_config


def _comment_id(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def k3_gate(attempt: int, *, tl_record=None, human_decision=None) -> int:
    """K3, per problem: 1-2 ordinary; 3 needs a TL record; 4+ a human decision (comment ids)."""
    need = "a human decision" if attempt >= 4 else "a TL record" if attempt == 3 else None
    if need and not _comment_id(human_decision if attempt >= 4 else tl_record):
        from dia_implement import IsolationError

        raise IsolationError("k3-bound", f"K3: correction attempt {attempt} needs {need}")
    return attempt


def fa_required(high_risk, task_count: int) -> bool:
    """A11: High-Risk (or unknown) always; Normal only with more than one task."""
    return not (high_risk is False and type(task_count) is int and task_count == 1)


def _require_ci_selection() -> None:
    """Staleness is decided from `ci_selection`; fail explicitly when the section is absent."""
    if not isinstance(dia_config.section("ci_selection"), dict):
        raise RuntimeError(
            "dia-workflow-config.json has no `ci_selection` section: dia_r4 needs its "
            "`components` / `component_roots` and `fan_out` lists to decide staleness"
        )


def stale(paths_a, paths_b) -> bool:
    """A8 / D4: both sides touch the same component (`dia_config.component_of`), or either
    side touches a configured fan-out path (`ci_selection.fan_out`; `fan_out_also` is CI
    selection only)."""
    _require_ci_selection()
    fan_out = dia_config.fan_out_prefixes()
    if any(dia_config.under(p, fan_out) for p in (*paths_a, *paths_b)):
        return True
    side_a = {dia_config.component_of(p) for p in paths_a} - {None}
    return bool(side_a & ({dia_config.component_of(p) for p in paths_b} - {None}))


def close_required(
    high_risk, ran_parallel, changed_services, journeys_listed, proof_plan_names_heavy
) -> bool:
    """A11 / A9.1 activation; `changed_services` is `dia_ci_select.marked_services`."""
    return high_risk is not False or bool(
        ran_parallel or changed_services or journeys_listed or proof_plan_names_heavy
    )
