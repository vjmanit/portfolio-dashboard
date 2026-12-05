"""Independent check of the dashboard's return maths.

Usage:  python verify.py portfolio-backup-YYYY-MM-DD.json [as_of YYYY-MM-DD]

Reads a backup downloaded from the app (Data -> Backup & lock) and recomputes,
without sharing any code with the app:
  * monthly P&L and Modified Dietz return, combined and per account
  * time-weighted return (chained monthly returns)
  * XIRR on money in/out plus current value
  * F&O realised / unrealised totals
  * stocks and mutual funds: invested, current value, XIRR
Compare the printout with the app's Overview, Monthly, F&O and Invest tabs.
"""
import json
import sys
import calendar
from datetime import date


def d(s):
    y, m, dd = map(int, s[:10].split("-"))
    return date(y, m, dd)


def month_iter(a, b):
    y, m = a
    while (y, m) <= b:
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def xirr(cfs):
    cfs = [(t, a) for t, a in cfs if abs(a) > 1e-9]
    if not any(a < 0 for _, a in cfs) or not any(a > 0 for _, a in cfs):
        return None
    t0 = min(t for t, _ in cfs)
    if (max(t for t, _ in cfs) - t0).days < 7:
        return None
    npv = lambda r: sum(a / (1 + r) ** ((t - t0).days / 365) for t, a in cfs)
    lo, hi = -0.9999, 1.0
    while npv(lo) * npv(hi) > 0:
        hi *= 2
    for _ in range(300):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) < 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def main(path, as_of=None):
    S = json.load(open(path, encoding="utf-8"))
    today = d(as_of) if as_of else date.today()
    dates = [d(x["date"]) for k in ("flows", "pnl", "txns") for x in S[k]]
    for k in ("vals", "marks"):
        for x in S[k]:
            y, m = map(int, x["month"].split("-"))
            dates.append(min(date(y, m, calendar.monthrange(y, m)[1]), today))
    for k in ("holdings", "positions"):
        dates += [d(x["asof"]) if x.get("asof") else today for x in S[k]]
    start, end = min(dates), max(dates)
    months = list(month_iter((start.year, start.month), (end.year, end.month)))
    accs = [a["id"] for a in S["accounts"]]

    def live(acc):
        out = {}
        for t in ("EQ", "MF"):
            hs = [h for h in S["holdings"] if h["acc"] == acc and h["type"] == t]
            out[t] = sum(h["qty"] * (h["ltp"] - h["avg"]) for h in hs) if hs else None
        ps = [p for p in S["positions"] if p["acc"] == acc]
        out["FO"] = sum(p["qty"] * (p["ltp"] - p["avg"]) for p in ps) if ps else None
        return out

    per = {}
    for acc in accs:
        V, U, rows, lv = 0.0, {"FO": 0.0, "EQ": 0.0, "MF": 0.0}, [], live(acc)
        for (y, m) in months:
            last = (y, m) == months[-1]
            D = end.day if last else calendar.monthrange(y, m)[1]
            fl = [f for f in S["flows"] if f["acc"] == acc and d(f["date"]).year == y and d(f["date"]).month == m]
            F = sum(f["amt"] for f in fl)
            Wt = sum(f["amt"] * (D - d(f["date"]).day + 1) / D for f in fl)
            real = {"FO": 0.0, "EQ": 0.0, "MF": 0.0, "OTHER": 0.0}
            for p in S["pnl"]:
                pd = d(p["date"])
                if p["acc"] == acc and (pd.year, pd.month) == (y, m):
                    real[p["seg"]] += p["amt"] - (p.get("charges") or 0)
            ym = f"{y}-{m:02d}"
            newU = {}
            for s in ("FO", "EQ", "MF"):
                u = U[s]
                for mk in S["marks"]:
                    if mk["acc"] == acc and mk["month"] == ym and mk["seg"] == s:
                        u = mk["unreal"]
                if last and lv[s] is not None:
                    u = lv[s]
                newU[s] = u
            seg = {s: real[s] + newU[s] - U[s] for s in ("FO", "EQ", "MF")}
            seg["OTHER"] = real["OTHER"]
            derived = V + F + sum(seg.values())
            snap = [v["value"] for v in S["vals"] if v["acc"] == acc and v["month"] == ym]
            V1 = snap[0] if snap else derived
            PL = V1 - V - F
            rows.append(dict(m=ym, V0=V, F=F, W=Wt, PL=PL, V1=V1, seg=seg, real=real, U=dict(newU)))
            V, U = V1, newU
        per[acc] = rows

    def report(name, ids):
        print(f"\n=== {name} ===")
        g = 1.0
        print(f"{'month':8} {'opening':>13} {'net flow':>12} {'P&L':>11} {'return%':>9} {'F&O':>10} {'closing':>13} {'cum TWR%':>9}")
        for i, (y, m) in enumerate(months):
            V0 = sum(per[a][i]["V0"] for a in ids); F = sum(per[a][i]["F"] for a in ids)
            Wt = sum(per[a][i]["W"] for a in ids); PL = sum(per[a][i]["PL"] for a in ids)
            V1 = sum(per[a][i]["V1"] for a in ids); fo = sum(per[a][i]["seg"]["FO"] for a in ids)
            r = PL / (V0 + Wt) if V0 + Wt > 0 else None
            if r is not None:
                g *= 1 + r
            print(f"{y}-{m:02d}  {V0:13,.0f} {F:12,.0f} {PL:11,.0f} {(r*100 if r is not None else float('nan')):9.4f} {fo:10,.0f} {V1:13,.0f} {(g-1)*100:9.4f}")
        fl = [f for f in S["flows"] if f["acc"] in ids]
        Vn = sum(per[a][-1]["V1"] for a in ids)
        net = sum(f["amt"] for f in fl)
        x = xirr([(d(f["date"]), -f["amt"]) for f in fl] + [(end, Vn)])
        fo_real = sum(r["real"]["FO"] for a in ids for r in per[a])
        fo_un = sum(per[a][-1]["U"]["FO"] for a in ids)
        print(f"value {Vn:,.2f}  net capital {net:,.2f}  P&L {Vn-net:,.2f} ({(Vn-net)/net*100:.4f}%)")
        print(f"TWR {(g-1)*100:.4f}%  XIRR {x*100 if x is not None else float('nan'):.4f}%")
        print(f"F&O realised {fo_real:,.2f}  unrealised now {fo_un:,.2f}  total {fo_real+fo_un:,.2f} ({(fo_real+fo_un)/net*100:.4f}% of net capital)")
        for t in ("EQ", "MF"):
            H = [h for h in S["holdings"] if h["acc"] in ids and h["type"] == t]
            T = [x for x in S["txns"] if x["acc"] in ids and x["type"] == t]
            inv = sum(h["qty"] * h["avg"] for h in H); cur = sum(h["qty"] * h["ltp"] for h in H)
            tsyms = {(x["acc"], x["sym"].upper()) for x in T}
            cfs = [(d(x["date"]), (-1 if x["side"] == "buy" else 1) * x["qty"] * x["price"]) for x in T]
            incl = 0.0
            for h in H:
                if (h["acc"], h["sym"].upper()) in tsyms or h.get("buydate"):
                    incl += h["qty"] * h["ltp"]
                    if (h["acc"], h["sym"].upper()) not in tsyms:
                        cfs.append((d(h["buydate"]), -h["qty"] * h["avg"]))
            asof = max([d(h["asof"]) for h in H if h.get("asof")] or [today])
            if incl > 0:
                cfs.append((asof, incl))
            x = xirr(cfs)
            if H:
                print(f"{t}: invested {inv:,.2f} current {cur:,.2f} gain {cur-inv:,.2f} ({(cur-inv)/inv*100:.4f}%) XIRR {x*100 if x is not None else float('nan'):.4f}%")

    report("COMBINED", accs)
    for a in S["accounts"]:
        report(a["name"], [a["id"]])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
