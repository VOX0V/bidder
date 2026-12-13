"""Import of a Bid Package PDF into flat rows: one row per leg and per operating date of the trip.

Isolated on purpose: this module knows nothing about the database or the web layer. It turns the bytes of the PDF
into a list of dicts keyed by the column names of bid_rows (see catalog.py and bids.py). When the layout of the PDF
changes, this is the only file to fix.
"""
import datetime as dt
import io
import re
from pathlib import Path

import pdfplumber

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]                          # Monday = 0
WEEKDAY_CODES = {"Mo": 0, "Tu": 1, "We": 2, "Th": 3, "Fr": 4, "Sa": 5, "Su": 6}      # as written in the PDF

T = r"\((\d+)\)(\d\d:\d\d)"          # e.g. (12)07:55 -> UTC hour + local time
H = r"(\d+h\d\d)"                    # e.g. 1h34

TRIP_RE = re.compile(r"^\s*TRIP\s+(\S+)\s+\[([\d,]+)\]\s+(\w+):\s+(\S+)\s+effective\s+(\w{3} \d\d)-(\w{3} \d\d)\s*(.*)")
RPT_RE = re.compile(r"RPT\s+" + T + r"\s+" + H)
REPORT2_RE = re.compile(r"^\s*" + T + r"\s+" + H + r"\s+[a-z ]*$")   # next-day report (no "RPT")
SUMMARY_RE = re.compile(T + r"\s+" + H + r"\s+" + H + r"\s+" + H + r"\s+" + H + r"\((\w)\)\s+FU:\s+" + H)
HOTEL_RE = re.compile(r"-{4}\s+(.+?)\s*-{4,}\s+" + H + r"\(([^)]*)\)\s+" + H)
LEG_RE = re.compile(r"(?:(Mo|Tu|We|Th|Fr|Sa|Su)\s+)?(\d+)\s+([A-Z0-9_]+)\s+([A-Z]{3})\s+([A-Z]{3})\s+"
                    + T + r"\s+" + T + r"\s+" + H + r"(.*)")
TOT_RE = re.compile(r"TOTAL FLT TIME:\s*(\S+)\s+TOTAL DUTY TIME:\s*(\S+)\s+TOTAL CREDIT:\s*(\S+)\s+FATIGUE UNIT:\s*(\S+)")
POSITIONS = ("CA", "FO")              # crew positions of the bid package summary table
BLOCKING_RE = re.compile(r"Blocking Avg\.?\s+(" + "|".join(POSITIONS) + r")\s+(\d+(?:\.\d+)?)")
MEALS_RE = re.compile(r"MEALS US:\s*([\d.]+)\s+MEALS CAD:\s*([\d.]+)")


def minutes(s):
    m = re.match(r"(\d+)h(\d\d)", s or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def read_lines(data, filename):
    """Lines of the PDF (text + x position of each word) and the year of the bid package."""
    lines, year = [], None
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            words = page.extract_words()
            tog = next((w["x0"] for w in words if w["text"] == "TOG"), None)
            cre = next((w["x0"] for w in words if w["text"] == "CREDIT"), None)
            middle = (tog + cre) / 2 if tog and cre else 337.4     # boundary between the TOG and CREDIT columns
            groups = []
            for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
                if groups and abs(w["top"] - groups[-1][0]) <= 2:
                    groups[-1][1].append(w)
                else:
                    groups.append([w["top"], [w]])
            for _, ws in groups:
                ws.sort(key=lambda w: w["x0"])
                text = " ".join(w["text"] for w in ws)
                if year is None:
                    m = re.search(r"Block Builder\s+\w{3}\s+(\d{4})", text)
                    year = int(m.group(1)) if m else None
                lines.append({"t": text, "words": [(w["text"], w["x0"]) for w in ws], "middle": middle})
    if year is None:
        m = re.search(r"(20\d\d)", Path(filename or "").name)
        year = int(m.group(1)) if m else None
    return lines, year


def month_day_to_date(s, year):
    return dt.date(year, MONTHS.index(s[:3].upper()) + 1, int(s[4:6]))


def parse_trips(lines, year):
    """List of trips; each trip holds its duty periods and their legs."""
    trips, trip, duty = [], None, None

    def new_duty(local_report, pre):
        nonlocal duty
        duty = {"report": local_report, "pre": minutes(pre), "legs": []}
        trip["duties"].append(duty)

    for L in lines:
        ln = L["t"]
        if ln.startswith("Block Builder"):
            continue
        m = TRIP_RE.match(ln)
        if m:
            trip = {"id": m.group(1), "crew": m.group(2), "dow": m.group(4),
                    "start": month_day_to_date(m.group(5), year), "end": month_day_to_date(m.group(6), year),
                    "exceptions": m.group(7).strip().rstrip("."), "duties": [], "tot": None, "meals": None,
                    "grid": set(), "raw": [ln]}
            trips.append(trip)
            duty = None
            continue
        if trip is None:
            continue
        trip["raw"].append(ln)
        for t, x in L["words"]:          # calendar grid on the left: every numbered cell is an operating date
            g = re.fullmatch(r"[A-Z]?(\d\d)", t)
            if g and x < 92:
                trip["grid"].add(int(g.group(1)))
        m = TOT_RE.search(ln)
        if m:
            trip["tot"] = [minutes(x) for x in m.groups()]
            continue
        m = MEALS_RE.search(ln)
        if m:
            trip["meals"] = (float(m.group(1)), float(m.group(2)))
            continue
        m = RPT_RE.search(ln)
        if m:
            new_duty(m.group(2), m.group(3))
            continue
        if "FU:" in ln:
            m = SUMMARY_RE.search(ln)
            if m and duty:
                duty.update(end=m.group(2), block=minutes(m.group(3)), post=minutes(m.group(4)),
                            time=minutes(m.group(5)), credit=minutes(m.group(6)),
                            credit_type=m.group(7), fat=minutes(m.group(8)))
            continue
        m = HOTEL_RE.search(ln)
        if m and duty:
            duty.update(hotel=m.group(1), layover=minutes(m.group(2)), rest=minutes(m.group(4)))
            continue
        m = REPORT2_RE.match(ln)
        if m:
            new_duty(m.group(2), m.group(3))
            continue
        m = LEG_RE.search(ln)
        if m and duty is not None:
            rest = m.group(11)
            ground = credit = None
            durations = [(t, x) for t, x in L["words"] if re.fullmatch(r"\d+h\d\d\*?", t)]
            for t, x in durations[1:]:           # the 1st duration of the line is the block time
                if x < L["middle"]:
                    ground = minutes(t)          # TOG column (ground time)
                else:
                    credit = minutes(t)          # CREDIT column (credit of the leg)
            ac = re.search(r"\b([A-Z]{3})\b", rest)
            comp = re.search(r"\[([\d,]+)\]", rest)
            duty["legs"].append({"pdf_day": m.group(1), "day": int(m.group(2)), "flight": m.group(3),
                                 "dep": m.group(4), "arr": m.group(5), "dep_time": m.group(7), "arr_time": m.group(9),
                                 "block": minutes(m.group(10)), "ground": ground, "credit": credit,
                                 "aircraft": ac.group(1) if ac else None, "crew": comp.group(1) if comp else None,
                                 "raw": ln})
    return trips


def first_date(trip):
    """Fallback date: first day of the period whose weekday is in the pattern (e.g. ____5__ = Friday)."""
    days = {int(c) - 1 for c in trip["dow"] if c.isdigit()}
    d = trip["start"]
    while d <= trip["end"]:
        if d.weekday() in days:
            return d
        d += dt.timedelta(days=1)
    return trip["start"]


def operating_dates(trip):
    """Operating dates read from the calendar grid of the PDF."""
    dates = []
    for n in sorted(trip["grid"]):
        try:
            dates.append(dt.date(trip["start"].year, trip["start"].month, n))
        except ValueError:
            pass
    return dates


def to_minutes(text):
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def duty_window(trip, legs):
    """Start and end of a trip, in local times: (day offset, "HH:MM", day offset, "HH:MM") or None.

    Start = report of the first duty, end = end of the last duty. Offsets are in days from the operating date.
    """
    if not legs:
        return None
    report, end = trip["duties"][0].get("report"), trip["duties"][-1].get("end")
    if not report or not end:
        return None
    start_offset = legs[0]["day"] - 1
    if to_minutes(report) > to_minutes(legs[0]["dep_time"]):
        start_offset -= 1                               # report the evening before the first departure
    last = legs[-1]
    arrival = to_minutes(last["arr_time"]) + (1440 if to_minutes(last["arr_time"]) < to_minutes(last["dep_time"]) else 0)
    end_total = to_minutes(end)
    while end_total < arrival:
        end_total += 1440                               # duty ends after midnight
    return start_offset, report, last["day"] - 1 + end_total // 1440, end


def build_rows(trips, prefixes):
    """Rows (one per leg and per operating date), pairings (one per trip) and check notes."""
    rows, pairings = [], []
    weekday_gaps = bad_dates = no_date = bad_totals = no_totals = 0
    prefixes = tuple(prefixes)
    for t in trips:
        dates = operating_dates(t)
        allowed = {int(c) - 1 for c in t["dow"] if c.isdigit()}
        if not dates:
            no_date += 1
            dates = [first_date(t)]                        # fallback when the grid is unreadable
        elif any(not (t["start"] <= d <= t["end"]) or d.weekday() not in allowed for d in dates):
            bad_dates += 1
        legs = [lg for duty in t["duties"] for lg in duty["legs"]]
        for lg in legs:
            lg["dh"] = bool(prefixes) and lg["flight"].startswith(prefixes)
        n_days = max((lg["day"] for lg in legs), default=1)
        if t["tot"] is None:
            no_totals += 1
        elif sum(d.get("time") or 0 for d in t["duties"]) != t["tot"][1]:
            bad_totals += 1
        tafb, duty_total, credit_total, fat_total = t["tot"] or [None] * 4     # "TOTAL FLT TIME" of the PDF is the TAFB
        meals_us, meals_cad = t["meals"] or (None, None)
        first_from = legs[0]["dep"] if legs else None
        airports, dests = [], []
        for lg in legs:
            for code in (lg["dep"], lg["arr"]):
                if code not in airports:
                    airports.append(code)
                if code != first_from and code not in dests:
                    dests.append(code)
        route = "-".join([first_from] + [lg["arr"] for lg in legs]) if legs else None
        layover = 1 if any(d.get("hotel") for d in t["duties"]) else 0
        window = duty_window(t, legs)
        days_flown = {lg["day"] for lg in legs}
        donut = bool(days_flown) and days_flown != set(range(min(days_flown), max(days_flown) + 1))    # a day without any flight
        occurrences = []
        for d0 in dates:
            if window:
                occurrences.append(dict(start_date=(d0 + dt.timedelta(days=window[0])).isoformat(), start_time=window[1],
                                        end_date=(d0 + dt.timedelta(days=window[2])).isoformat(), end_time=window[3]))
            else:
                occurrences.append(dict(start_date=d0.isoformat(), start_time=None, end_date=None, end_time=None))
        summary = dict(id=t["id"], days=n_days, dates=[d.isoformat() for d in dates], occurrences=occurrences,
                       route=route, report=window[1] if window else None, donut=donut, duty=duty_total, credit=credit_total, fat=fat_total, tafb=tafb,
                       meals_us=meals_us, meals_cad=meals_cad, dh=sum(1 for lg in legs if lg["dh"]))
        detail = dict(summary, duties=[
            dict(day=duty["legs"][0]["day"] if duty["legs"] else None, report=duty["report"], end=duty.get("end"),
                 pre=duty["pre"], block=duty.get("block"), post=duty.get("post"), time=duty.get("time"),
                 credit=duty.get("credit"), credit_type=duty.get("credit_type"), fat=duty.get("fat"),
                 hotel=duty.get("hotel"), layover=duty.get("layover"), rest=duty.get("rest"),
                 legs=[dict(flight=lg["flight"], dh=lg["dh"], dep=lg["dep"], arr=lg["arr"], dep_time=lg["dep_time"],
                            arr_time=lg["arr_time"], block=lg["block"], ground=lg["ground"], credit=lg["credit"],
                            aircraft=lg["aircraft"], crew=lg["crew"], day=lg["day"]) for lg in duty["legs"]])
            for duty in t["duties"]])
        pairings.append((summary, detail))
        raw = "\n".join(t["raw"])
        for d0 in dates:
            end = d0 + dt.timedelta(days=n_days - 1)
            common = dict(
                trip_key=f"{t['id']}|{d0.isoformat()}", trip_id=t["id"], trip_start=d0.isoformat(), trip_end=end.isoformat(),
                trip_dow=WEEKDAYS[d0.weekday()], trip_pattern=t["dow"], trip_crew=t["crew"],
                trip_effective=f"{t['start'].isoformat()} \u2192 {t['end'].isoformat()}", trip_days=n_days,
                trip_legs=len(legs), trip_route=route, trip_destinations=" ".join(dests), trip_airports=" ".join(airports),
                trip_layover=layover, trip_usa=0, trip_tafb=tafb, trip_duty=duty_total, trip_credit=credit_total,
                trip_fat=fat_total, trip_meals_us=meals_us, trip_meals_cad=meals_cad,
                trip_exceptions=t["exceptions"] or None, trip_text=raw)
            if not legs:
                rows.append(common)
                continue
            seq = 0
            for duty in t["duties"]:
                duty_fields = dict(
                    duty_report=duty["report"] or None, duty_end=duty.get("end"), duty_pre=duty["pre"],
                    duty_block=duty.get("block"), duty_post=duty.get("post"), duty_time=duty.get("time"),
                    duty_credit=duty.get("credit"), duty_credit_type=duty.get("credit_type"), duty_fat=duty.get("fat"),
                    duty_hotel=duty.get("hotel"), duty_layover=duty.get("layover"), duty_rest=duty.get("rest"))
                for lg in duty["legs"]:
                    seq += 1
                    dv = d0 + dt.timedelta(days=lg["day"] - 1)
                    if lg["pdf_day"] and WEEKDAY_CODES[lg["pdf_day"]] != dv.weekday():
                        weekday_gaps += 1
                    rows.append({**common, **duty_fields, **dict(
                        day_number=lg["day"], day_label=f"{lg['day']}/{n_days}", leg_seq=seq, leg_date=dv.isoformat(),
                        leg_dow=WEEKDAYS[dv.weekday()], leg_flight=lg["flight"], leg_deadhead=1 if lg["dh"] else 0,
                        leg_from=lg["dep"], leg_to=lg["arr"], leg_dep=lg["dep_time"], leg_arr=lg["arr_time"],
                        leg_block=lg["block"], leg_ground=lg["ground"], leg_credit=lg["credit"],
                        leg_aircraft=lg["aircraft"], leg_crew=lg["crew"], leg_text=lg["raw"])})
    notes = []
    for count, text in ((no_totals, "trip(s) without totals"), (no_date, "trip(s) without a readable date in the grid"),
                        (bad_totals, "trip(s) whose duty total differs from the PDF"),
                        (bad_dates, "trip(s) with a date outside the period or the operating days"),
                        (weekday_gaps, "leg(s) whose weekday in the PDF differs from the computed date")):
        if count:
            notes.append(f"{count} {text}")
    return rows, pairings, notes


def blocking_averages(lines):
    """{position: blocking average in hours} from the summary table of the bid package (first value found per position)."""
    found = {}
    for line in lines:
        m = BLOCKING_RE.search(line["t"])
        if m and m.group(1) not in found:
            found[m.group(1)] = float(m.group(2))
    return found


def parse_pdf(data, filename=None, deadhead_prefixes=()):
    """Parse the bytes of a Bid Package PDF. Returns {'trips', 'rows', 'pairings', 'notes', 'targets'}.

    deadhead_prefixes: a leg whose flight code starts with one of them is a deadhead.
    """
    lines, year = read_lines(data, filename)
    if year is None:
        raise ValueError("Year not found in the PDF or in the file name.")
    trips = parse_trips(lines, year)
    rows, pairings, notes = build_rows(trips, deadhead_prefixes)
    targets = blocking_averages(lines)
    if not targets:
        notes.append("no blocking average found in the PDF")
    return {"trips": len(trips), "rows": rows, "pairings": pairings, "notes": notes, "targets": targets}
