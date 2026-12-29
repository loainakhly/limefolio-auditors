"""Rebuilds feed.json, the one file the app reads. A failed source keeps its last good records."""
import json, re, time
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import requests
import london, reports, sources

DATA = Path(__file__).with_name("data")
FEED = Path(__file__).with_name("feed.json")
# The app shows these four as logos. "current" is Deloitte.
FEED_IDS = {"current": "Deloitte", "pwc": "PwC", "ey": "EY", "kpmg": "KPMG"}
PATTERNS = {
    "Deloitte": r"\bdeloitte\b|בריטמן\s*אלמגור\s*ז[ו]?הר",
    "PwC": r"\bpwc\b|\bprice\s*waterhouse(?:\s*coopers)?\b|\bkesselman\s*(?:&|and)\s*kesselman\b|קסלמן",
    "EY": r"\bey\b|\bernst\s*(?:&|and)\s*young\b|\bkost forer\b|קוסט פורר",
    "KPMG": r"\bkpmg\b|\bsomekh chaikin\b|סומך חייקין",
}


def load(name, empty=None):
    path = DATA / name
    return json.loads(path.read_text()) if path.exists() else empty


def save(name, value):
    (DATA / name).write_text(json.dumps(value, ensure_ascii=False, indent=0, sort_keys=True) + "\n")


def network(auditor):
    return next((k for k, p in PATTERNS.items() if re.search(p, " ".join(auditor.casefold().split()))), None)


def look(job):
    """One umbrella's newest annual report."""
    name, urls = job
    best = None
    for url in urls:
        try:
            r = requests.get(url, timeout=(5, 60), headers={"User-Agent": "Mozilla/5.0"})
            if not r.ok or r.content[:4] != b"%PDF": continue
            found = reports.signer(reports.pages(r.content), name)
        except Exception:
            continue
        if found and (not best or found[1] > best[1]): best = [*found, url]
    return name, best


def refresh_london(issues):
    funds = load("london.json", {})
    umbrellas = load("umbrellas.json", {})
    try:
        listed = london.funds()
        new = london.symbols([k for k in listed if not funds.get(k, {}).get("symbols")], time.monotonic() + 1200)
        funds = {k: {"name": name, "umbrella": london.umbrella(name),
                     "symbols": new.get(k) or funds.get(k, {}).get("symbols", [])} for k, name in listed.items()}
        save("london.json", funds)
    except Exception as e:
        issues["london"] = str(e)[:160]
    jobs = []
    for name in sorted({f["umbrella"] for f in funds.values() if f["umbrella"]}):
        row = umbrellas.get(name, {})
        # A yearly report: look again once a new one can be out.
        if row.get("end", "") > (date.today() - timedelta(days=425)).isoformat(): continue
        isins = sorted(k for k, f in funds.items() if f["umbrella"] == name)
        tries = [isins[0], isins[len(isins) // 2], isins[-1]]
        jobs.append((name, row.get("reports", []) + [f"https://docs.extraetf.com/download/{i}/en/AR/" for i in dict.fromkeys(tries)]))
    with ProcessPoolExecutor(4) as pool:
        for name, found in pool.map(look, jobs):
            row = umbrellas.setdefault(name, {})
            if found and found[1] > row.get("end", ""):
                row.update(auditor=found[0], end=found[1], source=found[2])
    save("umbrellas.json", umbrellas)
    return funds, umbrellas


def london_auditors(funds, umbrellas):
    """Symbol: (auditor, year end, source). Two years without a new report is unknown again."""
    oldest = (date.today() - timedelta(days=760)).isoformat()
    out, clash = {}, set()
    for f in funds.values():
        row = umbrellas.get(f["umbrella"] or "", {})
        for symbol in f["symbols"]:
            key = symbol + ".L"
            value = (row["auditor"], row["end"], row["source"]) if row.get("end", "") >= oldest else None
            if key in out and (out[key] or [None])[0] != (value or [None])[0]: clash.add(key)
            out[key] = value
    return {k: v for k, v in out.items() if v and k not in clash}


def main():
    start, now = time.monotonic(), datetime.now(timezone.utc).isoformat()
    issues = {}
    us, tase, state = load("us.json", {}), load("tase.json"), load("state.json", {"seen": {}, "umbrellaReports": {}})
    try:
        fresh, _ = sources.us_feed()
        if len(fresh) < len(us) * .9: raise ValueError("Incomplete issuer coverage")
        us.update({k: [v[4], v[1]] for k, v in fresh.items()})
        save("us.json", us)
    except Exception as e:
        issues["us"] = str(e)[:160]
    rows = {k: v[:5] for k, v in tase.items()}
    try: sources.israel(rows, state["seen"], start + 600)
    except Exception as e: issues["maya"] = str(e)[:160]
    try:
        state["etf"] = rows
        sources.foreign(state, start + 900)
    except Exception as e: issues["foreign"] = str(e)[:160]
    finally: state.pop("etf", None)
    state["seen"] = dict(list(state["seen"].items())[-800:])
    tase = {k: [*rows[k], tase[k][5]] for k in tase}
    save("tase.json", tase)
    save("state.json", state)
    funds, umbrellas = refresh_london(issues)
    lse = london_auditors(funds, umbrellas)

    flags = {k: set() for k in FEED_IDS}
    ids = {firm: k for k, firm in FEED_IDS.items()}
    everyone = {k: v[0] for k, v in us.items()} | {k: v[0] for k, v in tase.items()} | {k: v[0] for k, v in lse.items()}
    for symbol, auditor in everyone.items():
        firm = network(auditor)
        if firm: flags[ids[firm]].add(symbol)
    if any(len(v) < 500 for v in flags.values()): raise ValueError("Incomplete network coverage")
    FEED.write_text(json.dumps({"rows": [{"$id": k, "generated": now, "schema": 1, "flags": sorted(v)}
                                         for k, v in flags.items()]}, separators=(",", ":")) + "\n")
    blank = sorted({f["umbrella"] or "no umbrella" for f in funds.values()} - {k for k, v in umbrellas.items() if v.get("end")})
    print(json.dumps({"us": len(us), "tase": len(tase), "london": len(lse), "issues": issues, "blank": blank}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
