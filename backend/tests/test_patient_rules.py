"""Patient rules without a database (F-06-T1; task #45 AC2; tech spec #44 §Architecture: mobile
format VR-006, the written "similar name" rule of BR-REG-006, the date of birth from an age).

All names and numbers are invented.
"""

from datetime import date

import pytest

from app.modules.patients import rules

# --- Mobile normalisation (VR-006) ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("9000001001", "+919000001001"),
        ("+91 90000 01001", "+919000001001"),
        ("+91-90000-01001", "+919000001001"),
        ("919000001001", "+919000001001"),
        ("09000001001", "+919000001001"),
        ("(90000) 01001", "+919000001001"),
        (" 90000 01001 ", "+919000001001"),
        ("+44 20 7946 0000", "+442079460000"),
        ("+971 50 000 0000", "+971500000000"),
        ("+12345678", "+12345678"),
        ("+123456789012345", "+123456789012345"),
    ],
)
def test_a_mobile_is_normalised(raw, expected):
    assert rules.normalise_mobile(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        "12345",
        "900000100",  # nine digits
        "90000010011",  # eleven digits without a leading 0
        "+9190000010011",  # +91 with eleven digits
        "+1234567",  # seven digits after +
        "+1234567890123456",  # sixteen digits after +
        "90000O1001",  # a letter O
        "9000001001 ext 2",
        "++919000001001",
    ],
)
def test_a_mobile_that_cannot_be_normalised_is_refused(raw):
    assert rules.normalise_mobile(raw) is None


# --- Names and the "similar name" rule (BR-REG-006) ----------------------------------------------


@pytest.mark.parametrize(
    ("raw", "words"),
    [
        ("Anitha Kumari", ["anitha", "kumari"]),
        ("  Mrs.  Anitha   K. Kumari ", ["anitha", "kumari"]),
        ("Dr Arun", ["arun"]),
        ("MISS Meera", ["meera"]),
        ("Ms. R. Devi", ["devi"]),
        ("Mr", []),
        ("Ravi Mr", ["ravi", "mr"]),  # only a leading title is removed
        ("Rose-Mary D'Souza", ["rose", "mary", "dsouza"]),
        ("", []),
        (None, []),
    ],
)
def test_a_name_is_normalised(raw, words):
    assert rules.normalise_name(raw) == words


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Anitha Kumari", "Anita K"),  # the stated example: "ani" in both
        ("Mr Ravi Menon", "Ravi"),  # a shared word
        ("Dr. Arun", "Arun Das"),
        ("SREEJA PILLAI", "sreeja"),  # case does not matter
        ("Joseph Mathew", "Mathews Joy"),  # "mat" in both
        ("Beena", "Beena"),
    ],
)
def test_similar_names(first, second):
    assert rules.similar_names(first, second)
    assert rules.similar_names(second, first)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Lakshmi", "Laxmi"),  # the stated example: "lak" and "lax" differ
        ("Joseph", "Mary"),
        ("A B", "A B"),  # initials only
        ("Mrs", "Mrs"),  # a title only
        ("Al Bo", "Al Bo"),  # words of two letters
        ("Anu", "Ann"),
        ("", "Anitha"),
        (None, "Anitha"),
    ],
)
def test_names_that_are_not_similar(first, second):
    assert not rules.similar_names(first, second)
    assert not rules.similar_names(second, first)


# --- Date of birth from an age, and the age on a day ---------------------------------------------


@pytest.mark.parametrize(
    ("age", "today", "expected"),
    [
        (30, date(2026, 12, 17), date(1996, 12, 17)),
        (0, date(2026, 12, 17), date(2026, 12, 17)),
        (4, date(2028, 2, 29), date(2024, 2, 29)),
        (1, date(2028, 2, 29), date(2027, 2, 28)),  # no 29 February in 2027
        (120, date(2026, 1, 1), date(1906, 1, 1)),
    ],
)
def test_date_of_birth_from_an_age(age, today, expected):
    assert rules.date_of_birth_from_age(age, today) == expected


@pytest.mark.parametrize("age", [-1, 151])
def test_an_age_out_of_range_is_refused(age):
    with pytest.raises(ValueError):
        rules.date_of_birth_from_age(age, date(2026, 12, 17))


@pytest.mark.parametrize(
    ("born", "today", "expected"),
    [
        (date(1996, 12, 17), date(2026, 12, 17), 30),
        (date(1996, 12, 18), date(2026, 12, 17), 29),
        (date(2024, 2, 29), date(2027, 2, 28), 2),
        (date(2024, 2, 29), date(2027, 3, 1), 3),
        (None, date(2026, 12, 17), None),
    ],
)
def test_age_on_a_day(born, today, expected):
    assert rules.age_on(born, today) == expected


def test_age_and_date_of_birth_agree():
    today = date(2026, 12, 17)
    for age in (0, 1, 17, 45, 99):
        assert rules.age_on(rules.date_of_birth_from_age(age, today), today) == age


# --- The same date of birth (exact, or the same year when either is estimated) -------------------


@pytest.mark.parametrize(
    ("first", "first_est", "second", "second_est", "expected"),
    [
        (date(1990, 5, 1), False, date(1990, 5, 1), False, True),
        (date(1990, 5, 1), False, date(1990, 5, 2), False, False),
        (date(1990, 5, 1), True, date(1990, 11, 30), False, True),
        (date(1990, 5, 1), False, date(1990, 11, 30), True, True),
        (date(1990, 5, 1), True, date(1990, 1, 1), True, True),
        (date(1990, 5, 1), True, date(1991, 5, 1), False, False),
        (None, False, date(1990, 5, 1), False, False),
        (date(1990, 5, 1), False, None, True, False),
    ],
)
def test_the_same_date_of_birth(first, first_est, second, second_est, expected):
    assert rules.same_birth(first, first_est, second, second_est) is expected


# --- The charges rule (F-06-T2; task #46 AC5; PRD #44 req. 7; tech spec #44 charges rule; Product
# Owner decision S1: counted per doctor, an empty or 0 validity charges the registration fee only
# at the first visit to that doctor, empty or 0 free revisit days always charge) ------------------

TODAY = date(2026, 12, 17)
D = __import__("decimal").Decimal


def _fees(consult="500.00", free=7, reg="200.00", validity=365) -> rules.DoctorFees:
    return rules.DoctorFees(
        consultation_fee=None if consult is None else D(consult),
        free_consultation_days=free,
        registration_fee=None if reg is None else D(reg),
        registration_validity_days=validity,
    )


def _earlier(days_ago: int, consult="500.00", reg="0.00") -> rules.EarlierVisit:
    from datetime import timedelta

    return rules.EarlierVisit(TODAY - timedelta(days=days_ago), D(consult), D(reg))


@pytest.mark.parametrize(
    ("fees", "earlier", "expected"),
    [
        # A first visit to the doctor: both charged.
        (_fees(), [], ("500.00", None, "200.00", None)),
        # A free revisit inside the window (inclusive of its last day), charged outside it.
        (_fees(), [_earlier(0, reg="200.00")], ("0.00", "free_revisit", "0.00", "registration_valid")),
        (_fees(), [_earlier(5)], ("0.00", "free_revisit", "200.00", None)),
        (_fees(), [_earlier(7)], ("0.00", "free_revisit", "200.00", None)),
        (_fees(), [_earlier(8)], ("500.00", None, "200.00", None)),
        # A free revisit does not start a new window: only a charged consultation counts.
        (_fees(), [_earlier(2, consult="0.00"), _earlier(9)], ("500.00", None, "200.00", None)),
        # Empty or 0 free revisit days: the consultation is always charged.
        (_fees(free=None), [_earlier(1)], ("500.00", None, "200.00", None)),
        (_fees(free=0), [_earlier(0)], ("500.00", None, "200.00", None)),
        # Registration validity: inside (inclusive) and outside the window; only a charged fee counts.
        (_fees(), [_earlier(365, reg="200.00")], ("500.00", None, "0.00", "registration_valid")),
        (_fees(), [_earlier(366, reg="200.00")], ("500.00", None, "200.00", None)),
        (_fees(), [_earlier(30, reg="0.00"), _earlier(400, reg="200.00")], ("500.00", None, "200.00", None)),
        # Empty or 0 validity: the fee only at the first visit to that doctor, whatever came before.
        (_fees(validity=None), [_earlier(3000, reg="0.00")], ("500.00", None, "0.00", "registration_valid")),
        (_fees(validity=0), [_earlier(900, reg="200.00")], ("500.00", None, "0.00", "registration_valid")),
        (_fees(validity=0), [], ("500.00", None, "200.00", None)),
        # Empty fees are 0, with no note.
        (_fees(consult=None, reg=None), [], ("0.00", None, "0.00", None)),
        (_fees(consult="0", reg="0"), [_earlier(1)], ("0.00", None, "0.00", None)),
        # Exact decimals, nothing rounded.
        (_fees(consult="450.50", reg="99.99"), [], ("450.50", None, "99.99", None)),
    ],
)
def test_charges_due(fees, earlier, expected):
    got = rules.charges_due(fees, earlier, TODAY)
    assert (
        str(got.consultation_fee_due),
        got.consultation_fee_note,
        str(got.registration_fee_due),
        got.registration_fee_note,
    ) == expected
    assert isinstance(got.consultation_fee_due, D) and isinstance(got.registration_fee_due, D)


def test_charges_ignore_a_visit_dated_after_today():
    got = rules.charges_due(_fees(), [_earlier(-1, reg="200.00")], TODAY)
    assert (got.consultation_fee_note, got.registration_fee_note) == (None, None)
