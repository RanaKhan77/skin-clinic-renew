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
