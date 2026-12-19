"""Sections whose home is built by a later feature, and the message settings (A.1 9.13.9 and
9.13.12; F-05-T04; PRD #36 req. 5, 8; tech spec #36 Open architecture decisions 2 and 3).

- ``tbl_CommunicationSettings``: the clinic name, front desk number, sender email and copy number
  become the F-03 settings ``messages.*`` (stage Later, F-24: the value is stored now and read when
  F-24 is built) through ``load_setting_value``. A setting of a branch other than the main branch
  is listed (the settings are kept for the organisation). The appointment templates wait for F-24.
- ``tbl_ExpenseHead`` (F-11) and ``Tbl_ApiSettings`` (F-24) are kept in ``legacy_record`` only,
  without secret columns (``archive_tables`` never selects ``Tbl_ApiSettings.apikey``; no F-05
  run reads it), and counted ``waiting_<feature>`` for the review. F-22's cutover reload loads them
  once their homes exist. ``Tbl_Questionnaire`` has its home since F-07
  (``loaders/questionnaire.py``); its rows are still archived whole.
"""

from app.core.errors import AppError
from app.modules.migration import convert
from app.modules.migration.engine import RunContext, Section
from app.modules.migration.loaders.common import branch_of, main_branch, read_rows, source_active
from app.modules.migration.value_maps import normalise
from app.modules.settings.service import Target, load_setting_value

COMMUNICATION = "tbl_CommunicationSettings"
# tbl_CommunicationSettings.type (normalised) -> F-03 setting (Master PRD A.1 9.13.12).
MESSAGE_SETTINGS: dict[str, str] = {
    "clinicname": "messages.clinic_name",
    "frontdeskno": "messages.front_desk_number",
    "appemail": "messages.sender_email",
    "msgcopyno": "messages.copy_number",
}
# Tables kept in legacy_record until the feature that builds their home.
WAITING: tuple[tuple[str, str], ...] = (
    ("tbl_ExpenseHead", "F-11"),
    ("Tbl_ApiSettings", "F-24"),
)


def load_messages(ctx: RunContext) -> None:
    main = main_branch(ctx)
    for key, row in read_rows(ctx, COMMUNICATION):
        setting = MESSAGE_SETTINGS.get(normalise(row.get("type")).replace(" ", ""))
        if setting is None:
            ctx.count(COMMUNICATION, "waiting_F-24")  # a message template (F-24)
            continue
        if not source_active(ctx, COMMUNICATION, key, row.get("status")):
            ctx.count(COMMUNICATION, "settings_inactive")
            continue
        branch_id = branch_of(ctx, row.get("branchid"))
        if convert.text(row.get("branchid")) is not None and (main is None or branch_id != main.id):
            ctx.issue(
                COMMUNICATION, key, "branch_setting_not_loaded", field=setting, target_table="setting_value"
            )
            continue
        try:
            outcome = load_setting_value(
                ctx.db,
                organisation_id=ctx.organisation_id,
                key=setting,
                value=convert.text(row.get("value")),
                target=Target(),
            )
        except AppError as exc:
            ctx.issue(COMMUNICATION, key, exc.code, field=setting, target_table="setting_value")
            continue
        ctx.count(COMMUNICATION, f"settings_{outcome}")
        if outcome != "unchanged":
            ctx.masters_changed = True


def count_waiting(ctx: RunContext) -> None:
    for table, feature in WAITING:
        for _ in read_rows(ctx, table):
            ctx.count(table, f"waiting_{feature}")


def load_archive_only(ctx: RunContext) -> None:
    load_messages(ctx)
    count_waiting(ctx)


SECTION = Section("message settings and archive-only sections", load_archive_only)
