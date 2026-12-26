"""Live ideas feed for the dashboard: what to buy now, in the US, Singapore and China, and how long to hold.

The rules live in pipeline/picks.py (sized for S$500 a month, at most S$25 lost a trade). This script
runs after picks.py, every 20 minutes while a market is open, and keeps site/data/feed.json:
  - every current idea, with when it first showed up (first_seen) and when it was last confirmed,
  - ideas that dropped off (gone), kept for 14 days,
  - when each market was last checked, and whether it is open now.
The dashboard alerts on any idea id it has not seen before.

usage:
  python3 pipeline/feed.py --open        prints the markets open now (e.g. "US SG"), for the workflow
  python3 pipeline/feed.py [--markets US,SG,CN]   merge picks.json into feed.json for those markets
"""
import json, os, sys, datetime as dt
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
SITE = os.path.join(ROOT, "site", "data")
SESSIONS = {  # local time, weekdays; lunch breaks ignored
    "US": ("America/New_York", (9, 30), (16, 0)),
    "SG": ("Asia/Singapore", (9, 0), (17, 0)),
    "CN": ("America/New_York", (9, 30), (16, 0)),  # Chinese companies listed in the US (BABA, JD, PDD...)
}
NAMES = {"US": "United States", "SG": "Singapore", "CN": "China (US-listed)"}
GATE = {"US": "the S&P 500", "SG": "the Straits Times Index", "CN": "the S&P 500"}
SGT = ZoneInfo("Asia/Singapore")


def is_open(m, now):
    tz, a, b = SESSIONS[m]; t = now.astimezone(ZoneInfo(tz))
    return t.weekday() < 5 and dt.time(*a) <= t.time() <= dt.time(*b)


def open_now(now, grace_min=30):
    """Markets open now, or closed within the last grace_min minutes (to catch the closing prices)."""
    return [m for m in SESSIONS if is_open(m, now) or is_open(m, now - dt.timedelta(minutes=grace_min))]


def norm(x, market, setup):
    """One idea in the feed's shape, from either the per-market picks.json or the older US-only shape."""
    lot = x.get("lot", 1)
    d = dict(ticker=x["ticker"], yahoo=x.get("yahoo", x["ticker"]), name=x.get("name", ""), market=market, setup=x.get("setup", setup),
             action=x.get("action", "Buy"), close=x.get("close"), ccy=x.get("ccy", "USD"), lot=lot,
             size_sgd=x.get("size_sgd"), shares=x.get("shares"), max_loss_sgd=x.get("max_loss_sgd"),
             hold=x.get("hold", ""), hold_days=x.get("hold_days") or ([20, 35] if setup == "weeks" else [21, 180]),
             stop=x.get("stop", x.get("sell_below") or (round(x["close"] * 0.75, 2) if setup == "months" and x.get("close") else None)),
             sell_if=x.get("sell_if", ""), why=x.get("why", ""), too_big=bool(x.get("too_big", False)))
    d["id"] = f"{market}:{d['ticker']}:{d['setup']}"
    return d


def ideas_from_picks(pk):
    out = {}
    if "markets" in pk:
        for m, v in pk["markets"].items():
            out[m] = dict(as_of=v.get("as_of", pk.get("as_of")), ideas=[norm(x, m, x.get("setup", "weeks")) for x in v.get("ideas", [])],
                          gate=dict(above_200d=v.get("gate_above_200d"), above_10m=v.get("gate_above_10m"), months_buy_day=v.get("months_buy_day")))
    else:  # older US-only shape: weeks + months lists
        out["US"] = dict(as_of=pk.get("as_of"), ideas=[norm(x, "US", "weeks") for x in pk.get("weeks", [])] +
                         [norm(x, "US", "months") for x in pk.get("months", [])])
    return out


def main():
    now = dt.datetime.now(dt.timezone.utc)
    if "--open" in sys.argv:
        print(" ".join(open_now(now))); return
    scanned = None
    if "--markets" in sys.argv:
        scanned = [m for m in sys.argv[sys.argv.index("--markets") + 1].split(",") if m]
    pk = json.load(open(os.path.join(SITE, "picks.json")))
    fresh = ideas_from_picks(pk)
    scanned = [m for m in (scanned or fresh.keys()) if m in fresh]
    path = os.path.join(SITE, "feed.json")
    feed = json.load(open(path)) if os.path.exists(path) else {}
    old = {i["id"]: i for i in feed.get("ideas", [])}
    gone = [g for g in feed.get("gone", []) if g.get("gone_at", "") >= (now - dt.timedelta(days=14)).isoformat()]
    checked = feed.get("checked", {})
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    keep = [i for i in old.values() if i["market"] not in scanned]
    for m in scanned:
        checked[m] = dict(at=stamp, as_of=fresh[m]["as_of"])
        ids = set()
        for i in fresh[m]["ideas"]:
            ids.add(i["id"]); prev = old.get(i["id"])
            i["first_seen"] = prev["first_seen"] if prev else stamp
            # an idea that turns from Leader into Buy counts as new for alerts
            i["buy_since"] = (prev.get("buy_since") if prev and prev.get("action") == "Buy" else (stamp if i["action"] == "Buy" else None))
            i["last_seen"] = stamp
            keep.append(i)
        for iid, prev in old.items():
            if prev["market"] == m and iid not in ids:
                gone.append(dict(prev, gone_at=stamp))
    buys = sorted([i for i in keep if i["action"] == "Buy"], key=lambda i: i["buy_since"], reverse=True)
    rest = [i for i in keep if i["action"] != "Buy"]
    out = dict(generated=stamp, budget=pk.get("budget", {}), rules=pk.get("rules", {}),
               markets={m: dict(name=NAMES[m], open=is_open(m, now), checked=checked.get(m), gate_name=GATE[m],
                                gate=(fresh.get(m) or {}).get("gate") or (feed.get("markets", {}).get(m) or {}).get("gate"),
                                setups=[k for k, r in (pk.get("rules") or {}).items() if isinstance(r, dict) and k != "day" and m in r.get("markets", ["US"])]) for m in SESSIONS},
               ideas=buys + rest, gone=sorted(gone, key=lambda g: g["gone_at"], reverse=True)[:40],
               checked=checked)
    json.dump(out, open(path, "w"), indent=1, default=str)
    print(f"feed {stamp}: scanned {scanned}, {len(buys)} buys, {len(rest)} leaders, {len(gone)} gone")


if __name__ == "__main__":
    main()
