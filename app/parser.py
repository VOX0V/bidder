"""Parseur du format binaire BBView (.bbv).

Le fichier est un flux Delphi qui contient :
  - des blocs "TPair"  : rotations (texte imprimable + enregistrements 1M/2M/3M/5M)
Seules les informations lisibles et vérifiables sont extraites.
"""
import re
from datetime import datetime, timedelta

DELPHI_EPOCH = datetime(1899, 12, 30)
MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


def hm(s):
    """'10:54' -> minutes (int) ; None si vide."""
    if not s:
        return None
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def parse_header(raw):
    m = re.match(rb"\x3a\x01\x01\x00\x00(.)\x00\x00\x00(BBView[A-Za-z0-9]+)", raw)
    info = {"signature": None, "base_fleet": None}
    if m:
        info["signature"] = m.group(2).decode("latin1")
    m2 = re.search(rb"([A-Z]{3}[A-Z0-9]{3}[A-Z]{2})M", raw[:80])
    if m2:
        info["base_fleet"] = m2.group(1).decode("latin1")
    return info


HDR_RE = re.compile(
    r"^\s*(?P<pid>[A-Z]\d{3,5})\s+(?P<kind>\w+)\s+REPT:(?P<rept>\d\d:\d\d)(?P<tz>[A-Z]?)\s+"
    r"OPERATES - (?P<m1>[A-Z]{3})\.(?P<d1>\d+)-(?P<m2>[A-Z]{3})\.(?P<d2>\d+)\s*(?P<dow>.*)$")
LEG_RE = re.compile(
    r"^\s*(?P<day>\d+)(?P<dh>\*?)\s*(?P<flt>\S+)\s+(?P<frm>[A-Z]{3})-(?P<to>[A-Z]{3})\s+"
    r"(?P<dep>\d\d:\d\d)\s+(?P<arr>\d\d:\d\d)(?P<rest>.*)$")
REPT_RE = re.compile(r"REPT:\s*(\d\d:\d\d)\s+D-END:\s*(\d\d:\d\d)\s*(.*)$")
TOT_RE = re.compile(
    r"TAFB\s+(\d+:\d\d)\s+BLOCK\s+(\d+:\d\d)\s+CREDIT\s+(\d+:\d\d)\s+FAT UNITS:\s*(\d+:\d\d)\s+DUTY:\s*(\d+:\d\d)")


def parse_pairing_text(text):
    lines = [l.rstrip() for l in text.split("\n")]
    out = {"legs": [], "duties": []}
    legs_before_rept = []
    day_no = 1
    for l in lines:
        if not l.strip():
            continue
        m = HDR_RE.match(l)
        if m and "pid" not in out:
            out.update(pid=m["pid"], kind=m["kind"], rept=m["rept"], tz=m["tz"],
                       m1=m["m1"], d1=int(m["d1"]), m2=m["m2"], d2=int(m["d2"]),
                       dow=m["dow"].strip())
            continue
        m = re.match(r"^\s{2,6}([A-Z]{2}\d{2}[A-Z]{2}\d{2})\s*$", l)
        if m and "crew" not in out:
            out["crew"] = m.group(1)
            continue
        m = LEG_RE.match(l)
        if m:
            rest = m["rest"]
            deadhead = bool(m["dh"])
            blk = None
            mm = re.match(r"^\s+(\d+:\d\d)\s*", rest)
            if mm:
                blk = mm.group(1)
            if deadhead:
                mm2 = re.search(r"\s(\d+:\d\d)\s+(\d+:\d\d)\s+(\d+:\d\d)\s+(\d+:\d\d)", rest)
                blk = None
            leg = dict(day=int(m["day"]), flight=m["flt"].lstrip("*"), deadhead=deadhead,
                       dep_airport=m["frm"], arr_airport=m["to"], dep_time=m["dep"],
                       arr_time=m["arr"], block=blk)
            out["legs"].append(leg)
            legs_before_rept.append(leg)
            continue
        m = REPT_RE.search(l)
        if m:
            extra = m.group(3).strip()
            out["duties"].append(dict(day=legs_before_rept[-1]["day"] if legs_before_rept else day_no,
                                      rept=m.group(1), d_end=m.group(2), layover=extra or None))
            legs_before_rept = []
            continue
        m = TOT_RE.search(l)
        if m:
            out.update(tafb=m.group(1), block=m.group(2), credit=m.group(3),
                       fat=m.group(4), duty=m.group(5))
            continue
        if "USA SEGMENT" in l:
            out["usa"] = True
        m = re.search(r"LONGEST BREAK ON DUTY\s+(\d+)\s+MINS\s*(.*)$", l)
        if m:
            out["longest_break"] = int(m.group(1))
            out["flags"] = m.group(2).strip() or None
    return out


def parse_pairings(d):
    idx = [m.start() for m in re.finditer(rb"TPair", d)]
    first_pilot = d.find(b"TPilot")
    res = []
    for k, s in enumerate(idx):
        e = idx[k + 1] if k + 1 < len(idx) else first_pilot
        blob = d[s + 5:e]
        # texte affichable : de l'entrée "    <pid>   BSE" jusqu'à la ligne LONGEST BREAK
        m = re.search(rb"\n?( {2,6}[A-Z]\d{3,5}\s+\w+\s+REPT:.*?LONGEST BREAK ON DUTY[^\x00]*)", blob, re.S)
        if not m:
            continue
        p = parse_pairing_text(m.group(1).decode("latin1"))
        # enregistrement 1M : dates d'opération (YYYYMMDD) et jours (7 flags)
        r1 = re.search(rb"1" + re.escape(p["pid"].encode()) + rb" (\d{8})(\d{8})(\d{8})([YN]{7})", blob)
        if r1:
            p["op_start"] = datetime.strptime(r1.group(2).decode(), "%Y%m%d").date().isoformat()
            p["op_end"] = datetime.strptime(r1.group(3).decode(), "%Y%m%d").date().isoformat()
            p["dow_flags"] = r1.group(4).decode()
        r1b = re.search(rb"1" + re.escape(p["pid"].encode()) + rb" \d{8}(\d{8})(\d{8})", blob)
        p["raw_text"] = m.group(1).decode("latin1")
        p["seq"] = k + 1
        res.append(p)
    return res


def parse_bbv(path):
    d = open(path, "rb").read()
    return dict(header=parse_header(d[:100]), pairings=parse_pairings(d))
