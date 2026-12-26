"""Buy / Hold / Sell picks for Vizz's real POEMS money: US, China and Singapore, sized to budget and risk.

Budget: S$500 of new money a month. Most lost on one trade: S$25 (Vizz, 23 Dec 2026). Holds are weeks
or months; day trading is off (Vizz, 26 Dec 2026). Tests: research/ (2016-2026 daily data, costs included).

US (fractional shares, no commission on POEMS Cash Plus)
  WEEKS  50-day closing high, above the 200-day average, $5+, $20M+ a day, SPY above its 200-day average.
         Sell on the first close below the 50-day average, or 20% below the buy. Size S$25 / stop distance,
         at most S$200. Test: +4.5% a trade, median 28 trading days, vs +3.7% for random picks.
  MONTHS First 5 trading days of a month: top 10 by return from 12 months ago to 1 month ago, above the
         200-day average, SPY above its 10-month average. Up to 2 new a month, S$100 each. Sell at a
         month-end outside the top 25, below the 200-day, or SPY below its 10-month; any day 25% below buy.
         Test: +29% a year vs +27% for all 188 stocks held equally (survivor bias in both).
SG (SGX, 0.08% commission, no minimum; amounts under a board lot go through the SGX Unit Share market)
  MONTHS Same rule on 44 liquid SGX stocks with the STI as the gate, top 5, keep while in the top 15.
         Up to 1 new a month, S$100 each. Test: +25% a year (max fall -28%) vs +12% for all 44 held
         equally and +5% for the STI price index; ahead in both 2016-20 and 2021-26.
  WEEKS  Not used: on SGX the breakout made +1.6% a trade, the same as random picks.
CN (China through US-listed shares: BABA, JD, PDD ... fractional, no commission)
  WEEKS  The US weeks rule on 19 US-listed Chinese companies. Test: +6.4% a trade vs +2.7% random, but
         nearly all of it came in 2016-2020; 2021-2026 was about break-even (+0.3% vs -2.5% random).
  China A shares (600036 etc.) are not used: the weeks rule did worse than random picks there, the
  months rule trailed holding all 60 stocks (+11% vs +17% a year), and POEMS charges at least CNH60 a
  trade, about 11% of a S$100 buy.

usage: python3 pipeline/picks.py [--market US|SG|CN]   ->  site/data/picks.json
The last daily bar may be today's unfinished one (during market hours its close is the latest price).
"""
import argparse, json, math, os, time, urllib.request, datetime as dt
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "site", "data", "picks.json")
MAX_LOSS, WEEKS_CAP, MONTHS_SIZE, WEEKS_STOP_MAX = 25.0, 200.0, 100.0, 0.20

SG = ("D05 O39 U11 Z74 S68 C6L BN4 C38U A17U ME8U M44U N2IU BUOU AJBU K71U J36 C07 H78 G13 S63 U96 Y92 F34 V03 "
      "C52 S58 U14 BS6 9CI 5E2 J69U T82U D01 G07 H02 AWX 558 OYY CC3 E5H U06 CJLU M01 1D0").split()
SG_LOT10 = {"D05", "G07", "H02", "C07", "J36", "BN4", "O39", "K6S", "S68", "U11", "V03"}  # board lot 10 from 5 Oct 2026
CN = "BABA JD PDD BIDU NIO LI XPEV TME YUMC BILI NTES TCOM BEKE ZTO VIPS HTHT MNSO QFIN FUTU".split()

MARKETS = {
    "US": dict(gate="SPY", ccy="USD", setups=("weeks", "months"), months_top=10, months_keep=25, months_new=2, min_val=2e7, min_px=5),
    "SG": dict(gate="^STI", ccy="SGD", setups=("months",), months_top=5, months_keep=15, months_new=1, min_val=1e6, min_px=0.1),
    "CN": dict(gate="SPY", ccy="USD", setups=("weeks",), min_val=2e7, min_px=5),
}


def chart(sym, rng="2y"):
    for h in ("query2", "query1"):
        try:
            r = json.load(urllib.request.urlopen(urllib.request.Request(
                f"https://{h}.finance.yahoo.com/v8/finance/chart/{sym}?range={rng}&interval=1d&events=div%7Csplit",
                headers={"User-Agent": "Mozilla/5.0"}), timeout=30))["chart"]["result"][0]
            q = r["indicators"]["quote"][0]
            adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
            tz = dt.timezone(dt.timedelta(seconds=r["meta"].get("gmtoffset", 0)))
            rows = [(dt.datetime.fromtimestamp(t, tz).date(), c, a if a is not None else c, v or 0) for t, c, a, v in
                    zip(r["timestamp"], q["close"], adj, q["volume"]) if c is not None]
            m = r["meta"]
            if rows and m.get("regularMarketPrice") and m.get("regularMarketTime"):
                d = dt.datetime.fromtimestamp(m["regularMarketTime"], tz).date()
                if d > rows[-1][0]:  # today's bar not in the series yet: add the live price as a partial bar
                    rows.append((d, m["regularMarketPrice"], m["regularMarketPrice"], m.get("regularMarketVolume") or 0))
            return dict(rows=rows, name=m.get("shortName") or m.get("longName") or sym, meta=m)
        except Exception:
            time.sleep(1)
    return None


def sma(x, n): return sum(x[-n:]) / n if len(x) >= n else None


def month_ends(rows):
    return [i for i, r in enumerate(rows) if i + 1 == len(rows) or rows[i + 1][0].month != r[0].month]


def is_open(meta):
    try:
        p = meta["currentTradingPeriod"]["regular"]; now = time.time()
        return p["start"] <= now <= p["end"]
    except Exception:
        return False


def yahoo(t, mk): return t + ".SI" if mk == "SG" else t


def run_market(mk, fx):
    cfg = MARKETS[mk]
    if mk == "US":
        syms = open(os.path.join(ROOT, "daytrade", "liquid_symbols.txt")).read().split()
        syms += [t["ticker"] for t in json.load(open(os.path.join(HERE, "watchlist.json")))["tickers"] if not t.get("benchmark") and "-" not in t["ticker"]]
        syms = sorted(set(syms) - {"SPY", "QQQ"} - set(CN))
    else:
        syms = SG if mk == "SG" else CN
    g = chart(cfg["gate"])
    if not g: raise SystemExit(f"picks: {cfg['gate']} not reachable on Yahoo Finance")
    with ThreadPoolExecutor(8) as ex:
        data = dict(zip(syms, ex.map(lambda s: chart(yahoo(s, mk)), syms)))
    gr = g["rows"]; last_day = gr[-1][0]
    data = {k: v for k, v in data.items() if v and len(v["rows"]) > 260 and v["rows"][-1][0] == last_day}
    gc = [r[2] for r in gr]
    gate_200 = gc[-1] > sma(gc, 200)
    m_idx = max(i for i in month_ends(gr) if (gr[i][0].year, gr[i][0].month) != (last_day.year, last_day.month))
    m_date = gr[m_idx][0]
    gm = [gr[i][2] for i in month_ends(gr[:m_idx + 1])]
    gate_10m = gm[-1] > sum(gm[-10:]) / 10
    buy_days = 1 <= len(gr) - 1 - m_idx <= 5
    fxm = 1.0 if cfg["ccy"] == "SGD" else fx
    cur = "S$" if cfg["ccy"] == "SGD" else "$"
    ideas, leaders = [], []

    def base(s, raw, setup, action):
        lot = 1
        board = (10 if s in SG_LOT10 else 100) if mk == "SG" else 1
        return dict(id=f"{mk}:{s}:{setup}", ticker=s, yahoo=yahoo(s, mk), name=data[s]["name"], market=mk, setup=setup, action=action,
                    close=round(raw, 3 if raw < 10 else 2), ccy=cfg["ccy"], lot=lot, board_lot=board)

    if "weeks" in cfg["setups"] and gate_200:
        for s, d in data.items():
            rows = d["rows"]; c = [r[2] for r in rows]; raw = rows[-1][1]
            val = sum((r[1] or 0) * (r[3] or 0) for r in rows[-21:-1]) / 20  # 20 full days, not today's partial bar
            if raw < cfg["min_px"] or val < cfg["min_val"]: continue
            if c[-1] < max(c[-50:]) or c[-1] <= sma(c, 200): continue
            m50 = sma(c, 50); risk = min(1 - m50 / c[-1], WEEKS_STOP_MAX)
            if risk <= 0.005: continue
            pos = min(MAX_LOSS / risk, WEEKS_CAP); stop = raw * (1 - risk)
            it = base(s, raw, "weeks", "Buy")
            it.update(size_sgd=round(pos), shares=round(pos / fxm / raw, 4), max_loss_sgd=round(pos * risk, 2), stop_pct=round(risk, 4),
                      stop=round(stop, 2), hard_stop=round(raw * (1 - WEEKS_STOP_MAX), 2), hold="about 4 to 7 weeks", hold_days=[20, 50],
                      why=("Chinese company listed in the US. " if mk == "CN" else "") + "Highest close in 50 days, above its 200-day average.",
                      sell_if=f"Sell on the first close below its 50-day average (about {cur}{stop:,.2f} now, rising over time) or 20% below your buy price.")
            ideas.append(it)
        ideas.sort(key=lambda x: x["stop_pct"])
        ideas = ideas[:8]

    if "months" in cfg["setups"]:
        for s, d in data.items():
            rows = [r for r in d["rows"] if r[0] <= m_date]
            if len(rows) < 260 or rows[-1][0] != m_date: continue
            mi = month_ends(rows)
            c = [r[2] for r in rows]
            if rows[-1][1] < cfg["min_px"] or c[-1] <= sma(c, 200) or len(mi) < 13: continue
            leaders.append(dict(ticker=s, mom=rows[mi[-2]][2] / rows[mi[-13]][2] - 1, close=d["rows"][-1][1]))
        leaders.sort(key=lambda x: -x["mom"])
        if gate_10m:
            for k, x in enumerate(leaders[:cfg["months_top"]]):
                s, raw = x["ticker"], x["close"]
                it = base(s, raw, "months", "Buy" if buy_days else "Leader")
                if mk == "SG":
                    sh = math.floor(MONTHS_SIZE / raw); size = sh * raw
                    it.update(shares=sh, size_sgd=round(size), max_loss_sgd=round(size * 0.25, 2), too_big=sh < 1,
                              how_to_buy="Less than one board lot: buy it on the SGX Unit Share market in POEMS." if sh < it["board_lot"] else "")
                else:
                    it.update(shares=round(MONTHS_SIZE / fxm / raw, 4), size_sgd=MONTHS_SIZE, max_loss_sgd=MAX_LOSS)
                gate = "the STI" if mk == "SG" else "the S&P 500"
                it.update(rank=k + 1, mom_12_1=round(x["mom"], 4), stop=round(raw * 0.75, 3 if raw < 10 else 2), hold="months, checked at each month-end",
                          hold_days=[60, 365],
                          why=f"Rank {k+1} of {len(leaders)} by 12-month return ({x['mom']*100:+.0f}%), above its 200-day average.",
                          sell_if=f"Sell at a month-end close outside the top {cfg['months_keep']} or below its 200-day average, or when {gate} closes a month below its 10-month average. Sell any day it closes 25% below your buy price.")
                ideas.append(it)
    return dict(as_of=str(last_day), open=is_open(g["meta"]), gate=cfg["gate"], gate_above_200d=gate_200, gate_above_10m=gate_10m,
                month_end=str(m_date), months_buy_day=buy_days, months_new_per_month=cfg.get("months_new", 0),
                leaders_keep=[x["ticker"] for x in leaders[:cfg.get("months_keep", 0)]], ideas=ideas)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--market", choices=list(MARKETS)); a = ap.parse_args()
    prev = json.load(open(OUT)) if os.path.exists(OUT) else {}
    fxr = chart("SGD=X", "1mo"); fx = fxr["rows"][-1][1] if fxr else prev.get("usd_sgd", 1.3)
    markets = dict(prev.get("markets", {}))
    for mk in ([a.market] if a.market else list(MARKETS)):
        markets[mk] = run_market(mk, fx)
    us = markets.get("US", {})
    out = dict(as_of=us.get("as_of"), generated=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), usd_sgd=round(fx, 4),
               budget=dict(monthly_sgd=500, max_loss_sgd=MAX_LOSS, weeks_cap_sgd=WEEKS_CAP, months_size_sgd=MONTHS_SIZE,
                           months_new_per_month=dict(US=2, SG=1), note="About S$300 a month for months buys, the rest for weeks buys."),
               markets=markets,
               # US-only fields kept for older readers (Today page, holdings.py)
               market=dict(spy_above_200d=us.get("gate_above_200d"), spy_above_10m=us.get("gate_above_10m"), month_end=us.get("month_end"), months_buy_day=us.get("months_buy_day")),
               weeks=[i for i in us.get("ideas", []) if i["setup"] == "weeks"], months=[i for i in us.get("ideas", []) if i["setup"] == "months"],
               leaders_keep=us.get("leaders_keep", []),
               rules=dict(
                   weeks=dict(markets=["US", "CN"], buy="Highest close in 50 days, above the 200-day average, $5+, $20M+ a day, SPY above its 200-day average. Buy at the next open.",
                              sell="First close below the 50-day average, or 20% below the buy price.", size="S$25 / distance to stop, at most S$200.",
                              tested="US 2016-2026: +4.5% a trade vs +3.7% random, median 28 trading days, lost in 2018 and 2022. US-listed China: +6.4% vs +2.7% random, but about break-even since 2021."),
                   months=dict(markets=["US", "SG"], buy="First 5 trading days of each month: the top stocks by 12-month return (skipping the last month), above the 200-day average, while the market index is above its 10-month average. US top 10, up to 2 new a month; SG top 5, up to 1 new a month. S$100 each.",
                               sell="Month-end: outside the keep list (US top 25, SG top 15), below the 200-day average, or the index below its 10-month average. Any day: 25% below the buy price.",
                               size="S$100 each (S$25 at the 25% stop). SGX amounts under a board lot go through the Unit Share market.",
                               tested="US 2016-2026: +29% a year vs +27% for all stocks held equally. SG: +25% a year vs +12% equal and +5% for the STI, ahead in both halves. Survivor bias inflates the absolute numbers."),
                   not_used="SG weeks: no edge (same as random). China A shares: no edge, and the CNH60 minimum fee is about 11% of a S$100 buy.",
                   day=dict(note="Day trading is off (Vizz, 26 Dec 2026).")))
    json.dump(out, open(OUT, "w"), indent=1, default=str)
    for mk, m in markets.items():
        print(f"picks {mk} {m['as_of']} open={m['open']}: " + ", ".join(f"{i['action']} {i['ticker']} ({i['setup']})" for i in m["ideas"]) or "none")


if __name__ == "__main__":
    main()
