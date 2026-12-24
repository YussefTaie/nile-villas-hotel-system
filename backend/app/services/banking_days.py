from datetime import date, timedelta

def banking_age(start: date | None, today: date) -> int | None:
    if start is None:
        return None
    if start >= today:
        return 0
    weeks, days = divmod((today - start).days, 7)
    return weeks * 5 + sum((start + timedelta(days=i)).weekday() not in (4, 5)
                           for i in range(1, days + 1))


