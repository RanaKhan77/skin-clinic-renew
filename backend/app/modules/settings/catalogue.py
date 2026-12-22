"""Every setting, declared once (F-03-T01; Master PRD §11; tech spec #19 settings catalogue).

The defaults are the §11 starting values; the current application's values arrive with migration
F-05 (inv#8). A setting whose feature is not built yet is ``stage="later"`` with the feature that
builds it (Master PRD §17): it is listed on Admin › Settings but cannot be changed until then.

§11 rows that are not settings live elsewhere: clinic name, logo, header lines, address, phone,
email, GSTIN and drug licence numbers are F-02 organisation and branch fields; registration fees,
doctor timings, corporate discounts, sales margins and payment modes are masters (F-04); the
patient, bill, receipt, purchase and item code series are number series (F-03-T03).
"""

from decimal import Decimal

from app.modules.settings.registry import SettingDef

BILLING = "admin.settings.billing"
REPORTS = "admin.settings.reports"

PAPER = ("A4", "A5")
# The prints of Master PRD §10.1 (10.1.1 to 10.1.7), each with its own paper size: A4 or A5
# (REQ-PRT-003), A4 by default.
PRINTS: tuple[tuple[str, str], ...] = (
    ("consultation_bill", "Consultation bill"),
    ("procedure_bill", "Procedure bill"),
    ("pharmacy_bill", "Pharmacy bill"),
    ("consolidated_bill", "Consolidated bill"),
    ("receipt", "Receipt"),
    ("case_sheet", "Case sheet"),
    ("package_estimate", "Package estimate"),
    ("package_receipt", "Package receipt"),
    ("consent_form", "Consent form"),
    ("refund_note", "Refund note"),
    ("day_close", "Day close"),
    ("outside_note", "Outside location note"),
)
MESSAGE_KINDS: tuple[tuple[str, str], ...] = (
    ("confirmations", "Appointment confirmations"),
    ("reminders", "Appointment reminders"),
    ("procedure_reminders", "Procedure and session reminders"),
    ("followups", "Follow-up reminders"),
    ("missed_notices", "Missed appointment notices"),
    ("prescriptions", "Prescriptions"),
    ("invoices", "Invoices"),
)


def _org(key: str, area: str, label: str, help: str, type: str, default: object, **kw: object) -> SettingDef:
    return SettingDef(
        key=key, area=area, label=label, help=help, scope="organisation", type=type, default=default,
        **kw,  # type: ignore[arg-type]
    )  # fmt: skip


def _later(feature: str) -> dict[str, str]:
    return {"stage": "later", "feature": feature}


_ENTRIES: list[SettingDef] = [
    # --- Organisation and print -----------------------------------------------------------------
    _org("org.clinic_type", "organisation", "Clinic type", "How the clinic is described on prints.",
         "text", "Clinic", max_length=60),
    _org("org.time_zone", "organisation", "Time zone",
         "The clinic's time zone; each branch also has its own.", "choice", "Asia/Kolkata",
         choices=("Asia/Kolkata",)),
    *(
        _org(f"print.paper.{code}", "organisation", f"Paper size: {label.lower()}",
             f"Paper size of the {label.lower()} print.", "choice", "A4",
             choices=PAPER)
        for code, label in PRINTS
    ),
    _org("print.declaration_text", "organisation", "Declaration text on bills",
         "Printed at the foot of bills.", "text", None, nullable=True),
    _org("print.terms_text", "organisation", "Terms text on bills",
         "Printed at the foot of bills.", "text", None, nullable=True),
    # --- Numbering --------------------------------------------------------------------------------
    _org("numbering.financial_year_start_month", "numbering", "Financial year starts in month",
         "Month (1-12) on whose first day the financial-year prefix moves on (4 = April).",
         "int", 4, minimum=1, maximum=12),
    _org("billing.pharmacy_separate_series", "numbering", "Separate pharmacy bill series",
         "Pharmacy bills take their own number series.", "bool", False, **_later("F-15")),
    # --- Security ---------------------------------------------------------------------------------
    _org("security.password_min_length", "security", "Password length",
         "Fewest characters in a password; it must have letters and numbers.", "int", 8,
         minimum=8, maximum=64, installation_only=True),
    _org("security.require_change_after_migration", "security",
         "Change password at first sign-in after migration",
         "Migrated users choose a new password at their first sign-in (D-34).", "bool", True),
    _org("security.lockout_attempts", "security", "Failed sign-ins before lock-out",
         "Wrong passwords in a row that lock the account.", "int", 5, minimum=3, maximum=20),
    _org("security.lockout_minutes", "security", "Lock-out minutes",
         "How long a locked account stays locked.", "int", 15, minimum=1, maximum=1440),
    _org("security.idle_lock_minutes", "security", "Session timeout (minutes idle)",
         "Minutes without activity before the screen locks.", "int", 30, minimum=1, maximum=480),
    _org("security.access_token_minutes", "security", "Access token minutes",
         "Lifetime of a sign-in token before it is renewed.", "int", 15, minimum=1, maximum=60),
    _org("security.refresh_token_hours", "security", "Session length (hours)",
         "Hours a sign-in lasts before the user signs in again.", "int", 12, minimum=1, maximum=168),
    _org("security.sign_in_attempts_per_minute", "security", "Sign-in attempts per minute",
         "Sign-in attempts allowed from one address per minute.", "int", 10, minimum=1, maximum=100,
         installation_only=True),
    _org("security.idempotency_hours", "security", "Repeated-request window (hours)",
         "How long a repeated save is recognised and not done twice.", "int", 24, minimum=1,
         maximum=168),
    _org("billing.cancel_window", "security", "Bill cancellation window",
         "Until when a bill may be cancelled.", "choice", "same_day", choices=("same_day",)),
    _org("billing.refund_limit_days", "security", "Refund time limit (days)",
         "Days after the bill within which a refund is allowed; empty means no limit.", "int", None,
         nullable=True, minimum=1, maximum=3650),
    # --- Registration -----------------------------------------------------------------------------
    _org("registration.mobile_duplicate_check", "registration", "Duplicate check on mobile number",
         "F-06 always runs the same-mobile check: a save with a mobile that is already registered "
         "shows the possible duplicates and needs a confirmation. This setting is not read yet "
         "(Later stage).",
         "choice", "warn",
         choices=("warn", "off"), **_later("F-06")),
    # F-07 (#70, decision 6): ``registration.intake_checklist_version`` is retired. The reception intake
    # checklist is the template on Settings › Checklists; its highest version number is the current one.
    _org("registration.close_duplicates", "registration", "Close duplicate patients",
         "Close a duplicate patient record into the kept one (the current application has no such "
         "action). Records closed earlier can still be reopened when this is off.", "bool", True),
    _org("patients.page_size", "registration", "Patients per page",
         "Patients listed at a time in the search on Reception › Register and Patients, visits at a "
         "time in a patient's past visits, and journeys on Reception › Treatments.", "int", 20,
         minimum=5, maximum=100),
    # --- Appointments -----------------------------------------------------------------------------
    _org("appointments.slot_minutes", "appointments", "Slot length (minutes)",
         "Length of one appointment slot.", "int", 15, minimum=5, maximum=120),
    _org("appointments.overbooking", "appointments", "Overbooking with permission",
         "Users with the permission may book a full slot.", "bool", False),
    _org("appointments.overbook_max_per_slot", "appointments", "Extra patients per slot",
         "How many patients may be added to a taken slot when overbooking is allowed.", "int", 1,
         minimum=1, maximum=5),
    # D-31's three modes (F-08-T3). Re-declared from a Later-stage time: no value could be stored for
    # it, since F-03 refused changes to a Later-stage setting and F-05 does not load it.
    _org("appointments.missed_cutoff", "appointments", "Missed cut-off",
         "When an appointment the patient has not arrived for becomes Missed", "choice", "end_of_day",
         choices=("end_of_day", "minutes_after_slot", "next_morning")),
    _org("appointments.missed_after_minutes", "appointments", "Minutes after the slot",
         "With the cut-off \"minutes after the slot\": minutes after the slot's end (0: at its end).",
         "int", 30, minimum=0, maximum=720),
    _org("appointments.missed_morning_time", "appointments", "Next-morning time",
         "With the cut-off \"next morning\": the time on the day after the appointment.", "time",
         "09:00"),
    # --- Consultation -----------------------------------------------------------------------------
    _org("consultation.speech_service", "consultation", "Speech-to-text service",
         "Service that types dictated notes; none until the pilot.", "choice", "none",
         choices=("none",), **_later("F-25")),
    _org("consultation.keep_recordings", "consultation", "Keep voice recordings",
         "Keep the audio of dictated notes.", "bool", False, **_later("F-25")),
    # Treatment journeys (F-10; PRD #62 req. 6, 15, 21). The current application has no journeys, so
    # they have a switch: the first branch-scoped entry (an organisation value with a per-branch
    # override), read only through journeys.access.enabled. §11 has no Treatments area.
    SettingDef(
        key="journeys.enabled", area="consultation", label="Treatment journeys",
        help="Doctors start and close treatment journeys, reception links follow-up and session "
        "appointments to them, and Reception › Treatments lists them (the current application has no "
        "journeys). Set for the organisation and override it per branch. When off at a branch, its "
        "journeys stay readable but cannot be started or changed, and appointments there need no "
        "journey. Nothing is deleted.", scope="branch", type="bool", default=True,
    ),
    _org("journeys.require_treatment", "consultation", "Treatment required for a journey",
         "On: starting or editing a journey needs a treatment category and a treatment. Off: the "
         "category is enough and the treatment may be left empty.", "bool", True),
    _org("journeys.max_future_start_days", "consultation", "Journey start date: days ahead",
         "How many days after today a new journey's start date may be. 0 allows today or earlier "
         "only.", "int", 30, minimum=0, maximum=365),
    # --- Procedures and packages ------------------------------------------------------------------
    _org("procedures.pay_before_queue", "procedures", "Payment before the procedure queue",
         "A procedure joins the queue only after payment.", "bool", True, **_later("F-12")),
    _org("procedures.package_payment", "procedures", "Package payment",
         "How packages are paid.", "choice", "either", choices=("either", "up_front", "per_session"),
         **_later("F-12")),
    _org("procedures.unused_sessions_at_expiry", "procedures", "Unused package sessions at expiry",
         "What happens to unused sessions when a package expires; chosen by the clinic before go-live.",
         "text", None, nullable=True, **_later("F-12")),
    SettingDef(
        key="procedures.discount_limit_percent", area="procedures", label="Discount limit (%)",
        help="Highest discount a role may give without approval; a user with several roles gets the "
        "highest.", scope="role", type="decimal", default=Decimal("0"), minimum=Decimal("0"),
        maximum=Decimal("100"), role_combine="max",
    ),
    _org("procedures.discount_approver_roles", "procedures", "Roles that approve above the limit",
         "Role codes that approve a discount above the limit.", "list", ["admin"], **_later("F-12")),
    _org("procedures.consent_methods", "procedures", "Consent methods",
         "How consent is taken.", "list", ["on_screen", "signed_paper"],
         choices=("on_screen", "signed_paper"), **_later("F-13")),
    _org("procedures.photo_consent", "procedures", "Photo consent",
         "How often photo consent is taken.", "choice", "once_per_treatment",
         choices=("once_per_treatment", "every_session"), **_later("F-13")),
    _org("procedures.deduct_consumables", "procedures", "Deduct consumables from stock",
         "Consumables used in a procedure are taken out of stock.", "bool", False, **_later("F-13")),
    # --- Follow-ups -------------------------------------------------------------------------------
    # F-16 builds both (D-15, D-31; decision 7910169204 on #106, scope 1): read on the branch's calendar.
    _org("followups.lead_days", "followups", "Lead time (days)",
         "Days before a follow-up that it appears on the list.", "int", 3, minimum=0, maximum=60),
    _org("followups.overdue_grace_days", "followups", "Overdue grace days",
         "Days after the due date before a follow-up is overdue.", "int", 7, minimum=0, maximum=90),
    # --- Pharmacy and stock -----------------------------------------------------------------------
    _org("pharmacy.gst_enabled", "pharmacy", "GST on pharmacy sales",
         "Pharmacy sales carry GST.", "bool", True, **_later("F-15")),
    _org("pharmacy.dead_stock_days", "pharmacy", "Dead stock days",
         "Days without a sale before stock counts as dead.", "int", 90, minimum=1, maximum=3650),
    _org("pharmacy.expiry_alert_days", "pharmacy", "Expiry alert days",
         "Days before expiry that a batch is flagged.", "int", 90, minimum=1, maximum=3650),
    # --- Billing and payments ---------------------------------------------------------------------
    _org("billing.rounding", "billing", "Bill rounding",
         "Bill totals round to the nearest rupee, an exact half to the even rupee.", "choice",
         "nearest_rupee_half_even", choices=("nearest_rupee_half_even",), permission=BILLING),
    _org("billing.payment_head_required", "billing", "Payment head required on a bill",
         "A bill cannot be saved without a payment head.", "bool", False, permission=BILLING),
    _org("billing.cess_on_new_bills", "billing", "Cess on new bills",
         "New bills carry cess; migrated bills keep theirs.", "bool", False, permission=BILLING),
    # The GST percentages a GST rate may have (F-05, tech spec #36 Open architecture decision 6):
    # current and earlier slabs, so historical item rates are not flagged; the clinic narrows it.
    # A migrated GST rate outside the list is loaded inactive and listed (REQ-MD-003).
    _org("masters.valid_gst_rates", "billing", "Valid GST rates (%)",
         "GST percentages a GST rate may have; a migrated rate outside the list is loaded inactive "
         "and listed for the clinic.", "list",
         ["0", "0.1", "0.25", "1.5", "3", "5", "12", "18", "28", "40"], permission=BILLING),
    _org("billing.opening_cash_entry", "billing", "Opening cash for the day",
         "Opening cash is entered at the start of the day.", "bool", True, permission=BILLING),
    # The tax rate and SAC of the consultation charge and the registration fee (F-11; tech spec #95 Open
    # architecture decision 2, Product Owner 2026-12-21): one organisation value for every doctor. An empty
    # tax rate means no GST on that fee; an empty SAC prints none. Set by the clinic before go-live
    # (EXT-95-1).
    _org("billing.consultation_fee_tax_rate", "billing", "Tax rate of the consultation charge",
         "The tax rate of every consultation charge line; empty means no GST on the consultation charge.",
         "master_ref", None, nullable=True, master="tax-rates", permission=BILLING),
    _org("billing.consultation_fee_sac", "billing", "SAC of the consultation charge",
         "The SAC printed on the consultation charge line; empty prints none.", "text", None,
         nullable=True, max_length=20, permission=BILLING),
    _org("billing.registration_fee_tax_rate", "billing", "Tax rate of the registration fee",
         "The tax rate of every registration fee line; empty means no GST on the registration fee.",
         "master_ref", None, nullable=True, master="tax-rates", permission=BILLING),
    _org("billing.registration_fee_sac", "billing", "SAC of the registration fee",
         "The SAC printed on the registration fee line; empty prints none.", "text", None,
         nullable=True, max_length=20, permission=BILLING),
    # --- Messages ---------------------------------------------------------------------------------
    _org("messages.clinic_name", "messages", "Clinic name in messages",
         "Name used in messages to patients.", "text", None, nullable=True, max_length=150,
         **_later("F-24")),
    _org("messages.front_desk_number", "messages", "Front desk number",
         "Phone number given in messages.", "text", None, nullable=True, max_length=30,
         **_later("F-24")),
    _org("messages.sender_email", "messages", "Sender email",
         "Address messages are sent from.", "text", None, nullable=True, max_length=150,
         **_later("F-24")),
    _org("messages.copy_number", "messages", "Copy number",
         "Number that receives a copy of messages.", "text", None, nullable=True, max_length=30,
         **_later("F-24")),
    _org("messages.whatsapp_enabled", "messages", "WhatsApp switched on",
         "WhatsApp messages are sent.", "bool", False, **_later("F-24")),
    _org("messages.whatsapp_provider", "messages", "WhatsApp provider",
         "The WhatsApp service provider.", "text", None, nullable=True, max_length=100,
         **_later("F-24")),
    _org("messages.whatsapp_address", "messages", "WhatsApp address",
         "The provider's address for sending messages.", "text", None, nullable=True,
         max_length=300, **_later("F-24")),
    _org("messages.whatsapp_api_key", "messages", "WhatsApp API key",
         "Stored encrypted and never shown.", "secret", None, nullable=True, **_later("F-24")),
    *(
        _org(f"messages.kinds.{code}", "messages", f"Send {label.lower()}",
             f"{label} are sent by WhatsApp.", "bool", False, **_later("F-24"))
        for code, label in MESSAGE_KINDS
    ),
    # In-app notifications (F-21; Product Owner decisions 7761814521 and 7762884052 on #29). The
    # bell is new to the clinic, so it has an on/off switch; the activity history ignores it.
    _org("notifications.in_app_enabled", "messages", "In-app notifications",
         "Staff see notifications under the bell in the top bar. When off, none are stored and the "
         "bell is hidden; the activity history is not affected.", "bool", True),
    _org("notifications.page_size", "messages", "Notifications per page",
         "Notifications listed at a time under the bell.", "int", 20, minimum=5, maximum=100),
    _org("notifications.poll_seconds", "messages", "Notification check (seconds)",
         "How often the top bar checks for new notifications.", "int", 60, minimum=15,
         maximum=600),
    # --- Outside locations ------------------------------------------------------------------------
    _org("locations.outside_enabled", "locations", "Outside locations",
         "Camps and visiting sites can be added as branches (REQ-LOC-007, D-32).", "bool", False),
    _org("locations.outside_billing", "locations", "Billing at outside locations",
         "Bills are made at outside locations; when off, consultations are recorded only.", "bool",
         False, **_later("F-19")),
    # --- Reports and data -------------------------------------------------------------------------
    _org("reports.export_formats", "reports", "Export formats",
         "Formats reports can be exported in.", "list", ["excel", "pdf"], choices=("excel", "pdf"),
         permission=REPORTS, **_later("F-20")),
    _org("reports.background_rows", "reports", "Size for background reports (rows)",
         "Reports larger than this run in the background.", "int", 50000, minimum=1000,
         maximum=1000000, permission=REPORTS, **_later("F-20")),
    _org("data.retention_years", "reports", "Record retention (years)",
         "Years clinical and financial records are kept.", "int", 7, minimum=7, maximum=50,
         permission=REPORTS, **_later("F-23")),
    _org("files.storage_alert_percent", "reports", "File storage alert (%)",
         "Alert when this share of the storage plan is used.", "int", 80, minimum=1, maximum=100,
         permission=REPORTS, **_later("F-23")),
    _org("files.max_upload_mb", "reports", "Largest upload (MB)",
         "Largest file that can be uploaded.", "int", 20, minimum=1, maximum=100, permission=REPORTS),
    _org("files.link_minutes", "reports", "File link minutes",
         "Minutes a link to open a file stays valid.", "int", 5, minimum=1, maximum=60,
         permission=REPORTS),
    _org("files.preview_max_px", "reports", "Viewing copy size (pixels)",
         "Longest side of the viewing copy of an image.", "int", 2048, minimum=256, maximum=8192,
         permission=REPORTS),
    _org("backup.keep_sets", "reports", "Backup sets kept",
         "Complete backup sets kept; older ones are removed.", "int", 14, minimum=1, maximum=365,
         permission=REPORTS, installation_only=True),
    _org("licence.warn_over_limit", "reports", "Warn over the licence",
         "Warn the administrator when users or branches exceed the licence (never blocks).", "bool",
         True, permission=REPORTS),
    _org("activity.page_size", "reports", "Activity history rows per page",
         "Rows shown at a time on Admin › Activity history (F-21).", "int", 50, minimum=10,
         maximum=200, permission=REPORTS),
    # Excel import of the masters (F-04; PRD #25 req. 9, REQ-MST-007, D-26). The current application
    # has no Excel import, so it has a switch; §11 has no Masters area, so it sits with data handling.
    _org("masters.excel_import", "reports", "Excel import of masters",
         "Masters can be imported from an Excel workbook on Admin › Masters. When off, the template, "
         "preview and save of an import are refused and Import is hidden.", "bool", True,
         permission=REPORTS),
    # --- Migration --------------------------------------------------------------------------------
    _org("migration.journey_gap_days", "migration", "Journey gap (days)",
         "Gap between sessions after which migrated history starts a new journey (D-35).", "int", 90,
         minimum=1, maximum=3650, **_later("F-22")),
]  # fmt: skip

CATALOGUE: dict[str, SettingDef] = {entry.key: entry for entry in _ENTRIES}
if len(CATALOGUE) != len(_ENTRIES):  # pragma: no cover - a key declared twice
    raise RuntimeError("A setting key is declared twice in the catalogue")
