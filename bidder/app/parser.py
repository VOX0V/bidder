"""Parser for BBView (.bbv) bid files.

The file is a binary stream. Every trip lives in a "TPair" block that holds the printable trip text
(header, crew, legs, duty lines, totals) followed by binary records. The records "1M<trip>" carry the
operating dates and the seven operating-day flags. Everything printable is kept: the raw trip text and the
raw text of each leg line are returned next to the parsed values.
"""
import re
from datetime import datetime

HDR_RE = re.compile(
    r"^\s*(?P<pid>[A-Z]\d{3,5})\s+(?P<kind>\w+)\s+REPT:(?P<rept>\d\d:\d\d)(?P<tz>[A-Z]?)\s+"
    r"OPERATES - (?P<m1>[A-Z]{3})\.(?P<d1>\d+)-(?P<m2>[A-Z]{3})\.(?P<d2>\d+)\s*(?P<dow>.*)$")
CREW_RE = re.compile(r"^\s{2,6}([A-Z]{2}\d{2}(?:[A-Z]{2}\d{2})*)\s*$")
LEG_RE = re.compile(
    r"^\s*(?P<day>\d+)(?P<dh>\*?)\s*(?P<flt>\S+)\s+(?P<frm>[A-Z]{3})-(?P<to>[A-Z]{3})\s+"
    r"(?P<dep>\d\d:\d\d)\s+(?P<arr>\d\d:\d\d)(?P<rest>.*)$")
REPT_RE = re.compile(r"REPT:\s*(\d\d:\d\d)\s+D-END:\s*(\d\d:\d\d)\s*(.*)$")
CREW_ON_DUTY_RE = re.compile(r"^\s*CREW ON DUTY\s*(.*)$")
LO_RE = re.compile(r"LO-([A-Z]{3})\s+(\d+:\d\d)")
TIME_RE = re.compile(r"\d+:\d\d")
TOT_RE = re.compile(
    r"TAFB\s+(\d+:\d\d)\s+BLOCK\s+(\d+:\d\d)\s+CREDIT\s+(\d+:\d\d)\s+FAT UNITS:\s*(\d+:\d\d)\s+DUTY:\s*(\d+:\d\d)")
BREAK_RE = re.compile(r"LONGEST BREAK ON DUTY\s+(\d+)\s+MINS\s*(.*)$")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def hm(value):
    """'10:54' -> 654 (minutes); None when empty."""
    if not value:
        return None
    h, m = value.split(":")
    return int(h) * 60 + int(m)


def parse_header(raw):
    m = re.search(rb"([A-Z]{3}[A-Z0-9]{3}[A-Z]{2})M", raw[:80])
    return {"base_fleet": m.group(1).decode("latin1") if m else None}


def parse_trip_text(text):
    trip = dict(crew=[], legs=[], duties=[], days={}, usa=False, hotel_orphans=[])
    last_day = None
    for line in text.split("\n"):
        if not line.strip():
            continue
        m = HDR_RE.match(line)
        if m and "pid" not in trip:
            trip.update(pid=m["pid"], kind=m["kind"], report=m["rept"], tz=m["tz"], dow=m["dow"].strip(),
                        header_dates=f"{m['m1']}.{m['d1']}-{m['m2']}.{m['d2']}")
            continue
        m = CREW_RE.match(line)
        if m:
            trip["crew"].append(m.group(1))
            continue
        m = LEG_RE.match(line)
        if m:
            rest = m["rest"]
            lo = LO_RE.search(rest)
            times = TIME_RE.findall(LO_RE.sub("", rest))
            leg_block, day_values = None, None
            if len(times) == 1:
                leg_block = times[0]
            elif len(times) == 5:
                leg_block, day_values = times[0], times[1:]
            elif len(times) == 4:
                day_values = times
            day = int(m["day"])
            day_info = trip["days"].setdefault(day, {})
            if day_values:
                day_info.update(block=day_values[0], credit=day_values[1], value3=day_values[2], duty=day_values[3])
            if lo:
                day_info.update(lo_airport=lo.group(1), lo_time=lo.group(2))
            trip["legs"].append(dict(day=day, flight=m["flt"], deadhead=bool(m["dh"]), dep_airport=m["frm"],
                                     arr_airport=m["to"], dep_time=m["dep"], arr_time=m["arr"], block=leg_block,
                                     duty_idx=len(trip["duties"]), text=line.strip()))
            last_day = day
            continue
        m = REPT_RE.search(line)
        if m:
            trip["duties"].append(dict(report=m.group(1), end=m.group(2), info=m.group(3).strip() or None))
            continue
        m = CREW_ON_DUTY_RE.match(line)
        if m:
            text_value = m.group(1).strip()
            if last_day is None:
                trip["hotel_orphans"].append(text_value)
            else:
                info = trip["days"].setdefault(last_day, {})
                info["hotel"] = (info["hotel"] + "; " + text_value) if info.get("hotel") else text_value
            continue
        m = TOT_RE.search(line)
        if m:
            trip.update(tafb=m.group(1), block=m.group(2), credit=m.group(3), fat=m.group(4), duty=m.group(5))
            continue
        if "USA SEGMENT" in line:
            trip["usa"] = True
        m = BREAK_RE.search(line)
        if m:
            trip["longest_break"] = int(m.group(1))
            trip["notes"] = _CTRL.sub("", m.group(2)).strip() or None
    return trip


def parse_pairings(data):
    starts = [m.start() for m in re.finditer(rb"TPair", data)]
    first_pilot = data.find(b"TPilot")
    end_of_trips = first_pilot if first_pilot > 0 else len(data)
    trips = []
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else end_of_trips
        blob = data[s + 5:e]
        m = re.search(rb"\n?( {2,6}[A-Z]\d{3,5}\s+\w+\s+REPT:.*?LONGEST BREAK ON DUTY[\x20-\x7e]*)", blob, re.S)
        if not m:
            continue
        raw = m.group(1).decode("latin1")
        trip = parse_trip_text(raw)
        if "pid" not in trip:
            continue
        r1 = re.search(rb"1" + re.escape(trip["pid"].encode()) + rb" (\d{8})(\d{8})(\d{8})([YN]{7})", blob)
        trip["op_start"] = trip["op_end"] = trip["dow_flags"] = None
        if r1:
            trip["op_start"] = datetime.strptime(r1.group(2).decode(), "%Y%m%d").date().isoformat()
            trip["op_end"] = datetime.strptime(r1.group(3).decode(), "%Y%m%d").date().isoformat()
            trip["dow_flags"] = r1.group(4).decode()
        trip["raw_text"] = raw
        trips.append(trip)
    return trips


def parse_bbv(data):
    """Parse the content (bytes) of a .bbv file."""
    return dict(header=parse_header(data[:100]), trips=parse_pairings(data))
