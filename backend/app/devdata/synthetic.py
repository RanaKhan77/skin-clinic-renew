"""Synthetic data generator (F-01-T10). Every value is invented; nothing comes from the current
application. Names come from Faker; mobile numbers use the 90000 prefix so they are recognisable as
test numbers.

F-06 adds patients, F-08 appointments, holidays and leave, F-10 treatment journeys, F-07 concerns, areas of
concern, a reception-intake checklist and assessments, F-09 a doctor user and consultations, F-14 pharmacy
stock (adjustment reasons, supplier invoices, a return, a payment and adjustments), F-11 bills, payments,
refunds, expenses and day closes.
"""

from dataclasses import dataclass, field
from typing import Any, Literal

from faker import Faker
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.security import hash_password
from app.modules.access.defaults import seed_roles, sync_permissions
from app.modules.access.models import AppUser, Permission, Role, RolePermission, UserBranch, UserRole
from app.modules.masters.system_values import ensure_system_values
from app.modules.org.models import Branch, Organisation

__all__ = ["Synthetic", "SyntheticWorld", "sync_permissions"]


@dataclass
class SyntheticWorld:
    organisation: Organisation
    branches: list[Branch]
    users: dict[str, AppUser] = field(default_factory=dict)
    roles: dict[str, Role] = field(default_factory=dict)


class Synthetic:
    def __init__(self, db: Session, seed: int = 1234) -> None:
        self.db = db
        self.fake = Faker("en_IN")
        self.fake.seed_instance(seed)
        self._seed = seed % 100
        self._mobile = 0

    def mobile(self) -> str:
        """90000 + two seed digits + a three-digit counter: unique per generator seed."""
        self._mobile += 1
        return f"90000{self._seed:02d}{self._mobile:03d}"

    def organisation(self, code: str) -> Organisation:
        org = Organisation(code=code, name=f"{self.fake.last_name()} Skin Studio {code}")
        self.db.add(org)
        self.db.flush()
        return org

    def branch(self, org: Organisation, code: str) -> Branch:
        branch = Branch(
            organisation_id=org.id,
            code=code,
            name=f"{self.fake.city()} Clinic {code}",
            address=self.fake.address(),
            phone=self.mobile(),
        )
        self.db.add(branch)
        self.db.flush()
        return branch

    def role(self, org: Organisation, code: str, permissions: list[str]) -> Role:
        role = Role(organisation_id=org.id, code=code, name=code.replace("_", " ").title())
        self.db.add(role)
        self.db.flush()
        perm_ids = {p.code: p.id for p in self.db.query(Permission).filter(Permission.code.in_(permissions))}
        for code_ in permissions:
            self.db.add(
                RolePermission(organisation_id=org.id, role_id=role.id, permission_id=perm_ids[code_])
            )
        self.db.flush()
        return role

    def grant(self, role: Role, permissions: list[str]) -> None:
        """Give ``role`` each of ``permissions`` it does not hold yet."""
        held = set(
            self.db.scalars(
                select(Permission.code)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .where(RolePermission.role_id == role.id)
            )
        )
        perm_ids = {p.code: p.id for p in self.db.query(Permission).filter(Permission.code.in_(permissions))}
        for code in permissions:
            if code not in held:
                self.db.add(
                    RolePermission(
                        organisation_id=role.organisation_id, role_id=role.id, permission_id=perm_ids[code]
                    )
                )
        self.db.flush()

    def user(
        self,
        org: Organisation,
        username: str,
        password: str,
        *,
        roles: list[Role],
        branches: list[Branch],
        all_branches: bool = False,
    ) -> AppUser:
        user = AppUser(
            organisation_id=org.id,
            username=username,
            full_name=self.fake.name(),
            mobile=self.mobile(),
            password_hash=hash_password(password),
            all_branches=all_branches,
        )
        self.db.add(user)
        self.db.flush()
        for role in roles:
            self.db.add(UserRole(organisation_id=org.id, user_id=user.id, role_id=role.id))
        for i, branch in enumerate(branches):
            self.db.add(
                UserBranch(organisation_id=org.id, user_id=user.id, branch_id=branch.id, is_default=i == 0)
            )
        self.db.flush()
        return user

    def world(self, org_code: str, *, password: str, branch_count: int = 2) -> SyntheticWorld:
        """An organisation with branches, the six seeded roles, the locked master values, an admin
        (every permission, all branches) and a front-desk user per branch."""
        sync_permissions(self.db)
        org = self.organisation(org_code)
        branches = [self.branch(org, f"{org_code}{i + 1}") for i in range(branch_count)]
        # The six seeded roles with their defaults, as a new organisation gets them (F-02-T03).
        roles: dict[str, Role] = dict(seed_roles(self.db, org.id))
        ensure_system_values(self.db, org.id)  # the locked master values (F-04)
        admin_role = roles["admin"]
        # Tests of any feature act as an administrator who holds every permission.
        self.grant(admin_role, list(PERMISSIONS))
        roles["front_desk"] = self.role(org, "front_desk", [])
        world = SyntheticWorld(org, branches, roles=roles)
        world.users["admin"] = self.user(
            org,
            f"{org_code.lower()}.admin",
            password,
            roles=[admin_role],
            branches=branches,
            all_branches=True,
        )
        for b in branches:
            world.users[f"desk_{b.code}"] = self.user(
                org, f"{b.code.lower()}.desk", password, roles=[roles["front_desk"]], branches=[b]
            )
        return world

    def masters(self, world: SyntheticWorld) -> dict[str, list[dict[str, Any]]]:
        """Invented masters for development and tests (F-04; tech spec #25 material scope): a few
        rows of the main lists, a medicine, a supplier, a doctor working at the first branch with a
        weekly timing, and a treatment with a rate from today. Created through the masters services
        as the organisation's administrator, so every rule and the audit apply. Returns the rows
        made, by master key."""
        from datetime import time

        from app.core.request_context import Actor
        from app.modules.masters import doctors, service, treatments
        from app.modules.masters.billing import local_today

        org = world.organisation
        actor = Actor(
            user_id=world.users["admin"].id,
            organisation_id=org.id,
            branch_ids=frozenset(b.id for b in world.branches),
            all_branches=True,
            permissions=frozenset(PERMISSIONS),
        )
        made: dict[str, list[dict[str, Any]]] = {}

        def add(key: str, values: dict[str, Any]) -> dict[str, Any]:
            row = service.create(self.db, actor, key, values)
            made.setdefault(key, []).append(row)
            return row

        for key, names in (
            ("genders", ("Invented Gender A", "Invented Gender B")),
            ("payment-modes", ("Invented Card",)),
            ("appointment-types", ("Invented Review",)),
            ("enquiry-sources", ("Invented Flyer",)),
            ("item-categories", ("Invented Creams",)),
            # F-07-T1: no starting list is seeded (decision 7); development data invents its own.
            ("concerns", ("Invented Breakouts", "Invented Dull Skin", "Invented Hair Thinning")),
            ("areas-of-concern", ("Invented Face", "Invented Scalp", "Invented Hands")),
        ):
            for name in names:
                add(key, {"name": name})
        gst = add("gst-rates", {"name": "12%", "percent": "12"})
        tax = add(
            "tax-rates", {"name": "Invented Medical", "cgst_pct": "6", "sgst_pct": "6", "igst_pct": "12"}
        )
        unit = add("units", {"name": "Invented Tube"})
        country = add("countries", {"name": "Invented Country"})
        state = add("states", {"name": "Invented State"})
        add(
            "medicines",
            {
                "name": "Invented Calm Cream",
                "kind": "medicine",
                "schedule": "none",
                "item_category_id": made["item-categories"][0]["id"],
                "sale_unit_id": unit["id"],
                "gst_rate_id": gst["id"],
            },
        )
        add(
            "suppliers",
            {
                "name": "Invented Supplies",
                "code": "ISUP1",
                "state_id": state["id"],
                "country_id": country["id"],
            },
        )
        branch = world.branches[0]
        doctor = add("doctors", {"name": "Dr Invented Demo"})
        linked = doctors.replace_branches(
            self.db, actor, doctor["id"], [branch.id], version=doctor["version"]
        )
        doctors.replace_schedule(
            self.db,
            actor,
            doctor["id"],
            branch.id,
            [doctors.TimingRow(weekday=0, start_time=time(9), end_time=time(13), slot_minutes=15)],
            version=linked["version"],
        )
        category = add("treatment-categories", {"name": "Invented Facials"})
        treatment = add(
            "treatments",
            {
                "name": "Invented Glow Facial",
                "treatment_category_id": category["id"],
                "clinical_type": "cosmetic",
                "tax_rate_id": tax["id"],
                "hsn_sac": "999722",
            },
        )
        treatments.add_rate(self.db, actor, treatment["id"], "1500.00", local_today(self.db, org.id))
        self.db.flush()
        return made

    def patients(self, world: SyntheticWorld, *, count: int = 12) -> list[Any]:
        """Invented patients of the first branch, each with one or two past visits to the first
        doctor working there (F-06-T1; run after ``masters``). Patient numbers come from the
        branch's patient series, the visit numbers from its OP number series (F-06-T2).
        Returns the patients made."""
        from datetime import UTC, datetime, timedelta

        from app.modules.masters.models.doctors import Doctor, DoctorBranch
        from app.modules.masters.models.lists import AppointmentType, Gender
        from app.modules.patients.models import Patient, Visit
        from app.modules.settings.numbering import next_number

        org = world.organisation
        branch = world.branches[0]
        genders = self.db.scalars(
            select(Gender.id)
            .where(Gender.organisation_id == org.id, Gender.is_active.is_(True))
            .order_by(Gender.id)
        ).all()
        doctor = self.db.scalars(
            select(Doctor)
            .join(DoctorBranch, DoctorBranch.doctor_id == Doctor.id)
            .where(DoctorBranch.branch_id == branch.id, DoctorBranch.is_active.is_(True))
            .order_by(Doctor.id)
        ).first()
        consultation = self.db.scalar(
            select(AppointmentType.id).where(
                AppointmentType.organisation_id == org.id, AppointmentType.system_code == "consultation"
            )
        )
        now = datetime.now(UTC)
        made: list[Any] = []
        for i in range(count):
            estimated = i % 3 == 0
            born = self.fake.date_of_birth(minimum_age=18, maximum_age=70)
            patient = Patient(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_number=next_number(
                    self.db, organisation_id=org.id, branch_id=branch.id, key="patient"
                ),
                full_name=f"Invented {self.fake.first_name()} {self.fake.last_name()}",
                mobile="+91" + self.mobile(),
                date_of_birth=born.replace(month=1, day=1) if estimated else born,
                dob_is_estimated=estimated,
                gender_id=genders[i % len(genders)] if genders else None,
                address=f"Invented Street {i + 1}",
                registered_at=now - timedelta(days=7 * (count - i)),
            )
            self.db.add(patient)
            self.db.flush()
            made.append(patient)
            if doctor is None:
                continue
            for back in range(1 + i % 2):
                self.db.add(
                    Visit(
                        organisation_id=org.id,
                        branch_id=branch.id,
                        patient_id=patient.id,
                        visit_number=next_number(
                            self.db, organisation_id=org.id, branch_id=branch.id, key="visit"
                        ),
                        visited_at=now - timedelta(days=3 * (count - i) + 30 * back),
                        doctor_id=doctor.id,
                        department_id=doctor.department_id,
                        appointment_type_id=consultation,
                    )
                )
        self.db.flush()
        return made

    def appointments(self, world: SyntheticWorld) -> dict[str, list[Any]]:
        """Invented appointments of the first doctor at the first branch on the next two days that
        doctor works there (F-08-T1; run after ``masters`` and ``patients``): booked slots, one
        cancelled, a part-day leave over a booked slot and a clinic holiday over the second day, so
        the day view and Needs attention have something to show. Booking is F-08-T2's: the rows are
        written directly, each with its ``booked`` event. Returns the rows made, by kind."""
        from datetime import UTC, datetime, timedelta
        from zoneinfo import ZoneInfo

        from app.modules.appointments import rules
        from app.modules.appointments.models import (
            Appointment,
            AppointmentStatusEvent,
            DoctorLeave,
            Holiday,
        )
        from app.modules.masters.models.doctors import Doctor, DoctorBranch, DoctorSchedule
        from app.modules.masters.models.lists import AppointmentType
        from app.modules.patients.models import Patient
        from app.modules.settings.service import get_setting

        org = world.organisation
        branch = world.branches[0]
        made: dict[str, list[Any]] = {"appointments": [], "holidays": [], "leave": []}
        doctor = self.db.scalars(
            select(Doctor)
            .join(DoctorBranch, DoctorBranch.doctor_id == Doctor.id)
            .where(DoctorBranch.branch_id == branch.id, DoctorBranch.is_active.is_(True))
            .order_by(Doctor.id)
        ).first()
        patients = self.db.scalars(
            select(Patient)
            .where(Patient.branch_id == branch.id, Patient.closed_into_id.is_(None))
            .order_by(Patient.id)
        ).all()
        type_id = self.db.scalar(
            select(AppointmentType.id).where(
                AppointmentType.organisation_id == org.id, AppointmentType.system_code == "consultation"
            )
        )
        if doctor is None or not patients or type_id is None:
            return made
        timings = self.db.scalars(
            select(DoctorSchedule).where(
                DoctorSchedule.doctor_id == doctor.id,
                DoctorSchedule.branch_id == branch.id,
                DoctorSchedule.is_active.is_(True),
            )
        ).all()
        minutes = int(get_setting("appointments.slot_minutes", organisation_id=org.id, db=self.db))
        zone = branch.time_zone
        today = datetime.now(UTC).astimezone(ZoneInfo(zone)).date()
        days = []
        for ahead in range(1, 29):
            day = today + timedelta(days=ahead)
            slots = rules.slots_for(timings, day, minutes, doctor_minutes=doctor.slot_minutes)
            if len(slots) >= 4:
                days.append((day, slots))
            if len(days) == 2:
                break
        admin = world.users["admin"].id
        plan = [(0, 0, "scheduled"), (0, 1, "scheduled"), (0, 2, "scheduled"), (0, 3, "cancelled"),
                (1, 0, "scheduled"), (1, 1, "scheduled")]  # fmt: skip
        for n, (which, index, status) in enumerate(plan):
            if which >= len(days):
                continue
            day, slots = days[which]
            slot = slots[index]
            starts = rules.moment(day, slot.start, zone)
            row = Appointment(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_id=patients[n % len(patients)].id,
                doctor_id=doctor.id,
                appointment_type_id=type_id,
                local_date=day,
                starts_at=starts,
                ends_at=starts + timedelta(minutes=slot.minutes),
                status=status,
                source=("phone", "walk_in", "website", "whatsapp", "other")[n % 5],
                note="Invented note" if n == 0 else None,
            )
            self.db.add(row)
            self.db.flush()
            now = datetime.now(UTC)
            self.db.add(
                AppointmentStatusEvent(
                    organisation_id=org.id, branch_id=branch.id, appointment_id=row.id, kind="booked",
                    at=now, user_id=admin, to_starts_at=starts, to_doctor_id=doctor.id,
                )
            )  # fmt: skip
            if status == "cancelled":
                self.db.add(
                    AppointmentStatusEvent(
                        organisation_id=org.id, branch_id=branch.id, appointment_id=row.id,
                        kind="cancelled", at=now, user_id=admin, reason="Invented reason",
                    )
                )  # fmt: skip
            made["appointments"].append(row)
        if days:
            day, slots = days[0]
            leave = DoctorLeave(
                organisation_id=org.id, branch_id=branch.id, doctor_id=doctor.id, date_from=day,
                date_to=day, from_time=slots[2].start, to_time=slots[2].end, reason="Invented errand",
            )  # fmt: skip
            self.db.add(leave)
            made["leave"].append(leave)
        if len(days) > 1:
            holiday = Holiday(
                organisation_id=org.id, branch_id=branch.id, holiday_date=days[1][0],
                name="Invented Clinic Holiday",
            )  # fmt: skip
            self.db.add(holiday)
            made["holidays"].append(holiday)
        self.db.flush()
        return made

    def journeys(self, world: SyntheticWorld) -> dict[str, list[Any]]:
        """Invented treatment journeys (F-10-T1; run after ``masters`` and ``patients``): two invented
        appointment types with the journey flags set (a follow-up that needs a journey, and a session
        that also counts as a session), and journeys of the first patients of the first branch with
        the first doctor there: two Active journeys of one patient, one On hold, and one Completed with
        its outcome. Written through the journeys service as the administrator, so every rule, event
        and audit row apply. Returns the rows made, by kind."""
        from datetime import timedelta

        from app.core.request_context import Actor
        from app.modules.journeys import service as journeys
        from app.modules.journeys.models import TreatmentJourney
        from app.modules.journeys.schemas import CloseIn, NoteIn, StartIn, VersionIn
        from app.modules.masters import service as masters
        from app.modules.masters.models.doctors import Doctor, DoctorBranch
        from app.modules.masters.models.treatments import ProcedureMaster
        from app.modules.patients.models import Patient
        from app.modules.patients.service import branch_today

        org = world.organisation
        branch = world.branches[0]
        actor = Actor(
            user_id=world.users["admin"].id,
            organisation_id=org.id,
            branch_ids=frozenset(b.id for b in world.branches),
            all_branches=True,
            active_branch_id=branch.id,
            permissions=frozenset(PERMISSIONS),
        )
        made: dict[str, list[Any]] = {"types": [], "journeys": []}
        for values in (
            {"name": "Invented Follow-up", "needs_journey": True},
            {"name": "Invented Treatment Session", "needs_journey": True, "counts_as_session": True},
        ):
            made["types"].append(masters.create(self.db, actor, "appointment-types", values))
        doctor = self.db.scalars(
            select(Doctor)
            .join(DoctorBranch, DoctorBranch.doctor_id == Doctor.id)
            .where(DoctorBranch.branch_id == branch.id, DoctorBranch.is_active.is_(True))
            .order_by(Doctor.id)
        ).first()
        treatment = self.db.scalars(
            select(ProcedureMaster)
            .where(
                ProcedureMaster.organisation_id == org.id,
                ProcedureMaster.is_active.is_(True),
                ProcedureMaster.is_clinical.is_(True),
                ProcedureMaster.treatment_category_id.isnot(None),
            )
            .order_by(ProcedureMaster.id)
        ).first()
        people = self.db.scalars(
            select(Patient)
            .where(
                Patient.branch_id == branch.id, Patient.closed_into_id.is_(None), Patient.is_active.is_(True)
            )
            .order_by(Patient.id)
            .limit(3)
        ).all()
        if doctor is None or treatment is None or treatment.treatment_category_id is None or not people:
            return made
        started = branch_today(self.db, org.id, branch.id) - timedelta(days=30)
        plan = [(0, None), (0, None), (1, "hold"), (2, "complete")]
        for index, action in plan:
            if index >= len(people):
                continue
            answer = journeys.start(
                self.db,
                actor,
                StartIn(
                    patient_id=people[index].id,
                    treatment_category_id=treatment.treatment_category_id,
                    treatment_id=treatment.id,
                    doctor_id=doctor.id,
                    start_date=started,
                    planned_sessions=6,
                ),
            )
            journey_id = answer["journey"]["id"]
            journeys.add_note(self.db, actor, journey_id, NoteIn(text="Invented note: plan explained"))
            if action == "hold":
                journeys.change_status(
                    self.db, actor, journey_id, "hold", VersionIn(version=answer["journey"]["version"])
                )
            elif action == "complete":
                body = CloseIn(
                    notes="Invented outcome: course finished", version=answer["journey"]["version"]
                )
                journeys.change_status(self.db, actor, journey_id, "complete", body)
            row = self.db.get(TreatmentJourney, journey_id)
            made["journeys"].append(row)
        self.db.flush()
        return made

    def checklists(self, world: SyntheticWorld) -> dict[str, Any]:
        """An invented reception-intake checklist (F-07-T1): a template whose version 1 holds a question
        of each kind, the choice ones with options, so it can be filled. Written through the checklists
        service as the administrator, so every rule and the audit apply. Returns the service's answer
        for the template."""
        from app.core.request_context import Actor
        from app.modules.checklists import rules, service
        from app.modules.checklists.schemas import CreateIn, SaveIn

        org = world.organisation
        actor = Actor(
            user_id=world.users["admin"].id,
            organisation_id=org.id,
            branch_ids=frozenset(b.id for b in world.branches),
            all_branches=True,
            permissions=frozenset(PERMISSIONS),
        )
        made = service.create(
            self.db, actor, CreateIn(name="Invented Reception Intake", use=rules.RECEPTION_INTAKE)
        )
        questions = [
            {"text": "Invented: skin type", "kind": rules.SINGLE_CHOICE, "required": True,
             "options": [{"label": "Invented Dry"}, {"label": "Invented Oily"}, {"label": "Invented Mixed"}]},
            {"text": "Invented: conditions in the past", "kind": rules.MULTIPLE_CHOICE,
             "options": [{"label": "Invented Eczema"}, {"label": "Invented Asthma"}]},
            {"text": "Invented: known allergies", "kind": rules.FREE_TEXT},
            {"text": "Invented: taking any medicines", "kind": rules.YES_NO, "required": True},
        ]  # fmt: skip
        body = SaveIn.model_validate({"version": made["current"]["version"], "questions": questions})
        service.save_current(self.db, actor, made["template"]["id"], body)
        self.db.flush()
        return made

    def assessments(self, world: SyntheticWorld) -> dict[str, list[Any]]:
        """Invented initial assessments (F-07-T2; run after ``masters``, ``checklists`` and ``patients``):
        the first two patients of the first branch get a visit today; the first is assessed and then
        updated (version 2), the second is assessed once. Written through the assessments service as the
        administrator, so every rule and the audit apply. Returns the visits and assessments made."""
        from datetime import UTC, datetime

        from app.core.request_context import Actor
        from app.modules.assessments import service as assessments
        from app.modules.assessments.schemas import FillIn, UpdateIn
        from app.modules.checklists import rules as checklist_rules
        from app.modules.checklists.service import current_version
        from app.modules.masters.models.clinical import AreaOfConcern, Concern
        from app.modules.masters.models.doctors import Doctor, DoctorBranch
        from app.modules.masters.models.treatments import TreatmentCategory
        from app.modules.patients.models import Patient, Visit
        from app.modules.settings.numbering import next_number

        org = world.organisation
        branch = world.branches[0]
        actor = Actor(
            user_id=world.users["admin"].id,
            organisation_id=org.id,
            branch_ids=frozenset(b.id for b in world.branches),
            all_branches=True,
            active_branch_id=branch.id,
            permissions=frozenset(PERMISSIONS),
        )
        made: dict[str, list[Any]] = {"visits": [], "assessments": []}
        version = current_version(self.db, org.id, checklist_rules.RECEPTION_INTAKE)

        def first(model: Any, count: int = 1) -> list[int]:
            return list(
                self.db.scalars(
                    select(model.id)
                    .where(model.organisation_id == org.id, model.is_active.is_(True))
                    .order_by(model.id)
                    .limit(count)
                )
            )

        concerns, areas, categories = first(Concern, 2), first(AreaOfConcern), first(TreatmentCategory)
        doctor = self.db.scalars(
            select(Doctor)
            .join(DoctorBranch, DoctorBranch.doctor_id == Doctor.id)
            .where(DoctorBranch.branch_id == branch.id, DoctorBranch.is_active.is_(True))
            .order_by(Doctor.id)
        ).first()
        people = self.db.scalars(
            select(Patient)
            .where(
                Patient.branch_id == branch.id, Patient.closed_into_id.is_(None), Patient.is_active.is_(True)
            )
            .order_by(Patient.id)
            .limit(2)
        ).all()
        if version is None or doctor is None or len(concerns) < 2 or not people:
            return made
        answers: list[dict[str, Any]] = []
        for q in assessments.questions_of(self.db, version.id):
            if not q.is_active:
                continue
            if q.kind == checklist_rules.FREE_TEXT:
                answers.append({"question_id": q.id, "text_value": "Invented: none known"})
            elif q.kind == checklist_rules.YES_NO:
                answers.append({"question_id": q.id, "yes_no": False})
            elif active := [o.id for o in q.options if o.is_active]:
                answers.append({"question_id": q.id, "option_ids": active[:1]})
        content = {
            "primary_concern_id": concerns[0],
            "secondary_concern_ids": concerns[1:],
            "treatment_interest_ids": categories,
            "area_ids": areas,
            "observations": "Invented observation: arrived on time",
            "answers": answers,
        }
        for index, person in enumerate(people):
            visit = Visit(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_id=person.id,
                visit_number=next_number(self.db, organisation_id=org.id, branch_id=branch.id, key="visit"),
                visited_at=datetime.now(UTC),
                doctor_id=doctor.id,
                department_id=doctor.department_id,
            )
            self.db.add(visit)
            self.db.flush()
            made["visits"].append(visit)
            body = FillIn.model_validate(
                {**content, "visit_id": visit.id, "template_version_id": version.id,
                 "template_version": version.version}
            )  # fmt: skip
            answer = assessments.fill(self.db, actor, body)["assessment"]
            if index == 0:
                update = UpdateIn.model_validate(
                    {**content, "observations": "Invented observation: reviewed by the doctor",
                     "version": answer["version"]}
                )  # fmt: skip
                answer = assessments.add_version(self.db, actor, answer["id"], update)["assessment"]
            made["assessments"].append(answer)
        self.db.flush()
        return made

    def pharmacy(self, world: SyntheticWorld) -> dict[str, list[Any]]:
        """Invented pharmacy stock at the first branch (F-14-T5; run after ``masters``): an invented
        consumable, reorder levels, Stock adjustment reasons (in, out, both), two supplier invoices (one
        with a near-expiry batch), an expired batch brought in by an adjustment, a return to the
        supplier, a part payment and adjustments, one using up a consumable. Written through the
        pharmacy services as the administrator, so every rule, the stock writer and the audit apply.
        The branch gets the supplier's state when it has none, so the GST split can be decided.
        Returns the records made."""
        from datetime import timedelta
        from decimal import Decimal

        from app.core.request_context import Actor
        from app.modules.masters import service
        from app.modules.masters.models.lists import PaymentMode
        from app.modules.masters.models.pharmacy import Medicine, Supplier
        from app.modules.patients.service import branch_today
        from app.modules.pharmacy import adjustments, payments, purchases, returns, stock
        from app.modules.pharmacy.adjustment_schemas import AdjustmentIn
        from app.modules.pharmacy.models import MedicineBatch
        from app.modules.pharmacy.payment_schemas import AllocationIn, PaymentIn
        from app.modules.pharmacy.purchase_schemas import PurchaseIn, PurchaseLineIn
        from app.modules.pharmacy.return_schemas import ReturnIn

        org = world.organisation
        branch = world.branches[0]
        actor = Actor(
            user_id=world.users["admin"].id,
            organisation_id=org.id,
            branch_ids=frozenset(b.id for b in world.branches),
            all_branches=True,
            active_branch_id=branch.id,
            permissions=frozenset(PERMISSIONS),
        )
        made: dict[str, list[Any]] = {"invoices": [], "returns": [], "payments": [], "adjustments": []}
        supplier = self.db.scalars(
            select(Supplier)
            .where(
                Supplier.organisation_id == org.id,
                Supplier.is_active.is_(True),
                Supplier.state_id.is_not(None),
            )
            .order_by(Supplier.id)
        ).first()
        cream = self.db.scalars(
            select(Medicine)
            .where(
                Medicine.organisation_id == org.id,
                Medicine.kind == "medicine",
                Medicine.is_active.is_(True),
                Medicine.gst_rate_id.is_not(None),
            )
            .order_by(Medicine.id)
        ).first()
        mode = self.db.scalars(
            select(PaymentMode)
            .where(PaymentMode.organisation_id == org.id, PaymentMode.is_active.is_(True))
            .order_by(PaymentMode.id)
        ).first()
        if supplier is None or cream is None or mode is None:
            return made
        if branch.state_id is None:
            branch.state_id = supplier.state_id
        gloves = service.create(
            self.db, actor, "medicines",
            {"name": "Invented Exam Gloves", "kind": "consumable", "schedule": "none",
             "gst_rate_id": cream.gst_rate_id, "reorder_level": "20"},
        )  # fmt: skip
        cream.reorder_level = Decimal(50)
        reasons = {
            direction: service.create(
                self.db, actor, "stock-adjustment-reasons", {"name": name, "direction": direction}
            )
            for direction, name in (
                ("out", "Invented used in clinic"),
                ("in", "Invented found in count"),
                ("both", "Invented count correction"),
            )
        }
        today = branch_today(self.db, org.id, branch.id)

        def line(medicine_id: int, batch: str, days: int, qty: str, rate: str, mrp: str) -> PurchaseLineIn:
            return PurchaseLineIn(
                medicine_id=medicine_id, batch_number=batch, expiry=today + timedelta(days=days),
                quantity=Decimal(qty), free_quantity=Decimal(0), rate=Decimal(rate), mrp=Decimal(mrp),
            )  # fmt: skip

        for number, lines in (
            ("INV-SYN-0001", [line(cream.id, "INV-CC-01", 400, "40", "32.00", "55.00"),
                              line(gloves["id"], "INV-GL-01", 300, "100", "2.50", "4.00")]),
            ("INV-SYN-0002", [line(cream.id, "INV-CC-02", 30, "6", "30.00", "55.00")]),  # near expiry
        ):  # fmt: skip
            body = PurchaseIn(supplier_id=supplier.id, invoice_number=number, invoice_date=today, lines=lines)
            made["invoices"].append(purchases.save(self.db, actor, body)["invoice"])
        first = made["invoices"][0]
        cream_line, gloves_line = first["lines"]
        batch_version = self.db.get(MedicineBatch, cream_line["medicine_batch_id"])
        assert batch_version is not None
        made["returns"].append(
            returns.record(
                self.db, actor,
                ReturnIn(invoice_line_id=cream_line["id"], quantity=Decimal(2),
                         reason="Invented: damaged in transit", batch_version=batch_version.version),
            )["return"]
        )  # fmt: skip
        made["payments"].append(
            payments.record(
                self.db, actor,
                PaymentIn(supplier_id=supplier.id, paid_on=today, payment_mode_id=mode.id,
                          reference="INV-SYN-PAY-1", amount=Decimal("1000.00"),
                          allocations=[AllocationIn(invoice_id=first["id"], amount=Decimal("1000.00"))]),
            )["payment"]
        )  # fmt: skip
        # An expired batch: purchases refuse a passed expiry, so it comes in through a count adjustment.
        expired = stock.find_or_create_batch(
            self.db, actor, branch_id=branch.id, medicine_id=cream.id, batch_number="INV-CC-00",
            expiry=today - timedelta(days=10), purchase_rate=Decimal("28.00"), mrp=Decimal("50.00"),
            lock=False,
        )  # fmt: skip
        moves: tuple[tuple[int, Literal["in", "out"], str, dict[str, Any]], ...] = (
            (gloves_line["medicine_batch_id"], "out", "10", reasons["out"]),
            (cream_line["medicine_batch_id"], "out", "1", reasons["both"]),
            (expired.id, "in", "3", reasons["in"]),
        )
        for batch_id, direction, qty, reason in moves:
            row = self.db.get(MedicineBatch, batch_id)
            assert row is not None
            change = AdjustmentIn(
                batch_id=batch_id, direction=direction, quantity=Decimal(qty), reason_id=reason["id"],
                note="Invented note", version=row.version,
            )  # fmt: skip
            made["adjustments"].append(adjustments.adjust(self.db, actor, change))
        self.db.flush()
        return made

    def consultations(self, world: SyntheticWorld, *, password: str) -> dict[str, Any]:
        """Invented consultations (F-09-T5; run after ``masters``, ``patients``, ``journeys`` and
        ``assessments``): invented diagnosis keywords, a clinical field and an investigation; a doctor user
        (role Doctor) linked to the first doctor of the first branch; on that doctor's visits of today, a
        consultation submitted with a linked Active journey (started from the consultation when the patient
        has none), items tagged to it and typed notes, and a second one left as a draft. Written through
        the consultation services as that doctor, so every rule, version and audit row apply. Returns the
        consultations made and the doctor user."""
        from datetime import UTC, datetime
        from zoneinfo import ZoneInfo

        from app.core.request_context import Actor
        from app.modules.consultations import lifecycle, notes, service
        from app.modules.consultations.schemas import LinkIn, SaveIn, StartIn, StartJourneyIn, VersionIn
        from app.modules.journeys import rules as journey_rules
        from app.modules.journeys.models import TreatmentJourney
        from app.modules.masters import service as masters
        from app.modules.masters.models.doctors import Doctor, DoctorBranch
        from app.modules.masters.models.pharmacy import Medicine
        from app.modules.masters.models.treatments import ProcedureMaster
        from app.modules.patients.models import Patient, Visit
        from app.modules.patients.service import branch_today, branch_zone

        org = world.organisation
        branch = world.branches[0]
        made: dict[str, Any] = {"consultations": [], "doctor_user": None}
        admin = Actor(
            user_id=world.users["admin"].id,
            organisation_id=org.id,
            branch_ids=frozenset(b.id for b in world.branches),
            all_branches=True,
            active_branch_id=branch.id,
            permissions=frozenset(PERMISSIONS),
        )
        keywords = [
            masters.create(self.db, admin, "diagnosis-keywords", {"name": name})
            for name in ("Invented Acne Spots", "Invented Hair Fall")
        ]
        field = masters.create(
            self.db,
            admin,
            "clinical-fields",
            {"label": "Invented Weight", "unit": "kg", "field_type": "number"},
        )
        investigation = masters.create(self.db, admin, "investigations", {"name": "Invented Skin Swab"})
        doctor = self.db.scalars(
            select(Doctor)
            .join(DoctorBranch, DoctorBranch.doctor_id == Doctor.id)
            .where(DoctorBranch.branch_id == branch.id, DoctorBranch.is_active.is_(True))
            .order_by(Doctor.id)
        ).first()
        if doctor is None:
            return made
        user = self.user(
            org, f"{org.code.lower()}.doctor", password, roles=[world.roles["doctor"]], branches=[branch]
        )
        user.doctor_id = doctor.id
        self.db.flush()
        world.users["doctor"] = user
        made["doctor_user"] = user
        actor = Actor(
            user_id=user.id,
            organisation_id=org.id,
            branch_ids=frozenset({branch.id}),
            all_branches=False,
            active_branch_id=branch.id,
            permissions=frozenset(PERMISSIONS),
        )
        zone = ZoneInfo(branch_zone(self.db, org.id, branch.id))
        today = branch_today(self.db, org.id, branch.id)
        visits = [
            v
            for v in self.db.scalars(
                select(Visit)
                .join(Patient, Patient.id == Visit.patient_id)
                .where(
                    Visit.branch_id == branch.id,
                    Visit.doctor_id == doctor.id,
                    Visit.is_active.is_(True),
                    Patient.is_active.is_(True),
                    Patient.closed_into_id.is_(None),
                )
                .order_by(Visit.id)
            )
            if v.visited_at.astimezone(zone).date() == today and v.visited_at <= datetime.now(UTC)
        ][:2]
        procedure = self.db.scalars(
            select(ProcedureMaster)
            .where(ProcedureMaster.organisation_id == org.id, ProcedureMaster.is_active.is_(True))
            .order_by(ProcedureMaster.id)
        ).first()
        medicine = self.db.scalars(
            select(Medicine)
            .where(Medicine.organisation_id == org.id, Medicine.is_active.is_(True))
            .order_by(Medicine.id)
        ).first()
        for index, visit in enumerate(visits):
            row = service.start(self.db, actor, StartIn(visit_id=visit.id))["consultation"]
            cid = row["id"]
            notes.save(self.db, actor, cid, "complaints",
                       notes.NoteIn(text="Invented complaint: spots on the cheeks", based_on=0))  # fmt: skip
            if index > 0:  # left as a draft: in consultation
                made["consultations"].append({"id": cid, "status": row["status"]})
                continue
            journey_id = self.db.scalar(
                select(TreatmentJourney.id)
                .where(
                    TreatmentJourney.patient_id == visit.patient_id,
                    TreatmentJourney.branch_id == branch.id,
                    TreatmentJourney.status == journey_rules.ACTIVE,
                    TreatmentJourney.is_active.is_(True),
                )
                .order_by(TreatmentJourney.id)
            )
            version = row["version"]
            if journey_id is not None:
                version = service.link(self.db, actor, cid, LinkIn(journey_id=journey_id, version=version))[
                    "consultation"
                ]["version"]
            elif procedure is not None and procedure.treatment_category_id is not None:
                started = service.start_journey(
                    self.db, actor, cid,
                    StartJourneyIn(treatment_category_id=procedure.treatment_category_id,
                                   treatment_id=procedure.id, start_date=today, planned_sessions=4,
                                   version=version),
                )  # fmt: skip
                journey_id, version = started["journey"]["id"], started["consultation"]["version"]
            else:
                made["consultations"].append({"id": cid, "status": row["status"]})
                continue
            content: dict[str, Any] = {
                "version": version,
                "vitals": [{"clinical_field_id": field["id"], "value_number": "64.5"}],
                "diagnoses": [{"diagnosis_keyword_id": keywords[0]["id"], "journey_id": journey_id}],
                "investigations": [{"investigation_id": investigation["id"], "journey_id": journey_id}],
                "follow_up": {"kind": "interval", "interval_count": 4, "interval_unit": "weeks",
                              "journey_id": journey_id},
                "billing_comment": "Invented: collect the first session fee",
                "allergies": "Invented: none known",
            }  # fmt: skip
            if procedure is not None:
                content["procedures"] = [{"procedure_master_id": procedure.id, "journey_id": journey_id,
                                          "instructions": "Invented: avoid the sun for a week"}]  # fmt: skip
            if medicine is not None:
                line = {"medicine_id": medicine.id, "journey_id": journey_id, "days": 14}
                content["prescription"] = {"text": "Invented: use the cream at night", "lines": [line]}
            version = service.save(self.db, actor, cid, SaveIn.model_validate(content))["version"]
            notes.save(self.db, actor, cid, "findings",
                       notes.NoteIn(text="Invented finding: mild comedones", based_on=0))  # fmt: skip
            notes.save(self.db, actor, cid, "treatment_advised",
                       notes.NoteIn(text="Invented advice: a course of four peels", based_on=0))  # fmt: skip
            answer = lifecycle.submit(self.db, actor, cid, VersionIn(version=version))
            made["consultations"].append({"id": cid, "status": answer["status"]})
        self.db.flush()
        return made

    def followups(self, world: SyntheticWorld) -> list[int]:
        """Invented follow-ups added by hand (F-16; run after ``patients`` and ``journeys``): one due
        tomorrow and one overdue, on the patient's Active journey where there is one, and a call on the
        overdue one, so the lists can be seen with data. Returns their ids."""
        from datetime import UTC, datetime, timedelta

        from app.modules.consultations.models import FollowUp
        from app.modules.followups.models import FollowUpCall
        from app.modules.followups.statuses import MANUAL, OPEN
        from app.modules.journeys.models import TreatmentJourney
        from app.modules.masters.models.lists import CallOutcome
        from app.modules.patients.models import Patient
        from app.modules.patients.service import branch_today

        org, branch = world.organisation.id, world.branches[0]
        today = branch_today(self.db, org, branch.id)
        people = self.db.scalars(
            select(Patient).where(Patient.branch_id == branch.id).order_by(Patient.id).limit(2)
        ).all()
        rows = []
        for person, days, purpose in zip(
            people, (1, -12), ("Invented: review the peel", "Invented: call about the next session"),
            strict=False,
        ):  # fmt: skip
            journey_id = self.db.scalar(
                select(TreatmentJourney.id)
                .where(TreatmentJourney.patient_id == person.id, TreatmentJourney.status == "active")
                .limit(1)
            )
            due = today + timedelta(days=days)
            rows.append(
                FollowUp(
                    organisation_id=org, branch_id=branch.id, patient_id=person.id, source=MANUAL,
                    purpose=purpose, kind="date", due_on=due, journey_id=journey_id, state=OPEN,
                    list_due_on=due, list_journey_id=journey_id,
                )
            )  # fmt: skip
        self.db.add_all(rows)
        self.db.flush()
        outcome_id = self.db.scalar(
            select(CallOutcome.id)
            .where(CallOutcome.organisation_id == org)
            .order_by(CallOutcome.sort_order)
            .limit(1)
        )
        if rows and outcome_id is not None:
            self.db.add(
                FollowUpCall(
                    organisation_id=org, branch_id=branch.id, follow_up_id=rows[-1].id, outcome_id=outcome_id,
                    next_call_on=today + timedelta(days=2), called_at=datetime.now(UTC),
                )
            )  # fmt: skip
            self.db.flush()
        return [r.id for r in rows]

    def billing(self, world: SyntheticWorld) -> dict[str, list[Any]]:
        """Invented billing (F-11-T6; run after ``masters``, ``patients``, ``journeys`` and ``consultations``)
        at the first branch: consultation and procedure bills on visits of today, one of each status; a
        payment in two modes over two bills, money on account and a refund; an expense of today and one of
        yesterday; yesterday closed, reopened and closed again, today left open so the desk can be tried.
        Written through the billing services as the administrator, so every rule, number, ledger entry and
        audit row applies; only yesterday's expense is written directly (the service dates one today).
        Returns the rows made, by kind."""
        from app.core.request_context import Actor

        actor = Actor(
            user_id=world.users["admin"].id,
            organisation_id=world.organisation.id,
            branch_ids=frozenset(b.id for b in world.branches),
            all_branches=True,
            active_branch_id=world.branches[0].id,
            permissions=frozenset(PERMISSIONS),
        )
        # The prints name who billed, received and closed: the rows carry the administrator, as in a request.
        saved = self.db.info.get("actor")
        self.db.info["actor"] = actor
        try:
            return self._billing(world, actor)
        finally:
            if saved is None:
                self.db.info.pop("actor", None)
            else:
                self.db.info["actor"] = saved

    def _billing(self, world: SyntheticWorld, actor: Any) -> dict[str, list[Any]]:
        from datetime import UTC, datetime, timedelta
        from decimal import Decimal

        from app.modules.billing import bills, changes, dayclose, payments, refunds
        from app.modules.billing.models import Bill, DayClose, Expense, Payment, Refund
        from app.modules.billing.schemas import ConsultationBillIn, ProcedureBillIn
        from app.modules.journeys import rules as journey_rules
        from app.modules.journeys.models import TreatmentJourney
        from app.modules.masters import service as masters
        from app.modules.masters.models.doctors import Doctor, DoctorBranch
        from app.modules.masters.models.lists import PaymentMode
        from app.modules.masters.models.treatments import ProcedureMaster
        from app.modules.patients.models import Patient, Visit
        from app.modules.patients.service import branch_today
        from app.modules.settings.numbering import next_number

        org = world.organisation
        branch = world.branches[0]
        made: dict[str, list[Any]] = {
            "bills": [], "payments": [], "refunds": [], "expenses": [], "closes": [],
        }  # fmt: skip
        doctor = self.db.scalars(
            select(Doctor)
            .join(DoctorBranch, DoctorBranch.doctor_id == Doctor.id)
            .where(DoctorBranch.branch_id == branch.id, DoctorBranch.is_active.is_(True))
            .order_by(Doctor.id)
        ).first()
        procedure = self.db.scalars(
            select(ProcedureMaster)
            .where(ProcedureMaster.organisation_id == org.id, ProcedureMaster.is_active.is_(True))
            .order_by(ProcedureMaster.id)
        ).first()
        journey = self.db.scalars(
            select(TreatmentJourney)
            .where(
                TreatmentJourney.branch_id == branch.id,
                TreatmentJourney.status == journey_rules.ACTIVE,
                TreatmentJourney.is_active.is_(True),
            )
            .order_by(TreatmentJourney.id)
        ).first()
        if doctor is None or procedure is None or journey is None:
            return made
        other = self.db.scalars(
            select(Patient)
            .where(
                Patient.branch_id == branch.id,
                Patient.id != journey.patient_id,
                Patient.closed_into_id.is_(None),
                Patient.is_active.is_(True),
            )
            .order_by(Patient.id)
        ).first()
        modes = {
            mode.system_code or "card": mode.id
            for mode in self.db.scalars(
                select(PaymentMode)
                .where(PaymentMode.organisation_id == org.id, PaymentMode.is_active.is_(True))
                .order_by(PaymentMode.id.desc())
            )
        }
        cash, card = modes["cash"], modes.get("card", modes["cash"])

        def visit(patient_id: int, registration: str) -> Visit:
            row = Visit(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_id=patient_id,
                visit_number=next_number(self.db, organisation_id=org.id, branch_id=branch.id, key="visit"),
                visited_at=datetime.now(UTC),
                doctor_id=doctor.id,
                department_id=doctor.department_id,
                consultation_fee_due=Decimal("500.00"),
                registration_fee_due=Decimal(registration),
            )
            self.db.add(row)
            self.db.flush()
            return row

        def procedures(on: Visit, quantity: str) -> dict[str, Any]:
            line = {"procedure_master_id": procedure.id, "journey_id": journey.id, "quantity": quantity}
            body = ProcedureBillIn.model_validate({"visit_id": on.id, "lines": [line]})
            return bills.create_procedure(self.db, actor, body)

        def pay(amounts: list[tuple[int, str]], applied: list[tuple[int, str]]) -> None:
            body = payments.PaymentIn.model_validate(
                {
                    "patient_id": journey.patient_id,
                    "modes": [
                        {"payment_mode_id": mode, "amount": amount,
                         "reference": None if mode == cash else "4321"}
                        for mode, amount in amounts
                    ],
                    "allocations": [{"bill_id": bill_id, "amount": amount} for bill_id, amount in applied],
                    "note": "Invented payment",
                }
            )  # fmt: skip
            payments.create_payment(self.db, actor, body)

        first = visit(journey.patient_id, "200.00")
        fees = bills.create_consultation(self.db, actor, ConsultationBillIn(visit_id=first.id))
        part = procedures(first, "1")
        pay([(cash, "1200.00"), (card, "500.00")], [(fees["id"], fees["total"]), (part["id"], "1000.00")])
        whole = procedures(first, "2")
        pay([(card, whole["total"])], [(whole["id"], whole["total"])])
        body = {"amount": "500.00", "payment_mode_id": cash, "reason": "Invented: one session not given"}
        refunds.create_refund(self.db, actor, whole["id"], refunds.RefundIn.model_validate(body))
        pay([(cash, "250.00")], [])  # stays on account
        wrong = procedures(first, "3")
        cancel = changes.BillCancelIn(version=wrong["version"], reason="Invented: billed twice")
        changes.cancel_bill(self.db, actor, wrong["id"], cancel)
        if other is not None:
            bills.create_consultation(self.db, actor, ConsultationBillIn(visit_id=visit(other.id, "0.00").id))

        today = branch_today(self.db, org.id, branch.id)
        yesterday = today - timedelta(days=1)
        heads = [
            masters.create(self.db, actor, "expense-heads", {"name": name})["id"]
            for name in ("Invented Tea and Snacks", "Invented Courier")
        ]
        self.db.add(
            Expense(
                organisation_id=org.id,
                branch_id=branch.id,
                expense_head_id=heads[0],
                spent_on=yesterday,
                amount=Decimal("80.00"),
                payment_mode_id=cash,
                note="Invented: tea for the desk",
            )
        )
        self.db.flush()
        spent = {"expense_head_id": heads[1], "amount": "120.00", "payment_mode_id": cash,
                 "note": "Invented: parcel to the lab"}  # fmt: skip
        dayclose.create_expense(self.db, actor, dayclose.ExpenseIn.model_validate(spent))
        counted = {"date": yesterday.isoformat(), "opening_cash": "2000.00", "counted_cash": "1900.00",
                   "difference_reason": "Invented: a note missed in the count"}  # fmt: skip
        closed = dayclose.close_day(self.db, actor, dayclose.CloseIn.model_validate(counted))
        again = dayclose.ReopenIn(version=closed["version"], reason="Invented: the cash was counted again")
        dayclose.reopen_day(self.db, actor, closed["id"], again)
        dayclose.close_day(
            self.db, actor, dayclose.CloseIn.model_validate({**counted, "counted_cash": "1920.00"})
        )
        self.db.flush()
        for name, model in (
            ("bills", Bill), ("payments", Payment), ("refunds", Refund), ("expenses", Expense),
            ("closes", DayClose),
        ):  # fmt: skip
            made[name] = list(
                self.db.scalars(select(model).where(model.organisation_id == org.id).order_by(model.id))
            )
        return made

    def notifications(self, world: SyntheticWorld, user: AppUser) -> int:
        """Invented bell notifications for ``user`` (F-21), one of them already read, so the bell
        can be seen with data before the features that raise real ones exist. Returns how many."""
        from datetime import UTC, datetime

        from app.modules.notifications.service import notify

        branch = world.branches[0]
        made = []
        for kind, title, link in (
            ("approval_waiting", "A discount approval is waiting (invented)", "/admin/users"),
            ("low_stock", "An invented medicine is running low", None),
            ("report_ready", "The invented monthly report is ready", None),
        ):
            made += notify(
                self.db,
                organisation_id=world.organisation.id,
                branch_id=branch.id,
                kind=kind,
                title=title,
                user_ids=[user.id],
                link=link,
            )
        made[-1].read_at = datetime.now(UTC)
        self.db.flush()
        return len(made)
