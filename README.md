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
git add index.html manifest.webmanifest sw.js icon-192.png icon-512.png README.md VERIFY.md verify.py samples tools .gitignore
git commit -m "Portfolio dashboard"
gh repo create portfolio-dashboard --public --source . --push
gh api -X POST repos/{owner}/portfolio-dashboard/pages -f "source[branch]=main" -f "source[path]=/"
```

## Sync all Zerodha accounts in one go

`tools/zerodha_sync.py` reads every account your trading bots are logged in to, through Kite Connect. It uses the API keys and daily access tokens already in the bot's `config.py` (`KITE_API_KEY` / `KITE_ACCESS_TOKEN` and each `KITE_<NAME>_API_KEY` / `KITE_<NAME>_ACCESS_TOKEN`). It only reads: it never logs in, places orders or edits the config.

```powershell
python tools\zerodha_sync.py --config path\to\your-bot\config.py --out $HOME\Documents
```

Run it after the bots' daily login (the tokens expire each morning), on the machine where they log in. It writes `zerodha-sync-YYYY-MM-DD.json`, which holds each account's:
- stock/ETF holdings
- Coin mutual funds
- open F&O/MCX positions (MCX lots converted to units)
- available funds

Import that file under **Data → Import**:
- The first time, choose which dashboard account each Kite client ID belongs to. The app then remembers the ID.
- Every later sync replaces those accounts' holdings and open positions.

**Load it automatically (Chrome or Edge on a computer).** On **Data → Import**, press **Choose sync folder** and pick the folder the sync writes to. From then on the newest `zerodha-sync-*.json` loads whenever you open the dashboard or come back to its tab.
- The page gets read-only access to that folder, and nothing is uploaded. The browser may ask you to allow access again from time to time.
- A file with an account the dashboard doesn't know, or with no holdings for an account that had some, opens the normal import screen for you to check first.
- If an account is missing from the file, its older figures stay and a notice says so.
- Phones and other browsers don't support this; import the file by hand there.

**Returns page (monthly F&O and equity against NIFTY 50).** Add these options to fill it:
- `--history`: month-end prices of stocks/ETFs and NIFTY 50 for the last 14 months (Kite).
- `--pnl-history <file>`: a bot server's nightly F&O P&L file, read as daily F&O P&L (default `~/claude/trade_executor/data/pnl_history.json`).
- `--bot-trades CLIENTID=<file>`: closed bot trades, used for days before the nightly file starts.
- `--mf-nav`: month-end mutual-fund NAVs from public AMFI / mfapi.in data. Only scheme codes are requested.
- `--merge <file>`: add accounts from a sync file made on another machine, so one file covers every account.

The Kite API has no history: no money in/out, past P&L or buy dates. Import each account's Console ledger, P&L and tradebook once (see below), then use the sync for current holdings and prices.

The sync file contains your real holdings. Keep it on your own devices; `.gitignore` blocks `zerodha-sync-*.json`.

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
