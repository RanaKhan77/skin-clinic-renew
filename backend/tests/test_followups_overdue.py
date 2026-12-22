"""The daily overdue notice (F-16 slice 6; decision 7910169204 on #106, scope 5, decision 5; AC10; D-31).
The job's own run in the test transaction; the command with the run replaced; the cron sample and the
README. Every name is invented (inv#8)."""

import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cli
from app.modules.followups import overdue
from app.modules.followups.statuses import CLOSED
from app.modules.notifications.models import Notification
from tests.appointments_support import close_patient, patient, role_user, today
from tests.followups_support import F, make
from tests.journeys_support import own_session

REPO = Path(__file__).resolve().parents[2]
SECRET = "Invented failure text Plindorev 3307"


@pytest.fixture
def f(client, db, world) -> F:
    return make(client, db, world)


@pytest.fixture
def receptionists(db, f: F) -> dict[str, list[int]]:
    c = f.c
    one = role_user(db, c.world, "orga.fo.rec1", "reception", c.a1)
    two = role_user(db, c.world, "orga.fo.rec2", "reception", c.a2)
    role_user(db, c.world, "orga.fo.mgr", "manager", c.a1)  # not reception: never told
    first = [u for u in _reception_at(db, f, c.a1.id)]
    assert one.id in first
    return {"a1": sorted(first), "a2": [two.id]}


def _reception_at(db: Session, f: F, branch_id: int) -> list[int]:
    from app.modules.access.models import AppUser, Role, UserBranch, UserRole

    return list(
        db.scalars(
            select(AppUser.id)
            .join(UserRole, UserRole.user_id == AppUser.id)
            .join(Role, Role.id == UserRole.role_id)
            .join(UserBranch, UserBranch.user_id == AppUser.id)
            .where(Role.code == "reception", Role.organisation_id == f.org, UserBranch.branch_id == branch_id)
            .distinct()
        )
    )


def _notices(db: Session, branch_id: int) -> list[Notification]:
    """The notices of today's run (the branch clock's day the job records)."""
    return list(
        db.scalars(
            select(Notification)
            .where(
                Notification.branch_id == branch_id,
                Notification.kind == "follow_up_overdue",
                Notification.record_id == today().isoformat(),
            )
            .order_by(Notification.id)
        )
    )


def _branch(result: overdue.RunResult, organisation_id: int, branch_id: int) -> overdue.BranchResult:
    one = next(o for o in result.organisations if o.organisation_id == organisation_id)
    return next(b for b in one.branches if b.branch_id == branch_id)


def _notice_on(db: Session, f: F, branch_id: int, day: date) -> None:
    """A notice of an earlier run, written directly (the job's own record of the day it noticed)."""
    db.add(
        Notification(
            organisation_id=f.org, branch_id=branch_id, recipient_user_id=f.c.world.users["admin"].id,
            kind="follow_up_overdue", title="Invented earlier notice", record_table="follow_up",
            record_id=day.isoformat(), link=overdue.OVERDUE_LINK,
        )
    )  # fmt: skip
    db.flush()


NOW = datetime.now(UTC)


def test_ac10_one_notice_per_branch_to_reception_for_follow_ups_that_became_overdue_today(
    db, f, receptionists
):
    c = f.c
    _notice_on(db, f, c.a1.id, f.today - timedelta(days=1))
    f.follow_up(due_in=-8)  # due 8 days ago, grace 7: Overdue from today
    f.follow_up(c.p2, due_in=-8)
    f.follow_up(due_in=-9)  # Overdue since yesterday, in yesterday's notice
    f.follow_up(due_in=-7)  # still Due
    result = overdue.run(db, NOW)
    assert not result.failed and not result.in_progress
    notices = _notices(db, c.a1.id)
    assert sorted(n.recipient_user_id for n in notices) == receptionists["a1"]
    assert {n.title for n in notices} == {"2 follow-ups became overdue"}
    assert {(n.link, n.record_table, n.record_id) for n in notices} == {
        (overdue.OVERDUE_LINK, "follow_up", f.today.isoformat())
    }
    mine = _branch(result, f.org, c.a1.id)
    assert (mine.newly_overdue, mine.notified) == (2, len(receptionists["a1"]))
    assert _notices(db, c.a2.id) == []  # nothing newly overdue there: no notice


def test_ac10_running_it_twice_adds_nothing(db, f, receptionists):
    f.follow_up(due_in=-8)
    overdue.run(db, NOW)
    before = len(_notices(db, f.c.a1.id))
    result = overdue.run(db, NOW)
    assert len(_notices(db, f.c.a1.id)) == before
    assert _branch(result, f.org, f.c.a1.id).notified == 0


def test_ac10_each_branch_gets_its_own_notice_and_its_own_count(db, f, receptionists):
    c = f.c
    f.follow_up(due_in=-8)
    f.follow_up(due_in=-8, branch_id=c.a2.id)
    overdue.run(db, NOW)
    assert {n.title for n in _notices(db, c.a2.id)} == {"1 follow-up became overdue"}
    assert sorted(n.recipient_user_id for n in _notices(db, c.a2.id)) == receptionists["a2"]


def test_ac10_only_open_listed_follow_ups_of_open_patients_count(db, f, receptionists):
    c = f.c
    f.follow_up(due_in=-8)
    closed = f.follow_up(due_in=-8)
    closed.state, closed.closed_at, closed.close_reason = CLOSED, datetime.now(UTC), "Invented"
    merged = patient(db, c.a1, "ZFO0001", "Invented Merged Person", "+919000087001")
    f.follow_up(merged, due_in=-8)
    close_patient(db, merged, c.p2, c.world.users["admin"].id)
    db.flush()
    overdue.run(db, NOW)
    assert {n.title for n in _notices(db, c.a1.id)} == {"1 follow-up became overdue"}


def test_ac10_none_when_none_became_overdue(db, f, receptionists):
    _notice_on(db, f, f.c.a1.id, f.today - timedelta(days=1))
    f.follow_up(due_in=-20)  # overdue long ago
    f.follow_up(due_in=2)
    result = overdue.run(db, NOW)
    assert _notices(db, f.c.a1.id) == [] and _branch(result, f.org, f.c.a1.id).newly_overdue == 0


def test_ac10_a_late_run_catches_up_from_the_day_after_the_last_notice(db, f, receptionists):
    c = f.c
    _notice_on(db, f, c.a1.id, f.today - timedelta(days=3))
    for days in (8, 9, 10, 11):  # Overdue from today, yesterday, 2 and 3 days ago
        f.follow_up(due_in=-days)
    result = overdue.run(db, NOW)
    window = _branch(result, f.org, c.a1.id).window
    assert window == (f.today - timedelta(days=2), f.today)
    titles = {n.title for n in _notices(db, c.a1.id)}
    assert titles == {"3 follow-ups became overdue"}


def test_ac10_with_no_notice_yet_a_run_catches_up_at_most_the_cap(db, f, receptionists):
    """A missed day before the branch's first notice is not lost."""
    f.follow_up(due_in=-10)  # Overdue two days ago, a day the job did not run
    f.follow_up(due_in=-(7 + 31))  # Overdue 30 days ago: the first day of the cap
    f.follow_up(due_in=-(7 + 32))  # the day before it
    result = overdue.run(db, NOW)
    assert _branch(result, f.org, f.c.a1.id).newly_overdue == 2


def test_ac10_the_notice_follows_the_grace_setting(db, f, receptionists, set_setting):
    set_setting("followups.overdue_grace_days", 2, organisation_id=f.org)
    f.follow_up(due_in=-3)
    overdue.run(db, NOW)
    assert {n.title for n in _notices(db, f.c.a1.id)} == {"1 follow-up became overdue"}


def test_a_dry_run_counts_and_stores_nothing(db, f, receptionists):
    f.follow_up(due_in=-8)
    result = overdue.run(db, NOW, dry_run=True)
    assert result.dry_run and _branch(result, f.org, f.c.a1.id).newly_overdue == 1
    assert _notices(db, f.c.a1.id) == []


def test_one_organisation_failing_leaves_the_others_noticed(
    db, f, receptionists, other_world, monkeypatch, caplog
):
    f.follow_up(due_in=-8)
    real = overdue._organisation

    def failing(db_: Session, actor: Any, now: datetime) -> Any:
        out = real(db_, actor, now)
        if actor.organisation_id == f.org:
            raise RuntimeError(SECRET)
        return out

    monkeypatch.setattr(overdue, "_organisation", failing)
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(overdue.log, "disabled", False)
    result = overdue.run(db, NOW)
    mine = next(o for o in result.organisations if o.organisation_id == f.org)
    theirs = next(o for o in result.organisations if o.organisation_id == other_world.organisation.id)
    assert mine.failed == "RuntimeError" and theirs.failed is None
    assert _notices(db, f.c.a1.id) == []  # rolled back to its savepoint
    assert SECRET not in caplog.text and "RuntimeError" in caplog.text


def test_a_run_while_another_holds_the_lock_reports_in_progress_and_changes_nothing(engine):
    with own_session(engine) as one, own_session(engine) as two:
        assert overdue.try_lock(one)
        result = overdue.run(two, NOW)
        assert result.in_progress and result.organisations == []
        assert not two.in_transaction(), "a run in progress left its transaction open"
        one.rollback()
        assert overdue.try_lock(two), "the lock outlived the first run's transaction"
        two.rollback()


# --- The command, the cron sample and the README ----------------------------------------------------


def _fake_run(result: overdue.RunResult, seen: dict[str, Any]):
    def fake(db: Session, now: datetime | None = None, *, dry_run: bool = False) -> overdue.RunResult:
        seen.update(now=now, dry_run=dry_run)
        result.dry_run = dry_run
        return result

    return fake


def test_the_command_prints_counts_and_exits_0(monkeypatch, capsys):
    done = overdue.RunResult(
        organisations=[
            overdue.OrganisationResult(
                1, "ORGA", branches=[overdue.BranchResult(1, "A1", newly_overdue=3, notified=2)]
            )
        ]
    )
    seen: dict[str, Any] = {}
    monkeypatch.setattr(overdue, "run", _fake_run(done, seen))
    assert cli.main(["followups-overdue", "--dry-run", "--now", "2026-12-01T07:00:00+05:30"]) == 0
    assert seen == {"now": datetime(2026, 12, 1, 1, 30, tzinfo=UTC), "dry_run": True}
    out = capsys.readouterr().out
    assert "ORGA" in out and "3 follow-ups newly overdue" in out and "2 notices" in out and "dry run" in out


def test_the_command_reports_in_progress_a_failure_and_a_bad_time(monkeypatch, capsys):
    monkeypatch.setattr(overdue, "run", _fake_run(overdue.RunResult(in_progress=True), {}))
    assert cli.main(["followups-overdue"]) == 0
    assert overdue.IN_PROGRESS in capsys.readouterr().out
    failed = overdue.RunResult(organisations=[overdue.OrganisationResult(1, "ORGA", failed="RuntimeError")])
    monkeypatch.setattr(overdue, "run", _fake_run(failed, {}))
    assert cli.main(["followups-overdue"]) == 1
    seen: dict[str, Any] = {}
    monkeypatch.setattr(overdue, "run", _fake_run(overdue.RunResult(), seen))
    assert cli.main(["followups-overdue", "--now", "tomorrow"]) == 2 and seen == {}


def test_the_cron_sample_names_the_command_in_both_variants():
    path = REPO / "deploy" / "cron" / "renew-followups-overdue"
    assert path.is_file(), "the cron sample is missing"
    sample = path.read_text(encoding="utf-8")
    lines = [
        ln
        for ln in sample.splitlines()
        if "followups-overdue" in ln and ln.lstrip().startswith(("0 7", "# 0 7"))
    ]
    assert any(".venv/bin/python -m app.cli followups-overdue" in ln for ln in lines), sample
    assert any("docker compose exec -T api python -m app.cli followups-overdue" in ln for ln in lines), sample
    assert "<app-user>" in sample and "<app-dir>" in sample and "<log-dir>" in sample


def test_the_readme_gives_the_windows_task_and_the_ubuntu_cron_steps():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("## Daily overdue follow-up notice (F-16)") :]
    section = section[: section.index("\n## ", 4)]
    assert 'schtasks /Create /TN "Renew overdue follow-ups" /SC DAILY /ST 07:00' in section
    assert "python -m app.cli followups-overdue" in section
    assert "0 7 * * * cd <app>/backend && .venv/bin/python -m app.cli followups-overdue" in section
    assert "docker compose exec -T api python -m app.cli followups-overdue" in section
    assert "/etc/cron.d/renew-followups-overdue" in section and "grep CRON /var/log/syslog" in section
    steps = section[section.index("**Ubuntu server: cron.**") :]
    assert steps.index("Fill in `<app-user>`") < steps.index("sudo install")
