"""Schema rules every table follows (REQ-DM-001 to REQ-DM-006)."""

from sqlalchemy import Float, Numeric

from app.models.registry import Base

# Tables that are technical records rather than business data, with the reason.
NO_CORE_COLUMNS = {
    "permission": "list synced from code",
    "auth_session": "sign-in record",
    "idempotency_request": "repeated-request record",
    "audit_log": "append-only log",
}
CORE = {"id", "created_at", "created_by", "updated_at", "updated_by", "is_active", "version"}


def test_every_business_table_has_the_core_columns():
    for table in Base.metadata.sorted_tables:
        if table.name in NO_CORE_COLUMNS:
            continue
        missing = CORE - set(table.c.keys())
        assert not missing, f"{table.name} lacks {missing}"


def test_every_table_except_organisation_and_permission_is_organisation_scoped():
    for table in Base.metadata.sorted_tables:
        if table.name in {"organisation", "permission"}:
            continue
        assert "organisation_id" in table.c, table.name


def test_no_floating_point_columns():
    for table in Base.metadata.sorted_tables:
        for col in table.c:
            assert not isinstance(col.type, Float), f"{table.name}.{col.name}"
            if isinstance(col.type, Numeric):
                assert col.type.asdecimal is not False, f"{table.name}.{col.name}"


def test_legacy_columns_are_unique_together():
    for table in Base.metadata.sorted_tables:
        if "legacy_id" not in table.c:
            continue
        assert any(
            ix.unique and [c.name for c in ix.columns] == ["legacy_source", "legacy_table", "legacy_id"]
            for ix in table.indexes
        ), table.name


def test_every_source_field_is_named():
    """Columns filled from the current application say which field (data dictionary, REQ-DM-008)."""
    sources = [c.info["source"] for t in Base.metadata.sorted_tables for c in t.c if "source" in c.info]
    assert any(s.startswith("tbl_Login.") for s in sources)
    assert any(s.startswith("tbl_Hospital.") for s in sources)
    assert any(s.startswith("Tbl_History.") for s in sources)
    # F-04-T1: the billing-side masters (Appendix A.1 9.13.7, 9.13.8).
    for prefix in ("Tbl_Tax.", "Tbl_GSTper.", "tbl_Agent.", "tbl_CorporateDiscount.", "tbl_Enqsource."):
        assert any(s.startswith(prefix) for s in sources), prefix
    # F-04-T2: the clinical and pharmacy masters, suppliers and places (Appendix A.1 9.13.9 to 9.13.11).
    for prefix in (
        "Tbl_VitalMaster.",
        "Tbl_Diagnosis.",
        "Tbl_DocumentType.",
        "tbl_LabCategory.",
        "tbl_Labtest.",
        "Tbl_Item.",
        "Tbl_TradingCategory.",
        "Tbl_Brand.",
        "Tbl_Uom.",
        "Tbl_Shelf.",
        "Tbl_Drug.",
        "Tbl_TradingSupplier.",
        "Tbl_Place.",
        "Tbl_State.",
        "Tbl_Country.",
        "Tbl_City.",
    ):
        assert any(s.startswith(prefix) for s in sources), prefix
    # F-04-T3: doctors, their timings and the treatments (Appendix A.1 9.13.5, 9.13.6).
    for prefix in ("Tbl_Doctor.", "Tbl_AppointmentSettings.", "tbl_Treatment."):
        assert any(s.startswith(prefix) for s in sources), prefix
    # F-06-T1: patients, visits, the opening balance and patient documents (Appendix A.2 9.14.1,
    # 9.14.2, 9.14.12; D-36).
    for prefix in ("Tbl_Patient.", "Tbl_Consultation.", "Tbl_PatientDocument"):
        assert any(s.startswith(prefix) for s in sources), prefix
    patient_sources = {
        t.name: {c.name for c in t.c if "source" in c.info}
        for t in Base.metadata.sorted_tables
        if t.name in {"patient", "visit", "patient_ledger", "patient_document"}
    }
    assert {"patient_number", "full_name", "mobile", "date_of_birth", "gender_id"} <= patient_sources[
        "patient"
    ]
    assert {"visit_number", "visited_at", "doctor_id", "patient_id"} <= patient_sources["visit"]
    assert "amount" in patient_sources["patient_ledger"]
    assert "stored_file_id" in patient_sources["patient_document"]
