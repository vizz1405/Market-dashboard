"""Buy / Hold / Sell notes for Vizz's real POEMS holdings, kept locked.

site/data/private/trades.enc holds the trades, encrypted in the browser with the passphrase
(PBKDF2-SHA256 + AES-GCM). The passphrase reaches this script only as the GitHub secret TRADES_KEY.
The notes are written back encrypted to site/data/private/alerts.enc, so the public repo and site
never hold readable holdings. Without the secret or the file, the script does nothing.

Rules (unchanged project rules, applied per holding):
  Swing:      Sell if the close is 15% or more below the average cost, or after 60 trading days. Else Hold.
  Day trade:  still open on a later day -> Sell at the open.
  Long-term:  Sell when that market's month-end trend rule says sell (US S&P dual, SGX and China A
              10-month average) or on a watchlist sell flag; Sell part on a watchlist take-profit flag,
              or when up 30%+ (check analyst upside is under 10% before selling half). Else Hold.
  Buy ideas:  today's swing picks and this month's long-term buy, if not already held.
usage: TRADES_KEY=... python3 pipeline/holdings.py
"""
import base64, json, os, sys, time, urllib.request, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
SITE = os.path.join(ROOT, "site", "data"); PRIV = os.path.join(SITE, "private")
ITER = 250_000


def b64d(s): return base64.b64decode(s)
def b64e(b): return base64.b64encode(b).decode()


def key_for(pw, salt):
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    return PBKDF2HMAC(hashes.SHA256(), 32, salt, ITER).derive(pw.encode())


def decrypt(blob, pw):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return json.loads(AESGCM(key_for(pw, b64d(blob["salt"]))).decrypt(b64d(blob["iv"]), b64d(blob["ct"]), None))


def encrypt(obj, pw):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, iv = os.urandom(16), os.urandom(12)
    ct = AESGCM(key_for(pw, salt)).encrypt(iv, json.dumps(obj).encode(), None)
    return dict(v=1, kdf="pbkdf2-sha256", iter=ITER, salt=b64e(salt), iv=b64e(iv), ct=b64e(ct))


def yahoo_symbol(t, market):
    if market == "SGX": return t if "." in t else t + ".SI"
    if market == "CN": return t if "." in t else t + (".SS" if t.startswith(("6", "9")) else ".SZ")
    return t


def closes(sym):
    for h in ("query2", "query1"):
        try:
            r = json.load(urllib.request.urlopen(urllib.request.Request(
                f"https://{h}.finance.yahoo.com/v8/finance/chart/{sym}?range=1y&interval=1d", headers={"User-Agent": "Mozilla/5.0"}), timeout=30))["chart"]["result"][0]
            return [(dt.datetime.utcfromtimestamp(t).date(), c) for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c is not None]
        except Exception:
            time.sleep(1)
    return []


def holdings(trades):
    m = {}
    for t in sorted(trades, key=lambda x: (x["date"], x.get("created", ""))):
        h = m.setdefault(t["ticker"], dict(ticker=t["ticker"], market=t["market"], ccy=t["ccy"], horizon=t["horizon"], shares=0.0, cost=0.0, realised=0.0, first=t["date"]))
        fees = float(t.get("fees") or 0); q = float(t["shares"]); p = float(t["price"])
        if t["side"] == "buy":
            if h["shares"] <= 1e-9: h["first"], h["horizon"] = t["date"], t["horizon"]
            h["cost"] += q * p + fees; h["shares"] += q
        else:
            avg = h["cost"] / h["shares"] if h["shares"] else 0; q = min(q, h["shares"])
            h["realised"] += q * (p - avg) - fees; h["cost"] -= avg * q; h["shares"] -= q
    return list(m.values())


def notes(trades, today):
    ov = json.load(open(os.path.join(SITE, "overview.json")))
    trend = {c["label"]: c["signal"] for c in ov["plan"]}
    flip = {}
    for lab, key, rule in (("US", "sp500", "Dual (average and momentum)"), ("SGX", "sti", "10-month average"), ("China A", "shanghai_composite", "10-month average")):
        try: flip[lab] = next(r["last_change"] for r in json.load(open(os.path.join(SITE, f"m_{key}.json")))["rules"] if r["name"] == rule)
        except Exception: flip[lab] = ""
    mkt = {"US": "US", "SGX": "SGX", "CN": "China A"}
    wl = {t["ticker"]: t for t in json.load(open(os.path.join(SITE, "watchlist.json")))["tickers"]}
    sw = json.load(open(os.path.join(SITE, "swing.json")))
    pk_path = os.path.join(SITE, "picks.json")
    pk = json.load(open(pk_path)) if os.path.exists(pk_path) else None
    plan = json.load(open(os.path.join(SITE, "plan.json")))
    items, hs = [], holdings(trades)
    for h in hs:
        if h["shares"] <= 1e-9: continue
        avg = h["cost"] / h["shares"]
        cl = closes(yahoo_symbol(h["ticker"], h["market"]))
        last = cl[-1][1] if cl else None
        ret = last / avg - 1 if last else None
        it = dict(ticker=h["ticker"], ccy=h["ccy"], horizon=h["horizon"], shares=round(h["shares"], 6), avg=round(avg, 4),
                  last=round(last, 4) if last else None, ret=round(ret, 4) if ret is not None else None, since=h["first"])
        sym = {"USD": "$", "SGD": "S$", "CNY": "¥"}.get(h["ccy"], "$")
        if last is None:
            it.update(action="Hold", why="No price found today. Check the ticker matches POEMS (SGX and China A tickers are codes like D05 or 600036).")
        elif h["horizon"] == "day":
            it.update(action="Sell", why="Day trades are sold the same day. Sell at the next open.") if h["first"] < str(today) else it.update(action="Hold", why="Sell by 11:55 AM New York today.")
        elif h["horizon"] == "swing" and pk:
            # WEEKS rule (picks.py): first close below the 50-day average, or 20% below the buy price.
            c = [x for _, x in cl]; m50 = sum(c[-50:]) / 50 if len(c) >= 50 else None; stop = avg * 0.80
            days = sum(1 for d, _ in cl if str(d) > h["first"])
            if last <= stop: it.update(action="Sell", why=f"Closed {sym}{last:,.2f}, 20% or more below your average cost. The weeks rule says sell.")
            elif m50 and last < m50: it.update(action="Sell", why=f"Closed below its 50-day average ({sym}{m50:,.2f}). The weeks rule says sell.")
            else: it.update(action="Hold", why=f"Held {days} trading days; these usually run about 4 to 7 weeks.",
                            sell_if=f"Sell on the first close below its 50-day average (about {sym}{m50:,.2f} now, it rises over time) or below {sym}{stop:,.2f}." if m50 else f"Sell if it closes below {sym}{stop:,.2f}.")
        elif h["horizon"] == "swing":
            stop = avg * 0.85; days = sum(1 for d, _ in cl if str(d) > h["first"])
            sell_by = dt.date.fromisoformat(h["first"]) + dt.timedelta(days=87)
            if last <= stop: it.update(action="Sell", why=f"Closed {sym}{last:,.2f}, 15% or more below your average cost. The swing rule says sell.")
            elif days >= 60: it.update(action="Sell", why=f"Held {days} trading days. The swing rule sells after about 3 months.")
            else: it.update(action="Hold", why=f"Held {days} of about 60 trading days.", sell_if=f"Sell if it closes below {sym}{stop:,.2f}, otherwise sell around {sell_by.day} {sell_by.strftime('%b %Y')}.")
        elif h["horizon"] == "long" and pk and (h["market"] == "US" or (h["market"] in ("SG", "SGX") and "SG" in pk.get("markets", {}))):
            # MONTHS rule (picks.py): month-end checks against the last completed month-end, 25% stop any day.
            pm = pk.get("markets", {}).get("SG" if h["market"] in ("SG", "SGX") else "US")
            mk = dict(month_end=pm["month_end"], spy_above_10m=pm["gate_above_10m"]) if pm else pk["market"]
            keep_list = pm["leaders_keep"] if pm else pk.get("leaders_keep", [])
            gname = "Straits Times Index" if h["market"] in ("SG", "SGX") else "S&P 500"
            me = mk["month_end"]; c = [x for _, x in cl]; stop = avg * 0.75
            upto = [x for d, x in cl if str(d) <= me]; m200 = sum(upto[-200:]) / 200 if len(upto) >= 200 else None
            checked = h["first"] < me
            if last <= stop: it.update(action="Sell", why=f"Closed {sym}{last:,.2f}, 25% or more below your average cost. The months rule says sell.")
            elif checked and not mk["spy_above_10m"]: it.update(action="Sell", why=f"The {gname} closed {me} below its 10-month average. The months rule moves to cash.")
            elif checked and h["ticker"] not in keep_list and yahoo_symbol(h["ticker"], h["market"]) not in keep_list: it.update(action="Sell", why=f"No longer in the top 25 by 12-month return at the {me} month-end.")
            elif checked and m200 and upto[-1] < m200: it.update(action="Sell", why=f"Closed the {me} month-end below its 200-day average.")
            else: it.update(action="Hold", why="Still a 12-month leader. Checked again at each month-end.",
                            sell_if=f"Sell at a month-end outside the top 25 or below its 200-day average, or any day below {sym}{stop:,.2f}.")
        else:
            w = wl.get(h["ticker"]); m = mkt.get(h["market"])
            if trend.get(m) == 0 and not w and flip.get(m, "") >= h["first"]:
                it.update(action="Sell", why=f"The {m} trend rule turned to sell at the {flip[m]} month-end close. Move to cash until it says buy again.")
            elif w and w.get("exit_flag"):
                it.update(action="Sell", why="The watchlist rule flagged a sell: a month-end close below its 10-month average.")
            elif w and w.get("trim_flag"):
                it.update(action="Sell part", why="More than 40% above its 10-month average. Take profit on half.")
            elif ret >= 0.30:
                it.update(action="Sell part", why=f"Up {ret*100:.0f}%. Sell half if analyst upside is now under 10%, and put the cash into the next buy.")
            else:
                it.update(action="Hold", why="Long-term holding. Its market's trend rule says hold." if trend.get(m) else
                          f"Bought while the {m} trend rule already said sell. Your plan keeps buying monthly; this is sold at the next month-end turn from buy to sell.")
        items.append(it)
    held = {h["ticker"] for h in hs if h["shares"] > 1e-9}
    bought = {t["ticker"] for t in trades if t["side"] == "buy" and t["date"][:7] == str(today)[:7]}
    if pk:
        src = ([x for v in pk["markets"].values() for x in v.get("ideas", []) if x.get("action") == "Buy" and not x.get("too_big")] if "markets" in pk
               else pk.get("weeks", [])[:5] + [m for m in pk.get("months", []) if m["action"] == "Buy"][:pk["budget"]["months_new_per_month"]])
        for x in src[:8]:
            if x["ticker"] in held: continue
            hz = x.get("setup") or x.get("horizon")
            items.append(dict(ticker=x["ticker"], ccy=x.get("ccy", "USD"), horizon="swing" if hz == "weeks" else "long", action="Buy", last=x["close"], ret=None,
                              why=f"{x['why']} Buy about S${x['size_sgd']:,.0f} ({x['shares']} shares) at the next open; most you lose is about S${x['max_loss_sgd']:,.0f}. Hold {x['hold']}.",
                              sell_if=x["sell_if"]))
    else:
        for s in sw.get("new", []):
            if s not in held:
                c = next((x["close"] for x in sw["signals"] if x["symbol"] == s), None)
                items.append(dict(ticker=s, ccy="USD", horizon="swing", action="Buy", last=c, ret=None,
                                  why="Bull flag on the last close. Buy at the next open and hold about 3 months.",
                                  sell_if=f"Sell if it falls 15% below your buy price{f' (about ${c*0.85:,.2f})' if c else ''}."))
    order = {"Sell": 0, "Sell part": 1, "Buy": 2, "Hold": 3}
    items.sort(key=lambda x: order.get(x["action"], 9))
    act = [i for i in items if i["action"] != "Hold"]
    n = {a: sum(1 for i in items if i["action"] == a and i.get("shares")) for a in ("Sell", "Sell part", "Hold")}
    parts = []
    if n["Sell"]: parts.append(f"{n['Sell']} to sell")
    if n["Sell part"]: parts.append(f"{n['Sell part']} to sell part")
    if n["Hold"]: parts.append(f"{n['Hold']} to hold")
    summary = ("Your holdings: " + ", ".join(parts) + ".") if parts else "No open holdings."
    realised = {}
    for h in hs:
        if h["realised"]: realised[h["ccy"]] = round(realised.get(h["ccy"], 0) + h["realised"], 2)
    return dict(as_of=str(today), summary=summary, action_count=len([i for i in act if i.get("shares")]), items=items, realised=realised)


def main():
    pw = os.environ.get("TRADES_KEY", "")
    src = os.path.join(PRIV, "trades.enc")
    if not pw or not os.path.exists(src):
        print("holdings: no TRADES_KEY or no trades yet, skipped"); return
    try:
        trades = decrypt(json.load(open(src)), pw)["trades"]
    except Exception as e:
        print("holdings: could not unlock trades (passphrase in TRADES_KEY does not match?)", type(e).__name__); return
    today = (dt.datetime.utcnow() + dt.timedelta(hours=8)).date()
    out = notes(trades, today)
    json.dump(encrypt(out, pw), open(os.path.join(PRIV, "alerts.enc"), "w"))
    print(f"holdings: {len(trades)} trades, {len(out['items'])} notes, {out['action_count']} need action")
    notify(out)


def notify(out):
    """Public, name-free summary for Claude's 7:35 AM review, which passes it on as a notification.
    It holds counts only (no stock you hold, no prices), plus the already-public swing ideas."""
    act = [i for i in out["items"] if i.get("shares")]
    pub = dict(as_of=out["as_of"], generated=dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
               sell=sum(1 for i in act if i["action"] == "Sell"), sell_part=sum(1 for i in act if i["action"] == "Sell part"),
               hold=sum(1 for i in act if i["action"] == "Hold"),
               swing_buy_ideas=[i["ticker"] for i in out["items"] if not i.get("shares") and i["action"] == "Buy" and i["horizon"] == "swing"],
               link="https://vizz1405.github.io/Market-dashboard/#/mine")
    json.dump(pub, open(os.path.join(PRIV, "summary.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
