"""The patient-ledger posting of each money event (F-11-T1; tech spec #95 §Architecture, Patient ledger).

``post`` writes one ``patient_ledger`` row in the caller's transaction for a bill, an edit, a cancel, a
payment or a refund, linked to exactly the record it posts. Amounts are positive when the patient owes: a
bill +total, an edit ± the difference, a cancel −total, a payment −amount, a refund +amount. The ledger is
a posting, never the authority: balances are computed from the bills and payments. The opening balance
is F-06's and F-05's (loaded by the migration), never posted here.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.request_context import Actor
from app.modules.billing import rules
from app.modules.patients.models import PatientLedger

# kind -> (sign applied to the event's amount, the link the kind needs)
KINDS: dict[str, tuple[int, str]] = {
    "bill": (1, "bill_id"),
    "bill_adjust": (1, "bill_id"),  # the signed difference of an edit
    "bill_cancel": (-1, "bill_id"),
    "payment": (-1, "payment_id"),
    "refund": (1, "refund_id"),
}
LINKS = ("bill_id", "payment_id", "refund_id")


def post(
    db: Session,
    actor: Actor,
    kind: str,
    *,
    patient_id: int,
    branch_id: int,
    entry_date: date,
    amount: Decimal,
    bill_id: int | None = None,
    payment_id: int | None = None,
    refund_id: int | None = None,
    note: str | None = None,
) -> PatientLedger:
    """Post ``amount`` (the event's money: a bill's total, a payment's amount, an edit's signed
    difference) as ``kind``. A wrong kind, a negative amount for anything but an edit, or links that do
    not match the kind raise ``ValueError`` (a programming error, never a user's)."""
    if kind not in KINDS:
        raise ValueError(f"Unknown ledger entry kind {kind!r}")
    sign, needed = KINDS[kind]
    links = {"bill_id": bill_id, "payment_id": payment_id, "refund_id": refund_id}
    if links[needed] is None or any(links[name] is not None for name in LINKS if name != needed):
        raise ValueError(f"A {kind} entry links exactly its {needed}")
    if kind != "bill_adjust" and amount < 0:
        raise ValueError("Post the event's amount; the kind gives the sign")
    row = PatientLedger(
        organisation_id=actor.organisation_id,
        branch_id=branch_id,
        patient_id=patient_id,
        entry_date=entry_date,
        entry_kind=kind,
        amount=rules.paise(amount * sign),
        note=note,
        **links,
    )
    db.add(row)
    db.flush()
    return row
