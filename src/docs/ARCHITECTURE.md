# Garmin Local Archive — Architecture

### Token security & Login

Garmin login works via SSO — logging in with email and password on every
run triggers Captcha or MFA. The solution: log in once manually, and
Garmin returns an OAuth token that handles all subsequent runs for
approximately one year. This token is equivalent to a logged-in session
and must not sit unprotected on disk.

The token is encrypted at rest. Details on the encryption design and threat model: [SECURITY.md](../../SECURITY.md)

The Garmin library renews the token by itself while it runs; since v1.7.8.3 the app saves the renewed token as well (before, it was discarded and the saved one could be refused after a few days). `garmin_token_log.json` shows each renewal as a `refreshed` entry, and since v1.7.8.4 the run log says after every login that the token is being watched.

---

### Pipeline

Live sync flows through the validation and quality pipeline before anything lands in the local archive; the daily values of the Bulk Import are validated and quality-checked the same way but are stored in `garmin_data/bulk/aggregates` and only joined with the API data in `summary/` (the heart-rate series from the FIT files take their own path into `garmin_data/bulk/`) — the diagram below shows the full picture of the live pipeline.

> [!TIP]
> **Pipeline Architecture:** For a detailed view of the v1.3.4 data flow including the validation layer and self-healing loop, open [screenshots/flowchart_v134.html](../screenshots/flowchart_v134.html) in your browser.

---

### System Architecture

The diagram below shows how all components relate to each other as of v1.7.x — from API ingestion and context collection through the broker layer to dashboard export. The broker layer also includes `gateway_map`, a cross-domain routing layer used by the local MCP server among other consumers — existing dashboards are unaffected and continue to query `health_map`/`context_map` directly. The groups "Personal API (Variant B)" and "App (Variant B)" show the second access path through Garmin's official Personal API: it keeps its own store (`personal/`) and hands its days to the shared `summary/` files and the quality log.

![System Architecture v1.7.x](../screenshots/data_flow.png)

---

### What is included

The project is structured into six focused layers — Garmin pipeline, Context pipeline, Data brokers, Dashboard layer, Export/MCP layer, Desktop app. Each layer has a single responsibility — collect, validate, assess, broker, or render. No crossover between layers.

The diagram above shows how the layers connect. Each module is self-contained and designed to be extended — for a script-by-script reference (what each module does, owns, and how to add new ones), see [`docs/MAINTENANCE_GLOBAL.md`](MAINTENANCE_GLOBAL.md).

The desktop app includes a **Background Timer** — once started, it automatically repairs failed/incomplete days, upgrades bulk-imported days within its 130-day retry window, fills missing days, keeps a raw API-response backup current, retroactively adds newly supported data fields (like step count) to already-archived days, and re-fetches bulk-imported days for the handful of data fields the official Garmin export never contains at all (HRV, SpO2, Body Battery, respiration, training status, race predictions, max metrics) — regardless of how old the day is, since that gap has nothing to do with intraday resolution — with no further manual steps in between. The timer must be started manually and only runs while the app is open — it does not resume automatically after a restart.

Data is stored in three root folders:

```
garmin_data/
├── raw/        – normalized daily data from the API (~500 KB/day) — permanent archive / basis for dashboards and analysis
├── source/     – unmodified API responses (~250 KB/day) — replay-safe intraday backup
├── summary/    – compact daily JSONs (~2 KB/day)  — basis for dashboards and analysis; for export days API data first, the export fills the gaps (v1.7.6.1)
├── bulk/       – data from the Garmin export: heart-rate series (one JSON per day), daily values (bulk/aggregates, v1.7.6.1) + the unchanged export files — separate from the API archive (v1.7.6); backed up in backup/bulk/ and carried by the mirror (v1.7.6.2)
├── personal/   – answers of the official Garmin Connect Personal API (variant B, v1.7.9.x); backed up in backup/personal/ and carried by the mirror
└── log/        – session logs, quality register, encrypted token (and, once you use the Personal API, its encrypted key)

context_data/
├── weather/summary/     – daily weather archive (Open-Meteo)
├── pollen/summary|raw/  – daily / hourly pollen archive (Open-Meteo Air Quality)
├── brightsky/summary|raw/    – daily / hourly weather archive (Brightsky DWD)
└── airquality/summary|raw/   – daily / hourly air quality archive (Open-Meteo Air Quality)

diary_data/
├── fields.json  – the fields of your diary (v1.7.8)
└── days/        – one file per day with a note, entries or a history
```

---

See [`docs/MAINTENANCE_GLOBAL.md`](MAINTENANCE_GLOBAL.md) for full technical documentation, how to add new fields, troubleshooting, and developer notes.
