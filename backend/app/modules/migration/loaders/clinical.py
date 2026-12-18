"""Clinical masters (A.1 9.13.9; F-05-T04; PRD #36 req. 5; tech spec #36 §Architecture, masters
table): vitals (clinical fields), diagnosis keywords, document types, investigation categories and
investigations. ``Tbl_Questionnaire`` is kept in ``legacy_record`` only: its home is built by F-07
(tech spec #36 Open architecture decision 2; ``archive_only``).

An investigation's category is linked by its code; a code with no category becomes an inactive
legacy category (REQ-MIG-106). The creation time (``doneon``) is local time, stored in UTC; the
1 January 1900 placeholder is empty and a date that cannot be read is listed.
"""

from typing import Any

from app.modules.masters.models.clinical import (
    ClinicalField,
    DiagnosisKeyword,
    DocumentType,
    Investigation,
    InvestigationCategory,
)
from app.modules.migration import convert
from app.modules.migration.engine import RunContext, Section, upsert_by_legacy
from app.modules.migration.loaders.common import (
    active_values,
    converted,
    created_at,
    current_of,
    linked,
    read_rows,
    source_active,
    time_zone,
    validated,
)

VITAL = "Tbl_VitalMaster"
DIAGNOSIS = "Tbl_Diagnosis"
DOCUMENT_TYPE = "Tbl_DocumentType"
LAB_CATEGORY = "tbl_LabCategory"
LAB_TEST = "tbl_Labtest"


def load_simple(
    ctx: RunContext,
    table: str,
    master: str,
    model: Any,
    fields: dict[str, Any],
    *,
    status: str | None = None,
    stamp: str | None = None,
    zone: str | None = None,
) -> None:
    """Load a table whose columns map one to one (``fields``: field -> (source column, conversion)),
    with its status and creation time columns when it has them."""
    for key, row in read_rows(ctx, table):
        data = {
            field: converted(ctx, table, key, field, fn, row.get(col.lower()))
            for field, (col, fn) in fields.items()
        }
        current = current_of(ctx, model, table, key)
        values, ok = validated(ctx, master, data, current=current, table=table, key=key)
        active = source_active(ctx, table, key, row.get(status.lower())) if status else True
        stamped = created_at(ctx, table, key, row.get(stamp.lower()), zone) if stamp and zone else {}
        upsert_by_legacy(
            ctx, model, table, key, {**values, **stamped, **active_values(current, ok and active)}
        )


def load_clinical(ctx: RunContext) -> None:
    zone = time_zone(ctx)
    text = convert.text
    load_simple(
        ctx,
        VITAL,
        "clinical-fields",
        ClinicalField,
        {"label": ("vital", text), "unit": ("uom", text)},
        status="status",
    )
    load_simple(
        ctx, DIAGNOSIS, "diagnosis-keywords", DiagnosisKeyword, {"name": ("dname", text)}, status="status"
    )
    load_simple(
        ctx,
        DOCUMENT_TYPE,
        "document-types",
        DocumentType,
        {"name": ("doctype", text), "applies_to": ("typefor", text)},
    )
    load_simple(
        ctx, LAB_CATEGORY, "investigation-categories", InvestigationCategory, {"name": ("category", text)}
    )
    for key, row in read_rows(ctx, LAB_TEST):
        data = {
            "name": text(row.get("testname")),
            "description": text(row.get("description")),
            "cost": converted(ctx, LAB_TEST, key, "cost", convert.decimal, row.get("labamount")),
            "rate": converted(ctx, LAB_TEST, key, "rate", convert.decimal, row.get("billingamount")),
            "reference_range": text(row.get("normalvalue")),
            "investigation_category_id": linked(
                ctx,
                LAB_TEST,
                key,
                "investigation_category_id",
                InvestigationCategory,
                LAB_CATEGORY,
                row.get("category"),
            ),
        }
        current = current_of(ctx, Investigation, LAB_TEST, key)
        values, ok = validated(ctx, "investigations", data, current=current, table=LAB_TEST, key=key)
        active = source_active(ctx, LAB_TEST, key, row.get("status"))
        upsert_by_legacy(
            ctx,
            Investigation,
            LAB_TEST,
            key,
            {
                **values,
                **created_at(ctx, LAB_TEST, key, row.get("doneon"), zone),
                **active_values(current, ok and active),
            },
        )


SECTION = Section("clinical masters", load_clinical)
