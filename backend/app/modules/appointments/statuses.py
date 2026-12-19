"""Appointment statuses as plain values (F-08-T1; PRD #55 req. 6; REQ-APT-008, BR-APT-015). No database
import, so pure rule modules (``journeys.rules``, inv#9) can use them; ``appointments.models`` re-exports
the same names.

``completed`` is set by the consultation (F-09); no F-08 code path writes it, the check constraint only
keeps room for it.
"""

SCHEDULED = "scheduled"
ARRIVED = "arrived"
CANCELLED = "cancelled"
MISSED = "missed"
COMPLETED = "completed"
STATUSES = (SCHEDULED, ARRIVED, CANCELLED, MISSED, COMPLETED)
# The statuses that hold a slot (the "taken" test and the double-booking index).
HOLDING = (SCHEDULED, ARRIVED)
