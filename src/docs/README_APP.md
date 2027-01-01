# Garmin Local Archive — Desktop App v1.7.9.13

Drei Dokumente:
  QUICKSTART.txt   → first-time setup in a few minutes
  README_APP.md    → installation, security, technical setup (this document)
  USER_GUIDE.txt   → all features in daily use, troubleshooting

Garmin Connect is still required — the app pulls data from there via API. This tool does not replace Connect, the Garmin app, or your device sync.

**Two versions are available:**

| | Standard | Standalone |
|---|---|---|
| Python required | Yes | No |
| `scripts/` folder needed | Yes | No |
| First launch speed | Normal | Slightly slower (first run only) |
| Stop button behaviour | Immediate process kill | Stops after current day finishes |
| Recommended for | Users who already have Python | Anyone |

---

## Project status & disclaimer

> GNU General Public License v3.0 — provided as-is.

- **Not an official Garmin product:** This tool is not affiliated with, endorsed, or supported by Garmin.
- **Unofficial API:** Garmin Local Archive uses Garmin's unofficial API — it may change or break without notice.
- **Not medical advice:** All health metrics, reference ranges, and dashboard data are for personal informational use only — not a substitute for medical advice.
- **Context data:** Weather data is provided by Open-Meteo and Brightsky (DWD), pollen data by Open-Meteo — accuracy and availability are not guaranteed.
- **Early stage:** Core functionality is stable. APIs and internal structure may still change.
- **No guaranteed support:** Development happens when time and interest allow.
- **Use at your own risk:** I am not responsible for data loss or Garmin account issues.
- **Feedback welcome:** If something feels off — logic, structure, results — open an issue.

---

## First-time setup

> Windows may show a security warning ("Windows protected your PC") for either version. Click **More info** → **Run anyway**. This happens because the .exe is not code-signed. The source code is open at github.com/Wewoc/Garmin_Local_Archive — you can review it before running.

### Standard version (`Garmin_Local_Archive.zip`)

**Step 1 — Extract the ZIP**

Download and extract. The folder must contain:

```
Garmin_Local_Archive.exe     ← double-click to launch
scripts/                     ← all .py files — must stay next to the .exe
info/                        ← documentation (optional)
```

> `scripts/` is required. Without it no buttons will work.

**Step 2 — Install Python and dependencies**

1. Download Python 3.12 or newer from https://www.python.org/downloads/ (3.14 is recommended; tested with 3.13 and 3.14)
2. Run the installer — tick **"Add Python to PATH"**
3. Open a terminal and run:

```bash
pip install "garminconnect>=0.3.23" openpyxl keyring cryptography
```

Keep the quotes and the version number: on a Python older than 3.12 this command stops with an error, while a plain `pip install garminconnect` would silently install an outdated version.

Variant B (`Garmin_Local_Archive_personal_API.zip`, see "Variant B: the Personal API") needs these instead:

```bash
pip install requests openpyxl keyring cryptography
```

**Step 3 — Run the app**

Double-click `Garmin_Local_Archive.exe`.

---

### Standalone version (`Garmin_Local_Archive_Standalone.zip`)

**Step 1 — Extract the ZIP**

Download and extract. The folder contains:

```
Garmin_Local_Archive_Standalone.exe     ← double-click to launch
info/                                   ← documentation (optional)
```

No `scripts/` folder needed — everything is embedded inside the `.exe`.

**Step 2 — Run the app**

Double-click `Garmin_Local_Archive_Standalone.exe`.

> The first launch may take a few seconds longer than usual. Windows Defender and other antivirus software sometimes scan self-contained executables on first run. This is normal.

---

## Layout overview

The app window is divided into two areas:

**Fixed top area** — always visible regardless of which tab is active:
- Connection indicators (Token / Login / API Access / Data)
- Archive status (fail / recheck / missing / range / coverage / last sync)
- Device table
- Daily Actions: **Daily Sync**, **Mirror**, **Timer**, **Documentation**

**Tab area** — six tabs:
- **Home** — Dashboard viewer (HTML dashboards)
- **Files** — Excel viewer
- **Settings** — all configuration panels
- **Chat** — native chat panel (v1.6.6, renamed from "Ollama-Chat" in v1.7.2). Backend: local Ollama, local Magnitude (v1.7.9.13) or Cloud LLM (Anthropic/OpenAI, v1.7.2). Source: archived daily summary or live MCP tool-calling (v1.7.2). Streaming replies, session history with resume
- **MCP Server** — local LLM access to your archive via the Model Context Protocol (v1.7)
- **Diary** — a note per day and your own values typed by hand, next to the Garmin values (v1.7.8); the MCP server, a cloud model and the data export see it only if you switch it on (v1.7.8.1, off by default)

-> For how to use each tab day-to-day, see USER_GUIDE.txt.

-> Diary (v1.7.8): the tab behind "MCP Server" keeps a note per day and your own fields; it needs the Data folder of the Settings tab. Earlier days can be changed (with a history), the notes can be searched, a backup copy is kept in `garmin_data/backup/diary/`, and the mirror container carries the diary. Since v1.7.8.1 the diary is also shown in the Sleep and Explorer dashboards, and two switches in the "MCP Server" tab ("Diary in MCP", "Diary in data export", both off by default) let the MCP server (three more tools) and the JSON data export use it. See USER_GUIDE.txt, Section 13.

-> Export Scan (v1.7.7): the button "📂 Export Scan" under Settings -> Data Collection, next to "API Scan", opens a window that shows what your own Garmin export holds (the guide is its Help button: README_EXPORT_SCAN.md). Since v1.7.7.1 the button "Rows ..." at a family shows up to 12 of its fields side by side by date.

-> Don't have your own archive yet? A synthetic 180-day demo archive
(ZIP + its own README) is available from the project's GitHub repo
under `src/support-tools/demo-export/` — not bundled with this app
install, download it separately, then point `GARMIN_OUTPUT_DIR` at it
to try the MCP Server tab without a real Garmin account.

---

## Settings

**Settings tab** (third tab):
- **Email** — your Garmin Connect login email
- **Password** — your Garmin Connect password (stored securely in the Windows Credential Manager, never written to disk as plain text)
- **Data folder** — where to store data (e.g. `C:\Users\YourName\local_archive`)
- **Sync mode** — `recent` for daily use, `range` for a specific period, `auto` for full history (everything since your oldest device — can take hours, **not recommended**, rate limit risk, use Bulk Import instead)
- **Export Dashboard Range** — used by Excel/dashboard export only (not the separate Export Data feature, which always uses the full archive). Leave empty for the last 30 days.
- **Age / Sex** — used by the Health Analysis dashboard for reference ranges
- **Mirror folder** — optional second location for your archive (NAS, USB, external drive). Leave empty to disable. Set once, then use the **Mirror** button to sync.
- **Theme** *(v1.7.1.8)* — colour scheme for the app window and HTML dashboards, chosen from the Settings → Design dropdown. Six built-in themes (Monochrome + Rust Accent — default, Violet/Legacy, Amber & Copper, Olive & Sand, Toxic, Ice Blue). Choosing a theme opens a restart-to-apply dialog — themes are not applied live to an already-open window.
- **Delay min / max (s)** — randomized pause between individual Garmin API requests (default: 5 / 20). Garmin Connect has no official public API — this tool uses the same endpoints the mobile app itself calls. A randomized delay within this range keeps request timing within normal usage patterns and helps avoid rate limiting (HTTP 429). Lower values increase the risk of a temporary IP ban — 5/20 is the recommended minimum. Use a dot, not a comma (`1.5`); an empty field means the default.
- **Auto-apply updates in Daily Sync** *(v1.7.2.4)* — checkbox in its own "Daily Sync" section. Saves immediately, no separate Save step needed. See "Updating the app" below for what it does.
- **Migrate data in Daily Sync** *(v1.7.6.4)* — checkbox in the same section, below the one above. Saves immediately. After an update that makes the app rewrite its summary files once, the scheduled daily sync makes a checked safety copy of your archive and does the rewrite itself, instead of stopping and asking you to open the app. Without a checked copy it changes nothing. Off by default. Details in the User Guide, Section 7.

Click **Save Settings** — settings are remembered between sessions. They apply to the sync button and to the scheduled daily sync, in every version. If the days or a pause cannot be read as a number, the sync does not start and the log says so *(v1.7.9.9)*.

---

## Variant B: the Personal API

*(v1.7.9.7; release files since v1.7.9.8)* In variant B the app uses the official Garmin Personal API with your own key instead of the `garminconnect` library. The release files of variant B carry `_personal_API` in the name (ZIP and EXE); they are installed like the variant A files described above. How to switch the source tree and the table of what variant B does not deliver are in the README (section "Personal API (variant B)").

Use one variant per computer account: unzip into its own folder and do not run A and B side by side (they share settings, Credential Manager and lock files; the automatic update of one can close the other). Variant B updates only to variant B files.

- **Settings → Personal API key:** the link below the field opens the page at Garmin Connect where you create the key; paste the key, choose the runtime you set at Garmin (or an exact date), **Save key**. The status line shows whether a key is stored and how long it lasts; **Test connection** asks the Personal API once; **Remove key** asks first. The key is never shown again, never written to a log, a mirror or a backup. The Garmin account fields (Email, Password) are hidden in variant B.
- **Sync Garmin** and the daily sync (`daily_update`, Task Scheduler) fetch through the Personal API. **Force-Refetch** asks for days, shows what would change and writes only what you confirm; a day that cannot be written is left out of the review. If a stop (key, Garmin, call budget) ends the fetch, the days fetched so far are still offered for review.
- **One run at a time:** a second Personal run, or a Force-Refetch commit while a run is going, does nothing and says so (the lock `personal/personal_run.lock`).
- **Session logs:** every Personal run writes its own log in `log/recent/` (prefix `garmin_personal`, the Force-Refetch `personal_force`); after a failed or incomplete run a copy stays in `log/fail/`.
- **While a sync or another run is going**, the key mask answers "Another operation is still running; please wait." and does nothing, so a running job is not disturbed.
- **Update Live** fetches last night's sleep, HRV and the heart-rate curve of today through the Personal API, also after a successful Sync Garmin; steps, stress and Body Battery show a day value without a curve.
- **The connection test of variant A, the background timer and the Capability Scan** do not start in variant B; each writes one line to the log.
- **The key is personal:** use it only with your own tools and never give it away.

---

## Updating the app

*(v1.7.2.4)*

When a new version is available, a popup appears on startup: **Open GitHub** (opens the release page to download manually) and **Dismiss**, same as before.

A third button, **Update**, also appears — for both the Standard and the Standalone version. Click it and the app downloads the new version, verifies it against a published checksum, applies it, and restarts — no manual download, no re-extracting a ZIP. If the checksum doesn't match (a corrupted or incomplete download), nothing is changed and the app keeps running on the current version.

**Unattended updates via Daily Sync** *(opt-in)*: tick **Auto-apply updates in Daily Sync** (Settings, its own "Daily Sync" section) and the scheduled daily sync applies a new version by itself the next time one is available — no popup, nothing to click. If the app happens to be open at that moment, it closes automatically (any unsaved changes in open fields are lost) and does not reopen afterward; the daily sync itself is unattended, so nothing would open it again automatically. Off by default.

A backup of the previous version is kept (overwritten by the next update) as a safety net, and update files are verified before anything is changed either way. *(v1.7.2.4.1)* For the **Standalone** version's GUI **Update** button, that backup is now also used automatically: the app restarts itself after applying the update, and if the new version fails to start, it rolls itself back to the previous working version without any manual steps. The **Standard** version's Update button still applies the update and closes as before — start it again yourself to use the new version.

---

## Password security

Your password is stored in the **Windows Credential Manager** (the same secure vault used by browsers and Windows itself). It is:

- Encrypted by Windows using your login credentials
- Never written to any file on disk
- Only readable by your Windows user account

To remove the stored password: open Windows Credential Manager → Windows Credentials → find `GarminLocalArchive` → delete.

---

## Settings file

All settings except the password are saved to:

```
C:\Users\YourName\.garmin_archive_settings.json
```

Delete this file to reset all settings to defaults. The password must be cleared separately via the Windows Credential Manager.

---

## Connection & Archive Status

The top section shows two things at once:

**Connection indicators** (Token / Login / API Access / Data) — updated automatically when Sync Data runs. Green = OK, red = failed, grey = not yet tested. No manual test button — the connection is verified automatically before every sync.

**Archive info panel** — populated on startup from your local data, no sync required:

- **Days** — total days tracked in the quality log
- **high / std / fail** — breakdown by quality level (colour-coded). `high` = intraday data present, `std` = full daily data without intraday (typical for older devices or older days), `fail` = nothing usable
- **Device table** — one row per device showing date range, days high, days standard, total. Double-click the `unknown` row to assign a name to legacy entries (vívoactive era and similar); double-click the row of a device that is shown with its number to name that device (since v1.7.6.9 the days of a Garmin export can be assigned to the watch that recorded them: Sync Garmin asks first, see the USER_GUIDE)
- **Recheck** — days flagged for re-download by the background timer: failed days, and flagged days that are not older than the 130-day retry window (the flag of an older day is ignored)
- **Range** — earliest and latest date in your archive
- **Coverage** — percentage of days present vs. possible days in the date range
- **Last API / Last Bulk** — most recent date imported via live sync or bulk import
- **Source** — total source files archived · files present within the last 130-day window (e.g. `175 days · 118/130d`). The 130-day window is the Background Timer's own retry window — see USER_GUIDE.txt, Section 5. ` · gave up 3` is added when Garmin has answered some days with "nothing" twice and the daily sync and the timers no longer fetch them (it stays out while there are none) — see USER_GUIDE.txt, Section 3.

The panel refreshes automatically after every Sync and Bulk Import.

-> For what the Background Timer does with this data, see USER_GUIDE.txt, Section 5.

---

## Troubleshooting

**App doesn't start**

> **Standard:** Make sure the `scripts/` folder is in the same folder as the `.exe` and contains all required files.
> **Standalone:** Open your data folder in Windows Explorer and navigate to `garmin_data\log\fail\`. Open the most recent `.log` file in Notepad — it contains the full error output. If the app never started and no data folder exists yet, use the **Copy Last Error Log** button if the app partially loaded, or re-run from the Standard version with Python to see terminal output.

**Login fails** — if Garmin requires MFA, the app will show a code input popup automatically. Enter the code from your Garmin app or authenticator.

**First login (no saved token)** — the app shows a confirmation dialog before starting the SSO login. This is intentional — garminconnect sends several requests to Garmin during login and may trigger rate limiting if repeated too quickly. An encryption key is generated automatically in the background (no password required). Click **Proceed** to continue or **Cancel** to abort.

**Token expired (sync starts slowly)** — If the log shows repeated `401` errors or `DI token refresh failed` at the start of a sync, the saved token has expired. The app recovers automatically — do not cancel. The re-login sequence takes 3–4 minutes. Wait for `✓ Login successful` before assuming something is wrong. (Until v1.7.8.2 a token that the Garmin library renewed on its own during a run was not saved, so the saved one could be rejected after a few days. Since v1.7.8.3 the renewed token is saved — `✓ Refreshed token encrypted and saved` in the log; if saving ever fails, the log says `Refreshed token not saved` and that a retry follows. Since v1.7.8.4 the log also shows one line after every successful login: `Token watch active — pair unchanged since login`, or `... pair renewed and saved at login` when the library renewed the token during that login.)

> **Standalone:** If login fails due to captcha or browser verification, download the Standard version, install Python, and run `garmin_collector.py` once in a terminal to complete verification. After that the Standalone version will work normally using the saved session.

**Password not saved between sessions** — click Save Settings after entering your password.

> **Standard:** If keyring is unavailable: `pip install keyring`.

**Antivirus flags the EXE** — this is a false positive common with PyInstaller-built executables. The source code is fully open at github.com/Wewoc/Garmin_Local_Archive. You can whitelist the file in your antivirus settings or build the EXE yourself from source.

> ⚠️ **API Usage Notice:** Variant A uses an unofficial interface. Large-scale data retrieval (e.g., syncing long time ranges in a single run) may trigger rate limiting or temporary IP blocks by Garmin (HTTP 429).
>
> It is recommended to:
> - fetch data in smaller increments
> - include delays between requests
> - allow cool-down periods between sync sessions

-> For sync errors, missing dashboard data, context/weather issues, or background timer questions, see USER_GUIDE.txt, Section 8.

---

## Good to know

- A tab, column or curve without any value in the chosen period is left out; a line on the page names it (v1.7.9.12).
- HTML dashboards need an internet connection once, to download Plotly (~3 MB). It is cached locally after that.
- The HTML output of a Custom Dashboard can be encrypted with AES-256 (optional).
- "Health Summary PDF" (Settings tab, Outputs) makes a printable summary of selected values and periods, in English or German. The PDF is not encrypted and is no medical report.
- CSV export: delimiter (`;` or `,`) and decimal separator are chosen together, so German Excel opens the file correctly. Intraday series are not part of the CSV.

---

## Screenshots

![Create Dashboards](../screenshots/Create_report.jpg)
*Create Dashboards — select dashboards and export as HTML, Excel or JSON.*

![Sleep Dashboard](../screenshots/sleep_dashboard.jpg)
*One row per night — phase bar, duration, sleep score, quality badge, Garmin feedback text, HRV and Body Battery.*

![Analysis dashboard, mobile](../screenshots/dashboard_mobile_landscape.jpg)
*Analysis dashboard, mobile version.*

![Export Data](../screenshots/export_data.jpg)
*Export Data — per-adapter grid for Health/Context/Metadata, JSON/CSV/InfluxDB.*

![Standalone MCP Server](../screenshots/GUI-MCP_1.jpg)
*Standalone MCP server window (`mcp_server.exe`).*

---

## Building from source

> **Standard version only.**

To rebuild after modifying scripts:

```bash
python build.py
```

`build.py` will automatically install PyInstaller if missing, move scripts to `scripts/` and docs to `info/`, build the EXE, and create a ZIP ready for distribution.

To build the Standalone version:

```bash
python build_standalone.py
```

---

## Appendix: Connecting external AI tools (Open WebUI, AnythingLLM)

> **Note:** This section covers optional third-party tools (Ollama, Open
> WebUI, AnythingLLM). It is not actively maintained and may fall out of
> date — check each tool's own documentation for current install steps
> and options.

Connect a local AI model to your health data. With local models, everything runs on your machine and your data never leaves your PC. Cloud backends and Ollama cloud models are the exception — see the warning below.

> ⚠️ **Before you start:** Both the built-in chat and the prompt file used by the external options contain your personal health metrics. If you use a local model (Ollama or Magnitude), your data stays on your device. If you use a cloud service — including an Ollama cloud model (name ending in `-cloud`) — remove any identifying details before uploading — name, date of birth, account information. AI interpretations of health data can be plausible but wrong. Always verify concerning findings with a healthcare professional.

### Option A — Built-in Chat (simplest, no separate setup)

1. Install Ollama: https://ollama.com/download
2. Pull a model that fits your GPU (see table below)
3. Open the **Chat** tab in the app, choose Backend **Ollama**, click **Start**

That's it — no Docker, no separate desktop app. The panel loads the same
health-analysis system prompt used by the external options below. By
default it works against the archived daily-summary snapshot; switch
Source to **MCP tool-calling** (v1.7.2) to let the model query your full
archive live instead — see `README.md`'s own Chat section for the
Backend/Source matrix and streaming/session-history details. For document
upload / knowledge-base RAG across your whole archive, use Open WebUI or
AnythingLLM below instead.

**With Magnitude instead of Ollama** (v1.7.9.13): install
[Magnitude](https://magnitude.dev/download), download a model in it, and keep
the Magnitude app (or `magnitude serve`) running. In the **Chat** tab choose
Backend **magnitude** and click **Start**. The list shows only the models
installed on this computer, not remote endpoints configured in Magnitude.
The first answer takes longer, because Magnitude loads the model then.
GLA does not start, stop or configure Magnitude.

**Which model fits your GPU?** Rule of thumb: **VRAM in GB − 2 = usable
model size** (Q4 quantization, Ollama's default). Rough guide, not a
guarantee — actual headroom depends on context length and what else is
using the GPU.

| VRAM | Rule of thumb | Example |
|---|---|---|
| 8 GB | ~6B | `qwen2.5:7b` |
| 16 GB | ~14B | `qwen3:14b` |
| 24 GB | ~22B (next common tier: ~30–32B) | — |
| 48 GB | ~46B (next common tier: ~70B) | — |

No dedicated GPU / CPU-only also works — just noticeably slower per reply,
the panel's elapsed-time counter is there for exactly this case.

### Option B — Open WebUI

1. Install Ollama: https://ollama.com/download
2. Pull a model: `ollama pull qwen2.5:14b`
3. Install Open WebUI via Docker:

```bash
docker run -d -p 3000:8080 --gpus all \
  -v open-webui:/app/backend/data \
  -e OLLAMA_BASE_URL=http://host.docker.internal:11434 \
  --name open-webui --restart always \
  ghcr.io/open-webui/open-webui:cuda
```

4. Open http://localhost:3000 → Workspace → **Knowledge** → **+ New** → point to `local_archive/garmin_data/summary`
5. In chat: type `#` → select the knowledge base

### Option C — AnythingLLM

1. Download AnythingLLM Desktop: https://anythingllm.com
2. Connect Ollama (Settings → LLM → Ollama)
3. New Workspace → Upload documents → point to `local_archive/garmin_data/summary`

### Which one to choose?

| | Built-in Chat | Open WebUI | AnythingLLM |
|---|---|---|---|
| Setup effort | None (Ollama only) | Medium (Docker) | Low (desktop app) |
| Chat interface | Basic, in-app | Full-featured | Clean, focused |
| Document/RAG quality | None — summary data only | Good | Very good |
| Best for | Quick questions without leaving the app | General AI assistant + health data | Primarily health data Q&A |

**Tip:** upload `garmin_analysis.json` directly into a chat for targeted analysis — it contains pre-processed comparisons against your personal baseline and reference ranges.

Example questions:
- *"How was my sleep and HRV last week?"*
- *"Which days had Body Battery below 30?"*
- *"Compare my resting heart rate this month vs last month."*
- *"Based on the analysis file, which metrics need attention and why?"*

### Connecting Open WebUI to the MCP Server

> **Note:** Same caveat as above — MCP client support in third-party tools
> is evolving quickly. Check Open WebUI's own documentation if this no
> longer matches what you see.

Start the MCP Server first (**MCP Server** tab in the app, or the standalone `mcp_server.exe`) — see USER_GUIDE.txt, Section 11, for backend, port, and Docker-specific settings.

In Open WebUI: **Settings → Connections → MCP Servers → Add Connection**.

- **Type:** MCP Streamable HTTP
- **Name:** any label, e.g. `GLA MCP`
- **URL:** `http://127.0.0.1:<port>/mcp` — if Open WebUI runs inside Docker, use `http://host.docker.internal:<port>/mcp` instead (the default port is `8756`; enable **Extra allowed hosts** on the MCP Server tab first, see USER_GUIDE.txt, Section 11)
- **Authentication:** None

Save the connection, then enable it in a chat via the tools/connectors picker.

**Claude Desktop** and other MCP clients connect the same server differently — usually via a JSON config file (`mcpServers` entry) rather than an in-app dialog. Check the client's own MCP documentation for the exact syntax; a client that connects to a running server uses the URL and port above. A client that starts the server itself is covered in the next section.

### Letting the client start the server itself (`--stdio`)

Some clients do not connect to a running server but start the program themselves. For these, start the server with the parameter `--stdio`. No window opens and no port is used; you do not need to start anything in GLA first. The data folder and the diary switches come from your saved MCP settings: open the **MCP Server** tab and click **Save Settings** once (without GLA: **Save** in the server's own window), otherwise the server ends at once with the message "No data folder configured". If the saved folder does not exist (renamed, moved, drive not connected), it ends with "Data folder not found".

**Build the cache once before you set up the client:** start the MCP server once from the app (or run a data export) and wait until it is ready. The first build can take several minutes on a large archive, and a client may give up before it is done. With the cache in place the start usually takes a few seconds; after a long pause, an update of the app or a change of "Diary in MCP" it takes longer.

Standalone version (`mcp_server.exe`), entry in the client's JSON config (adjust the path):

```json
{
  "mcpServers": {
    "garmin": {
      "command": "C:\\Path\\To\\mcp_server.exe",
      "args": ["--stdio"]
    }
  }
}
```

Standard version (Python): use `"command": "python"` and `"args": ["C:\\Path\\To\\scripts\\clients\\mcp_server.py", "--stdio"]`. `Starte_MCP_Server.bat` does not pass the parameter on, so do not use it here.

Good to know:

- The app does not see a server that a client started: it shows "not running" and its Stop button does not end it. Close the client before you update GLA.
- If an export or the daily sync is updating the cache at that moment, the server waits up to ten minutes and then does not start. Start the client again a little later.
- The log of such a server is in `garmin_data/log/mcp/stdio/`, its start log in `.garmin_mcp_server_boot_stdio.log` in your user folder.

### Which Ollama model works well with the MCP Server?

MCP tool-calling puts different demands on a model than the built-in
chat — the model must reliably fill required tool arguments (e.g.
`date_from`/`date_to`) and pick the right field name. Based on
internal tests across multiple sessions (v1.7.1.11–v1.7.1.15, over
1,300 tool calls across 9 local models):

| Model | Suitability | Notes |
|---|---|---|
| `qwen3:4b` and larger (8b, 14b) | Recommended | Most reliable field resolution and tool use across all tests; larger variants noticeably slower per reply |
| `qwen2.5-coder:7b` and larger | Usable | Works reliably, but occasionally gets stuck repeating a call on ambiguous or empty results instead of answering |
| `qwen3:0.6b` | Limited | Noticeably weaker than the rest of its own model family — sometimes misreads server error messages |
| `command-r7b`, `hermes3` | Not recommended | `command-r7b` consistently refused all tool use in testing; `hermes3` picked the correct field in only a fraction of cases |
| `gemma` (any size) | Not usable | No native tool-calling template in Ollama — cannot call MCP tools at all |

Rough guide, not a guarantee — results depend on the exact question
phrasing and may shift with future Ollama/model versions. Test tool and
methodology: [mcp-llm-tester](https://github.com/Wewoc/GLA-NeedfulThings/tree/main/mcp-llm-tester).

#### Response time — informal tendency, not a benchmark (2026-09-19)

Two ad-hoc timing runs give a rough sense of per-model reply speed —
tendency only, not a controlled benchmark. Raw per-question timings in
`mcp_test/results/` (not published as part of this repo).

**Run 20, 2026-09-14 — 25 simple single-field questions per model:**

| Model | Avg | Median | Max | Timeouts/errors |
|---|---|---|---|---|
| `granite4.1:3b` | 10.2s | 6.6s | 38.6s | 0/25 |
| `granite4.1:8b` | 10.8s | 7.9s | 31.6s | 0/25 |
| `qwen3:4b` | 33.4s | 31.4s | 56.6s | 0/25 |

**Run 22-2, 2026-09-17 — 60 multi-step long-range/correlation questions per model:**

| Model | Avg | Median | Max | Timeouts/errors |
|---|---|---|---|---|
| `granite4.1:8b` | 44.3s | 40.5s | 146.7s | 6/60 |
| `qwen2.5-coder:14b` | 32.5s | 15.6s | 262.2s | 7/60 |
| `qwen3:14b` | 104.2s | 94.2s | 218.9s | 1/60 |
| `qwen3:8b` | 85.9s | 70.2s | 306.0s | 6/60 |

**Gaps this leaves open — why this is a tendency, not a measured truth:**
- Different question catalogs per run (simple single-field lookups vs.
  multi-step long-range correlation questions) — times are **not
  comparable across the two tables above**. `granite4.1:8b` appears in
  both: 10.8s on the easy catalog, 44.3s on the hard one — same model,
  same hardware, just a harder question set.
- Single run per model/catalog combination, not repeated — no variance
  or confidence data, one unusually slow or fast run can shift the
  average shown.
- Background system load on the test machine during a run isn't
  controlled or logged per run.
- Timeouts/errors (up to 7 of 60 for some models) are dropped from the
  average rather than counted as a worst-case penalty — a model that
  times out often can look artificially fast here.
- No correctness/quality pass exists yet for `granite4.1` (unlike the
  models in the Suitability table above) — timing alone says nothing
  about whether its answers are usable, so it stays out of that table
  despite competitive-looking numbers here.
