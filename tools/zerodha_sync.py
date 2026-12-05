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


def num(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def snapshot(label, key, tok):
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
        q = num(h.get("quantity")) + num(h.get("t1_quantity"))
        if q <= 0:
            continue
        acc["holdings"].append({
            "type": "EQ", "sym": h.get("tradingsymbol", ""), "isin": h.get("isin", ""),
            "exchange": h.get("exchange", ""), "qty": q,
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
    for seg, m in (k.margins() or {}).items():
        av = m.get("available", {}) or {}
        acc["funds"][seg] = {
            "net": num(m.get("net")),
            "opening_balance": num(av.get("opening_balance")),
            "live_balance": num(av.get("live_balance")),
            "collateral": num(av.get("collateral")),
        }
    return acc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, help="path to the bot config.py with the Kite keys and tokens")
    ap.add_argument("--accounts", help="comma list of config blocks to read, e.g. main,live,acc2 (default: all filled in)")
    ap.add_argument("--out", default=".", help="folder for the output file")
    a = ap.parse_args()

    cfg = load_config(a.config)
    only = set(a.accounts.lower().split(",")) if a.accounts else None
    blocks = find_accounts(cfg, only)
    if not blocks:
        sys.exit("No Kite account with both an API key and an access token in that config.")

    accounts, seen = [], set()
    for label, key, tok in blocks:
        try:
            acc = snapshot(label, key, tok)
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

    if not accounts:
        sys.exit("Nothing read.")
    now = dt.datetime.now()
    doc = {"format": "pfdash-zerodha-sync", "version": 1, "asof": now.strftime("%Y-%m-%d"),
           "generated": now.isoformat(timespec="seconds"), "accounts": accounts}
    path = os.path.join(a.out, f"zerodha-sync-{doc['asof']}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"Wrote {path}. Import it in the dashboard: Data -> Import.")


if __name__ == "__main__":
    main()
