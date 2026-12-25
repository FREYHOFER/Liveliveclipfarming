"""Numbers in, next weighting out. Variants are only compared inside their own test, never across different clips."""
import csv
import math

from .errors import UsageProblem
from .manifest import now, read, write
from .variants import METRICS

COLUMNS = ["recorded_at", "metrics_id", "platform", "hours", "views", "watch_s", "hold3", "likes", "shares", "follows",
           "comments", "url", "note"]
PLATFORMS = ("instagram", "tiktok", "youtube", "facebook")
PRIOR = 2.0            # a single test moves a weight only a little
LIMITS = (0.6, 1.6)    # learned factors never switch a criterion off or let it dominate
MANUAL_GAIN = math.log(1.2)  # a winner entered by hand without numbers counts like +20 %


def experiments(data):
    return {e["experiment"]: e for e in (read(p) for p in sorted((data / "experimente").glob("*.json")))}


def register(data, manifest):
    """Keep the definition of a test next to its numbers, so the large video folder may be deleted later."""
    folder = data / "experimente"
    folder.mkdir(parents=True, exist_ok=True)
    write(folder / f"{manifest['experiment']}.json", {
        "experiment": manifest["experiment"], "created": manifest["created"], "variable": manifest["test"]["variable"],
        "metrics": manifest["test"]["metrics"], "hypothesis": manifest["test"]["hypothesis"], "winner": None,
        "variants": [{k: v[k] for k in ("id", "metrics_id", "value", "length_s", "hook", "settings", "opening")}
                     for v in manifest["variants"]]})


def separator(file):
    """A German Excel saves the same table with semicolons."""
    with file.open(encoding="utf-8-sig") as f:
        return ";" if ";" in f.readline() else ","


def rows(data):
    file = data / "metriken.csv"
    if not file.is_file():
        return []
    with file.open(encoding="utf-8-sig", newline="") as f:
        found = list(csv.DictReader(f, delimiter=separator(file)))
    if found and not set(COLUMNS[:5]) <= set(found[0]):
        raise UsageProblem(f"{file}: Kopfzeile fehlt oder wurde geändert.", "Erwartet: " + ",".join(COLUMNS))
    for number, row in enumerate(found, 2):
        try:
            for key in COLUMNS[3:11]:
                row[key] = float(row[key].replace(",", ".")) if row.get(key) else None
        except (ValueError, AttributeError):
            raise UsageProblem(f"{file}: Zeile {number} enthält in „{key}“ keine Zahl.") from None
    return found


def find_variant(data, metrics_id):
    for experiment in experiments(data).values():
        for variant in experiment["variants"]:
            if variant["metrics_id"] == metrics_id:
                return experiment, variant
    raise UsageProblem(f"Unbekannte Metrik-ID: {metrics_id}", "Die IDs stehen in posting.md und unter „metrics show“.")


def add(data, metrics_id, platform, hours, views, watch_s=None, hold3=None, likes=0, shares=0, follows=0, comments=0,
        url="", note=""):
    _, variant = find_variant(data, metrics_id)
    if min(x for x in (hours, views, watch_s, hold3, likes, shares, follows, comments) if x is not None) < 0:
        raise UsageProblem("Negative Zahlen sind nicht möglich.")
    if max(likes, shares, follows) > views:
        raise UsageProblem("Likes, Shares und Follows können nicht größer sein als die Views.")
    if watch_s is not None and watch_s > 3 * variant["length_s"]:
        raise UsageProblem(f"{watch_s:g} s Wiedergabedauer passt nicht zu einem Clip von {variant['length_s']:g} s.",
                           "Gefragt ist die durchschnittliche Wiedergabedauer je View, nicht die gesamte.")
    if hold3 is not None and not 1 < hold3 <= 100:
        raise UsageProblem("--hold3 ist eine Prozentzahl, z. B. 62.")
    data.mkdir(parents=True, exist_ok=True)
    file, values = data / "metriken.csv", dict(recorded_at=now(), metrics_id=metrics_id, platform=platform, hours=hours,
                                               views=views, watch_s=watch_s, hold3=hold3, likes=likes, shares=shares,
                                               follows=follows, comments=comments, url=url, note=note)
    fresh = not file.is_file()
    with file.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, COLUMNS, delimiter="," if fresh else separator(file))
        if fresh:
            writer.writeheader()
        writer.writerow(values)


def value(row, metric, rules):
    if metric == "engagement":
        points = sum((row[k] or 0) * rules[r] for k, r in (("likes", "like_points"), ("shares", "share_points"),
                                                           ("follows", "follow_points")))
        return 1000 * points / row["views"] if row["views"] else None
    return row[metric]


def evaluate(experiment, table, rules):
    """One result per platform: {"platform", "status", "winner", "metric", "values", "lift", "why"}."""
    out = []
    for platform in sorted({r["platform"] for r in table}):
        latest = {}
        for row in table:  # the longest measurement of each variant counts
            if row["platform"] == platform and row["hours"] >= latest.get(row["metrics_id"], {"hours": -1})["hours"]:
                latest[row["metrics_id"]] = row
        mine = [latest.get(v["metrics_id"]) for v in experiment["variants"]]
        if not any(mine):
            continue
        result = {"platform": platform, "status": "open", "winner": None, "metric": None, "values": {}, "lift": None}
        out.append(result)
        if not all(mine):
            missing = [v["id"] for v, row in zip(experiment["variants"], mine) if not row]
            result["why"] = f"Zahlen für Variante {', '.join(missing)} fehlen."
            continue
        fewest = min(row["views"] or 0 for row in mine)
        spread = max(row["hours"] for row in mine) - min(row["hours"] for row in mine)
        metric = next((m for m in experiment["metrics"] if all(value(r, m, rules) for r in mine)), None)
        if not metric:
            result["why"] = f"Für jede Variante fehlt: {' oder '.join(METRICS[m] for m in experiment['metrics'])}."
            continue
        found = {v["id"]: value(row, metric, rules) for v, row in zip(experiment["variants"], mine)}
        order = sorted(found, key=found.get, reverse=True)
        lift = found[order[0]] / found[order[1]] - 1
        result.update(metric=metric, values={k: round(v, 3) for k, v in found.items()}, lift=round(lift, 3))
        if fewest < rules["min_views"]:
            result["why"] = f"Zu wenig Views ({fewest:g} von {rules['min_views']:g})."
        elif spread > rules["max_hours_apart"]:
            result["why"] = f"Messzeitpunkte liegen {spread:g} Stunden auseinander."
        elif lift < rules["min_lift"]:
            result.update(status="tie", why=f"Vorsprung nur {100 * lift:.0f} %, das kann Zufall sein.")
        else:
            result.update(status="winner", winner=order[0], why=f"{order[0]} liegt {100 * lift:.0f} % vorn ({METRICS[metric]}).")
    return out


def set_winner(data, experiment_id, variant, reason):
    experiment = experiments(data).get(experiment_id)
    if not experiment:
        raise UsageProblem(f"Unbekannter Test: {experiment_id}", "Alle Tests zeigt: python -m clipfarm metrics show")
    if variant not in [v["id"] for v in experiment["variants"]]:
        raise UsageProblem(f"{experiment_id} hat keine Variante {variant}.")
    experiment["winner"] = {"variant": variant, "reason": reason, "at": now()}
    write(data / "experimente" / f"{experiment_id}.json", experiment)


def gains(experiment, results):
    """{variant: log advantage over A}, averaged over platforms. A hand-picked winner overrides the numbers."""
    control, others = experiment["variants"][0]["id"], [v["id"] for v in experiment["variants"][1:]]
    if experiment.get("winner"):
        best = experiment["winner"]["variant"]
        return {v: MANUAL_GAIN if v == best else -MANUAL_GAIN if best == control else 0.0 for v in others}
    done = [r for r in results if r["status"] in ("winner", "tie")]
    if not done:
        return {}
    return {v: sum(max(-0.7, min(0.7, math.log(r["values"][v] / r["values"][control]))) for r in done) / len(done)
            for v in others}


def learn(data, cfg):
    """Turn finished tests into factors for hook criteria (entry tests) and caption styles (style tests)."""
    table, criteria, styles, tests, evidence = rows(data), {}, {}, {}, []
    for experiment in experiments(data).values():
        found = gains(experiment, evaluate(experiment, table, cfg["decision"]))
        if not found:
            continue
        control = experiment["variants"][0]
        for variant in experiment["variants"][1:]:
            gain = found[variant["id"]]
            evidence.append({"experiment": experiment["experiment"], "variable": experiment["variable"],
                             "a": control["value"], "b": variant["value"], "gain": round(math.exp(gain) - 1, 3),
                             "manual": bool(experiment.get("winner"))})
            if experiment["variable"] == "style":
                for name, part in ((variant["settings"]["style"], gain / 2), (control["settings"]["style"], -gain / 2)):
                    total, weight = styles.get(name, (0, 0))
                    styles[name] = (total + part, weight + 1)
                    tests[name] = tests.get(name, 0) + 1
            elif experiment["variable"] == "entry":
                for key, had in control["opening"].items():
                    change = variant["opening"][key] - had
                    if abs(change) >= 0.25:
                        direction = -1 if cfg["weights"][key] < 0 else 1  # a harmful penalty criterion weighs more
                        total, weight = criteria.get(key, (0, 0))
                        criteria[key] = (total + gain * change * direction, weight + abs(change))

    def factors(found):
        return {k: round(max(LIMITS[0], min(LIMITS[1], math.exp(total / (weight + PRIOR)))), 3)
                for k, (total, weight) in sorted(found.items())}
    return {"updated": now(), "criteria": factors(criteria), "styles": factors(styles), "tests": tests,
            "evidence": evidence}


def learned(data):
    file = data / "gelernt.json"
    return read(file) if file.is_file() else {"criteria": {}, "styles": {}, "tests": {}}


def next_test(data):
    """The variable with the fewest finished or running tests comes next."""
    count = {name: 0 for name in ("entry", "style", "headline", "length", "motion")}
    for experiment in experiments(data).values():
        if experiment["variable"] in count:
            count[experiment["variable"]] += 1
    return min(count, key=count.get)

