from datetime import date, datetime

from app.services.rate_schedule import banking_age, due_slot


def test_banking_age_excludes_friday_saturday():
    assert banking_age(date(2026, 12, 24), date(2026, 12, 27)) == 1
    assert banking_age(date(2026, 12, 23), date(2026, 12, 27)) == 2
    assert banking_age(None, date(2026, 12, 27)) is None


def test_schedule_slots_and_startup():
    day = date(2026, 12, 27)
    assert due_slot(datetime(2026, 12, 27, 13), day, set(), False) is None
    assert due_slot(datetime(2026, 12, 27, 13), date(2026, 12, 24), set(), True) == "daily"
    assert due_slot(datetime(2026, 12, 27, 14), day, set(), False) == "daily"
    assert due_slot(datetime(2026, 12, 27, 16), day, {"daily"}, False) is None
    assert due_slot(datetime(2026, 12, 27, 16), date(2026, 12, 24), {"daily"}, False) == "retry"
    assert due_slot(datetime(2026, 12, 25, 16), None, set(), True) is None
