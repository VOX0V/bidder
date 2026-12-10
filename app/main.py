import os
import re
import tempfile
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

import catalog
import db
from parser import hm, parse_bbv
from version import VERSION

HERE = os.path.dirname(__file__)


@asynccontextmanager
async def lifespan(app):
    db.init()
    catalog.ensure_config()
    yield


app = FastAPI(title="bidder", version=VERSION, lifespan=lifespan)


def load(path, filename):
    r = parse_bbv(path)
    if not r["pairings"]:
        raise ValueError("aucune rotation trouvée, les données existantes sont conservées")
    cfg, _ = catalog.load_config()
    keep = {t: {f["field"] for f in cfg[t]} for t in cfg}

    def pick(table, row):
        return {k: (v if k in keep[table] else None) for k, v in row.items()}

    n_legs = n_duties = 0
    with db.conn() as c:
        db.purge(c)
        for p in r["pairings"]:
            legs = p["legs"]
            route = "-".join([legs[0]["dep_airport"]] + [l["arr_airport"] for l in legs]) if legs else None
            full = dict(
                pairing_id=p["pid"], kind=p.get("kind"), crew=p.get("crew"),
                op_start=p.get("op_start"), op_end=p.get("op_end"), dow=p.get("dow"),
                dow_flags=p.get("dow_flags"), report=p.get("rept"),
                block_min=hm(p.get("block")), credit_min=hm(p.get("credit")), tafb_min=hm(p.get("tafb")),
                fat_min=hm(p.get("fat")), duty_min=hm(p.get("duty")),
                longest_break_min=p.get("longest_break"), usa_segment=1 if p.get("usa") else 0,
                flags=re.sub(r"[\x00-\x1f]", "", p.get("flags") or "").strip() or None,
                n_days=len({l["day"] for l in legs}), n_legs=len(legs), route=route)
            pk = db.insert(c, "pairings", pick("pairings", full))
            for l in legs:
                row = dict(pairing_id=p["pid"], op_start=p.get("op_start"), day=l["day"], flight=l["flight"],
                           deadhead=int(l["deadhead"]), dep_airport=l["dep_airport"], arr_airport=l["arr_airport"],
                           dep_time=l["dep_time"], arr_time=l["arr_time"], block_min=hm(l["block"]))
                db.insert(c, "legs", {"pairing_pk": pk, **pick("legs", row)})
                n_legs += 1
            for d in p["duties"]:
                row = dict(pairing_id=p["pid"], op_start=p.get("op_start"), day=d["day"], report=d["rept"],
                           duty_end=d["d_end"], info=d["layover"])
                db.insert(c, "duties", {"pairing_pk": pk, **pick("duties", row)})
                n_duties += 1
        c.execute("INSERT INTO imports(filename, signature, base_fleet) VALUES(?,?,?)",
                  (filename, r["header"]["signature"], r["header"]["base_fleet"]))
    return dict(filename=filename, pairings=len(r["pairings"]), legs=n_legs, duties=n_duties)


@app.post("/api/import")
async def import_file(file: UploadFile = File(...)):
    with tempfile.NamedTemporaryFile(suffix=".bbv", delete=False) as tmp:
        tmp.write(await file.read())
    try:
        return load(tmp.name, file.filename)
    except Exception as e:
        raise HTTPException(400, f"Fichier illisible : {e}")
    finally:
        os.unlink(tmp.name)


@app.post("/api/purge")
def purge():
    with db.conn() as c:
        db.purge(c)
    return {"ok": True}


@app.get("/api/info")
def info():
    with db.conn() as c:
        row = c.execute("SELECT * FROM imports ORDER BY id DESC LIMIT 1").fetchone()
        counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in catalog.CATALOG}
    return {"version": VERSION, "import": dict(row) if row else None, "counts": counts}


@app.get("/api/config")
def get_config():
    cfg, error = catalog.load_config()
    return {"tables": cfg, "labels": catalog.TABLE_LABELS, "error": error}


@app.get("/api/catalog")
def get_catalog():
    return {t: [dict(field=k, label=l, kind=kd, computed=(t, k) in catalog.COMPUTED) for k, l, kd in f]
            for t, f in catalog.CATALOG.items()}


@app.get("/api/config/yaml")
def get_yaml():
    return PlainTextResponse(catalog.read_yaml_text())


@app.put("/api/config/yaml")
async def put_yaml(request: Request):
    text = (await request.body()).decode("utf-8")
    _, errors = catalog.parse_config(text)
    if errors:
        raise HTTPException(400, detail=errors)
    catalog.write_yaml_text(text)
    return {"ok": True}


@app.post("/api/config/reset")
def reset_yaml():
    catalog.write_yaml_text(catalog.default_yaml())
    return {"ok": True}


@app.get("/api/{table}")
def rows(table: str):
    if table not in catalog.CATALOG:
        raise HTTPException(404)
    cfg, _ = catalog.load_config()
    cols = ", ".join(f["field"] for f in cfg[table])
    with db.conn() as c:
        return [dict(r) for r in c.execute(f"SELECT {cols} FROM {table}")]


app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
app.mount("/vendor", StaticFiles(directory=os.environ.get("BIDDER_VENDOR", "/app/vendor")), name="vendor")


@app.get("/")
def index():
    return FileResponse(os.path.join(HERE, "static", "index.html"))


@app.get("/fields")
def fields_page():
    return FileResponse(os.path.join(HERE, "static", "fields.html"))
