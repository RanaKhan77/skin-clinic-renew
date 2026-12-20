"""The test factory of the consultation tests (F-09-T1; task #79; tech spec #78 §Testing). A scene with two
clinic branches, two doctors each linked to a doctor user, the seeded roles, a treatment category and
treatment, two patients, and helpers to open visits, write journeys and call the consultation routes.
F-09-T2 to T5 build on it unchanged. Every name, number and mobile is invented (inv#8).
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.ratelimit import sign_in_limiter
from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.modules.consultations.models import Consultation
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters.models.doctors import Doctor
from app.modules.masters.models.treatments import ProcedureMaster, TreatmentCategory
from app.modules.org.models import Branch
from app.modules.patients.models import Patient, Visit
from tests.appointments_support import doctor, ok, patient
from tests.conftest import PASSWORD, sign_in

API = "/api/v1"
CONSULTATIONS = f"{API}/consultations"
BRANCH_HEADER = "x-branch-id"
SECRET_ALLERGY = "Invented allergy Prenquil 5831"  # clinical text: never in a log, error or audit row


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


@dataclass
class Scene:
    client: TestClient
    db: Session
    world: SyntheticWorld
    admin: dict[str, str]
    a1: Branch
    a2: Branch
    d1: Doctor  # A1 and A2; linked to users["doctor"]
    d2: Doctor  # A1; linked to users["doctor2"]
    cat: TreatmentCategory
    treatment: ProcedureMaster  # clinical, of cat
    p1: Patient  # A1
    p2: Patient  # A1
    gen: Synthetic
    users: dict[str, dict[str, str]] = field(default_factory=dict)
    seq: int = 0

    @property
    def org(self) -> int:
        return self.world.organisation.id

    # --- People -----------------------------------------------------------------------------------

    def user(
        self,
        *,
        role: str | None = None,
        permissions: list[str] | None = None,
        doctor_id: int | None = None,
        branches: list[Branch] | None = None,
    ) -> dict[str, str]:
        """Sign in a new user (default branch first in ``branches``, else A1) with a seeded role or a new
        role holding ``permissions``, optionally linked to a doctor."""
        name = f"inv.{uuid.uuid4().hex[:10]}"
        org = self.world.organisation
        held = (
            self.world.roles[role] if role else self.gen.role(org, name.replace(".", "_"), permissions or [])
        )
        made = self.gen.user(org, name, PASSWORD, roles=[held], branches=branches or [self.a1])
        if doctor_id is not None:
            made.doctor_id = doctor_id
            self.db.flush()
        sign_in_limiter.reset()  # many invented users sign in from one address in a test
        return sign_in(self.client, made.username)

    # --- Records written directly -----------------------------------------------------------------

    def new_doctor(self, name: str, branch: Branch | None = None) -> Doctor:
        """Another doctor working at ``branch`` (A1), for a user of its own (one user per doctor)."""
        return doctor(self.db, branch or self.a1, name)

    def visit(
        self,
        who: Patient,
        *,
        with_doctor: Doctor | None = None,
        branch: Branch | None = None,
        days_ago: int = 0,
    ) -> Visit:
        self.seq += 1
        row = Visit(
            organisation_id=self.org,
            branch_id=(branch or self.a1).id,
            patient_id=who.id,
            visit_number=f"OP-CN-{self.seq}",
            visited_at=datetime.now(UTC) - timedelta(days=days_ago),
            doctor_id=(with_doctor or self.d1).id,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def journey(
        self,
        who: Patient,
        *,
        with_doctor: Doctor | None = None,
        branch: Branch | None = None,
        status: str = "active",
    ) -> TreatmentJourney:
        row = TreatmentJourney(
            organisation_id=self.org,
            branch_id=(branch or self.a1).id,
            patient_id=who.id,
            treatment_category_id=self.cat.id,
            treatment_id=self.treatment.id,
            doctor_id=(with_doctor or self.d1).id,
            start_date=datetime.now(UTC).date(),
            status=status,
            origin="patient",
            closed_at=datetime.now(UTC) if status in ("completed", "discontinued") else None,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def stored(self, consultation_id: int) -> Consultation:
        self.db.expire_all()
        row = self.db.get(Consultation, consultation_id)
        assert row is not None
        return row

    # --- Routes -----------------------------------------------------------------------------------

    def start(self, visit: Visit, headers: dict[str, str] | None = None, idem: dict[str, str] | None = None):
        return self.client.post(
            CONSULTATIONS,
            json={"visit_id": visit.id},
            headers={**(headers or self.users["doctor"]), **(idem or key())},
        )

    def started(self, visit: Visit, headers: dict[str, str] | None = None) -> dict[str, Any]:
        return ok(self.start(visit, headers), 201)["consultation"]

    def get(self, consultation_id: int, headers: dict[str, str] | None = None):
        return self.client.get(f"{CONSULTATIONS}/{consultation_id}", headers=headers or self.users["doctor"])

    def post(self, path: str, body: dict[str, Any], headers: dict[str, str] | None = None):
        return self.client.post(
            f"{CONSULTATIONS}{path}", json=body, headers={**(headers or self.users["doctor"]), **key()}
        )

    def version(self, consultation_id: int) -> int:
        return self.stored(consultation_id).version

    def link(self, consultation_id: int, journey_id: int, headers: dict[str, str] | None = None, **over: Any):
        body = {"journey_id": journey_id, "version": self.version(consultation_id), **over}
        return self.post(f"/{consultation_id}/journeys", body, headers)

    def unlink(self, consultation_id: int, journey_id: int, headers: dict[str, str] | None = None):
        body = {"version": self.version(consultation_id)}
        return self.post(f"/{consultation_id}/journeys/{journey_id}/unlink", body, headers)

    def start_journey(self, consultation_id: int, headers: dict[str, str] | None = None, **over: Any):
        body = {
            "treatment_category_id": self.cat.id,
            "treatment_id": self.treatment.id,
            "start_date": datetime.now(UTC).date().isoformat(),
            "planned_sessions": 4,
            "version": self.version(consultation_id),
            **over,
        }
        return self.post(f"/{consultation_id}/journeys/start", body, headers)


def build(client: TestClient, db: Session, world: SyntheticWorld) -> Scene:
    """The scene: doctors linked to users, the seeded roles, a junior doctor and the other roles."""
    a1, a2 = world.branches
    org = world.organisation.id
    d1 = doctor(db, a1, "Dr Invented Velmira")
    d2 = doctor(db, a1, "Dr Invented Osterline")
    from app.modules.masters.models.doctors import DoctorBranch

    db.add(DoctorBranch(organisation_id=org, branch_id=a2.id, doctor_id=d1.id))
    cat = TreatmentCategory(organisation_id=org, name="Invented Clear Skin Care")
    db.add(cat)
    db.flush()
    treatment = ProcedureMaster(
        organisation_id=org,
        name="Invented Glow Peel",
        treatment_category_id=cat.id,
        clinical_type="cosmetic",
        is_clinical=True,
    )
    db.add(treatment)
    db.flush()
    scene = Scene(
        client=client,
        db=db,
        world=world,
        admin=sign_in(client, world.users["admin"].username),
        a1=a1,
        a2=a2,
        d1=d1,
        d2=d2,
        cat=cat,
        treatment=treatment,
        p1=patient(db, a1, "ZCN0001", "Invented Marisol Tenwick", "+919000081001"),
        p2=patient(db, a1, "ZCN0002", "Invented Corvin Ashdale", "+919000081002"),
        gen=Synthetic(db, seed=81),  # mobiles 9000081nnn: unique within the test
    )
    scene.users["doctor"] = scene.user(role="doctor", doctor_id=d1.id, branches=[a1, a2])
    scene.users["doctor2"] = scene.user(role="doctor", doctor_id=d2.id)
    scene.users["unlinked_doctor"] = scene.user(role="doctor")
    for role in ("reception", "pharmacist", "manager", "procedure_staff"):
        scene.users[role] = scene.user(role=role)
    return scene
