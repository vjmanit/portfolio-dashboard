# Portfolio — combined trading accounts

A private dashboard that combines several broker/demat accounts (for example several family members' Zerodha accounts) into one portfolio.

- **Overview:** current value, net capital, overall P&L, XIRR, time-weighted return, and each account's and asset type's share.
- **Monthly:** P&L and % return each month (Modified Dietz, so deposits never count as profit), a chart, a history table, and money in/out per account.
- **F&O:** realised and open P&L, monthly, by account, and as a % of capital.
- **Invest:** stocks and mutual funds, with invested vs current value, gain and XIRR. You can update prices inline.
- **Data:** manual entry forms, file import, an entries list with undo for imports, backup/restore, CSV export and an optional PIN lock.

## Privacy

- All data is stored in the browser's `localStorage` on the device you use. There is no server, no account and no analytics.
- The page has a Content-Security-Policy with `connect-src 'none'`, so the browser itself blocks the app from sending data anywhere.
- Files you import are read inside the browser and never uploaded.
- **PIN lock** (Data → Backup & lock) encrypts the stored data with AES-256-GCM. The key is derived from your PIN with PBKDF2 (250,000 rounds). If you forget the PIN, only a backup can restore the data.
- **Backup files are not encrypted.** Keep them private and never commit them to git (`.gitignore` blocks `*backup*.json`).
- Each device keeps its own copy. To move data between phone and PC, download a backup on one and restore it on the other.

## Run it

**On this PC:** double-click `index.html`, or run it with a local server so it can also work offline as an app:

```powershell
python -m http.server 8766 --bind 127.0.0.1 -d portfolio-dashboard
```

Then open http://localhost:8766.

**On your phone:** host the folder on GitHub Pages (see below), open the link in Chrome, then use ⋮ → *Add to Home screen*. Only the app's code is published there. Your numbers stay on each device.

### GitHub Pages

The free GitHub plan serves Pages only from a **public** repository. That is fine here because the repository holds code and fake demo data only. Never add your backups or broker exports to it.

```powershell
cd portfolio-dashboard
git init
git add index.html manifest.webmanifest sw.js icon-192.png icon-512.png README.md VERIFY.md verify.py samples .gitignore
git commit -m "Portfolio dashboard"
gh repo create portfolio-dashboard --public --source . --push
gh api -X POST repos/{owner}/portfolio-dashboard/pages -f "source[branch]=main" -f "source[path]=/"
```

## Importing from Zerodha

| What | Where to download it | What the app does with it |
|---|---|---|
| Money in / out | Console → Funds → Statement (ledger) CSV | "Bank Receipts" become money in, "Bank Payments" become money out; everything else is ignored |
| F&O and equity P&L | Console → Reports → P&L, **one month per file** | Realised P&L per segment, plus the charges from the summary and month-end unrealised P&L |
| Stocks / funds trades | Console → Reports → Tradebook | Buy/sell dates for exact XIRR; realised P&L worked out first-in-first-out. F&O rows are skipped |
| Holdings | Kite → Holdings → Download, Console holdings, or Coin holdings | Replaces that account's holdings, with current prices |
| Open F&O positions | Kite → Positions → Download | Unrealised F&O P&L for the current month |
| Bot trade logs | Trading-bot JSON logs (`*_trades.json`, a list of trades with `day`, `mode`, `status`, `pnl_inr`) | One F&O P&L entry per closed LIVE trade, before charges |

Avoid double counting: for any month, take F&O P&L **either** from the Console P&L file **or** from bot logs plus manual entries, not both. The app warns when one month has P&L from more than one source.

CSV templates for other brokers, or for typing data into a spreadsheet, are on the Data → Import page. Example Zerodha-format files are in `samples/`.

## How the returns are calculated

See **Data → How returns work** in the app, or [VERIFY.md](VERIFY.md) for the worked example and the independent cross-check.
