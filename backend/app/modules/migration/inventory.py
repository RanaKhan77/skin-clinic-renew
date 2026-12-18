"""The table inventory of the current application's database (F-05-T01; REQ-MIG-101; Master PRD
Appendix A.4).

Every one of the 130 tables has a class:
- ``data``: holds business data; its A.1 or A.2 section says where it goes and which feature loads
  it (9.13.x masters and settings: F-05; 9.14.x history: F-22);
- ``empty``: had no rows on 4 November 2026; rows in it stop the run until it is mapped;
- ``framework``: the sign-in framework's ``aspnet_`` tables, never migrated.

``check_inventory`` runs first in every run: a table with rows that is not in the registry, or an
``empty`` table that has rows, stops the run naming the table and its row count, before anything is
loaded. A registry table the source lacks is reported, not a stop. Names compare without regard to
case. ``tests/test_migration_engine.py`` checks the registry against Appendix A.4 of the Master PRD.
"""

from dataclasses import dataclass, field

from app.modules.migration.source import SourceReader

FRAMEWORK_PREFIX = "aspnet_"

# (table, A.1 or A.2 section), in Appendix A.4 order.
DATA_TABLES: tuple[tuple[str, str], ...] = (
    ("tbl_Hospital", "9.13.1"),
    ("Tbl_Codes", "9.13.2"),
    ("tbl_Usertype", "9.13.3"),
    ("tbl_Login", "9.13.3"),
    ("Tbl_Department", "9.13.4"),
    ("Tbl_Doctor", "9.13.5"),
    ("Tbl_AppointmentSettings", "9.13.5"),
    ("tbl_Treatment", "9.13.6"),
    ("Tbl_Tax", "9.13.7"),
    ("Tbl_GSTper", "9.13.7"),
    ("tbl_Agent", "9.13.8"),
    ("tbl_CorporateDiscount", "9.13.8"),
    ("tbl_Enqsource", "9.13.8"),
    ("Tbl_VitalMaster", "9.13.9"),
    ("Tbl_Diagnosis", "9.13.9"),
    ("Tbl_DocumentType", "9.13.9"),
    ("Tbl_Questionnaire", "9.13.9"),
    ("tbl_LabCategory", "9.13.9"),
    ("tbl_Labtest", "9.13.9"),
    ("Tbl_Item", "9.13.10"),
    ("Tbl_ItemRate", "9.13.10"),
    ("Tbl_TradingCategory", "9.13.10"),
    ("Tbl_Brand", "9.13.10"),
    ("Tbl_Uom", "9.13.10"),
    ("Tbl_Shelf", "9.13.10"),
    ("Tbl_Drug", "9.13.10"),
    ("tbl_Category", "9.13.10"),
    ("tbl_Material", "9.13.10"),
    ("Tbl_TradingSupplier", "9.13.11"),
    ("Tbl_Place", "9.13.11"),
    ("Tbl_State", "9.13.11"),
    ("Tbl_Country", "9.13.11"),
    ("Tbl_City", "9.13.11"),
    ("tbl_ExpenseHead", "9.13.12"),
    ("tbl_CommunicationSettings", "9.13.12"),
    ("Tbl_ApiSettings", "9.13.12"),
    ("Tbl_Patient", "9.14.1"),
    ("Tbl_Consultation", "9.14.2"),
    ("Tbl_TreatmentHistory", "9.14.3"),
    ("Tbl_TreatmentPrescription", "9.14.4"),
    ("Tbl_OPTreatment", "9.14.5"),
    ("Tbl_PatientBills", "9.14.6"),
    ("Tbl_PatientBillsConsumables", "9.14.6"),
    ("Tbl_SalesBillDetails", "9.14.7"),
    ("Tbl_SalesReturnHistory", "9.14.7"),
    ("Tbl_PaymentDetails", "9.14.8"),
    ("Tbl_Purchase", "9.14.9"),
    ("Tbl_PurchaseDetails", "9.14.9"),
    ("Tbl_Godown", "9.14.10"),
    ("Tbl_EditStockHistory", "9.14.10"),
    ("Tbl_StockHistory", "9.14.10"),
    ("Tbl_SupplierCreditDetails", "9.14.11"),
    ("Tbl_AppointmentEntry", "9.14.12"),
    ("Tbl_AppointmentRescheduledHistory", "9.14.12"),
    ("Tbl_WalkInPatient", "9.14.12"),
    ("Tbl_PatientDocument", "9.14.12"),
    ("Tbl_QuestionnaireAnswers", "9.14.12"),
    ("Tbl_History", "9.14.12"),
    ("tbl_Enquiry", "9.14.12"),
    ("tbl_Followups", "9.14.12"),
    ("tbl_Task", "9.14.12"),
    ("Tbl_Ip", "9.14.12"),
    ("Tbl_EmbryoTransfer", "9.14.12"),
    ("tbl_Investigations", "9.14.12"),
    ("Sheet1$", "9.14.12"),
)

EMPTY_TABLES: tuple[str, ...] = (
    "Tbl_AssetCategory",
    "tbl_AssetItems",
    "tbl_AssetStock",
    "tbl_AssetStockAdjustment",
    "tbl_AssetStockTransfer",
    "tbl_BlockHistory",
    "tbl_Booking",
    "tbl_CancelBooking",
    "tbl_CheckIn",
    "tbl_CheckInDetails",
    "tbl_CheckOutBill",
    "tbl_CheckOutBillDetails",
    "Tbl_CounsellorComments",
    "Tbl_CreditSupplier",
    "Tbl_Cycle",
    "Tbl_CycleDetails",
    "Tbl_DiagnosisDental",
    "tbl_Discount",
    "Tbl_EmbryoTransferDetails",
    "Tbl_Employee",
    "Tbl_EmployeeDocument",
    "tbl_ExtraBed",
    "tbl_ExtraBill",
    "tbl_GuestPayment",
    "Tbl_Holiday",
    "tbl_Indentdetails",
    "tbl_Indentstatus",
    "Tbl_IPExamination",
    "Tbl_IPInvestigations",
    "Tbl_IPPacdetails",
    "Tbl_IPPersonalRecords",
    "Tbl_IPPreSurgeryQuestionnaire",
    "Tbl_LabReport",
    "Tbl_LabReportDetails",
    "tbl_LabtestEntry",
    "Tbl_Leave",
    "Tbl_LeaveDetails",
    "Tbl_LeaveReset",
    "Tbl_LeaveStatus",
    "Tbl_LeaveType",
    "Tbl_LedgerType",
    "tbl_OnlineDetails",
    "Tbl_OocyteRetrievalSheet",
    "Tbl_OPBill",
    "Tbl_PurchaseOrder",
    "Tbl_PurchaseOrderDetails",
    "tbl_RateSettings",
    "tbl_ReservedRooms",
    "tbl_Rooms",
    "tbl_RoomShift",
    "tbl_RoomType",
    "Tbl_Stock",
    "Tbl_StockTransfer",
    "Tbl_VitalDetails",
)

# The sign-in framework's tables (A.4 counts 11; they are matched by their prefix).
FRAMEWORK_TABLES: tuple[str, ...] = (
    "aspnet_Applications",
    "aspnet_Membership",
    "aspnet_Paths",
    "aspnet_PersonalizationAllUsers",
    "aspnet_PersonalizationPerUser",
    "aspnet_Profile",
    "aspnet_Roles",
    "aspnet_SchemaVersions",
    "aspnet_Users",
    "aspnet_UsersInRoles",
    "aspnet_WebEvent_Events",
)


@dataclass(frozen=True)
class TableEntry:
    name: str
    cls: str  # data, empty or framework
    section: str | None = None
    owner: str | None = None  # F-05 (A.1 masters) or F-22 (A.2 history)


def _entries() -> dict[str, TableEntry]:
    found: dict[str, TableEntry] = {}
    for name, section in DATA_TABLES:
        owner = "F-05" if section.startswith("9.13.") else "F-22"
        found[name.lower()] = TableEntry(name, "data", section, owner)
    for name in EMPTY_TABLES:
        found[name.lower()] = TableEntry(name, "empty")
    for name in FRAMEWORK_TABLES:
        found[name.lower()] = TableEntry(name, "framework")
    return found


REGISTRY: dict[str, TableEntry] = _entries()


def entry(table: str) -> TableEntry | None:
    """The registry entry of a source table (any case); a framework table by its prefix."""
    found = REGISTRY.get(table.lower())
    if found is None and table.lower().startswith(FRAMEWORK_PREFIX):
        return TableEntry(table, "framework")
    return found


@dataclass
class Inventory:
    """What the source holds: table -> rows, its class, registry tables it lacks, and the stop."""

    rows: dict[str, int] = field(default_factory=dict)
    classes: dict[str, str] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    stop_reason: str | None = None

    def as_json(self) -> dict[str, object]:
        return {
            "tables": {
                t: {"rows": n, "class": self.classes.get(t, "unmapped")} for t, n in self.rows.items()
            },
            "missing": self.missing,
        }

    def tables_to_read(self) -> list[str]:
        """The source names of the F-05 tables (A.1) that hold rows, in A.4 order."""
        by_lower = {t.lower(): t for t, n in self.rows.items() if n > 0}
        return [
            by_lower[name.lower()]
            for name, section in DATA_TABLES
            if section.startswith("9.13.") and name.lower() in by_lower
        ]


def check_inventory(reader: SourceReader) -> Inventory:
    """Read the source's tables with row counts and compare them with the registry. The first
    stop (a table with rows that is unmapped, or listed as empty) is in ``stop_reason``."""
    found = Inventory(rows=reader.tables())
    present = {t.lower() for t in found.rows}
    stops: list[str] = []
    for table, rows in found.rows.items():
        known = entry(table)
        found.classes[table] = known.cls if known else "unmapped"
        if rows and known is None:
            stops.append(f"Table {table} has {rows} rows and no entry in the table inventory (A.4).")
        elif rows and known is not None and known.cls == "empty":
            stops.append(f"Table {table} has {rows} rows but is listed as empty in A.4; map it first.")
    found.missing = [e.name for key, e in REGISTRY.items() if key not in present and e.cls != "framework"]
    if stops:
        found.stop_reason = stops[0] if len(stops) == 1 else f"{stops[0]} (and {len(stops) - 1} more)"
    return found
