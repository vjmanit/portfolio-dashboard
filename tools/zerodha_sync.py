r"""Read-only snapshot of every Zerodha account your bots are logged in to.

    python zerodha_sync.py --config path\to\your-bot\config.py [--out folder]

Uses the Kite Connect API keys and the daily access tokens that are already in
your bot config (KITE_API_KEY / KITE_ACCESS_TOKEN, KITE_<NAME>_API_KEY /
KITE_<NAME>_ACCESS_TOKEN). It never logs in, never places or changes orders,
and never writes to the config. Run it after the bots' daily login.

For each account it reads: profile (client ID, name), stock/ETF holdings,
Coin mutual-fund holdings, open F&O / MCX positions and funds (cash).
It writes zerodha-sync-YYYY-MM-DD.json. Import that file in the dashboard
(Data -> Import). Accounts are matched on the Kite client ID ("Client ID" on
the dashboard's account), and an account the dashboard doesn't have yet is
created.

The file holds your real holdings: keep it on your own devices and never
commit it (.gitignore blocks zerodha-sync-*.json).

What the API can't give: past money in/out, past monthly P&L and buy dates.
Get those once from Console (ledger, P&L, tradebook) and import them too.
"""
import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import sys
import time
import urllib.request

from kiteconnect import KiteConnect


def load_config(path):
    path = os.path.abspath(path)
    sys.path.insert(0, os.path.dirname(path))  # config.py may import its own helpers
    spec = importlib.util.spec_from_file_location("_bot_config", path)
    mod = importlib.util.module_from_spec(spec)
    cwd = os.getcwd()
    os.chdir(os.path.dirname(path))
    try:
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
    return mod


def find_accounts(cfg, only=None):
    """(label, api_key, access_token) for every KITE_*ACCESS_TOKEN block that is filled in."""
    out = []
    for name in sorted(dir(cfg)):
        m = re.fullmatch(r"KITE_(?:([A-Z0-9]+)_)?ACCESS_TOKEN", name)
        if not m:
            continue
        label = (m.group(1) or "main").lower()
        prefix = "KITE_" + (m.group(1) + "_" if m.group(1) else "")
        key, tok = getattr(cfg, prefix + "API_KEY", ""), getattr(cfg, name, "")
        if key and tok and (not only or label in only):
            out.append((label, key, tok))
    return out


MONTHS_BACK = 14
NIFTY50_TOKEN = 256265


def month_ends(rows):
    """[(date, close)] -> {"YYYY-MM": last close in that month}"""
    out = {}
    for d, c in sorted(rows):
        out[d.strftime("%Y-%m")] = round(float(c), 4)
    return out


def since():
    return (dt.date.today().replace(day=1) - dt.timedelta(days=31 * MONTHS_BACK)).replace(day=1)


def kite_month_closes(k, token):
    rows = k.historical_data(token, since(), dt.date.today(), "day")
    time.sleep(0.35)  # historical API allows 3 requests a second
    return month_ends([(r["date"].date() if hasattr(r["date"], "date") else r["date"], r["close"]) for r in rows])


def fno_daily(path):
    """Daily F&O P&L from the bot box's nightly report (data/pnl_history.json): broker P&L per segment
    (bot + manual trades) and the estimated charges, one row per trading day."""
    path = os.path.expanduser(path or "")
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    out = []
    for day, r in sorted(d.items()):
        src = r.get("broker") if r.get("broker_ok", True) and r.get("broker") else r.get("bot") or {}
        row = {"date": day}
        for seg, v in src.items():
            row[seg.lower()] = round(num(v), 2)
        row["charges"] = round(sum(num(v) for v in (r.get("charges") or {}).values()), 2)
        out.append(row)
    return out


def bot_trade_days(path, before):
    """Daily F&O P&L from a bot's closed LIVE trades (pnl_inr is before charges), for days before `before`,
    where the box's nightly broker report doesn't reach. Charges use the same model as the bots:
    4 orders x Rs 20, STT 0.1% of sell premium, exchange 0.03503% and SEBI Rs 10/crore of turnover,
    GST 18% on those, stamp 0.003% of buy premium."""
    with open(path, encoding="utf-8") as f:
        trades = json.load(f)
    days = {}
    for t in trades:
        if t.get("mode") != "LIVE" or t.get("status") != "CLOSED" or not t.get("day") or t["day"] >= before:
            continue
        q = num(t.get("qty"))
        sell = (num(t.get("body_entry")) + num(t.get("hedge_exit"))) * q
        buy = (num(t.get("body_exit")) + num(t.get("hedge_entry"))) * q
        fixed = 80 + 0.0003503 * (sell + buy) + 10 * (sell + buy) / 1e7
        ch = fixed + 0.001 * sell + 0.18 * fixed + 0.00003 * buy
        r = days.setdefault(t["day"], {"date": t["day"], "charges": 0.0, "src": "bot"})
        seg = str(t.get("instrument", "other")).lower()
        r[seg] = round(r.get(seg, 0.0) + num(t.get("pnl_inr")), 2)
        r["charges"] = round(r["charges"] + ch, 2)
    return [days[k] for k in sorted(days)]


def fetch_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def mf_month_navs(isins):
    """Month-end NAVs from public data: AMFI's scheme list maps ISIN -> scheme code, mfapi.in gives the history.
    Only scheme codes are requested; no amounts or account details leave this machine."""
    codes = {}
    for line in fetch_text("https://www.amfiindia.com/spages/NAVAll.txt").splitlines():
        p = [x.strip() for x in line.split(";")]
        if len(p) > 3:
            for i in (p[1], p[2]):
                if i in isins:
                    codes[i] = p[0]
    out, cut = {}, since()
    for isin, code in codes.items():
        try:
            data = json.loads(fetch_text(f"https://api.mfapi.in/mf/{code}"))["data"]
            rows = [(dt.datetime.strptime(x["date"], "%d-%m-%Y").date(), num(x["nav"])) for x in data]
            out[isin] = month_ends([r for r in rows if r[0] >= cut])
        except Exception as e:
            print(f"  [nav] {isin}: {e.__class__.__name__}")
    missing = set(isins) - set(out)
    if missing:
        print(f"  [nav] no NAV history for {len(missing)} fund(s): {', '.join(sorted(missing))}")
    return out


def num(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def snapshot(label, key, tok, history=False):
    k = KiteConnect(api_key=key)
    k.set_access_token(tok)
    prof = k.profile()  # fails fast if the token has expired
    acc = {
        "label": label,
        "client_id": prof.get("user_id", ""),
        "name": prof.get("user_shortname") or prof.get("user_name") or label,
        "owner": prof.get("user_name", ""),
        "holdings": [], "positions": [], "funds": {},
    }
    for h in k.holdings():
        # Pledged units are reported apart: a fully pledged holding has quantity 0 and its units in collateral_quantity.
        pledged = num(h.get("collateral_quantity"))
        q = num(h.get("quantity")) + num(h.get("t1_quantity")) + pledged
        if q <= 0:
            continue
        acc["holdings"].append({
            "type": "EQ", "sym": h.get("tradingsymbol", ""), "isin": h.get("isin", ""),
            "exchange": h.get("exchange", ""), "qty": q, "pledged": pledged, "token": h.get("instrument_token"),
            "avg": num(h.get("average_price")),
            "ltp": num(h.get("last_price")) or num(h.get("close_price")),
        })
    try:
        mf = k.mf_holdings()
    except Exception as e:  # Coin not enabled on this account
        mf = []
        print(f"  [{label}] no mutual-fund holdings read ({e.__class__.__name__})")
    for h in mf:
        q = num(h.get("quantity"))
        if q <= 0:
            continue
        acc["holdings"].append({
            "type": "MF", "sym": h.get("fund") or h.get("tradingsymbol", ""),
            "isin": h.get("tradingsymbol", ""), "folio": h.get("folio", ""), "qty": q,
            "avg": num(h.get("average_price")), "ltp": num(h.get("last_price")),
        })
    for p in k.positions().get("net", []):
        q = num(p.get("quantity"))
        if q == 0:
            continue
        mult = num(p.get("multiplier")) or 1.0  # MCX quantity is in lots
        acc["positions"].append({
            "sym": p.get("tradingsymbol", ""), "exchange": p.get("exchange", ""),
            "product": p.get("product", ""), "qty": q * mult,
            "avg": num(p.get("average_price")), "ltp": num(p.get("last_price")),
        })
    if history:
        for h in acc["holdings"]:
            if h["type"] == "EQ" and h.get("token"):
                try:
                    h["month_px"] = kite_month_closes(k, h["token"])
                except Exception as e:
                    print(f"  [{label}] no price history for {h['sym']}: {e.__class__.__name__}")
    for seg, m in (k.margins() or {}).items():
        av = m.get("available", {}) or {}
        acc["funds"][seg] = {
            "net": num(m.get("net")),
            "opening_balance": num(av.get("opening_balance")),
            "live_balance": num(av.get("live_balance")),
            "collateral": num(av.get("collateral")),
        }
    return acc, k


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, help="path to the bot config.py with the Kite keys and tokens")
    ap.add_argument("--accounts", help="comma list of config blocks to read, e.g. main,live,acc2 (default: all filled in)")
    ap.add_argument("--out", default=".", help="folder for the output file")
    ap.add_argument("--merge", action="append", default=[],
                    help="another sync file (e.g. from a second machine) whose accounts are added to this one; repeatable")
    ap.add_argument("--history", action="store_true",
                    help="also read month-end prices of stocks/ETFs and NIFTY 50 for the last 14 months (Kite)")
    ap.add_argument("--pnl-history", default="~/claude/trade_executor/data/pnl_history.json",
                    help="bot box's nightly F&O P&L file; added as daily F&O P&L when one account is read")
    ap.add_argument("--bot-trades", action="append", default=[], metavar="CLIENTID=PATH",
                    help="a bot's closed-trade JSON for that account; fills days before its nightly report starts")
    ap.add_argument("--mf-nav", action="store_true",
                    help="add month-end NAVs of mutual funds from public AMFI / mfapi.in data")
    a = ap.parse_args()

    cfg = load_config(a.config)
    only = set(a.accounts.lower().split(",")) if a.accounts else None
    blocks = find_accounts(cfg, only)
    if not blocks and not a.merge:
        sys.exit("No Kite account with both an API key and an access token in that config.")

    accounts, seen, bench = [], set(), {}
    for label, key, tok in blocks:
        try:
            acc, k = snapshot(label, key, tok, a.history)
            if a.history and not bench:
                bench = {"NIFTY 50": kite_month_closes(k, NIFTY50_TOKEN)}
        except Exception as e:
            print(f"  [{label}] skipped: {e.__class__.__name__}: {e}  (token expired? run the daily login first)")
            continue
        if acc["client_id"] in seen:  # two config blocks for the same person
            print(f"  [{label}] same account as an earlier block, skipped")
            continue
        seen.add(acc["client_id"])
        accounts.append(acc)
        nh = sum(h["type"] == "EQ" for h in acc["holdings"])
        print(f"  [{label}] {acc['client_id']}: {nh} stocks/ETFs, {len(acc['holdings']) - nh} funds, {len(acc['positions'])} open positions")

    if len(accounts) == 1:
        accounts[0]["fno_daily"] = fno_daily(a.pnl_history)
        if accounts[0]["fno_daily"]:
            print(f"  [{accounts[0]['label']}] {len(accounts[0]['fno_daily'])} days of F&O P&L")

    for mpath in a.merge:
        try:
            with open(mpath, encoding="utf-8") as f:
                other = json.load(f)
        except (OSError, ValueError) as e:
            print(f"  [merge] {mpath} not read: {e}")
            continue
        if other.get("bench") and not bench:
            bench = other["bench"]
        for acc in other.get("accounts", []):
            if acc.get("client_id") in seen:
                continue
            seen.add(acc.get("client_id"))
            accounts.append(acc)
            print(f"  [merge] {acc.get('client_id')} from {os.path.basename(mpath)} (as of {other.get('asof')})")

    if not accounts:
        sys.exit("Nothing read.")
    for spec in a.bot_trades:
        cid, _, path = spec.partition("=")
        acc = next((x for x in accounts if x.get("client_id") == cid), None)
        if acc is None or not os.path.exists(path):
            continue
        have = acc.get("fno_daily") or []
        first = have[0]["date"] if have else "9999-12-31"
        fill = bot_trade_days(path, first)
        if fill:
            acc["fno_daily"] = fill + have
            print(f"  [{cid}] {len(fill)} earlier days from bot trades ({fill[0]['date']} to {fill[-1]['date']})")
    if a.mf_nav:
        isins = {h["isin"] for acc in accounts for h in acc["holdings"] if h["type"] == "MF" and h.get("isin")}
        navs = mf_month_navs(isins) if isins else {}
        for acc in accounts:
            for h in acc["holdings"]:
                if h["type"] == "MF" and h.get("isin") in navs:
                    h["month_px"] = navs[h["isin"]]
    now = dt.datetime.now()
    doc = {"format": "pfdash-zerodha-sync", "version": 1, "asof": now.strftime("%Y-%m-%d"),
           "generated": now.isoformat(timespec="seconds"), "accounts": accounts}
    if bench:
        doc["bench"] = bench
    path = os.path.join(a.out, f"zerodha-sync-{doc['asof']}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"Wrote {path}. Import it in the dashboard: Data -> Import.")


if __name__ == "__main__":
    main()
