# NeetiLedger: Verified Government Decisions & Policy Reforms

[![CI](https://github.com/ManOfDiamond/neeti-ledger/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/ManOfDiamond/neeti-ledger/actions/workflows/ci.yml)

A civic-tech news platform built with a **Python backend** and **SQLite ledger** that surfaces **only concrete political and government decisions** (bills, cabinet approvals, gazette notifications, budgets, welfare schemes, and regulatory orders) for common citizens, filtered free of partisan rhetoric.


## Demo video

[Watch the demo](https://manofdiamond.vercel.app/neetiledger-demo.webm)

---

## Features

- **Federal & State Navigation Bar**
  - Sticky tabs for **All** (Center + all states), **Center**, and major states/UTs (**Maharashtra**, **Karnataka**, **Tamil Nadu**, **Uttar Pradesh**, **Delhi**, **Gujarat**, **Kerala**, **Rajasthan**, **West Bengal**, **Telangana**), plus a searchable **All States & UTs** directory covering all 32 Indian states and union territories.
  - **Per-User Pinned States (`Edit Pins`, cookie-backed)**: Each visitor can pin, unpin, and reorder states in their own browser cookie (`neeti_pinned_states`). Includes **Sort by Nearest (GPS)** (100% client-side Haversine distance against state capital coordinates) and a **nearest to:** dropdown fallback. New visitors keep the default order.
- **Transparent Multi-Source Confidence Score (0–100%)**
  - **Official Record Verification (0–40 pts)**: Gazette of India, PIB, Sansad, RBI, MeitY, FinMin, and automatic `*.gov.in` / `*.nic.in` Tier 1 recognition.
  - **Independent Multi-Source Corroboration (0–30 pts)**: Unique domain deduplication and cross-tier diversity with diminishing returns.
  - **Cross-Source Consistency (0–20 pts)**: Token & numeric overlap across sources (penalizes contradicting figures without penalizing omitted numbers).
  - **Metadata Completeness & Freshness (0–10 pts)**: Effective date, issuing ministry, summary brief, and dated record.
- **Plain-Language Summaries & Expandable Dropdowns**
  - Clean headline view with jurisdiction/category/status pills, **first-reported local timestamp** (earliest reporting outlet across clustered sources), and circular confidence gauge.
  - Expanding any headline reveals the plain-language brief, *"What Changes for You"* takeaways, key metadata grid, 4-part score breakdown, verified source cards (with publish timestamps and a **`First reported`** badge), copy-brief, and bookmark controls.
- **Political Noise Classifier & Live RSS Pipeline**
  - Filters out election rallies, partisan attacks, opinion columns, and unacted promises.
  - Polls **40 verified English RSS feeds in parallel** (PIB official releases, Union Cabinet/Parliament/Gazette wire, State Cabinets/DIPR wire, dedicated per-state feeds for all 32 Indian states and UTs, *The Hindu* National & States, *The Indian Express*, *The Economic Times* Economy Policy, and *Mint*).
  - **Tab-scoped manual sync**: Button dynamically changes to **Sync Live Feeds** (`All`), **Sync Center** (`Center`), or **Sync \<State\>** (any state/UT tab).
  - **Background auto-sync & retention pruning** (local/persistent deployments): Refreshes every 30 minutes and prunes unbookmarked live entries older than 90 days (preserving bookmarks, submitted entries, and the curated baseline archive).
- **Theme Switcher & Reader Polish**
  - Masthead dropdown supporting **Follow System** (default, tracks OS live), **Light**, and **Dark** themes, saved in `neeti_theme` cookie and applied before first paint.
  - **Per-user Saved / Bookmarked decisions**: Stored in browser `localStorage` (`neeti_saved_decisions`, keyed by decision `slug` with full snapshots), so each visitor keeps their own saved list and bookmarks survive Render free-tier spin-downs, Vercel `/tmp` resets, and 90-day pruning.
  - Floating **Scroll to Top** button, **Check & Submit** multi-source analyzer modal, and centered footer with public-source accuracy disclaimer.

---

## Local Quick Start

Requires Python 3.10+ and `requests` (`pip install -r requirements.txt`).

```bash
git clone https://github.com/ManOfDiamond/neeti-ledger
cd neeti-ledger
pip install -r requirements.txt
python3 run.py --port 8080 --sync
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080).

### CLI Flags & Environment Variables

| Flag | Env Var | Default | Description |
| :--- | :--- | :---: | :--- |
| `--host` | N/A | `127.0.0.1` | Bind host (`0.0.0.0` for containers) |
| `--port` | N/A | `8080` | Bind port |
| `--sync` | N/A | `false` | Run a live RSS sync on startup |
| `--sync-interval` | `NEETI_SYNC_INTERVAL_MIN` | `30` | Background auto-sync interval in minutes (`0` disables) |
| `--retention-days` | `NEETI_RETENTION_DAYS` | `90` | Prune unbookmarked live entries older than N days (`0` disables) |
| `--reseed` | N/A | `false` | Refresh curated baseline records |
| N/A | `NEETI_DB_PATH` | `data/neeti_ledger.db` | Custom SQLite file path |
| N/A | `CRON_SECRET` | *(unset)* | Optional bearer secret protecting `GET /api/sync` |

---

## Deploying to Vercel

This repository includes ready-to-use Vercel configuration:

- [`vercel.json`](vercel.json): Serves `frontend/*` statically, routes `/api/*` to `api/index.py` (`maxDuration: 60s`), and configures a daily cron job (`0 6 * * *`) hitting `/api/sync`.
- [`api/index.py`](api/index.py): Serverless Python handler wrapping `NeetiHandler`, defaulting `NEETI_DB_PATH` to `/tmp/neeti_ledger.db` and bootstrapping the schema + baseline archive on cold start.
- [`requirements.txt`](requirements.txt): Declares `requests>=2.31.0`.

### Steps

1. **Fork this repository** on GitHub to your own account.
2. Go to [vercel.com/new](https://vercel.com/new) and connect your GitHub account if prompted.
3. Select your **forked** `neeti-ledger` repository and click **Import**.
4. *(Optional, recommended)* Under **Environment Variables**, add `CRON_SECRET` with a random string so only Vercel Cron can trigger `GET /api/sync`.
5. Click **Deploy**. Vercel will detect `vercel.json`, install `requirements.txt`, serve `frontend/` statically, and expose `/api/*` via `api/index.py`.
6. Open your deployed `.vercel.app` URL and click **Sync Live Feeds** to populate `/tmp` with the latest Center & State decisions.

*(Tip: Keep your fork up to date with upstream changes via **Sync fork** on GitHub. Vercel will automatically redeploy on each push.)*

### Important Serverless Notes

- **Ephemeral `/tmp` storage**: On Vercel, `/tmp/neeti_ledger.db` resets across serverless cold starts (the app automatically re-seeds the 22 curated baseline decisions, and **Sync Live Feeds** repopulates live decisions in seconds). Per-user **Pinned States** and **Theme** preferences live in browser cookies, so they persist permanently regardless.
- **Cron frequency**: Vercel's free Hobby plan allows daily cron runs (`0 6 * * *`). On Pro, you can change the schedule in `vercel.json` to `"*/30 * * * *"`.
- **Want permanent server-side persistence?** Either swap SQLite for **Turso** / **Neon Postgres** / **Supabase**, or use **Deploying to Render** below.

---

## Deploying to Render

Render runs the full persistent Python server (`run.py`) with zero code changes, keeping the 30-minute background auto-sync thread and (on Starter + Disk) a permanent SQLite file.

### Steps

1. **Fork this repository** on GitHub to your own account.
2. Go to [dashboard.render.com](https://dashboard.render.com), click **New +**, and choose **Web Service** (or **Blueprint** to load [`render.yaml`](render.yaml) automatically).
3. Connect your GitHub account and select your forked `neeti-ledger` repository.
4. Configure the service (pre-filled if using `render.yaml`):
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**:
     ```bash
     python3 run.py --host 0.0.0.0 --port $PORT --sync --sync-interval 30 --retention-days 90
     ```
   - **Health Check Path**: `/api/health`
5. *(Recommended for permanent SQLite storage, requires Starter plan or higher)*:
   - Under **Disks**, add a **1 GB** disk mounted at `/var/data` (named `neeti-data`).
   - Under **Environment Variables**, set:
     - `NEETI_DB_PATH=data/neeti_ledger.db`
     - `NEETI_SYNC_INTERVAL_MIN=30`
     - `NEETI_RETENTION_DAYS=90`
6. Click **Create Web Service**. Render will build, run the initial live sync, enable the 30-minute background auto-sync, and give you a live `https://*.onrender.com` URL.

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

---

## Project Structure

```text
neeti-ledger/
├── api/
│   └── index.py              # Vercel serverless Python entrypoint
├── backend/
│   ├── app.py                # HTTP server, REST API & cron guard
│   ├── config.py             # Jurisdictions, source registry, 40 live RSS feeds
│   ├── classifier.py         # Government-decision vs rhetoric filter & jurisdiction detector
│   ├── confidence.py         # 4-factor multi-source confidence score engine
│   ├── summarizer.py         # Extractive plain-language summarizer & takeaways
│   ├── ingestion.py          # Parallel RSS sync, clustering, timestamps & auto-sync loop
│   ├── database.py           # SQLite schema, migrations, queries & retention pruning
│   └── seed_data.py          # Curated offline-ready baseline decisions
├── frontend/
│   ├── index.html            # Accessible civic-editorial dashboard markup
│   ├── styles.css            # Light & Dark editorial design system
│   └── app.js                # Tabs, pin editor cookie, nearest-state sort, theme dropdown, sync
├── tests/
│   └── test_engine.py        # Unit & API integration tests
├── run.py                    # Local server launcher
├── requirements.txt          # Python dependency for Vercel & Render
├── render.yaml               # Render Blueprint config (web service + persistent disk)
├── vercel.json               # Vercel routing & cron config
├── LICENSE                   # GNU AGPL-3.0 full license text
├── NOTICE                    # Copyright & attribution notice
├── .env.example              # Environment variable template
└── README.md
```

---

## License

NeetiLedger is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)**. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE) for details. Any modified version hosted as a network service must also make its source code available under the same license. *(This license covers the NeetiLedger codebase only, not third-party news or government content fetched via RSS.)*

---

*Disclaimer: NeetiLedger aggregates information from publicly available sources, which may occasionally be incomplete or inaccurate. Always verify critical details against official government notifications.*
