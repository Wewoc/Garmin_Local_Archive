# Garmin Local Archive — Version History

Feature-driven log — for technical details, see [CHANGELOG.md](CHANGELOG.md).

## v1.7.9.13 — Chat with Magnitude

- The chat can use local models of Magnitude, next to Ollama and the cloud providers (v1.7.9.13).

## v1.7.9.12 — Live data in build B, dashboards without empty tabs

- Build B now has live data: last night, the heart-rate curve and HRV of today, and day values for steps, stress and Body Battery (v1.7.9.12).
- Dashboards leave out tabs and columns without data in the chosen period and say what is missing (v1.7.9.12).

## v1.7.9.11 — MCP over stdio, Health Summary PDF

- A client such as Claude Desktop can start the MCP server itself, without a window or a port.
- A new Health Summary PDF puts selected values of several periods on pages to print or hand over.
- A damaged day file now costs only its own day instead of the whole period.
- The MCP server window has no Restart button any more: close it and start the server again.

## v1.7.9.9 – v1.7.9.9.1 — Settings and live data corrected

- The scheduled daily sync and the standalone app now use the days and pauses you set, and saving no longer resets the design and the Daily Sync options (v1.7.9.9).
- After a stopped sync or a failed fetch the last live data stays as it is (v1.7.9.9).
- The standard version now needs Python 3.12 or newer (v1.7.9.9).
- The programs contain newer libraries without known vulnerabilities (v1.7.9.9.1).

## v1.7.9.2 – v1.7.9.8 — Personal API (build B)

- The official Garmin Connect Personal API is prepared as a second source next to the library the app uses today: your key is stored encrypted, and the answers are kept in a store of their own and are never mixed into the existing raw files (v1.7.9.2, v1.7.9.3).
- Where a day exists in both sources, the one with more content is used; a day only the Personal API holds gets its own daily summary, and the dashboards read both sources (v1.7.9.4).
- The new store is backed up, carried by the mirror container and restored by the mirror import, and the Archive check reports damaged files of the store (v1.7.9.5).
- A Force-Refetch for the new store is built: it fetches days again, shows what would change and writes only what you confirm, with a safety copy and a way back; which source a value of a day comes from can be told (v1.7.9.6).
- A build can now run on the Personal API alone: a switch between the two builds, the key input in the settings, the sync button, the daily run and the Force-Refetch work in the new build, and what only the old build can do says so instead of starting; some metrics stay empty in the new build, and the README lists them (v1.7.9.7).
- Days whose highest, lowest and last Body Battery value were empty although Garmin had sent them can be filled: the app asks first and makes a safety copy (v1.7.9.7).
- Build B can be downloaded like the standard app: every release carries both variants, and each updates only to itself (v1.7.9.8).

## v1.7.9.1 — The same rule for the background timers, a shorter retry window

- The background timers leave out a day Garmin has answered "nothing" twice, like the daily run, and the Archive status shows how many days were given up (v1.7.9.1).
- The retry window for upgrading days is now 130 days instead of 180, and the "Recheck" count shows only flags that still count (v1.7.9.1).
- A bug that could stop the background timer silently after a Bulk Recheck run is fixed.

## v1.7.9.0 — Smarter retry of empty days

- A day Garmin has clearly answered with "nothing" twice is no longer fetched again by the daily run, so such days no longer hold up the days behind them; the log says how many were given up (v1.7.9.0).
- Days you ask for by date, and a Force-Refetch, are still fetched, and a Force-Refetch starts the count again (v1.7.9.0).

## v1.7.8 – v1.7.8.5 — Diary

- New "Diary" tab: a note per day and your own values (blood pressure, hydration, weight, medication, cycle, anything you define), typed in by hand; they sit next to the Garmin values and never replace them.
- Your own fields with numbers, yes/no or text, an optional time, alternatives such as steps or distance, and start templates for common cases; earlier days can be changed, and the state before is kept in a history you can put back.
- Search in your notes; a click on a hit opens the day.
- A backup copy of the diary is kept and can be restored when a file is damaged; the mirror container carries the diary too (an older app version ignores that part).
- The diary shows in the Sleep and Explorer dashboards (v1.7.8.1); the MCP server (three new tools) and the JSON data export can use it only if you switch it on, both switches are off by default.
- Saving is safer: every file is now written through one shared routine that waits briefly for a locked file and reports a full or failing disk instead of calling the save a success (v1.7.8.2).
- A Garmin login that the library renews on its own is now saved, so the saved login should no longer be refused after a few days; the log says after each login that this is being watched (v1.7.8.3, v1.7.8.4).

## v1.7.7 – v1.7.7.1 — Export Scan

- New "Export Scan" window: shows which data your own Garmin export holds and how complete it is, by topic, as a table or a graph.
- Look into one field (by month or year, its numbers over time or as a distribution, with units where there is evidence) and into the heart rate of any single day.
- Reads only: nothing is written to your archive, and no file name or value goes into a report or the log.
- Choose up to 12 fields of a family and see them side by side by date, as a table or as one chart per number column (v1.7.7.1).
- A short guide opens from the Help button of the window.

## v1.7.6 – v1.7.6.12 — Garmin Export as a Second Source

- The import of the Garmin export now reads heart-rate series, daily values, health status, pulse alerts, training readiness and race predictions (v1.7.6 – v1.7.6.7, v1.7.6.10); race predictions that older days lack can be asked from Garmin in a few requests (v1.7.6.11.2).
- Garmin API data wins, the export fills the gaps; new stress-zone times for AI queries and dashboards (v1.7.6.1).
- Export data is part of backup and mirror; safety-copied migration, rebuild and repair steps bring older archives onto the new layout. Older app versions cannot read the rebuilt daily files (v1.7.6.2 – v1.7.6.5, v1.7.6.9).
- The import log compares export and Garmin API days; damaged foreign files no longer stop the import (v1.7.6.8, v1.7.6.11 – v1.7.6.11.1); the tests of all new parts were checked with deliberate faults (v1.7.6.12).
- New: "Migrate data in Daily Sync" setting and an in-app documentation window (v1.7.6.4).

## v1.7.5.x — Statistics and Clearer Tools for AI Queries

- New statistics for AI queries: rolling baselines and normal ranges per health value, anomaly and streak detection, gap detection (now for health data too), and correlations between any two values with an optional day offset, for example "does pollen affect my HRV?".
- AI clients are guided better: short, clear tool descriptions; asking for a raw value that has a processed counterpart (floors, weight, intensity minutes) now points to the right tool; raw queries can be limited to one field; "stress_index" resolves to average stress.
- Backup entries follow rewritten days; the resting heart rate of imported days was corrected (v1.7.5.6 – v1.7.5.7).

## v1.7.4.x — Export Layer and Reliability

- New "Export Data" panel: export archive data as JSON, CSV or InfluxDB line protocol (for example for Grafana), optionally as part of the daily sync.
- Fixed: "Update Live" ignored the request-delay settings; five Heatmap tabs were too narrow; Export Data never ran in the headless daily sync; the dashboard range setting was ignored in the daily sync.
- An unreadable quality log is now restored from the backup instead of silently starting empty; Force-Refetch now updates the backup ZIP; mirror import rejects paths that point outside the archive.

## v1.7.3.3 – v1.7.3.4 — Security Hardening and Fixes

- Security: the dashboard viewer and the Excel preview now really run with their intended restrictions (file and remote access, pop-ups, plugins, clipboard); the hardening was documented but had never been switched on.
- Fixed: the Sleep dashboard showed "not available" on the mobile home page.
- Automated tests and checks now run on every push; release builds are started by hand.

## v1.7.3.2 — Demo Archive for Trying the MCP Server

- New synthetic demo archive (180 days of fictional health + weather/pollen data) lets anyone try the MCP server's AI querying without a real Garmin account — no setup beyond pointing the app at the downloaded folder.

## v1.7.3 — Background Timer Fills In Gaps From Old Bulk Imports

- Days imported from an older bulk export are missing several optional health metrics (HRV, SpO2, Body Battery, respiration, training status, race predictions, max metrics) — the background timer now fetches these automatically over time, without ever overwriting data the import already had.
- Fixed: the Timer's own Min/Max Interval and Days-per-Run settings fields were not actually being applied.

## v1.7.2.4.x — Self-Updater

- New "Update" button downloads, verifies, and applies a new version in place, then restarts the app automatically — no more manual download and re-extracting the ZIP.
- Optional unattended auto-apply via the scheduled Daily Sync.
- If a new version fails to start, it's automatically rolled back to the previous working version — no manual recovery needed.

## v1.7.2.x — Chat with Live Access & Cloud AI

- Chat now reads live from the archive instead of only a daily snapshot.
- Optional cloud AI connection (Anthropic/OpenAI) for real-time, word-by-word responses.
- Chat history is saved and preserved across model switches.
- New check function finds and repairs faulty location data in the context archive.

## v1.7.1.x — Improved Chat & New Health Metrics

- Chat reliably understands casual language, shorthand, and typos.
- Asks for clarification on ambiguous requests instead of returning wrong values.
- 23 additional health metrics (including training status, calories, HRV) and blood pressure now queryable in chat.
- New "Force Refetch" function for reloading individual days on demand.
- Theme switcher for the UI completed.

## v1.7.0.x — AI Querying of the Archive

- The archive can be queried in natural language via a local AI (MCP server).
- Integration for external programs such as Open WebUI.

## v1.6.9.x — Fixes

- Fixed empty sleep dashboard preview on the mobile home page.

## v1.6.8.x — API Scan for New Data Types

- New "API Scan" function: detects additional Garmin data types supported by your device and makes them usable in dashboards.

## v1.6.6.x – v1.6.7 — Chat with Local AI

- Local AI (Ollama) integrated directly into the app — no external companion program needed anymore.

## v1.6.5.x — Live Tracking Dashboard

- New "Live Tracking" dashboard: current-day status for Body Battery, heart rate, steps, stress, and last night's sleep.
- Explorer and Heatmap dashboards now automatically adapt to the available data range.
- Fixed: wrong timezone in intraday charts.
- Fixed: "Live Tracking" wasn't updating in the standalone version.

## v1.6.4.x — Custom Dashboard Builder

- Build your own dashboards from freely selectable data fields, save as a template, and encrypt.

## v1.6.3.x — Steps in Detail

- Step history (intraday) is now also captured, including backfill for already-archived days.
- New Heatmap dashboard.
- Fixed: SpO2 and respiration rate were showing empty in several dashboards.

## v1.6.2.x — Sleep Dashboard with Drilldown

- Clicking a night in the Sleep dashboard jumps straight to its intraday data (heart rate, stress, Body Battery, respiration).

## v1.6.1 — Encrypted Dashboard Export

- Dashboards can be exported password-protected and encrypted (e.g. for USB drives).

## v1.6.0.x — New Home Page & Archive Protection

- New home page: connection status, archive overview, and device list always visible.
- New "Silo Check" function: finds and repairs inconsistencies in the archive.
- The unmodified original response from Garmin is now also stored permanently (protection against future data loss).
- Several sync- and crash-related bug fixes.

## v1.5.8.x – v1.5.9 — Mobile Home Page

- Standalone version starts significantly faster.
- New mobile home page with archive status and links to the dashboards, accessible from your phone's browser.
- New "Files" tab: view Excel dashboards directly in the app without opening Excel.

## v1.5.7.x — Clearer Quality Levels

- Quality levels renamed and corrected ("high/standard/failed").
- New device overview table in the app.

## v1.5.6.x — Encrypted Mirror Export

- Mirror export to USB/NAS/cloud is now a single encrypted file instead of an open folder.
- Fixed: days with only a step count were incorrectly rated as higher quality.

## v1.5.4.x – v1.5.5.x — New User Interface

- Complete overhaul of the user interface to a more modern window system.
- Dashboards can now be viewed directly in the app, without an external browser.
- Login flow secured: active confirmation required before every first-time login.

## v1.5.0.x – v1.5.1.x — Automatic Archive Backup

- New backup function: the archive is automatically backed up and restored if corrupted.
- Mirror export to external drives added.
- Fixed Garmin login issue.
- New "HRV 7-day avg" column in the Sleep dashboard.

## v1.4.9.x — New Color Scheme

- New color scheme (dark purple) and new logo.
- New button to automatically set up a Windows scheduled task for the daily sync.

## v1.4.8 — Sleep Dashboard

- New Sleep dashboard with a night-by-night overview (sleep phases, duration, score, HRV, Body Battery).

## v1.4.6 – v1.4.7.x — New Weather Source

- New weather source (German Weather Service/DWD) for more accurate weather data in Germany.
- New "Explorer" dashboard: freely combine any metrics in one chart.
- Dashboards now automatically adapt to the available data range.

## v1.4.0.x – v1.4.5 — Login & Data Fixes

- Fixed Garmin login after changes on Garmin's side.
- Days imported from a GDPR export are automatically replaced by better live data once available.
- Values outside plausible ranges are now detected and downgraded in quality instead of being silently accepted.

## v1.3.0.x – v1.3.4 — GDPR Data Import

- New function: Garmin's GDPR data export can be imported.
- Data quality is now assessed per metric type individually.
- New archive info panel: day count, data quality, time range, and coverage at a glance.
- Login mechanism adapted to Garmin changes, including two-factor prompts.

## v1.2.0.x – v1.2.2.x — Encrypted Credentials

- Credentials (tokens) are now stored encrypted, which mostly eliminates repeated two-factor logins.
- Improved protection against account lockouts from too many requests.
- UI fully translated to English.

## v1.1.x — Automatic Archive Repair

- New background timer automatically repairs and completes the archive while the app is open.
- Failed days are remembered and retried before the next sync.
- Archive start date is now detected automatically.
- New "Clean Archive" button for cleaning up old data.

## v1.0 — Standalone Program

- New standalone program version (standalone EXE), runs without a separate Python installation.

## v0.x — First Version

- First working version: simple interface for setting up, syncing, and exporting Garmin data.
- Password stored securely in the Windows credential store.
- Window size and export time range configurable in the interface.
