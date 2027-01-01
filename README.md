![Garmin Local Archive](src/screenshots/Banner_2.jpg)

![Platform](https://img.shields.io/badge/platform-Windows-blue)
![License](https://img.shields.io/badge/license-GPLv3-green)
![No Cloud](https://img.shields.io/badge/cloud-none-brightgreen)
![Release](https://img.shields.io/github/v/release/Wewoc/Garmin_Local_Archive)
[![Tests](https://github.com/Wewoc/Garmin_Local_Archive/actions/workflows/test-suite.yml/badge.svg)](https://github.com/Wewoc/Garmin_Local_Archive/actions/workflows/test-suite.yml)
[![Garmin Local Archive MCP server – quality and maintenance score on Glama](https://glama.ai/mcp/servers/Wewoc/Garmin_Local_Archive/badges/score.svg)](https://glama.ai/mcp/servers/Wewoc/Garmin_Local_Archive)

**Archive and analyze your Garmin Health data locally.**

Garmin Local Archive is a free, open-source Windows app (full Python source included) that keeps a permanent copy of your Garmin Connect data on your own computer, in open formats (JSON, Excel). On top of the archive you get dashboards, exports, a diary and an MCP server for AI analysis.

*Privacy first — inspired by European principles.*

**[Download](#download)** · [Try it first](#try-it-first) · [Features](#features) · [Import paths](#what-each-import-path-delivers) · [Disclaimer](#project-status--disclaimer) · [Documentation](#documentation) · [Version history](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/VERSION_HISTORY.md) · [Changelog](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/CHANGELOG.md) · [Roadmap](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/ROADMAP.md) · [Security](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/SECURITY.md)

---

<a href="src/screenshots/GUI-Page_1.jpg"><img src="src/screenshots/GUI-Page_1.jpg" width="800" alt="Garmin Local Archive — Home tab" title="Home tab — fixed top area with connection status, archive stats by device, and Daily Actions (Sync / Mirror / Timer); dashboard viewer below."></a>
<br><sub>Home — connection status, archive stats by device and Daily Actions (Sync / Mirror / Timer); the dashboard viewer below.</sub>

---

## Download

| Version | Description | Requires |
|---|---|---|
| [Garmin_Local_Archive_Standalone.zip](https://github.com/Wewoc/Garmin_Local_Archive/releases/latest) | **Recommended — no setup needed** | Nothing |
| [Garmin_Local_Archive.zip](https://github.com/Wewoc/Garmin_Local_Archive/releases/latest) | Standard version | Python 3.12+ |
| [Garmin_Local_Archive_Standalone_personal_API.zip](https://github.com/Wewoc/Garmin_Local_Archive/releases/latest) | Variant B (official Personal API, your own key) | Nothing |
| [Garmin_Local_Archive_personal_API.zip](https://github.com/Wewoc/Garmin_Local_Archive/releases/latest) | Variant B, standard version | Python 3.12+ |

No install, no terminal. Download, unzip, run.
Standard version: install dependencies first — `pip install "garminconnect>=0.3.23" openpyxl keyring cryptography` (variant B: `pip install requests openpyxl keyring cryptography`). `requirements.txt` belongs to the source code and is not in the ZIP. Variant B is described in [PERSONAL_API.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/PERSONAL_API.md).

The app checks GitHub for a new version on startup. Updates can be
downloaded and applied automatically; on the Standalone version this
includes a restart, on the standard version you start it again yourself.

---

## Try it first

No Garmin account yet, or just want to see it in action? A synthetic 180-day demo archive (fictional data, clearly marked as such) lets you explore dashboards, Chat and the MCP server without connecting a real account. See [QUICKSTART.txt](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/QUICKSTART.txt), "Try it first".

---

## Features

- **Live sync** pulls recent days from Garmin Connect. A background timer (while the app is open) repairs and completes days.
- **Bulk Import** loads your history from the Garmin data export (ZIP): daily values and the heart-rate curve. What the API delivered is never overwritten. **Export Scan** shows what your export holds. [More](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/README_APP.md)
- **Dashboards:** health analysis, timeseries, heatmap, sleep, recovery, explorer, daily overview and your own selection, as HTML, Excel or JSON; plus a Live Tracking page. [More](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/USER_GUIDE.txt)
- **Health Summary PDF:** a printable overview of selected values with charts and tables, in English or German, for example for a doctor's visit. No medical report, and not encrypted. [More](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/USER_GUIDE.txt)
- **Context data:** weather, pollen and air quality next to your health data.
- **Export** to JSON, CSV or InfluxDB Line Protocol, on demand or with the daily sync.
- **Diary:** a note per day and your own values, typed by hand. Nothing of it leaves the program unless you switch that on. [More](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/REFERENCE_DIARY.md)
- **Chat** with a local model (Ollama or Magnitude) or a cloud model (Anthropic, OpenAI) about your data.
- **MCP server:** your own AI client (Claude Desktop, Open WebUI and others) queries the archive, on this computer only by default, over HTTP or started by the client itself (`--stdio`). [Tools](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/REFERENCE_MCP.md)
- **Backup and mirror:** automatic backups and an encrypted copy of the archive.

### What each import path delivers

| Data | Live sync (A) | Personal API (B) | Garmin export (ZIP) |
|---|:---:|:---:|:---:|
| Heart rate curve | ● | ● last 123 days | ● |
| Sleep | ● | ◐ | ◐ |
| HRV | ◐ | ◐ | ◐ weekly average only |
| Stress | ● | ◐ | ◐ |
| Body Battery | ● | ◐ | ○ |
| SpO2 | ● | ● last 123 days | ◐ |
| Respiration | ● | ○ | ◐ |
| Steps | ● | ◐ | ◐ |
| Training readiness | ◐ | – | ◐ |
| Training status | ◐ | – | – |
| Activities | ● | ● | ● |
| Race predictions | ◐ | – | ◐ dated |

● curve over the day or full record · ◐ day value · ○ fragments · – nothing

- **Live sync (A)** needs your Garmin login. It is the standard version and uses the unofficial `garminconnect` library.
- **Personal API (B)** is a separate download that uses Garmin's official Personal API with a key you create at Garmin. [What it does not deliver](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/PERSONAL_API.md)
- **Garmin export** is the ZIP with your account data that you request from Garmin.

All fields and the limits of this overview: [DATA_QUALITY_MATRIX.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/DATA_QUALITY_MATRIX.md).

---

## Project status & disclaimer

> GNU General Public License v3.0 — provided as-is, without warranty of any kind, express or implied.

- **Not an official Garmin product:** This tool is not affiliated with, endorsed, or supported by Garmin.
- **Not medical advice:** All health metrics, reference ranges and dashboard data are for personal information only.
- **AI and health data — handle with care:** A cloud AI service (ChatGPT, Claude, Gemini) stores what you send, linked to your account. Never upload your name, date of birth or other identifying information. This includes the in-app **Chat** with its cloud backend, which sends your question and the requested archive data to that provider; an Ollama model ending in `-cloud` runs on Ollama's servers. Local Ollama models stay local. AI answers on health topics are not medically validated.
- **Cloud folders:** the archive is stored as plaintext. If `garmin_data/` lies inside a cloud-synced folder, it gets uploaded. See [SECURITY.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/SECURITY.md#container-security) for details and the encrypted Mirror alternative.
- **Unofficial interface (variant A):** large requests may trigger rate limiting or temporary IP blocks by Garmin (HTTP 429). Variant A depends on `python-garminconnect`, so changes at Garmin can break it.
- **Use at your own risk:** early stage, no guaranteed support, no responsibility for data loss or Garmin account issues.
- **Scope:** local-first, personal use. It does not replace Garmin Connect, the Garmin app or your device sync, and has no cloud component, remote access or sharing. Windows only.

This project is built for my own use. If it is useful to you, feel free to use it — but evaluate it like any other unverified open-source tool. Feedback is welcome: open an issue.

---

## Documentation

| Document | What you find there |
|---|---|
| [Quickstart](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/QUICKSTART.txt) | First start and the demo archive |
| [User guide](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/USER_GUIDE.txt) | Every function of the app |
| [Desktop app](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/README_APP.md) | Setup, settings, updates, troubleshooting, external AI tools, screenshots |
| [Personal API (variant B)](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/PERSONAL_API.md) | Setup and what it does not deliver |
| [Data quality matrix](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/DATA_QUALITY_MATRIX.md) | Which field comes from which source |
| [Export Scan](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/README_EXPORT_SCAN.md) | Looking into your Garmin export |
| [Architecture](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/ARCHITECTURE.md) | Login and token, pipeline, layers, folders |
| [Testing](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/TESTING.md) | Test suites |
| [Mindset](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/MINDSET.md) | Why this exists and how it was built |
| [Version history](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/VERSION_HISTORY.md) · [Changelog](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/CHANGELOG.md) · [Roadmap](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/ROADMAP.md) | What changed and what is next |
| [Security](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/SECURITY.md) | Encryption and threat model |

---

## AI-assisted development

I can't write Python. The architecture, module boundaries and decisions are mine. Every line of code is Claude's. How this collaboration worked is documented in [MINDSET.md](https://github.com/Wewoc/Garmin_Local_Archive/blob/main/src/docs/MINDSET.md).

---

*Built with Claude · [☕ buy me a coffee](https://ko-fi.com/wewoc)*
