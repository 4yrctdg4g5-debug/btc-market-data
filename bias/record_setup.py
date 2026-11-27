#!/usr/bin/env python3
"""Notation des biais v1 : vérifie le setup du jour (PREREG.md §2) et l'ajoute à setups.jsonl.

Autonome (un seul fichier, bibliothèque standard, aucun import du dépôt) : il est téléchargé seul et lancé dans le
cloud aussi bien que sur le Mac.

Entrée (stdin ou --record <fichier>) :
  {"date": "2026-11-30", "direction": "haussier" | "baissier" | "neutre", "setup": {...} | null}
Biais neutre : setup doit valoir null. Biais orienté avec setup null : accepté, noté « non déclenché » par score.py.

Exemple de setup haussier (prix de publication P ≈ 60 000) :
  {"date": "2026-11-30", "direction": "haussier", "setup": {
     "version": "v1", "published_at": "2026-11-30T09:14:00+01:00", "direction": "haussier", "confidence": "moyenne",
     "activation": {"type": "breakout", "level": 61500}, "target1": 63200, "target2": 64800, "invalidation": 59800,
     "horizon_h": 168, "levels_source": "levels_near du snapshot 09:10", "secondary": null}}

Contraintes (haussier ; l'inverse pour un baissier), P = clôture de la dernière bougie 1 h complète avant
published_at :
  invalidation < entrée prévue < cible 1 < cible 2 (si elle existe) ;
  entrée prévue = niveau d'activation (breakout, pullback) ou P (immediate) ;
  breakout : niveau > P ; pullback : invalidation < niveau < P ;
  entrée → invalidation ≥ 0,5 % de P ; entrée → cible 1 ≥ 0,5 % de P ; horizon_h = 168 ; version = "v1".

Usage :
  echo '<json>' | python3 record_setup.py --check --candles hourly.csv     vérifie, n'écrit rien
  python3 record_setup.py --record jour.json                               vérifie puis ajoute la ligne du jour
  python3 record_setup.py --record jour.json --late                        ligne ajoutée après coup (late: true)

--candles : hourly.csv (open_paris,open_ms,open,high,low,close,...) ou klines_1h.json ([ms,o,h,l,c,...], la bougie
en cours est ignorée). Défaut : data/market/klines_1h.json à la racine du dépôt.
--file : défaut research/bias_scoring/setups.jsonl. Ouvert en ajout seulement : jamais réécrit ni tronqué.

Codes de sortie : 0 ok ; 2 contrainte refusée ; 3 entrée illisible ou fichier de bougies absent ;
4 date déjà présente ou antérieure à START_DATE."""
import argparse, csv, json, os, sys, time
from datetime import datetime, timedelta, timezone

START_DATE = "2026-11-28"      # premier récap noté : PREREG.md commité le 27/11/2026 à 17:38 (heure de Paris)
VERSION = "v1"
HORIZON_H = 168
MIN_DIST = 0.005               # 0,5 % de P
H = 3600_000
DIRS = {"haussier": 1, "baissier": -1}
TYPES = ("breakout", "pullback", "immediate")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DEFAULT_CANDLES = os.path.join(ROOT, "data", "market", "klines_1h.json")
DEFAULT_FILE = os.path.join(HERE, "setups.jsonl")


class Unreadable(Exception):
    pass


# ---------------------------------------------------------------- heure de Paris, sans dépendre de tzdata
def _last_sunday(y, m):
    d = datetime(y, m + 1, 1, tzinfo=timezone.utc) - timedelta(days=1) if m < 12 else datetime(y, 12, 31, tzinfo=timezone.utc)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def paris_offset(ms):
    """Décalage de Paris (1 ou 2 h) : heure d'été du dernier dimanche de mars au dernier dimanche d'octobre, 01:00 UTC."""
    t = datetime.fromtimestamp(ms / 1000, timezone.utc)
    start = _last_sunday(t.year, 3).replace(hour=1)
    end = _last_sunday(t.year, 10).replace(hour=1)
    return 2 if start <= t < end else 1


def paris(ms):
    off = paris_offset(ms)
    return datetime.fromtimestamp(ms / 1000, timezone(timedelta(hours=off))).isoformat(timespec="seconds")


def parse_ms(s):
    """Instant ISO 8601 avec fuseau (« 2026-11-30T09:14:00+01:00 » ou « …Z ») -> ms."""
    if not isinstance(s, str):
        raise ValueError("published_at doit être une chaîne ISO 8601 avec fuseau")
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError(f"published_at sans fuseau : {s!r}")
    return int(d.timestamp() * 1000)


# ---------------------------------------------------------------- bougies
def load_candles(path, now_ms=None):
    """{open_ms: (open, high, low, close)} des bougies 1 h complètes (open + 1 h ≤ now)."""
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    if not os.path.exists(path):
        raise Unreadable(f"fichier de bougies absent : {path}")
    out = {}
    try:
        if path.endswith(".json"):
            rows = [(int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in json.load(open(path))]
        else:
            with open(path, newline="") as f:
                rows = [(int(r["open_ms"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]))
                        for r in csv.DictReader(f)]
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise Unreadable(f"fichier de bougies illisible ({path}) : {e}")
    for t, o, h, l, c in rows:
        if t + H <= now_ms:
            out[t] = (o, h, l, c)
    return out


def publication_price(candles, pub_ms):
    """(P, open_ms de la bougie, avertissement) : clôture de la dernière bougie complète avant published_at."""
    want = pub_ms // H * H - H
    if want in candles:
        return candles[want][3], want, None
    prior = [t for t in candles if t + H <= pub_ms]
    if not prior:
        return None, None, "aucune bougie complète avant published_at"
    t = max(prior)
    return candles[t][3], t, (f"bougie de {paris(want)} absente : P pris sur la dernière bougie complète disponible "
                              f"({paris(t)})")


# ---------------------------------------------------------------- contraintes du §2
def num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def check_setup(direction, setup, P):
    """Liste des contraintes non respectées (vide si le setup est valide). P = prix de publication."""
    err = []
    s = DIRS[direction]
    if setup.get("version") != VERSION:
        err.append(f"version doit valoir \"{VERSION}\" (reçu {setup.get('version')!r})")
    if setup.get("direction") != direction:
        err.append(f"setup.direction ({setup.get('direction')!r}) différent de la direction du jour ({direction!r})")
    if setup.get("horizon_h") != HORIZON_H:
        err.append(f"horizon_h doit valoir {HORIZON_H} (reçu {setup.get('horizon_h')!r})")
    act = setup.get("activation") if isinstance(setup.get("activation"), dict) else {}
    typ = act.get("type")
    if typ not in TYPES:
        err.append(f"activation.type doit être breakout, pullback ou immediate (reçu {typ!r})")
    t1, t2, inv, lv = setup.get("target1"), setup.get("target2"), setup.get("invalidation"), act.get("level")
    if not num(t1):
        err.append("target1 manquant ou non numérique")
    if t2 is not None and not num(t2):
        err.append("target2 doit être un nombre ou null")
    if not num(inv):
        err.append("invalidation manquante ou non numérique")
    if typ in ("breakout", "pullback") and not num(lv):
        err.append(f"activation.level manquant ou non numérique pour le type {typ}")
    if err or P is None:
        return err
    entry = P if typ == "immediate" else lv
    side = "au-dessus" if s > 0 else "en dessous"
    other = "en dessous" if s > 0 else "au-dessus"
    if not s * (entry - inv) > 0:
        err.append(f"invalidation ({inv}) doit être {other} de l'entrée prévue ({entry})")
    if not s * (t1 - entry) > 0:
        err.append(f"cible 1 ({t1}) doit être {side} de l'entrée prévue ({entry})")
    if t2 is not None and not s * (t2 - t1) > 0:
        err.append(f"cible 2 ({t2}) doit être {side} de la cible 1 ({t1})")
    if typ == "breakout" and not s * (lv - P) > 0:
        err.append(f"breakout : le niveau ({lv}) doit être {side} du prix P ({P}), du côté de la cible")
    if typ == "pullback" and not (s * (P - lv) > 0 and s * (lv - inv) > 0):
        err.append(f"pullback : le niveau ({lv}) doit être {other} du prix P ({P}) et entre P et l'invalidation ({inv})")
    if abs(entry - inv) < MIN_DIST * P:
        err.append(f"distance entrée → invalidation ({abs(entry - inv):.2f}) < 0,5 % de P ({MIN_DIST * P:.2f})")
    if abs(t1 - entry) < MIN_DIST * P:
        err.append(f"distance entrée → cible 1 ({abs(t1 - entry):.2f}) < 0,5 % de P ({MIN_DIST * P:.2f})")
    return err


def parse_record(text):
    try:
        rec = json.loads(text)
    except ValueError as e:
        raise Unreadable(f"JSON illisible : {e}")
    if not isinstance(rec, dict):
        raise Unreadable("l'entrée doit être un objet JSON {date, direction, setup}")
    d = rec.get("date")
    try:
        datetime.strptime(str(d), "%Y-%m-%d")
    except ValueError:
        raise Unreadable(f"date illisible : {d!r} (format AAAA-MM-JJ)")
    if rec.get("direction") not in ("haussier", "baissier", "neutre"):
        raise Unreadable(f"direction illisible : {rec.get('direction')!r} (haussier, baissier ou neutre)")
    if "setup" not in rec or not (rec["setup"] is None or isinstance(rec["setup"], dict)):
        raise Unreadable("setup doit être un objet ou null")
    return rec


def verify(rec, candles_path, now_ms=None):
    """(résultat JSON, code) : code 0 si le setup respecte le §2, 2 sinon ; Unreadable si les bougies manquent."""
    out = {"ok": True, "date": rec["date"], "direction": rec["direction"], "errors": [], "warnings": [], "P": None}
    setup = rec["setup"]
    if rec["direction"] == "neutre":
        if setup is not None:
            out["errors"].append("biais neutre : setup doit valoir null")
    elif setup is None:
        out["warnings"].append("biais orienté sans setup : enregistré, noté « non déclenché » (0 R)")
    else:
        P = None
        try:
            pub = parse_ms(setup.get("published_at"))
        except ValueError as e:
            out["errors"].append(f"published_at : {e}")
            pub = None
        if pub is not None:
            candles = load_candles(candles_path, now_ms)
            P, t, warn = publication_price(candles, pub)
            if warn:
                out["warnings"].append(warn)
            if P is not None:
                out["P"] = {"close": P, "open_ms": t, "open_paris": paris(t)}
            else:
                out["errors"].append("prix de publication P introuvable : aucune bougie avant published_at")
            if paris(pub)[:10] != rec["date"]:
                out["warnings"].append(f"published_at ({paris(pub)}) n'est pas le {rec['date']} (heure de Paris)")
        out["errors"] += check_setup(rec["direction"], setup, P)       # sans P : contrôles de structure seulement
    out["ok"] = not out["errors"]
    return out, (0 if out["ok"] else 2)


def existing_dates(path):
    if not os.path.exists(path):
        return set()
    dates = set()
    with open(path) as f:
        for i, line in enumerate(f, 1):
            if line.strip():
                try:
                    dates.add(json.loads(line)["date"])
                except (ValueError, KeyError, TypeError):
                    raise Unreadable(f"{path}, ligne {i} illisible")
    return dates


def append(path, row):
    """Ajoute une ligne, en mode ajout uniquement (jamais de réécriture ni de troncature)."""
    need_nl = os.path.exists(path) and os.path.getsize(path) > 0 and open(path, "rb").read()[-1:] != b"\n"
    with open(path, "a") as f:
        f.write(("\n" if need_nl else "") + json.dumps(row, ensure_ascii=False) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--record", help="fichier JSON du jour (défaut : stdin)")
    ap.add_argument("--candles", default=DEFAULT_CANDLES, help="hourly.csv ou klines_1h.json")
    ap.add_argument("--file", default=DEFAULT_FILE, help="setups.jsonl (ouvert en ajout)")
    ap.add_argument("--check", action="store_true", help="vérifie et affiche le résultat, n'écrit rien")
    ap.add_argument("--late", action="store_true", help="ligne ajoutée après coup : late: true")
    a = ap.parse_args(argv)
    try:
        text = open(a.record).read() if a.record else sys.stdin.read()
        rec = parse_record(text)
        out, code = verify(rec, a.candles)
    except (Unreadable, OSError) as e:
        print(json.dumps({"ok": False, "errors": [str(e)]}, ensure_ascii=False, indent=1))
        return 3
    if a.check or code:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return code
    try:
        if rec["date"] < START_DATE:
            out["ok"], out["errors"] = False, [f"date {rec['date']} antérieure au départ ({START_DATE})"]
        elif rec["date"] in existing_dates(a.file):
            out["ok"], out["errors"] = False, [f"date {rec['date']} déjà présente dans {a.file} : jamais réécrite"]
    except Unreadable as e:
        print(json.dumps({"ok": False, "errors": [str(e)]}, ensure_ascii=False, indent=1))
        return 3
    if not out["ok"]:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 4
    row = {"date": rec["date"], "direction": rec["direction"], "setup": rec["setup"],
           "recorded_at": paris(int(time.time() * 1000)), "late": bool(a.late), "validated": True}
    append(a.file, row)
    out["written"] = a.file
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
