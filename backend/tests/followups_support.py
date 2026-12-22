"""The test factory of the follow-up tests (F-16; decision 7910169204 on #106). Built on the consultation
scene (two clinic branches, two doctors linked to doctor users, the seeded roles, a treatment, two
patients), with helpers to write follow-ups directly, to go through F-09's consultation, and to call the
follow-up routes. Every name, number and mobile is invented (inv#8).
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select

from app.modules.consultations.models import FollowUp
from app.modules.followups.models import FollowUpCall
from app.modules.followups.statuses import MANUAL, OPEN
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters.models.lists import CallOutcome
from app.modules.patients.models import Patient
from tests.appointments_support import MON, ok, today
from tests.consultations_support import BRANCH_HEADER, CONSULTATIONS, Scene, build, key

API = "/api/v1"
FOLLOWUPS = f"{API}/followups"
SECRET_NOTE = "Invented note Tavrelline 6620"  # free text: never in an audit row, an error or a log
SECRET_REASON = "Invented reason Quorbanet 1093"


@dataclass
class F:
    """The follow-up scene: the consultation scene ``c`` and the outcomes of its organisation."""

    c: Scene

    @property
    def db(self):
        return self.c.db

    @property
    def org(self) -> int:
        return self.c.org

    @property
    def today(self) -> date:
        return today()

    # --- Records written directly -----------------------------------------------------------------

    def follow_up(
        self,
        who: Patient | None = None,
        *,
        due_in: int = 0,
        journey: TreatmentJourney | None = None,
        branch_id: int | None = None,
        state: str = OPEN,
        purpose: str = "Invented review call",
    ) -> FollowUp:
        """A follow-up added by hand, on the list, due ``due_in`` days from today on the branch clock."""
        who = who or self.c.p1
        due = self.today + timedelta(days=due_in)
        row = FollowUp(
            organisation_id=self.org,
            branch_id=branch_id or self.c.a1.id,
            patient_id=who.id,
            source=MANUAL,
            purpose=purpose,
            kind="date",
            due_on=due,
            journey_id=journey.id if journey else None,
            state=state,
            list_due_on=due,
            list_journey_id=journey.id if journey else None,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def outcome(self, name: str = "No answer") -> CallOutcome:
        row = self.db.scalar(
            select(CallOutcome).where(CallOutcome.organisation_id == self.org, CallOutcome.name == name)
        )
        if row is None:
            row = CallOutcome(organisation_id=self.org, name=name)
            self.db.add(row)
            self.db.flush()
        return row

    def stored(self, follow_up_id: int) -> FollowUp:
        self.db.expire_all()
        row = self.db.get(FollowUp, follow_up_id)
        assert row is not None
        return row

    def calls(self, **target: int) -> list[FollowUpCall]:
        self.db.expire_all()
        query = select(FollowUpCall).order_by(FollowUpCall.id)
        for name, value in target.items():
            query = query.where(getattr(FollowUpCall, name) == value)
        return list(self.db.scalars(query))

    # --- Routes -----------------------------------------------------------------------------------

    def headers(self, who: str = "reception") -> dict[str, str]:
        return self.c.admin if who == "admin" else self.c.users[who]

    def get(self, path: str = "", who: str = "reception", **params: Any) -> Any:
        return self.c.client.get(f"{FOLLOWUPS}{path}", params=params, headers=self.headers(who))

    def post(self, path: str, body: dict[str, Any], who: str = "reception", **extra: str) -> Any:
        return self.c.client.post(
            f"{FOLLOWUPS}{path}", json=body, headers={**self.headers(who), **key(), **extra}
        )

    def tab(self, name: str, who: str = "reception", **params: Any) -> dict[str, Any]:
        return ok(self.get("", who, tab=name, **params))

    def ids(self, name: str, who: str = "reception", **params: Any) -> list[int]:
        return [i["id"] for i in self.tab(name, who, **params)["items"]]

    def tab_at(self, branch_id: int, name: str, who: str = "admin") -> list[int]:
        """The ids on a tab at another branch (the branch header), for a user holding it."""
        r = self.c.client.get(
            FOLLOWUPS, params={"tab": name}, headers={**self.headers(who), BRANCH_HEADER: str(branch_id)}
        )
        return [i["id"] for i in ok(r)["items"]]

    def book(self, row: FollowUp | int, who: str = "reception", **over: Any) -> Any:
        follow_up = self.stored(row if isinstance(row, int) else row.id)
        body: dict[str, Any] = {
            "version": follow_up.version,
            "doctor_id": self.c.d1.id,
            "date": MON.isoformat(),
            "start_time": "09:00",
            "source": "phone",
        }
        body.update(over)
        return self.post(f"/{follow_up.id}/book", {k: v for k, v in body.items() if v is not None}, who)

    def close(self, row: FollowUp, reason: Any = SECRET_REASON, who: str = "reception", **over: Any) -> Any:
        body = {"version": self.stored(row.id).version, "reason": reason, **over}
        return self.post(f"/{row.id}/close", body, who)

    def reopen(self, row: FollowUp, reason: Any = "Invented: the patient asked again", who: str = "reception",
               **over: Any) -> Any:  # fmt: skip
        body = {"version": self.stored(row.id).version, "reason": reason, **over}
        return self.post(f"/{row.id}/reopen", body, who)

    def call(self, who: str = "reception", **body: Any) -> Any:
        body.setdefault("outcome_id", self.outcome().id)
        return self.post("/calls", body, who)

    def add(self, who: str = "reception", **over: Any) -> Any:
        body: dict[str, Any] = {
            "patient_id": self.c.p1.id,
            "purpose": "Invented: call about the next session",
            "due_on": (self.today + timedelta(days=7)).isoformat(),
        }
        body.update(over)
        return self.post("", {k: v for k, v in body.items() if v is not None}, who)

    # --- Through F-09's consultation --------------------------------------------------------------

    def consultation(
        self, due_in: int = 10, journey: TreatmentJourney | None = None
    ) -> tuple[int, TreatmentJourney]:
        """A started consultation of ``p1`` with a journey linked and a follow-up date, not submitted."""
        c = self.c
        cid = c.started(c.visit(c.p1))["id"]
        journey = journey or c.journey(c.p1)
        ok(c.link(cid, journey.id), 201)
        self.save_follow_up(cid, due_in, journey)
        return cid, journey

    def save_follow_up(self, cid: int, due_in: int | None, journey: TreatmentJourney | None) -> None:
        """Save the consultation's follow-up: a date ``due_in`` days ahead, or "not required" (None)."""
        c = self.c
        follow_up: dict[str, Any] = {"kind": "not_required"}
        if due_in is not None:
            follow_up = {
                "kind": "date",
                "due_on": (self.today + timedelta(days=due_in)).isoformat(),
                "journey_id": journey.id if journey else None,
            }
        body = {"version": c.version(cid), "follow_up": follow_up}
        ok(c.client.put(f"{CONSULTATIONS}/{cid}", json=body, headers={**c.users["doctor"], **key()}))

    def submit(self, cid: int) -> None:
        c = self.c
        ok(
            c.client.post(
                f"{CONSULTATIONS}/{cid}/submit",
                json={"version": c.version(cid)},
                headers={**c.users["doctor"], **key()},
            ),
            201,
        )

    def reopen_consultation(self, cid: int) -> None:
        c = self.c
        ok(
            c.client.post(
                f"{CONSULTATIONS}/{cid}/reopen",
                json={"version": c.version(cid), "reason": "Invented: the date was wrong"},
                headers={**c.users["doctor"], **key()},
            )
        )

    def listed_of(self, cid: int) -> FollowUp:
        """The follow-up a consultation put on the list."""
        self.db.expire_all()
        row = self.db.scalar(
            select(FollowUp).where(FollowUp.consultation_id == cid, FollowUp.state.isnot(None))
        )
        assert row is not None
        return row


def make(client, db, world) -> F:
    return F(build(client, db, world))


def utc_now() -> datetime:
    return datetime.now(UTC)


__all__ = ["BRANCH_HEADER", "F", "FOLLOWUPS", "SECRET_NOTE", "SECRET_REASON", "make", "utc_now"]
