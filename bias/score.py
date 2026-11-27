#!/usr/bin/env python3
"""Notation des biais v1 : note les setups de setups.jsonl selon PREREG.md §3 à §6 et IMPLEMENTATION_NOTES.md.

Autonome (un seul fichier, bibliothèque standard, aucun import du dépôt) : il est téléchargé seul et lancé dans le
cloud aussi bien que sur le Mac.

Règles (haussier ; l'inverse pour un baissier) :
- P = clôture de la dernière bougie 1 h complète avant published_at. Fenêtre = bougies d'ouverture ≥ published_at
  et de fin ≤ published_at + 168 h. Bougie manquante (P ou fenêtre) : « non notable », exclu, compté à part.
- breakout : activé à la première clôture au-delà du niveau, entrée = cette clôture ; invalidation touchée avant ou
  dans la bougie d'activation : « invalidé sans activation » (0 R).
- pullback : activé au premier contact (mèche), entrée = le niveau.
- immediate : entrée = ouverture de la première bougie de la fenêtre, cible et invalidation jugées dès cette bougie.
- Cible 1 et invalidation sur les mèches, à partir de la bougie qui suit l'activation ; les deux dans la même
  bougie : invalidé. tenu = (cible 1 − entrée) ÷ (entrée − invalidation) ; invalidé = −1 ; non résolu = (dernière
  clôture − entrée) ÷ (entrée − invalidation) ; invalidé sans activation et non déclenché = 0.
- Setup orienté null ou qui ne respecte pas le §2 avec ce P : « non déclenché » (0 R, miroir 0 R), quel que soit
  validated. Neutres exclus, comptés à part. Lignes late incluses. Setup null : fenêtre comptée depuis recorded_at.
- Références : miroir (chaque niveau L devient 2P − L, sens opposé, même activation), pile ou face
  ((R + R_miroir) ÷ 2), momentum 7 jours (version haussière si P > clôture 168 h plus tôt, baissière sinon),
  toujours haussier. Cible 2 : descriptive (touchée ou non à partir de la bougie de la cible 1).

Usage :
  python3 score.py --json --setups setups.jsonl --candles hourly.csv [--as-of 2026-12-05T09:00:00+01:00] [--out scores.json]
  python3 score.py --decision [--force]      test T54 ; refusé avant le 30/01/2027 ou sous 60 setups orientés notés,
                                             sauf --force (analyse forcée du 27/03/2027). Écrit la ligne T54 dans
                                             research/out/tests_log.csv (une seule fois).
Le mode normal ne donne jamais de p-valeur.

Codes de sortie : 0 ok ; 3 entrée illisible ou fichier de bougies absent ; 4 --decision refusé."""
import argparse, csv, json, math, os, random, sys, time
from datetime import datetime, timedelta, timezone

START_DATE = "2026-11-28"      # premier récap noté : PREREG.md commité le 27/11/2026 à 17:38 (heure de Paris)
VERSION = "v1"
HORIZON_H = 168
MIN_DIST = 0.005
H = 3600_000
DIRS = {"haussier": 1, "baissier": -1}
TYPES = ("breakout", "pullback", "immediate")
DECISION_DATE = "2027-01-30"
FORCED_DATE = "2027-03-27"
MIN_N = 60
BLOCK, DRAWS, SEED = 7, 10_000, 20261127
OUTCOMES = ("tenu", "invalidé", "non résolu", "invalidé sans activation", "non déclenché", "neutre", "non notable")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DEFAULT_CANDLES = os.path.join(ROOT, "data", "market", "klines_1h.json")
DEFAULT_SETUPS = os.path.join(HERE, "setups.jsonl")
DEFAULT_LOG = os.path.join(ROOT, "research", "out", "tests_log.csv")


class Unreadable(Exception):
    pass


# ---------------------------------------------------------------- heure de Paris, sans dépendre de tzdata
def _last_sunday(y, m):
    d = datetime(y, m + 1, 1, tzinfo=timezone.utc) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def paris_offset(ms):
    t = datetime.fromtimestamp(ms / 1000, timezone.utc)
    return 2 if _last_sunday(t.year, 3).replace(hour=1) <= t < _last_sunday(t.year, 10).replace(hour=1) else 1


def paris(ms):
    return datetime.fromtimestamp(ms / 1000, timezone(timedelta(hours=paris_offset(ms)))).isoformat(timespec="seconds")


def parse_ms(s):
    if not isinstance(s, str):
        raise ValueError("instant ISO 8601 attendu")
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError(f"instant sans fuseau : {s!r}")
    return int(d.timestamp() * 1000)


# ---------------------------------------------------------------- bougies
def load_candles(path, now_ms):
    """{open_ms: (open, high, low, close)} des bougies 1 h complètes à now_ms (open + 1 h ≤ now)."""
    if not os.path.exists(path):
        raise Unreadable(f"fichier de bougies absent : {path}")
    try:
        if path.endswith(".json"):
            rows = [(int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in json.load(open(path))]
        else:
            with open(path, newline="") as f:
                rows = [(int(r["open_ms"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]))
                        for r in csv.DictReader(f)]
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise Unreadable(f"fichier de bougies illisible ({path}) : {e}")
    return {t: (o, h, l, c) for t, o, h, l, c in rows if t + H <= now_ms}


def load_setups(path):
    if not os.path.exists(path):
        raise Unreadable(f"fichier de setups absent : {path}")
    out = []
    with open(path) as f:
        for i, line in enumerate(f, 1):
            if line.strip():
                try:
                    r = json.loads(line)
                    r["date"], r["direction"]
                except (ValueError, KeyError, TypeError):
                    raise Unreadable(f"{path}, ligne {i} illisible")
                out.append(r)
    return sorted(out, key=lambda r: r["date"])


# ---------------------------------------------------------------- contraintes du §2 (copie de record_setup.py)
def num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def check_setup(direction, setup, P):
    """Vrai si le setup respecte le §2 avec ce P."""
    s = DIRS[direction]
    act = setup.get("activation") if isinstance(setup.get("activation"), dict) else {}
    typ, lv = act.get("type"), act.get("level")
    t1, t2, inv = setup.get("target1"), setup.get("target2"), setup.get("invalidation")
    if setup.get("version") != VERSION or setup.get("direction") != direction or setup.get("horizon_h") != HORIZON_H \
            or typ not in TYPES or not num(t1) or not num(inv) or (t2 is not None and not num(t2)) \
            or (typ != "immediate" and not num(lv)):
        return False
    entry = P if typ == "immediate" else lv
    return (s * (entry - inv) > 0 and s * (t1 - entry) > 0 and (t2 is None or s * (t2 - t1) > 0)
            and (typ != "breakout" or s * (lv - P) > 0)
            and (typ != "pullback" or (s * (P - lv) > 0 and s * (lv - inv) > 0))
            and abs(entry - inv) >= MIN_DIST * P and abs(t1 - entry) >= MIN_DIST * P)


# ---------------------------------------------------------------- notation d'un scénario
def run(s, typ, lv, t1, t2, inv, win):
    """(issue, R, cible 2 touchée) d'un scénario de sens s sur la fenêtre win = [(o, h, l, c)]."""
    adv = (lambda k: k[2]) if s > 0 else (lambda k: k[1])           # mèche défavorable (bas pour un long)
    fav = (lambda k: k[1]) if s > 0 else (lambda k: k[2])
    if typ == "immediate":
        entry, start = win[0][0], 0
    else:
        act = None
        for i, k in enumerate(win):
            if typ == "breakout":
                if s * (inv - adv(k)) >= 0:                           # avant ou dans la bougie d'activation
                    return "invalidé sans activation", 0.0, None
                if s * (k[3] - lv) > 0:
                    act, entry = i, k[3]
                    break
            else:                                                     # pullback : premier contact
                if s * (lv - adv(k)) >= 0:
                    act, entry = i, lv
                    break
        if act is None:
            return "non déclenché", 0.0, None
        start = act + 1
    risk = s * (entry - inv)
    if risk <= 0:                                                     # immediate ouvert au-delà de l'invalidation
        return "invalidé", -1.0, None
    for i in range(start, len(win)):
        k = win[i]
        if s * (inv - adv(k)) >= 0:                                   # touche (avec ou sans la cible) : invalidé
            return "invalidé", -1.0, None
        if s * (fav(k) - t1) >= 0:
            hit2 = None if t2 is None else any(s * (fav(x) - t2) >= 0 for x in win[i:])
            return "tenu", s * (t1 - entry) / risk, hit2
    return "non résolu", s * (win[-1][3] - entry) / risk, None


def scenario(setup, s, P, mirror=False):
    act = setup["activation"]
    f = (lambda x: None if x is None else 2 * P - x) if mirror else (lambda x: x)
    return (-s if mirror else s), act["type"], f(act.get("level")), f(setup["target1"]), f(setup.get("target2")), \
        f(setup["invalidation"])


def ref_ms(rec):
    """Instant de référence de la fenêtre : published_at, sinon recorded_at, sinon le jour à 09:00 (Paris)."""
    for v in ((rec.get("setup") or {}).get("published_at"), rec.get("recorded_at")):
        try:
            return parse_ms(v)
        except (ValueError, TypeError):
            pass
    d = datetime.strptime(rec["date"], "%Y-%m-%d").replace(hour=9, tzinfo=timezone.utc)
    return int(d.timestamp() * 1000) - paris_offset(int(d.timestamp() * 1000)) * H


def evaluate(rec, candles, as_of):
    """Note d'une ligne de setups.jsonl. status : neutre | ouvert | non notable | noté."""
    ref = ref_ms(rec)
    end = ref + HORIZON_H * H
    first = -(-ref // H) * H
    opens = list(range(first, end - H + 1, H))
    out = {"date": rec["date"], "direction": rec["direction"], "late": bool(rec.get("late")),
           "window_end_ms": opens[-1] + H, "outcome": None, "r": None, "r_mirror": None, "r_momentum": None,
           "r_always_long": None, "target2_hit": None, "type": None, "confidence": None}
    if rec["direction"] not in DIRS:
        out.update(status="neutre", outcome="neutre")
        return out
    if as_of < out["window_end_ms"]:
        out["status"] = "ouvert"
        return out
    setup = rec.get("setup")
    if not isinstance(setup, dict):
        out.update(status="noté", outcome="non déclenché", r=0.0, r_mirror=0.0, r_momentum=0.0, r_always_long=0.0)
        return out
    out["confidence"] = setup.get("confidence")
    out["type"] = (setup.get("activation") or {}).get("type") if isinstance(setup.get("activation"), dict) else None
    p_open = ref // H * H - H
    if p_open not in candles or any(t not in candles for t in opens):
        out.update(status="non notable", outcome="non notable")
        return out
    P = candles[p_open][3]
    s = DIRS[rec["direction"]]
    if not check_setup(rec["direction"], setup, P):
        out.update(status="noté", outcome="non déclenché", r=0.0, r_mirror=0.0, r_momentum=0.0, r_always_long=0.0,
                   invalid=True)
        return out
    win = [candles[t] for t in opens]
    o, r, hit2 = run(*scenario(setup, s, P), win)
    _, rm, _ = run(*scenario(setup, s, P, mirror=True), win)
    r, rm = round(r, 4), round(rm, 4)
    past = candles.get(p_open - HORIZON_H * H)
    mom = None if past is None else (1 if P > past[3] else -1)
    out.update(status="noté", outcome=o, r=r, r_mirror=rm, target2_hit=hit2, P=P,
               r_momentum=None if mom is None else (r if mom == s else rm), r_always_long=r if s > 0 else rm)
    return out


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 4) if xs else None


def summary(rows, as_of):
    scored = [x for x in rows if x["status"] == "noté"]
    counts = {k: 0 for k in OUTCOMES}
    for x in rows:
        if x["outcome"]:
            counts[x["outcome"]] += 1
    week = [x for x in rows if x["status"] in ("noté", "non notable", "neutre")
            and as_of - 7 * 24 * H < x["window_end_ms"] <= as_of]
    return {"as_of": paris(as_of), "n_total": len(rows), "n_scored": len(scored),
            "n_open": sum(x["status"] == "ouvert" for x in rows), "outcomes": counts,
            "r_mean_published": mean(x["r"] for x in scored), "r_mean_mirror": mean(x["r_mirror"] for x in scored),
            "r_mean_momentum": mean(x["r_momentum"] for x in scored),
            "r_mean_always_long": mean(x["r_always_long"] for x in scored),
            "this_week": [{"date": x["date"], "direction": x["direction"], "outcome": x["outcome"], "r": x["r"],
                           "r_mirror": x["r_mirror"]} for x in week]}


# ---------------------------------------------------------------- test T54
def bootstrap(d, draws=DRAWS, block=BLOCK, seed=SEED):
    """Moyennes bootstrap de d : blocs mobiles de `block` valeurs consécutives, non circulaires, tirés avec remise,
    concaténés puis tronqués à n."""
    n = len(d)
    b = min(block, n)
    rng = random.Random(seed)
    k = math.ceil(n / b)
    means = []
    for _ in range(draws):
        sample = []
        for _ in range(k):
            i = rng.randrange(n - b + 1)
            sample.extend(d[i:i + b])
        means.append(sum(sample[:n]) / n)
    return means


def percentile(sorted_xs, q):
    """Percentile par interpolation linéaire entre rangs (q dans [0, 1])."""
    pos = q * (len(sorted_xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (pos - lo)


def t54(rows):
    scored = sorted((x for x in rows if x["status"] == "noté"), key=lambda x: x["date"])
    d = [x["r"] - x["r_mirror"] for x in scored]
    md = sum(d) / len(d)
    means = bootstrap(d)
    p = sum(m - md >= md for m in means) / len(means)
    srt = sorted(means)
    lo, hi = percentile(srt, 0.05), percentile(srt, 0.95)
    r_pub = sum(x["r"] for x in scored) / len(scored)
    verdict = "validé" if p < 0.05 and r_pub > 0 else "pire que le hasard" if hi < 0 else "non concluant"
    return {"n": len(d), "mean_d": round(md, 6), "p": round(p, 6), "ci90": [round(lo, 6), round(hi, 6)],
            "r_mean_published": round(r_pub, 6), "verdict": verdict, "draws": DRAWS, "block": BLOCK, "seed": SEED}


def write_log(path, res, as_of):
    if os.path.exists(path):
        with open(path, newline="") as f:
            if any(r.get("test") == "T54" for r in csv.DictReader(f)):
                raise PermissionError(f"T54 figure déjà dans {path} : la décision n'est écrite qu'une fois")
    new = not os.path.exists(path)
    run_id = datetime.fromtimestamp(as_of / 1000, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["run", "test", "famille_holm", "description", "statistique", "p_brute"])
        w.writerow([run_id, "T54", "bias_v1",
                    f"bias v1 : moyenne de D = R_publié − R_miroir > 0 (bootstrap blocs {BLOCK} ; n={res['n']})",
                    res["mean_d"], res["p"]])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--setups", default=DEFAULT_SETUPS)
    ap.add_argument("--candles", default=DEFAULT_CANDLES, help="hourly.csv ou klines_1h.json")
    ap.add_argument("--as-of", help="instant ISO 8601 (défaut : maintenant)")
    ap.add_argument("--json", action="store_true", help="sortie JSON")
    ap.add_argument("--out", help="écrit aussi la sortie JSON dans ce fichier")
    ap.add_argument("--decision", action="store_true", help="test T54 (à la date de décision seulement)")
    ap.add_argument("--force", action="store_true", help="avec --decision : analyse forcée du 27/03/2027")
    ap.add_argument("--tests-log", default=DEFAULT_LOG, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    try:
        as_of = parse_ms(a.as_of) if a.as_of else int(time.time() * 1000)
        recs = load_setups(a.setups)
        candles = load_candles(a.candles, as_of)
    except (Unreadable, ValueError, OSError) as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return 3
    rows = [evaluate(r, candles, as_of) for r in recs]
    out = summary(rows, as_of)
    if a.decision:
        if not a.force and (paris(as_of)[:10] < DECISION_DATE or out["n_scored"] < MIN_N):
            print(json.dumps({"error": f"--decision refusé : il faut as_of ≥ {DECISION_DATE} et au moins {MIN_N} "
                                       f"setups orientés notés (as_of {paris(as_of)[:10]}, n = {out['n_scored']}) ; "
                                       f"--force pour l'analyse forcée du {FORCED_DATE}"}, ensure_ascii=False))
            return 4
        if not out["n_scored"]:
            print(json.dumps({"error": "--decision : aucun setup orienté noté"}, ensure_ascii=False))
            return 4
        res = t54(rows)
        try:
            write_log(a.tests_log, res, as_of)
        except PermissionError as e:
            print(json.dumps({"error": str(e)}, ensure_ascii=False))
            return 4
        out["decision"] = res
    if a.out:
        with open(a.out, "w") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
            f.write("\n")
    if a.json or a.decision:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    scored = [x for x in rows if x["status"] == "noté"]
    coin = mean((x["r"] + x["r_mirror"]) / 2 for x in scored)
    t2 = [x["target2_hit"] for x in scored if x["target2_hit"] is not None]
    print(f"Notation des biais v1 au {out['as_of']} : {out['n_total']} lignes, {out['n_scored']} notées, "
          f"{out['n_open']} en cours")
    print("Issues : " + ", ".join(f"{k} {v}" for k, v in out["outcomes"].items()))
    print(f"R moyen : publié {out['r_mean_published']}, miroir {out['r_mean_mirror']}, pile ou face {coin}, "
          f"momentum 7 j {out['r_mean_momentum']}, toujours haussier {out['r_mean_always_long']}")
    print(f"Cible 2 (descriptif) : touchée {sum(t2)} fois sur {len(t2)} setups tenus avec une cible 2")
    for x in out["this_week"]:
        print(f"  {x['date']} {x['direction']} : {x['outcome']}, R {x['r']}, miroir {x['r_mirror']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
