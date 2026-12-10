"""The correction budget: two consecutive attempts per distinct `problem_id`,
and the auto-correct-vs-escalation boundary.

The #305/T6 half of this suite is gone with the code it drove. `rehydrate_budget`
and `reconcile_reservations` reconstructed the consumed count from durable
`dia-reservation` checkpoints; #443 / NR-5 deletes both with no replacement,
because the count is now read straight off the reservation's own
`correctionAttempts` field - there is nothing to rebuild, and therefore nothing
whose failure to rebuild could block progress.

What remains is the part that still decides anything: the per-`problem_id`
ledger, the durable counter the `correcting` edge writes, and `should_escalate`.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dia_implement as di  # noqa: E402


def _active(attempts=0, problem=None):
    """A reservation carrying the DURABLE correction pair (#443, NR-5): which
    problem is currently being corrected, and how many consecutive attempts it
    has spent. `None`/0 is a reservation that has never been corrected."""
    return {
        "state": "active",
        "correctionProblemId": problem,
        "correctionAttempts": attempts,
    }


# --- the durable counter ----------------------------------------------------


def test_the_correcting_edge_is_the_only_writer_of_the_durable_pair():
    rec = _active()
    corrected = di.apply_reservation_transition(rec, "correcting", problem_id="p")
    assert corrected["correctionProblemId"] == "p"
    assert corrected["correctionAttempts"] == 1
    # Returning to `active` does not reset either half, and no edge may write them.
    back = di.apply_reservation_transition(corrected, "active")
    assert back["correctionProblemId"] == "p"
    assert back["correctionAttempts"] == 1
    for forged in ({"correctionAttempts": 0}, {"correctionProblemId": "q"}):
        with pytest.raises(di.ImplementError):
            di.apply_reservation_transition(rec, "correcting", forged, problem_id="p")


def test_the_correcting_edge_refuses_a_correction_with_no_problem_identity():
    """A count with no identity cannot tell attempt 2 of the same problem from
    attempt 1 of a new one — the whole reason the pair exists."""
    for bad in (None, "", "   "):
        with pytest.raises(di.ImplementError):
            di.apply_reservation_transition(_active(), "correcting", problem_id=bad)


# --- exactly two attempts per problem ---------------------------------------


def test_two_attempts_are_permitted_and_the_third_needs_the_tl_record():
    """Judged from the durable pair alone — there is no in-memory budget to
    thread through, because a resumed coordinator would not have one. K3 (#798):
    attempt 3 needs a recorded TL consultation."""
    assert di.assert_correction_permitted(_active(), problem_id="p") == 1
    assert di.assert_correction_permitted(_active(1, "p"), problem_id="p") == 2
    with pytest.raises(di.IsolationError) as exc:
        di.assert_correction_permitted(_active(2, "p"), problem_id="p")
    assert exc.value.reason == "k3-bound"


def test_the_attempt_is_reserved_before_the_repair_so_a_crash_still_consumes_it():
    """The gate DECIDES; persisting the `correcting` edge RESERVES. The edge is
    taken before any repair, so a crash mid-repair still consumes the attempt."""
    rec = _active()
    assert di.assert_correction_permitted(rec, problem_id="p") == 1
    reserved = di.apply_reservation_transition(rec, "correcting", problem_id="p")
    # No repair happened; the durable pair already records the attempt.
    assert (reserved["correctionProblemId"], reserved["correctionAttempts"]) == ("p", 1)


def test_a_distinct_problem_id_starts_its_own_budget():
    spent = _active(2, "p")
    with pytest.raises(di.IsolationError):
        di.assert_correction_permitted(spent, problem_id="p")
    assert di.assert_correction_permitted(spent, problem_id="q") == 1
    switched = di.apply_reservation_transition(spent, "correcting", problem_id="q")
    assert (switched["correctionProblemId"], switched["correctionAttempts"]) == ("q", 1)


def test_a_correction_is_refused_from_a_state_that_cannot_reach_one():
    with pytest.raises(di.ImplementError):
        di.assert_correction_permitted({"state": "released"}, problem_id="p")


def test_max_attempts_is_still_exactly_two():
    assert di.MAX_CORRECTION_ATTEMPTS == 2
    assert di.CorrectionBudget.MAX_ATTEMPTS == 2


# --- the auto-correct-vs-escalation boundary (should_escalate) --------------


def test_attempts_1_and_2_do_not_escalate():
    assert di.should_escalate(0) is False  # first attempt
    assert di.should_escalate(1) is False  # second attempt


def test_exhausted_budget_escalates():
    assert di.should_escalate(di.CorrectionBudget.MAX_ATTEMPTS) is True


def test_approved_category_escalates_regardless_of_count():
    assert di.should_escalate(0, category="scope") is True
    assert di.should_escalate(0, category="architecture") is True
