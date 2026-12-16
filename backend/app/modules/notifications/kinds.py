"""The kinds of in-app notification and the role each one is meant for (F-21-T01).

REQ-NTF-001 (the bell for patient arrived, procedure queued, procedure completed, prescription
submitted, report uploaded) and Master PRD §9 (approvals waiting, discounts above the limit,
reports ready, overdue follow-ups, low stock). F-21 raises none of them: the feature that owns the
event calls ``notify`` when it is built (``raised_by``). ``role`` is the seeded role code
(``app.modules.access.defaults.SEEDED_ROLES``) that ``notify`` addresses when the caller names no
users and no other role; role codes survive a rename by the administrator.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class NotificationKind:
    code: str
    label: str
    role: str
    raised_by: str
    source: str


_KINDS = (
    NotificationKind("patient_arrived", "Patient arrived", "doctor", "F-06/F-08", "REQ-NTF-001"),
    NotificationKind("procedure_queued", "Procedure queued", "procedure_staff", "F-12", "REQ-NTF-001"),
    NotificationKind("procedure_completed", "Procedure completed", "reception", "F-13", "REQ-NTF-001"),
    NotificationKind("prescription_submitted", "Prescription submitted", "pharmacist", "F-15", "REQ-NTF-001"),
    NotificationKind("report_uploaded", "Report uploaded", "doctor", "F-17", "REQ-NTF-001"),
    NotificationKind("approval_waiting", "Approval waiting", "manager", "F-12", "PRD §9"),
    NotificationKind("discount_above_limit", "Discount above the limit", "manager", "F-12", "PRD §9"),
    NotificationKind("report_ready", "Report ready", "doctor", "F-20", "PRD §9"),
    NotificationKind("follow_up_overdue", "Follow-up overdue", "reception", "F-16", "PRD §9"),
    NotificationKind("low_stock", "Low stock", "pharmacist", "F-14", "PRD §9"),
)

KINDS: dict[str, NotificationKind] = {k.code: k for k in _KINDS}
