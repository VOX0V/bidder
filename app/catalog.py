"""Catalogue des champs importables et gestion de la configuration YAML."""
import json
import os
import yaml

# (identifiant, libellé par défaut, type)
CATALOG = {
    "pairings": [
        ("pairing_id", "Rotation", "text"),
        ("kind", "Type", "text"),
        ("crew", "Équipage", "text"),
        ("op_start", "Date de début", "text"),
        ("op_end", "Date de fin", "text"),
        ("dow", "Jour", "text"),
        ("dow_flags", "Jours d'opération", "text"),
        ("report", "Report", "text"),
        ("block_min", "Bloc", "duration"),
        ("credit_min", "Crédit", "duration"),
        ("tafb_min", "TAFB", "duration"),
        ("fat_min", "FAT", "duration"),
        ("duty_min", "Service", "duration"),
        ("longest_break_min", "Plus longue pause (min)", "int"),
        ("usa_segment", "Segment USA", "bool"),
        ("flags", "Notes", "text"),
        ("n_days", "Nombre de jours", "int"),
        ("n_legs", "Nombre de segments", "int"),
        ("route", "Itinéraire", "text"),
    ],
    "legs": [
        ("pairing_id", "Rotation", "text"),
        ("op_start", "Date", "text"),
        ("day", "Jour", "int"),
        ("flight", "Vol", "text"),
        ("deadhead", "Dead-head", "bool"),
        ("dep_airport", "De", "text"),
        ("arr_airport", "À", "text"),
        ("dep_time", "Départ", "text"),
        ("arr_time", "Arrivée", "text"),
        ("block_min", "Bloc", "duration"),
    ],
    "duties": [
        ("pairing_id", "Rotation", "text"),
        ("op_start", "Date", "text"),
        ("day", "Jour", "int"),
        ("report", "Report", "text"),
        ("duty_end", "Fin de service", "text"),
        ("info", "Hôtel et infos", "text"),
    ],
}
TABLE_LABELS = {"pairings": "Rotations", "legs": "Segments", "duties": "Périodes de service"}
COMPUTED = {("pairings", "n_days"), ("pairings", "n_legs"), ("pairings", "route")}

CONFIG_PATH = os.environ.get("BIDDER_CONFIG", "/data/fields.yml")

HEADER = """# bidder : champs importés et affichés.
#
# Pour chaque table (pairings, legs, duties), une liste ordonnée de champs :
#   field : identifiant du champ (liste complète dans « Champs disponibles »)
#   label : nom affiché dans le tableau (facultatif)
#
# L'ordre de la liste est l'ordre des colonnes.
# Un champ absent de la liste n'est pas importé : après avoir ajouté un champ,
# réimportez le fichier .bbv pour le remplir.
# Une table absente du fichier utilise tous ses champs par défaut.
"""


def default_yaml():
    out = [HEADER]
    for table, fields in CATALOG.items():
        out.append(f"{table}:")
        for key, label, _ in fields:
            out.append(f"  - field: {key}")
            out.append(f"    label: {json.dumps(label, ensure_ascii=False)}")
        out.append("")
    return "\n".join(out)


def _default_cfg():
    return {t: [dict(field=k, label=l, kind=kd) for k, l, kd in f] for t, f in CATALOG.items()}


def parse_config(text):
    """Retourne (configuration, erreurs)."""
    try:
        data = yaml.safe_load(text) if text.strip() else {}
    except yaml.YAMLError as e:
        return None, [f"YAML invalide : {e}"]
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return None, ["La racine doit contenir les tables pairings, legs et duties."]
    errors = [f"Table inconnue « {k} » (attendu : {', '.join(CATALOG)})." for k in data if k not in CATALOG]
    cfg = {}
    for table, fields in CATALOG.items():
        known = {k: (l, kd) for k, l, kd in fields}
        items = data.get(table)
        if items is None:
            cfg[table] = _default_cfg()[table]
            continue
        if not isinstance(items, list) or not items:
            errors.append(f"{table} : une liste d'au moins un champ est attendue.")
            continue
        seen, out = set(), []
        for i, it in enumerate(items, 1):
            if isinstance(it, str):
                key, label = it, None
            elif isinstance(it, dict):
                extra = set(it) - {"field", "label"}
                if extra:
                    errors.append(f"{table} #{i} : clés inconnues {sorted(extra)} (attendu : field, label).")
                    continue
                key, label = it.get("field"), it.get("label")
            else:
                errors.append(f"{table} #{i} : élément invalide.")
                continue
            if key not in known:
                errors.append(f"{table} #{i} : champ inconnu « {key} ».")
                continue
            if key in seen:
                errors.append(f"{table} #{i} : champ « {key} » en double.")
                continue
            seen.add(key)
            label = str(label).strip() if label is not None else ""
            out.append(dict(field=key, label=label or known[key][0], kind=known[key][1]))
        cfg[table] = out
    return (None, errors) if errors else (cfg, [])


def read_yaml_text():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return default_yaml()


def write_yaml_text(text):
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, CONFIG_PATH)


def ensure_config():
    if not os.path.exists(CONFIG_PATH):
        write_yaml_text(default_yaml())


def load_config():
    """Retourne (configuration, message d'erreur éventuel)."""
    cfg, errors = parse_config(read_yaml_text())
    if errors:
        return _default_cfg(), " ; ".join(errors)
    return cfg, None
