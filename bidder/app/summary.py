"""Month summary of the Target bar: everything between the first and the last day of the calendar month of the bid package.

Pure calculation (no database, no web layer). Days outside the month are ignored: a pairing that crosses the end of the month
counts for its days inside the month only. Credit and duty are taken per duty day; per diems and TAFB are known for the whole
pairing and are shared in proportion to the number of its days inside the month.
"""
import datetime as dt


def compute(details, keys, first, last, pay, average, margin):
    """details: {pairing id: detail}; keys: selected trip keys ("id|YYYY-MM-DD"); first/last: dates; pay: pay settings;
    average: blocking average (hours) of the user's position or None; margin: hours either side of it."""
    worked, credit, duty, tafb, meals_cad, meals_us = set(), 0, 0, 0.0, 0.0, 0.0
    for key in keys:
        pairing_id, _, start = key.partition("|")
        detail = details.get(pairing_id)
        try:
            start = dt.date.fromisoformat(start)
        except ValueError:
            continue
        if not detail:
            continue
        n = max(1, detail.get("days") or 1)
        days = [start + dt.timedelta(days=d) for d in range(n)]
        inside = [d for d in days if first <= d <= last]
        if not inside:
            continue
        worked.update(inside)
        if len(inside) == n:                                        # whole pairing in the month: its own totals
            credit += detail.get("credit") or 0
            duty += detail.get("duty") or 0
        else:                                                       # crosses a limit: duty days inside the month only
            for i, d in enumerate(detail.get("duties") or []):
                day = d.get("day")
                if first <= start + dt.timedelta(days=(day - 1) if day else i) <= last:
                    credit += d.get("credit") or 0
                    duty += d.get("time") or 0
        share = len(inside) / n
        tafb += (detail.get("tafb") or 0) * share
        meals_cad += (detail.get("meals_cad") or 0) * share
        meals_us += (detail.get("meals_us") or 0) * share
    month_days = (last - first).days + 1
    result = {"month": [first.isoformat(), last.isoformat()], "actual": credit, "duty": duty, "tafb": round(tafb), "worked": len(worked),
              "off": month_days - len(worked), "low": None, "high": None, "pay": None}
    if average is not None:
        result["low"], result["high"] = round((average - margin) * 60), round((average + margin) * 60)
    if pay.get("hourly_rate") is not None and pay.get("tax_percent") is not None:
        net = pay["hourly_rate"] * (1 - pay["tax_percent"] / 100) * (credit / 60)
        total = net + meals_cad + (meals_us * pay["exchange_rate"] if pay.get("exchange_rate") is not None else 0)
        result["pay"] = {"total": total, "per_day": total / len(worked) if worked else None,
                         "per_duty_hour": total / (duty / 60) if duty else None}
    return result
