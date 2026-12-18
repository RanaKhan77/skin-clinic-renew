"""The data dictionary in Docs/ matches the models (REQ-DM-008)."""

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "gen_data_dictionary.py"


def test_data_dictionary_is_current():
    r = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


# The columns every table shares (REQ-DM-002, inv#2, REQ-DM-005) are not mapped one by one.
SHARED = {
    "id", "created_at", "updated_at", "is_active", "version", "created_by", "updated_by",
    "organisation_id", "branch_id", "legacy_source", "legacy_table", "legacy_id",
}  # fmt: skip


def test_every_patients_column_names_its_source_or_is_marked_added():
    """A column of the patients module with no field in the current application says "(added)", as
    F-04's columns do, instead of an empty Source (Verify R6; review #45 F4; REQ-DM-008)."""
    from app.modules.patients.models import Patient, PatientDocument, PatientLedger, Visit

    empty = [
        f"{model.__tablename__}.{column.name}"
        for model in (Patient, Visit, PatientLedger, PatientDocument)
        for column in model.__table__.c
        if column.name not in SHARED and not column.info.get("source")
    ]
    assert empty == []
