# Checking the return maths

The app's numbers were checked two ways: a worked example done by hand, and an independent Python program (`verify.py`) that shares no code with the app.

## 1. Worked example (by hand)

Load it in the app with **Data → Backup & lock → Load worked example**.

| Date | Example A | Example B |
|---|---|---|
| 1 Jan | ₹10,00,000 added | ₹5,00,000 added |
| 20 Jan | | F&O +₹25,000, charges ₹1,000 |
| 31 Jan | Account worth ₹10,50,000 (entered) | |
| 10 Feb | | F&O −₹10,000, charges ₹500 |
| 16 Feb | ₹2,00,000 added | |
| 20 Feb | | ₹1,00,000 withdrawn |
| 28 Feb | Account worth ₹12,80,000 (entered) | |

**Modified Dietz monthly return** = P&L ÷ (opening value + Σ flow × weight), where weight = (days in month − day + 1) ÷ days in month.

```
January (31 days; both deposits on day 1, weight 1)
  A  P&L = 10,50,000 − 0 − 10,00,000          = 50,000    return 5.0000%
  B  P&L = 25,000 − 1,000                     = 24,000    return 4.8000%   value 5,24,000
  Combined P&L 74,000 ÷ 15,00,000             = 4.9333%

February (28 days)
  A  P&L = 12,80,000 − 10,50,000 − 2,00,000   = 30,000
     16 Feb weight = (28 − 16 + 1)/28 = 13/28
     return = 30,000 ÷ (10,50,000 + 2,00,000 × 13/28) = 30,000 ÷ 11,42,857.14 = 2.6250%
  B  P&L = −10,000 − 500 = −10,500;  value = 5,24,000 − 1,00,000 − 10,500 = 4,13,500
     20 Feb weight = 9/28;  return = −10,500 ÷ (5,24,000 − 1,00,000 × 9/28) = −2.1348%
  Combined P&L = 19,500
     base = 15,74,000 + 2,00,000 × 13/28 − 1,00,000 × 9/28 = 16,34,714.29
     return = 19,500 ÷ 16,34,714.29 = 1.1929%

Time-weighted (chain the months)
  Combined  1.049333 × 1.011929 − 1 = 6.1851%
  A         1.05 × 1.02625 − 1      = 7.7563%
  B         1.048 × 0.978652 − 1    = 2.5628%

XIRR (deposits −, withdrawals +, final value + on 28 Feb)
  Combined  −10L, −5L (1 Jan), −2L (16 Feb), +1L (20 Feb), +16,93,500 (28 Feb) = 45.35% a year
  A         −10L (1 Jan), −2L (16 Feb), +12,80,000 (28 Feb)                    = 59.41% a year
  B         −5L (1 Jan), +1L (20 Feb), +4,13,500 (28 Feb)                      = 18.80% a year
```

The app shows exactly these figures: Jan 4.9333%, Feb 1.1929%, TWR 6.1851%, XIRR 45.35% combined; A 7.7563% / 59.41%; B 2.5628% / 18.80%.

XIRR is far above the time-weighted return because it is annualised: 6% earned in two months is about 45% a year.

## 2. Independent program on the demo data (3 accounts)

```powershell
python verify.py samples/demo-data.json 2026-12-05
```

`samples/demo-data.json` holds the same entries as **Load demo data**: three accounts, deposits, withdrawals, a transfer between accounts, F&O P&L with charges, stock trades, holdings, mutual funds, month-end unrealised figures and one open F&O position.

| Figure (all accounts) | App (internal value; the screen rounds to 2 decimals) | verify.py |
|---|---|---|
| Value on 5 Dec 2026 | ₹52,45,435 | 5,245,435.00 |
| Net capital | ₹48,00,000 | 4,800,000.00 |
| Overall P&L | +₹4,45,435 (+9.28%) | 445,435.00 (9.2799%) |
| Time-weighted return | +9.5127% | 9.5127% |
| XIRR | +19.6236% | 19.6236% |
| Monthly returns Jun→Dec | 1.1600, 1.5901, 0.2633, 1.1888, 1.9944, 1.3629, 1.5955 % | same |
| F&O realised / open / total | ₹3,02,700 / ₹24,375 / ₹3,27,075 | same |
| Stocks invested / value / XIRR | ₹11,40,000 / ₹11,86,500 / 13.3646% | same |
| Mutual funds invested / value / XIRR | ₹10,00,000 / ₹10,57,200 / 15.3005% | same |
| Demo A / B / C TWR | 12.0663 / 6.4921 / 6.9372 % | same |
| Demo A / B / C XIRR | 25.1276 / 13.4282 / 17.1559 % | same |

The Zerodha-format files in `samples/` were also imported and checked:
- The ledger gave 4 money in/out rows; trade settlements and the opening balance were ignored.
- The F&O P&L statement gave realised ₹61,250, charges ₹8,423.15 and month-end open P&L −₹4,875.
- The tradebook gave HDFCBANK FIFO profit of ₹4,800 (20 × (1,850 − 1,610)). It treated NIFTYBEES and GOLDBEES as stocks, not funds, and skipped the F&O row.
- Holdings, positions and the bot JSON were read correctly; the MISSED bot trade was skipped.
- Stock XIRR from the tradebook dates (27.38%) matched Python.

To check your own data, download a backup from the app and run `python verify.py <backup file>`.
