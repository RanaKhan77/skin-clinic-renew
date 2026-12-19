"""The master loaders, one module per Appendix A.1 section (F-05-T04; tech spec #36 §Architecture).

``LOAD_ORDER`` is the one list of sections a run executes by default, in the order of REQ-MIG-109
(masters part): every row archived, then organisation and branches -> departments -> roles -> tax
and GST -> referral, corporate and enquiry -> starting values -> value maps -> clinical -> the
reception intake checklist (F-07) -> pharmacy -> suppliers and places -> treatments -> doctors and
timings -> users -> number series -> settings, message settings and the archive-only sections. A
later section may rely on the maps an earlier one wrote (``resolve``): the starting values follow
the enquiry sources (so a value the source has is not seeded again), the value maps follow the
starting values ("Not stated", "Other", the treatment categories), the number series follow the
bill categories of the value maps.
"""

from app.modules.migration import starting_values
from app.modules.migration.engine import SECTIONS, Section
from app.modules.migration.loaders import (
    access,
    archive_only,
    billing,
    clinical,
    doctors,
    lists,
    numbers,
    organisation,
    pharmacy,
    questionnaire,
    treatments,
)

LOAD_ORDER: list[Section] = [
    *SECTIONS,
    *organisation.SECTIONS,
    *access.SECTIONS,
    *billing.SECTIONS,
    starting_values.SECTION,
    lists.SECTION,
    clinical.SECTION,
    questionnaire.SECTION,
    *pharmacy.SECTIONS,
    treatments.SECTION,
    *doctors.SECTIONS,
    access.USERS,
    numbers.SECTION,
    organisation.SETTINGS,
    archive_only.SECTION,
]
