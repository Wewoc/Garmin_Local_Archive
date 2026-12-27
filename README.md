![Garmin Local Archive](src/screenshots/Banner_2.jpg)

![Platform](https://img.shields.io/badge/platform-Windows-blue)
![License](https://img.shields.io/badge/license-GPLv3-green)
![No Cloud](https://img.shields.io/badge/cloud-none-brightgreen)
![Release](https://img.shields.io/github/v/release/Wewoc/Garmin_Local_Archive)
[![Tests](https://github.com/Wewoc/Garmin_Local_Archive/actions/workflows/test-suite.yml/badge.svg)](https://github.com/Wewoc/Garmin_Local_Archive/actions/workflows/test-suite.yml)
[![Garmin Local Archive MCP server – quality and maintenance score on Glama](https://glama.ai/mcp/servers/Wewoc/Garmin_Local_Archive/badges/score.svg)](https://glama.ai/mcp/servers/Wewoc/Garmin_Local_Archive)

**Archive and analyze your Garmin Health data locally.**

Garmin Local Archive is a free, open-source Windows app (full Python source included) that keeps a complete, permanent copy of your Garmin Connect data on your own computer. It pulls recent days from Garmin Connect, imports your full history from the Garmin data export, and stores everything in open formats (JSON, Excel). On top of the archive you get dashboards, several export formats (JSON, CSV, InfluxDB) and an MCP server for AI analysis.

*Privacy first — inspired by European principles.*

---

## A look at the app

<a href="src/screenshots/GUI-Page_1.jpg"><img src="src/screenshots/GUI-Page_1.jpg" width="800" alt="Garmin Local Archive — Home tab" title="Home tab — fixed top area with connection status, archive stats by device, and Daily Actions (Sync / Mirror / Timer); dashboard viewer below."></a>
<br><sub>Home — connection status, archive stats by device and Daily Actions (Sync / Mirror / Timer); the dashboard viewer below.</sub>

<a href="src/screenshots/GUI-Page_2.jpg"><img src="src/screenshots/GUI-Page_2.jpg" width="200" alt="Garmin Local Archive — Files tab" title="Files tab — in-app XLSX viewer with date, steps, resting HR, body battery, sleep duration and quality per day."></a>
<a href="src/screenshots/GUI-Page_3.jpg"><img src="src/screenshots/GUI-Page_3.jpg" width="200" alt="Garmin Local Archive — Settings tab" title="Settings tab — two-column layout: credentials, paths, and sync config on the left; sync controls, timer, mirror, and output options on the right."></a>
<a href="src/screenshots/GUI-Page_4.jpg"><img src="src/screenshots/GUI-Page_4.jpg" width="200" alt="Garmin Local Archive — Chat tab" title="Chat tab — chat against a local Ollama model or a Cloud LLM (Anthropic/OpenAI), with optional live tool-calling against your archive via the MCP server for questions the daily summary alone can't answer. Chat sessions can be saved and resumed."></a>
<a href="src/screenshots/GUI-Page_5.jpg"><img src="src/screenshots/GUI-Page_5.jpg" width="200" alt="Garmin Local Archive — MCP Server tab" title="MCP Server tab — backend, port and headless-mode selection, Save Settings and Start MCP Server buttons."></a>
<a href="src/screenshots/GUI-Page_6.jpg"><img src="src/screenshots/GUI-Page_6.jpg" width="200" alt="Garmin Local Archive — Diary tab" title="Diary tab — a calendar with a dot on every day that has content, a note per day, and your own fields (numbers with units, yes/no, text, optional time, alternatives such as steps or distance) typed by hand; History, Restore from backup and a search in the notes."></a>

<sub>Files · Settings · Chat · MCP Server · Diary — click any picture to view full size.</sub>

---

## Download

| Version | Description | Requires |
|---|---|---|
| [Garmin_Local_Archive_Standalone.zip](https://github.com/Wewoc/Garmin_Local_Archive/releases/latest) | **Recommended — no setup needed** | Nothing |
| [Garmin_Local_Archive.zip](https://github.com/Wewoc/Garmin_Local_Archive/releases/latest) | Standard version | Python 3.10+ |
| [Garmin_Local_Archive_Standalone_personal_API.zip](https://github.com/Wewoc/Garmin_Local_Archive/releases/latest) | Variant B (official Personal API, your own key) | Nothing |
| [Garmin_Local_Archive_personal_API.zip](https://github.com/Wewoc/Garmin_Local_Archive/releases/latest) | Variant B, standard version | Python 3.10+ |

No install, no terminal. Download, unzip, run.
Standard version: install dependencies first — `pip install -r requirements.txt` (variant B: `pip install requests openpyxl keyring cryptography`). Variant B is described under [Personal API](#personal-api-variant-b).

The app checks GitHub for a new version on startup. Updates can be
downloaded and applied automatically; on the Standalone version this
includes a restart, on the standard version you start it again yourself.

---

## Try it first

No Garmin account yet, or just want to see it in action? A synthetic
180-day demo archive (fictional data, clearly marked as such) lets you
explore dashboards, Chat and the MCP server without connecting a real
account. See [QUICKSTART.txt](src/docs/QUICKSTART.txt), "Try it first".

---

## Project status & disclaimer

> GNU General Public License v3.0 — provided as-is, without warranty of any kind, express or implied.

- **Not an official Garmin product:** This tool is not affiliated with, endorsed, or supported by Garmin.
- **Not medical advice:** All health metrics, reference ranges, and dashboard data are for personal informational use only — not a substitute for medical advice.
- **AI and health data — handle with care:** If you use an external AI service (ChatGPT, Claude, Gemini) to interpret your data: never upload documents containing your name, date of birth, or other identifying information. Cloud AI services store what you send — linked to your account. Use a local model (Ollama) or at minimum a session without login. This includes the app's own in-app **Chat** tab — its optional Cloud backend (Anthropic/OpenAI) sends your question and any archive data the model requests to that provider's API, same as pasting into their website; with the Ollama backend, local models stay fully local, while an Ollama cloud model (name ending in `-cloud`) is processed on Ollama's servers. AI responses on health topics are statistically generated — not medically validated. Treat them as a first orientation, not a conclusion.
- **Context data:** Weather data is provided by Open-Meteo and Brightsky (DWD), pollen data and air quality data by Open-Meteo — accuracy and availability are not guaranteed. Air quality data (CAMS dataset) is available from approximately 2020 onwards.
- **Early stage:** Core functionality is stable. APIs and internal structure may still change.
- **No guaranteed support:** Development happens when time and interest allow.
- **Use at your own risk:** I am not responsible for data loss or Garmin account issues.
- **Feedback welcome:** If something feels off — logic, structure, results — open an issue.

**Scope & limitations:** Local-first, personal use, no enterprise ambitions.
- Relies on python-garminconnect. Since Garmin does not offer a public API for personal use, moste non-commercial tools share this dependency. To mitigate unannounced upstream changes, GLA automatically detects and logs structural API shifts.
- Local test suites cover the full pipeline plus a separate build-output validation suite. The full suite also runs automatically via GitHub Actions on every push to main (Windows runner), alongside dead-code and CVE-relevance checks; CodeQL security scanning runs on every push/PR to main
- HTML dashboards require a one-time internet connection to download Plotly (~3 MB) — cached locally after that
- Per-day checkpointing: an interrupted sync resumes from the last completed day, no full re-sync required
- Historical data quality depends on Garmin servers

This project is built for my own use. If it happens to be useful to others, feel free to use it — but evaluate it like any other unverified open-source tool.

**What this is not:**
Garmin Connect is still required — the app pulls data from there via API.

**A note on cloud folders:** the archive itself is stored as plaintext on disk — if `garmin_data/` lives inside a cloud-synced folder, that data gets uploaded automatically. See [SECURITY.md](SECURITY.md#container-security) for details and the encrypted Mirror alternative. This tool does not replace Connect, the Garmin app, or your device sync. It has no cloud component, no remote access, and no sharing features. The GUI and EXE are Windows-only.

---

## Why this exists

I wanted to ask an AI questions about my health data without sending that data to another cloud service. So I built a local alternative instead.

What "intraday resolution" actually means in practice:

| Metric | API resolution | Data points / day |
|---|---|---|
| Heart Rate | ~1 minute | up to 1,440 |
| Stress | ~3 minutes | up to 480 |
| Body Battery | ~15 minutes | up to 96 |
| SpO2 | ~1 hour | up to 24 |
| Respiration | variable | variable |

*→ For the full story, see [MINDSET.md](src/docs/MINDSET.md).*

---

## What makes this different

This project is as much a statement as it is a tool.

This is not a data export script — it maintains a complete, consistent
local copy of your Garmin data over time. Your data stays in open formats, readable and analyzable with any tool you choose. Local AI, cloud AI, or no AI at all. **Your data, your call.**

| Feature | Garmin Connect | Cloud-AI Bridges | **Garmin Local Archive** |
| :--- | :--- | :--- | :--- |
| **Data storage** | Garmin servers (USA) | US AI servers | **Your machine** |
| **Privacy risk** | Medium | High (training data risk) | **Minimal** |
| **Access** | Online only | Requires subscription | **100% offline** |
| **History** | Erodes over time | Depends on source | **Permanent local copy** |

---

## AI-assisted development

I can't write Python. The architecture, module boundaries, and decisions are mine. Every line of code is Claude's.

*→ How this collaboration actually worked — who had which idea, where Claude was wrong — is documented in [MINDSET.md](src/docs/MINDSET.md).*

---

## How it works

The app works in two modes: **live sync** pulls recent data directly from Garmin Connect via API; **Bulk Import** loads your complete history from a Garmin GDPR export ZIP (the daily values and, since v1.7.6, the heart-rate series over the day) — this is the primary path for recovering years of data that the API no longer serves.

Everything is stored locally in structured formats (JSON, Excel, HTML dashboards). Once downloaded, nothing is transmitted anywhere.

---

### Bulk Import

The GDPR export from Garmin contains your complete daily history.

The **Bulk Import** feature fills in the rest: request your full data export from Garmin (typically ready in 20–30 minutes), point the app at the ZIP, and your complete daily history is stored locally. The daily files in `summary/` are made from the export for every day Garmin's API did not deliver, and completed from it where the API data has gaps — what the API delivered always wins.

The import dialog offers two parts: **Daily values (JSON)** and, since v1.7.6, **Heart-rate series (FIT files)** — the heart-rate curve over the day from the FIT files of the export. Both are stored in their own folder, `garmin_data/bulk/`, next to the archive, not in `raw/`: `raw/` holds only what came from the Garmin API. A **Preview** shows what would be imported without writing anything, for both parts. AI queries (MCP) and the dashboards use the stored series for days that have no heart-rate series from the live sync, and since v1.7.6.1 the time per day in the four stress zones (rest, low, medium, high) from the export is available as well. Existing API data is never overwritten (the quality log gets a marker per imported day); since v1.7.6.2 the folder is part of the backup (`backup/bulk/`) and of the mirror.

**Export Scan** (v1.7.7, v1.7.7.1): before or after an import, the window "📂 Export Scan" (Settings → Data Collection) shows what your own export holds and how complete it is — by topic, as a table or a graph, down to one field (by month or year, its numbers over time or as a distribution), up to 12 fields side by side by date (a table, or one chart per number column) and the heart rate of any single day. It reads only and shows no file name; values stay in memory and are not written to any report or log. A short guide opens from its Help button (`src/docs/README_EXPORT_SCAN.md`).

---

### Personal API (variant B)

Garmin offers an official Personal API next to the library the app uses today. **Variant B** of this source tree fetches from it instead of the `garminconnect` library, with a key that you create at Garmin and enter in the app. Since v1.7.9.8 every release carries both variants: the files with `_personal_API` in the name are variant B, the others are variant A, the standard app described above. Each variant updates only to its own files.

**One variant per computer account.** Unzip each variant into its own folder, and do not run A and B side by side: they share the settings, the Windows Credential Manager and the lock files, and the automatic update of one can close the other.

**Running the source code in variant B** (from the `src` folder): `python compiler/select_variant.py B` writes the one line `BUILD_VARIANT` in `src/garmin/build_variant.py`, and you install `requirements-personal.txt` instead of `requirements.txt` (the same list without `garminconnect`). `python compiler/select_variant.py A` switches back, `--check` only shows the variant.

**In the app:** Settings has a section **Personal API key** (save, test and remove the key, with its expiry date). **Sync Garmin**, the daily sync (Task Scheduler) and the **Force-Refetch** then work through the Personal API; the answers of a day are kept in their own folder `garmin_data/personal/` and never mixed into `raw/`, and where a day exists in both sources the one with more content is used. The store is backed up, carried by the mirror container and restored by the mirror import, and the Archive check reports damaged files of the store. The buttons that need the `garminconnect` access (Update Live, the connection test, the background timer, the Capability Scan) do not start in variant B; they write one line to the log.

**The key is personal.** Use it only with your own tools and never give it away or publish it. It is stored encrypted, never in a log, mirror or backup, and it has an expiry date that you set when you create it at Garmin; the key section shows a warning before it runs out.

**What variant B does not deliver.** The Personal API gives less than the library variant A uses. These parts stay empty in variant B (the same table is the single source for the other documents):

| Metric | In variant B | What stays empty |
|---|---|---|
| Training status, training readiness | not in the answers of the Personal API | AI-tool fields `training_status`, `training_load_7d`, `readiness_score`, `readiness_level`, `readiness_feedback` and the alert field `acwr_status` |
| Endurance score, hill score | not taken over in this version | AI-tool fields `endurance_score`, `hill_score` |
| Race predictions | not delivered; nothing is stored | no race predictions in the archive |
| Stress curve, breathing curve, 15-minute steps | only the day totals arrive (average and maximum stress, step total, step goal) | the curves `stress_series`, `respiration_series`, `steps_series`: Timeseries, Heatmaps, Live Tracking, Explorer and Sleep & Recovery show no line for them |
| Sleep movement | sleep arrives without the movement series (the highest and lowest breathing value come with it) | nothing in the dashboards or AI tools uses the movement series |
| Heart-rate and SpO2 curves | only up to an age of 123 days (the day answers for HRV and Body Battery too) | no curve for older days; after a pause of more than 123 days the curve of the missed days cannot be fetched any more |
| Body-battery curve | none: the Personal day holds only the day report (about six change points), not the 3-minute series | `body_battery_series` stays empty at every age (Heatmap, Live Tracking, Timeseries, Explorer, Sleep & Recovery) |
| Floors climbed, distance | not taken over: the Personal values matched variant A on only 7 of 19 days for floors and on 17 of 19 days for distance | AI-tool fields `floors_climbed`, `distance` |
| Body Battery day values and levels, stress rating | the day entry of the Personal API holds the lowest, highest and latest Body Battery value, the two level events and the stress rating; the three values arrive as numbers only next to another number of the day (a day that holds nothing else stays without data), the two levels and the stress rating arrive as text; measured on 28 days of one account (2026-12-21): highest and lowest equal to variant A on 28 days, latest on 27 (within 1 on 28) | nothing for a day fetched with this version; a day stored before has `body_battery_max`, `body_battery_min`, `body_battery_end`, `body_battery_level`, `body_battery_level_end_of_day` and `stress_qualifier` empty until a Force-Refetch fetches it again (the curve stays empty, see the row above) |
| Stress average and maximum | both come from the day values Garmin reports (the average matched the Garmin Connect screen on the one day checked); the daily summary of variant A computes them from the day's stress curve instead | nothing stays empty; on 28 days of one account the variant A values were lower by a median of 1.4 (average) and 6.5 (maximum), so an archive that starts with variant A and continues with variant B shows a step there |
| Breathing disruption | not in the sleep answer of the Personal API (absent on all 60 days of one account) | AI-tool field `breathing_disruption` |
| Live data (Update Live, Live Tracking) | no live snapshot: the Update Live button starts nothing and `garmin_data/live/live.json` is never written | the Live Tracking page shows dashes for today (Body Battery, heart rate, steps, stress) and, for last night, the line "No live snapshot for last night yet — showing archived data."; the rest of the page reads the archive |

Steps, step goal, calories, intensity minutes and resting heart rate arrived with the same values as in variant A on all 19 days compared; the raw average and maximum stress values were equal too (the stress row above says what the daily summary does with them). **Source:** counts and names measured by the maintainer on one account on 2026-12-04 (19 days, not every value); other accounts can differ. What is "not taken over" is read from the code (`garmin_personal_adapter.py`). How a Garmin export you import fills these gaps has not been checked with real data yet. Some dashboards were looked at with a Personal-only archive of one account: the tabs of metrics that variant B does not deliver stay empty.

---

### Dashboards

The built-in dashboards cover roughly 90% of what most users are looking for — without any AI at all. For deeper analysis, your data is prepared in a format any local AI can work with directly.

| Dashboard | What it shows | Output |
|---|---|---|
| **Health Analysis** | HRV, Resting HR, SpO2, Sleep, Body Battery, Stress — daily values vs 90-day personal baseline vs age/fitness-adjusted reference ranges. Flags days outside range. | HTML, Mobile HTML, JSON + AI prompt |
| **Timeseries** | Intraday heart rate, stress, SpO2, body battery and respiration as zoomable charts across any date range. | HTML, Excel |
| **Heatmap** | Six intraday metrics (Heart Rate, Steps, Stress, Body Battery, SpO2, Respiration) as time-of-day × date grids — spot daily rhythms and irregularities at a glance. | HTML |
| **Daily Overview** | All summary fields in one flat table, one row per day. | Excel |
| **Health + Context** | Garmin health metrics alongside local weather and pollen data. | HTML, Excel |
| **Sleep Dashboard** | One row per night — segmented phase bar (Deep / Light / REM / Awake), sleep duration, score, quality badge, feedback label, HRV, Body Battery, and **7-day HRV moving average** (computed from archive, no extra API call). Color-coded numbers via continuous gradient against personal reference ranges. Inspired by [Garmin's own HRV pattern guide](https://www.garmin.com/en-US/blog/fitness/understanding-the-hrv-status-on-your-garmin-smartwatch/). | HTML, Excel |
| **Sleep & Recovery** | HRV, Body Battery, Sleep duration and phase breakdown (Deep / Light / REM / Awake) alongside weather and pollen context. Intraday detail per day. | HTML |
| **Explorer** | Free metric exploration — choose up to 4 metrics from all Garmin daily fields plus weather, pollen, and air quality on a shared time axis. Sleep phase breakdown and sleep quality log included. Built-in field descriptions and air quality interpretation guide. | HTML |
| **Custom Dashboard** | Pick any combination of Garmin daily fields and Context fields, set a date range, and build a one-off dashboard — no fixed field list, no specialist file written to disk. Field selections can be saved as named presets for reuse. Optional AES-256 encryption for the HTML output. | HTML, Excel |

<img src="src/screenshots/Create_report.jpg" width="800" alt="Garmin Local Archive — Create Report">
<br><sub>Create Dashboards — select dashboards and export as HTML, Excel or JSON.</sub>

<img src="src/screenshots/Dashboard.jpg" width="800" alt="Garmin Health Analysis Dashboard">
<br><sub>Analysis dashboard — daily values vs 90-day personal baseline vs age/fitness-adjusted reference ranges.</sub>

<img src="src/screenshots/sleep_dashboard.jpg" width="800" alt="Garmin Health Analysis Dashboard">
<br><sub>One row per night — segmented phase bar, duration, sleep score, quality badge, Garmin feedback text, HRV, and Body Battery. Numbers are color-coded against personal reference ranges.</sub>

<img src="src/screenshots/dashboard_mobile_landscape.jpg" width="800" alt="Garmin Health Analysis Dashboard">
<br><sub>Analysis dashboard mobile version — daily values vs 90-day personal baseline vs age/fitness-adjusted reference ranges.</sub>

**Live Tracking** — a separate, always-current view: today's progression (Body Battery, Heart Rate, Steps, Stress) plus last night's sleep summary, refreshed automatically after every sync and on demand via an "Update Live" button in the Home tab. Not part of the Create Dashboards selection above — it has its own trigger, by design. In variant B there is no live snapshot (see the table in the section "Personal API (variant B, source code only)").

---

### Export

Export Data writes your archive to external formats for other tools to
consume — a separate layer from the dashboards above, reading the same
broker data. Available from the **Dashboards** section's "Export Data"
button, per-adapter grid (toggle Health/Context/Metadata independently
per format):

| Adapter | Format | Notes |
|---|---|---|
| JSON | `.json` | Full archive, 1:1 broker output |
| CSV | `.csv` | One row per day, `health_<field>`/`context_<source>_<field>` columns — built for Excel/LibreOffice. Intraday/series fields excluded (too large for a usable spreadsheet). Metadata in a separate file. Delimiter (`;`/`,`) and decimal separator chosen together, so German Excel opens it correctly. |
| InfluxDB Line Protocol | `.txt` | Full resolution incl. intraday/series data — for feeding [garmin-grafana](https://github.com/arpanghosh8453/garmin-grafana) or similar tools without a Garmin API call of their own. |

"Save & Add to Daily Sync" persists your selection and runs it
automatically as part of every daily sync — no need to export by hand
after each sync.

<img src="src/screenshots/export_data.jpg" width="800" alt="Garmin Local Archive — Export Data">
<br><sub>Export Data — per-adapter grid for Health/Context/Metadata, JSON/CSV/InfluxDB.</sub>

---

### Diary

The **Diary** tab (v1.7.8) keeps what you type by hand: a note per day and your own values — blood pressure, hydration, weight, medication, cycle, anything you define — with numbers, yes/no or text, an optional time and alternatives such as steps or distance. The values sit next to the Garmin values and never replace them. Earlier days can be changed (the state before is kept in a history you can put back), the notes can be searched, a backup copy of the diary is kept (and restored when a file is damaged), and the mirror container carries it too. The diary is shown in the **Sleep** and **Explorer** dashboards (the note and the entries of the day you pick; the pages are local HTML files). **By default nothing of it leaves the program:** the MCP server, a cloud model and the data export cannot see it. Two switches in the MCP Server tab, both off by default, change that. **"Diary in MCP"** lets every client connected to the MCP server read your whole diary through three extra tools (`list_diary_fields`, `query_diary`, `search_diary_notes`), a cloud model included if you use the cloud chat; chats that used the diary are saved in plain text. **"Diary in data export"** (only available with the first switch on) adds the diary to the JSON export. Reference: [`src/docs/REFERENCE_DIARY.md`](src/docs/REFERENCE_DIARY.md).

---

### Chat

A native chat panel is built into the app (**Chat** tab, renamed
from "Ollama-Chat") — no separate setup beyond having Ollama
itself installed and a model pulled, or a Cloud API key configured. Two
independent choices, made before Start:

- **Backend** — a local Ollama model (fully local, no setup beyond Ollama
  itself), or a Cloud LLM (Anthropic or OpenAI — requires an API
  key, configured on the **MCP Server** tab; see the AI disclaimer above
  for what that means for your data).
- **Source** — the archived daily-summary snapshot (fast, no live query,
  the original behavior), or live **MCP tool-calling** —
  the model queries your archive on demand via the same MCP server external
  tools use, for questions the daily snapshot alone can't answer.

Replies stream in as they're generated for every combination except
Ollama + MCP tool-calling (Ollama's own streaming support for tool-calling
is not yet reliable upstream, so that one path waits for the complete
answer). Chat sessions auto-save and can be reloaded later via the
**Chat History** button — a session using live MCP data can always be
resumed; a session using the daily snapshot can only be resumed if that
snapshot hasn't changed since, otherwise it opens read-only. For connecting
external tools (Open WebUI, AnythingLLM, Claude Desktop) for more advanced
document/RAG workflows instead, see [`docs/README_APP.md`](src/docs/README_APP.md) and the **MCP
Server** section below.

---

### MCP Server

Garmin Local Archive exposes your archive to local LLMs via the [Model
Context Protocol](https://modelcontextprotocol.io/) — ask an LLM about your
health and context data directly, without exporting files or copy-pasting
into a chat window. Runs as its own standalone process, independent of the
main app.

Two ways to run it: a **▶️ Start MCP Server** button on the app's own
**MCP Server** tab (uses the same archive path and settings as the rest of
the app), or the standalone `mcp_server.exe` — a self-contained tool with
its own small window, usable even without the main app installed.

<img src="src/screenshots/GUI-MCP_1.jpg" width="500" alt="Garmin Local Archive — Standalone MCP Server">
<br><sub>Standalone MCP server window (<code>mcp_server.exe</code>) — runs independently of the main app, with its own archive path, backend selection, and live log.</sub>

Running Open WebUI (or any other MCP client) inside Docker? An opt-in
"Extra allowed hosts" field on the MCP Server tab lets you add
`host.docker.internal` — pre-filled by default — to the server's allowed-
host list, since the underlying MCP SDK otherwise rejects connections
that don't arrive as `127.0.0.1`/`localhost`.

Works with Ollama (local models, default) or an optional cloud LLM backend —
your choice, no default push toward either. Point your MCP-compatible
client (Claude Desktop, Open WebUI, or similar) at the server and start
asking questions.

**Connect:** Streamable HTTP at `http://127.0.0.1:<port>/mcp` (default
port `8756`, configurable on the MCP Server tab) — bound to localhost
only, not reachable from other machines by default. See "Extra allowed
hosts" above for Docker clients.

**Tools exposed** (see [`docs/REFERENCE_MCP.md`](src/docs/REFERENCE_MCP.md) for full signatures):

| Tool | What it does |
|---|---|
| `query_health` | Daily health metrics (e.g. sleep, stress, heart rate, body battery) for a date or date range |
| `query_context` | Weather, pollen and air-quality data for a date or date range |
| `query_fit_activities` | FIT activity data — *planned, not yet available* (see `docs/ROADMAP.md`, "FIT Pipeline") |
| `query_raw` | Archived data as stored in `raw/`, without value extraction — for list and event fields (e.g. nutrition logs, lifestyle logging) that the other tools cannot reduce to a daily value; health domain only. Floors, weigh-ins and intensity minutes exist both ways: `query_health` holds the daily value, and the two tools point to each other |
| `get_archive_metadata` | Archive coverage and quality info (date ranges, missing days, data quality) |
| `list_available_fields` | Which fields the archive actually contains, per domain |
| `refresh_cache` | Rebuilds the server's local query cache on demand, e.g. right after a sync |
| `baselines` | A health field's rolling 90-day average and normal range, day by day |
| `anomalies` | Days (or multi-day streaks) where a health field broke from its own recent pattern |
| `gaps` | Days with no usable data in a given domain and date range |
| `correlate` | How closely two fields move together over time — any combination of health and context, with optional lag (e.g. "does X today predict Y a few days later") |

With "Diary in MCP" switched on (off by default), three more tools read your own diary: `list_diary_fields`, `query_diary`, `search_diary_notes` — see [Diary](#diary).

Example: *"How did my sleep and stress compare over the last two weeks?"*
— the model calls the tools above itself and answers from your real
archive, no manual export needed. No archive yet? See
[Try it first](#try-it-first) above.

---

## Architecture

### Token security & Login

Garmin login works via SSO — logging in with email and password on every
run triggers Captcha or MFA. The solution: log in once manually, and
Garmin returns an OAuth token that handles all subsequent runs for
approximately one year. This token is equivalent to a logged-in session
and must not sit unprotected on disk.

The token is encrypted at rest. Details on the encryption design and threat model: [SECURITY.md](SECURITY.md)

The Garmin library renews the token by itself while it runs; since v1.7.8.3 the app saves the renewed token as well (before, it was discarded and the saved one could be refused after a few days). `garmin_token_log.json` shows each renewal as a `refreshed` entry, and since v1.7.8.4 the run log says after every login that the token is being watched.

---

### Pipeline

Live sync flows through the validation and quality pipeline before anything lands in the local archive; the daily values of the Bulk Import are validated and quality-checked the same way but are stored in `garmin_data/bulk/aggregates` and only joined with the API data in `summary/` (the heart-rate series from the FIT files take their own path into `garmin_data/bulk/`) — the diagram below shows the full picture of the live pipeline.

> [!TIP]
> **Pipeline Architecture:** For a detailed view of the v1.3.4 data flow including the validation layer and self-healing loop, open [screenshots/flowchart_v134.html](src/screenshots/flowchart_v134.html) in your browser.

---

### System Architecture

The diagram below shows how all components relate to each other as of v1.7.x — from API ingestion and context collection through the broker layer to dashboard export. The broker layer also includes `gateway_map`, a cross-domain routing layer used by the local MCP server among other consumers — existing dashboards are unaffected and continue to query `health_map`/`context_map` directly.

![System Architecture v1.7.x](src/screenshots/data_flow.png)

---

### What is included

The project is structured into six focused layers — Garmin pipeline, Context pipeline, Data brokers, Dashboard layer, Export/MCP layer, Desktop app. Each layer has a single responsibility — collect, validate, assess, broker, or render. No crossover between layers.

The diagram above shows how the layers connect. Each module is self-contained and designed to be extended — for a script-by-script reference (what each module does, owns, and how to add new ones), see [`docs/MAINTENANCE_GLOBAL.md`](src/docs/MAINTENANCE_GLOBAL.md).

The desktop app includes a **Background Timer** — once started, it automatically repairs failed/incomplete days, upgrades bulk-imported days within its 130-day retry window, fills missing days, keeps a raw API-response backup current, retroactively adds newly supported data fields (like step count) to already-archived days, and re-fetches bulk-imported days for the handful of data fields the official Garmin export never contains at all (HRV, SpO2, Body Battery, respiration, training status, race predictions, max metrics) — regardless of how old the day is, since that gap has nothing to do with intraday resolution — with no further manual steps in between. The timer must be started manually and only runs while the app is open — it does not resume automatically after a restart.

Data is stored in three root folders:

```
garmin_data/
├── raw/        – complete API dumps (~500 KB/day) — permanent archive / basis for dashboards and analysis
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

See [`docs/MAINTENANCE_GLOBAL.md`](src/docs/MAINTENANCE_GLOBAL.md) for full technical documentation, how to add new fields, troubleshooting, and developer notes.

---

## Testing

The test suites (one list in `run_tests.ps1`, counts in `docs/METRICS.md`) cover the full pipeline — no network, no API required
(the Chat tab's Cloud LLM/MCP-tool-calling tests mock every SDK/HTTP call,
same as everything else here):

```bash
python tests/test_local.py                    # Garmin pipeline — cross-module checks (determinism, invariants, robustness, end-to-end)
python tests/test_<module>.py                 # Garmin pipeline — one file per module of src/garmin/ (31 files, e.g. test_writer.py, test_quality.py, test_collector.py; shared setup in tests/gla_testenv.py)
python tests/test_prop_*.py  tests/test_fuzz_parsers.py   # Property tests and parser fuzzing with generated inputs (hypothesis)
python tests/test_local_context.py            # Context pipeline (external APIs mocked)
python tests/test_diary.py                    # Diary — model, writer, reader, history, search, backup, restore (no Qt)
pytest tests/test_diary_panel.py              # Diary tab and its dialogs
python tests/test_dashboard.py                # Dashboard pipeline
python tests/test_broker.py                   # Broker layer (health_map / gateway_map routing, metadata_map)
python tests/test_mcp.py                      # MCP layer (mcp_map protocol translation)
python tests/test_export.py                   # Export Layer
python tests/test_app_logic.py                # App layer (entry points, path resolution)
python tests/test_daily_update.py             # Daily update (schema check, unattended migration with its safety copy)
pytest tests/test_qt_app.py                   # PyQt6 App layer
python tests/test_static.py                   # ruff + bandit + regression guards
python tests/test_build_output.py             # Build output validation (run after build)
pytest tests/test_cloud_llm.py                # Chat tab — Cloud LLM connector
pytest tests/test_mcp_tool_chat.py            # Chat tab — Ollama + MCP tool-calling
pytest tests/test_cloud_tool_chat.py          # Chat tab — Cloud + MCP tool-calling, streaming
pytest tests/test_chat_session_store.py       # Chat tab — session save/load/resume
pytest tests/test_cloud_credential_store.py   # Chat tab — API key storage in Windows Credential Manager
pytest tests/test_mcp_process.py              # MCP Server Start/Stop process control
python tests/test_updater.py                  # T2 + T3 self-updater
```

`build_all.py` runs `run_tests.ps1` — all suites, one list, the pytest ones included — as the pre-build gate; a failing suite aborts the build before either target is built. `test_build_output.py` and `test_app_logic.py` run automatically after both builds complete, as post-build gates. `test_qt_app.py` and the Chat-tab/MCP-process suites are part of that list and can still be run on their own via `pytest`.

GUI changes are verified manually before release. Automated builds and release packaging run via a manually-triggered GitHub Actions workflow (`build-release.yml`) — not on every push, kept as a deliberate one-click step so not every commit cuts a release.

---

> ⚠️ **API Usage Notice:** This project uses an unofficial interface. Large-scale data retrieval (e.g., syncing long time ranges in a single run) may trigger rate limiting or temporary IP blocks by Garmin (HTTP 429).
>
> It is recommended to:
> - fetch data in smaller increments
> - include delays between requests
> - allow cool-down periods between sync sessions

---

*Built with Claude · [☕ buy me a coffee](https://ko-fi.com/wewoc)*
