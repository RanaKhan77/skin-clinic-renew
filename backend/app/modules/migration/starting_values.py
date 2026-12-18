"""Starting values for masters the current application does not have (F-05; PRD #36 req. 9;
REQ-MD-007; Master PRD A.1 9.13.6, 9.13.8 and 9.13.13; tech spec #36 §Architecture req. 9).

- the treatment categories proposed in A.1 9.13.6, each with the keywords that propose it for a
  treatment (DM-Q-04; the clinic confirms or changes the proposal on the master review);
- the enquiry sources Walk-in, Phone, Website, WhatsApp and Other (only those not already present);
- the gender "Not stated", which an empty gender maps to.

Each value is created once: the run records it in ``migration_map`` under ``starting_values``, so a
later run never creates it again, even after the clinic renamed or deactivated it; a value of the
same name the organisation already has is recorded as present instead of being added. The run
counts ``seeded`` and ``present`` per master (``counts["starting_values"]``), and the review lists
the recorded values for the clinic to confirm. Permissions per role start from F-02's defaults and
settings keep F-03's defaults: neither is seeded here.
"""

import re
from typing import Any

from sqlalchemy import func, select

from app.modules.masters.models.lists import EnquirySource, Gender
from app.modules.masters.models.treatments import TreatmentCategory
from app.modules.migration.engine import LEGACY_SOURCE, RunContext, Section
from app.modules.migration.models import MigrationMap

STARTING_VALUES = "starting_values"  # the legacy_table of their migration_map rows
NOT_STATED = "Not stated"
OTHER = "Other"
NOT_A_TREATMENT = "Not a treatment (money entries)"

# A.1 9.13.6, in the appendix's order.
TREATMENT_CATEGORIES: tuple[str, ...] = (
    "Laser hair reduction",
    "Laser skin treatments",
    "Peels",
    "Facials",
    "Injectables",
    "Hair restoration",
    "Skin procedures",
    "Surgical procedures",
    "Weight management",
    "Tests",
    "Other services",
    NOT_A_TREATMENT,
)
# The proposal: the first category, in this order, one of whose keywords is a whole word (or words)
# of the treatment's name. More specific categories come first (a photo facial is a laser skin
# treatment, a fat-loss injection is weight management, an upper-lip laser is hair reduction).
CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (NOT_A_TREATMENT, ("pending", "advance", "balance amount")),
    ("Weight management", ("fat-loss", "fat loss", "weight", "lipolysis", "slimming")),
    ("Hair restoration", ("gfc", "prp", "exosome", "hair transplant", "scalp", "hair loss", "hair fall")),
    (
        "Laser hair reduction",
        ("lip", "underarm", "under-arm", "under arm", "full body", "half face", "hair reduction", "lhr"),
    ),
    (
        "Laser skin treatments",
        ("co2", "photo facial", "photofacial", "pigmentation", "tattoo", "laser", "toning"),
    ),
    ("Peels", ("peel",)),
    ("Facials", ("facial",)),
    ("Injectables", ("botox", "filler", "booster", "glutathione", "injection")),
    (
        "Skin procedures",
        ("micro-needling", "microneedling", "mnrf", "hifu", "cauterization", "cautery", "thread"),
    ),
    (
        "Surgical procedures",
        ("blepharoplasty", "alarplasty", "buccal", "scar revision", "surgery", "excision"),
    ),
    ("Tests", ("test", "profile", "vitamin", "thyroid", "blood")),
    ("Other services", ("head wash", "wash", "spa")),
)
ENQUIRY_SOURCES: tuple[str, ...] = ("Walk-in", "Phone", "Website", "WhatsApp", OTHER)
GENDERS: tuple[str, ...] = (NOT_STATED,)

STARTING: tuple[tuple[Any, tuple[str, ...]], ...] = (
    (TreatmentCategory, TREATMENT_CATEGORIES),
    (EnquirySource, ENQUIRY_SOURCES),
    (Gender, GENDERS),
)


def _words(text: str) -> str:
    return " ".join(text.split()).casefold()


def propose_category(treatment_name: str | None) -> str | None:
    """The starting category a treatment's name proposes, or None."""
    name = _words(treatment_name or "")
    for category, keywords in CATEGORY_KEYWORDS:
        for keyword in keywords:
            if re.search(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", name):
                return category
    return None


def _recorded(ctx: RunContext, key: str, target_table: str) -> bool:
    return (
        ctx.db.scalar(
            select(MigrationMap.id).where(
                MigrationMap.organisation_id == ctx.organisation_id,
                MigrationMap.legacy_source == LEGACY_SOURCE,
                MigrationMap.legacy_table == STARTING_VALUES,
                MigrationMap.legacy_key == key,
                MigrationMap.target_table == target_table,
            )
        )
        is not None
    )


def seed_starting_values(ctx: RunContext) -> None:
    db = ctx.db
    for model, names in STARTING:
        table = model.__tablename__
        for name in names:
            key = name.casefold()[:64]
            if _recorded(ctx, key, table):
                ctx.count(table, "present", group=STARTING_VALUES)
                continue
            record = db.scalar(
                select(model).where(
                    model.organisation_id == ctx.organisation_id, func.lower(model.name) == name.lower()
                )
            )
            if record is not None:
                ctx.count(table, "present", group=STARTING_VALUES)
            else:
                record = model(organisation_id=ctx.organisation_id, name=name, is_active=True)
                db.add(record)
                db.flush()
                ctx.count(table, "seeded", group=STARTING_VALUES)
                ctx.masters_changed = True
            db.add(
                MigrationMap(
                    organisation_id=ctx.organisation_id,
                    legacy_source=LEGACY_SOURCE,
                    legacy_table=STARTING_VALUES,
                    legacy_key=key,
                    target_table=table,
                    target_id=record.id,
                    first_run_id=ctx.run.id,
                    last_run_id=ctx.run.id,
                )
            )
            db.flush()


SECTION = Section("starting values", seed_starting_values)
