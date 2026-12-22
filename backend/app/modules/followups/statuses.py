"""Follow-up values as plain constants (F-16; Product Owner decision 7910169204 on #106, scope 1). No
database import, so ``consultations.models`` (the ``follow_up`` table) and the pure rules can use them.

- ``SOURCES``: where a follow-up comes from: the doctor's consultation (F-09), added by hand, or a
  procedure session (F-13, later). Migrated history (F-22) arrives as consultation follow-ups.
- ``STATES``: the stored facts. ``open`` is on the lists; whether it is Due or Overdue is worked out when
  read on the branch's calendar (``rules.status_on``). ``booked`` holds an appointment, ``done`` the
  patient arrived for it, ``closed`` reception closed it with a reason (it can be reopened).
- ``STATUSES``: what the screens show: Due, Overdue, Booked, Done, Closed.
"""

CONSULTATION = "consultation"
MANUAL = "manual"
SESSION = "session"
SOURCES = (CONSULTATION, MANUAL, SESSION)

OPEN = "open"
BOOKED = "booked"
DONE = "done"
CLOSED = "closed"
STATES = (OPEN, BOOKED, DONE, CLOSED)

DUE = "due"
OVERDUE = "overdue"
STATUSES = (DUE, OVERDUE, BOOKED, DONE, CLOSED)

STATE_LEN = 20
PURPOSE_LEN = 200
NOTE_LEN = 500
REASON_LEN = 200
