# Garmin Local Archive — Changelog

## v1.7.9.13 — Magnitude as a second local chat backend

**What changed:**
- **Chat backend "magnitude":** next to Ollama and Cloud, with the daily summary or MCP tool-calling. The MCP server's
  backend setting offers it too.
- **Local only:** the model list holds the models installed on this computer; nothing is sent for any other model id
  (Magnitude can also serve remote endpoints, and answers an unknown id with another model).
- **Loud errors:** an answer from another model, a broken-off stream and an answer cut at the length limit are reported.
- GLA does not start, stop or configure Magnitude.
- The model list shows the names Magnitude itself uses (name and variant); the full id appears on hover.

**New files:** `clients/magnitude_client.py`, `tests/test_magnitude_client.py`
**Changed modules:** `app/panel_chat.py`, `app/panel_mcp.py`, `clients/mcp_tool_chat.py`, `clients/mcp_server_gui.py`,
`garmin/garmin_config.py` (comment), `compiler/build_manifest.py`, `run_tests.ps1`, `version.py`; tests and documentation
**Test result:** 15,173 checks in 98 suites, 0 failed (Python 3.13.9)

## v1.7.9.12 — Live data in variant B, dashboards without empty tabs

**What changed:**
- **Live data in variant B:** "Update Live" fetches last night's sleep, the heart-rate curve and HRV of the current day
  through the Personal API, also after a successful "Sync Garmin". Steps, stress and Body Battery show a day value with
  a note ("total today", "average today", "latest value") instead of a curve. After a rate limit, a rejected key or with
  no data the last live file stays as it is.
- **Dashboards without empty tabs:** a tab, sheet, column, curve or list entry appears only if the selected period holds
  at least one value (0 is a value). A line "No data in this period: …" names what is left out (in Excel on a sheet
  "No data"). HTML, mobile and Excel use one shared rule; the JSON export is unchanged.
- **Changed behaviour:** a period with fields but without any value now writes a page with that line over an older file,
  where it failed before and kept the file.

**New modules:** none
**Changed modules:** `garmin/garmin_live_fetch.py`, `maps/garmin_health_map.py`, `app/outputs/sync.py`,
`app/panel_home.py`, `app/a_only_guard.py` (description only), `dashboards/live_tracking_html_dash.py`,
`layouts/dash_layout.py`, `layouts/dash_plotter_html.py`, `layouts/dash_plotter_html_mobile.py`,
`layouts/dash_plotter_excel.py`, `layouts/render/` (`live`, `heatmap`, `sleep`, `explorer`, `recovery_context`,
`intraday_block`), `version.py`; tests and documentation
**Test result:** 15,126 checks in 97 suites, 0 failed (Python 3.13.9)

## v1.7.9.11 — MCP over stdio, Health Summary PDF

Two new features and one correction.

**What changed:**
- **`--stdio` for the MCP server:** a client such as Claude Desktop can start the server itself, without a window and
  without a port. It does not start without an existing data folder. The HTTP start is unchanged.
- **One cache update at a time:** server, data export and daily run share one query cache; a lock file
  (`sqlite/mcp_sync.lock`) lets one process update it, the others wait up to 10 minutes.
- **The daily run updates the query cache** if there is one.
- **Health Summary PDF** (Settings tab, Outputs): key figures and charts of selected values for several periods as a PDF
  to print or hand over, in English or German, with optional notes. It is not encrypted and not a medical report.
- **A damaged day file costs only its own day** instead of the whole field of the requested period.

**Removed:** the "Restart Server" button of the MCP server window. With an unchanged port it closed the window and left
no server running. Save the settings, close the window and start the server again.

**Known limits:** The app's status and Stop button do not see a server that a client started with `--stdio`.

**New files:** `dashboards/health_summary_report.py`, `layouts/report_pdf.py`, `app/popups/health_summary.py`,
`tests/test_health_summary.py`, `tests/test_mcp_stdio.py`, `tests/test_mcp_sync_lock.py`
**Changed modules:** `clients/mcp_server.py`, `clients/mcp_update.py`, `scheduler/daily_update.py`,
`exports/export_runner.py`, `maps/garmin_health_map.py`, `maps/_context_io.py`, `app/panel_outputs.py`,
`compiler/build_manifest.py`, `version.py`; tests and documentation
**Test result:** 15,050 checks in 97 suites, 0 failed (Python 3.13.9)

## v1.7.9.10 — Tests and mutation round for the v1.7.9.x modules

Tests only, no change in what the program does: no code outside `tests/` changed apart from the version number.

**What changed:**
- **Property tests** (`hypothesis`) for the Personal API modules: the adapter, the density rule, the choice of days, the log
  masking, the Personal store with the mirror import, and the closing step of a run.
- **Mutation round** (Cosmic Ray) over the modules built in v1.7.9.x, new ones completely and changed ones on their changed
  lines: 6,948 mutants, 5,756 caught by the module's own test file, 1,189 survived. Of those, other test files catch 77 and
  319 only change a type annotation; 793 were open.
- **Gap tests** for the open mutants that touch archive data, the key and access, deletion or publishing: 83 of 106 are
  caught, 23 turned out to be equivalent. The rest of the 793 stays open and is not claimed to be equivalent
  (`MAINTENANCE_MUTATION.md`, EQ-87 to EQ-96).
- One existing check of the silo repair is stricter about what it pins.

**Known limits:** `garmin_live_fetch` and the handling of a stop request were left out of the round. 23 survivors are
declared equivalent, five of them (race-prediction repair) argued from the code, not proven. The whole suite ran on Python
3.13.9 only.

**New files:** `tests/test_prop_personal_rules.py`, `tests/test_prop_personal_store.py`, `tests/test_gaps_archive.py`,
`tests/test_gaps_access.py`, `tests/test_gaps_build.py`
**Changed modules:** `tests/test_silo_repair.py`, `tests/conftest.py`, `run_tests.ps1`, `version.py`; documentation
**Test result:** 14,771 checks in 94 suites, 0 failed (Python 3.13.9)

## v1.7.9.9.1 — Newer libraries without known vulnerabilities, a release build that cannot publish by itself

A maintenance step after the security review of v1.7.9.9: libraries, checks and the release workflow. The app itself has no changed code.

**What changed:**
- **Libraries**: `cryptography` 50.x (before 46.x), `starlette` 1.3.1, `anyio` 4.14.2, `pydantic-settings` 2.14.2, `PyJWT` 2.15.1, in both requirements files and in the Docker test. `pip-audit` reports no known vulnerability for `requirements.txt` any more (before: 35 findings). Tokens, the Personal API key, mirror containers and encrypted dashboards written with the old `cryptography` stay readable, and the other way round.
- **Release workflow**: two jobs instead of one. `build` runs the tests and the build with read access only; `publish` gets the write access, installs only `requests`, checks the eight files again and publishes them. `compiler/build_all_github.py` has the two commands `build` and `publish <folder>` for it.
- **Release tag**: set on the commit that was built. Before, GitHub took the newest commit of `main` at the moment of publishing.
- **GitHub Actions**: every action in the seven workflows is pinned to a commit instead of a movable version tag.
- **CVE report** (`tests/check_cve_whitelist.py`): package names are compared without regard to case and separators, so findings for `PyJWT` are no longer listed as not relevant. New option `--strict`: a check without a result ends with an error; the CVE workflow uses it. Findings alone still block nothing, and the local build behaves as before.
- **Report workflows** (CVE, Vulture, licenses): a failed installation now fails the run instead of being ignored.

**Known limits:** the changed workflows had not run on GitHub when this was written, and no program had been built with the new libraries; the Docker test was not built. If the workflow files on `main` change while a release is being built, GitHub is expected to refuse the release (from its API description, not tried); nothing is published then. The separation protects the right to publish, not the content of the programs. The standard version uses the libraries of your own Python: update them with `pip install --upgrade cryptography`.

**Changed modules:** `compiler/build_all_github.py`, `tests/check_cve_whitelist.py`, `version.py`; `requirements.txt`, `requirements-personal.txt`, `support-tools/docker-test/requirements-mcp.txt`; all seven workflows; tests `test_static.py` (sections 7s and 7t), `test_variant.py`
**Test result:** 14,672 checks in 89 suites, 0 failed (whole suite, Python 3.13.9 with the new libraries); the whole suite also ran on Python 3.14.11 with the new libraries before the last change of a message text. Vulture 0 findings, `ruff` clean.

## v1.7.9.9 — The settings reach every run, no lost settings on saving, programs built with Python 3.14

A round of corrections around the settings, the live data and the background timer, and a newer Python for the release build. The security risk assessment of this step is an internal document.

**What changed:**
- **Settings reach the run**: the scheduled daily sync (variant A) and the standalone app loaded `garmin_config` once and kept its first values, so the first sync after a start used the defaults (90 days, pauses of 5 to 20 seconds) and the background timer of the standalone app did not get the days it had chosen. `garmin_app_controller.apply_env()` now writes the environment, reloads the configuration and puts everything back if a value cannot be used; the daily run does the same with `_reload_config()`.
- **Daily sync**: fetches the days of the settings and at least the whole gap (up to 7 days, as before). Its session logs in variant A are named `garmin_daily_*.log` and fall under the 30-file limit.
- **A setting that cannot be used** (letters in the days field, a comma in a pause) starts nothing and says so; the daily run ends with exit code 3. An empty field means the default.
- **Saving keeps all settings**: "Save Settings" and closing the app no longer reset the design, "Auto-apply updates in Daily Sync" and "Migrate data in Daily Sync"; a mirror folder chosen in the dialog of the Home tab survives the next save.
- **Live data**: no live fetch follows a sync that was stopped; a rate limit (429) ends the live fetch; when no endpoint answers, the last live data stays and the app says that it was not updated. In the standalone app a stopped sync no longer blocks the next "Update Live".
- **Background timer**: a quality log that cannot be read is reported instead of "Archive complete".
- **Python**: the release build and the GitHub workflows run on Python 3.14 (before 3.11, which silently brought an old `garminconnect` into the programs). `garminconnect` has a minimum version (0.3.23), so an installation with a Python that is too old stops instead of taking an old library.
- **Docs**: the standard version needs Python 3.12 or newer (tested with 3.13 and 3.14); the install command names all packages. The data flow diagram shows the Personal API path of variant B.

**Known limits:** checked with a real account in the standalone program of variant A only (login, two complete days, stop, live fetch, saving); not run for real: `daily_update.exe`, a background timer run, the standard version and variant B by hand, Python 3.12, and the workflows on GitHub before the first push. If a single live endpoint answers with nothing while all others fail, the last live data is still replaced. In the standard version a live fetch still follows a sync that did not start because of a wrong setting.

**Changed modules:** `scheduler/daily_update.py`, `garmin_app_standalone.py`, `garmin_app.py`, `garmin_app_base.py`, `app/garmin_app_controller.py`, `app/panel_settings.py`, `app/panel_home.py`, `app/panel_timer.py`, `app/outputs/sync.py`, `garmin/garmin_live_fetch.py`, `garmin/garmin_api.py` (install hint), `version.py`; comments only: `garmin/garmin_config.py`, `garmin/garmin_personal_entry.py`, `garmin/garmin_import.py`, `app/panel_outputs.py`, `app/archive_env.py`; `requirements.txt`, `requirements-personal.txt`, six workflows; tests `test_daily_update.py`, `test_app_logic.py`, `test_live_fetch.py`, `test_qt_app.py`, `test_static.py`, `test_variant.py`, `test_api.py`
**Test result:** 14,644 checks in 89 suites, 0 failed (Python 3.13.9); the whole suite also ran on Python 3.14.11 after the last change of behaviour. Test build of both variants on Python 3.14.11.

## v1.7.9.8 — Build B as a download: one build run makes both variants, each updates only to itself

`build_all.py` now builds variant A and variant B in one run and leaves eight release files: T2 and T3 of both variants, each ZIP with its `.sha256`. Variant B files carry `_personal_API` in the name. The GitHub release workflow publishes all eight. Variant A is unchanged in names and content.

**What changed:**
- **Names and updates** (P7.1): `build_variant.asset_suffix()` and `updater.release_names(suffix)` are the one source of the release file names; `frozen_paths.is_t2_standard()` takes the EXE name. The app and the daily run take only the files of their own variant, an unknown variant never takes those of A. The daily run of variant B now checks for a new version.
- **Build profile** (P7.2): `build_manifest.hidden_imports(variant, target)` leaves `garminconnect` and its helpers out of B and adds `requests`; B has its own build venv from `requirements-personal.txt` and aborts if `garminconnect` is installed in it.
- **One run for both** (P7.3; `compiler/build_b.py` and `compiler/exe_modules.py`, new): A is built in the working folder, B from a copy in `%TEMP%`; the working folder stays on A. Every built EXE is opened and checked for the presence (A) or absence (B) of `garminconnect`; all eight files are checked at the end. `run_tests.ps1 -Variant B` runs the B suites with the B venv.
- **Release** (P7.4; `compiler/build_all_github.py`): eight files are uploaded; the release is created as a draft and published only after the last upload. A failed upload deletes the draft and fails the run; a published release is never deleted.
- **Key page link** (variant B): below the key field a link opens the page at Garmin Connect where the key is created.
- **Docs**: the T2 instructions name the packages of variant B; README, SECURITY, user and maintainer documents say that B is a download and that one computer account should run one variant only.

**Known limits:** nothing is published yet and the release workflow has not run on GitHub (variant B never under Python 3.11 or on a runner); a real self-update of a B program can be shown only with the release after the first B release; A and B installed side by side share settings, Credential Manager and lock files (from the code: the auto-update of one can close the other); the T2 program of variant B and its `daily_update.exe` and `mcp_server.exe` were not started.

**New modules:** `compiler/build_b.py`, `compiler/exe_modules.py`
**Changed modules:** `garmin/build_variant.py`, `updater.py`, `frozen_paths.py`, `garmin_app_base.py`, `scheduler/daily_update.py`, `compiler/build_manifest.py`, `compiler/build_venv.py`, `compiler/build.py`, `compiler/build_standalone.py`, `compiler/build_all.py`, `compiler/build_all_github.py`, `app/key_mask.py`, `run_tests.ps1`, `version.py`; tests `test_variant.py`, `test_updater.py`, `test_daily_update.py`, `test_qt_app.py`, `test_static.py`, `test_build_output.py`
**Test result:** 14577 checks in 89 suites, 0 failed (whole suite via `generate_metrics`, isolated, 2026-12-27, Python 3.13.9), 221 modules in `SHARED_SCRIPTS`; `ruff` clean, Python 3.11 syntax check passes; Vulture 0 findings; `build_dep_map` 28 new (every new handler looked at), 1 gone, 0 regressions; `doc_guard` A 448/448 signatures, B 206/207 modules (the easter egg only)

## v1.7.9.7 — Build B, source only: the program runs on the official Personal API with your own key (switch, key input, sync, daily run, Force-Refetch)

The second access path of this line can now be used. A build is either variant A (the `garminconnect` library, as before) or variant B (the official Garmin Connect Personal API with your own key). The variant is a constant that a selection script writes, and a second requirements profile leaves `garminconnect` out. In variant B the key is entered in the settings, the sync button and the daily run start the Personal run, and the Force-Refetch fetches days again into the Personal store, shows what would change and writes only what you confirm. What only variant A can do reports one fixed sentence instead of starting. Build B is source code only: no download asset, no updater and no executable yet (block v1.7.9.8). Variant A is unchanged, and the default stays "A".

**What changed:**
- **The switch** (P6a, P6b-1; `garmin/build_variant.py`, `compiler/select_variant.py` and `requirements-personal.txt`, new): `BUILD_VARIANT` ("A" or "B"), `is_personal_variant()`, the one notice `a_only_notice()` and `REQUIREMENTS_BY_VARIANT`. `python compiler/select_variant.py A|B|--check` writes the constant (the file is replaced as a whole, a failed write leaves the old one); an unknown value is an error everywhere and never read as "A". `garmin_api.login()` and the `garminconnect` sync of the daily run stop in variant B before anything is imported, read or written.
- **What is off in variant B** (P6b-2; `app/a_only_guard.py`, new): `blocked()` and `route()`. Six entry points (Sync Garmin, Update Live, the connection test, the start of the background timer, the capability scan, Force-Refetch) log a fixed sentence in variant B instead of starting. Sync Garmin and Force-Refetch have a Personal path and use `route()`; the others use `blocked()`.
- **One run at a time** (P6c; `garmin/garmin_personal_lock.py`, new): `try_lock()` takes a byte lock on `personal/personal_run.lock` (`garmin_personal_writer.lock_path()`, `garmin_config.PERSONAL_LOCK_FILE_NAME`); the system frees it when the process ends, so there is no stale lock. `run_personal()` and the commit of the Force-Refetch take it and end with the stop reasons `locked` or `lock_unavailable` instead of waiting. A path with an embedded NUL character counts as `unavailable` (audit correction K1).
- **Key input** (P6d; `garmin/garmin_personal_key.py`, `app/key_status.py`, `app/key_mask.py`, `app/key_mask_wiring.py`, `app/archive_env.py`, `app/panel_settings.py`): `key_info()` reads only the expiry date; the status model (`describe()`, `expiry_from_choice()`) knows the states no key, stored, expiring, expired and unreadable; the mask in the settings (variant B only; the e-mail and password fields are hidden there) stores, removes and tests the key and never shows it (the field is emptied at once, an error shows only its type). `archive_env.apply_base_dir()` applies the saved data folder before each action. While a sync or the context sync runs, saving, removing and testing do nothing and say so (K5). `clear_key()` reads the AES secret first and removes nothing when it cannot (K3).
- **The Personal run from the app and the daily run** (P6e; `garmin/garmin_personal_entry.py` and `garmin/garmin_session_log.py`, new; `app/outputs/sync.py`, `scheduler/daily_update.py`): the entry point does the console log, the session log (`log/recent/`, a copy in `log/fail/` after a failed or incomplete run, old files removed), the masking of secrets, the exit code and the two flags `had_errors` and `had_incomplete`. Sync Garmin and the daily sync chain start it in variant B. `daily_update` in variant B has no e-mail or password, no gap detection and no hard stop, no schema migration, no version check and no auto-update; step 8 reloads `garmin_config` and calls the entry in this process: a failed step is exit code 3, incomplete days one warning line, and a `build_variant.py` that cannot be read ends the run with exit code 3. The sync button of the app also refuses to start while the context sync runs (K4).
- **Force-Refetch in variant B** (P6f; `garmin/garmin_personal_force_run.py` and `app/outputs/force_refetch_personal.py`, new; `app/outputs/force_refetch.py`, `app/dialog_force_refetch.py`): the preview runs in a thread with its own session log, the review dialog lists each day, and the commit (through `garmin_personal_force`, with safety copies) runs under the lock and writes only the days you confirmed and that can be written. A stop by the key, Garmin or the budget keeps the days fetched so far for the review. The text of the dialog ("Unchecked days keep their previous state") holds for both variants.
- **What variant B does not deliver** (P6g; `README.md`, `README_APP.md`, `USER_GUIDE.txt`, `REFERENCE_DASHBOARD.md`, `REFERENCE_MCP.md`; one sentence in the settings section "Personal API key"): one table in the README names the metrics that stay empty in variant B (training status and readiness, endurance and hill score, race predictions, the stress, breathing and 15-minute step curves, sleep movement, curves older than 123 days, floors and distance) with its origin (one account, 19 days, 2026-12-04); the other documents point to it.
- **Test environment and tools** (`tests/conftest.py`, `tests/test_home_isolated.py`, `src/bat/run_T1_B.bat`): pytest runs get a temporary home (`USERPROFILE`, `HOME`), so no test reads or writes the real settings; `run_T1_B.bat` starts a copy of the program in variant B for a test. The static guards 7g to 7r in `tests/test_static.py` hold the new rules (the lock, the key status, the mask and its wiring, the environment helper, the entry point, the session log, the force flow, the places that write `GARMIN_OUTPUT_DIR`).
- **Audit of block P6** (four units): 🟢 28 of 28, 🟡 16 of 18, 🟡 21 of 22, 🟡 21 of 22, 0 failed; the four open points (real window and real key store, a run of `run_T1_B.bat` to the end, closing the program in the middle of a preview) need a run on a copy with a real key. Its findings are fixed as K1 to K5 (the lock path, a test for the thread of the mask, the order in `clear_key()`, the context-sync check of Sync Garmin, the mask while a run is busy) and V1 to V3 (the dialog text, the comments of the whitelist, the sentence in the settings).
- **Body Battery day values and texts** (P6.10b, B1 and B2; `garmin/garmin_personal_adapter.py`, `garmin/garmin_normalizer.py`): the adapter takes over the two Body Battery levels and the stress rating as text (`TEXT_MAPPING`) and the highest, lowest and latest Body Battery value as numbers (three more rows of `MAPPING`); texts and these numbers count only next to another number of the day entry (`_FOLLOWERS`), so a day that holds nothing else does not become a day with data. `summarize()` takes `body_battery_max`, `body_battery_min` and `body_battery_end` from these numbers when the day has no usable 3-minute series (`_first_number`); a day with a series is not changed and `CURRENT_SCHEMA_VERSION` stays 5. Measured on 28 days of one account: highest and lowest equal to variant A on 28, latest on 27 (within 1 on 28); no summary of the 90 days of a test archive changed.
- **Body Battery repair** (P6.10l; `garmin/garmin_repair_body_battery.py`, new; wired in `garmin/garmin_collector.py`, `app/panel_archive.py`, `app/outputs/sync.py`, `app/garmin_app_controller.py`, `scheduler/daily_update.py`): for some months the API sends no Body Battery series, and the summaries of these days lack the highest, lowest and latest value although the raw day holds them. Sync Garmin finds them by content and asks first; after a Yes a safety copy of `summary/` and the quality log is made, only the three fields are written and each day is marked in the quality log before it is written. A day on which another field would change too is reported and left. The daily run only warns (variant A). On the measured account: 245 days, all filled, no other field changed, no file in `raw/` written. The implementation audit (two runs) found that a stop could leave a written day unmarked; fixed and tried with 20 hard stops on test data.
- **Run settings of the standalone app** (`garmin_app_standalone.py`): a variable set for one run (a Yes to a one-time question, a capability scan, a timer switch) stayed set for the following runs of the same session; it is now put back after every run.

**Known limits:** source code only (no download asset, no updater, no executable; block v1.7.9.8); the real Personal API has been run with a real key only on a test copy of one account, and the table of missing metrics rests on one account and 19 days; the steps backfill, the race-prediction catch-up, the capability scan, the live fetch and the connection test are off in variant B; with a key store that cannot be read, the key can be neither removed nor replaced in the mask; closing the program while the Force-Refetch progress dialog was open ended cleanly in one observation, closing during the writing step is not measured; the display of the source that wins a day (`day_winners()`) has no caller yet; Personal days stored before the Body Battery change get its values only after a Force-Refetch; API days without a series that were summarised earlier are filled by the Body Battery repair (the schema number stays 5); the Body Battery curve of such days stays empty, and the way back of the repair is the support tool `restore_migration_snapshot.py`, not a button; the mutation run of the whole line (Cosmic Ray) is not done.

**New modules:** `garmin/build_variant.py`, `compiler/select_variant.py`, `garmin/garmin_personal_lock.py`, `garmin/garmin_personal_entry.py`, `garmin/garmin_session_log.py`, `garmin/garmin_personal_force_run.py`, `app/a_only_guard.py`, `app/archive_env.py`, `app/key_status.py`, `app/key_mask.py`, `app/key_mask_wiring.py`, `app/outputs/force_refetch_personal.py`, `requirements-personal.txt`, `bat/run_T1_B.bat`, `garmin/garmin_repair_body_battery.py`; tests `tests/test_repair_body_battery.py`, `tests/test_variant.py`, `tests/test_personal_lock.py`, `tests/test_personal_entry.py`, `tests/test_session_log.py`, `tests/test_personal_force_run.py`, `tests/test_personal_sync.py`, `tests/test_archive_env.py`, `tests/test_key_status.py`, `tests/test_key_mask.py`, `tests/test_key_mask_wiring.py`, `tests/test_force_refetch_personal.py`, `tests/test_home_isolated.py`
**Changed modules:** `garmin/garmin_api.py`, `garmin/garmin_config.py`, `garmin/garmin_personal_key.py`, `garmin/garmin_personal_orchestrator.py`, `garmin/garmin_personal_writer.py`, `garmin/garmin_personal_force.py`, `scheduler/daily_update.py`, `app/outputs/sync.py`, `app/outputs/force_refetch.py`, `app/dialog_force_refetch.py`, `app/panel_settings.py`, `app/panel_connection.py`, `app/panel_home.py`, `app/panel_timer.py`, `app/popups/capability_scan.py`, `compiler/build_manifest.py`, `run_tests.ps1`, `version.py`, `garmin/garmin_collector.py`, `garmin/garmin_normalizer.py`, `garmin/garmin_personal_adapter.py`, `app/panel_archive.py`, `app/garmin_app_controller.py`, `garmin_app_standalone.py`; tests `tests/test_collector.py`, `tests/test_app_logic.py`, `tests/test_normalizer.py`, `tests/test_personal_adapter.py`, `tests/conftest.py`, `tests/test_static.py`, `tests/test_qt_app.py`, `tests/test_api.py`, `tests/test_daily_update.py`, `tests/test_personal_key.py`, `tests/test_personal_orchestrator.py`, `tests/test_personal_writer.py`, `tests/test_personal_force.py`, `tests/vulture_whitelist.py`
**Test result:** 14470 checks in 89 suites, 0 failed (whole suite after the Body Battery repair, 2026-12-22, Python 3.13.9); release round of 2026-12-20: 14214 checks in 88 suites (via `generate_metrics`, isolated from the real archive and the real user settings; before 13005 in 76 at v1.7.9.6), 220 modules in `SHARED_SCRIPTS`; `ruff` clean and the Python 3.11 syntax check passes; Vulture 0 findings (94 through the whitelist); `build_dep_map` 61 new (46 exception handlers, 15 file operations; every new handler read one by one: each writes a log line or reports a visible state), 2 gone (moved into `_run_locked`), 0 regressions; `doc_guard` A 444/444 signatures, B 205/206 modules (the easter egg only), C no count claimed in `MAINTENANCE_*`; the mutation run of the whole line (Cosmic Ray) is not done; the real Personal API, a real key, the real window and the built programs were not run

## v1.7.9.6 — Personal Force-Refetch: fetch days of the Personal store again, compare them, and write only what you confirm (not wired yet)

A forced new fetch for the Personal store, as a library: it fetches chosen days again into memory, shows what would change, and writes only the days the caller confirms. Every file is written through its owner, a safety copy is made first, and a step that fails is rolled back where a copy exists. A read-only answer to "which source does each value of a day come from?" is added as well. Nothing calls it yet: the dialog and the entry point come with block P6.

**What changed:**
- **Forced write and restore in the store** (`garmin/garmin_personal_writer.py`, P5a): `write_day()` and `import_day_file()` take `force` (a real bool only); `force_write_day()` and `restore_personal_day_file()` use it. Forcing lifts exactly two rules (a day with fewer values than the stored one, and, for a copy, an older `fetched_at`); a newer schema, a file that cannot be read and a day without a value still stop it. A static guard lets only the Personal Force-Refetch modules name the two functions (`tests/test_static.py` 7d). `day_file_path()` gives the path of a day file for the snapshot.
- **Safety copies** (`garmin/garmin_force_refetch.py`, P5b and P5c-2a): `snapshot_personal()` and `restore_personal()` copy the two day files of a day byte for byte into `backup/force_refetch/personal/` and put them back (source first, then raw; a restore of a smaller or older stand is the purpose); `snapshot_summary()` and `restore_summary()` do the same for `summary/` into `backup/force_refetch/personal/summary/`. A copy is read back; an older copy of the day is removed when it would mix two points in time.
- **The module** (`garmin/garmin_personal_force.py`, new, P5c-1, P5c-2b and P5e): `preview(api, days, ...)` fetches the days into memory, judges them like the Personal run, compares them with the stored raw day and returns one entry per day; it reads and writes nothing (no silo file, counter, summary, quality log or backup). `commit(results, confirmed)` makes no API call: per confirmed day it makes the copies, writes the day through `force_write_day()`, builds the summary again, resets the counter, and puts the secured state back if a step before the end of the summary step fails. Then `finish_days()` gives the entry and the mark in the quality log, under `QUALITY_LOCK`, saved once (`incomplete` says that a day got no mark). A quality log that may not be extended stops every write. Its imports are pinned by a static guard (7f).
- **Which source wins** (`garmin/garmin_writer.py`, P5d): `day_winners(date_str)` tells, per key of the resolved day, whether the value comes from `raw`, `personal` or `export` (`mixed` for a section filled from two sides); it only reads.
- **Audit of block P5** (run 1): 🟢, 29 of 29 checkpoints; its three small findings (a missing test, the reason `incomplete` of `finish_days`, comments) are fixed in P5e.

**Known limits:** not wired (no button, dialog or entry point; block P6); no lock against a Personal run or another preview at the same time (block P6.5); a second commit of the same day overwrites the safety copies of the first, also when it is refused with `no_snapshot`; a day without an earlier file has no way back and a half-written day can stay if a write breaks; an existing quality-log entry is never relabelled; the log line "check the day by hand" of the way back also stands when nothing was written.

**New modules:** `garmin/garmin_personal_force.py`; test `tests/test_personal_force.py`
**Changed modules:** `garmin/garmin_personal_writer.py`, `garmin/garmin_force_refetch.py`, `garmin/garmin_writer.py`, `compiler/build_manifest.py`, `run_tests.ps1`; tests `tests/test_personal_writer.py`, `tests/test_force_refetch.py`, `tests/test_writer.py`, `tests/test_static.py`, `tests/conftest.py`
**Test result:** 13005 checks in 76 suites, 0 failed (whole suite of the release round after the merge of v1.7.8.5, 2026-12-15, Python 3.13; 13001 after block P5e; before 12455 in 75 at the audit of block P4); `ruff` clean (`test_static`) and the Python 3.11 syntax check passes; `build_dep_map` (0 regressions) and Vulture (0 findings) ran in the release round; the mutation run of the whole line (Cosmic Ray) is not done

## v1.7.9.5 — The Personal API store is backed up, carried by the mirror and restored by the mirror import

The answers of the official Garmin Connect Personal API, kept since v1.7.9.3 in a store of their own (`garmin_data/personal/`), now have the same protection as the bulk store: a backup, two sections of the mirror container, and a restore through the mirror import, which the Archive tab names in its preview and result line. The Personal run is still not wired to the app (no button, no timer, no key input yet); this version only protects what the run writes.

**What changed:**
- **Backup** (`garmin/garmin_backup_personal.py`, new): sole owner of `garmin_data/backup/personal/`; backs up the day files, the source files and the counter file of the store. It looks first and works only when something is missing or has changed, only reads the store and is non-fatal (a result and a log line). `garmin_collector.py` calls it at the sync start (step 3g-2, `_run_personal_backup`, before the login, no API call; not after a bulk import) and `run_personal()` calls it at the end of every run except after a start error (step 9, result key `backup`).
- **Restore API of the store** (`garmin/garmin_personal_writer.py`): `import_day_file()`, `import_empty_answers()` and `describe_container_path()`. Files come back only through the writer, which keeps its rules (a fuller stored day is kept, a file that fails the check is refused).
- **Mirror container** (`garmin/garmin_container.py`): two new sections, `personal` (the day files and the counter file) and `personal_source` (the source files), after `diary`; ten sections in all. The key file `personal_key.enc` and `backup/personal/` are never packed. The format version is unchanged; a container made before has neither section.
- **Mirror import** (`garmin/garmin_import_mirror.py`): step 4c takes over the Personal files before `raw/`; step 5c finishes the days of the store (`summary/`, quality-log entry and mark through `garmin_personal_finish`, on the one loaded log); a day whose API raw import failed in the same run gets no entry and no mark. The dry run counts `personal_to_copy`; the result carries `personal_copied` and `personal_skipped`, both only when the container has a Personal section.
- **Names of two older sections are checked** (P4c-2b): every name of the section `context` must lie under `context_data/` (one name outside it aborts the whole import before anything is written, also with `dry_run`); a name of the section `source` must be exactly `garmin_source_YYYY-MM-DD.json` with a real date, any other is skipped with a warning. Found in the analysis of P4c-2: the section `context` could write into any path under the archive, which includes the Personal store.
- **Archive tab** (`app/panel_archive.py`): the import preview adds a sentence when Personal day files would be copied, and the result line names how many were restored and how many were left as they are.
- **Tests only** (P4e): the schema constants of the Personal store are held by one owner and one checked copy (`tests/test_static.py` section 7c), the key and the key file are in no backup kind, mirror result or log (`tests/test_personal_key.py` sections 10 and 11, with a real Personal backup and a real mirror run), and the importer refuses a container entry called `personal_key.enc`.
- **Audit of block P4** (run 1): 🟢, 25 of 25 checkpoints, no blocking finding; Netz 2 (`v1795_01`) reports only `garmin_import_mirror.py` as changed, as intended.
- **Marks made good** (P4d-1; `garmin/garmin_quality.py`, `garmin/quality/_maint.py`, `garmin/garmin_personal_finish.py`): `unmarked_personal_days()` and `catch_up_personal_days()` mark the days of the store that have an entry but no mark (a crash before the log was saved); `apply_personal()` counts them as `caught_up`, and the log line of the mirror import reads "N marks, M made good".
- **Check of the store** (P4d-2 and P4g; `garmin/garmin_personal_writer.py`, `app/panel_archive.py`): `check_store()` reads every day file and the counter file and reports damaged, unreadable, newer-schema and wrong-head files and the state of the counter as the lines #10 to #12 of the Archive tab. It only reports (decided in P4d-3: no repair is built). A folder that cannot be listed is a failed check, never an empty store.
- **Paths and names of the mirror import** (P4f; `garmin/garmin_import_mirror.py`): a container path with a colon (a drive, or an alternate data stream such as `nul:x.json`) aborts the whole import before anything is written; texts of a container in a log line go through `_log_name()` (ASCII form, cut to 100 characters).
- **Packer rule** (P4h; `garmin/garmin_container.py`): in the two Personal folders only `garmin_personal_<date>.json` and `garmin_personal_source_<date>.json` with a real calendar day are packed, and at the root of `personal/` only the counter file; `personal_key.enc` is never packed.
- **Audit of block P4** (run 2): 🔴 with one blocking finding (the check read a folder that cannot be listed as clean), fixed in P4g and verified; the second finding (a wrong remedy in the notes) is corrected in `MAINTENANCE_GARMIN.md`.

**Known limits:** the check of the Personal store only reports and no repair is built (block P4d-3, option C: delete a damaged raw file so that the next run fetches the day again, or import a mirror container); the guard for container names in log lines is a partial net (`_log_name` is the rule); no lock against two Personal runs at the same time (block P6.5); the Archive tab does not tell "already here", "fuller here" and "newer schema" apart.

**New modules:** `garmin/garmin_backup_personal.py`; test `tests/test_backup_personal.py`
**Changed modules:** `garmin/garmin_personal_writer.py`, `garmin/garmin_personal_finish.py`, `garmin/garmin_quality.py`, `garmin/quality/_maint.py`, `garmin/garmin_personal_orchestrator.py`, `garmin/garmin_collector.py`, `garmin/garmin_container.py`, `garmin/garmin_import_mirror.py`, `garmin/garmin_config.py`, `app/panel_archive.py`, `compiler/build_manifest.py`, `run_tests.ps1`, `version.py`; tests `tests/test_personal_writer.py`, `tests/test_personal_orchestrator.py`, `tests/test_collector.py`, `tests/test_container_mirror.py`, `tests/test_import_mirror.py`, `tests/test_prop_rules.py`, `tests/test_personal_key.py`, `tests/test_static.py`, `tests/test_qt_app.py`, `tests/test_build_output.py`, `tests/conftest.py`
**Test result:** 12455 checks in 75 suites, 0 failed (whole suite reported at the audit of block P4, run 2, 2026-12-12, Python 3.13; before 11657 in 74 at the end of block P3c-2c); after P4g and P4h the affected test files ran; `ruff` clean (`test_static`) and the Python 3.11 syntax check passes; the mutation run of the whole line (Cosmic Ray) is not done

## v1.7.9.4 — The Personal API day joins the other sources: one rule for "more content wins", summary and entry for Personal-only days, the Personal track in the series

When a day exists in the Personal store and in `raw/`, the readers now join the two per key by one rule (the side with more content wins, a tie goes to `raw/`); a day that only the Personal store holds gets its `summary/` file and a quality-log entry after each Personal run; the silo check no longer treats such a summary as an orphan; and the broker reads the Personal store as a second track for the heart-rate series, the SpO2 series and the sleep percentages. A day with no Personal day comes out byte for byte as before.

**What changed:**
- **One rule** (`garmin/garmin_density.py`, new leaf node: standard library only): the measure of content (`value_count`, `real_value_count`: only measured values count) and the rule `richer()` / `merge_sides()`. The Personal writer now uses the one count instead of its own.
- **Resolver** (`garmin/garmin_writer.py`, P3b): a Personal day is joined with the API data of `raw/` per top-level key (higher stage first, then more real values, a tie to `raw/`), then the export fills as before. `body_battery` and `activities` are not compared: `raw/` wins and the Personal day only fills a gap. `raw/` keeps only what was passed in; the Personal day never reaches `raw/`. Pinned by golden-byte tests for a day without a Personal day (the bytes of all four ways are the state before), by a mutation round of the resolver and by a Netz-2 comparison before and after (0 differences).
- **Silo check** (`garmin/garmin_silo_check.py`, P3c-1): check #5 counts a day with a file in `personal/raw` as no orphan summary (file names only, collected inline); without it the silo repair would have removed the summary of a Personal-only day.
- **Entries** (`garmin/garmin_quality.py`, `garmin/quality/_maint.py`, P3c-2a): `record_personal_entries()` creates the entry of a day that has none (source `personal`, `write` false, `recheck` false) and never changes an existing one.
- **Finish step** (`garmin/garmin_personal_finish.py`, new, and `garmin_personal_orchestrator.py`, P3c-2b and P3c-2c): `day_files()`, `log_is_usable()`, `apply_personal()` make the `summary/` file (through `garmin_writer.rebuild_summary`), the entry and the mark of the days of the store, on a log the caller holds. `run_personal()` runs it at the end of every run except after a start error; a log that is not usable is never extended and saved. First day in mode `auto`: entries of source `personal` are left out of the calculation (decision E10).
- **A folder that cannot be listed** (audit P3c, finding F1; P3c-4): a `personal/raw` or `raw/` that cannot be listed is a start error (exit 1) and never read as "no day".
- **Ist-Stand tests** (P3c-3 and P3.6): the collector is not changed for Personal days (decision D5, pinned by tests in `test_collector.py`, `test_quality.py`: downgrade branch, no upgrade like a bulk day, `get_archive_stats`), and the label skeleton of an entry is held by a test.
- **Broker** (`maps/garmin_health_map.py`, P3d): the Personal store is a track of `heart_rate_series` (order API, Personal, export; the first non-empty series as a whole, `series_source` `"personal"`, an offset is never guessed), of `spo2_series` and of the sleep percentages (`sleep_*_pct`: `raw/`, Personal store, export). `body_battery_series` has no Personal track (the form is not proven equal; held by a test). The audit of P3d (yellow) found three small points, fixed in P3d-4.
- **Audits:** block P3c run 1 🔴 (finding F1, the listing error above, fixed), run 2 🟡 without a finding; block P3d run 1 🟡, F1 to F3 fixed.

**Known limits:** the label of a pure Personal day comes from the Personal day alone, not from the resolved content (decision D4); the finish step makes a `summary/` file only for a day that has none (a day whose summary came from bulk aggregates gets the Personal values with the upgrade of Personal days, block P6, or with `regenerate_summaries`); a mark that an earlier run did not set is made good since v1.7.9.5 (block P4d-1); the marks (`entry["personal"]`) and the entries of source `personal` stay in the one `quality_log.json` (decided 2026-12-11, O12: one log).

**New modules:** `garmin/garmin_density.py`, `garmin/garmin_personal_finish.py`; tests `tests/test_density.py`, `tests/test_personal_finish.py`
**Changed modules:** `garmin/garmin_writer.py`, `garmin/garmin_personal_writer.py`, `garmin/garmin_personal_orchestrator.py`, `garmin/garmin_quality.py`, `garmin/quality/_maint.py`, `garmin/garmin_silo_check.py`, `maps/garmin_health_map.py`, `compiler/build_manifest.py`, `run_tests.ps1`; tests `tests/test_writer.py`, `tests/test_silo_check.py`, `tests/test_silo_repair.py`, `tests/test_quality.py`, `tests/test_broker.py`, `tests/test_collector.py`, `tests/test_basics.py`, `tests/test_app_logic.py`, `tests/test_personal_writer.py`, `tests/test_personal_orchestrator.py`, `tests/test_static.py`, `tests/conftest.py`
**Test result:** 11657 checks in 74 suites, 0 failed (whole suite at the end of block P3c-2c, Python 3.13; before 11364 in 72 at the end of block P2); the later steps of the block (P3d, P3.6) ran the affected test files only (`test_broker` 342 at the end); `ruff` clean (`test_static`) and the Python 3.11 syntax check passes

## v1.7.9.3 — The Personal API store and the run: one writer, which days to fetch, one day, the whole run

The answers of the official Garmin Connect Personal API get a store of their own, `garmin_data/personal/`, and a run that fills it: it chooses the days, connects, fetches each day, judges it, stores it and counts a day Garmin keeps answering with "nothing". The run is a library function (`run_personal()`), not wired to the app yet, and it never touches `raw/`, `source/` or `summary/` (that comes in v1.7.9.4).

**What changed:**
- **The store** (`garmin/garmin_personal_writer.py`, new, P2a): sole owner of `garmin_data/personal/raw/` and `personal/source/`; one day file with a header (`date`, `schema_version` 1, `generated_by`, `origin`, `fetched_at`) per local day and one source file with the answers as they came. A day is replaced only by one with not fewer values; a file of a newer schema is kept; a refused day writes nothing; the writer never raises. A stored `schema_version` that is no whole number is replaced, as in the bulk writer (decision A, noted in `MAINTENANCE_GARMIN.md`).
- **The mark** (`garmin/garmin_quality.py`, `garmin/quality/_maint.py`, P2b): `record_personal_days()` sets `entry["personal"]` on days that already have an entry and creates none (variant 1, decided 2026-12-04).
- **Which days** (`garmin/garmin_personal_run.py`, new, P2c-1 and P2c-2b-1): `select_days()` chooses the days to fetch, newest first: the days of the own store, the days other sources hold (the window of 130 days counts only for those), the give-up filter and the call budget; `end` limits the range. The counter of empty answers is a file of its own in the root of the store (`personal_empty_answers.json`), because a day only the Personal store holds has no quality-log entry; a counter file of an unknown schema is never written.
- **One day** (`garmin/garmin_personal_day.py`, new, P2c-2a): `fetch_answers()` asks the eight day endpoints, `process_day()` builds the raw day with the adapter, normalises it, judges it with `assess_quality`, and stores it or counts a clear empty answer (given up at the limit of 2). A stop error leaves nothing written and nothing counted; a failed endpoint is no empty answer.
- **The run** (`garmin/garmin_personal_orchestrator.py`, new, P2c-2b-2): `run_personal()` checks the configuration (exit 1), works out the range, chooses the days, connects, loops over the days, and returns a result with `exit_code` (0 ok, 1 start error, 2 stop: key, rate limit, authentication or budget, 3 abort: connect failure or three days in a row without a usable answer) and a fixed message. It never raises. The first day is worked out in memory only. At the end the days stored in this run get the mark `entry["personal"]` (`record_personal_days`), with one load and one save of the quality log under `QUALITY_LOCK`, never over a damaged or empty log.
- **Constants** (`garmin/garmin_config.py`): the paths and file names of the store (`PERSONAL_DIR`, `PERSONAL_RAW_DIR`, `PERSONAL_SOURCE_DIR`, `PERSONAL_EMPTY_FILE_NAME` and the prefixes), and `PERSONAL_WINDOW_DAYS` (130).
- **Audit of block P2** (run 1 🔴, run 2 🔴 without a blocking finding): F1 fixed (`elsewhere` counts only days with a file in `raw/`, `summary/` and the legacy folder do not count), F4 and F5 (docstrings and comments) fixed; F2, F3 and C19 decided (known limits, doc round, mutation run at the end of the line).

**Known limits:** no guard against two runs at the same time (block P6.5); a day that comes back in every run without being stored or counted (`write_failed`, `endpoint_failed`) takes one place of the day budget each time; a stop in the middle of a day throws away the answers fetched so far; the label of a Personal day comes from `assess_quality` alone (no validator, so no cap for more than three `out_of_range` warnings); a day whose answers hold values only outside the daily summary and the intraday heart rate counts as empty and is not stored.

**New modules:** `garmin/garmin_personal_writer.py`, `garmin/garmin_personal_run.py`, `garmin/garmin_personal_day.py`, `garmin/garmin_personal_orchestrator.py`; tests `tests/test_personal_writer.py`, `tests/test_personal_run.py`, `tests/test_personal_day.py`, `tests/test_personal_orchestrator.py`
**Changed modules:** `garmin/garmin_config.py`, `garmin/garmin_quality.py`, `garmin/quality/_maint.py`, `compiler/build_manifest.py`, `run_tests.ps1`; tests `tests/test_basics.py`, `tests/test_quality.py`, `tests/test_app_logic.py`, `tests/test_static.py`, `tests/conftest.py`
**Test result:** 11364 checks in 72 suites, 0 failed (whole suite at the end of block P2c-2b-2, Python 3.13; before 10821 in 68 at the end of block P1); the audit corrections that followed ran the affected test files only; `ruff` clean (`test_static`) and the Python 3.11 syntax check passes

## v1.7.9.2 — Personal API: the key, the access and the adapter; secrets are masked in every log

The first building blocks of the official Garmin Connect Personal API (a second access next to `garminconnect`, with a key the user creates at Garmin): the encrypted key store, the access module with its error handling, and the adapter that turns the answers of one day into the raw day format. None of it is called by the app yet; `garmin_api.py`, the collector and the archive are unchanged.

**What changed:**
- **Key store** (`garmin/garmin_personal_key.py`, new, P1a): `store_key()`, `load_key()`, `get_key_status()`, `has_key()`, `clear_key()` and the expiry date (`get_expiry()`, `days_until_expiry()`, `expiry_warning()`). The key and its expiry date lie in `garmin_data/log/personal_key.enc` (salt, nonce and AES-256-GCM, the key derived like the token key); the AES secret is its own Credential Manager entry (`personal_api_enc_key`). Every failure is `(None, fixed text)`; no text holds the key, and `store_key()` refuses when the Credential Manager cannot be read so that an existing secret is never replaced.
- **Masking** (`garmin/garmin_redact.py`): `register_secret()` and `clear_secrets()` mask a key or a token (minimum length 8, longest value first); the filter now also masks `exc_text` and the text of `exc_info`, and (P1b) is put on every handler of the root logger, so that the console handlers of the collector are covered too. A handler added after the registration is not covered (documented).
- **Environment snapshot** (`garmin_app.py`, `app/garmin_app_controller.py`): the snapshot of the environment in the log is now a positive list (`ENV_SNAPSHOT_SHOW`, `ENV_SNAPSHOT_HIDDEN`, `snapshot_env()`) instead of a negative filter; `GARMIN_CONTEXT_LAT` and `GARMIN_CONTEXT_LON` (the home coordinates) are hidden (P1b).
- **Access** (`garmin/garmin_personal_api.py`, new, P1b): `PersonalApi` with `connect()` (token exchange), `fetch_day()`, `fetch_range()` and `close()`; the table `ENDPOINTS`; at least 1 s between two requests; a call budget; HTTP 429, 401 and 404 at the token exchange are stop errors that latch (`PersonalKeyError`, `PersonalRateLimited`, `PersonalAuthError`, `PersonalBudgetExhausted`); a request or a truncated answer ends only that call. Fixed error texts without key, token, URL or response body. P1c added checks for whitespace inside the key and the token, a status of the wrong type, a body of the wrong type and a `RecursionError` while parsing, and `test_connection()`, which always closes the session it was given (audit finding F1, fixed in P1e).
- **Adapter** (`garmin/garmin_personal_adapter.py`, new, P1c and P1d): pure (standard library only, no file, no network): `build_raw(day, responses)` makes the raw day from the answers of the eight day endpoints through the table `MAPPING`, `device_ids(responses)` lists the device ids; NaN and infinity are refused (P1d). Measured before the build against 19 days of the real archive (read only, counts only): the mapped values came out the same on all of them; floors, distance and the minimum and maximum heart rate differ and are not mapped.
- **Audit of block P1:** one finding (F1, the session of `test_connection`), fixed in P1e.

**Known limits:** the key, the access and the adapter have no caller yet (wiring to the app comes with block P6; the run in v1.7.9.3); the real API, the real Credential Manager and an expired key were not tried (only a fake session and an in-memory `keyring`); body battery pairs do not reach the summary through the adapter, and the resting heart rate of the summary under `source="api"` is taken only from `heart_rates` (both left for blocks P2 and P3); there are no device names (`device_ids` is a partial source).

**New modules:** `garmin/garmin_personal_key.py`, `garmin/garmin_personal_api.py`, `garmin/garmin_personal_adapter.py`; tests `tests/test_personal_key.py`, `tests/test_personal_api.py`, `tests/test_personal_adapter.py`
**Changed modules:** `garmin/garmin_redact.py`, `garmin_app.py`, `app/garmin_app_controller.py`, `compiler/build_manifest.py`, `run_tests.ps1`; tests `tests/test_redact.py`, `tests/test_app_logic.py`, `tests/test_static.py`, `tests/conftest.py`
**Test result:** 10821 checks in 68 suites, 0 failed (whole suite at the end of block P1c, Python 3.13; before 10174 in 65 at v1.7.9.1); the later steps of the block (P1d, P1e) ran the affected test files only; `ruff` clean (`test_static`) and the Python 3.11 syntax check passes


## v1.7.9.1 — One retry window of 130 days; the background timers give up empty days too; the Archive status shows the given-up days

The retry window for upgrading days is now **130 days** instead of 180, and it is one value for the daily run, the background timers and the display. The background timers use the give-up rule of v1.7.9.0 (a day Garmin has answered "nothing" twice is no longer offered), the Archive status shows how many days were given up, a `recheck` flag that outlived the window no longer counts, and a bug that could stop the background timer silently after a Bulk Recheck run is fixed. No change to a data format, to the summary schema or to a tool of the MCP server; the quality log is not migrated.

**What changed:**
- **Timer loop** (`app/panel_timer.py`, `_timer_loop`): after a Bulk Recheck run `_timer_next_mode` is no longer advanced. Bulk Recheck is not part of `_mode_cycle`; the index lookup of `"bulk"` raised a `ValueError` in the timer thread, which ended silently while the timer was still shown as active. Bulk Recheck now has strict priority: as long as `timer_run_bulk_recheck` returns days, every run takes it and the cycle position stays where it was.
- **The window:** `INTRADAY_RETRY_WINDOW_DAYS` has the default 130 (`garmin_config.py`; the environment variable `GARMIN_INTRADAY_RETRY_WINDOW_DAYS` is unchanged). `app/garmin_app_controller.py` keeps its own copy (it does not import `garmin/` at module level) that reads the same variable with the same default and the same `int()` parse; the four fixed 180 in the controller now read it. Equality tests hold both values together, with and without the variable set. The window edge as found, not aligned: `_upsert_quality()` tests `day_age < window`, the timers, the bulk block of `main()` and `recheck_is_open()` test `date >= today - window`, so at the edge day (age 130) they differ by one day.
- **Timers give up empty days:** `timer_run_repair`, `timer_run_quality` and `timer_run_bulk_recheck` leave out a day whose counter `empty_answers` has reached the limit (`_gave_up()` in the controller; its own copy of `EMPTY_ANSWER_LIMIT` and of the rule of `garmin_quality.empty_answer_count()`, an equality test against `garmin_quality` with a written-out table). `timer_run_source_backfill`, `timer_run_steps_backfill` and `timer_run_bulk_field_backfill` get no such filter (the candidate of the source backfill leaves the list after the fetch; the other two have their own counter `field_backfill_attempts`). The question "Incomplete records found" (`_check_failed_days_popup`) does not count given-up days either.
- **Archive status:** `get_source_stats()` returns `window` and `given_up` besides `total` and `present`. `given_up` counts the days whose counter is at the limit and whose quality is not `high`, over all days (no window), read from `quality_log.json` itself (`_count_given_up()`), independent of `source/`; any error gives 0. The line reads `Source: N days · x/130d`, plus ` · gave up M` only when M > 0 (`panel_archive._source_status_text`; the panel holds no literal 130). The demo text of the screenshot tool shows `118/130d`.
- **Open rechecks:** a new pure function `recheck_is_open(entry, today=None)` in `garmin/quality/_maint.py` (re-exported by `garmin_quality`) decides whether a `recheck` flag still counts: a `failed` day keeps it at any age, every other day while `date >= today - window`. `get_archive_stats()` (the field `recheck` is the number of open rechecks), `recheck_dates` and `bulk_upgrade_dates` in `main()` and both log lines "pending recheck" use it. The stale flags stay in `quality_log.json` and are ignored by their readers (no migration). Effect: "Recheck: N" in the Archive status and in the other readers of the statistics falls on an archive that has flags of days older than the window, and such a flag no longer pulls a bulk day into the queue of the daily run.
- **Comments:** the "180" in comments of `garmin_collector.py` and `garmin_backup.py` is aligned (text only).
- **Tests:** 104 new checks: `test_app_logic.py` +36 (window equality, window edges of the timers and of `get_source_stats`, `_gave_up` against `should_catch_up`, the timer filters), `test_qt_app.py` +15 (the timer loop driven directly, Bulk Recheck outside the cycle, the Source line, the popup), `test_quality.py` +38 (window default and age edge of `_upsert_quality()`, the value table of `recheck_is_open()`, the statistics), `test_collector.py` +15 (section K2a: stale flags in `main()`, the log lines). A few checks with fixed 2024 dates and the fixture days of `test_broker.py` now use dates relative to today (same intent); check 4p in `test_quality.py` expects 1 instead of 2 (the marked 2024 bulk day lies outside the window). Cosmic Ray over the changed lines: 260 mutants, 242 caught in stage 1, 18 survivors judged (10 gaps closed by 4 new checks, 8 equivalent: EQ-79 to EQ-86).
- **Docs:** `docs/REFERENCE_GARMIN.md`, `REFERENCE_GLOBAL.md`, `REFERENCE_INVARIANTS.md`, `MAINTENANCE_GARMIN.md`, `MAINTENANCE_MUTATION.md`, `USER_GUIDE.txt`, `ROADMAP.md`, `VERSION_HISTORY.md`, `README_APP.md`, `README.md`.

**Known limits:** a day for which an endpoint fails every time is not counted (v1.7.9.0) and can keep the priority of Bulk Recheck blocked; the same day is chosen again, no log line says so; "Recheck: N" still counts a given-up `failed` day inside the window, so "Recheck" and "gave up" overlap; an old entry with quality `low` and a `recheck` flag older than the window follows the window now and is neither counted nor fetched (not measured on the real archive); a window from the environment variable of about 739000 days or more raises `OverflowError` (the collector behaves the same); an entry without the key `quality` counts as `failed` in the statistics but not in `recheck_is_open()`; the timers keep their own `date >= cutoff` test (same rule, no shared helper); the Source line with a several-digit "gave up" was not looked at in the window (no test leads `_refresh_archive_info` to the label); no run against the real archive.

**Changed modules:** `garmin/garmin_config.py`, `garmin/garmin_quality.py`, `garmin/quality/_maint.py`, `garmin/quality/_stats.py`, `garmin/garmin_collector.py`, `garmin/garmin_backup.py` (comment), `app/garmin_app_controller.py`, `app/panel_timer.py`, `app/panel_archive.py`, `garmin_app_screenshot.py`, `version.py`; tests `tests/test_app_logic.py`, `tests/test_qt_app.py`, `tests/test_quality.py`, `tests/test_collector.py`, `tests/test_broker.py`.
**Test result:** 10174 checks in 65 suites, all green (`docs/METRICS.md`; before 10070 in 65), 198 modules in `SHARED_SCRIPTS`; all `.py` files of `src/` parse with the Python 3.11 grammar (`compileall`); `ruff` clean (`test_static`); Vulture 0 (87 through the whitelist); `build_dep_map` 5 new (all new code: `_count_given_up` in the controller with one handler that answers 0 on any error and three file reads, and `recheck_is_open` with one handler that reads a bad date as "not open"), 0 gone, 0 regressions; `doc_guard` A 374/374 signatures, B 183/184 modules (the Easter Egg), C no count claimed in `MAINTENANCE_*`. Netz 2: run `v1791_01`, `garmin_quality` and `garmin_collector` changed (`garmin_backup` by a comment only), the other six core modules unchanged, the five scenario reports have the same structure as those of the run before (`v1790_01`; they do not use the counter or the window). Mutation: see the Tests entry above and `MAINTENANCE_MUTATION.md`. Verifier 🟢; implementation audit 🟡 (27 check points: 24 passed, 0 failed, 3 not provable: test strength, closed by the mutation round, and two display questions for the maintainer).

## v1.7.9.0 — A day Garmin keeps answering with "nothing" is given up; empty days no longer hold up the queue

The daily run now keeps a **counter of clear empty answers per day** and stops fetching a day once Garmin has answered it "nothing" twice. Two weaknesses of the old retry logic are fixed in the daily run (`auto`, `range`, `recent`): a bulk day that the API permanently delivers worse was flagged again and fetched again in every run, and the oldest days without any data sat in front of `MAX_DAYS_PER_SESSION` and blocked the days behind them. No change to a data format, to the summary schema or to a tool of the MCP server. The background timers do not use the counter yet (planned for v1.7.9.1).

**What changed:**
- **The counter** is a new, optional key of a quality-log entry, `empty_answers` (a whole number; a missing, non-integer, bool or negative value reads as 0). It is a counter of its own: `attempts` and `recheck` keep their meaning. The limit is the constant `EMPTY_ANSWER_LIMIT = 2` in `garmin_config.py` (no environment variable). The counter is not part of the log checksum, and old entries with `attempts` ≥ 2 are not read for it.
- **The decision** "fetch this day again?" is one pure function, `should_catch_up(entry, limit)` in `garmin/quality/_maint.py` (re-exported by `garmin_quality`), together with `empty_answer_count`, `record_empty_answer` and `reset_empty_answers`; none of them saves, the caller holds `QUALITY_LOCK`. The daily run uses it in step 7b and in the block "bulk upgrade candidates".
- **What counts** (`_clear_empty_answer` in `garmin_collector.py`): a fetch without an exception whose label is `failed` (or a bulk day the API delivers worse), with no failed endpoint, no stop requested by the end of the fetch (also a 429) and a validator that was not `critical` only because it could not work (no schema, input no dict). `_fetch_and_assess(..., info=None)` hands this over through an optional out-parameter; the five-tuple it returns is unchanged and the stop state is read from `api._is_stopped()`, never from an extra call of `collector._is_stopped()`.
- **Reset** (the key is removed): only after a successful write in `main()` and for a confirmed date in `commit_force_refetch()`; never in `_upsert_quality()`, whose other callers (mirror import, repairs, scan) must not reset it. A rejected Force-Refetch keeps the counter.
- **Step 7b** takes the days at the limit out of the list before `MAX_DAYS_PER_SESSION` cuts it. `GARMIN_SYNC_DATES` skips only the filter (the log line says so); those days still count and reset. `GARMIN_REFRESH_FAILED` and the bulk block no longer fetch or flag a day at the limit.
- **Visible in the log:** one line per day in the run that reaches the limit, a line "N day(s) given up, skipped" in every run with such days (before "All days already present"), and a line with the number of days that did not count because an endpoint failed.
- **Tests and mutation:** 43 new checks in `test_collector.py` (state before the change, the two errors, each cause that must not count, reset, `SYNC_DATES`, bad counter values, the bulk branches, the out-parameter, no extra `_is_stopped()` call) and 23 in `test_quality.py`, plus 4 from the mutation round; Cosmic Ray over the changed lines: 178 mutants, 165 caught in stage 1, 13 survivors judged (5 gaps closed, 6 equivalent EQ-74 to EQ-78, 2 on the constant covered by another test file).
- **Docs:** `docs/REFERENCE_GARMIN.md`, `REFERENCE_GLOBAL.md`, `REFERENCE_INVARIANTS.md`, `MAINTENANCE_GARMIN.md`, `MAINTENANCE_MUTATION.md`, `USER_GUIDE.txt`, `ROADMAP.md`, `VERSION_HISTORY.md`, `README_APP.md` (title).

**Known limits:** a day for which an endpoint fails every time never counts and is fetched in every run (the log names their number); two runs on the same calendar day count as two answers (decided, no age limit); a day without a quality-log entry cannot be counted (a warning); the background timers (`timer_run_repair`, the bulk recheck and others) read the quality log directly and still fetch given-up days; a given-up day with label `failed` keeps `recheck=true` and still shows in "pending recheck"; the mirror import does not read or write the counter (not tested); no run against the real archive.

**Changed modules:** `garmin/garmin_config.py`, `garmin/quality/_maint.py`, `garmin/garmin_quality.py`, `garmin/garmin_collector.py`, `version.py`, `vulture.json` (target version); tests `tests/test_collector.py`, `tests/test_quality.py`.
**Test result:** 10070 checks in 65 suites, all green (`docs/METRICS.md`; before 10000 in 65), 198 modules in `SHARED_SCRIPTS`; all `.py` files of `src/` parse with the Python 3.11 grammar (`compileall`); `ruff` clean (`test_static`); Vulture 0 (87 through the whitelist); `build_dep_map` 0 new, 0 gone, 0 regressions; `doc_guard` A 374/374 signatures, B 183/184 modules (the Easter Egg), C no count claimed in `MAINTENANCE_*`. Netz 2: run `v1790_01`, `garmin_quality` and `garmin_collector` changed, the other seven core modules unchanged, the five scenario reports have the same structure as those of the run before (`v1782_02`; the differences in the full text are the dates and the newest day of the real archive used as a fixture).

## v1.7.8.5 — The plan of the prediction repair is stable (CI finding)

The build on GitHub of v1.7.8.4 stopped in the property test `test_prop_rules.py` (section R7, "a second run finds nothing"); the same test was green on the maintainer's machine. Nothing in v1.7.8.3 or v1.7.8.4 touched it. The cause: the property tests derive their examples per version of `hypothesis` (`requirements.txt`: `hypothesis>=6,<7`), the CI installs the newest one (6.174.1), the local installation was 6.170.14, and the newer version walked an example the older one never produced. With 6.174.1 in a scratch folder the failure reproduced here with the same message. It was a real gap in `garmin_repair_predictions.find_candidates()`, in a rule of v1.7.6.10 that contradicted itself in one rare case: a carrier whose copies of one date differ, that is itself the target of another prediction, is replaced and listed as `replaced`; but the differing copies were still reported as a conflict and left, although the conflict only existed because of the replaced carrier — the plan of a second run placed the copy that was left.

**What changed:**
- **`garmin_repair_predictions.find_candidates()`** works out the plan until it is stable: after a pass, the pass is repeated on the archive as it would be after the plan (new `_plan_pass()` for one pass, `_apply_plan()` for the state after it), until a pass changes nothing (at most one pass more than there are days). `set`, `remove` and `replaced` are collected over all passes, `kept` is that of the first pass, `conflict`, `waiting` and `undated` those of the last. Applying the plan and running again now finds nothing, in every case. `repair_predictions()` and its callers (popup, scheduler, collector step 3i) are unchanged.
- **What it does to the archive:** the end state is the one that the plans of two or three runs in a row produced before; it is reached in one run. In the one rare case the copy of one date that is left is placed, the carrier of the other copy has been replaced (its original answer stays in `source/` and in the safety copy, as before). Nothing else changes: 3,000 random archives gave the same end state as the old plan applied again and again.
- **Tests:** `test_repair_predictions.py` 107 → 108 checks (section P5: two expectations now say that the conflict is settled in the same plan, one new check for exactly that case), `test_prop_rules.py` 46 → 49 (the property "placed from copies that all agree" leaves out carriers that are replaced; two fixed examples: the case of the CI run, and a day that first loses its copy and then becomes the target of a conflict that dissolves — it is only set, never also removed). Both files are green with `hypothesis` 6.170.14 and 6.174.1. 8 hand-made mutants over the new loop: 7 caught, one is equivalent (a pass that only removes changes nothing for the other days).
- **Docs:** `REFERENCE_GARMIN.md`, `REFERENCE_INVARIANTS.md`, `MAINTENANCE_GARMIN.md`, `MAINTENANCE_GLOBAL.md` (the property tests are derived per version of `hypothesis`), `VERSION_HISTORY.md`, `ROADMAP.md`, `README_APP.md` (title).

**Known limits:** the warning of a repair run for a replaced day does not say that a conflict was settled and which copy was chosen (the replaced one stays only in `source/` and the safety copy). `hypothesis` is still not pinned: a newer 6.x can find the next case in the CI; that is what the test is for.

**New modules:** none
**Changed modules:** `garmin/garmin_repair_predictions.py`, `version.py`; tests `tests/test_repair_predictions.py`, `tests/test_prop_rules.py`
**Test result:** 10079 checks in 65 suites, all green (`docs/METRICS.md`; before 10075 in 65), 198 modules in `SHARED_SCRIPTS`; `ruff` clean; all `.py` files of `src/` compile under Python 3.11.9; `check_vulture.py` 0 findings (86 via the whitelist); `build_dep_map` 0 new / 0 gone / 0 regressions; `doc_guard` A 375/375, B 183/184 (the easter egg only)

## v1.7.8.4 — The run log shows that the saved login is watched (issue #25, follow-up)

v1.7.8.3 saves a Garmin login that the library renews on its own, but a run without a renewal looked exactly like a run of the old version: the log had the same lines, and the check in the event log (`garmin_token_log.json`) only shows a renewal after days. Now every successful login writes one INFO line into the run log, and the warning at the first failed save says that a retry follows. No change to what is saved, to the event log or to any file.

**What changed:**
- **The INFO line** (`garmin_api._log_token_watch()`, called by `login()` after `✓ Login via saved token` and after the SSO login has been saved): `Token watch active — pair unchanged since login`, or `Token watch active — pair renewed and saved at login` when the library renewed the pair during that login (in `login()` or in the probe call) and it was saved. It reads the state of the client only (new key `start`, the pair the client started with) and says nothing where it would not be true: no readable pair to watch, a renewed pair that is not saved yet or was given up, a failed check — each of those already has a warning. It cannot raise: it runs inside the `try` block of `login()`, where an exception would count as a rejected token.
- **The warning at the first failed save** (`garmin_security.save_token_json()`) ends with ` (will be tried again at the next check)`, the text the debug line of the repeats already had. The event `refreshed` / `token_refresh_save_failed` is unchanged. A process that ends right after its login (the connection tests) checks again only once, after the probe call.
- **Tests:** `test_api.py` 116 → 135 checks (section 4m: the line once and only when true in every path — unchanged, renewed in `login()`, in the probe call, in both, first save failed and the second worked; silent when the save keeps failing, without a serializer, with an unreadable token, after a 429 or a rejected token, after an SSO login without a saved token; the function on its own with every state), `test_security.py` stays at 86 (one expectation: the warning text). 14 hand-made mutants over the new code were caught (14 of 14).
- **Docs:** `REFERENCE_GARMIN.md` (the function, the flow of Path 1 and 3, the warning text), `REFERENCE_INVARIANTS.md`, `MAINTENANCE_GARMIN.md`, `MAINTENANCE_GLOBAL.md`, `README_APP.md` (title and the log line), `README.md`, `VERSION_HISTORY.md`, `ROADMAP.md`.

**Known limits:** the line after an SSO login says "unchanged" trivially, it confirms the watch, not a renewal; "will be tried again at the next check" holds only while another check follows. The proof that a real renewal is saved is still a run over some days (`refreshed` entries, then `valid` / `token_reused` without `invalidated`).

**New modules:** none
**Changed modules:** `garmin/garmin_api.py`, `garmin/garmin_security.py`, `version.py`; tests `tests/test_api.py`, `tests/test_security.py`
**Test result:** 10075 checks in 65 suites, all green (`docs/METRICS.md`; before 10056 in 65), 198 modules in `SHARED_SCRIPTS`; `ruff` clean; all `.py` files of `src/` compile under Python 3.11.9; `check_vulture.py` 0 findings (86 via the whitelist); `build_dep_map` 0 new / 0 gone / 0 regressions; `doc_guard` A 375/375, B 183/184 (the easter egg only)

## v1.7.8.3 — A renewed Garmin login is saved (issue #25)

The library behind the Garmin login (`garminconnect`) renews the saved login — an access token and a refresh token — by itself: at login and before a request when less than 15 minutes are left, and again after a 401. Garmin makes the old refresh token invalid at that moment. The app threw the renewed pair away, so after some days the saved token was refused (`invalid_grant`) and a new login with MFA was needed. Now the renewed pair is saved, encrypted, the moment it is noticed. A second fault went with it: a login with the saved token wrote the plaintext token into a folder for the library, the library kept that path and wrote it back after a renewal inside a sync.

**What changed:**
- **Login from memory** (`garmin/garmin_api.py`, `garmin/garmin_security.py`): `login()` takes the decrypted token from the new `read_token_json()` (a string in memory) and gives it to the library as a JSON string — no plaintext folder, no store path for the library to write back to. `load_token()` is removed (nothing else called it).
- **Saving a renewed pair** (`garmin_api.persist_token_if_changed()`, `garmin_security.save_token_json()`): the client is compared with the pair it started with after `client.login()`, after the probe call, before the `blocked` event on 429/403 and on every way out of `api_call()` (`try`/`finally`: success, 429, another error, stop request). A changed pair (any of access token, refresh token, client id) is encrypted and written. The state sits on the client object, no module state. Library coupling is one call, `client.client.dumps()`.
- **One writer for the token file** (`garmin_security._write_encrypted()`): `save_token()` and `save_token_json()` use it; it writes through `atomic_io.write_atomic` (soft `fsync`, five attempts), so an interrupted save leaves the stored token untouched. Before, `save_token()` wrote the file with a plain, non-atomic write.
- **Events** in `garmin_token_log.json`: `refreshed` / `token_refresh_saved` and `refreshed` / `token_refresh_save_failed` (`detail` ≤ 100 characters, `exception_type`), written as multi-line entries like the other events; documented in the docstring of `log_token_event()`.
- **A failed save never stops the login or the sync.** It is reported at the first failed try of a pair (warning `Refreshed token not saved — ...` and the event), retried at the next checks up to three times per pair, then given up for that pair. A login-only caller (the connection tests) checks a pair at most twice, which is why the first failure is the reported one. A failure to look at the client at all is warned about once per client; a client without state (a test double) is left alone. No token value appears in a log line or an event (checked by tests).
- **Tests:** `test_security.py` 60 → 86 checks (section 7d: file layout, atomic swap, events, no token text, `read_token_json()` cases; the old `load_token` checks now use `read_token_json`; `load_token` must not exist), `test_api.py` 86 → 116 (section 4m: a renewal in `login()`, in the probe call, during the sync, after a 429, after a stop request and after an interruption that is no `Exception`; an unchanged pair saves nothing; a failing save; clients without state; log hygiene; a canary against the installed `garminconnect` that fails instead of skipping when `dumps()`, the string login or the missing store path change). Hand-made mutants over the new code were caught (17 of 17 in `garmin_security`, 23 of 24 in `garmin_api` with one equivalent, later 8 of 8 for the reporting logic and 3 of 3 for the `try`/`finally`).
- **Manifest and docs** (`compiler/build_manifest.py`): the required markers of `garmin_security.py` are now `def read_token_json`, `def save_token_json`, `def save_token`. `docs/REFERENCE_GARMIN.md`, `REFERENCE_INVARIANTS.md`, `REFERENCE_GLOBAL.md`, `MAINTENANCE_GARMIN.md`, `MAINTENANCE_GLOBAL.md`, `GLA_GUIDELINES.md`, `SECURITY.md`, `README_APP.md` describe the new flow; the Path 3b description in `REFERENCE_GARMIN.md` (it does not retry Path 1), the structure of `garmin_token_log.json`, the heading of `garmin_validator.py`, the name of the login-probe folder and the stale "no test coverage" notes of `MAINTENANCE_GARMIN.md` were corrected on the way. The docstrings with the event list in `clients/mcp_server.py` and `maps/metadata_map.py` name `mfa` and `refreshed` now.

**Known limits:** (1) a renewal is saved at the next check, after the pause that `api_call()` makes, so a hard kill in that moment loses one pair; (2) direct client calls outside `api_call()` (`get_devices()`, the probes of the connection test, `garmin_live_fetch`, `quality/_maint.py`) do not check themselves — a renewal there is saved at the next `api_call()` or login; (3) two processes renewing at the same time: the last writer wins; (4) after an SSO login (first setup) the library keeps the token folder as its store, so a renewal in that session re-creates a plaintext `garmin_tokens.json` until the next login removes it; (5) `garminconnect` is not pinned and `dumps()` is a library detail — the canary test is the guard; (6) the login with a JSON string and a real renewal were checked against the library's code and with fakes, not against Garmin: a real run over some days is the proof (`refreshed` entries in `garmin_token_log.json`, `valid` / `token_reused` on the next day without `invalidated`). A real-archive run on 2026-12-10 logged in with the saved token without a warning (no renewal came up that day).

**New modules:** none
**Changed modules:** `garmin/garmin_security.py`, `garmin/garmin_api.py`, `compiler/build_manifest.py`, `clients/mcp_server.py` (docstring), `maps/metadata_map.py` (docstring), `version.py`; tests `tests/test_security.py`, `tests/test_api.py`, `tests/vulture_whitelist.py` (an obsolete entry removed)
**Test result:** 10056 checks in 65 suites, all green (`docs/METRICS.md`; before 10000 in 65), 198 modules in `SHARED_SCRIPTS`; `ruff` clean; `check_vulture.py` 0 findings (86 via the whitelist); `build_dep_map` 11 new / 8 gone / 0 regressions; `doc_guard` A 375/375, B 183/184 (the easter egg only)

## v1.7.8.2 — One routine for saving files; a full or failing disk is no longer reported as a success

Every file the app saves "atomically" (written to a temporary file first, then moved over the real one) now goes through **one shared routine**, `garmin/atomic_io.py`, instead of the copies of that pattern in at least fifteen modules, which had drifted apart (waiting for a locked file, `fsync` and removing the temporary file differed from module to module). The contents, names and results of the files are unchanged; what changed on purpose is listed below. No change to a data format, to the summary schema or to a tool of the MCP server.

**What changed:**
- **The helper** (`garmin/atomic_io.py`, new leaf node: standard library only, no logging): `write_atomic` (one file), `write_atomic_stream` (one file written in parts) and the single steps `write_tmp`, `replace_with_retry`, `remove_quietly`, `sync_file`. Three `fsync` modes (`off`, `soft`, `strict`). A locked file (`PermissionError`, for example a virus scanner or a viewer on Windows) is tried again: five attempts in all, with pauses of 0.1, 0.2, 0.3 and 0.4 s. Text is written like `Path.write_text` (the line ends of the system), so the bytes of every file are those of before. The helper lives in `garmin/` and not in the `src/` root because the collector runs as a script in its own process, where only `src/garmin` is on the module path (found by the plan check of the second step); a test starts a script the way the collector does.
- **Converted writers**, each pinned first by tests that hold before and after the change, then compared old against new byte for byte: `diary/diary_writer.py`, `diary/diary_backup.py`, `garmin/garmin_api_capability.py` (`save_config`), `garmin/garmin_export_scan.py` (the report), `garmin/garmin_container.py` (the mirror container), `garmin/garmin_source_writer.py` (four places), `garmin/garmin_bulk_writer.py` (also `store_original`), `layouts/garmin_mobile_landing.py` (`index.html`), `clients/mcp_update.py` (the resync marker), `clients/chat_session_store.py`, `context/context_writer.py`, `garmin/garmin_writer.py` (`raw/` and `summary/`: both temporary files first, then raw swapped before summary, as before), `garmin/quality/_io.py` (`quality_log.json`, `device_table.json`). Left out on purpose: the three ZIP writers (`garmin_migration_snapshot`, `garmin_backup_bulk`, `garmin_backup_common`: a new ZIP is checked before it is swapped in) and `crash_handler.py`.
- **Decided behaviour per kind of file:** archive data (the diary and its backup, `source/`, `raw/`, `summary/`, the aggregates of the bulk store, the quality log and the device table, `context_data/`, the chat history, the capability config): `fsync` where the file system supports it and up to five attempts for a locked file. The mirror container keeps the strict `fsync` it had. Files that can be made again (`index.html`, the resync marker, the Export Scan report, `store_original`): no `fsync`, one attempt, as before. A failed write removes its own temporary file (the quality log left it behind before).
- **An `fsync` that never worked:** the source writer synced a second, read-only handle of the file, which fails on Windows with "Bad file descriptor" and was ignored, so nothing of `source/` was synced there before; now the writing handle is synced (about 0.7 ms per file, measured).
- **A full or failing disk is reported:** the soft `fsync` mode ignored every error, because not every file system supports `fsync`; it now raises `EIO`, `ENOSPC`, `EDQUOT` and `EBADF` and still ignores the rest. On Windows every failed `os.fsync` arrives as `EBADF` (measured, no `winerror`), so there `EBADF` is the sign of a disk error. The write then fails loudly (the old file stays, the temporary file is removed) and the caller handles it like any other write error.
- **Guards:** `tests/test_static.py` section 7 reports every new own copy of the pattern in the production code (`os.replace`, `os.rename`, `os.fsync`, a one-argument `.replace` or `.rename`, `except PermissionError`; the scan itself is tested on example sources; five reasoned exceptions with exact counts); `garmin_export_scan`, `garmin_api_capability` and `chat_session_store` may import `atomic_io` as their only project import (a per-file exception of the leaf rule); the silent-handler baseline of `garmin_writer` is 2 (was 3).
- **Netz 2 and mutation:** the hash paths of the Netz-2 delta tool now include `quality/_io.py` and `atomic_io.py` (a tool outside the repo); Cosmic Ray ran over `atomic_io` and the changed lines of the converted modules, and the runner got entries for the new modules (outside the repo).
- **Docs and tools:** `docs/REFERENCE_CONTEXT.md`, `REFERENCE_DIARY.md`, `REFERENCE_GARMIN.md`, `REFERENCE_GLOBAL.md`, `REFERENCE_INVARIANTS.md`, `MAINTENANCE_CONTEXT.md`, `MAINTENANCE_DIARY.md`, `MAINTENANCE_GARMIN.md`, `MAINTENANCE_GLOBAL.md`, `MAINTENANCE_MUTATION.md`, `GLA_GUIDELINES.md`; `tests/vulture_whitelist.py`.

**Known limits:** on Windows the soft mode cannot tell a full disk from "this drive cannot flush" (a cloud folder, an unusual network share): on such a drive every write with the soft mode would fail loudly; it was not tried on such a drive. A locked file now holds the caller for up to 1 s per file, among others a save of the quality log under `QUALITY_LOCK`, the per-day saves in a sync or an import and two saves in the main thread of the window (renaming a device, the Force-Refetch commit); with a permanently locked folder every day costs a second instead of failing at once. The cost of `fsync` was measured on one SSD only (about 23 ms per save of a 10.5 MB quality log). The three ZIP swaps still have no retry and no `fsync`; `garmin_import_mirror._restore_device_table` still writes `device_table.json` with a plain `write_bytes`; the support tool `backfill_source_intraday.py` still has its own copy of the pattern for `source_api_log.json`; a failed save of the chat history is swallowed in `app/panel_chat.py` (it holds no archive data).

**New modules:** `garmin/atomic_io.py`; test `tests/test_atomic_io.py`
**Changed modules:** `diary/diary_writer.py`, `diary/diary_backup.py`, `diary/__init__.py`, `garmin/garmin_api_capability.py`, `garmin/garmin_export_scan.py`, `garmin/garmin_container.py`, `garmin/garmin_source_writer.py`, `garmin/garmin_bulk_writer.py`, `garmin/garmin_writer.py`, `garmin/quality/_io.py`, `layouts/garmin_mobile_landing.py`, `clients/mcp_update.py`, `clients/chat_session_store.py`, `context/context_writer.py`, `app/panel_archive.py` (a comment), `compiler/build_manifest.py`, `run_tests.ps1`, `version.py`, `tests/conftest.py`, `tests/test_static.py`, `tests/vulture_whitelist.py`, `tests/test_diary.py`, `tests/test_api_capability.py`, `tests/test_container_mirror.py`, `tests/test_export_scan.py`, `tests/test_source_writer.py`, `tests/test_bulk_writer.py`, `tests/test_dashboard.py`, `tests/test_mcp.py`, `tests/test_chat_session_store.py`, `tests/test_local_context.py`, `tests/test_writer.py`, `tests/test_quality.py`, `tests/test_collector.py`, `tests/test_migration_snapshot.py`
**Test result:** 10000 checks in 65 suites, all green (`docs/METRICS.md`; before 9697 in 64), 198 modules in `SHARED_SCRIPTS`; all 301 `.py` files of `src/` parse with the Python 3.11 grammar; `ruff` clean (`test_static`); Vulture 0 (87 through the whitelist); `build_dep_map` 14 new (6 exception handlers, all in `atomic_io.py`, and 8 file operations), 79 gone (the copies of the pattern), 0 regressions; `doc_guard` A 374/374 signatures, B 183/184 modules (the Easter Egg), C no count claimed in `MAINTENANCE_*`. Netz 2: run `v1782_02`, `garmin_quality` and `garmin_bulk_writer` changed, the other seven core modules unchanged, the five scenario reports have the same structure as those of the run before this version (they do not exercise the error and lock paths; the unit tests do). Mutation: Cosmic Ray over `atomic_io` (172 mutants) and the changed lines of the converted modules (560 mutants in all, 542 caught in stage 1; all 18 survivors judged: 15 equivalent, EQ-67 to EQ-73 in `MAINTENANCE_MUTATION.md`, 3 gaps closed by new checks). The implementation audit of the unit found no failed check and no blocking finding (28 check points, 24 passed, 4 not provable, all decided by the maintainer).

## v1.7.8.1 — Diary in the dashboards; in the MCP server and the export only by your choice

The diary is now shown in the **Sleep** and **Explorer** dashboards (the note and the entries of the selected day, and in the Explorer a strip that shows on which days which field has an entry). The **MCP server** and the **data export** can use the diary too, but **only if you switch it on**: two new switches in the "MCP Server" tab, both off by default. With "Diary in MCP" on, three new tools let an AI model read the diary; with "Diary in data export" on (only possible with the first), the JSON export can carry it. The sentence of v1.7.8 that the MCP server and cloud models cannot reach the diary holds as long as the switches are off, which is the default; with the first one on it no longer does, and the dialog that asks for the switch says so.

**What changed:**
- **Broker** (`maps/diary_map.py`): read-only, the one way the dashboards and the cache sync reach the diary (`list_fields`, `list_days`, `get_day`, `get_presence`, `get_cache_feed`; called with the archive folder, not a domain of `gateway_map`). No answer carries the `history` of a day. `gateway_map` has one new internal metadata kind, `diary_cache_feed`, that answers only while "Diary in MCP" is on.
- **Dashboards** (`layouts/dash_intraday.py`, `layouts/dash_diary.py`, `layouts/render/intraday_block.py`, `layouts/render/sleep.py`, `layouts/render/explorer.py`, the specialists of Sleep, Explorer and Sleep & Recovery): the day view of the four intraday series is one shared block now. Sleep and Explorer show the diary of the selected day below it; the Explorer also has the day view itself, a strip of the diary days per field (it zooms with the chart, a click on a mark opens the day) and a note on days that cannot be read (counted, not hidden). A page without a diary is what it was before (the Sleep page byte for byte). The data is embedded escaped and the note is shown as text, so a note cannot break the page. The HTML files are local and private: no opt-in. The Sleep & Recovery specialist takes the series list and the day filter from `layouts/dash_intraday.py` too; its own rendering (two axes, temperature and pollen lines) is unchanged.
- **Opt-in** (`garmin/garmin_config.py`, `app/panel_mcp.py`, `clients/mcp_server_gui.py`): the keys `mcp_diary_enabled` and `mcp_diary_export_enabled` in the server config file (only the JSON value `true` counts), or the variables `GARMIN_MCP_DIARY_ENABLED` and `GARMIN_MCP_DIARY_EXPORT_ENABLED`; both read fresh at every pass. Switching on asks first; the export switch is greyed out while the first one is off. The panel saves by merging into the file instead of overwriting it, and writes a switch only if it was changed there (a checkbox that was loaded earlier cannot undo a change of the standalone window).
- **MCP settings windows** (`garmin/garmin_config.py`, `app/panel_mcp.py`, `clients/mcp_server_gui.py`): the five older values of the "MCP Server" tab and of the standalone window (backend, port, headless, extra allowed hosts as switch and as text) are read from the server config file now, key by key, with the app settings only as the fallback of a user who has no file or no such key yet; a save writes only a value that was changed in that window, plus a key the file lacks (the server reads the file). Before, the app window loaded them from the app settings and wrote all of them on every save, so a value set in the standalone window (for example the extra allowed hosts for a container client) could show as unchecked in the app and be reverted by the next save there; the standalone window did the same the other way round. The tab also reads the file again each time it is shown, unless a box of it has an unsaved edit. `garmin_config.mcp_server_values()` and `mcp_config_changes()` are the one rule for both windows (`build_config_update()` in the standalone window).
- **MCP cache** (`clients/mcp_sql.py`, `clients/mcp_update.py`, `diary/diary_reader.py`): the table `mcp_diary_days` (day, SHA-256 of the file, the content without the history), filled only while "Diary in MCP" is on. Turning the switch on or off, or a cached day whose file is gone, rebuilds the **whole** cache (`mcp_sql.clear_all()`, secure delete: after a switch-off no diary text is left in the database file or its write-ahead log). A full rebuild takes minutes on a large archive (308 s measured on a full archive); the export switch never triggers one.
- **Tools** (`clients/mcp_diary.py`, `clients/mcp_server.py`): `list_diary_fields`, `query_diary` (a date range of at most 366 days, one field by key, name, part of a name or near match, `include_notes` for the free-text notes) and `search_diary_notes` (all words, up to 50 hits, at most 200). They exist only if the switch was on when the server started, and every call checks the switch again. A Garmin field name asked of `query_diary` is answered with a pointer to `query_health`, a diary field name asked of `query_health` or `query_context` with a pointer to `query_diary` (`mcp_query_common.diary_hint`); `list_available_fields` names the diary fields and the tools. The built server registers the package `diary` next to `maps`. The search rules are shared with the Diary tab (`diary_model.parse_query`, `note_snippet`).
- **Export** (`exports/export_common.py`, `exports/export_runner.py`, `exports/export_adapters/json_adapter.py`, `app/popups/export_data.py`): the domain `diary` is read only when both switches are on, and only the **JSON** adapter offers it (a Diary column and checkbox); the CSV and InfluxDB adapters would drop it silently, so they never offer it. A saved profile keeps the diary; a run with a switch off leaves it out with one log line, no error.
- **Privacy:** the chat history saves the answers of the tools in plain text under `<archive>/chats/`, so a chat that used the diary is saved with it (the dialog that asks for the switch says so). The server logs no tool call and no result; no note, value or field name reaches a log line; the history of a day never reaches a tool, a dashboard or the export. The delete texts of the Diary tab name the cache while "Diary in MCP" is on.
- **Calendars** (`app/dialog_force_refetch.py`, `app/panel_diary.py`): one base class, `EnglishCalendar`, gives the calendar of the Diary tab and the two calendars of the Force-Refetch dialogs English day and month names and Monday as the first day, whatever the system language is (before, a German system showed "Mo., Di., Mi." in an English window).
- **Text:** a comment in `diary/diary_catalog.py` that said cycle and pregnancy must not be passed on to the MCP side without a separate decision was removed (the switch is that decision, taken for the whole diary); the privacy sentence in `docs/USER_GUIDE.txt` (chapter 13) was reworded. The public texts (`README.md`, `README_APP.md`, `USER_GUIDE.txt`, `index.html`) that said the MCP server and cloud models cannot see the diary are made right with this release.
- **Docs and tools:** `docs/REFERENCE_BROKER.md`, `REFERENCE_DASHBOARD.md`, `REFERENCE_DIARY.md`, `REFERENCE_GARMIN.md`, `REFERENCE_GLOBAL.md`, `REFERENCE_MCP.md`, `MAINTENANCE_DIARY.md`, `MAINTENANCE_GLOBAL.md`, `MAINTENANCE_MUTATION.md`, `GLA_GUIDELINES.md`; `tests/vulture_whitelist.py`.

**Known limits:** the switch covers the whole diary, there is no choice per field: with "Diary in MCP" on, every field and every note is readable for a connected model, the start templates Cycle and Pregnancy included; a rebuild of the cache after a switch change can take longer than the time-out of an MCP client that waits for `refresh_cache` (checked only on a 90-day archive, 22 s); the Recovery view (Tab 2 of Sleep & Recovery) does not show the diary; the archive path (`base_dir`) is still written from whichever window saves last, and the standalone window does not re-read the file while it is open (its save no longer overwrites what it did not change); the tools were run with one small local model (3 B) and answered as designed, larger models were not tried.

**New modules:** `maps/diary_map.py`, `clients/mcp_diary.py`, `layouts/dash_diary.py`, `layouts/dash_intraday.py`, `layouts/render/intraday_block.py`; tests `tests/test_diary_map.py`, `tests/test_dash_diary.py`, `tests/test_mcp_diary.py`
**Changed modules:** `garmin/garmin_config.py`, `maps/gateway_map.py`, `clients/mcp_sql.py`, `clients/mcp_update.py`, `clients/mcp_server.py`, `clients/mcp_server_gui.py`, `clients/mcp_query_common.py`, `clients/mcp_health.py`, `clients/mcp_context.py`, `diary/diary_model.py`, `diary/diary_reader.py`, `diary/diary_catalog.py`, `exports/export_common.py`, `exports/export_runner.py`, `exports/export_adapters/json_adapter.py`, `app/panel_mcp.py`, `app/panel_diary.py`, `app/dialog_force_refetch.py`, `app/popups/export_data.py`, `layouts/render/sleep.py`, `layouts/render/explorer.py`, `dashboards/sleep_garmin_html-xls_dash.py`, `dashboards/explorer_garmin-context_html_dash.py`, `dashboards/sleep_recovery_context_dash.py`, `compiler/build_manifest.py`, `run_tests.ps1`, `version.py`, `tests/conftest.py`, `tests/test_basics.py`, `tests/test_broker.py`, `tests/test_dashboard.py`, `tests/test_diary.py`, `tests/test_diary_panel.py`, `tests/test_export.py`, `tests/test_mcp.py`, `tests/test_qt_app.py`, `tests/vulture_whitelist.py`
**Test result:** 9697 checks in 64 suites, all green (`docs/METRICS.md`; before 9284 in 61), 197 modules in `SHARED_SCRIPTS`; all 299 `.py` files of `src/` parse with the Python 3.11 grammar; `ruff` clean (`test_static`); Vulture 0 (87 through the whitelist); `build_dep_map` 19 new (8 exception handlers, 11 file operations), 1 gone, 0 regressions (one change is accepted: `PanelMcp._mcp_save_server_config` returns after a failed write, so that the saved state of the switches is not updated; the failure is still logged) — the handlers answer with a result or a line that names the kind of error, never a note, a value or a field name; `doc_guard` A 369/369 signatures, B 182/183 modules (the Easter Egg), C no count claimed in `MAINTENANCE_*`. Mutation: Cosmic Ray over `maps/diary_map`, `clients/mcp_diary`, `layouts/dash_diary`, `layouts/dash_intraday` and the search rules of `diary/diary_model` (550 mutants, 469 caught in stage 1; all 81 survivors judged, 31 new checks, 39 equivalent: EQ-62 to EQ-66, `MAINTENANCE_MUTATION.md`; the survivor lines run again: only the equivalent ones are left); the HTML of the day view, the opt-in, the cache and the export wiring by their tests only. Netz 2 not needed: none of the changed modules is a Netz-2 core module. Test build of the programs in a copy of the work folder (`build_all.py`, before the version change): built; the built MCP server was started on a test archive with the switch on (14 tools, the diary probes answered like the server from the source) and off (11 tools, no diary text in the cache files). One run of the question catalog with a small local model (granite4.1:3b, 14 questions): with the switch on every question called the expected tool, with it off no diary tool existed and no diary content came back. Not checked in this round: the new dashboard pages in a browser by a person, a real archive.

## v1.7.8 — Diary

A new tab, **Diary**, keeps what you type by hand: a note per day and your own values (blood pressure, hydration, weight, medication, cycle, anything you define). The values sit **next to** the Garmin values and never replace them. Because nothing of it can be fetched again, the diary has a backup copy and a section in the mirror container. Everything that belongs to it is removable (marker `DIARY v1.7.8 — REMOVABLE`, removal list in `MAINTENANCE_DIARY.md`). No change to the Garmin pipeline, to `quality_log.json`, to the summary schema or to the MCP server: the diary is not known to any broker or tool.

**What changed:**
- **Tab "Diary"** (behind "MCP Server", `app/panel_diary.py`): calendar (dots on days with content, future days cannot be picked), note with "Save" and "Delete all", favorite rows with the entry boxes of each field, dropdown "Add field" (your fields, start templates, Garmin fields), "Create field", "Manage fields", "History", "Restore from backup", search box. Unsaved text is asked about on every way out: another day, another tab, closing the window (Save / Discard / Cancel).
- **Fields** (`diary/diary_catalog.py`, `diary/diary_model.py`): Set 1 are Garmin-compatible fields entered by hand (blood pressure, hydration, weight; only structures evidenced in the repository), Set 2 are your own fields: a name, 1 to 12 named values (number with a unit, yes/no, one line of text), an optional time per entry (then any number of entries per day, otherwise one), and **alternatives** (steps or distance: per entry one of them is entered, the other is hidden). Start templates: Cycle, Pregnancy, Calorie intake, Alcohol, Caffeine, Walk. A definition never changes after it was made (only the display name); keys are never reused; archiving only hides a field.
- **Entries** (`app/diary_entry_editor.py`): a decimal comma is fine, empty is not 0, a value that is not a number is marked and nothing is saved. A day is stored as one file with the definitions it uses, so it can be read without the field list.
- **History** (`diary_writer.save_day(keep_history=...)`, `restore_history`, `app/dialog_diary_history.py`): a day is free to edit until the end of the calendar day of its first save. Changing an older day asks once per day shown, then appends the whole state before the change to the history of the day (oldest first, only appended). "History" lists the earlier states and puts one back; the state it replaces is kept too. A day that has no file yet can be written for any date.
- **Search** (`diary_reader.search_notes`): all words in the note of a day, case does not matter, characters are taken literally, newest day first, with a short piece of the note; a click on a hit jumps to the day. Days that cannot be read are counted, not hidden.
- **Backup** (`diary/diary_backup.py`, thin shell over `garmin_backup_common`): after every save and every change of the field list a copy goes to `garmin_data/backup/diary/` (month folders, completed months as ZIPs, the field list with the version before it); the first time the tab is shown for an archive folder a background thread copies what is missing or outdated. Only a file that passes its checks is copied, a copy is never deleted (a deleted day stays in the backup), a copy that could not be made is told in the status line.
- **Restore** (`diary_writer.restore_day`, `restore_master`, button "Restore from backup"): a day or the field list that cannot be read is put back from its valid copy; the damaged file is kept next to it as `.damaged`. A readable day is never replaced.
- **Mirror container** (`garmin/garmin_container.py`, `garmin/garmin_import_mirror.py`): the diary is the section `diary` (the eighth and last; the format byte stays `0x01`, an older program ignores the section, an old container opens as before). The import restores a missing or damaged day when its field keys fit the field list here (same definition, the name may differ), counts a day that does not fit as a conflict, restores the field list only when there is none or it is damaged, and never replaces a readable day. The import question and the closing line name the diary when the container has one.
- **Privacy:** no note, value, field name or search word reaches a log line; the diary is not reachable by the MCP server or a cloud model; the mirror container is encrypted. Deleting a day does not delete its backup copy.
- **Docs and tools:** `docs/REFERENCE_DIARY.md` and `docs/MAINTENANCE_DIARY.md` are new; `tests/vulture_whitelist.py` has five entries for accessors that only the tests read and for `recover_master`, the recovery function of the diary writer that no button calls yet.

**New modules:** `diary/__init__.py`, `diary/diary_catalog.py`, `diary/diary_model.py`, `diary/diary_reader.py`, `diary/diary_writer.py`, `diary/diary_backup.py`, `app/panel_diary.py`, `app/diary_entry_editor.py`, `app/dialog_diary_field.py`, `app/dialog_diary_manage.py`, `app/dialog_diary_history.py`; tests `tests/test_diary.py`, `tests/test_diary_panel.py`
**Changed modules:** `garmin_app_base.py` (the tab, a guard in `closeEvent`), `garmin/garmin_container.py` (section `diary`), `garmin/garmin_import_mirror.py` (diary import, **Netz-2 core module**, no own Netz-2 scenario), `app/panel_archive.py` (import texts), `compiler/build_manifest.py`, `run_tests.ps1`, `garmin_app.py`, `garmin_app_standalone.py`, `garmin_app_screenshot.py` (registration of the package), `tests/conftest.py`, `tests/test_container_mirror.py`, `tests/test_import_mirror.py`, `tests/test_qt_app.py`, `tests/vulture_whitelist.py`
**Test result:** 9284 checks in 61 suites, all green (`docs/METRICS.md`; before 8044 in 59); `test_build_output.py` 955 passed (12 skipped: no built programs); all 291 `.py` files of `src/` parse under Python 3.11; `ruff` clean (`test_static`); Vulture 0 (84 through the whitelist); `build_dep_map` 65 new (30 exception handlers, 35 file operations, all of the diary package and its import), 0 gone, 0 regressions — the handlers answer with a result and a line that names the kind of error, never a note, a value or a field name. Mutation: Cosmic Ray over the package `diary/` (1697 mutants, 1491 caught in stage 1; all 206 survivors judged, 77 new checks, 68 equivalent: EQ-58 to EQ-61, `MAINTENANCE_MUTATION.md`); the tab, the dialogs and the entry editor by hand tests only. Netz 2 (run `v178_01`): the five scenarios give the same reports as the program of v1.7.7.1 on the same archive state (`garmin_import_mirror.py` has no scenario of its own). Mirror container: the real archive (68,311 files, read only) packed and imported into an empty folder without an error, the diary list restored byte for byte; a slice of the archive with five diary days (history, text, alternatives, umlauts) went through the container: an empty folder gets every file byte for byte, a second import copies nothing, a missing and a damaged day come back (the damaged file is kept as `.damaged`), a readable day is never replaced, a local field list that disagrees counts one conflict and is left alone, and an older program ignores the section; the log holds no note, value or field name. Not run: the Garmin sync with a real mirror folder as the daily target. In the real program the maintainer has looked at the tab (fields, entries, templates, manage, history, search) in T1; T2/T3 were built by the maintainer (`build_all.py` finished without an error).

## v1.7.7.1 — Export Scan: the rows of several fields

The Export Scan window can now show **several fields of a family side by side, by date**: a table with one row per row of the export, and one chart per numeric column on a shared date axis. Like the values of one field, the rows are numbers and true / false values from your export, kept in memory only and never written to a report, the log or a file. No schema change, no new file format, no new file in the program (the changes are in the three existing Export Scan files and their tests).

**What changed:**
- **Button "Rows ..."** (`app/popups/export_scan.py`): at a family of the tree whose rows have a date. A small dialog (`FieldPickerDialog`: filter line, check marks, the unit where there is evidence, "n of 12 selected", OK for 1 to 12) chooses the fields; the rows are read in a thread and shown. The button is not there in a field detail or a values view and is off while something runs; a double-click in the rows table opens no field detail. The fields offered come from `rows_fields()` (`_export_scan_model.py`): the readable fields of a family whose scan result has rows with a date.
- **`garmin_export_scan.read_rows()`** (with `_family_rows`, `_cell`, `MAX_ROWS = 5000`, `MAX_ROW_FIELDS = 12`): one pass over the files of a family; one table row per row of the export (several rows of one day stay several rows, in file order, sorted by date); a cell is a number, a true / false value or empty, text is never returned; rows without a readable date and rows in which no field holds a number or a true / false value are counted, not shown; above 5,000 rows the newest stay and the older ones are counted (the column statistics use all). `read_values()`, `read_rows()`, `read_windows()` and the day view are now the functions that return values or times, and the window keeps them in memory only. `_family_rows` is a shared loop over the files of a family, used by `read_rows` only: the three older loops (`read_values`, `read_windows`, `scan_field`) are unchanged.
- **Model** (`_export_scan_model.py`): the rows are a third kind of values next to a field and a day and go through the same three entry points (`has_values`, `build_values_table`, `build_values_js`): a table with the unit in the head and the cells as a number, `true` / `false` or `–`, a note with the counts and, per column, the numbers with minimum, maximum and mean, and one chart per numeric column (the first four), stacked on one date axis, in theme colours. The page holds no value; the values reach it by `glaRender`.
- **Window:** the rows live in the same `self._values` as the values of a field and of a day, so every way out (another item, Back, a new scan, closing) forgets them and blanks the page; there is no new way to forget. The top line of the window says where values are shown.
- **Guide and README:** `docs/README_EXPORT_SCAN.md` has the section "The rows of several fields" (the test of the guide now checks the button and the two limits); `README.md` opens with a longer description of what the repository holds, one large screenshot and the four others as a strip.
- **Tests and mutation:** `test_export_scan.py` section 10b (`read_rows`, 29 checks) and 10c (5 checks from the mutation round); `TestExportScanModel` and `TestExportScanWindow` (the rows view, the field dialog, the forgetting at every way out, no value outside the view with sentinels). Cosmic Ray 8.7.0 over the new lines of `garmin_export_scan` (159 mutants, 147 caught; 5 gaps closed by new checks, 7 equivalent: EQ-56 and EQ-57 in `MAINTENANCE_MUTATION.md`; the survivor lines run again: 74 mutants, 67 caught, only the 7 equivalent ones left), and hand lists during the build (58 mutants for `read_rows`, 57 caught; 60 for the model, all caught; 75 for the window, the dialog and `rows_fields`, 69 caught, the others equivalent or redundant; 7 changes of the guide test, all caught).

**New files:** none in the program (the anchor files in `changelog/` are not part of it)
**Changed modules:** `garmin/garmin_export_scan.py`, `app/popups/export_scan.py`, `app/popups/_export_scan_model.py`; `compiler/build_manifest.py` (the signature of `read_rows`); `tests/test_export_scan.py`, `tests/test_qt_app.py`; `version.py`; documentation (CHANGELOG, VERSION_HISTORY, ROADMAP, README, README_APP, README_EXPORT_SCAN, USER_GUIDE, REFERENCE_GARMIN, REFERENCE_GARMIN_EXPORT, REFERENCE_INVARIANTS, REFERENCE_GLOBAL, MAINTENANCE_GARMIN, MAINTENANCE_GLOBAL, MAINTENANCE_MUTATION, GLA_GUIDELINES, METRICS)
**Test result:** 8044 checks in 59 suites, all green (`docs/METRICS.md`; before 7977); `test_build_output.py` 898 passed (12 skipped: no built programs); all 278 `.py` files of `src/` compile under Python 3.11; `ruff` clean (`test_static`); Vulture 0 (80 through the whitelist); `build_dep_map` 3 new (2 exception handlers in `start_rows`, one file operation `exists()` in `read_rows`), 0 gone, 0 regressions — the two handlers answer with a fixed sentence and never with the text of an exception. Not run, because no module of the import, the archive or the core was changed: Netz 2. Not run: the built programs. In the real program the maintainer has looked at the rows with one field (table and graph); the field dialog and the stacked charts of several fields were not seen yet, and the real graph pages are only checked by hand (QtWebEngine does not start in the tool environment). Measured on the author's export (one account, one machine): reading the rows of up to 12 fields 0.01 to 0.15 s, 2,842 rows in the largest family.

## v1.7.7 — Export Scan

A new window, **Export Scan**, looks into your own Garmin account export (the ZIP or the unpacked folder) and shows which data it holds and how complete it is, as a table or a graph, down to one
field and one day of heart rate. It reads only: nothing is written to the archive, nothing is stored between runs, and the report files are written only when asked for. Everything that belongs to
it is removable (marker `EXPORT-SCAN v1.7.7`, removal list in the docstring of `garmin/garmin_export_scan.py` and in `MAINTENANCE_GARMIN.md`). No schema change, no new file format.

**What changed:**
- **Window "📂 Export Scan"** (Settings tab, Data Collection, next to "API Scan"; `app/panel_outputs.py` and `app/popups/export_scan.py`, not modal). Right: the tree of the export by topic (daily values, sleep & body, training & metrics, activities, account
  data, FIT files, not recognised, folders); the dot in front of a family says what the import does with it (read / kept only / not read). Left: the table or the graph of the chosen item (the heat map of a family
  by field and year, bars per year, the FIT files by type and year). Colours come from the active theme. The export is read in a thread; **Stop** ends a scan, what was counted is shown as incomplete.
- **`garmin/garmin_export_scan.py`** (leaf node, stdlib only): `scan()` counts the JSON files, the rows per year and, per field and year, how many rows are filled, 0, empty or absent; the 26 families
  are the ones the import reads (7) or only keeps (4) — its own tables, a test compares both — plus 15 of the export reference that it does not read. `scan_field()` gives one field by month (the detail), `read_values()` the numbers of one field by
  date (the values view), `read_windows()` the four wellness times of each day (the day view), `format_report()` / `write_report()` the text and JSON report (`export_scan_report.txt` / `.json` in `garmin_data/log`,
  replaced at every run). **Privacy:** the scan, the detail and the reports hold names and counts only; no file name and no value (the entries of a real export carry the account's e-mail address);
  `read_values()`, `read_windows()` and the day view are the only functions that return values or times, and the window keeps them in memory only, drops them on every way out and never writes them to the report,
  the log, the status line or a file. A test uses values found nowhere else and looks for them in every place a value could get to.
- **`garmin/garmin_export_scan_fit.py`**: counts the FIT files by type and year with the import's own walk and reader (`garmin_bulk_export_scanner`, `garmin_bulk_fit_reader`, one file of the same content counts once);
  `scan_fit(..., index=)` also hands the creation time of every monitoring file to the caller (memory only, not part of the result or the report).
- **`garmin/garmin_export_scan_day.py`**: the heart rate of one local day. A monitoring file starts at its creation time and holds at most 24 hours, so the files of a day are those created in
  `[start − 25 h, end)` (on the author's export: no file that touches a day was missed on any of 2,855 days); the samples go through `plan_days` and `SampleCollector` of the import, so duplicate seconds
  are resolved as the import resolves them (the file created first wins). Times are local, with the offset at the start of the day; a day whose boundaries are not known is not read (nothing is guessed).
  On the author's export one day took 0.3 to 2.8 s and equalled a full run of the import modules.
- **Field detail and values view** (`app/popups/_export_scan_model.py`, the window): a double-click on a cell of a family table opens the field by month or year (four states), the **Values** tab shows its
  numbers (table, statistics, over time, distribution; more than 20,000 points are thinned for the view, the statistics use all). The pages with Plotly run without a network (Content-Security-Policy), the text of
  the export in them is made safe twice, and the page of the values view holds no value (the values reach it by `glaRender` after it has loaded).
- **Units with their origin** (`app/popups/_export_scan_units.py`): a unit is shown only where there is evidence and says where it comes from — the last word of the field name (`...Seconds`, `...Meters`) or
  a module of GLA that treats the field as that unit (resting heart rate as bpm, steps, the FIT heart rate); everything else says "unit not documented". Nothing is converted.
- **Heart rate of one day** at the FIT node: date field, previous and next day with files, **Heart rate of the day**.
- **Guide and Help button:** `docs/README_EXPORT_SCAN.md` (new, in `info/` of the packages: `INFO_INCLUDE`) opens from the **Help** button of the window in the documentation viewer; a test compares the guide with
  the window (buttons, report files, groups, limits).
- **Tests and mutation:** three new suites and the Qt tests of the window (`TestExportScanModel`, `TestExportScanWindow`, 89 tests; the viewer is replaced by a stand-in view, because QtWebEngine does not start in the
  tool environment, so the real graph pages were looked at by the maintainer only in part). Mutation round with Cosmic Ray 8.7.0 over the three modules in `src/garmin/` (1884 mutants, 1626 caught, every survivor
  judged, 64 new checks, the rest equivalent: EQ-48 to EQ-55 in `MAINTENANCE_MUTATION.md`), and hand lists during the build for the window, the model, the units and the Help button.

**New files:** `garmin/garmin_export_scan.py`, `garmin/garmin_export_scan_fit.py`, `garmin/garmin_export_scan_day.py`, `app/popups/export_scan.py`, `app/popups/_export_scan_model.py`,
`app/popups/_export_scan_units.py`, `docs/README_EXPORT_SCAN.md`, `tests/test_export_scan.py`, `tests/test_export_scan_fit.py`, `tests/test_export_scan_day.py`
**Changed modules:** `app/panel_outputs.py` (the button, `_open_export_scan_window`); `compiler/build_manifest.py` (modules, signatures, `INFO_INCLUDE`), `run_tests.ps1`, `tests/conftest.py`, `tests/test_qt_app.py`
(the two classes); `version.py`; documentation (CHANGELOG, VERSION_HISTORY, ROADMAP, README, README_APP, USER_GUIDE, REFERENCE_GARMIN, REFERENCE_GARMIN_EXPORT, REFERENCE_INVARIANTS, REFERENCE_GLOBAL,
MAINTENANCE_GARMIN, MAINTENANCE_GLOBAL, MAINTENANCE_MUTATION, GLA_GUIDELINES, METRICS)
**Test result:** 7977 checks in 59 suites, all green (`docs/METRICS.md`; before 7573 in 56); `test_build_output.py` 897 passed (12 skipped: no built programs); all 278 `.py` files of `src/` compile under
Python 3.11; `ruff` clean; Vulture 0 (80 through the whitelist); `build_dep_map` 44 new (23 exception handlers, 21 file operations), 0 gone, 0 regressions — every new handler looked at: the workers of the window
answer with a fixed sentence and never with the text of an exception, an unreadable file or source is counted, a date outside the calendar is no date. Not run, because no module of the import, the archive or
the core was changed: Netz 2. Not run: the built programs; the Help button, the values view, the units and the day view in the real program (looked at by the maintainer: the window, the FIT table and graph,
the detail of a field with its graph). Measured on the author's export (one account, one machine): the JSON scan 0.7 s, the FIT scan 27 to 31 s for 34,869 files, reading the values of a field 0.01 to 0.4 s.

## v1.7.6.12 — Mutation Test of the New Modules

Tests only, no change in what the program does: no code of `garmin/`, `app/` or the other packages was changed. All modules added during v1.7.6.x (bulk store and bulk import,
export import and mirror, backups, container, silo check and repair, track migration and its snapshot, the repairs, the race-prediction catch-up) and the changed lines of the
core modules they touched went through a mutation test: small deliberate changes in the code (`<` to `<=`, `==` to `is`, a number, a `continue` to a `break`) that the tests have to notice.
What the tests did not notice got a new test; what no test can notice is recorded as an equivalent change with its reason. No new module, no schema change, no new file format.

**What changed:**
- **Mutation round with Cosmic Ray 8.7.0** over 32 modules: 9905 changes in stage 1 (each against the tests of its own module), 8343 caught (84.2 %), 1553 survived. Every survivor
  was then run against all other suites (stage 2) and judged one by one; the tests written for the gaps were run again on the changed lines until only equivalent changes were left.
  The tool and its start lists live outside the repository (maintainer tooling).
- **434 new checks in 26 existing test files** (`test_api`, `test_backup*`, `test_bulk_*`, `test_catchup_predictions`, `test_collector`, `test_container_mirror`, `test_garmin_import`, `test_import_mirror`,
  `test_migration_snapshot`, `test_normalizer`, `test_quality`, `test_repair_*`, `test_silo_*`, `test_track_migration`, `test_writer`), each in a section "mutation round v1.7.6.12".
  They pin what was only checked loosely before: progress and result lines and their numbers, the reasons a run stops, the boundaries of limits and counters, error and cleanup paths,
  the order in which entries are walked (a `break` against a `continue`), the exact text of the ZIP and file checks, counters of the device and field marks, and comparisons whose value comes
  from the environment at run time (a string that is not the program's own literal).
- **New `docs/MAINTENANCE_MUTATION.md`**: the tools, how a round runs, how to write a test that a change cannot pass by chance, the rounds, and the list of equivalent changes (EQ-01 to EQ-46;
  EQ-01 to EQ-15 from the earlier hand lists, EQ-16 to EQ-47 from this round), each named by module, function and change; and the section "Known findings that stay as they are" (F-21, F-22, F-25, F-27, F-28, F-29: pinned and left as they are by decision of 2026-11-09, so a later round does not
  report them a second time). Pointers in `MAINTENANCE_GLOBAL.md` and `GLA_GUIDELINES.md`.
- **Finding F-29** (register `AUDIT_FINDINGS_v1_7_6.md`, not fixed): the date check `_valid_date` exists in nine near-identical copies and, on Python 3.11 and later, lets the ISO week form (`2025-W35-3`) pass in seven of them,
  while two others refuse it. Not reachable in operation (day keys are made by the program); recommendation: leave it, and if it is ever touched, one shared strict helper.

**New files:** `docs/MAINTENANCE_MUTATION.md`
**Changed modules:** the 26 test files named above; `version.py`; documentation (CHANGELOG, VERSION_HISTORY, ROADMAP, README_APP, MAINTENANCE_GLOBAL, GLA_GUIDELINES, METRICS)
**Test result:** 7573 checks in 56 suites, all green (`docs/METRICS.md`; before 7139 in 56); all 269 `.py` files of `src/` compile under Python 3.11 (syntax; the new checks were run on 3.13);
`ruff` clean; Vulture 0 (100 through the whitelist as before); `doc_guard` A 310/310, B 161/162 (only the easter egg), C nothing claimed. Not run, because no code changed: `build_dep_map`, Netz 2, `test_build_output.py`.
**Mutation results:** every survivor is either caught by a test or listed as equivalent (EQ-16 to EQ-47). The last re-run, the mirror import (264 mutants on its changed lines), left 29 survivors: 7 were caught by new tests (a progress total that does not divide 100, the start of the numbering in three loops, the LPT device names), 22 are equivalent. Not covered: the mutants that only an input the program never produces can tell apart (listed as equivalent with the reason), the mirror import outside its changed lines,
and `garmin_extended_anaysis.py` (easter egg, no tests).

## v1.7.6.11.2 — Catch-up of Race Predictions

Days of the archive that hold no race prediction of their own date (the days the prediction repair of v1.7.6.10 cleaned of a copy of another day's
prediction, and days that were never fetched with their date) can now be filled from Garmin with a few range calls. A prediction a day already holds
is never overwritten. Everything that belongs to it is removable (marker `PREDICTION-CATCHUP v1.7.6.11.2`). No schema change, no new file format.

**What changed:**
- **New module `garmin/garmin_catchup_predictions.py`** (removable): `find_candidates()` (read-only, no API call) and `catch_up(client, dry_run, should_stop,
  quality_data)`. A candidate is a raw day with an entry in the quality log, no `race_predictions` field and not yet given up for that field; the archive must
  hold at least one day with a prediction of its own date as basis (an archive without one is not offered anything). Candidates are asked newest first in
  ranges of at most 365 days (`get_race_predictions(start, end, "daily")`, one call per range, from the oldest to the newest candidate of the range, so a gap
  costs nothing). The start of Garmin's history is found from the answers: an answer without any entry after a range that had entries ends the walk and marks the
  older days. A day with an entry of exactly its own date in the answer gets it: `fromCalendarDate` / `toCalendarDate` are set to the day (a range answer carries
  the bounds of the range there), label `medium`, `last_checked` today; it is written through `write_day()` and patched into the day's `source/` file when one
  exists. A candidate in an answered range without an entry is marked "asked, answered empty" (`field_backfill_attempts["race_predictions"]` raised to the give-up
  count 2) and not offered or asked again. A prediction a day already holds is never overwritten; when Garmin's value for a day with a prediction of its own date
  differs, the stored value stays and the day is only counted and logged by date. A failing call, an answer that is not a list, a stop or the rate limit mark nothing.
  The safety copy (`create_snapshot`: raw + quality log, only the log when nothing but marks is written) is made after the calls and before the first write;
  no checked copy, no write.
- **`garmin_quality.record_field_given_up(data, days, field, limit)`** (new, generic, `quality/_maint.py` + facade): raises the give-up counter of one field to `limit`,
  never lowers it, never creates an entry; the caller saves once.
- **Trigger:** popup "Race Predictions — Ask Garmin" (`PanelArchive._check_prediction_catchup`: the most days that can be filled and the number of requests; reads
  `raw/` and `quality_log.json`, asks Garmin nothing) → `sync.run_collector()` sets `GARMIN_PREDICTION_CATCHUP=1` after a Yes → `main()` reads and removes it in step 3j
  (before the login, so a failed or cancelled login cannot leave it behind for a later run in the same process) and runs the catch-up in step 5f (after the login and
  the bulk field backfill); `scheduler/daily_update.py` step 4f only warns with the number.
- **Tests:** new `tests/test_catchup_predictions.py` (70 checks) against a stand-in client that answers like the real API did in the probes of v1.7.6.10; additions in
  `test_quality.py` (`record_field_given_up`), `test_collector.py` (section 4u, "main prediction catch-up"), `test_qt_app.py` (`TestPredictionCatchupHooks`),
  `test_daily_update.py` (step 4f in the order).
- **Build of the download packages:** the second one is now due after v1.7.6.12 (the end of the v1.7.6.x line).

**New modules:** `garmin/garmin_catchup_predictions.py`, `tests/test_catchup_predictions.py`
**Changed modules:** `garmin/quality/_maint.py` and `garmin/garmin_quality.py` (`record_field_given_up`); `garmin/garmin_collector.py` (`_run_prediction_catchup`, steps 3j and 5f);
`app/panel_archive.py` (`_check_prediction_catchup`); `app/outputs/sync.py` (trigger); `scheduler/daily_update.py` (`_check_prediction_catchup`, step 4f);
`compiler/build_manifest.py`, `run_tests.ps1`, `tests/conftest.py` (registration); `version.py`; documentation (CHANGELOG, VERSION_HISTORY, ROADMAP, README_APP, USER_GUIDE, REFERENCE_GARMIN,
REFERENCE_GLOBAL, REFERENCE_INVARIANTS, MAINTENANCE_GARMIN, MAINTENANCE_GLOBAL, GLA_GUIDELINES, METRICS)
**Test result:** 7139 checks in 56 suites, all green (`docs/METRICS.md`; before 7038 in 55); `test_build_output.py` 859 passed (12 skipped: no built programs); all 269 `.py`
files of `src/` compile under Python 3.11; `ruff` clean; Vulture 0 (100 through the whitelist as before); `build_dep_map` 15 new (6 exception handlers, 9 file reads),
0 gone, 0 regressions; Netz 2 run `v176112_01` (`garmin_quality.py` and `garmin_collector.py` changed; all five scenario reports are identical to a run of the previous
code, the git clone at v1.7.6.11.1, on the same archive state apart from the path lines). Checked with 67 deliberate faults in a copy of the code: 66 caught, one equivalent
(`limit < 1` against `limit < 0` in `record_field_given_up`). Not run: the catch-up against Garmin and on the real archive (needs a login), the new suite under Python 3.11 (that
interpreter has no `garminconnect`; syntax only), the built programs.

## v1.7.6.11.1 — Foreign Input: Path Check and Import Robustness

Two of the things the property tests of v1.7.6.11 found are changed (F-23 and F-24); the tests that pinned today's behaviour became tests of the new rule.
Nothing else changes: no schema, no file format, no new module.

**What changed:**
- **The path check of the mirror import also refuses Windows device names** (`garmin_import_mirror._safe_container_path`, F-23). A path of the container
  is refused when one of its segments names a device — `CON`, `PRN`, `AUX`, `NUL`, `CONIN$`, `CONOUT$`, `COM1` to `COM9` and `LPT1` to `LPT9` (also with the
  superscript digits `¹ ² ³`) — in any case, with any extension and with trailing blanks or dots (`nul.txt`, `COM1.json`, `NUL.`). Before, such a path was
  accepted, and where the path is a write destination (the context section) the data would have gone to the device and the import would have counted the file as copied.
  The check applies on every platform, not only on Windows, so the answer does not depend on the system that runs the import. A refused path acts like a way
  up (Fall 1, v1.7.4.3): the whole import stops before anything is written, in the run and in the preview; the error text is now
  `rejected container path (escapes base_dir or names a device): <path>`. A name that only resembles a device (`NULL`, `COM10`, `console.json`) is accepted.
- **A field of the wrong type in an export file no longer ends the import at that day** (`garmin_import.parse_day`, F-24). The four sleep seconds (deep, light, REM,
  awake) that are no number, an `allDayStress` that is no object, an aggregator list that is no list and a first aggregate that is no object count as empty
  (`None`, no stress block), as `_meters_to_floors` already treated its input. The day is kept with its other values and the import goes on with the next
  day. Only `int` and `float` are numbers: `"3600"` as text and `true` are not. The total sleep is the sum of the numbers that are there (none: empty).
  One warning line per day names the fields (`parse_day: <day>: wrong type counted as empty: sleep.deepSleepSeconds, allDayStress`) — never a value; there is no
  counter in the import summary.

**Tests:**
- `tests/test_prop_rules.py` (34 → 46): the two pins of the findings 3 and 4 are replaced by a section of rule tests — device names refused, look-alikes accepted, way up
  and absolute path still refused, both container analyses stop with the path error; wrong types as empty (text, list, bool, object), the total, the stress cases, the
  log line (one per day, field names, no value, none for a clean day) and the walk over three days with a bad one in the middle (all three are yielded). The properties
  of `parse_day` (sleep seconds of any JSON shape, `allDayStress` of any shape) and of the path guard (now with device names) and the import of whole files of any shape
  (no longer kept away from the two fields) were widened.
- `tests/test_import_mirror.py` (175 → 184): a device name in the context or in the source section stops the whole import, in the run and in the preview, and the valid
  day of the same container is not imported.

**Changed modules:**
- `garmin/garmin_import_mirror.py` — `_RESERVED_DEVICE_NAMES`, `_is_reserved_name()`, `_safe_container_path()`, the two error texts
- `garmin/garmin_import.py` — `parse_day()`, `_seconds()`, `_is_number()`, `_total_sleep()`, `_SLEEP_SECONDS`
- `tests/test_prop_rules.py`, `tests/test_import_mirror.py`; `version.py` — 1.7.6.11.1; `docs/` — `ROADMAP.md`, `REFERENCE_GARMIN.md`, `REFERENCE_INVARIANTS.md`,
  `MAINTENANCE_GLOBAL.md`, `MAINTENANCE_GARMIN.md`, `README_APP.md`, `VERSION_HISTORY.md`, `METRICS.md`

**Test result:** all suites green, 7038 checks in 55 files; all 267 `.py` files of `src/` compile on Python 3.11; `ruff` clean, Vulture 0, `build_dep_map` 0 new / 0 gone / 0 regression.
Netz 2: `garmin_import.py` and `garmin_import_mirror.py` changed (the scenario `run_netz2_bulk_import.py` was run, the report differs from the last one only in dates).
**Deliberate faults:** 33 changes to the new code in a copy of it: the first round caught 26; the survivors led to sharper tests (the helper `_total_sleep` had no test of its own, the log line did not check the names of the aggregator list and of the first aggregate) and two anchors that missed in the copy (the digit sets of the device names) were corrected and run; 31 are caught, two are equivalent (the total of the raw sleep entry gives the same result because `_total_sleep` leaves out what is no number itself; a blank in front of a device name is refused as well, which is only more cautious).

**Not covered:** the real archive and the app were not run (the change reads only export files and container paths); a wrong type in the entries that are not objects
themselves (the loader already skips those) and in the other fields of `parse_day` (they are passed on as delivered, as before) is not judged here; the built programs (T2/T3).

## v1.7.6.11 — Property Tests and Fuzzing of the New Modules

Tests only, no change in what the program does. The decision rules of the modules added during v1.7.6.x (bulk store, export
import, backups, the prediction repair) are now also tested with generated inputs instead of hand-picked examples, and the two parsers
that read foreign bytes (the FIT reader and the export scanner) are fuzzed with changed copies of valid files. The generated
inputs found eight things; each is pinned by a fixed test as it behaves today, none was changed (the decision per finding is the maintainer's).

**What changed:**
- **Property tests** (`hypothesis`, a new development dependency; `tests/prop_support.py` holds the shared setup): the examples are derived
  from the test (`derandomize`), there is no random seed, no database of examples and no `.hypothesis` folder in the source tree (the caches of the library go to a temp folder
  that is removed at exit), 50 examples per property (to look further:
  `GLA_PROP_EXAMPLES=2000 GLA_PROP_RANDOM=1 python tests/test_prop_rules.py`, not part of the suite).
  - `test_prop_bulk_store.py` — a day and an aggregates file are replaced only by a fuller one (over any sequence of writes the stored set of
    source files never shrinks, a refused write leaves not one byte), the comparison rule against an oracle written as set algebra, the
    writers never raise and leave only valid files, files of another archive are taken over by the same rules or refused, container names
    (round trip, nothing outside the store), originals under the hash of their bytes only.
  - `test_prop_bulk_normalizer.py` — the day boundaries tile exactly, a day with proof on both boundaries is exact, `day_for` is the inverse of
    the plan, 16-bit timestamps are completed to the nearest value, the result of a run does not depend on the order of the files, the sample
    of the smaller rank wins a duplicate second, the counters add up.
  - `test_prop_rules.py` — the resolved summary (API first, the export fills only what is empty, `0` and `False` are values, no input changed),
    `merge_field`, a worse quality label never over a better one (upsert and mirror delta), the markers of repairs and imports touch only their
    own keys and keep the log checksum, a race prediction stays only on its own day, `detect_kind` and `parse_day`, the path guard of the mirror
    import, the plan of the prediction repair (nothing placeable is lost, a day with its own prediction is never touched, a second run finds nothing).
  - `test_prop_backup.py` — month folder into monthly ZIP: the folder copy wins, other entries stay, the current month is not touched, a damaged
    ZIP is left alone, `force_filenames` changes no result, the copy of a day after `backup_file` is the bytes of the source.
- **Fuzzing** (`test_fuzz_parsers.py`, seeds built by `tests/fit_builder.py` with its own CRC): the FIT reader ends in a file or in one of its four
  declared errors for every changed, cut, extended or sealed-again file; the scanner never raises, counts what it skips, and its counters add up.
- **Findings, pinned as they are:** (1) `plan_days()` raises `ValueError` for an empty string as first or last day when no window exists (production passes no
  days); (2) the neighbour rule gives a run of boundaries without proof the offset both neighbours agree on, also when the offset differed in between
  (the days are marked `neighbours`); (3) the path guard of the mirror import accepts Windows device names (`NUL`, `CON`, ...); (4) `parse_day()` raises for
  sleep seconds or `allDayStress` of the wrong type, which ends the import at that day; (5) `normalize(source="bulk")` changes the dict it is given;
  (6) `REFERENCE_INVARIANTS.md` named a local `_QUALITY_RANK` copy in the mirror import that does not exist (the text is corrected);
  (7) the consolidation of a month folder also deletes files that do not match the backup pattern; (8) an inner ZIP of the export is copied to a temporary
  file whatever its size.

**New modules:**
- `tests/prop_support.py`, `tests/test_prop_bulk_store.py`, `tests/test_prop_bulk_normalizer.py`, `tests/test_prop_rules.py`,
  `tests/test_prop_backup.py`, `tests/test_fuzz_parsers.py`

**Changed modules:**
- `run_tests.ps1`, `tests/conftest.py`, `requirements.txt` (`hypothesis>=6,<7`)
- `docs/` — `REFERENCE_INVARIANTS.md` (the mirror import reads `garmin_quality.QUALITY_RANK`), `MAINTENANCE_GLOBAL.md`, `GLA_GUIDELINES.md`, `README.md`,
  `README_APP.md`, `ROADMAP.md`, `VERSION_HISTORY.md`, `METRICS.md`
- `version.py` — 1.7.6.11

**Test result:** all suites green, 7017 checks in 55 files (the five new suites: 95 checks, about 35 s of the 3 min 19 s of the whole run); all 267
`.py` files of `src/` compile on Python 3.11 and the five suites run on 3.11 and 3.13; `ruff` clean, Vulture 0. 74 deliberate faults in the tested
modules were caught by the tests but one (mutations on a copy): the first round caught 54 of 67, the 13 that survived led to sharper tests (the data
did not reach the code, empty folders were never built, a rule was not stated); the one left is the extra exception types around opening a ZIP, which a changed byte cannot
provoke.

**Not covered:** no new rule is tested for the other repairs (devices, resting heart rate, track migration), the bulk rebuild, the migration safety copy
and the parser of the mirror container; no real export file was used as a seed (the seeds are synthetic); the built programs (T2/T3).

## v1.7.6.10 — Race Predictions on Their Own Day

Garmin answers the request for the race predictions with the current prediction, dated with the day of the request — not the
day the app asked about. Until now the app filed that answer under the day it was fetching, so almost every day of the archive
carried a prediction that belongs to another day (on the maintainer's archive: 2,874 days carried copies of 128 predictions, none
of them dated as the day itself). From this version the app asks for the prediction of each day with the day itself, a prediction is kept only under its own date,
a removable repair puts the stored ones on the right day, and the export becomes the source for the days it covers.

**What changed:**
- **Fetch** (`garmin_api.fetch_raw()`): `get_race_predictions(day, day, "daily")` instead of the call without arguments (which answers
  with the current prediction, dated with the day of the call). The answer is a list; the entry whose `calendarDate` is the day becomes
  the field (`_prediction_of_day()`, a dict as before), no entry means no field and no failed endpoint. Tried on the maintainer's account:
  one day and a range of 11 days give one entry per day, equal to the export's latest entry of that date and to the archive's copy dated
  that day; a day in 2024 gives an empty list. `own_day_prediction()` now lives in `garmin_normalizer` and is applied by `normalize(..., source="api")`
  (after `source/` was written): the net under the fetch for a dict answer of another day or without a `calendarDate`, and the rule for
  every day that is rebuilt from an API-shaped dict — the silo repair (#3) and the track migration rebuild days from old `source/` files
  that may hold a misdated prediction. A dict without a usable `date` is left alone, the import side is not touched. Garmin's own date
  is taken as it is (on the measured account it is the local date of the computation, checked against the UTC time stamps of the
  export), no time-zone arithmetic.
- **Rating** (`quality/_assess.py`): `fields["race_predictions"]` is `medium` only for a prediction of the day's own date, `failed`
  otherwise (before: `medium` for any filled dict).
- **Repair** (`garmin_repair_predictions`, marker `PREDICTION-REPAIR v1.7.6.10`, removal list in the module and in
  `MAINTENANCE_GARMIN.md`): `find_candidates()` (read-only) reads the field of every raw day; a prediction dated D' on another day goes to
  the raw day D' (unchanged) when that day exists and has no prediction of its own date, the misdated copies are removed. Untouched and
  reported: copies of one date that differ, a prediction of a day without a raw file, a field without a usable date; an untouched
  carrier that is itself the target of another prediction is listed as replaced. `repair_predictions()` makes a checked safety copy of
  `raw/` and the quality log first (none, no write), writes each day through `write_day()` (re-checking that it still needs it), sets
  the field label and `last_checked` of the changed days and saves the log once. A second run finds nothing.
- **Trigger**: the popup "Race Predictions — Backup Required" (`PanelArchive._check_prediction_repair`); after a Yes
  `sync.run_collector()` sets `GARMIN_PREDICTION_REPAIR=1`, which `main()` removes with `os.environ.pop()` and reads in step 3i, before
  the login. `daily_update.py` step 4e only warns.
- **Export as source** (`garmin_import`, `garmin_bulk_json_import`): `RunRacePredictions` is read; of several entries of one date the
  latest `timestamp` wins; the day carries the four times under the field names of the API's answer with the date of the day, no
  account or device identifier. The entry is part of the proof of origin, so days that gain a prediction count as changed at the next
  import; the original is kept in `bulk/source`. `detect_kind()` knows the file by content (the rebuild from the kept originals
  reads it).
- **Owner function** `garmin_quality.record_field_labels()` — sets the label of one field on given days, nothing else.

**New modules:**
- `garmin/garmin_repair_predictions.py`, `tests/test_repair_predictions.py`

**Changed modules:**
- `garmin/garmin_api.py` — the call with the day, `_prediction_of_day`; `garmin/garmin_normalizer.py` — `own_day_prediction`, applied by
  `_normalize_api`; `garmin/garmin_collector.py` — `_run_prediction_repair`, step 3i
- `garmin/quality/_assess.py`, `garmin/quality/_maint.py`, `garmin/garmin_quality.py` — label rule, `record_field_labels`
- `garmin/garmin_import.py`, `garmin/garmin_bulk_json_import.py` — the export's race predictions
- `app/panel_archive.py`, `app/outputs/sync.py`, `scheduler/daily_update.py`
- `compiler/build_manifest.py`, `run_tests.ps1`, `tests/conftest.py`
- `tests/` — `test_collector.py`, `test_quality.py`, `test_garmin_import.py`, `test_bulk_json_import.py`, `test_daily_update.py`,
  `test_qt_app.py`, `test_silo_repair.py`, `test_track_migration.py` (the field label cases, the new kind, the new hooks; a `with` of 21 managers in `test_daily_update.py` refused by
  Python 3.11 replaced by `patch.multiple`)
- `docs/` — `REFERENCE_GARMIN.md`, `REFERENCE_GARMIN_EXPORT.md`, `REFERENCE_GLOBAL.md`, `REFERENCE_INVARIANTS.md`,
  `MAINTENANCE_GARMIN.md`, `MAINTENANCE_GLOBAL.md`, `GLA_GUIDELINES.md`, `USER_GUIDE.txt`, `README_APP.md`, `ROADMAP.md`,
  `VERSION_HISTORY.md`, `METRICS.md`
- `version.py` — 1.7.6.10

**Test result:** all suites green, 6922 checks in 50 files; `test_build_output.py` 853 passed (12 skipped); all 261 `.py` files of `src/` compile
on Python 3.11; `ruff` clean, Vulture 0. 56 deliberate faults in the new code were caught by the tests (the mutations ran on a copy;
one survived the first round and got a sharper test).

**Verified:** the call with the day on the maintainer's account (6 read-only requests: one day in the export's time, one in 2024, the last
archive day, a range of 11 days daily and monthly; the answers were compared with the export and the archive); on a copy of the maintainer's real archive (`raw/`, `summary/`, `bulk/aggregates`, the quality log; nothing written to
the real archive): 2,874 raw days carried a prediction, 128 different ones; preview and run give 127 days that get the prediction of
their own date and 2,747 days that lose a copy, one prediction for a day without a raw file stays only in `source/` and the safety
copy (reported as replaced); all other content of every day, all summaries and every other key of the quality log are unchanged
(only the label of `race_predictions` and `last_checked`), a second run changes nothing, the way back restores every raw day byte for
byte. Netz 2: the scenarios of the changed core modules (`garmin_quality`, `garmin_collector`, `garmin_import`) report as before.

**Not covered:** no run on the real archive and in the app (popup and log not looked at); the built programs (T2/T3); the days that lose a
copy in the repair stay without a prediction until they are fetched again with their day (one range call of the library, up to 366 days,
could fill them; not built, and the API's first day of history is not measured: a day in 2024 is empty); the export import of the new
file was not run on the real archive.

## v1.7.6.9 — Device Repair

Days that come from a Garmin export have no device in the quality log and show up as "unknown" in the device table.
The FIT files of the export that the app keeps name the watch that recorded each day; a removable repair now reads the
device from there. It asks first, makes a safety copy of the quality log, and changes nothing but the devices of days
that have none. Devices can also be named by their number in the app.

**What changed:**
- **Repair** (`garmin_repair_devices`, marker `DEVICE-REPAIR v1.7.6.9`, removal list in the module and in
  `MAINTENANCE_GARMIN.md`): a day file in `bulk/raw` lists in `source_files` the SHA-256 of every FIT file of the day;
  the serial number in the first `file_id` message of each original (`parse_fit(data, wanted={0})`, field 3) is the
  recording device. `find_candidates()` (read-only) sorts the entries without a `device_id` into `one` (every original
  readable, exactly one serial), `two`, `no_file` and `incomplete`; only `one` is repaired. An existing id is never
  overwritten; a name that is not a SHA-256 is never followed. `repair_devices()` makes a checked safety copy first (none,
  no write), then sets `device_id` (text), `device_name` `""` and `device_source` `export_fit` on the run's own quality log
  under one `QUALITY_LOCK` hold, saves once and rewrites `device_table.json`. A second run finds nothing.
- **Trigger**: the popup "Device Assignment — Backup Required" (`PanelArchive._check_device_repair`) shows the days per
  device and the days that stay unknown; after a Yes `sync.run_collector()` sets `GARMIN_DEVICE_REPAIR=1`, which `main()`
  removes with `os.environ.pop()` and reads in step 3h, before the login. `daily_update.py` step 4d only warns.
- **`device_source` belongs to its `device_id`** (`garmin_quality`): `_upsert_quality()` / `record_attempt()` replace or
  remove the key whenever they write a `device_id` (an id from the account's own data has no source); the mirror import
  passes the key on. New owner functions `record_device_from_files()` (never overwrites, drops the name of the
  unknown group, leaves `last_checked` and the checksum alone) and `set_device_name()`.
- **Backup by change list** (`garmin_migration_snapshot`): `create_snapshot(stores=…)`; `("quality_log",)` writes
  `quality_log_YYYY-MM-DD_HHMMSS.zip` with the log only. The way back of such a ZIP puts the entries of its days back.
- **Naming by id** (P5a.4): a double-click on a device row that shows a number opens the name dialog
  (`PanelArchive._archive_rename_device_by_id`, `controller.rename_device`); only the name is set, for all days of that
  device. The "unknown" row keeps its dialog.

**New modules:**
- `garmin/garmin_repair_devices.py`, `tests/test_repair_devices.py`

**Changed modules:**
- `garmin/quality/_maint.py`, `garmin/garmin_quality.py` — `device_source` rule, `record_device_from_files`, `set_device_name`
- `garmin/garmin_import_mirror.py` — passes `device_source` on
- `garmin/garmin_migration_snapshot.py` — `stores=`, `quality_log_*.zip`, way back of a log-only copy
- `garmin/garmin_collector.py` — `_run_device_repair`, step 3h
- `app/panel_archive.py`, `app/outputs/sync.py`, `app/garmin_app_controller.py`, `scheduler/daily_update.py`
- `compiler/build_manifest.py`, `run_tests.ps1`, `tests/conftest.py`
- `tests/` — `test_collector.py`, `test_daily_update.py`, `test_qt_app.py`, `test_migration_snapshot.py` (a fixed date that was
  today's date on 2026-10-30 replaced by a past one)
- `docs/` — `REFERENCE_GARMIN.md`, `REFERENCE_GLOBAL.md`, `REFERENCE_INVARIANTS.md`, `MAINTENANCE_GARMIN.md`,
  `MAINTENANCE_GLOBAL.md`, `GLA_GUIDELINES.md`, `USER_GUIDE.txt`, `README_APP.md`, `ROADMAP.md`, `VERSION_HISTORY.md`,
  `METRICS.md`
- `version.py` — 1.7.6.9

**Test result:** all suites green, 6779 checks in 49 files; `test_build_output.py` 846 passed (12 skipped); all 259 source
files compile on Python 3.11. 30 deliberate faults in the new code were caught by the tests (the mutations ran on a copy;
three survived the first round and got sharper test data).

**Verified:** on a copy of the maintainer's real archive (quality log, `bulk/raw`, `bulk/source`; nothing written to the real
archive): 1,293 entries without a device; preview and run give 1,271 days with one device (547, 515, 191, 11 and 7 days for the
five serials found), 3 days with two devices and 19 days without a bulk day file stay unknown; only `device_id` and
`device_source` of exactly those 1,271 entries changed, the safety copy holds the state before byte for byte, a second run
changes nothing, the way back restores every entry. The first scan reads about 7,500 FIT files (8 s without load, 60 s while
the whole test suite ran in parallel); a scan of the days that stayed unknown takes 0.1 s.

**Not covered:** no run on the real archive and in the app (popup, dialog and log not looked at); the built programs (T2/T3)
were not tried; the result (serial number = account device id) comes from one account; no name is known for two of the five
devices; `device_source` is not read by dashboards, export or the MCP.

## v1.7.6.8 — Source Comparison in the Import Summary

When a Garmin export is imported (or previewed), the log now compares every day of the
export with the same day of the API archive in `raw/` and says, per field, how many days
agree. Nothing is overwritten and nothing is stored: the numbers are lines of the import
summary, not an entry of the quality log and not a file.

**What changed:**
- **Comparison** (`garmin_bulk_json_import`): the table `COMPARE_FIELDS` names the seven
  fields both sources deliver: steps, resting heart rate, minimum and maximum heart rate,
  stress average, sleep duration (sum of deep, light and REM seconds) and floors, each with
  its path in the export day, its path in the API day and a tolerance (sleep 60 s, floors 1,
  the others 0). The pure function `compare_day()` gives per field `equal`, `added` (the API
  day has no value, the export has one) or `differ`; a field the export has no value for
  does not count. 0 is a value, a boolean is no number, a list of numbers counts with its
  maximum. The paths differ between the sources (the stress average is `averageStressLevel`
  in the export and `avgStressLevel` in the API day; the heart-rate extremes of an API day
  are in `user_summary`) and were measured on an archive, not taken from memory.
- **Where it is counted**: in the day loop of `_work`, for every day of the export, also for
  a day the import rejects, after the stop check and before `store_day()` (the rebuild
  shares `store_day()` and has no API day to compare with). Preview and import give the same
  numbers, a rerun gives the same numbers. Days with no API file (or one that cannot be
  read) are counted apart and not compared. Without a read function the import runs as
  before (`summary["comparison"]` is `None`).
- **Output** (`format_summary`, `comparison_lines`): one header line and one line per field
  with the counts and the first three differing days in date order (`, …` if there are more).
  Counts and dates only.
- **Reading `raw/`** (`garmin_collector._raw_for_comparison`): the read function is handed to
  `run_aggregates_import(…, read_raw=…)` from outside, so the module gets no new import and
  does not read `raw/` itself. The wrapper looks for the file first, because
  `garmin_writer.read_raw()` warns on every missing file and an export reaches further back
  than the API archive.

**Changed modules:**
- `garmin/garmin_bulk_json_import.py` — `COMPARE_FIELDS`, `compare_day`, `empty_comparison`,
  `_compare_into`, `comparison_lines`, `run_aggregates_import(…, read_raw=None)`, `_work`,
  `empty_summary` (key `comparison`), `format_summary`
- `garmin/garmin_collector.py` — `_raw_for_comparison`, the call of the json phase
- `compiler/build_manifest.py` — three signatures
- `tests/` — `test_bulk_json_import.py`, `test_collector.py`, `test_build_output.py`
- `docs/` — `REFERENCE_GARMIN.md`, `REFERENCE_GARMIN_EXPORT.md`, `REFERENCE_INVARIANTS.md`,
  `REFERENCE_GLOBAL.md`, `MAINTENANCE_GARMIN.md`, `MAINTENANCE_GLOBAL.md`,
  `GLA_GUIDELINES.md`, `USER_GUIDE.txt`, `README_APP.md`, `ROADMAP.md`,
  `VERSION_HISTORY.md`, `METRICS.md`
- `version.py` — 1.7.6.8

**Test result:** all suites green, 6685 checks in 48 files; all 257 source files compile on
Python 3.11. 29 deliberate faults in the new code were caught by the tests (the mutations
ran on a copy).

**Verified:** on the maintainer's export (one ZIP, read only) against a copy of the real
`raw/` days (nothing written to the real archive): 2,842 days compared, none without an API
file. Per field at most two days differ (steps 1, maximum heart rate 1, stress average 1,
floors 2; the day the export was made is among them), sleep: 2,047 equal, 3 added by the
export, 0 differing. The preview took 26 s in all, most of it reading the 2,842 files of
`raw/` (264 MB).

**Not covered:** no run on the real archive and in the app (dialog and log not looked at);
the built programs (T2/T3) were not tried; the field table and the tolerances come from one
account (the expected sleep differences of 60 s and `OFF_WRIST` did not occur in it); a field
the export has empty and the API has filled is not counted (it is no case of "equal, added,
differing"); the comparison does not run in the rebuild, the sync or the timer.

## v1.7.6.7 — More Export File Types and Import Inventory

The import of a Garmin export reads two more kinds of JSON file, keeps four further
families unchanged as originals, and ends with a list of what the export held and what
it did not know. Nothing is rewritten that was imported before: the days that gain a new
entry are updated by the next import, all others stay as they are. Nothing reads the new
sections yet (the broker fields are a separate step).

**What changed:**
- **Two new kinds** (`garmin_import`): `healthStatusData` (one entry per day) and
  `AbnormalHrEvents` (several per day). `parse_day()` adds the optional sections
  `health_status` (the entry as delivered) and `alert_events` (a list, in the order of the
  time of the event, an identical entry from an overlapping file only once). A day without
  such an entry has neither section. The date is the entry's `calendarDate`. Both kinds
  are part of the proof of origin of a day (`entry_hashes`): a day that gains an entry is
  an `update`, the others stay `unchanged`; `AGG_SCHEMA_VERSION` stays 2. `detect_kind()`
  knows both (a `metrics` list with `outliersCount`; `abnormalHrEventGMT`), so the rebuild
  from the kept originals brings them back.
- **Table with a mode** (`_KINDS`): each kind of file says how the entries of one date are
  kept (`single`, `latest`, `wrapped`, `list`) instead of the code asking for the name of
  the kind. A comparison of the old and the new code on 400 generated exports gave no
  difference.
- **Families kept as originals** (`_SAVED_FAMILIES`): `gear`, `personalRecord`, `courses`
  and the zone files are read so that the bulk store keeps their original (byte for byte,
  by hash, backed up and mirrored like the others); nothing is taken from them. Only a name
  that matches is kept; a file of an unknown family is not.
- **Size limit**: a JSON file over 64 MB (`MAX_JSON_BYTES`) is not read, not hashed and not
  kept; it is counted and warned about without its name. The largest file of an export is
  below 1 MB.
- **Inventory** (`garmin_import.build_inventory`, `garmin_bulk_json_import.inventory_lines`):
  the result of the import and of the preview lists one line per known kind (read or kept
  only, number of files), one line for the JSON files of no known kind with the number of
  folders and their names, and, if any, the files that could not be read or were over the
  limit. Counts and folders only; no file name (the names carry the e-mail address of the
  account) and a folder with an `@` is shown as `<hidden>`. Preview and import show the
  same lines.
- **Rebuild** (`garmin_bulk_rebuild`): a kept original of no known kind (the kept
  families have no content rule) is counted in the result line and no longer warned about
  one by one.
- **Pinned, not changed**: a day that has nothing but a health status (no daily values, no
  sleep) is rejected for too little data like a day with sleep only; its original stays in
  `bulk/source`.

**Changed modules:**
- `garmin/garmin_import.py` — `_KINDS` with mode, `health_status`, `alert_events`,
  `_SAVED_FAMILIES`, `build_inventory`, `MAX_JSON_BYTES`, `detect_kind`, `parse_day`
- `garmin/garmin_bulk_json_import.py` — `entry_hashes`, `inventory` in the summary,
  `inventory_lines`, `format_summary`
- `garmin/garmin_bulk_rebuild.py` — unknown originals counted quietly
- `compiler/build_manifest.py` — two signatures
- `tests/` — `test_garmin_import.py`, `test_bulk_json_import.py`, `test_bulk_rebuild.py`,
  `test_build_output.py`
- `docs/` — `REFERENCE_GARMIN.md`, `REFERENCE_GARMIN_EXPORT.md`, `REFERENCE_INVARIANTS.md`,
  `REFERENCE_GLOBAL.md`, `MAINTENANCE_GARMIN.md`, `MAINTENANCE_GLOBAL.md`,
  `GLA_GUIDELINES.md`, `USER_GUIDE.txt`, `README_APP.md`, `ROADMAP.md`,
  `VERSION_HISTORY.md`, `METRICS.md`
- `version.py` — 1.7.6.7

**Test result:** all suites green, 6644 checks in 48 files (`test_build_output.py`: 836
passed, 12 skipped); all 257 source files compile on Python 3.11. 24 deliberate faults in
the new code were caught by the tests (the mutations ran on a copy).

**Verified:** on the maintainer's export (one ZIP, read only, nothing written): 391 health
status entries on 391 days and 6 pulse alert events on 6 days; five metric types (HRV, HR,
SPO2, SKIN_TEMP_C, RESPIRATION), `value` missing in 397 of 1,955 metrics. The ZIP holds no
`gear`, `personalRecord` or `courses` file (it is one part of a multi-part export), so the
name patterns of those three families are tested on synthetic names only.

**Not covered:** no import of the new kinds on the real archive (preview first; expected
update on the days that have daily values); the dialog and the log were not looked at in the
app; the built programs (T2/T3) were not tried; the name patterns of `gear`, `personalRecord`
and `courses` were not seen on real files (a name that does not match shows up as "not
recognised", it is not lost silently); the broker does not read `health_status` and
`alert_events`; the old `run_import` path would also receive the new sections (it has no
caller outside the tests).

## v1.7.6.6 — Alerts and Training in the Daily Summary

The daily summary (`summary/`) gets a new section `alerts`, and the section `training`,
which was empty on every day of a real archive, is filled. Both come with one rise of the
summary schema (4 to 5). Nothing new is fetched: the values were already in `raw/`. The
existing schema migration brings the days to schema 5 (backup first), in the app or, with
"Migrate data in Daily Sync" on, in the daily sync.

**What changed:**
- **`training` is filled** (`garmin_normalizer.summarize`): the API day holds
  `training_readiness` and `max_metrics` as lists of objects and the training status under
  `mostRecentTrainingStatus.latestTrainingStatusData.<device id>`; `summarize()` read dicts
  under other keys. Now the readiness comes from the entry with the latest `timestamp` (the
  dict form of the export values is read as well), `training_status` is the text for the
  status number through a small table of the observed numbers (0 `NO_STATUS`, 1
  `DETRAINING`, 3 `OVERREACHING`, 4 `MAINTAINING`, 5 `RECOVERY`, 7 `PRODUCTIVE`; a number
  outside the table gets no text), the new field `training_status_code` is the number as
  delivered, and `vo2max` and `fitness_age` come from `max_metrics`. Where several entries
  compete (readiness entries, device entries, `max_metrics` elements) the one with the
  latest `timestamp` wins whatever the order of the list (helpers `_latest_entry`,
  `_pick_entry`, `_pick_metrics`; the same rule as `garmin_import._later_entry_wins`, kept
  apart because that module is a Netz-2 core module and reads ISO text only). The older
  dict forms and keys still work. `training_load_7d` is unchanged (its source key is not what
  the API delivers).
- **New section `alerts`**: `hr_alert_count`, `breathing_disruption`, `acwr_status` (of the
  same device entry as the training status), `body_battery_level` and
  `body_battery_level_end_of_day` (the evening event and the end-of-day event), and
  `stress_qualifier`. `user_summary` first, `stats` second; texts as delivered (`NONE` and
  `UNKNOWN` are values), a value of another type is `None`. The Garmin export carries none of
  these fields, so a day without an API day has them all `None`.
- **Schema 5**: `CURRENT_SCHEMA_VERSION` 4 to 5. Nothing else in the migration changed; an
  end-to-end test (`test_collector.py`) brings four days with summaries of the previous
  schema (raw only, raw plus export, raw with an empty readiness list plus export, export
  only) to the new content and shows that a second run changes nothing.
- **Broker fields**: the six `alerts` fields are registered in
  `garmin_health_map._FIELD_MAP` and `mcp_field_registry.FIELD_UNITS` (`count` / `text`),
  baseline fields without a capability gate. `training_status_code` is deliberately not a
  broker field (a status number has no order; a baseline or anomaly flag over it would mean
  nothing). The five text fields are left out of the daily dropdowns of the Explorer and the
  Custom Dashboard (`_EXCLUDE_FROM_DAILY`; a test keeps the two copies equal).
- **MCP cache after a schema change (finding F-15, solved)**: the SQLite cache re-reads a
  health day only when the quality log's `last_checked` changed, and the migration
  rewrites `summary/` without touching it, so cached days kept their old values.
  `mcp_update._reconcile_summary_schema()` (new, called in `sync_all()` after the field
  registry check) asks the new internal metadata kind `summary_schema_state`
  (`metadata_map.get_summary_schema_state`, registered in `gateway_map`, not offered to the
  LLM) which schema numbers the summaries carry. When all readable summaries carry one and
  the same number and it is not the one noted at the last sync (row `summary_schema` in
  `mcp_snapshots`; nothing noted counts as unknown), it calls `reset_health_sync_state()` and
  notes the number. Different numbers (migration due or running) or no summary: the cache
  waits. Damaged summaries are left out. A failure is a warning, the number is then not
  noted. Works for any later schema number without a change in the code. The result of
  `sync_all()` carries `summary_schema_reset`. A read of all 2,870 summaries takes about
  0.4 s.
- **Finding F-16 pinned, not fixed**: a damaged summary file is not repaired by the
  migration (`read_summary()` returns `{}`, the loop skips the day as "no summary file")
  and not found by the silo check (it compares file names). `test_collector.py` pins the
  current behaviour.

**Changed modules:**
- `garmin/garmin_normalizer.py` — `training`, `alerts`, helpers, `CURRENT_SCHEMA_VERSION` 5
- `maps/garmin_health_map.py`, `clients/mcp_field_registry.py` — the six `alerts` fields and
  units
- `maps/metadata_map.py`, `maps/gateway_map.py` — `get_summary_schema_state()`, kind
  `summary_schema_state`
- `clients/mcp_update.py` — `_reconcile_summary_schema()`, `sync_all()`
- `dashboards/custom_dash_builder.py`, `dashboards/explorer_garmin-context_html_dash.py` —
  `_EXCLUDE_FROM_DAILY`
- `tests/` — `test_normalizer.py`, `test_collector.py`, `test_broker.py`, `test_mcp.py`,
  `test_dashboard.py`
- `docs/` — `REFERENCE_GARMIN.md`, `REFERENCE_BROKER.md`, `REFERENCE_MCP.md`,
  `REFERENCE_INVARIANTS.md`, `MAINTENANCE_GARMIN.md`, `MAINTENANCE_GLOBAL.md`,
  `GLA_GUIDELINES.md`, `README_APP.md`, `USER_GUIDE.txt`, `ROADMAP.md`,
  `VERSION_HISTORY.md`, `METRICS.md`
- `version.py` — 1.7.6.6

**Test result:** all suites green, 6577 checks in 48 files (`test_build_output.py`: 833
passed, 12 skipped); all 257 source files compile on Python 3.11. Deliberate faults in the
new code were caught by the tests (19 for the cache check, 26 for `training` and `alerts`,
10 for the broker fields and the dropdowns, 8 for the migration test; the mutations ran on
copies).

**Verified:** on the maintainer's real archive, read only, nothing written: the new
`summarize()` over all 2,870 raw days (resolved with the export values where there are any)
fills `training_status` and `training_status_code` on 1,577 days, the readiness level on 606,
the score on 602, `vo2max` and `fitness_age` on 481; `alerts` fills `stress_qualifier` on
2,853 days, `body_battery_level` on 605, `body_battery_level_end_of_day` on 593,
`acwr_status` on 597, `breathing_disruption` on 511 and `hr_alert_count` on 6, each as many
as the raw days hold. Before, `training` was empty on all days. The two body battery levels
were compared with the body battery series of the day: both follow its value at the time of
the event (observed on one archive, not a Garmin definition), and they differ on 30 % of the
days that have both.

**Not covered:** the migration was not run on the real archive (all 2,870 summaries are
still schema 4 there); the popup was not seen by a person; the MCP server was not started
against a migrated archive and the time of its first full read was not measured; the
meaning of the two body battery levels and of the load values (`weeklyTrainingLoad`,
`dailyTrainingLoadAcute`) is not documented by Garmin; `training_load_7d` stays empty;
finding F-16 is not fixed; the older text fields (`hrv_status`, `readiness_level`, …) are
still offered in the dropdowns. An older program version has not been tried on a migrated
archive.

## v1.7.6.5 — Rebuild of the Daily Values from the Kept Originals

The daily values of the bulk store (`bulk/aggregates`) can now be built again from
the JSON files of the Garmin export that the import keeps in `bulk/source`,
without the export. A step in the app does it once (popup at the start of Sync
Garmin, preview first). The import also reads the training readiness `score`,
which it used to drop; the schema of the daily-values files goes from 1 to 2.

**What changed:**
- **Readiness `score` is read** (`garmin_import.parse_day`): until now the field was
  stored as `None`. `garmin_bulk_writer.AGG_SCHEMA_VERSION` and
  `garmin_health_map._BULK_AGG_MAX_SCHEMA` are both 2 (`test_broker.py` pins that they
  are equal). A file with version 1 stays readable; with the same source files it is an
  `update` and is written again as 2 (the next import of the same export, or the
  rebuild). An older program version does not read version 2. The `score` is stored in
  `bulk/aggregates` only; the `training` section of the daily summary is still empty
  (planned for v1.7.6.6).
- **Several readiness entries of one date** (`garmin_import`): the entry with the
  latest `timestamp` wins, whatever order the files were read in (`_later_entry_wins`:
  a readable `timestamp` beats none, a later one an earlier one; equal time, or none on
  both sides, the smaller canonical JSON text). The kept originals have only their hash
  as a name, so there is no reading order to lean on. A date with one entry is
  unchanged; UDS and sleep keep "the entry read last wins".
- **Kind of a file from its content** (`garmin_import.detect_kind`, new): UDS, sleep,
  readiness or activities from the keys of the entries, for files that carry no name
  from the export. `days_from_originals()` builds the days from such files. The import
  by name and the rebuild share `_index_file()` and `_days_from_entries()` (before,
  both were one function, `_process_entries`).
- **Shared per-day step** (`garmin_bulk_json_import.store_day`, `empty_summary`): taken
  out of the import loop (validator, quality check, aggregates plus day window, proof of
  origin, write or preview); the import behaves as before.
- **Rebuild** (`garmin_bulk_rebuild.run_aggregates_rebuild`, new module, removable):
  reads the JSON originals in the order of their hash, uses a file only if its bytes
  hash to its name, builds the days with `days_from_originals()` and writes them with
  `store_day()`. FIT originals are only counted. Damaged originals (cannot be read,
  wrong hash, not JSON) make the result not `ok` and are named by the first 12
  characters of their hash; a file of unknown kind is counted and skipped. Preview
  (`dry_run`) writes and creates nothing. A rerun with nothing changed changes nothing;
  a stored day that is fuller than the originals is kept.
- **Sync step 3b3** (`garmin_collector._run_bulk_rebuild`, marker
  `BULK-REBUILD v1.7.6.5`): runs when `GARMIN_BULK_REBUILD` is `1` or `preview`
  (the variable is removed when read), after the track migration and before the
  schema migration. After a real run `_finish_aggregates(summary, quality_data)` makes
  the summaries, quality-log entries and marks of the written days, on the run's own
  quality log (new optional parameter; the import run passes none). A preview ends the
  run before the login. Errors are a warning and the sync goes on. The bulk backup of
  step 3g follows at the same start.
- **Popup** (`PanelArchive._check_bulk_rebuild`, `sync.run_collector`): "Rebuild /
  Preview only / Not now" at the start of Sync Garmin while at least one day has an
  older `schema_version` and at least one JSON original exists. No safety copy: the
  originals are not changed and the days can be rebuilt at any time. Not asked after
  "Preview only" of the track migration; no live fetch after a rebuild preview. The
  headless `daily_update.py` shows no popup and does not rebuild.

**New modules:**
- `garmin/garmin_bulk_rebuild.py` — rebuild of the daily values from the kept originals
- `tests/test_bulk_rebuild.py` — the rebuild (42 checks)

**Changed modules:**
- `garmin/garmin_import.py` — `score`, `detect_kind`, `days_from_originals`, the choice
  between readiness entries, `_collect_entries`/`_index_file`/`_days_from_entries`
- `garmin/garmin_bulk_writer.py` — `AGG_SCHEMA_VERSION` 2; `maps/garmin_health_map.py` —
  `_BULK_AGG_MAX_SCHEMA` 2
- `garmin/garmin_bulk_json_import.py` — `store_day`, `empty_summary`
- `garmin/garmin_collector.py` — `_run_bulk_rebuild`, step 3b3, `_finish_aggregates`
- `app/panel_archive.py`, `app/outputs/sync.py` — popup and trigger
- `compiler/build_manifest.py`, `run_tests.ps1`, `tests/conftest.py` — new module and
  test file, signatures
- `tests/` — `test_garmin_import.py`, `test_bulk_writer.py`, `test_broker.py`,
  `test_bulk_json_import.py`, `test_collector.py`, `test_qt_app.py`,
  `test_build_output.py`
- `docs/` — `REFERENCE_GARMIN.md`, `REFERENCE_GARMIN_EXPORT.md`, `REFERENCE_GLOBAL.md`,
  `REFERENCE_INVARIANTS.md`, `MAINTENANCE_GARMIN.md`, `MAINTENANCE_GLOBAL.md`,
  `GLA_GUIDELINES.md`, `README_APP.md`, `USER_GUIDE.txt`, `ROADMAP.md`,
  `VERSION_HISTORY.md`; `README.md`
- `version.py` — 1.7.6.5

**Test result:** all suites green, 6400 checks in 48 files (`test_build_output.py`: 833 passed, 12 skipped); all 257 source files compile on Python 3.11.

**Verified:** on the maintainer's real archive (2,842 days of the daily values, 67 JSON
originals), first a preview that left every file as it was (fingerprint of all 48,782 files
before and after), then the real run: no error, no damaged or unknown original, no conflict;
all 2,842 days written with version 2, 589 of them with a `score`; compared with a copy
made before the run, the only differences in `bulk/aggregates` are the version, the import
time and the `score`, the proof of origin of every day is unchanged, all 2,868 summary files
are byte for byte the same, the quality log changed only in `last_checked` and the
`bulk.aggregates` mark of those days, and the reader of the MCP layer accepts all 2,842
days. The rebuild took about 9 s and the summaries and log about 28 s. Deliberate faults in
the new code were caught by the tests, among them a rebuild that finishes the summary on a
quality log of its own (it would be overwritten by the next save of the run).

**Not covered:** the popup was not seen by a person (the tests drive the panel code); the
real run above called the rebuild and its finish directly, not through the sync (no popup,
no login, no step 3g); the MCP server was not started against the rebuilt archive; the bulk
backup of the rebuilt files (step 3g) follows at the next sync start. Where two originals hold different UDS or sleep entries of
one date, the one read later wins (the rebuild reads in hash order and counts such a day;
none was found), and the order of the activities of a day follows the order of the files
given. A day the rebuild cannot bring to version 2 (the stored day is fuller) is offered
again at every start. Several readiness entries per day are reduced to one (the latest);
a series of them is not stored. The rebuilt `score` reaches the daily summary only with
v1.7.6.6.

## v1.7.6.4 — Migration in the Daily Update and Documentation Viewer

The daily update can now run the summary migration (schema update) itself, after
it has made a checked safety copy of the archive. It is an opt-in setting, off
by default; with the setting off the daily update stops with a hint as before.
The Documentation button of the app now shows the quick start, the user guide
and the app README in a viewer window inside the app instead of handing them to
an external program.

**What changed:**
- **Setting `daily_update_auto_migrate`** (new): checkbox "Migrate data in Daily
  Sync" in the "Daily Sync" section of the Settings tab (`PanelOutputs`), under
  the auto-update checkbox. Off by default, saved at once, carried over by `_collect_settings()`
  (it has no Settings-panel widget; without the carry-over it would be dropped
  at the next save).
- **Daily update, step 4** (`scheduler/daily_update.py`): outdated summaries stop
  the run (exit 1, two error lines) only if the setting is off or the safety copy
  fails. `_count_outdated_summaries()` is the loop of the check, now counting;
  `_check_schema_migration()` is that count turned into a bool (behaviour
  unchanged).
- **Daily update, step 7b** (new, after the gap check and the environment,
  before the sync): with the setting on and summaries outdated, a warning if the
  app is open (its lock file is alive; the migration goes on), then
  `_make_migration_snapshot()`: the same checked ZIP as the migration of the
  mixed archive (`garmin_migration_snapshot.create_snapshot()`: `raw/`,
  `summary/`, quality log). The log names the ZIP, its numbers and the way back
  (`restore_migration_snapshot.py`). No checked copy (not ok, no file, an
  exception): nothing is written, exit 1 with two error lines, the variable is
  not set. With a copy, `GARMIN_SCHEMA_MIGRATE=1` is set for the collector,
  which migrates in its step 3c before the login. An aborted run (gap above the
  hard stop) makes no copy.
- **Daily update, step 8b** (new, after the sync): the variable is removed and the
  outdated summaries are counted again; if some remain, two warning lines with
  the number. The exit code does not change.
- **Documentation viewer** (`app/dialog_docs.py`, new): `DocViewerDialog` is a
  non-modal window with a read-only text view; Markdown is rendered (headings,
  lists, tables, code), plain text is shown as it is in a monospace font; the
  colours are those of the app. Only `http` and `https` links open (in the
  default browser), `#anchor` links scroll inside the page, everything else
  (`file:`, `javascript:`, `mailto:`, relative paths) is ignored. No images, no
  search, no network, no JavaScript. The module imports only PyQt6 and reads no
  file; the caller hands in the text.
- **Documentation button** (`app/panel_home.py`): the three entries open in the
  viewer (the `.md` file as Markdown); the file is read as UTF-8, bytes that are
  not UTF-8 are replaced. If the file cannot be read or the viewer fails, one
  warning line is logged and the file goes to the default program as before;
  "File not found" and the error message of the default program are unchanged.

**New modules:**
- `app/dialog_docs.py` — documentation viewer
- `tests/test_daily_update.py` — step 4, 7b, 8b of the daily update (52 checks)

**Changed modules:**
- `scheduler/daily_update.py` — steps 4, 7b, 8b, `_count_outdated_summaries()`,
  `_make_migration_snapshot()`
- `app/panel_outputs.py`, `garmin_app_base.py`, `app/garmin_app_settings.py` —
  the setting, its checkbox, default and carry-over
- `app/panel_home.py` — documentation button, logger
- `compiler/build_manifest.py`, `run_tests.ps1`, `tests/conftest.py`,
  `tests/vulture_whitelist.py` — new module and test file; one whitelist entry
  (`DocViewerDialog._close_btn`, clicked by a test)
- `tests/` — `test_qt_app.py` (setting, viewer, documentation button),
  `test_app_logic.py` (defaults)
- `docs/` — `REFERENCE_GLOBAL.md`, `REFERENCE_GARMIN.md`,
  `REFERENCE_INVARIANTS.md`, `MAINTENANCE_GLOBAL.md`, `README.md` (test list),
  `docs/USER_GUIDE.txt`, `docs/README_APP.md`, `docs/ROADMAP.md`,
  `docs/VERSION_HISTORY.md`
- `version.py` — 1.7.6.4

**Test result:** all suites green, 6273 checks in 47 files (`test_build_output.py`: 820 passed, 12 skipped); all 255 source files compile on Python 3.11.

**Verified:** the daily update end to end with a real synthetic archive (real
safety copy, real schema migration in the place of the collector's step 3c, real
restore of the copy: old summaries back byte for byte); the viewer with the real
quick start, user guide and app README (text identical, at least six tables in
the README); deliberate faults in the new code (10, 9, 20, 14, 22 and 20 per
step) were all caught by the tests, except one that changes nothing (`QUrl`
lowercases the scheme itself). The documentation viewer was tried in the app by
the maintainer (report "tested and runs", 2026-10-25); the daily migration was
not tried by the maintainer, only by the tests.

**Not covered:** a daily migration against a real archive with outdated
summaries (the archive is on the current schema; the first real case comes with
schema 5); the daily update and the collector are not run with the real
collector in the tests (the sync is replaced by a stand-in that runs step 3c);
the check counts every summary file while the migration takes only the days of
the quality log, so a summary without a quality log entry would stay outdated
and every daily run would make a new safety copy (register F-14); single failed
days after the safety copy end in a warning line, not in the exit code; the
restore of a safety copy is still a command line tool (Python needed); the
viewer shows no images and not the repository README, it has no search and no
table of contents, and several viewer windows can be open at once; the viewer
is not tested in the built programs (the Markdown rendering belongs to Qt;
the build follows this version).

## v1.7.6.3 — Migration of the Mixed Archive

Days that the earlier import left in a mixed form (export data stored in
`raw/`, the folder of the Garmin API data, with API fields merged in later) are
made again from the archived Garmin originals (`source/`); the export data stays
in the bulk store. A step in the app (popup, preview, safety copy first) does
this once. The daily summary is now put together field by field, so an old day
whose Garmin answer holds a field but leaves it empty gets that value from the
export.

**What changed:**
- **Summary resolved field by field (F-11):** `garmin_writer._resolve` filled
  only whole top-level keys; an API section that existed with empty fields
  (`heart_rates` with `null` minimum and maximum, `stress` without the series)
  counted as filled and the export never reached `summary/`. A section that
  both sources hold as a dict is now filled one level deep (API value stays when
  it is not empty; `None`, `""`, `[]`, `{}` are empty, `0` and `False` are
  values). `activities` is excluded (see below); `garmin_merge.merge_field` is
  unchanged (the backfills share it). Nothing on disk changes until a path
  rewrites the summary.
- **Detection by content** (`garmin_track_migration`, new): a day is classified
  from the key form of its raw sections (`heart_rates`, `stress`, `sleep`,
  `user_summary`, `activities`, `training_readiness`), never from `source` in the
  quality log (that field is `api` for days the bulk field backfill completed).
  Classes: **migrate** (import form and `source/` present), **convert** (import
  form, no `source/`, nothing else), **unresolved** (import form plus API
  sections, no `source/`), API. Only migrate days are changed.
- **Preview** (`plan_migration`, read-only): coverage check per day (every
  non-empty field of an import-form section must be held by the bulk store with
  the same value, lists as the same entries in any order; every other section
  must equal the one from `source/`), the summary fields that would change, and
  the summaries that differ from the resolved one (refresh).
- **Migration** (`run_migration`): safety copy first; per year and per day, with
  a stop check per day; each migrate day is checked again right before writing,
  then `normalize(source)` goes through `write_day` and is read back and compared;
  summaries that only differ are rebuilt without touching the raw file. The
  quality log is changed only in `last_checked`, once, on the log of the run
  (`touch_last_checked`, one continuous `QUALITY_LOCK`). A day that fails stays
  untouched and the run goes on. Days the coverage check blocks are left alone
  and reported.
- **Safety copy** (`garmin_migration_snapshot`, new, owner of
  `garmin_data/backup/migration/`): a ZIP of `raw/`, `summary/` and the quality
  log with a manifest, written through a temporary file, checked after writing
  (open, CRC and size of every entry, manifest) and only then put in place; a
  failure writes nothing. The copy is not mirrored and not deleted by the app.
  Restore through `garmin_writer.restore_day_files` (exact bytes, atomic) and the
  entries of the restored days in the quality log; command line tool
  `support-tools/archive-maintenance/restore_migration_snapshot.py`
  (`--list`, `--dry-run`).
- **Trigger in the app:** step 3b2 of `main()` (before the schema migration and
  the resting heart rate repair), variable `GARMIN_TRACK_MIGRATION` (`1`
  migrate, `preview` preview and end of the run without login). The popup in
  `panel_archive` (Migrate / Preview only / Not now) reads only and is set by
  `sync.run_collector`; the daily update only warns with the number of days that
  can be migrated (`daily_update`, step 4c).
- **Coverage of lists (F-13):** the coverage check compared lists by position, so
  a day whose activities the store held in another order was blocked as "not
  covered" and the popup came at every start. Lists are now compared as sorted
  entries (duplicates count).
- **Changed values of migrated days:** `day.floors_climbed` follows the API value
  (Garmin 0.69554 against the imported 1), `sleep.duration_h` differs by 0.01 on
  a few days, and `activities` of the summary is empty instead of the imported
  list (its duration and distance were stored in milliseconds and centimetres
  and read as seconds and metres).

**New modules:**
- `garmin/garmin_track_migration.py` — detection, preview, migration
- `garmin/garmin_migration_snapshot.py` — safety copy and restore
- `support-tools/archive-maintenance/restore_migration_snapshot.py` — restore on
  the command line
- `tests/test_track_migration.py`, `tests/test_migration_snapshot.py`

**Changed modules:**
- `garmin/garmin_writer.py` — field-wise `_resolve`, `resolve_preview()`
  (read-only), `restore_day_files()`
- `garmin/garmin_config.py` — `MIGRATION_BACKUP_DIR`
- `garmin/garmin_collector.py` — `_run_track_migration()`, step 3b2 in `main()`
- `app/panel_archive.py`, `app/outputs/sync.py` — popup and trigger
- `scheduler/daily_update.py` — hint with the number of days
- `compiler/build_manifest.py`, `run_tests.ps1`, `tests/conftest.py`,
  `tests/vulture_whitelist.py` — new modules and test files, one whitelist entry
  (`list_snapshots`, called by the restore tool)
- `tests/` — `test_writer.py`, `test_collector.py`, `test_qt_app.py`,
  `test_build_output.py`
- `docs/REFERENCE_GARMIN.md`, `docs/REFERENCE_INVARIANTS.md`,
  `docs/REFERENCE_GLOBAL.md`, `docs/MAINTENANCE_GARMIN.md`,
  `docs/MAINTENANCE_GLOBAL.md`, `docs/GLA_GUIDELINES.md`, `README.md`,
  `docs/USER_GUIDE.txt`, `docs/README_APP.md` (title), `docs/ROADMAP.md`,
  `docs/VERSION_HISTORY.md`
- `version.py` — 1.7.6.3

**Test result:** all suites green, 6169 checks in 46 files (`test_build_output.py`: 816 passed, 12 skipped).

**Verified against the archive:** the migration ran against a real archive
(about 2,900 days): 1,822 days made again from `source/`, 670 summaries
refreshed, none failed; the raw files of all other days are unchanged byte for
byte, and the quality log differs only in `last_checked` of the written days. A
second run found one day that the first had blocked (the coverage defect F-13);
afterwards the scan finds nothing. A run on a copy first, including the restore
of the safety copy in full (2,491 days, raw and summary byte for byte as before).
The popup, the preview and the trigger were tested with the test environment
only (no click in the real popup before the first real run).

**Not covered:** days of the earlier import without an archived Garmin original
(convert, unresolved) are reported and left as they are; the restore of a safety
copy is a command line tool (Python needed), there is no button; the safety
copies are not deleted by the app; the entries of the quality log keep the field
labels (`fields`) of the old form for migrated days (`stress`, `activities`,
`sleep`; nothing reads them); the bulk upgrade mechanism (two timer modes,
sync steps) is not removed; the activities of the export do not reach the
summary (units, see the ROADMAP); the stop of a run is checked per day, not
within a day.

## v1.7.6.2.1 — Shared Backup Code and Sturdier Backups

The raw backup and the source backup now run on the same shared code as the
backup of the bulk store (one flow instead of three copies), and the monthly
backup ZIPs are protected against a damaged file: a ZIP that does not open or
fails its check is no longer appended to (before, such a file was silently
turned into an incomplete archive and its old entries were gone). The silo
check also finds lost JSON originals of the export, and a day file that is lost
together with its original is found and repaired in one run.

**What changed:**
- **Shared backup code** (`garmin_backup`, `garmin_backup_source`,
  `garmin_backup_common`): the two modules are thin shells over
  `garmin_backup_common`. Public names, return values (`backfill_raw` still
  answers `errors`, `backfill_source` `failed`) and logger names are
  unchanged; `BackupKind` has an optional `log`, so a shell's log lines and
  tests stay with its module. A few log lines read differently now ("source
  file not found", "skipped", "failed").
- **Damaged monthly ZIP (F-9):** before a month folder is appended to a monthly
  ZIP, the ZIP is opened and every entry is checked. A ZIP that fails is not
  touched (no append, no replace), the month folder stays as the fallback and
  one error line names the ZIP and the reason; the following months go on. A
  ZIP that a call began and could not finish is removed again, so the next run
  builds it from the folder.
- **Refresh:** a source file the refresh cannot read counts as an error (it was
  only a warning and the closing line said "0 errors"). `find_outdated` keeps
  its form; the shared module has an internal scan for the refresh.
- **Error lines:** every error line of the backup code carries the exception
  type (`PermissionError: ...`), an unexpected error adds the traceback at debug
  level, and every line about a ZIP names it.
- **Silo check** (`garmin_silo_check`): a lost JSON original
  (`bulk/source/<xx>/<hash>.json`) is found by comparing the names in the
  backup ZIPs with the store (`bulk_json_originals_missing`). The FIT list
  (`bulk_originals_missing`) also holds FIT originals the backup has and the
  store lacks, so a lost day file and its lost original are both found in one
  check and one repair restores them. Only the ZIP directories are read.
- **Silo repair and panel:** the repair restores JSON originals from the backup
  (items marked `kind: "json"`); the panel names them in a line of their own and
  marks them "(JSON)" in the repair log.
- **Cleaned up:** `check_needed()` of the bulk backup (no caller) and the
  `_zip_index` helpers of the two shells (only a test used them) are removed.

**New modules:** none.

**Changed modules:**
- `garmin/garmin_backup_common.py` — hardening, `BackupKind.log`, internal scan
- `garmin/garmin_backup.py`, `garmin/garmin_backup_source.py` — thin shells
- `garmin/garmin_backup_bulk.py` — `check_needed()` removed
- `garmin/garmin_silo_check.py`, `garmin/garmin_silo_repair.py`,
  `app/panel_archive.py` — JSON originals, FIT originals found by the backup
- `compiler/build_manifest.py`, `tests/vulture_whitelist.py` — `check_needed`
  removed from the required definitions and the whitelist (the entries for
  `backup_file` and `is_json_object` go, the shells call them now)
- `tests/` — `test_backup_common.py` (hardening checks, `BackupKind.log`),
  `test_backup.py` (three `testzip` patches follow the new call order, one
  patch location), `test_backup_bulk.py`, `test_silo_check.py`,
  `test_silo_repair.py`, `test_import_mirror.py` (the round trip needs one
  repair run, not two), `test_qt_app.py`
- `docs/REFERENCE_GARMIN.md`, `docs/REFERENCE_INVARIANTS.md`,
  `docs/MAINTENANCE_GARMIN.md`, `docs/MAINTENANCE_GLOBAL.md`,
  `docs/GLA_GUIDELINES.md`, `README.md`, `docs/USER_GUIDE.txt`,
  `docs/QUICKSTART.txt`, `docs/README_APP.md` (title), `docs/ROADMAP.md`,
  `docs/VERSION_HISTORY.md`
- `version.py` — 1.7.6.2.1

**Test result:** all suites green, 5958 checks in 44 files.

**Verified against the archive:** the silo check was run read-only against a
real archive (about 34,000 kept originals): no finding, about 2 seconds
(1.6 before). The write paths (restore of an original, consolidation of a
damaged monthly ZIP) were tested with synthetic archives only.

**Not covered:** a JSON original that was lost before it was ever backed up
cannot be found by the check (a FIT original is still found through its day
file); appending to a monthly ZIP is still not atomic, so an interrupted append
(full disk, crash) can leave a ZIP without a valid directory: the next run
reports it and appends nothing more, but the old entries of that ZIP are gone;
a damaged monthly ZIP is reported, not repaired by the app (delete it and let a
backfill make the copies again while the daily files still exist; the source
backup does this at the end of a sync, the raw backup only through a dialog
offered once); `zip_contains` stays silent, so a damaged ZIP counts as "file
missing" in the backfill check; the sync does not read the result of the
backup refresh, its error count is only in the closing line of the backup log;
no repair run and no import of a real mirror container against the real
archive yet.

## v1.7.6.2 — Archive Protection for the Bulk Store

The bulk store (`garmin_data/bulk/`: heart-rate series, daily values and the
kept originals of the Garmin export) is now part of the backup, the mirror and
the silo check. A lost bulk file can be restored from the backup or from a
mirror container, and a mirror import brings the whole store along.

**What changed:**
- **Backup** (`garmin_backup_common`, `garmin_backup_bulk`, both new): the
  monthly folder / ZIP flow of the raw backup lives once in the shared module
  (`BackupKind`); `garmin_backup_bulk` is the only owner of `backup/bulk/`.
  Day files (`bulk/raw`, `bulk/aggregates`) go to monthly ZIPs
  (`backup/bulk/raw`, `backup/bulk/aggregates`), a changed day replaces its
  copy. The originals have no date and never change, so they get one ZIP per
  hash prefix (`backup/bulk/source/<xx>.zip`): a ZIP is never appended to, a
  new one is written next to the old one, verified and swapped in; a ZIP that
  cannot be read is left untouched and reported. The backup runs at the sync
  start (step 3g) and at the end of a bulk import; the first backup happens by
  itself; a failure is a warning, never a failed run. `garmin_backup.py` and
  `garmin_backup_source.py` are unchanged.
- **Mirror** (`garmin_container`, `garmin_mirror`): two new sections, `bulk`
  (day files) and `bulk_source` (originals); the container format version is
  unchanged and older containers stay readable (`list_files` answers an empty
  list for a section they lack). Mirroring writes progress lines to the log:
  every 10 % of the files read, each section packed, the write.
  `fulfill_order(..., progress=)` reports the sections it decrypts;
  `report_progress` is public.
- **Mirror import** (`garmin_import_mirror`): day files go to the bulk writer
  (`import_day_file`, the fuller of two states wins, invalid files are
  refused), originals are copied when their name is missing here
  (`store_original` checks the hash). The bulk part is imported before the raw
  days, so their summary is the resolved one. A day that exists only as export
  data (quality log `write` false, no raw file in the container) is no error
  any more (F-8): its summary is made from the daily values, it gets its
  quality-log entry and marks. The result has `bulk_copied`, `bulk_skipped`,
  `originals_copied`, `export_days`; the preview counts missing day files and
  originals; progress lines every 10 %. The backup of imported bulk files
  follows at the next sync start.
- **Bulk writer** (`garmin_bulk_writer`): `import_day_file`,
  `describe_container_path`, `list_originals`; one shared atomic write
  (`_write_atomic`) for `write_day`, `write_aggregates` and the import.
  The file header now says what `source_files` of an aggregates file are
  (hashes of source entries, not of files; F-11).
- **Silo check and repair**: finding #8 "bulk file lost" (the quality log marks
  `bulk.intraday` / `bulk.aggregates`, the file is missing from the store) and
  #9 "original missing" (an intraday day file names a FIT file in
  `source_files` that `bulk/source` lacks). The repair restores them from
  `backup/bulk` through the bulk writer (#8 first; an aggregates day gets its
  summary made again; no backup copy is reported as an error). The summary of
  a day whose aggregates file is lost is no longer an orphan (#5) and is no
  longer deleted (F-10).
- **Panel**: lines for #8 and #9 in the silo check and its repair; the mirror
  and the mirror import show the progress lines in the log; the import
  preview and result name the bulk files.
- **Fixed:** F-8 (mirror import counted an export-only day as an error), F-10
  (silo repair deleted the summary of a day with a lost aggregates file).

**New modules:** `garmin_backup_common.py`, `garmin_backup_bulk.py`;
`tests/test_backup_common.py`, `tests/test_backup_bulk.py`.

**Changed modules:**
- `garmin/garmin_collector.py` — `_run_bulk_backup`, step 3g, call after the
  bulk import
- `garmin/garmin_container.py`, `garmin_mirror.py`, `garmin_import_mirror.py`
- `garmin/garmin_bulk_writer.py`, `garmin_silo_check.py`,
  `garmin_silo_repair.py`, `garmin_config.py` (`BULK_BACKUP_DIR`,
  `BULK_RAW_BACKUP_DIR`, `BULK_AGG_BACKUP_DIR`, `BULK_SOURCE_BACKUP_DIR`)
- `app/panel_archive.py` — silo lines, progress, import texts
- `compiler/build_manifest.py`, `run_tests.ps1`, `tests/conftest.py`,
  `tests/vulture_whitelist.py` — new modules and tests registered; three
  functions of the shared backup code kept for v1.7.6.2.1
- `tests/` — `test_backup_common.py`, `test_backup_bulk.py` (new),
  `test_bulk_writer.py`, `test_container_mirror.py`, `test_import_mirror.py`
  (round trip back up / mirror / lose / restore), `test_collector.py`,
  `test_silo_check.py`, `test_silo_repair.py`, `test_qt_app.py`,
  `test_build_output.py`, `gla_testenv.py`
- `docs/REFERENCE_GARMIN.md`, `docs/REFERENCE_INVARIANTS.md`,
  `docs/REFERENCE_GLOBAL.md`, `docs/MAINTENANCE_GARMIN.md`,
  `docs/MAINTENANCE_GLOBAL.md`, `docs/GLA_GUIDELINES.md`, `README.md`,
  `docs/USER_GUIDE.txt`, `docs/QUICKSTART.txt`, `docs/README_APP.md` (title),
  `docs/ROADMAP.md`, `docs/VERSION_HISTORY.md`
- `version.py` — 1.7.6.2

**Test result:** all suites green, 5872 checks in 44 files.

**Verified against the archive:** the first backup and the mirror were run on
a real archive (about 34,000 kept originals, about 5,700 bulk day files). The
first backup took under five minutes before the login and every copy was
checked against its source afterwards (nothing missing, size and CRC equal, no
damaged ZIP, no temporary files left); an idle sync start spends about 6
seconds on the backup checks; the silo check takes about 1.5 seconds and
reports nothing; the mirror of the whole archive (about 68,000 files, 233 MB)
was made with progress lines throughout, and its header lists exactly the
files of the store and the backup.

**Not covered:** the silo check notices a lost original only for the FIT files
named by the intraday day files (the `source_files` of an aggregates file are
hashes of single source entries, so a lost JSON original cannot be told from
them); when a day file and its original are lost together, the repair needs a
second run for the original; a damaged (not merely missing) day file is not
detected by the silo check; the raw and source backups still run on their own
code and the damaged-ZIP weakness of their append mode is not yet fixed
(v1.7.6.2.1); the import of a real mirror container and a restore from the
real backup have not been run against the archive yet.

## v1.7.6.1 — Bulk JSON Import into the Bulk Store

The daily values of the Garmin GDPR export now go into the bulk store as well:
`garmin_data/bulk/aggregates` holds one file per day, and `raw/` keeps only
data that came from the Garmin API. `summary/` becomes a resolved, rebuildable
view per day: for each top-level key the API data of the day win, the export
fills what the API did not deliver.

**What changed:**
- **Aggregates store** (`bulk/aggregates`, `bulk/source`): one file per local
  day (`garmin_bulk_agg_<date>.json`, `schema_version` 1); the original JSON
  files of the export are kept by SHA-256 next to the FIT originals. The only
  writer is `garmin_bulk_writer` (`write_aggregates`, `aggregates_status`,
  `read_aggregates`, `load_aggregates`, `list_aggregate_days`,
  `store_original_json`) with the rules of the day files: a day is never
  replaced by a smaller one, and a file that cannot be read is left as it is.
- **Import** (`garmin_bulk_json_import`, new): the phase "json" writes the daily
  values and the originals into the bulk store instead of `raw/`; the day
  windows of the export are a second source for the heart-rate phase; both
  phases have a preview. A day that is invalid or has too little data is
  rejected and reported; it does not count as a failure of the run (a "failed"
  entry leaves it to the API). A run fails when a phase fails or when the
  finish (summaries, quality-log entries, marks) cannot be completed.
- **Resolved summary** (`garmin_writer`): `write_day` and `write_summary_only`
  give a day that has an aggregates file a `summary/` built from the API data
  and the day's aggregates; `raw/` holds what the API delivered, nothing of the
  export. `rebuild_summary(date)` makes the summary of a day again from them
  alone (a day without a `raw/` file works too). All ways that write a summary
  go through the writer: the sync fetch, the backfills, the mirror import, silo
  repair #3/#7, the resting heart rate repair, `regenerate_raw.py`,
  `regenerate_summaries.py` and the schema migration. A day whose aggregates
  file cannot be read is not written at all.
- **Quality log**: the mark `bulk.aggregates`; an entry for every export-only
  day (source `bulk`, `write` false, so the start-up integrity check does not
  call it missing); `_save_quality_log` returns whether it wrote. Marks that
  failed earlier are caught up at the end of an import and at the sync start
  (step 3f).
- **Broker**: four fields from the export, `stress_rest_duration`,
  `stress_low_duration`, `stress_medium_duration`, `stress_high_duration`
  (seconds per day, descriptor `bulk_daily`); `sleep_*_pct` take the export as a
  second source for days without usable API data (one source per day, never
  mixed). The new fields have dashboard labels and MCP units; the MCP cache
  picks them up by itself.
- **Silo check and repair**: a day with an aggregates file counts as export
  data: its summary is neither an orphan (#5) nor missing without `raw/` (#7);
  repair #7 rebuilds it from the aggregates; the check reports the number of
  export days.
- **Import dialog and panel**: both parts go to `garmin_data/bulk`, the preview
  exists for both; the silo check output shows the export days.
- **Fixed:** a day file that could not be read counted as new and could be
  replaced by a smaller state (`day_status` now answers `unreadable`, F-1);
  marks in the quality log that failed on an import run stayed missing and
  counted only as a warning (F-3); silo repair #3/#7, `regenerate_raw.py` and
  the schema migration ignored that `write_day` / `write_summary_only` wrote
  nothing (F-4); the same in the sync fetch (F-5; the entry of an export day
  stays, a day without an entry becomes "failed" and is retried) and in the
  mirror import (F-6; the day counts as an error, not as copied).
- **Removed:** `garmin_bulk_writer.read_day()` — only tests used it; the
  loader is `_load_day()`.

**New:** `garmin_bulk_json_import.py` (`run_aggregates_import`,
`format_summary`, `entry_hashes`, `day_window`), `tests/test_bulk_json_import.py`.

**Changed modules:**
- `garmin/garmin_bulk_writer.py` — aggregates, JSON originals, `day_status`
  `unreadable`, `list_days`, `_load_day`; `read_day` removed
- `garmin/garmin_writer.py` — `rebuild_summary`, `_write_summary_file`, resolved
  summary in `write_day` / `write_summary_only`
- `garmin/garmin_import.py` — `load_bulk_with_entries` (bytes of the files for
  the originals); `garmin/garmin_bulk_import.py`, `garmin_bulk_normalizer.py`
  (`has_window`) — windows of the export
- `garmin/garmin_collector.py` — `_apply_aggregates`, `_finish_aggregates`,
  `_apply_bulk_marks`, `_run_bulk_mark_catch_up`, `_summary_days`; result of
  the write checked in the fetch loop and the schema migration
- `garmin/garmin_quality.py`, `garmin/quality/_maint.py`, `quality/_io.py` —
  `record_bulk_aggregates`, catch-up of marks, `_save_quality_log` result
- `garmin/garmin_import_mirror.py`, `garmin_silo_check.py`,
  `garmin_silo_repair.py`, `garmin_config.py` (`BULK_AGG_DIR`,
  `BULK_AGG_FILE_PREFIX`)
- `maps/garmin_health_map.py` — `bulk_daily`, the stress durations, second
  source for `sleep_*_pct`; `clients/mcp_field_registry.py`,
  `layouts/dash_layout.py` — units and labels
- `app/outputs/bulk_import.py`, `app/panel_archive.py` — dialog and silo check
  texts
- `support-tools/archive-maintenance/regenerate_raw.py`,
  `regenerate_summaries.py`
- `compiler/build_manifest.py`, `run_tests.ps1`, `tests/conftest.py` — new
  module and test file registered
- `tests/` — `test_bulk_json_import.py` (new), `test_bulk_writer.py`,
  `test_bulk_import.py`, `test_bulk_normalizer.py`, `test_garmin_import.py`,
  `test_writer.py`, `test_collector.py`, `test_quality.py`,
  `test_import_mirror.py`, `test_silo_check.py`, `test_silo_repair.py`,
  `test_repair_resting_hr.py`, `test_broker.py`, `test_mcp.py`,
  `test_dashboard.py`, `test_qt_app.py`, `test_basics.py`,
  `test_build_output.py`, `gla_testenv.py`
- `docs/REFERENCE_GARMIN.md`, `docs/REFERENCE_INVARIANTS.md`,
  `docs/REFERENCE_BROKER.md`, `docs/REFERENCE_MCP.md`,
  `docs/REFERENCE_GLOBAL.md`, `docs/MAINTENANCE_GARMIN.md`,
  `docs/MAINTENANCE_GLOBAL.md`, `docs/GLA_GUIDELINES.md` (also the anchor
  delivery format), `README.md`, `docs/USER_GUIDE.txt`,
  `docs/QUICKSTART.txt`, `docs/README_APP.md` (title), `docs/ROADMAP.md`,
  `docs/VERSION_HISTORY.md`
- `version.py` — 1.7.6.1

**Test result:** all suites green, 5355 checks in 42 files.

**Not covered:** the bulk store (heart-rate series, aggregates, originals) is
not yet part of backup and mirror (v1.7.6.2), and the existing mixed archive is
not yet split (v1.7.6.3); four counters of dropped samples are computed but not
printed (F-2); `first_day` is not moved back by the JSON import (it was by the
earlier import into `raw/`), so an older export day that has no `raw/` file
stays an export day; a few daily values are defined differently in the export
and in the API (floors climbed, sleep duration, minimum/maximum heart rate and
the stress block of the day) — the API values win where both exist;
`test_qt_app.py` has not been run under Python 3.11.

## v1.7.6 — Bulk Silo: Heart-Rate Series from the Garmin Export

The import of the Garmin GDPR export now reads the heart-rate series
(intraday, from the FIT files) as well as the daily values. The series are
stored in a separate store, `garmin_data/bulk/`, next to the archive.
`raw/`, `summary/` and `source/` are not touched by this import.

**What changed:**
- **Bulk store** (`garmin_data/bulk/{raw,source}`): one file per day
  (`garmin_bulk_<date>.json`, `schema_version` 1, UTC offset and DST
  transition of the day, `sections.intraday.heart_rate.values`). The original
  FIT files are kept by SHA-256 under `bulk/source/<xx>/`. The only writer is
  `garmin_bulk_writer`: a day is never replaced by a smaller one; an
  unreadable or damaged day file is written again.
- **Import pipeline** (five new modules): `garmin_bulk_fit_reader` (FIT
  parser, rejects a damaged structure with a reason), `garmin_bulk_export_scanner`
  (folders, ZIPs and nested ZIPs; counts what it cannot read, prints no file
  names), `garmin_bulk_normalizer` (days, time zone, DST),
  `garmin_bulk_writer`, `garmin_bulk_import` (orchestrator, summary, dry run).
- **Collector**: `_run_bulk_import()` with `GARMIN_BULK_PHASES`
  (`json`, `intraday`) and `GARMIN_BULK_DRYRUN`; both variables are removed as
  soon as they are read. The import branch of `main()` now writes a session
  log (`garmin_bulk_<timestamp>.log` in `log/recent`, a copy in `log/fail`
  when the run fails).
- **Quality log**: `_mark_bulk_days()` / `garmin_quality.record_bulk_intraday()`
  mark each written day (`bulk.intraday`) and set `last_checked`, so the MCP
  cache re-reads it.
- **Broker**: `heart_rate_series` has two tracks, `api` and `bulk`;
  `series_source` ("api" / "bulk" / none) is returned with every intraday
  entry. Dashboards and the layers above the broker are unchanged.
- **Import dialog** (`app/outputs/bulk_import.py`): "Daily values (JSON)" and
  "Heart-rate series (FIT files)", with Preview, Import and Cancel; a confirmation
  names that the bulk store is not yet part of backup and mirror.
- **Build**: `sqlite3` / `_sqlite3` added to the common hidden imports (found
  in the T2 package); `array`, `bisect`, `dataclasses`, `tempfile` added for
  T3.

**New:** `garmin_bulk_fit_reader.py`, `garmin_bulk_export_scanner.py`,
`garmin_bulk_normalizer.py`, `garmin_bulk_writer.py`, `garmin_bulk_import.py`,
`garmin_collector._run_bulk_import()`, `garmin_collector._mark_bulk_days()`,
`garmin_quality.record_bulk_intraday()`, `GARMIN_BULK_PHASES`,
`GARMIN_BULK_DRYRUN`.

**Changed modules:**
- `garmin/garmin_bulk_fit_reader.py`, `garmin_bulk_export_scanner.py`,
  `garmin_bulk_normalizer.py`, `garmin_bulk_writer.py`,
  `garmin_bulk_import.py` — new
- `garmin/garmin_config.py` — `BULK_DIR`, `BULK_RAW_DIR`, `BULK_SOURCE_DIR`,
  `BULK_FILE_PREFIX`
- `garmin/garmin_collector.py` — `_run_bulk_import()`, `_mark_bulk_days()`,
  session log of the import branch
- `garmin/quality/_maint.py`, `garmin/garmin_quality.py` —
  `record_bulk_intraday()`
- `maps/garmin_health_map.py` — bulk track, `series_source`
- `app/outputs/bulk_import.py` — import dialog; `app/panel_outputs.py` —
  tooltip
- `compiler/build_manifest.py`, `run_tests.ps1`, `tests/conftest.py` — new
  modules and test files registered, hidden imports
- `tests/` — five new test files (`test_bulk_fit_reader.py`,
  `test_bulk_export_scanner.py`, `test_bulk_normalizer.py`,
  `test_bulk_writer.py`, `test_bulk_import.py`), `fit_builder.py` (new),
  `test_collector.py`, `test_quality.py`, `test_broker.py`, `test_mcp.py`,
  `test_qt_app.py`, `test_build_output.py`, `test_basics.py`,
  `test_static.py`, `vulture_whitelist.py`
- `docs/REFERENCE_GARMIN.md`, `docs/REFERENCE_BROKER.md`,
  `docs/REFERENCE_INVARIANTS.md`, `docs/REFERENCE_GLOBAL.md`,
  `docs/REFERENCE_MCP.md`, `docs/MAINTENANCE_GARMIN.md`,
  `docs/MAINTENANCE_GLOBAL.md`, `docs/GLA_GUIDELINES.md`, `README.md`,
  `docs/USER_GUIDE.txt`, `docs/QUICKSTART.txt`, `docs/ROADMAP.md`,
  `docs/VERSION_HISTORY.md`, `docs/README_APP.md` (title)
- `version.py` — 1.7.6

**Test result:** all suites green, 4951 checks in 41 files.

**Not covered:** the bulk store is not yet part of backup and mirror; a day
file that cannot be read for I/O reasons counts as new and could be replaced
by a smaller state (register finding F-1, pinned by tests); four counters of
dropped samples are computed but not printed (F-2); the output of the dialog
and of the other GUI actions is shown in the app but not written to a file;
`test_qt_app.py` has not been run under Python 3.11.

## v1.7.5.7 — Resting Heart Rate of Imported Days Corrected

The bulk import of the Garmin GDPR export stored the export's 7-day
average of the resting heart rate (`restingHeartRate`) as the resting
heart rate of the day. The value of the day is `currentDayRestingHeartRate`.
Every day imported this way carried the average, so resting-heart-rate
charts and AI queries over the imported years were smoothed and shifted.
New imports now take the value of the day, and a repair step in the app
corrects the days that are already archived.

**What changed:**
- **`garmin_import.parse_day()`**: `user_summary.restingHeartRate` is the
  value of the day; an absent day value stays empty and never falls back to
  the average. The average is kept as
  `user_summary.lastSevenDaysAvgRestingHeartRate` (not in `heart_rates`).
- **Repair of imported days** (`garmin_repair_resting_hr.py`, removable):
  `find_candidates()` finds the days by their content (the three-key import
  form of `heart_rates`, no `lastSevenDaysAvgRestingHeartRate` yet), so
  there is no marker in the quality log and a second run finds nothing.
  `repair_resting_hr()` reads the value of the day and the average from the
  day's `source/` file, changes only three places in `raw/`, rebuilds the
  summary and writes both through `garmin_writer.write_day()` (the raw
  backup follows). A day without a `source/` file is reported and left
  unchanged; one failing day never stops the loop. Dry run available. It
  marks the corrected days with `garmin_quality.touch_last_checked()` so the
  MCP cache re-reads them, and saves the quality log once.
- **Trigger**: before Sync Garmin starts, a popup "Data Correction — Backup
  Required" names the number of days (and the days without an original) and
  asks for a backup of the data folder. After "Yes" the sync runs the repair
  as step 3e of `main()` (`GARMIN_RESTING_HR_REPAIR=1`, removed as soon as it
  is read, so it cannot leak into a later run in T3). The popup comes back at
  every Sync Garmin start until no day is left. `daily_update.py` only warns
  with the number of days and goes on — unlike the schema migration it never
  stops the scheduled sync.
- **The repair works on the run's own quality log.** `main()` keeps its
  quality log in memory and saves it again after the sync. The first run on
  a real archive showed that a log loaded by the repair was overwritten by
  that save: `last_checked` of the corrected days was lost and the MCP cache
  kept the old values. `main()` now hands its `quality_data` over, like the
  backfills do.
- **Doc corrections**: schema version in `REFERENCE_INVARIANTS.md`
  (3 → 4); timer modes in `REFERENCE_GARMIN.md` — Bulk Recheck is checked
  first in every cycle, the other six modes rotate (before: "six modes,
  priority from top to bottom").

**New:** `garmin_repair_resting_hr.py` (`find_candidates()`,
`repair_resting_hr()`), `garmin_quality.touch_last_checked()`,
`garmin_collector._run_resting_hr_repair()`,
`PanelArchive._check_resting_hr_repair()`,
`daily_update._check_resting_hr_repair()`,
`GARMIN_RESTING_HR_REPAIR`. Everything that belongs to the repair carries the
marker `RESTING-HR-REPAIR v1.7.5.7`; the removal list is in the module and in
`MAINTENANCE_GARMIN.md`.

**Changed modules:**
- `garmin/garmin_import.py` — mapping above
- `garmin/garmin_repair_resting_hr.py` — new
- `garmin/quality/_maint.py`, `garmin/garmin_quality.py` —
  `touch_last_checked()`
- `garmin/garmin_collector.py` — `_run_resting_hr_repair()`, step 3e
- `app/panel_archive.py` — popup; `app/outputs/sync.py` — passes the trigger
  after "Yes"; `scheduler/daily_update.py` — step 4b, warning only
- `compiler/build_manifest.py`, `run_tests.ps1`, `tests/conftest.py` — new
  module and test file registered
- `tests/test_garmin_import.py`, `tests/test_quality.py`,
  `tests/test_collector.py`, `tests/test_qt_app.py`,
  `tests/test_repair_resting_hr.py` (new)
- `docs/REFERENCE_GARMIN.md`, `docs/REFERENCE_INVARIANTS.md`,
  `docs/REFERENCE_GLOBAL.md`, `docs/MAINTENANCE_GARMIN.md`,
  `docs/MAINTENANCE_GLOBAL.md`, `docs/GLA_GUIDELINES.md`, `README.md`,
  `docs/USER_GUIDE.txt`, `docs/ROADMAP.md`, `docs/VERSION_HISTORY.md`,
  `docs/README_APP.md` (title)
- `version.py` — 1.7.5.7

**Test result:** all suites green, 4467 checks in 36 files
(`test_garmin_import.py` 72/72, `test_quality.py` 449/449,
`test_collector.py` 413/413, `test_repair_resting_hr.py` 39/39 (new),
`test_qt_app.py` 197/197). Checked with single changes made on purpose to a
copy of the code: 27 of them across the repair, the collector step, the
popup, the trigger and the scheduler hint (for example the marker not
written, failed days recorded too, the variable read without removing it, a
"No" counted as "Yes", the quality log not handed over) — each is caught by
the tests. The
end-to-end test of the quality log fails on the code before the fix and
passes after it. Checked on a copy of a real archive: 1821 imported days
found, 1482 of them with a wrong value, all corrected in 106 s (94 s of it
the backups), `raw/`, `summary/`, `source/` and `quality_log.json` as
expected and every other file byte-identical, a second run changed nothing.
Then run by the maintainer through the app on the real archive: 1821 days
corrected without an error in 96 s; after the quality-log fix the MCP cache,
rebuilt once, holds the corrected value for every one of them.

**Not covered:** the export as a source for days without a `source/` file
(those days are reported and stay unchanged); the per-field label
`fields["heart_rates"]` in the quality log is not recalculated; the
popup shows at every sync start while days are left (also after "No"); the
scan runs on the main thread of the GUI (about 2 s, longer with a cold file
cache); `main()` of `daily_update.py` is not run by a test, only its helper.

---

## v1.7.5.6 — Backup Keeps the Current Version of Rewritten Days

The monthly backup ZIPs in `backup/raw/` and `backup/source/` kept the
version of a day from its first backup. A day that was rewritten later
(a backfill, a mirror import, a silo repair, the steps patch of `source/`)
was updated in `raw/` or `source/`, but its ZIP entry stayed old, and the
newer copy in the month folder was dropped at the next consolidation. A
restore would have brought back the version without the backfilled
fields. Force-Refetch had been fixed for this in v1.7.4.0.4, every other
write path had not. The ZIP now follows the file, and archives that
already hold outdated entries are brought up to date automatically.

**What changed:**
- **`backup_raw()` / `backup_source()`**: the consolidation always runs
  against today's real month (before: only with `force=True`), so a
  completed month is packed right away. A file in the month folder is the
  newest copy of its day; it replaces the same-named ZIP entry when its
  bytes differ. An unchanged file writes nothing. The scope stays per
  filename, never a whole month. `force=True` only adds a replace of
  identical content. Both modules are changed identically.
- **`patch_source_field()`** now backs up the patched `source/` file
  (lazy import, a failing backup is a warning and does not fail the
  patch). Before, it never touched the backup at all.
- **Catch-up for existing archives**: `check_raw_stale_backups()` /
  `refresh_raw_backups()` and `check_source_stale_backups()` /
  `refresh_source_backups()` find backup copies that differ from their
  primary file (bytes of the month-folder copy, otherwise CRC32 and size
  of the ZIP entry; nothing is unpacked) and replace them, one ZIP
  rebuild per month. Content-based and idempotent, `raw/` and `source/`
  are never modified, and a file that is not a valid day file is
  reported and never copied over its backup. `main()` runs them as step
  3d, before the login, in every normal run; any error is a warning.
  There is no popup, quality-log marker or environment variable.

**New:** `check_raw_stale_backups()`, `refresh_raw_backups()`,
`check_source_stale_backups()`, `refresh_source_backups()`,
`_run_backup_refresh()`.

**Changed modules:**
- `garmin/garmin_backup.py`, `garmin/garmin_backup_source.py` — rules and
  functions above
- `garmin/garmin_source_writer.py` — `patch_source_field()` backs up
- `garmin/garmin_collector.py` — `_run_backup_refresh()`, step 3d in
  `main()`
- `compiler/build_manifest.py` — signatures of the new functions
- `tests/test_backup.py` (sections 4f3, 4f4; checks that pinned the old
  behaviour turned around), `tests/test_collector.py` (step 3d; backup
  check in the steps and bulk-field backfill), `tests/test_import_mirror.py`,
  `tests/test_silo_repair.py` (one check per write path),
  `tests/test_local_context.py`, `tests/test_garmin_import.py` (checks
  adapted to the month being packed right away)
- `docs/REFERENCE_GARMIN.md`, `docs/REFERENCE_INVARIANTS.md`,
  `docs/MAINTENANCE_GARMIN.md`, `docs/MAINTENANCE_CONTEXT.md`;
  `docs/GLA_GUIDELINES.md` (one line about the GDPR JSON import
  corrected); `docs/VERSION_HISTORY.md` (entries for v1.7.3.3 to
  v1.7.5.6 added, link in the header corrected)
- `version.py` — 1.7.5.6

**Test result:** all suites green, 4399 checks total (`test_backup.py`
270/270, `test_collector.py` 402/402, `test_import_mirror.py` 123/123,
`test_silo_repair.py` 60/60). Five single changes made on purpose to a
copy of the code (comparison by size only, invalid files copied too, no
consolidation after the refresh, month-folder copy not compared, the
step removed from `main()`) are each caught by the tests. Checked on a
copy of a real archive: the check found 1924 outdated `raw` and 57 outdated
`source` backup entries, the refresh replaced all of them, afterwards
every ZIP entry was byte-identical to its file, a second run changed
nothing, and `raw/`, `source/`, `summary/` and `quality_log.json` were
byte-identical to a control run without the step.

**Not covered:** the replaced backup version is not kept (the ZIP follows
the file); if `raw/` is deliberately replaced by an older version, the
catch-up copies that older version over its backup. `regenerate_raw.py`
(a manual tool, also through `write_day()`) has no test of its own. The
step was run through `main()` on a copy, not through the GUI, the timer
or `daily_update.py`.

---

## v1.7.5.5 — Raw Fields and Their Processed Counterparts Point to Each Other

Everyday questions about floors climbed, body weight or intensity minutes
overlap with three raw-passthrough fields reachable through `query_raw`
(`floors`, `daily_weigh_ins`, `intensity_minutes_data`). Those raw
fields are empty in most archives, while `query_health` holds the real
daily value (`floors_climbed`, `body_weight`, `intensity_min_moderate` /
`intensity_min_vigorous`). LLM clients picked `query_raw`, received
`"raw": null` and answered "no data". In the other direction,
`query_health` called with a raw-only name (for example
`lactate_threshold`) returned a bare `unknown field`. Both tools now
point to each other; the fix is server-side, so it does not depend on
how a model reads a tool description.

**What changed:**
- **`query_health`** (and `baselines`, `anomalies`, `correlate`, which
  share its field resolver): a raw-passthrough field name now returns
  `is a raw field -- use query_raw`. For the three fields with a
  processed counterpart the error also names it and returns it as
  `did_you_mean`. The check runs before the near-match step, so
  `intensity_minutes_data` is no longer silently resolved to
  `intensity_min_moderate` (which dropped the vigorous minutes), and
  `body_battery_events` gets the raw pointer instead of three
  `body_battery_*` suggestions.
- **`query_raw`**: for the three paired fields the answer carries
  `_meta.hint` naming the processed counterpart(s), with or without
  values.
- **`query_raw` tool description**: one sentence names the three pairs;
  the statement about days without data is corrected — a day that is not
  in the archive has no entry, an archived day with nothing stored for
  the field returns `"raw": null`.

**New:** `RAW_FIELD_COUNTERPARTS` in `clients/mcp_field_registry.py` (the
three pairs, single source for the resolver error, the answer hint and
the tests; the raw field names themselves still come from
`list_raw_fields("health")`). `_format_counterparts()` in
`clients/mcp_query_common.py` (shared wording for error and hint).

**Changed modules:**
- `clients/mcp_field_registry.py` — `RAW_FIELD_COUNTERPARTS`
- `clients/mcp_query_common.py` — `_format_counterparts()`
- `clients/mcp_health.py` — `resolve_health_field()`: raw-field check
  between the cross-domain checks and the near-match step
- `clients/mcp_server.py` — `query_raw()`: `_meta.hint`; description
- `tests/test_mcp.py` — new sections 21 (resolver pointer), 22
  (`query_raw` hint) and 23 (edge cases: case, empty and padded names,
  raw list empty or missing a registered name, `correlate` with a raw
  name on either side, reverse direction); description pins in 8a-ter
- `version.py` — 1.7.5.5

**Test result:** all suites green, 4321 checks total (`test_mcp.py`
417/417, up from 337). Checked read-only against the real archive
(function calls): `query_health` with `floors`, `intensity_minutes_data`
and `lactate_threshold` returns the new errors, `floors_climbed` and the
alias `hrv` are unchanged, `query_raw` returns the hint for the three
paired fields and none for the rest. Checked with local models in two
runs of the MCP test catalog: asked for floors, body weight or intensity
minutes in plain words, the models reached the processed field in most
runs, where before they mostly stopped at the empty raw field.

**Not covered:** a misspelled raw name at `query_health` (`floor`,
`daily_weigh_in`) is still the generic `unknown field`; a processed name
at `query_raw` (`floors_climbed`, `body_weight`) is an `unknown field`
without a pointer to `query_health`. `resolve_health_field()` now reads
`list_raw_fields("health")` for names that are not health fields, like
`query_raw` already did.

---

## v1.7.5.4 — query_raw Field/Domain Filter, stress_index Alias, Updater Test Port Probe

**Covers the planned versions v1.7.5.2, v1.7.5.3 and v1.7.5.4.** All three
were built in a single step and are released together as v1.7.5.4; there
is no separate v1.7.5.2 or v1.7.5.3 release.

**v1.7.5.2 — `query_raw` applies `field` and `domain`.** `query_raw` now
does what its original description promised: it returns only the requested
raw field and rejects a domain other than `health`. Since v1.7.5.1 its
description stated that both arguments were ignored on the SQLite path
(the only active one); every call returned all cached raw health fields
for the date range. A misspelled field name is handled like in
`query_health`/`query_context`: a single near-match is resolved
automatically and marked in `_meta.field_resolved_from` / `field_used`,
otherwise an error with `did_you_mean` comes back. A domain other than
`health` (`context`, `fit`, anything else) returns a clear error instead
of silently returning health data.

**Found and fixed:**
- **v1.7.5.3** — `"stress_index"` silently resolved to `stress_max`
  through the `difflib` near-match step (string distance only). It is now
  an explicit `HEALTH_FIELD_ALIASES` entry pointing at `stress_avg`.
- **v1.7.5.4** — `tests/test_updater.py` section 4 (the real TCP probe of
  `process_status.is_mcp_running()`) failed with `PermissionError`
  (WinError 10013) whenever a real MCP server was running on
  `MCP_HTTP_PORT` — and its first check ("nothing listening -> False")
  would have been wrong in that situation too. The section now probes a
  free ephemeral port and restores the configured port afterwards;
  verified green with a running server.

**New helper (v1.7.5.2):** `_match_field()` in
`clients/mcp_query_common.py` — the shared near-match step (`difflib`,
cutoff 0.65, auto-resolve on exactly one hit, otherwise error +
`did_you_mean`), extracted from the tail of
`resolve_health_field()`/`resolve_context_field()`. `query_raw` is its
first user; the two existing resolvers still carry their own identical
copy (migration is a separate follow-up).

**Changed modules:**
- `clients/mcp_server.py` — `query_raw()`: domain check, field resolution
  via `_match_field()`, `field` forwarded to the SQLite read; the "Known
  limitation" paragraph is removed from the tool description (v1.7.5.2)
- `clients/mcp_sql.py` — `get_raw_range(date_from, date_to, field=None)`
  (v1.7.5.2)
- `clients/mcp_query_common.py` — `_match_field()` (v1.7.5.2)
- `clients/mcp_field_registry.py` — `HEALTH_FIELD_ALIASES["stress_index"]`
  (v1.7.5.3)
- `tests/test_mcp.py` — the v1.7.5.1 "Ist-Stand" check that pinned the
  ignored arguments is replaced by checks for forwarding, near-match
  resolution, unknown field, ambiguous field, and domain handling; new
  sections for `_match_field()` (including parity checks against
  `resolve_health_field()`) and for the `get_raw_range()` field filter
  (v1.7.5.2); `stress_index` added to the alias checks (v1.7.5.3)
- `tests/test_updater.py` — section 4 uses a free port (v1.7.5.4)
- `version.py` — 1.7.5.4

**Test result:** all suites green, 4241 checks total (`test_mcp.py`
337/337, `test_updater.py` 93/93, `test_static.py` 17/17 included).
Checked against a running MCP server with nine `query_raw` calls over 42
days of the real archive (exact field, near-match, upper case, a second
field, unknown field, ambiguous field, domain `context`/`fit`/`health`):
all answered as described above. Not covered: migrating
`resolve_health_field()`/`resolve_context_field()` to `_match_field()`.

---

## v1.7.5.1 — MCP Tool Descriptions: Agent-Facing Cleanup

Glama's automated TDQS review (Sep 2026) rated `query_context` C,
`query_health` B and `query_raw` B: the docstrings the MCP SDK exposes as
tool descriptions carried the full session-by-session engineering history
(version numbers, internal file and note references), and gave an LLM
client little guidance on when to use which tool. Each affected docstring
is now split in two: a short, agent-facing description (what the tool
does, parameter formats, which sibling tool to use instead, real limits
and result shape) and the original history, moved verbatim into a `#`
comment block above the function. No behaviour change in the five tools'
bodies.

Description size: `query_context` ~5000 → 924 characters, `query_health`
~5500 → 1127, `query_raw` 1186, `list_available_fields` 874,
`get_archive_metadata` 1319. `baselines`/`anomalies`/`gaps`/`correlate`
were already short and are unchanged.

**Found and fixed while checking the descriptions against the real
behaviour:**
- `list_available_fields()` advertised 14 `metadata_kinds`, but
  `get_archive_metadata()` accepts nine on the SQLite path — the other
  five (`daily_log_filenames`, `fail_log_filenames`, `recent_log_filenames`,
  `raw_file_hashes`, `context_resync_pending`) are registered for the
  internal sync only and raised `ValueError`. The MCP overview now lists
  only the nine usable kinds; `gateway_map.list_metadata_kinds()` keeps
  its full default via a new `include_internal` parameter.
- The raw-passthrough fields of `query_raw` were not discoverable through
  any MCP tool; the description now names them.
- "Raw" was described as "unprocessed" in several places. `raw/` is the
  normalized silo, but `normalize()` is an identity for API-fetched days,
  so the accurate wording is "as archived in `raw/`, without value
  extraction" (reserve "unmodified" for `source/`). Reworded in
  `REFERENCE_BROKER.md`, `REFERENCE_GARMIN.md` and the `get_raw()`
  docstrings.
- The old `query_health` text still described `steps` as an alias for
  `steps_series`; since v1.7.1.12 it is an ambiguous name answered with a
  `did_you_mean` list. The description follows the current behaviour.
- `query_raw`'s old description promised `field`/`domain` filtering that
  the SQLite path (the only active one) does not apply. The description
  now states this limitation; the filter itself is still ROADMAP
  v1.7.5.2.

**Changed modules:**
- `clients/mcp_context.py`, `clients/mcp_health.py`,
  `clients/mcp_server.py` — tool descriptions split as described above
  (`query_context`, `query_health`, `query_raw`, `list_available_fields`,
  `get_archive_metadata`)
- `maps/gateway_map.py` — `list_metadata_kinds(include_internal=True)`,
  `_INTERNAL_ONLY_KINDS`
- `maps/mcp_map.py` — `list_available_fields()` lists only the nine
  LLM-facing metadata kinds
- `maps/garmin_health_map.py` — `get_raw()` docstring and one comment
  reworded
- `docs/REFERENCE_MCP.md`, `docs/REFERENCE_BROKER.md`,
  `docs/REFERENCE_GARMIN.md` — `metadata_kinds` note, "raw" wording
- `tests/test_mcp.py`, `tests/test_broker.py` — new checks: every tool
  description is non-empty, at most 2000 characters and free of internal
  references; `query_raw` names exactly the registered raw fields;
  `get_archive_metadata` names exactly its nine kinds; sibling-tool
  pointers are present; the overview lists only kinds the SQLite path
  accepts

**Test result:** all suites green, 4211 checks total (`test_mcp.py`
307/307, `test_broker.py` 143/143, `test_static.py` 17/17,
`test_updater.py` 93/93 included). The new description checks were
mutation-checked (injected note references, version numbers, module names,
a removed and a renamed raw field, an over-long text — all detected).
Checked against a running MCP server with 17 read-only protocol calls
(all 11 tools list with the new descriptions, error cases return
structured results). Whether the shorter texts steer small local models
better has not been measured yet.

---

## v1.7.5 — MCP Statistical Support Functions

Two new statistical capabilities for the MCP layer, split by computation
timing. **Block A** (precomputed at sync time): rolling 90-day baseline
and statistical reference range (`baseline_avg +/- 3` standard
deviations) per health field/day, plus anomaly/streak detection and gap
detection extended from context-only to health. **Block B** (computed at
query time, new `clients/mcp_stats.py` module): Pearson and Spearman
correlation with lag support (-7 to +7 days) between any two fields,
health or context, any combination — e.g. "does pollen affect my HRV",
computed fresh per call, no new cache.

New MCP tools: `baselines(field, date_from, date_to)`,
`anomalies(field, date_from, date_to)`, `gaps(domain, date_from, date_to)`,
`correlate(field_a, field_b, date_from, date_to, lag_days=0)`.

**Cache-staleness fix shipped with Block A:** the existing SQLite cache
only rebuilt a day's row when that day's own `quality_log` `compare_value`
changed — insufficient for a rolling baseline that depends on the
preceding 90 days, not just its own day. Fixed by always recomputing the
last 140 days' baselines on every sync pass rather than relying on
per-day diffing.

**Found and fixed during a real-archive/real-LLM sanity run (unit tests
with mocked data alone missed both):**
- `_sync_health_baselines()` crashed on categorical health fields
  (`sleep_score_feedback`, `hrv_status`, etc. — non-numeric values
  can't go through `statistics.mean()`/`stdev()`). Fixed by filtering
  to numeric, non-bool values before computing.
- `baselines()`/`anomalies()` had no field-alias resolution at all,
  unlike `query_health()` — a real multi-model test run showed this
  silently failing for the large majority of HRV/Body-Battery requests
  (models naturally said "hrv"/"body_battery", not the canonical field
  names). Fixed by extracting the existing alias/ambiguity/cross-domain/
  near-match logic out of `query_health()`/`query_context()` into
  reusable `resolve_health_field()`/`resolve_context_field()` functions,
  now called by `baselines()`/`anomalies()`/`correlate()` as well.
  Also found and fixed in the same pass: an uppercase field name
  ("HRV") didn't resolve even though the lowercase form did — both
  resolvers now normalize case first.
- `correlate()`'s own first implementation assumed context fields
  always return in one flattened shape; `_fetch_context_field()` only
  returns that shape for the `wind_speed_max` source-collision case,
  nesting one level deeper by source for every other field. Every
  cross-domain (Health x Context) correlation silently returned
  `data_points: 0` until fixed via a new `_extract_context_values()`
  helper handling both shapes.

**New modules:**
- `clients/mcp_stats.py` — `baselines()`, `anomalies()`, `gaps()`,
  `correlate()`
- New `mcp_test/` question catalogs: `question_catalog_blockA_stats_full.py`
  (14 questions), `question_catalog_blockB_correlate_full.py` (9 questions)

**Changed modules:**
- `clients/mcp_sql.py` — new `mcp_health_baselines` table,
  `upsert_health_baseline()`/`get_health_baselines_range()`, gap-detection
  helpers (`_compute_health_gaps()`/`_compute_context_gaps()`/
  `get_gaps_range()`)
- `clients/mcp_update.py` — `_sync_health_baselines()` wired into
  `sync_all()`
- `clients/mcp_health.py` — `resolve_health_field()` extracted; case
  normalization
- `clients/mcp_context.py` — `resolve_context_field()` extracted; case
  normalization
- `clients/mcp_server.py` — four new tool registrations (`baselines`,
  `anomalies`, `gaps`, `correlate`)
- `compiler/build_manifest.py` — `clients/mcp_stats.py` added
  (SHARED_SCRIPTS + signatures)
- `docs/REFERENCE_MCP.md`, `docs/MAINTENANCE_GLOBAL.md`,
  `docs/USER_GUIDE.txt` — new tool documentation
- `version.py` — `1.7.4.0.4` → `1.7.5`

**Test result:** all 34 suites green, 4177 checks total
(`test_mcp.py` 275/275, `test_static.py` 17/17, `test_updater.py`
93/93 included). Real end-to-end verification against a live archive
plus three real multi-model LLM test runs (Läufe 25/25-2/26, 3-5
Ollama models x 2 prompt variants each) using the two new question
catalogs — full detail in `mcp_test/MCP_TESTLAUF_BERICHT_FINAL.md`
Teil F and `mcp_test/Stuff/reports/lauf25-26_report_v175_blockA-blockB-statistik-tools.md`.

---

## v1.7.4.0.4 — Mutation Testing Follow-Up: Six Behaviour Fixes

v1.7.4.0.3 closed the test gaps a mutation test found in `src/garmin/`
without changing production code; this round fixes the six real gaps
that round's tests pinned as "current behaviour, not yet changed"
(ROADMAP v1.7.4.1–v1.7.4.6). Each fix extends its own test contract —
not just "doesn't break", but actually proves the new behaviour.

**Quality Log — recovery from an unreadable file:** `_load_quality_log()`
(`garmin/quality/_io.py`) used to silently start from an empty log if
`quality_log.json` couldn't be parsed. It now saves a copy to
`AUTORESTORE_DIR` first, then tries `restore_quality_log()` from the
newest monthly backup (the same path a checksum mismatch already took);
only if no valid backup exists does it fall back to the old behaviour.
`integrity_warnings` is set in every case, including — after a design
correction during implementation — for an unparsable `date` on any
entry, checked on every load (not just once per sync) so the Archive
Info panel's warning stays visible. `backup_quality_log()` now also
refuses to overwrite a monthly snapshot with a log that has less than
half its day count.

**Backup — Force-Refetch now updates the consolidated ZIP:**
`backup_raw(date, force=True)` / `backup_source(date, force=True)`
always consolidated against the month of the fetched day itself, which
that same consolidation step then skips as "already current month" —
the force-replace branch was unreachable. Fixed identically in both
`garmin_backup.py` and `garmin_backup_source.py`.

**Mirror import — path validation and earlier date checks:** a
container-supplied relative path that resolves outside `base_dir` now
aborts the whole import (`_PathTraversalError`, fail-closed — a security
signal, not an ordinary data error) instead of silently writing through
it; the date is validated before any write instead of after; a stray
`.tmp` file in the container is excluded from classification.

**Collector — honest handling of bad quality-log entries and session
limits:** `main()` now skips quality-log entries with an unparsable date
when building its date sets, instead of letting `date.fromisoformat()`
crash; a negative `GARMIN_MAX_DAYS_PER_SESSION` is rejected with a clear
error instead of silently being treated as "unlimited"; a day can no
longer be counted twice in one session; `_set_first_day()` skips a
malformed device `first_used` value (logged) instead of accepting it
and crashing a later `date.fromisoformat()`.

**Schema migration — `raw/` stays untouched:** `_run_schema_migration()`
recomputes and rewrites only `summary/` via a new `write_summary_only()`
(`garmin_writer.py`), never `raw/` — `raw/` is historically frozen, only
`summary/` is allowed to reflect a newer `normalize()`.

**GDPR / bulk import — downgrade protection, malformed entries, stop
respected:** `run_import()` now checks the stop event first in its loop
(an import can actually be aborted mid-way); validates each day's date
before any write (`except (ValueError, TypeError)` — a non-string date
from a malformed export entry no longer crashes it); and reuses
`_check_downgrade()` so an existing day that isn't worse than the
imported one is protected, including equal quality from a non-API
source. `garmin_import.py`'s four bulk-entry loops (UDS/Sleep/Readiness/
Activities) now skip a malformed (non-object) entry with a warning
instead of crashing.

**Found and fixed during implementation, not part of the original six:**
a checksum computed before migration defaults were applied vs. after
caused a false mismatch (and a spurious restore) for any day entry
without an explicit `source` field — fixed in `_compute_checksum()`
(`source` now defaults to `"legacy"`, matching the load migration); a
flaky test in `test_collector.py` (`LOG_FAIL_DIR` wasn't isolated like
its neighbours, causing intermittent cross-test log collisions) is now
isolated like the rest.

**Changed modules:**
- `garmin/quality/_io.py` — `_is_parseable_date()`, `_save_unreadable_log()`,
  rebuilt `_load_quality_log()` except-branch, `_compute_checksum()`
  `source` default fix
- `garmin/quality/_maint.py` — `_set_first_day()` device-date validation
- `garmin/garmin_backup.py`, `garmin/garmin_backup_source.py` —
  Force-Refetch consolidation month fix; data-loss guard in
  `backup_quality_log()`
- `garmin/garmin_import_mirror.py` — `_PathTraversalError`,
  `_safe_container_path()`, earlier date validation in both raw-import
  variants
- `garmin/garmin_container.py` — `.tmp` exclusion in `_classify_file()`
- `garmin/garmin_collector.py` — `_valid_dated_entries()`, session-limit
  guard, `_day_counted`, `run_import()` stop-check ordering, date
  validation, downgrade protection
- `garmin/garmin_writer.py` — new `write_summary_only()`
- `garmin/garmin_import.py` — malformed-entry guards in all four bulk
  loops
- `tests/test_quality.py`, `test_backup.py`, `test_container_mirror.py`,
  `test_import_mirror.py`, `test_collector.py`, `test_writer.py`,
  `test_garmin_import.py`, `test_static.py` — extended to pin the new
  behaviour, not just to avoid breaking on it

**Test result:** all 27 suites green, repeated runs (incl. 8× for the
previously flaky test) — no regressions.

---

## v1.7.4.0.3 — mutation testing of `src/garmin/`: closing the test gaps (no release)

A mutation test (Cosmic Ray, run locally) over `src/garmin/` showed which
deliberate code changes the tests do not notice: the first run caught
4 090 of 5 713 mutants (71.7 %) and left 1 420 real gaps. This entry
collects the tests added to close them, module by module. No production
code changes.

**Added (`test_validator.py`, `test_normalizer.py`, `test_basics.py`):**
the validator's value-range checks now run through the real
`assess_quality` (the simulated checks in the old section 14 tested
nothing and were removed); the normalizer is covered by a table of
complete expected results for every field and fallback; `garmin_utils`
and the date helpers are covered at their boundaries (e.g. the
second/millisecond switch at 1e11).

**Added (`test_container_mirror.py`, `test_import_mirror.py`,
`test_backup.py`, `test_source_writer.py`):** the container format is
checked against an independent reader (hashlib / hmac / zlib / AES-GCM),
not against its own writer; mirror, import-from-mirror and backup
(monthly archives, source backups, force overwrite, error paths) are
checked down to counters, log lines and the exact files written;
`garmin_source_writer` and `garmin_source_quality` reach 100 %.

**Added (`test_silo_check.py`, `test_silo_repair.py`,
`test_garmin_import.py`, `test_writer.py`):** the silo checks and repair
steps, the bulk import (ZIP and folder, malformed entries) and the byte
format of the written raw and summary files (2-space JSON, UTF-8, line
ends normalized on Windows).

**Added (`test_quality.py`, 176 → 437 checks):** `_assess`, `_io`,
`_maint`, `_stats` and `_scan` of the quality log are covered by tables
of expected labels, field qualities, save/load/backup paths, the
`recheck` / `attempts` bookkeeping, statistics and rounding, and the
scan for failed days.

**Added (`test_collector.py`, 228 → 383 checks):** the whole collector
flow — `_fetch_and_assess`, `run_import`, session logs, self-healing,
schema migration, Force-Refetch preview and commit, the source / steps /
bulk-field backfills, the capability scan, and `main()` from the entry
points through the date list, session limit, downgrade guard, device
lookup and the end-of-run source backup backfill.

**Added (`test_basics.py`, `test_api.py`, `test_api_capability.py`,
`test_live_fetch.py`):** `garmin_config` (environment variables and the
MCP server config file, loaded with a fake home), `resolve_date_range`,
login paths and log lines of `garmin_api`, the capability config file,
and the counters and messages of `fetch_live`.

**Added (`test_force_refetch.py`, `test_security.py`):** snapshot and
restore failure paths, unserializable values in the field comparison,
and the whole security layer: key storage and derivation (compared with
an independent PBKDF2 calculation), the token folder clean-up with its
retries, save / load / clear of the encrypted token, and the token event
log (exact file text, MFA block detection).

**Added (`test_redact.py`, new, 22 checks):** `garmin_redact` — which
masks the Garmin e-mail address and password in every log sink — had no
tests at all. Registered in `run_tests.ps1`, `tests/conftest.py` and the
test tables in `MAINTENANCE_GLOBAL.md` / `MAINTENANCE_GARMIN.md`.

**Findings pinned as current behaviour (not changed):** `run_import`
writes a day to `raw/` before checking its date, and never checks the
stop event; a negative `MAX_DAYS_PER_SESSION` cuts off the last missing
day instead of meaning "unlimited"; `parse_device_date("0")` and
`parse_device_date(0)` disagree; `_set_first_day` accepts any device
value except "unknown"; if the password is part of the e-mail address,
the domain stays readable in the log after masking.

**Verification:** the final measurement over all modules (6 081 mutants)
caught 5 796; the 277 survivors were 129 documented equivalent mutants
(changes that cannot alter any observable behaviour) and 148 real gaps
in `garmin_security`, `garmin_force_refetch` and `quality/_fieldhash`
(these had been missing from the first run), which were then closed and
re-measured per module (`garmin_security` 292 / 293, `garmin_force_refetch`
63 / 63, `quality/_fieldhash` 14 / 14). About 130 documented equivalent
survivors remain. The full suite (`run_tests.ps1`) runs green, 35 files;
`ruff` clean.

## v1.7.4.0.2 — tests for the archive core: writer and validator failure paths (no release)

A coverage measurement (v1.7.4.0.1, `run_coverage.ps1`) put `src/garmin/`
at 70 % without the Easter-Egg module, with the gaps concentrated in
error and restore paths of the modules that decide whether the archive
stays intact. This entry collects the tests added to close them, module
by module. No production code changes.

**Added (`tests/test_local.py`, Section 5b — `garmin_writer` failure
paths):** a failed `write_day()` must never half-write. With a day
already archived, a summary that cannot be stored as JSON now makes
`write_day()` return `False` while the archived raw and summary files stay
byte-identical and no `.tmp` file is left behind; the same for a day that
was never archived (neither file appears). A failing cleanup (`OSError` on
`unlink`) does not crash. A failing or missing backup trigger
(`garmin_backup.backup_raw` raising, or the module not importable) does not
fail the write. `read_summary()` is tested for a valid and for a corrupt
file (before: only the missing-file case). `garmin_writer.py` went from
69 % to 100 % line coverage.

**Added (`tests/test_local.py`, Section 9b — `garmin_validator` schema
load failures):** the validator must fail closed when its schema cannot
be loaded. Until now the "no schema" test set the in-memory schema to `{}`
by hand; the actual load failures were never exercised. The schema file
missing, a JSON file without `fields`, a JSON list instead of an object
and corrupt JSON each leave the version at `unknown` and make `validate()`
return `critical`; the real schema is restored afterwards. A non-numeric
sub-field value (`heart_rates.restingHeartRate = "abc"`) is skipped by the
range check without a crash. `garmin_validator.py` went from 86 % to 99 %
(the remaining line is a debug log branch).

**Verification:** `test_local.py` 811 → 837 checks, all passing; `ruff`
clean. Against a scratch copy, three deliberate regressions each fail the
suite (writer writing straight to the final file instead of via a temp
file; validator leaving the schema in place after a failed load; validator
returning `ok` instead of `critical` without a schema).

## v1.7.4.0.1 — run_tests.ps1 exit code, requirements.txt pins, security documentation, landing page escape and regression test, build test gate, coverage script (no release)

`run_tests.ps1` now ends with an exit code: 0 when every suite ran
cleanly, 1 when at least one suite failed, crashed, could not be
started, or produced no recognizable result. Until now the script always
exited 0 and only printed per-suite lines. A suite that crashed before
printing its summary (shown as "Ergebnis nicht erkannt") or a pytest run
with errors but no failures ("1 passed, 1 error" is reported as
`0 failed` in the summary line) could therefore not be told apart from a
green run by anything reading the exit code or the
`N checks — M passed, F failed` lines — including the `test-suite.yml`
post-step from v1.7.3.4, which only counted lines in that format. This
supersedes the v1.7.3.4 note that the script never sets a non-zero exit
code.

**Changed (`run_tests.ps1`):** `$LASTEXITCODE` is captured after each
suite (reset to `$null` first, so a command that cannot be started does
not inherit the previous suite's code). Failed suites are collected as
`<suite> (Exit N)`, `(nicht gestartet)` or `(Ergebnis nicht erkannt)`.
All suites still run to the end. A `FEHLGESCHLAGEN: ...` line is then
written **after** the `ZUSAMMENFASSUNG` block, whose format is unchanged,
and the script exits 0 or 1. The "Run test suite" step in
`test-suite.yml` now fails on its own; the log-parsing post-step stays
and is redundant for now.

**Changed (`requirements.txt`):**
- `openpyxl`, `keyring`, `cryptography`, `requests` are now range-pinned
  to the major version in use (e.g. `cryptography>=46,<47`), the same
  style as `anthropic` / `openai`. `garminconnect` stays unpinned on
  purpose, to keep following Garmin API changes.
- `PyQt6` and `PyQt6-WebEngine` (runtime, bundled into the EXE; the
  latter ships Chromium) are range-pinned to the minor version in use
  (`>=6.11,<6.12`) and moved out of the "Development / testing only"
  block, whose label did not apply to them.
- `vulture` is range-pinned (`>=2.16,<3`) because `vulture-check.yml` is
  a hard CI gate that a new major could flip without any code change.
- `pywin32==311` gained the marker `; sys_platform == "win32"`, so pip
  and `pip-audit` can resolve the file on Linux CI (the CVE workflow's
  `pip-audit -r requirements.txt` otherwise cannot resolve it there).

**Changed (`compiler/build_all.py`):** the pre-build test gate no longer
lists seven suites by hand; it runs `run_tests.ps1` once and aborts on
its exit code. That closes a drift: `test_updater.py` and the seven
pytest suites were in `run_tests.ps1` but never in `build_all.py`'s gate,
so a release build could ship with them failing (only `test_qt_app.py`
had its own gate, in the local launchers `bat/run_build_all.bat` and
`bat/run_build_all_-_check_deps.bat` and, as an own stage, the Build
GUI `compiler/build_gui.py`; all three lost that pytest step, since the
gate now covers it). All 16 suites now gate the build; the post-build steps (`test_build_output.py`,
T3.1 self-test, `test_app_logic.py`) are unchanged. `run_and_tee()`
gained optional `cwd` / `env_extra` parameters; the gate runs from `src/`
with `QT_QPA_PLATFORM=offscreen` unless the variable is already set.
Verified by calling the gate command through the new `run_and_tee()` from
another working directory (exit 0, 16 suites) and with a scratch set of
failing suites (exit 1). A full `build_all.py` build was not run.

**Changed (`layouts/garmin_mobile_landing.py`):** the device name from
`device_table.json` (the model name Garmin reports) was inserted into the
landing page's device table via `innerHTML` without escaping. The page's
JavaScript now escapes it (new `esc()` helper); the other cells hold dates
and numbers from the app's own logic and are unchanged. A second sink
is closed in `_render_html()`: the status data is embedded as JSON in a
`<script>` block, and `json.dumps` does not escape `<`, so a device name
containing `</script>` ended the block and ran code. `<` is now written
as `<`. Checked by rendering the page with hostile device names
(`<img onerror>`, `</script><script>`, `<!--<script>`) in a real browser
(headless Edge): all are shown as text and none is executed; the
`</script>` case did execute before this change.

**Changed (`tests/test_dashboard.py`):** the suite crashed in a fresh
checkout (CI): `layouts/plotly.min.js` is not part of the repository
(`build_all.py` fetches it) and, since v1.6.0.4.4, `get_plotly_script()`
raises instead of falling back to the CDN. The first CI run after the
exit-code change (run #10) showed the crash, which the old log-parsing
step would have let through. The test now substitutes a small stub for
`dash_layout_html.get_plotly_script` only when the real bundle is
absent, so local runs keep rendering with the real file. Verified in a
copy of `src/` without the bundle (471 / 471, exit 0; before: crash,
exit 1) and in the working folder with it (471 / 471).

**Added (`tests/test_dashboard.py`, Section 21):** regression test for the
landing page escaping above. It renders `_render_html()` with a hostile
device name and integrity text (`</script><img ...>`) and checks that
nothing appears raw in the HTML, that no extra `</script>` tag appears,
that `<` is written as `\u003c` inside the status JSON, that the JSON still
round-trips the original text, and that the page script escapes the
device name. `garmin_mobile_landing.py` had no test before (0 % coverage).
476 / 476 checks; the first three checks fail against the old, unescaped
output.

**Added (`run_coverage.ps1`, `.coveragerc`):** measures line coverage over
all suites listed in `run_tests.ps1` (the list is read from that file, not
duplicated) and writes `coverage_out/coverage_report.log`; `-Html` adds an
HTML report. Measurement only — no gate, no minimum quota, `run_tests.ps1`
and the build are unchanged. First measurement: 59 % of 17 331 statements;
GUI code (`app/popups`, `panel_*`) is lowest, the cloud chat, export and
dashboard layers are mostly above 90 %.

**Added (`tests/test_updater.py`):** four checks closing gaps found by a
mutation-testing pilot (Cosmic Ray, run in a scratch copy, not part of the
repository). Of 126 mutations of `updater.py`, 20 went unnoticed; 17 were
harmless (read chunk size, timeouts, cleanup flag). Three showed real test
gaps: the checksum test only rejected a mismatch where the computed digest
sorts above the published one (a change from `!=` to `>` still passed), and
`resolve_release_asset()` was only tested with one asset order and with
identical string literals (a change to `>=` or `is` still passed). New
checks: a mismatching digest that sorts above the real one is rejected and
cleaned up; an asset is found even when an alphabetically later name is
listed before it; names match by value, not by object identity. The three
mutations now fail the suite (89 → 93 checks, all passing). The code in
`updater.py` is unchanged.

**Changed (documentation):**
- `SECURITY.md` — new sections "Cloud LLM Chat (optional)", "MCP Server",
  "Self-Update" and "Network Connections"; "Plaintext Archive" extended to
  `chats/`, `sqlite/mcp_cache.db` and Export Layer output; "Out of Scope"
  extended (cloud LLM providers, GitHub). The old statement "no
  third-party services beyond the external APIs listed in Out of Scope"
  is replaced, since the cloud Chat backend, the self-updater and the MCP
  port were not covered by it. The file now states plainly that the MCP
  server has no authentication and that the update checksum comes from
  the same release channel as the ZIP.
- `README.md` — "the Ollama backend stays fully local, always" corrected:
  local Ollama models stay local, but an Ollama cloud model (name ending
  in `-cloud`) is processed on Ollama's servers. "Ollama (fully local,
  default)" became "Ollama (local models, default)".
- `USER_GUIDE.txt` — same correction so the docs do not drift apart:
  "All data stays local. No cloud, no third-party services." now points to
  the connections listed in `SECURITY.md`, and the Chat backend entry for
  Ollama no longer says "Fully local" without the Ollama-cloud-model
  caveat.
- `README_APP.md` — the Chat/AI section no longer says "all options run
  entirely on your machine — your data never leaves your PC"; it now
  limits that to local models and names cloud backends and Ollama cloud
  models as the exception. The warning box counts an Ollama cloud model
  as a cloud service.
- `index.html` — "No data leaves your machine unless you export it
  yourself" became "Your health data leaves your machine only if you
  export it or choose the optional Cloud chat backend (Anthropic or
  OpenAI)"; "No cloud" in the meta and Open Graph descriptions became
  "No cloud required".
- `GLA_GUIDELINES.md`, `MAINTENANCE_GLOBAL.md`, `REFERENCE_GLOBAL.md` —
  the description of the pre-build test gate, of the two build
  launchers and of the Build GUI now says `build_all.py` runs
  `run_tests.ps1`.
- `ROADMAP.md` — the "Not planned" entry for code signing no longer
  says "decision-gated on commercial scope" (no longer true) and no
  longer points to `TODO_HARDENING.md` D1, which is not part of the
  repository. It now states the actual situation: EXEs are unsigned,
  SmartScreen may warn on first run, Mark-of-the-Web stripping and the
  SHA-256 check of automatic updates are the existing mitigations, and
  signing will be revisited if the warning proves to be a real barrier.

**Verification:** scratch run of `run_tests.ps1` with fake suites
(passing, failing, crash before summary, unrecognized output, pytest
collection error, pytest fixture error, missing command): exit 1 with
every failure case listed, passing suites not listed; all-green scratch
run: exit 0. Full real run: 16 suites, 2665 checks, 0 failed, exit 0.

## v1.7.4 — Export Layer

New output layer parallel to the Dashboard Layer: `exports/` reads
archive data exclusively through the Broker Layer (via a new shared
cache layer, see below) and writes it to external formats — JSON, CSV,
and InfluxDB Line Protocol adapters shipped. GLA now works as local
data infrastructure other tools can consume (e.g. `garmin-grafana` via
the InfluxDB adapter) instead of re-fetching from the Garmin API, where
intraday data of older days may not be reachable via the API any more
(Garmin does not delete it; the assumed "~120 days" limit was refuted on
2026-09-26, see v1.7.3). GUI gained a new "Export Data"
panel (per-adapter grid: Health/Context/Metadata toggles) plus
optional inclusion in the daily sync run ("Update on Sync").

**Shared Cache Layer:** rather than building a second SQLite cache
redundant with the existing ~200 MB MCP cache, `clients/mcp_sql.py` /
`mcp_update.py` now serve both MCP and Export as shared infrastructure.
`export_common.collect()` reads via `mcp_sql.get_health_range()` /
`get_context_range()` / `get_metadata_range()` instead of enumerating
fields through `gateway_map` directly; `export_runner.build()` triggers
`mcp_update.sync_all()` once per export run to keep the cache current
(non-fatal on failure — export falls back to the existing cache state).
Concurrent cache access from `mcp_server.py`, the GUI, and
`daily_update.py` is handled via `PRAGMA busy_timeout=10000` rather
than a dedicated cross-process lock.

**Also fixed in this session, unrelated to Export itself:**
- "Update Live" (in-process live fetch) ignored the Advanced Settings
  request-delay range, always using the 5.0–20.0s hardcoded fallback —
  `app/outputs/sync.py::run_live_fetch()` was missing the two env-var
  writes that the subprocess-based sync path already had.
- Heatmap dashboard: five of six tabs rendered at a fixed, too-narrow
  width after switching tabs, because Plotly sized them while hidden
  (`display:none` → `offsetWidth = 0`). Fixed by resizing the panel
  explicitly on tab activation.
- Export Data never ran in the headless `daily_update.exe` Daily Sync —
  its settings key was dropped by a scheduler-only allow-list before
  `_run_export()` ever saw it, silently, with no log trace. The
  allow-list is gone; the scheduler now reads the same settings as the
  GUI.
- Dashboards built by Daily Sync ignored the "Export Dashboard Range"
  setting: the GUI button built 90 days (a glob typo), `daily_update.exe`
  the full archive. All three build paths (Create Dashboards popup, GUI
  Daily Sync, `daily_update.exe`) now share one helper — settings range,
  empty = last 30 days.
- `RedactFilter` turned a dict log argument into its keys, causing a
  "Logging error" traceback (e.g. on the export cache-sync summary line)
  and losing that log line. Dict arguments are now redacted value-wise.
- `garmin_health_map.py` logged a "no usable GMT/Local offset pair"
  warning once per intraday field instead of once per affected day —
  flooded the daily log for archive days lacking timezone metadata.
  Now deduped to one warning per day.

**Deferred, not discarded:** Open mHealth / IEEE 1752.1 export format
(researched — most of GLA's proprietary metrics, e.g. HRV, have no
schema in either standard; revisit if a concrete consuming tool shows
up, or once IEEE P1752.2 covers more domains). Parquet adapter
(overlaps with CSV at current archive sizes; revisit if a real
large-archive or tooling need appears).

**New modules:**
- `exports/export_common.py`, `exports/export_runner.py`
- `exports/export_adapters/json_adapter.py`, `csv_adapter.py`,
  `influxdb_adapter.py`
- `app/popups/export_data.py`, `app/popups/_export_build.py`
- `tests/test_export.py` (45 checks, edge-case focus + real-SQLite
  integration section)

**Changed modules:**
- `maps/gateway_map.py` — new `list_fields(domain=None)`, shared
  `_fanout()` helper extracted for `get()`/`get_raw()`/
  `list_raw_fields()`/`list_fields()`
- `app/panel_outputs.py` — "Export" section renamed to "Dashboards"
  ("Create Reports" → "Create Dashboards"); new "Export Data" section
- `app/popups/dashboard_create.py` — window/dialog titles renamed to
  match
- `app/panel_settings.py` — "Export Date Range" → "Export Dashboard
  Range", corrected hint text
- `scheduler/daily_update.py` — `_setup_paths()` fix, `_run_export()`
  wired in as step 10.5, three 3-digit-year glob fixes
- `app/outputs/sync.py` — `run_live_fetch()` now forwards the
  request-delay settings to the live-fetch env
- `layouts/render/heatmap.py` — `showComplexTab()` resizes the
  activated panel
- `support-tools/demo-export/generate_demo_archive.py` — generates
  `quality_log.json`
- `compiler/build_manifest.py` — `exports/` package added
  (SHARED_SCRIPTS + signatures)
- `version.py` — `1.7.3.4` → `1.7.4`

**Test result:** all suites green (`test_broker.py` 141/141,
`test_qt_app.py` 187/187, `test_updater.py` 89/89,
`test_build_output.py` 661/661, `test_mcp.py` 231/231,
`test_static.py` 17/17, `test_export.py` 45/45). Real end-to-end runs
against a live archive for JSON, CSV, and InfluxDB adapters.

---

## v1.7.3.4 — CI/CD: automated tests, dead-code/CVE gates, manual release build

First real automated CI/CD for the repo — closes the "Test suite &
CI/CD" item that had sat under ROADMAP.md's "Under consideration"
since it was deliberately deferred with no timeline.

**New GitHub Actions workflows (all on `main`, ubuntu-latest unless noted):**
- `test-suite.yml` — runs `run_tests.ps1` (all 15 suites) on
  `windows-latest` on every push to `main`. `run_tests.ps1` itself
  never sets a non-zero exit code on a failing suite (no
  `$LASTEXITCODE` check anywhere in the script) — added a post-step
  that parses `test_all_log.txt`'s per-suite summary and fails the job
  if any suite reports a failure, so the check is actually meaningful
  rather than always green. Not a merge gate by design (pushes to
  `main` are already tested locally first) — purpose is public
  transparency, real results visible on every push.
- `vulture-check.yml` — gates on `check_vulture.py`'s exit code
  (dead-code findings after whitelist filtering). Precondition — full
  triage of the Vulture TODO list — already satisfied by v1.7.3.3.
- `cve-check.yml` — report-only (mirrors `license-scan.yml`'s
  artifact-upload pattern); `check_cve_whitelist.py` always exits 0 by
  design, so this can never fail the job, only surface findings. Runs
  on push plus a weekly cron (new CVEs can surface without a code
  change).
- `build-release.yml` — `workflow_dispatch`-only (manual, one click —
  not every push should cut a release). Runs the full local build
  pipeline unchanged (`build_all.py`'s tests + Target 2 + Target 3 +
  post-build validation) via a new CI-only entry point,
  `compiler/build_all_github.py`; only on success, publishes a GitHub
  Release (tag `vX.Y.Z` from `version.py`) with the four build outputs
  as assets. Release notes default to the HEAD commit's message body,
  overridable via a workflow input; a second input picks
  pre-release/latest.
- `license-scan.yml` trigger switched from `workflow_dispatch`-only to
  push/`main`, matching the other three.

**Bug fixed (pre-existing, surfaced by the new Vulture CI gate):**
`vulture_whitelist.py`'s keys use Windows backslash path separators
(the file's own docstring says so — it was built from a local Windows
run), but Vulture on the Linux CI runner reports forward slashes.
`check_vulture.py`'s `filter_whitelisted()` did an exact-tuple match,
so every whitelist entry with a subdirectory silently failed to match
on Linux — the first CI run showed 60 "new" findings that were all
already-documented false positives. Fixed by normalizing both sides to
forward slashes before comparing; verified not to change matching
behavior on Windows (backslash→slash cancels out identically on both
sides).

**Two Windows cp1252 encoding bugs found on the first real
`build-release.yml` run (v1.7.3.3 test pre-release, since deleted):**
the release notes (derived from `git log -1 --pretty=%B`) had em-dashes
mangled to `â€”` because the subprocess call didn't force UTF-8
decoding, and the final success `print()` (uses a ✓) crashed with
`UnicodeEncodeError` on the Windows console — cosmetic (the Release and
all 4 assets had already published successfully) but made a fully
successful run report red. Both fixed; not otherwise caught because the
build itself had never run in CI before.

**`build_all.py` refactored (no behavior change):** script body moved
from `if __name__ == "__main__":` into a `main()` function so it can be
imported by `build_all_github.py` — a local `python build_all.py` run
is unaffected. `build_venv.py::ensure_build_venv()` now honors an
optional `GLA_BUILD_VENV_DIR` env var, falling back to the existing
hardcoded `build_manifest.BUILD_VENV_DIR` (`D:\Garmin\.venv_gla`) when
unset, so CI builds in its own venv without touching local dev
machines' path.

**Verified, not merged as permanent automation:** a `workflow_dispatch`
probe confirmed `D:\Garmin\.venv_gla` (the hardcoded local build-venv
path) works unmodified on a `windows-latest` GitHub runner — D: drive
present and writable, venv creation + `requirements.txt` +
PyInstaller install all succeeded. Same probe-first approach used to
confirm `test_qt_app.py` (pytest-qt) runs cleanly on `windows-latest`,
even without `QT_QPA_PLATFORM=offscreen` (kept set anyway in
`test-suite.yml`/`build-release.yml` for robustness) — GitHub's Windows
runners have a working desktop session, unlike Linux runners.

**New modules:**
- `.github/workflows/test-suite.yml`, `vulture-check.yml`,
  `cve-check.yml`, `build-release.yml`
- `compiler/build_all_github.py`

**Changed modules:**
- `tests/check_vulture.py` — `filter_whitelisted()` normalizes path
  separators before comparing (see bug above)
- `compiler/build_all.py` — body wrapped in `main()`, no behavior
  change
- `compiler/build_venv.py` — optional `GLA_BUILD_VENV_DIR` env
  override in `ensure_build_venv()`
- `.github/workflows/license-scan.yml` — trigger changed from
  `workflow_dispatch` to push/`main`
- `version.py` — `1.7.3.3` → `1.7.3.4`

**Test result:** all 15 suites green via `test-suite.yml` on
`windows-latest` CI (includes `test_static.py`'s ruff + bandit checks,
0 errors / 0 HIGH). `vulture-check.yml` green (0 findings after
whitelist). `cve-check.yml` report-only, no blocking findings.

---

## v1.7.3.3 — Vulture Dead-Code Cleanup + Discovered Bugs

### Vulture Dead-Code Cleanup

All 24 findings from the first full `check_vulture.py` run
(2026-09-30) worked through individually — three flagged for extra
caution (possible security/architecture implications), the rest
grouped by pattern after those three were cleared. Full per-finding
analysis and root-cause research in `changelog/anchor_delivery_1-7-*.md`
and `PROTOKOLL.md`. Result: 0 findings remaining (down from 24), no new
`vulture_whitelist.py` entries except one (`reload_schema`).

**Security fix:** `qwebengine_hardening.harden()` was never actually
called despite being documented as wired in since v1.6.0.4.4 — both
embedded `QWebEngineView` instances (dashboard viewer, XLSX preview) ran
without the intended hardening (file/remote URL access, JS popups,
plugins, clipboard all left at Qt defaults). Root cause confirmed via
git history: never wired, not a later regression. Now actually called
after both view constructions.

**Bug found via user report, not part of the original 24:** Sleep
Dashboard showed "not available" in the Mobile Landing Page. Root cause
traced to `dashboards/dash_runner.py`: the `"html_complex"` format key
is normalized to `"html"` for GUI display, but the output filename
lookup in `build()` uses the normalized key instead of the original —
affects all 5 `html_complex` specialists (Sleep Dashboard, Sleep &
Recovery, Explorer, Heatmap, Live Tracking), each written under
`{module_name}.html` instead of its declared filename. Only
`garmin_mobile_landing.py` is affected in practice (hardcodes an exact
filename; the GUI dashboard viewer scans the folder generically). Fixed
locally in `garmin_mobile_landing.py` (correct filename looked up); the
underlying `dash_runner.py` bug is **not** fixed — tracked in
ROADMAP.md.

**Feature removal (completes an incomplete cleanup from v1.5.6):**
`cleanup_before_first_day()` and its GUI entry point (`_clean_archive()`
in `panel_archive.py`) are gone. The "Clean Archive" button itself was
intentionally removed in v1.5.6 ("Mirror Import", legacy feature no
longer needed) — the backend function was left behind unreachable and
is now removed too.

**Changed modules:**
- `app/panel_home.py`, `garmin_app_base.py` — `qwebengine_hardening.harden()`
  actually called after each `QWebEngineView()` construction
- `garmin/garmin_validator.py`, `docs/REFERENCE_GARMIN.md` — `reload_schema()`
  docstring corrected (never called in production by design, not a gap)
- `app/panel_chat.py`, `tests/test_qt_app.py` — dead `_chat_on_reply()`
  removed (superseded by `_chat_on_stream_done()` since streaming was
  added, Baustein 20)
- `context/airquality_plugin.py`, `weather_plugin.py`, `pollen_plugin.py`,
  `brightsky_plugin.py`, `docs/REFERENCE_CONTEXT.md` — unused
  `DESCRIPTION` constant removed (redundant with each module's own
  docstring)
- `garmin/garmin_extended_anaysis.py` (Easter Egg module) — dead
  `rainbow_js` placeholder removed; `all_bb`/`bb_delta` now feeds
  `chakra_recommendation()` like its four sibling metrics; new "§ 10.5 —
  Steps / Sleep" chart renders `steps_series`/`sleep_series`, previously
  computed and discarded
- `app/panel_archive.py` — mirror-password WCM helpers and
  `_clean_archive()` removed (dead since the "always prompt, no WCM
  caching" security decision / the v1.5.6 button removal, respectively)
- `layouts/dash_prompt_templates.py`, `maps/airquality_map.py` — unused
  registry-introspection helpers `list_templates()`/`get_label()` removed
- `app/panel_outputs.py`, `app/outputs/output_helpers.py`,
  `clients/cloud_credential_store.py` — `_open_last_html()`/`open_last_html()`
  and `clear_api_key()` removed (buttons intentionally removed from the
  UI previously, functions left behind)
- `compiler/build_manifest.py` — signature entries for the removed
  functions above dropped
- `layouts/garmin_mobile_landing.py` — Sleep Dashboard filename lookup
  corrected (see bug above); `_ensure_mobile_landing()`'s call switched
  from `write_index_html()` to `ensure_index_html()` — was regenerating
  `index.html` on every app start instead of only when absent
- `garmin/quality/_maint.py`, `garmin/garmin_quality.py`,
  `docs/REFERENCE_GARMIN.md` — `cleanup_before_first_day()` removed
  (see feature removal above)
- `garmin/garmin_config.py`, `docs/MAINTENANCE_GARMIN.md`,
  `docs/REFERENCE_GLOBAL.md` — deprecated `SYNC_CHUNK_SIZE` constant
  removed (chunk logic itself removed in v1.4.2, constant left behind)
- `garmin_app_screenshot.py` — dead `_walk()` first draft removed
  (superseded by Qt's own `findChildren()` recursion, right below it)
- `app/dialog_context_check.py`, `app/dialog_force_refetch.py` —
  unused `self._findings`/`self._results` instance attributes removed
  (the constructor parameter is used directly, the attribute never was)

**Test result:** 2620 checks across 15 suites — all green, ruff 0
errors, bandit 0 HIGH

---

## v1.7.3.2 — Constant & Helper Dedup, CVE Whitelist Update, Demo Export Generator

### Constant & Helper Dedup

Six cases of duplicated (not shared) code found during a cross-file
coherence review, planned in ROADMAP.md as v1.7.3.2. Each case was
analyzed individually before touching code — two turned out to need a
different fix than a naive merge: `garmin_import_mirror.py`'s local
`QUALITY_RANK` copy was an intentional architecture boundary (must not
import `quality._maint` directly), fixed by switching to the existing
`garmin_quality` facade re-export instead of merging; `ensure_build_venv()`
could not move into `build_manifest.py` (that module declares itself
pure data, no logic) and got its own new leaf module instead.
`_date_range()`'s target module was corrected mid-session from
`garmin/garmin_utils.py` to a new root-level `date_utils.py`, to avoid
giving `maps/`/`context/` a new dependency on `garmin/` they didn't
already need — mirrors the existing `log_utils.py` precedent. Full
analysis and per-case verification in `PROTOKOLL_experiment.md` and the
six `changelog/anchor_delivery_v1732-dedup-*.md` files.

**New modules:**
- `date_utils.py` — shared `date_range()` helper, replaces three
  identical local copies
- `compiler/build_venv.py` — shared `ensure_build_venv()`, build-time
  only, not bundled
- `app/_client_loader.py` — shared `_load_client_module()`, backs 11
  named lazy-import wrappers in `panel_mcp.py`/`panel_chat.py`

**Changed modules:**
- `compiler/build_manifest.py` — `INFO_INCLUDE_T2`/`INFO_INCLUDE_T3`
  merged into one `INFO_INCLUDE` constant; new modules registered in
  `SHARED_SCRIPTS`/`SCRIPT_SIGNATURES_BASE`
- `compiler/build.py`, `compiler/build_standalone.py` — read the merged
  `INFO_INCLUDE`; delegate to `build_venv.ensure_build_venv()`
- `frozen_paths.py` — comment updated for the `INFO_INCLUDE` merge
- `maps/_context_io.py`, `maps/garmin_health_map.py`,
  `context/context_api.py` — local `_date_range()` removed, now import
  `date_utils.date_range()`
- `app/panel_mcp.py`, `app/panel_chat.py` — 11 lazy-import loader
  functions reduced to one-line delegates onto
  `_client_loader._load_client_module()`; original docstrings kept
  verbatim
- `garmin/garmin_import_mirror.py` — local `_QUALITY_RANK` copy
  removed, `_analyse_raw_delta()` now reads `QUALITY_RANK` via the
  `garmin_quality` facade (lazy import, matching the file's existing
  pattern)

### CVE Whitelist MCP Update + Critical Filter

`cve_whitelist.py` was never extended since the MCP feature landed in
v1.7 — every pip-audit finding for the MCP chain and Cloud-LLM connector
packages (`mcp`, `httpx`, `anthropic`, `openai`, plus 13 FastMCP
server-runtime dependencies) was silently classified `not_relevant`,
including the four packages GLA calls directly. The report now also
collapses non-critical verdicts (`unsure`/`not_relevant`) to a single
count line by default, so the one verdict backed by real evidence
(`relevant`) doesn't get buried — full per-finding output via `--full`.
A bug in the fix itself, found during live verification: the Ollama
fallback used to answer "relevant" even for the 13 evidence-free
entries, producing a false CRITICAL verdict; fixed by short-circuiting
to `unsure` whenever `used_functions` is empty.

**Changed modules:**
- `tests/cve_whitelist.py` — 17 new whitelist entries (4 with verified
  GLA call sites: `mcp`, `httpx`, `anthropic`, `openai`; 13 with
  deliberately empty `used_functions` — FastMCP's own server-runtime
  dependency chain, no direct GLA import found)
- `tests/check_cve_whitelist.py` — `relevant` verdict now labeled
  "⚠ CRITICAL"; `build_report()` collapses `unsure`/`not_relevant` to a
  count line by default, new `--full` flag for the complete report;
  `_ollama_check_unsure()` short-circuits to `"unsure", ""` for an
  empty `used_functions` list

### Demo Export Generator

New standalone tool that generates a synthetic 180-day archive (health +
weather/pollen context) for public demos and the MCP showcase — GLA's
MCP server is otherwise unusable to anyone without their own real
archive. Health data is written through the real
`garmin_normalizer.summarize()` + `garmin_writer.write_day()` path,
populated only at the fields `summarize()` actually reads; context data
uses fixed average values for weather and pollen instead of live API
calls, written through the real `context_writer.write()` with a
`SOURCE_TAG` suffix (`-demo-fictional`) so the source is clearly marked.
`GARMIN_OUTPUT_DIR` is redirected to the target folder before any
pipeline module is imported, so the real archive can never be touched by
accident. Weather deliberately gets no `raw/` folder, matching real
archives (Open-Meteo never delivers hourly weather). README + optional
ZIP packaging included.

**New modules:**
- `support-tools/demo-export/generate_demo_archive.py` — CLI generator
  (`--out`, `--days`, `--seed`, `--lat`/`--lon`, `--no-zip`, `--dry-run`)

**Changed modules (found in passing, fixed same-day):**
- `support-tools/archive-maintenance/regenerate_raw.py`,
  `backfill_source_backup.py`, `regenerate_summaries.py` — `sys.path`
  resolution for `garmin/` (and `app/` in `backfill_source_backup.py`)
  was one `.parent` short, pointing at a non-existent
  `support-tools/garmin` instead of `src/garmin` — a leftover from
  before these scripts moved out of `export/`. Fixed to match
  `compare_raw_source.py`'s correct pattern in the same folder.

**Test result:** `test_static.py` 17/17; `test_local.py` 812/812;
`test_local_context.py` 349/349; `test_broker.py` 141/141;
`test_qt_app.py` 188/188; `test_build_output.py` 620/620 — all green,
no regressions across the Dedup work. CVE tooling: two live pip-audit
runs against the real installed environment (first surfaced the Ollama
empty-list bug, second confirmed the fix). Demo Export Generator: no
automated suite (support tool) — two manual runs against the real
pipeline (5-day without ZIP, 2-day with ZIP), redirected to a scratchpad
folder outside the repo and outside the real archive, 0 errors.

## v1.7.3.1 — Codereview & Cleanup: panel_outputs.py Split into app/outputs/

Internal cleanup, same shape as v1.7.2.1's popups split extended to the
rest of the file: `app/panel_outputs.py` had grown to 1471 lines,
bundling seven largely independent feature blocks (Sync Garmin + Live
Fetch, Force Refetch, Context-Check, Context Sync, Import,
Dashboard-build, Output helpers) behind one `_build_ui()` grid. No
visible behavior change — every extraction was built and verified in an
isolated working copy first (dry run against the full test suite +
`ruff`/`bandit`), then applied to the real files and re-verified there,
then live-confirmed by the maintainer in the running app (Daily Sync chain
included — the path with the highest external coupling, since
`panel_home.py` calls three of the seven relocated functions directly
with keyword arguments). Full session log in `PROTOKOLL_experiment.md`,
per-Baustein diffs in `changelog/anchor_delivery_panel-outputs-split-*.md`.

**New modules:**
- `app/outputs/__init__.py` — package marker
- `app/outputs/output_helpers.py` — folder/log/task-scheduler-XML helpers
- `app/outputs/bulk_import.py` — Import Bulk Export dialog + run
- `app/outputs/force_refetch.py` — Force-Refetch calendar → preview →
  review → commit flow
- `app/outputs/context_check.py` — Context-Archive Check + coordinate-fix flow
- `app/outputs/dashboards.py` — all-dashboards build (Daily Sync chain)
- `app/outputs/context_sync.py` — weather/pollen Context Sync
- `app/outputs/sync.py` — Sync Garmin + Live Fetch, highest external
  coupling (called from `panel_home.py`'s Daily Sync chain and from
  `garmin_app.py`/`garmin_app_standalone.py`'s Stop-button wiring)

**Changed modules:**
- `app/panel_outputs.py` — seven feature blocks replaced by one-line
  delegates into `app/outputs/`; 1471 → 577 lines (−61%). Keeps
  `_build_ui()`, the shared widget helpers, the three cross-panel
  accessor methods (E-7: widgets stay with their owning panel), and the
  small Design/Daily-Sync-checkbox handlers.
- `compiler/build_manifest.py` — eight new files registered in
  `SHARED_SCRIPTS`/`SCRIPT_SIGNATURES_BASE`

**Test result:** 2625 checks across 15 suites — all green, ruff 0
errors, bandit 0 HIGH. Dependency-map delta: 14/14 exception handlers
and 20/20 fileio call sites moved 1:1 from `panel_outputs.py` to
`app/outputs/*.py` with identical risk classification each —
0 regressions.

## v1.7.3 — Background Timer: Bulk Field Backfill + Steps Backfill Fixes

Closes the structural gap between bulk-imported days and API-synced days:
`garmin_import.load_bulk()` never extracts `hrv`/`spo2`/`body_battery`/
`respiration`/`training_status`/`race_predictions`/`max_metrics` from a
Garmin bulk export, regardless of the day's age — a new, lowest-priority
Background Timer mode (`bulk_field_backfill`) closes that gap via a full
API re-fetch, merged additively into the existing raw file so fields
Bulk already populated (in its own, API-incompatible shape) are never
downgraded. Found and fixed along the way: `timer_run_steps_backfill()`'s
candidate filter couldn't distinguish `"medium"` from `"high"` (key
presence vs. value), and had no give-up mechanism once its 140-day
window was removed (the "Garmin degrades data after ~135 days" assumption
behind it was refuted on 2026-09-26, see below). Live-verified against the real archive throughout
— including a full `mirror.gla` restore specifically to re-run the four
bulk days first touched by an intermediate (already-superseded) version
of this mode's write path.

**New modules:**
- `support-tools/archive-maintenance/compare_raw_source.py` — read-only
  diagnostic, structurally compares two `garmin_raw_*.json` files
  (bulk vs. api) against the known bulk-gap field list. No API calls,
  no archive writes.
- `support-tools/api-raw-probe/` (`fetch_raw_days.py` +
  `api_raw_probe_config.py` + `README.md`) — standalone tool that
  fetches specific days fresh via `garmin_api.fetch_raw()` (reusing the
  existing saved GLA login/token) and saves them to its own
  `downloads/` folder. Never touches `raw/`, `source/`, or
  `quality_log.json` — analysis only.

**Changed modules:**
- `garmin/quality/_maint.py` — two new generic functions:
  `record_field_backfill_failure(data, day, field)` (single field,
  persists immediately) and `record_field_backfill_failures(data, day,
  fields)` (batched — one persist/backup call for several fields at
  once, added after a live run showed the singular function triggering
  7-8 redundant `quality_log.json` writes per bulk day). Both increment
  `entry["field_backfill_attempts"][field]`, independent of the
  existing day-level `attempts`/`recheck` bookkeeping.
- `garmin/garmin_quality.py` — facade exports for both new functions.
- `garmin/garmin_collector.py` — `_run_steps_backfill()`: all four
  failure paths (missing `raw/` file, `get_steps_data` returning no
  data, `write_day()` failing, generic `except Exception`) now call
  `record_field_backfill_failure()` — previously only two of four were
  tracked, found incrementally while live-verifying the give-up limit.
  A fifth, non-obvious case found via an external diagnostic tool run
  after this section was first written: the success path's
  `record_attempt()` call can itself be silently blocked by
  `_upsert_quality()`'s day-level downgrade guard (freshly assessed
  whole-day label ranks below the entry's stored label — e.g. an
  already-inconsistent archive state) even though `write_day()` already
  succeeded, leaving `steps` present in `raw/` but never reflected in
  `quality_log.json` and the day permanently re-selected as a candidate.
  The success path now re-reads the entry right after `record_attempt()`
  and, if `fields["steps"]` didn't actually land as `"high"`, calls
  `record_field_backfill_failure()` too, so the give-up limit still
  applies.
  New `BULK_GAP_FIELDS` constant + `_run_bulk_field_backfill()`: per
  candidate day, full fetch via the existing `_fetch_and_assess()`,
  then every top-level raw key merged additively into the existing
  `raw/` file via `garmin_merge.merge_field()` (same "never overwrite a
  non-empty value" primitive `_run_steps_backfill()` already used for a
  single field) instead of a full-day replace — found via live
  verification that bulk and api use incompatible raw shapes for
  fields bulk already populates (e.g. `stress.restDuration` vs.
  `stress.restStressDuration`), so a full replace could silently
  downgrade a field even though the day's overall quality label didn't
  regress. `main()` gains step 5e (`GARMIN_BULK_FIELD_BACKFILL=1`).
- `app/garmin_app_controller.py` — `timer_run_steps_backfill()`: filter
  changed from `"steps" not in fields` (key presence) to
  `fields.get("steps") == "high"` (value comparison); the 140-day
  `STEPS_BACKFILL_WINDOW_DAYS` cutoff removed entirely (the underlying
  assumption of a "~135-day degradation" of Garmin's intraday data was
  **refuted on 2026-09-26**. Reason: a live re-fetch of a 2.7-year-old
  bulk day returned its steps intraday array fully intact, so Garmin does
  not delete or thin out older data) and replaced by the new generic
  `FIELD_BACKFILL_ATTEMPT_LIMIT = 2` give-up threshold (mirrors
  `bulk_recheck`'s existing day-level "2 attempts, then final"
  pattern). New `BULK_GAP_FIELDS` constant + `timer_run_bulk_field_backfill()`
  — candidates are `source="bulk"` days with at least one
  `BULK_GAP_FIELDS` entry still below its attempt limit; no age cutoff,
  no dependency on the day's `recheck` flag (a separate, independent
  concern from `timer_run_bulk_recheck()`'s own 180-day retry window,
  which is unchanged. This is the timer's own retry window, not a limit
  of Garmin: Garmin does not delete data, see the refutation of
  2026-09-26 above).
- `app/panel_timer.py` — new `bulk_field_backfill` mode: `_mode_cycle`
  entry (lowest priority, after Steps Backfill), `_mode_runners` /
  `days_pick` / label-dict entries, `GARMIN_BULK_FIELD_BACKFILL`
  env override, delegate method. `_timer_update_btn()` and both
  countdown/syncing-status dispatch sites now update the panel's own
  timer button in addition to `panel_home`'s quick-access button — the
  former was being built but never refreshed after construction, found
  while checking a live discrepancy between the two.
- `app/panel_settings.py` — `_collect_settings()`'s four `timer_*`
  fields now read live from `PanelTimer.get_timer_settings()` instead
  of the cached `self._app.settings` dict — that function was never
  called from anywhere, so editing the Min/Max Interval or Days-per-Run
  fields (and even "Save Settings") never reached the running timer.
- `docs/REFERENCE_GARMIN.md` — Timer mode table gains the new
  `Bulk Field Backfill` row and an updated `Steps Backfill` row;
  Documented Exceptions table lists `timer_run_bulk_field_backfill`.
- `compiler/build_manifest.py` — `timer_run_bulk_field_backfill` added
  to `garmin_app_controller.py`'s signature list.
- `tests/test_app_logic.py` — new Section 23 (bulk/api source
  filtering, all-fields-high exclusion, attempts-limit exclusion,
  mixed-fields-still-open inclusion) plus new Section 19 checks
  (`"medium"` value now included, no age cutoff, attempts-limit
  exclusion/inclusion).
- `tests/test_local.py` — Section E5 rewritten from scratch around the
  additive-merge behavior (existing non-empty field never overwritten,
  missing field merged in, batched-attempts spy test); Section E2
  extended with a `write_day()`-failure case, a real give-up
  end-to-end test (two live failures → day drops out of the real
  candidate list), and a downgrade-guard case reproducing the
  `record_attempt()`-silently-blocked scenario above.
- `support-tools/api-raw-probe/fetch_raw_days.py` — one `ruff` E402
  fix (missing `# noqa` on an import placed after the required
  `sys.path` setup).

**Test result:** 2625 checks across all 15 suites — all green
(`run_tests.ps1`), `ruff check .` — 0 errors.

---

## v1.7.2.4.2 — Testsuite hardening: mock boundaries closed around the updater GUI

Triggered by an observation: in a previous session all tests were green,
yet the updater feature (v1.7.2.4) still didn't work. A full audit of the
entire test suite (16 files) found the real cause: not too few
error-path tests, but mock boundaries sitting exactly at the risky spot —
`is_t3_standalone()`/`is_t2_standard()` and `subprocess.Popen` were
mocked away entirely in the updater GUI tests, so the real click →
frozen-detection → Popen chain was never exercised as one piece. Six-item
catalog (see `changelog/KATALOG_testsuite-ueberarbeitung.md`), implemented
and verified one item at a time.

**Changed modules:**
- `tests/conftest.py` — `collect_ignore` for 9 script-style test files
  (use `tests/support.py`'s `check()`/`summary()` instead of pytest;
  `summary()` calls `sys.exit()` at import time, so a bare `pytest`
  invocation used to crash mid-collection).
- `tests/test_local_context.py` — reactivated 6 structurally unreachable
  tests (were placed after the `summary()` call, never ran under any
  invocation mode); also fixed a stale test assumption about
  `_parse_hourly_to_daily()`'s return value (tuple since v1.7.1.11,
  tests still expected a bare dict).
- `docs/MAINTENANCE_CONTEXT.md` — corrected a wrong note claiming the
  6 tests above ran under `pytest`.
- `tests/test_build_output.py` — added missing updater delivery-file
  checks (`updater_helper.ps1`, `mcp_server.exe`, both `.sha256` files,
  for both T2 and T3).
- `tests/test_qt_app.py` — narrowed the mock boundary in the 8 updater
  GUI tests: `is_t3_standalone()`/`is_t2_standard()` now run for real
  against a simulated `sys.frozen`/`sys.executable` directory structure
  instead of being mocked outright. New contract test checks
  `_start_update()`'s Popen flags against `updater_helper.ps1`'s actual
  `param()` block. New click test drives a real `qtbot` click on the
  "Update" button through the full chain down to the (still mocked)
  `Popen` call.
- `run_tests.ps1` — briefly wired in `test_build_output.py`, then backed
  that out again (regex conflict with the local `generate_metrics.py`
  tool, which parses `run_tests.ps1`'s summary). `test_build_output.py`
  itself remains covered by `compiler/build_all.py`'s post-build gate,
  unchanged.

**Verification:** full `run_tests.ps1` run, all 15 suites green, 0
failures (788/349/472/141/231/176/89/188/53/12/18/29/14/13/16 checks).
`pytest tests/test_qt_app.py` run in isolation 3× in a row, 188/188 green
each time. `pytest tests/ --collect-only` went from 325 to 327 tests.
Several counter-tests (deliberately simulated drift/breakage) confirmed
the new tests would actually catch real regressions.

Scope deliberately limited to the parts that directly explain the
reported incident — cloud/credential wire-format tests and weak-assertion
cleanup (catalog items C/D) deferred, no active bug behind those.

## v1.7.2.4.1 — Self-Updater: Startup Handshake + Auto-Rollback

`updater_helper.ps1`'s file-swap (v1.7.2.4) had a backup safety net
(`_update_backup/`) but never used it automatically: after moving the
new files into place and restarting the GUI, the script exited without
checking whether the restart actually succeeded. A corrupted extraction
or a bad build failed silently from the updater's point of view. Fixed
with a startup handshake instead of a bare "is the PID still alive"
timeout — a process can stay alive while stuck without startup having
actually succeeded, and a short fixed timeout would race first-launch
Windows Defender scanning of the freshly extracted binaries.

**Changed modules:**
- `updater.py` — new `UPDATE_SUCCESS_FLAG_NAME` constant and
  `write_success_flag(exe_dir)` helper: writes an empty marker file,
  best-effort (a write failure is swallowed, never blocks app startup).
- `garmin_app_standalone.py` (T3) / `garmin_app.py` (T2) — write the
  success flag right after `window.show()`, before entering the Qt
  event loop, only when `sys.frozen` (no rollback mechanism exists in a
  dev checkout). Chosen over two alternatives considered (a `showEvent()`
  override, or a separately scheduled `QTimer.singleShot(0, ...)`)
  because it needs no assumption about Qt's internal event/timer
  ordering relative to the existing migration-confirmation dialog
  (`_check_migration()`) — it runs before that dialog could even open.
- `updater_helper.ps1` — after restarting the GUI, polls up to
  `-SuccessTimeoutSeconds` (new parameter, default 60) for the flag
  instead of declaring success immediately. Flag present in time:
  success, as before. Flag absent at timeout: the still-running new GUI
  process is force-killed first (`Stop-Process -Force`, waited on),
  then the just-applied files are removed, `_update_backup/`'s contents
  are moved back into place, the *old* GUI is restarted, and the run is
  reported as a failure. The process-kill step was not part of the
  original design — see Verification below. MCP's restart now happens
  after the GUI handshake instead of before, so it always targets
  whichever binaries actually ended up in place. Scope limited to the
  GUI-triggered (`-RestartGui`) path: the unattended `daily_update.exe`
  path force-closes the GUI and never restarts it, so there is nothing
  to hand-shake with there.
- `tests/test_updater.py` — new checks for `write_success_flag()`, plus
  a real `powershell.exe` integration test of `updater_helper.ps1`
  itself (first automated test of this script): success path, rollback
  path (with a deliberately hung fake GUI process, to exercise the
  process-kill fix), and lock-file collision.
- `docs/CHANGELOG.md` — removed a stale "no lock file against two
  update triggers" line from the v1.7.2.4 entry below; the lock file
  was actually added within that same release.
- `garmin_app_base.py` (`_start_update()`) / `scheduler/daily_update.py`
  (`_apply_update_unattended()`) — the `subprocess.Popen()` call that
  launches `updater_helper.ps1` used `DETACHED_PROCESS`, which gives the
  child process no console at all. Windows PowerShell's console host
  can't initialize without one — the helper silently failed to run
  *at all*, for either trigger, since v1.7.2.4 (see Verification below).
  Changed to `CREATE_NEW_CONSOLE`, matching `updater_helper.ps1`'s own
  documented intent (a visible console that stays open on failure).
  `-WaitPids` also now includes `os.getppid()` for T2 in
  `garmin_app_base.py` (and for T3 in `daily_update.py`, whose
  `daily_update.exe` is `--onefile` too) — a `--onefile` build runs as a
  bootloader parent process plus a child process, and `os.getpid()` alone
  is always the child, never the bootloader, which can still be alive for
  a brief window after the child exits.
- `updater_helper.ps1` — new `-MaxLaunchAttempts` parameter (default 3):
  the GUI-restart step now retries that many times before rolling back,
  instead of giving up after a single attempt. `-SuccessTimeoutSeconds`
  now applies per attempt rather than in total.
- `garmin_app_base.py` (`_start_update()`) — T2 no longer passes
  `-RestartGui` to `updater_helper.ps1` at all: the file swap still
  happens, but there is no automatic restart, startup handshake, or
  auto-rollback for T2 anymore. A dialog tells the user to restart the
  app manually. T3 is unaffected — it keeps the full handshake and
  auto-rollback. See Verification below for why.

**Verification:** a live end-to-end test against a real local T3 build
(`compiler/build_all.py`, no GitHub release needed since
`updater_helper.ps1` never touches the download step itself) surfaced a
real bug the test suite alone had not caught: a build with a missing
core DLL doesn't crash silently — Windows shows a blocking native
"Failed to load Python DLL" dialog, and the process stays alive (with
an open handle on its own EXE) until someone dismisses it. The original
rollback logic didn't wait for or kill that process before trying to
delete/overwrite its files, so `Move-Item` failed on the still-locked
GUI EXE and the rollback stopped halfway — the fix above (force-kill
before touching files) closes that gap, re-verified against a fresh
real build afterward: clean rollback, old GUI restarted normally,
correct failure message. `tests/test_updater.py` 80/80, `test_static.py`
16/16, `pytest tests/test_qt_app.py -k start_update` 7/7 — all green.

A second, more fundamental bug surfaced only after this version was
first published and actually clicked for real: the "Update" button
downloaded and closed the app, then nothing happened — no update, no
error. Root cause confirmed by isolating the exact launch call outside
the app entirely: a minimal script with *no* console output at all
failed to run under the same `DETACHED_PROCESS` flag the updater used,
proving the PowerShell host itself never started, regardless of script
content. The same launch pattern is used by both trigger paths and
predates this release (unchanged since v1.7.2.4) — the self-updater's
actual trigger had likely never worked until now, since nothing had
exercised the real `subprocess.Popen()` call path this way before (an
earlier live-build test in this same round used a direct interactive
PowerShell invocation instead, which has a console and could not have
caught this). Fixed and re-verified the same way (isolated launch-call
reproduction, `CREATE_NEW_CONSOLE` succeeds where `DETACHED_PROCESS`
silently failed) before this release was corrected in place.

A third issue surfaced once the fix above made T2's automatic restart
actually run for the first time: T2's GUI is built `--onefile`, which
self-extracts to a fresh temporary folder on every single launch (not
just once after an update, unlike T3's `--onedir` install). Cold leftover
extraction folders from failed launches showed the cause directly: some
contained only 2 of the ~2700 files a working extraction has — the
PyInstaller bootloader itself had aborted mid-extraction, so "Failed to
load Python DLL" was misleading (that one file was present and correctly
sized; its own dependencies were simply never extracted). Intermittent,
not deterministic — roughly half of sampled attempts on the test machine
succeeded outright. Windows Defender's real-time/on-access scanning of
the resulting burst of newly written files was the leading suspect, but
a dedicated Defender exclusion for the extraction path did not fix it,
and neither did retrying the launch up to 3 times (`-MaxLaunchAttempts`,
added for this). Since the cause turned out to be external to this
codebase and T2 is only around 10% of downloads (T3 around 73%), further
retries were not worth risking T3's reliability over: T2's automatic
restart, startup handshake, and auto-rollback were removed again for this
release. T2 still gets the file swap; the user just restarts the app
themselves afterward, same as any update always could before v1.7.2.4.1.
`tests/test_updater.py` 89/89 (grew from 80/80 with two new retry-path
checks), `test_static.py` 16/16, `pytest tests/test_qt_app.py -k
start_update` 7/7 — all green.

**Known limitations, not part of this release:** the download/checksum
path (`prepare_update()`) is unchanged and still only testable against
an actual published GitHub release, same limitation as v1.7.2.4 itself.
T2 no longer has an automatic restart, startup handshake, or
auto-rollback (see above) — a corrupted or bad T2 build now fails exactly
like it did before v1.7.2.4.1, with no automated recovery. MCP restart
and a real two-concurrent-triggers lock collision were not exercised in
any live test (no MCP running at the time; the lock-collision path is
covered only by the test suite's simulated PID). No automated test pins
`creationflags` to `CREATE_NEW_CONSOLE` — a future refactor could
silently reintroduce that regression without any test failing.

## v1.7.2.4 — T2 + T3 Self-Updater

Self-update for both distributed targets — Target 2 (Standard) and
Target 3 (Standalone). T1 (dev checkout) keeps today's notify-only
popup unchanged; `git pull` is the right tool there, independent of any
update mechanism. Two triggers share one mechanism: the GUI's new
"Update" button, and an opt-in unattended auto-apply path in
`daily_update.exe`/`daily_update.py`. Both download the release ZIP,
verify it against a published SHA256 checksum (fail closed — an update
whose release doesn't publish a checksum is refused, not applied
unverified), extract it, then hand off to a detached PowerShell helper
that waits for the relevant processes to exit and swaps the install in
place — neither the GUI nor the daily-sync process can overwrite their
own running files while still running. No framework (Velopack/tufup/
WinSparkle all evaluated and rejected — none fit the portable, flat
T2/T3 install folders, and none solve the actual hard problem). Old
install contents move to `_update_backup/` (overwritten each update,
not kept indefinitely) as a one-step rollback safety net. The
unattended path force-closes an open GUI via `taskkill` instead of
waiting on it — nobody is watching an unattended run — and never
restarts the GUI afterward; that is the only difference between the
two trigger paths.

Built in two rounds: T3 only first (scope originally tied to an
evaluated framework's `--onedir` assumption), then extended to T2 in a
follow-up round once that assumption no longer applied and the
download-share reasoning for staying T3-only was re-examined (see
`ROADMAP.md`'s former "T2 support for the self-updater" entry, now
removed — it's built). T2's build-target detection needed its own
approach: `daily_update.py` never runs frozen under T2 (`Starte_Daily_
Sync.bat` calls the plain Python interpreter), so `sys.frozen` alone
can't distinguish it from a T1 dev checkout the way it can for T3's
frozen EXEs.

**New modules:**
- `process_status.py` — `is_mcp_running()` (TCP probe against
  `MCP_HTTP_PORT`, extracted from `panel_mcp.py` so `daily_update.py`
  can reuse it without importing PyQt6) plus `write_lock()`/
  `clear_lock()`/`is_running()`/`get_pid()`: a fixed-path,
  PID-lock-file mechanism for "is process X running" where there's no
  port to probe (GUI, `daily_update.exe`) — liveness checked via
  `ctypes`/`OpenProcess`, not `tasklist`/`netstat` (this project already
  hit real subprocess-spawn timeouts there, see `clients/mcp_process.py`).
- `updater.py` — `resolve_release_asset()` (finds a named GitHub
  release asset by exact name, e.g. the T3 ZIP vs. the T2 ZIP sitting
  next to it) and `prepare_update()` (download, SHA256-verify, extract
  to a sibling `_update_pending/` folder; cleans up a stale leftover
  from a previous crashed attempt first, and cleans up after itself on
  any failure — nothing outside `_update_pending/` is ever touched).
- `updater_helper.ps1` — the detached file-swap helper. PowerShell
  instead of a 4th PyInstaller EXE (preinstalled on every Windows
  10/11 target, no Python needed, no new build artefact). Own lock
  file guards against two triggers overlapping. Strips
  Mark-of-the-Web (`Unblock-File`) after the swap to reduce SmartScreen
  friction on the freshly-downloaded files.
- `tests/test_updater.py` — dedicated edge-case suite for the three
  modules above plus `version.is_newer()`/`frozen_paths.is_t3_standalone()`/
  `frozen_paths.is_t2_standard()` (62 checks).

**Changed modules:**
- `version.py` — new `is_newer(latest, current)`: real version-order
  comparison (int-tuple), replacing a naive string-inequality check
  that was harmless for a dismissible popup but would have risked an
  unattended downgrade once an update could auto-apply.
- `frozen_paths.py` — new `is_t3_standalone()` (T3's build-target gate)
  and `is_t2_standard(reference_file=None)` (T2's pendant — its "not
  frozen" branch takes an explicit reference file since `daily_update.py`
  never runs frozen under T2). Both reuse the same sibling-file-
  existence pattern `_resolve_mcp_server_launch_command()` already used
  for T2-vs-T3.3. Gate both the GUI's third popup button and
  `daily_update.py`'s auto-apply path.
- `updater.py` — `T2_ZIP_ASSET_NAME`/`T2_ZIP_CHECKSUM_ASSET_NAME`
  alongside the existing T3 constants (the resolution/download/verify
  functions themselves were already target-agnostic).
- `garmin_app_base.py` — `_show_update_popup()`'s third "Update" button
  now gated on T2-or-T3; new `_start_update()` wires the full
  GUI-triggered flow per target (resolve target-specific assets →
  `prepare_update()` → stop MCP if running, using
  `panel_mcp._resolve_mcp_server_launch_command()` to pick the right
  restart command for either target → launch the helper detached with
  the right `-GuiExeName` → close self); `_check_version()` now passes
  the full release JSON through; `write_lock("gui")`/`clear_lock("gui")`
  at startup/close so the unattended path can tell whether the GUI is
  open.
- `scheduler/daily_update.py` — new opt-in unattended auto-apply path
  (`_apply_update_unattended()`): same mechanism as the GUI, minus
  `-RestartGui` and with a force-close (`taskkill`) instead of a wait
  for an open GUI. Resolves `exe_dir` via `sys.executable.parent` for
  T3 (frozen) or the module's own `_repo_root` for T2 (never frozen);
  new local `_resolve_mcp_restart_cmd()` instead of reusing
  `panel_mcp`'s version, to avoid pulling a PyQt6 import chain into
  this headless script. `_check_version()` now returns `(latest,
  release_json)`. `_DAILY_SETTINGS_KEYS` extended with the new setting.
- `app/panel_outputs.py` — new "Daily Sync" section (own header,
  separate from "Output") holding the "Auto-apply updates in Daily
  Sync" checkbox, saves immediately on toggle.
- `app/panel_mcp.py` — `_mcp_server_is_running()` now delegates to
  `process_status.is_mcp_running()` instead of duplicating the probe;
  dead `socket` import removed.
- `app/garmin_app_settings.py` — new `daily_update_auto_update` default
  (`False`, opt-in).
- `compiler/build_manifest.py` — `process_status.py`/`updater.py`
  registered in `SHARED_SCRIPTS` + `SCRIPT_SIGNATURES_BASE`;
  `frozen_paths.py`'s signature entry extended with
  `is_t3_standalone`/`is_t2_standard`.
- `compiler/build_standalone.py` — `build_combined_zip()` bundles
  `updater_helper.ps1` into the T3 ZIP and writes a SHA256 checksum
  file alongside it.
- `compiler/build.py` — `build_zip()` now does the same for the T2 ZIP
  (parity with `build_standalone.py`): bundles `updater_helper.ps1` and
  writes a SHA256 checksum file alongside it. Both files must be
  uploaded to the GitHub release for either target's self-update to
  work.
- `updater_helper.ps1` — new `-GuiExeName` parameter (default: the T3
  name, for backward compatibility) instead of a hardcoded GUI EXE
  filename, since T2 (`Garmin_Local_Archive.exe`) and T3
  (`Garmin_Local_Archive_Standalone.exe`) restart different files.
- `tests/test_qt_app.py` — 11 new tests total (4 for T3's
  `_start_update()`, 3 for the new checkbox, 4 for T2's `_start_update()`
  branch and the popup gate); one pre-existing test
  (`test_toggle_timer_starts_when_off`) fixed for a real,
  pre-existing background-thread race this session's own timing
  changes happened to newly expose (see Verification below).

**Verification:** built and verified in 35 documented steps across two
rounds (T3, then T2 — see `changelog/anchor_delivery_v1-7-2-4-updater-*.md`),
each with real execution, not mocks where it mattered — real
ZIP/SHA256/PowerShell runs (including a real `updater_helper.ps1`
process launch with a substitute GUI EXE name to prove the new
`-GuiExeName` parameter actually works, not just parses), and two real
end-to-end builds via `compiler/build_all.py` (one per round, zero
errors across every gate both times) — the second one building both
T2 and T3 for real, confirming `build.py`'s `build_zip()` extension
(Step 3 of the T2 round, previously only verified with substitute file
content) against an actual `Garmin_Local_Archive.exe`: both release
ZIPs and their `.sha256` files exist on disk, both checksums
independently recomputed and matching, both ZIPs verified (via
`zipfile.namelist()`, not just the build log) to actually contain
`updater_helper.ps1`. Three real, pre-existing bugs surfaced and fixed
along the way, none introduced by this feature: (1) an un-joined
background thread in a GUI test that crashed the whole suite once this
session's own timing changes shifted just enough to expose the race;
(2) `process_status.py`/`updater.py` were never added to
`build_manifest.py` — caught by running the full static-check suite,
would have silently broken every future T2/T3 build; (3) four existing
`_start_update()` tests never mocked the build-target check at all
(the old code didn't have one to mock) — would have silently drifted
into asserting the wrong target's behavior once `_start_update()`
started determining its own target. `test_qt_app.py` +
`test_mcp_process.py` 199/199, `test_updater.py` 62/62,
`test_static.py` 16/16 (ruff 0 errors, bandit 0 high-severity),
`test_app_logic.py` 176/176, `test_build_output.py` 1020/1020 (grew
from 576/576 — new Target 2 sections added for the real T2 build
check) — all green. `test_local.py`/`test_local_context.py`/
`test_dashboard.py` pending a separate run.

**Known limitations, not part of this release:** T1 (dev checkout)
stays notify-only, unchanged (by design — `git pull` is the right tool
there). No real GitHub release has exercised the live
check→download→apply path yet for either target — that can only be
tested against an actual published release (GitHub's `releases/latest`
endpoint never returns a draft/pre-release), so this release is itself
the first live test of that path, for both T2 and T3.
`test_build_output.py` still has no dedicated automated checks for
`updater_helper.ps1` bundling or the `.sha256` checksum file for
either target — that verification ran manually against the real
on-disk artifacts both times (T3 round and T2 round), not via the
automated suite.

## v1.7.2.3 — Context Archive Integrity Check & MCP Resync

New Data Collection function: Context-Check scans the context archive for
missing days and implausible coordinates (haversine distance vs. the
day's configured location, default 2 km tolerance), shows the findings in
a collapsible dialog, and repairs flagged days with a real re-fetch (not
a label patch — a flagged day's underlying values are wrong, not just its
coordinate tag) via a Google-Maps-link or per-finding coordinate. Ships
together with the mechanism that keeps the MCP SQLite proxy
(`mcp_cache.db`) in sync with these repairs: a repair marks a pending
resync entry, consumed automatically by the next MCP sync (server
startup, or `refresh_cache()`) — no direct write into `mcp_cache.db` from
the GUI process, single-writer-process boundary unchanged. Verified
against the real production archive, not only mocks — the live round-trip
surfaced two real bugs (see below), both fixed and covered by regression
tests. Alongside this: GUI reorganization (Data Management moved from the
Connection tab into Data Collection, Export/Import-to-Mirror and Reset
Token removed as redundant/unused), and removal of the now-dead
`check_mirror()`.

**New modules:**
- `context/context_silo_check.py` — `check_context_archive(base_dir,
  default_lat, default_lon, radius_km)`: missing-day scan + per-day
  coordinate plausibility check (haversine distance), returns findings +
  totals. Read-only, mirrors `garmin_silo_check.py`'s Leaf-Node precedent.
- `context/context_silo_repair.py` — `fix_coordinates(base_dir, fixes)`:
  real re-fetch + re-write per flagged day/source via
  `context_api.fetch()` + `context_writer.write()` (not a metadata-only
  patch), then marks each repaired `(date, source)` in a pending-resync
  file for the MCP sync side to pick up.
- `app/dialog_context_check.py` — `ContextCheckResultDialog` (findings,
  collapsible sections) and `ContextCoordinateFixDialog` (Google-Maps-link
  or per-finding coordinate entry, builds the fix list for
  `fix_coordinates()`).

**Changed modules:**
- `app/panel_outputs.py` — new "Data Management" section (Restore Data,
  Silo-Check + Repair, Force Refetch, moved in from `panel_connection.py`)
  plus the new "Context-Check" row (`_on_context_check()`,
  `_open_context_check_dialog()`, `_reset_after_coordinate_fix()`); a
  write-exclusion guard (`self._app._ctx_running`) prevents the
  coordinate-fix flow from running concurrently with a context sync,
  matching the project's single-writer-per-process GUI convention.
- `app/panel_connection.py` — Data Management section (Restore Data /
  Silo-Check / Repair / Force Refetch) moved out to `panel_outputs.py`;
  Export-to-Mirror, Import-from-Mirror, and Reset Token removed (redundant
  with the existing Daily Actions Mirror popup, or unused); `_build_ui()`
  now builds an otherwise-empty layout container.
- `app/panel_archive.py` — all `set_restore_button_state()` /
  `set_silo_check_button_state()` / `set_silo_repair_button_state()` call
  sites repointed from `panel_connection` to `panel_outputs`.
- `app/garmin_app_controller.py` — dead `check_mirror()` removed (no
  callers since the Export/Import-Mirror removal above).
- `garmin_app_base.py`, `app/panel_settings.py` — `_startup_mirror_check`
  thread-start call sites removed along with the button it updated;
  unused `threading` import dropped from `panel_settings.py`.
- `garmin/garmin_config.py` — new `CONTEXT_RESYNC_PENDING_FILE` path
  (`CONTEXT_DIR/_mcp_resync_pending.json`).
- `maps/metadata_map.py` — new `get_context_resync_pending()`, registered
  in `maps/gateway_map.py` under metadata kind `"context_resync_pending"`.
- `clients/mcp_sql.py` — new `invalidate_context_day(day, sources)`:
  clears the bookkeeping sets (`complete_sources_json`/
  `attempted_sources_json`) **and** pops each invalidated source out of
  `payload_json` itself — a query during the pending-resync window now
  returns "no data" instead of a stale, already-known-wrong value.
- `clients/mcp_update.py` — new `_apply_pending_context_resync()`, called
  from `sync_all()` right after `init_db()`. Pending entries carry a
  microsecond `marked_at` timestamp; re-marking the same `(date, source)`
  replaces the existing pending entry instead of being skipped, and the
  ack file (dedup against already-applied entries) compares the full
  `(date, source, marked_at)` triple and is pruned against the current
  pending set on every run — two back-to-back repairs of the same day are
  now both applied instead of the second one being silently swallowed.
- `context/context_collector.py` — new `_consume_context_resync_ack()`,
  called at the start of `run()`, clears the pending-resync marker once
  the file side has caught up.
- `compiler/build_manifest.py` — `context_silo_check.py`/
  `context_silo_repair.py`/`dialog_context_check.py` added to
  `SHARED_SCRIPTS` + `SCRIPT_SIGNATURES_BASE`; `check_mirror` signature
  entry removed.

**Verification:** full mocked test suite plus a real round-trip against
the production archive (`D:/Garmin_Data`) — a day's location was set to
New York via the repair flow, checked, and reverted to Herford, with
`sync_all()` run between each step. This surfaced two genuine bugs, not
caught by mocks alone: (1) the pending-marker/ack dedup keyed only on
`(date, source)`, so a second real repair of the same day was silently
dropped — fixed with the `marked_at` triple described above; (2)
`invalidate_context_day()` cleared bookkeeping only, leaving stale
`payload_json` values queryable during the resync window — fixed as
described above. Both fixes are covered by dedicated regression tests
(`test_mcp.py` §11g, `test_local_context.py` §14i) that reproduce the
exact failure sequence found live.

**Known limitations, deliberately out of scope:** the two-strikes-then-
accept-empty gap for genuinely *missing* (not overwritten) days is
unaffected by this delivery — the maintainer confirmed missing days are already
picked up by the regular sync path, no dedicated handling needed. The
time window between a repair's pending marker and the next `sync_all()`
pass is narrowed to "no stale data" but not eliminated — a query in that
window returns no data for the affected source until the MCP server's
next start (or a manual `refresh_cache()`) actually runs; closing that
window immediately would require the GUI process to call into the
already-running MCP server (a real inter-process call, e.g. via the
`mcp` SDK's client side against the existing `refresh_cache()` tool) —
confirmed as architecturally possible without touching the
single-writer-process assumption, but not built, since regular resync
timing (next MCP start) already covers the maintainer's stated need.

**Test result:** full regression run — `test_local.py` 788/788,
`test_local_context.py` 341/341, `test_dashboard.py` 472/472,
`test_app_logic.py` 176/176, `test_broker.py` 141/141, `test_mcp.py`
231/231, `pytest tests/test_qt_app.py` 175/175, `test_static.py`
(ruff + bandit + regression guards) 16/16 — 2340 checks total, all
green. Plus the real live-archive round-trip described above
(`D:/Garmin_Data`, not a test fixture).

## v1.7.2.2 — Chat Panel Polish & Quick Fixes

Small, independently shippable fixes and polish items from the chat panel
and encrypted-dashboards export — no architecture changes. Model switching
no longer wipes the conversation, Chat History gained multi-select delete,
chat turns are easier to tell apart at a glance, the Ollama model dropdown
sort order was verified (already in place), the MCP model table got an
informal timing-tendency section, and the encrypted-dashboard lock screen
now follows the active app theme instead of a hardcoded palette.
`garmin_extended_anaysis.py`'s T3 availability was investigated and
deliberately left as-is (see ROADMAP.md's "Not planned" section) — bundled
correctly on T3, but its trigger is a no-op there by design gap, not worth
fixing for a hidden Easter Egg.

**Changed modules:**
- `app/panel_chat.py` — `_chat_on_model_changed()` reduced to a documented
  no-op (model switch mid-chat no longer resets history); `_chat_append_line()`/
  `_chat_start_stream_line()` now color both "You"/"Assistant" speaker labels
  with the active accent color and add a leading blank line between turns;
  `_chat_on_open_history()`'s delete branch now loops over a list of paths
  instead of a single path
- `app/dialog_chat_history.py` — `QListWidget` switched to `ExtendedSelection`;
  Load stays enabled only for exactly one selection, Delete for one or more;
  `get_result()` returns a path list for `"delete"` (always a list, even for
  a single selection), unchanged single-string contract for `"load"`
- `app/popups/_dashboard_build.py` — passes the active `self._app` theme
  colors (`BG`/`BG2`/`ACCENT`/`ACCENT2`/`TEXT`/`TEXT2`/`RED`) into
  `dash_encryptor.encrypt_html()`
- `layouts/dash_encryptor.py` — `encrypt_html()`/`_build_wrapper()` gain
  optional keyword-only theme color parameters (default: the previous fixed
  Violet-Legacy palette) instead of hardcoded hex colors in the lock-screen
  CSS; stays a Leaf-Node (no `theme.py` import — colors are plain strings
  from the caller)
- `tests/test_qt_app.py` — `test_model_changed_triggers_new_chat_only_when_enabled`
  renamed/inverted to `test_model_changed_does_not_reset_history`; new
  multi-select tests for `ChatHistoryDialog` and `PanelChat`'s open-history
  delete path
- `tests/test_dashboard.py` — three new checks for `encrypt_html()`'s theme
  parameters (custom colors appear in output; default call keeps the old
  palette)
- `docs/README_APP.md` — new "Response time — informal tendency, not a
  benchmark" section under the MCP model suitability table, grounded in
  `mcp_test/` timing runs (external to this repo), explicit about the gaps
  that keep it from being a real benchmark
- `docs/REFERENCE_DASHBOARD.md` — `encrypt_html()` signature entry updated
  for the new keyword-only theme parameters
- `docs/ROADMAP.md` — v1.7.2.2 items resolved; `garmin_extended_anaysis.py`
  T3 item moved to "Not planned" with the investigation's finding
- `version.py` — `APP_VERSION` → `1.7.2.2`

**Test result:** targeted `pytest` runs per Baustein (7 + 14 + 84 relevant
tests, all green) plus the full `tests/test_dashboard.py` suite (472/472,
0 failed) run in-session. The canonical four-script suite
(`test_local.py`/`test_local_context.py`/`test_dashboard.py`/
`test_app_logic.py`) was not run end-to-end in this session — pending a
manual run before release.

## v1.7.2.1 — Codereview & Cleanup: panel_outputs.py / mcp_server.py Split, Timer Dispatch

Internal cleanup after v1.7.2 (In-App Chat) — panel_outputs.py and
mcp_server.py had accumulated size and duplication across several
feature rounds. No visible behavior change: every extraction was
verified body-identical (AST comparison), and for the MCP layer
additionally via real dynamic imports and real tool calls against the
actual SQLite/live query chain. Full session log in
`PROTOKOLL_experiment.md`, details per finding in
`changelog/anchor_delivery_v1701-*.md`.

**New modules:**
- `app/popups/capability_scan.py`, `app/popups/dashboard_create.py`,
  `app/popups/custom_dashboard.py`, `app/popups/encrypted_dashboards.py` —
  the four dashboard/config popups, extracted one file each from
  `panel_outputs.py`
- `app/popups/_dashboard_build.py` — shared dashboard-build/encrypt engine;
  also deduplicates two ~86-line byte-identical worker functions
  (`_run_custom_dashboard_encrypted`/`_run_encrypted_dashboards`) into one
  parameterized `run_encrypted()`
- `clients/mcp_field_registry.py` — pure-data field-unit/alias/
  category-bundle registry, extracted from `mcp_server.py`
- `clients/mcp_query_common.py` — shared query-routing helpers
  (`_route_query`/`_get_field_unit`/`_enrich_with_units`), used by
  `mcp_server.py` and the two new query modules below
- `clients/mcp_health.py` / `clients/mcp_context.py` — `query_health`/
  `query_context` and their routing/alias/fuzzy-match logic, moved out of
  `mcp_server.py`; registered back via programmatic `mcp.tool()(...)`
  decoration (avoids a circular import with `mcp_server.py`)

**Changed modules:**
- `app/panel_outputs.py` — four popups replaced by one-line delegates into
  `app/popups/`; 2443 → 1202 lines (−51%); 6 dead imports removed
- `clients/mcp_server.py` — query-serving core (7 functions + 1 constant)
  moved to the three new `clients/mcp_*.py` files above; 1753 → 688 lines
  (−61%); stale module-docstring claims about its own scope corrected
- `app/panel_timer.py` — `_timer_loop`'s two duplicated mode-dispatch
  elif-chains replaced by a `_mode_runners` dict
- `compiler/build_manifest.py` — all new files registered in
  `SHARED_SCRIPTS`/`SCRIPT_SIGNATURES_BASE`
- `tests/test_mcp.py` — three `patch("mcp_server._route_query", ...)`
  calls corrected to `mcp_health`/`mcp_context` after the split above
  (Python resolves the name against the function's *defining* module, not
  `mcp_server`) — found and reproduced via a real test run, not just
  theorized
- `docs/MAINTENANCE_GLOBAL.md` — line 916 reworded to fix a `doc_guard.py`
  false-positive (`no_match_found`)

**Test result:** 2386 checks across 14 suites — all green, ruff 0 errors,
bandit 0 HIGH.

## v1.7.2 — In-App Chat: MCP Tool-Calling, Cloud LLM Connector, Streaming, Session History

Delivers the In-App Chat tab (renamed from "Ollama-Chat" to "Chat") from a
plain, stateless Ollama Q&A panel into an agentic assistant: it can call the
MCP server's own tools to answer questions that need live data instead of the
daily-aggregate snapshot, speak to Anthropic/OpenAI as an alternative to a
local Ollama model, stream every plain-chat and Cloud+MCP reply token-by-token,
and save/resume conversations across sessions. Built as
`garmin_collector-3_experiment`, an isolated experiment branch (34 numbered
"Bausteine", full session log in that repo's `PROTOKOLL_experiment.md` and
`changelog/anchor_delivery_v172exp-*.md`) — merged back here as this release.

**New modules:**
- `clients/mcp_client.py` — typed HTTP client for the MCP server's own
  streamable-http endpoint (`is_reachable`/`list_tools`/`call_tool`),
  consumed by the chat panel's tool-calling turn loops
- `clients/mcp_process.py` — Start/Stop process control for
  `clients/mcp_server.py`, shared between the Chat tab and the MCP Server tab
- `clients/mcp_tool_chat.py` — Ollama + MCP agentic turn loop (`converse()`):
  call → inspect `tool_calls` → execute via `mcp_client` → feed result back →
  repeat, capped at `MAX_TOOL_TURNS`
- `clients/openai_tool_schema.py` — `to_openai_style_tools()`, the
  OpenAI-style tool-schema translator shared by Ollama and OpenAI (Ollama's
  own tool-calling schema was modeled on OpenAI's, so one converter serves
  both)
- `clients/cloud_llm_client.py` — Cloud LLM dispatcher: normalizes
  `chat()`/`chat_with_tools()`/`chat_stream()`/`chat_stream_with_tools()`
  across providers so callers never know which one is configured; adding a
  provider means adding one `cloud_llm_<name>.py` module plus one line here
- `clients/cloud_llm_anthropic.py` / `clients/cloud_llm_openai.py` — the two
  providers behind that dispatcher, each wrapping the official SDK
  (`anthropic>=1.5,<2`, `openai>=3.14,<4`). Anthropic needs real two-way
  message/tool-schema translation (`input_schema` instead of `parameters`,
  tool calls as `tool_use` content blocks instead of a separate field);
  OpenAI needs none, reusing `openai_tool_schema.py` unchanged
- `clients/cloud_tool_chat.py` — Cloud + MCP counterpart to
  `mcp_tool_chat.py` (`converse()`/`converse_stream()`), sitting on
  `cloud_llm_client.chat_with_tools()`/`chat_stream_with_tools()` instead of
  Ollama's
- `clients/chat_session_store.py` — chat session persistence under
  `<base_dir>/chats/`, one JSON file per conversation, auto-saved after every
  turn; SHA-256 content hash of `health_garmin.json` gates whether a
  `json`-datasource session can still be resumed live or only viewed
  read-only (`mcp`-datasource sessions are always resumable — the data is
  live at query time, never bound to a snapshot)
- `clients/cloud_credential_store.py` — stores the Cloud LLM API key in
  Windows Credential Manager, one entry per provider, via the same `keyring`
  mechanism `garmin/garmin_security.py` already uses for the Garmin token
  encryption key (no additional AES/PBKDF2 layer needed for a short string).
  `MCP_LLM_CONFIG_FILE` no longer carries the key at all — only
  `provider`/`model`
- `app/dialog_chat_history.py` — `ChatHistoryDialog`, lists saved chat
  sessions with Load/Delete, opened from the Chat tab's new "Chat History"
  button

**Changed modules:**
- `app/panel_chat.py` — Backend (`ollama`/`cloud`) and Source
  (`json`/`mcp`) dropdowns replace the earlier "Use MCP tools" checkbox;
  both lock for the duration of a running session once Start succeeds
  (previously a mid-chat switch only reset history without preventing a live
  `mcp`-backed conversation from silently mixing with a `json` one). Split
  view (MCP log tail) when Source is `mcp`. Plain chat and Cloud+MCP replies
  now stream token-by-token, one chat bubble per turn for Cloud+MCP, with a
  short "🔧 Calling `<tool>`…" marker between turns — Ollama+MCP stays
  non-streaming by deliberate, permanent choice (Ollama's own
  streaming+tool-calling combination is currently unreliable upstream,
  confirmed against a High-severity open Ollama issue). New "Chat History"
  button next to Start/Stop; every completed turn auto-saves via
  `chat_session_store.py`; loading a saved session locks Backend/Source
  immediately and renders the transcript read-only before Start is even
  clicked. Tab renamed from "Ollama-Chat" to "Chat" (`garmin_app_base.py`).
- `app/panel_mcp.py` / `clients/mcp_server_gui.py` — Provider field is now a
  dropdown sourced from `cloud_llm_client._PROVIDERS` instead of free text
  (closes a silent-typo failure mode); API key status label refreshes live
  per selected provider; warning label changed from "saved as plaintext,
  not encrypted" to reflect the new WCM storage.
- `clients/ollama_client.py` — `chat_with_tools()` (native + a
  content-text-JSON fallback for models that emit an otherwise-correct tool
  call outside the `tool_calls` field) and `chat_stream()` added; `chat()`
  untouched (duplicated rather than risk already-tested code, same
  precedent `chat_with_tools()` itself set).
- `clients/mcp_server.py` — `_cloud_llm_config_available()` now checks
  Windows Credential Manager instead of the (now key-less)
  `MCP_LLM_CONFIG_FILE`.
- `requirements.txt` (repo root) — added `mcp>=1.28,<2`, `anthropic>=1.5,<2`,
  `openai>=3.14,<4`.

**Post-doc-review fixes (real Windows builds — Bausteine 24–34):** the doc
round above closed against a build that had never actually run end-to-end on
Windows. A real T2/T3 build cycle (plus a code review) surfaced a further
round of fixes, all captured in `PROTOKOLL_experiment.md` and their own
`changelog/anchor_delivery_v172exp-19` through `-29`:
- Provider-name normalization closed on its write side too
  (`clients/cloud_credential_store.py::_username()`, single chokepoint) — the
  read side alone (above) left a save-then-read mismatch for a legacy-cased
  provider value.
- `clients/mcp_process.py` gained its own `sys.path` bridge to `garmin/`,
  no longer silently dependent on app-wide startup already having done it.
- The Chat panel's own worker threads (all four Backend×Source
  combinations) could die silently on a lazy-import failure with zero error
  shown — `app/panel_chat.py`'s workers now guard that import separately
  from the business-logic `try:`, so a failure always reaches the UI.
- PyInstaller hidden-import gaps closed for both targets: T2 was missing the
  entire MCP-client + Cloud-LLM chain (`httpx`/`mcp`/`anyio`/`jsonschema`/
  `pydantic`/`anthropic`/`openai`) — moved from `HIDDEN_IMPORTS_T3_EXTRA` to
  `HIDDEN_IMPORTS_COMMON`, since T2 needs the client side too and T3 already
  had it. T3's own gap (`anthropic`/`openai` missing outright, breaking the
  T3.1 self-test) was fixed first and is what surfaced the T2 gap.
- The T3 ZIP had grown from ~380 MB to >8 GB, and T2 briefly inherited the
  same growth once it gained the `anthropic`/`openai` hidden imports: `openai`
  has an optional `pandas` extras path that PyInstaller's Analysis follows
  regardless of whether it is ever used, and an unrelated project's
  `torch`/`pandas`/`scipy` happened to be installed on the same build
  machine's global Python. Fixed at the root: both build targets now build
  against a shared, isolated venv (`compiler/build_manifest.py::
  BUILD_VENV_DIR`, `D:\Garmin\.venv_gla`) instead of `sys.executable`, so a
  package installed for a different project on the same machine can never
  again be swept into a GLA build.
- Both frozen `_register_embedded_packages()` copies (`clients/mcp_server.py`
  and `garmin_app_standalone.py`) never added the `scripts` root itself to
  `sys.path`, only its subfolders — `clients/cloud_llm_client.py`'s
  module-level `import frozen_paths` (reached via `mcp_server_gui.py`) raised
  `ModuleNotFoundError` in a real T3.3 run. Both fixed; T3.1 had the same gap,
  just never triggered (Cloud backend was never exercised there).
- The MCP Stop button (Chat panel and MCP Server tab) now tries the PID
  `start()` itself remembered first (`clients/mcp_process.py::
  _kill_pid_tree()`, `taskkill /T /F` — a tree-kill, since a `.bat`-launched
  T2 process or a `--onefile` T3.3 bootloader means the remembered PID is not
  always the actual listener), falling back to the pre-existing `netstat`
  scan only if that fails — verified live, working in T2/T3.1/T3.3.
- Starting the Chat panel again after Stop (no "Neuer Chat" click in
  between) left the previous conversation visible on screen even though the
  model-facing history was already reset — `app/panel_chat.py::
  _chat_load_system_prompt()` now clears the view too.
- New `compiler/build_gui.py` ("🦄 Garmin Local Archiv Builder", Tkinter,
  `bat/run_build_gui.bat`) — copies the working directory into a chosen,
  cleared build folder and runs the Qt-test-gate + `compiler/build_all.py`
  with a live, elapsed-time-stamped log; running `build_all.py` as its own
  child means PyInstaller's own console output (previously missing from
  `build_all_log.txt`) reaches the log automatically. Verified end-to-end on
  a real Windows build (T2 + T3, all three EXEs).

**Deliberately not built / not planned:**
- Streaming for Ollama+MCP — permanent, not deferred: Ollama's own
  streaming+tool-calling support is currently unreliable (see above);
  established client libraries work around this the same way this project
  already does (non-streaming whenever tools are involved).
- qwen3/qwen2.5-coder enforcement for the `mcp` datasource — stays an
  advisory hint (`_mcp_model_hint`), any installed Ollama model remains
  technically selectable.
- Live verification against the real Anthropic/OpenAI APIs — every Cloud
  code path is grounded against the installed SDKs' own type stubs and
  covered by mocked-SDK tests, but no API key was available during this
  experiment; pending a live smoke test before production use.
- `mcp_update.py`'s raw traceback on a manual `.bat` launch while another
  instance already holds the port (detection itself is correct, only the
  error presentation is unhandled) — flagged, not yet fixed.
- `daily_update.exe` (T3.2) bundles the same full hidden-import set as
  T3.1/T3.3 (PyQt6, tkinter, the whole MCP/Cloud-LLM chain) though the
  headless sync task needs none of it — cosmetic/size only, not a
  correctness issue; not yet split out.

**Test result:** 302 / 302 (`test_qt_app.py`, `test_cloud_llm.py`,
`test_mcp_tool_chat.py`, `test_cloud_tool_chat.py`,
`test_chat_session_store.py`, `test_cloud_credential_store.py`,
`test_mcp_process.py`) + 176 / 176 (`test_app_logic.py`) + 16 / 16
(`test_static.py`) + 1892 / 1892 (`test_local.py`/`test_local_context.py`/
`test_dashboard.py`/`test_broker.py`/`test_mcp.py`, unaffected by this
release — no pipeline/broker code touched) — 2386 total, all green, `ruff`
clean. Verified against real T2/T3 Windows builds (previous doc round was
tests-only; see the fixes above).

## v1.7.1.17 — Sync Field-Registry Reconciliation + steps Ambiguity Fix + Doc Cleanup

Closes the structural gap `v1.7.1.16`'s own "Migration note" and
`REFERENCE_MCP.md`'s "Cache rebuild note" documented: `mcp_update.py`'s
sync logic could not detect a newly-registered field in an
already-synced source, requiring a manual `mcp_cache.db` deletion after
every future `_FIELD_MAP` growth.

**Fix 1 — automatic field-registry reconciliation.** New
`mcp_field_registry` table (`mcp_sql.py`) stores the field set seen at
the last sync per domain (`"health"`, `"context:<source>"`). A new
`_reconcile_field_registry()` (`mcp_update.py`), called at the start of
every `sync_all()` pass, compares the live field set
(`mcp_map.list_available_fields()`) against the stored one; when a
domain has gained fields since it was last registered, the affected
sync-delta state is reset (`mcp_health_days.last_attempt_synced` to
`NULL` for health, the affected source removed from
`complete_sources`/`attempted_sources` for context) so the same
`sync_all()` pass that detects the drift also resolves it — no manual
DB deletion needed for any future field-registry growth.
`sync_all()`'s result dict gains `field_registry_resets: list[str]`,
the domain names that triggered a reset this run (empty in the normal
case).

**Fix 2 — `steps` short-form is ambiguous, not an alias.**
`HEALTH_FIELD_ALIASES["steps"] = "steps_series"` predates `v1.7.1.16`'s
`steps_total` field — since then, "steps" has been silently resolving
to the intraday series while the equally-valid daily total sat
unreachable under the same short name. Live test run 19
(`qwen2.5-coder`/`qwen3` family, `mcp_test/results/
lauf_19_20260914_v17116/`) surfaced this: "Wie viele Schritte bin ich
insgesamt gegangen?" returned the `steps_series` value (e.g. 286/1090/
3825/5090) instead of the correct `steps_total` daily sum (2595) for
several models. `steps` moved from `HEALTH_FIELD_ALIASES` to
`HEALTH_FIELD_AMBIGUOUS` (`["steps_total", "steps_series"]`, aggregate
before series, same convention as the existing `spo2`/`stress`
entries) — `query_health(field="steps", ...)` now returns the same
`did_you_mean` prompt already used for those two fields instead of
silently picking one candidate.

**Fix 3 — doc corrections.** `REFERENCE_MCP.md`'s "Cache rebuild note"
(manual `mcp_cache.db` deletion instruction) replaced with a
description of the new automatic reconciliation from Fix 1.
`FIELD_UNITS` (`mcp_server.py`) gains the six `bp_*` units (`mmHg`/
`mmHg`/`mmHg`/`mmHg`/`count`/`text`, already documented in
`REFERENCE_GARMIN.md` but never carried over here since `v1.7.1.14`).
Field-count comments in `mcp_server.py` and `REFERENCE_BROKER.md`
corrected from "54 fields" to the actual 55 (`_FIELD_MAP`'s real
length — 32 pre-`v1.7.1.16` + 23 new).

**Addendum (2026-09-19, found while restructuring `REFERENCE_MCP.md`
into a topic-organized reference):** Fix 3's doc corrections above did
not extend to `REFERENCE_MCP.md`'s own description of
`HEALTH_FIELD_ALIASES`/`HEALTH_FIELD_AMBIGUOUS` — it kept listing
`steps` under the alias table (3 entries: `steps`, `hrv`, `hill`)
instead of the ambiguity table per Fix 2 above, and stayed that way
through the file's later `v1.7.2.1` split-description section too.
Corrected in the rewrite.

## v1.7.1.16 — wind_speed_max Priority Fix + 23 Health Field Registrations

Derived from a live MCP test session with a frontier model (Claude Sonnet
5, direct MCP connection) run as a comparison against the existing
Ollama/small-model test catalogs. Full session documentation in
`NOTES_v1_7_1_16.md`.

**Fix 1 — wind_speed_max source-priority merge now applies through every
resolution path.** The brightsky/DWD-vs-weather/Open-Meteo per-day
priority merge (introduced `v1.7.1.12` for the direct-field-name path)
was still bypassed by two other paths that can also land on
`wind_speed_max`: a `CONTEXT_FIELD_ALIASES` hit (`"wind_speed"`,
`"max_wind_speed_dwd"`, `"max_wind_speed"`, `"wind_max"` all alias to it)
and a difflib near-match auto-resolve — both returned right after
fetching, before the merge could run, so a request like `query_context
max_wind_speed ...` returned both sources' conflicting raw values instead
of one prioritized value. Fixed by extracting the merge into a shared
`_fetch_context_field()` helper used by all three resolution paths. No
behavior change for the already-correct direct-field-name path.

**Fix 2 — 23 previously unregistered health fields.** Triggered by
`respiration_avg`: the daily respiration average was already computed by
`garmin_normalizer.summarize()` and sitting in `summary/*.json`, but
`query_health()` had no way to reach it — only the ~70 KB/day
`respiration_series` (intraday) was registered, so any natural-language
question about breathing rate returned a response large enough to
overflow smaller models' context windows. A full audit of `summarize()`
against `garmin_health_map.py`'s `_FIELD_MAP` found 22 more fields in the
same situation (value already computed and archived, never registered) —
`hrv_weekly_avg`, `hrv_status`, `hrv_feedback`, `stress_max`,
`body_battery_min`, `body_battery_end`, `heart_rate_max`,
`heart_rate_min`, `heart_rate_avg`, `steps_total`, `steps_goal`,
`floors_climbed`, `intensity_min_moderate`, `intensity_min_vigorous`,
`distance`, `calories_active`, `calories_total`, `readiness_score`,
`readiness_level`, `readiness_feedback`, `training_status`,
`training_load_7d`. All 23 registered — every one already had a working,
verified `summarize()` extraction (none had the unverified-shape
"raw-passthrough" situation blood pressure was in before `v1.7.1.14`).
`calories_active`/`calories_total` are gated in `_CAPABILITY_FIELDS`
against the same `get_calories_daily` endpoint `calories_resting` already
uses — no new capability gate. All others are Baseline (always-fetched
endpoints, no Capability-Scan opt-in needed). See `REFERENCE_GARMIN.md`
and `REFERENCE_BROKER.md` for the full field table.

**Fix 3 — `get_archive_metadata()` docstring clarified (no behavior
change).** The documented "last 30 days + `note` field" convenience for
the five date-filterable metadata kinds only exists on the live path
(`mcp_map.py`); the SQLite-cached path actually taken today
(`mcp_sql.get_metadata_range()`) returns an empty result with no `note`
when both dates are omitted — deliberate on that path, but previously
undocumented at the public tool's own docstring.

**Migration note — the 23 new fields need a one-time cache rebuild to
appear on already-archived days.** `mcp_health_days` (SQLite) only
rebuilds a day's cached payload when that day's quality-log
`compare_value` changes — adding a field to `_FIELD_MAP` does not itself
trigger that, so `refresh_cache()` alone leaves already-synced days with
their old, field-incomplete payload. The underlying `summary/*.json`
files already have the data (verified live against archive days back to
2019-10-13 and confirmed no re-normalization is needed), so no re-fetch
from the Garmin API is required — deleting `garmin_data/sqlite/
mcp_cache.db` and restarting the server (or, before that, checking that
none of your `summary/*.json` files predate the relevant `summarize()`
fields) rebuilds the cache from the existing archive and makes all 23
fields available for every already-archived day. See
`NOTES_v1_7_1_16.md` for the full verification trail. This is a general
limitation of the sync design, not specific to this release — any future
`_FIELD_MAP` addition will need the same rebuild to reach historical
days.

**Correction (caught live, post-deploy) — `steps` renamed to
`steps_total`.** Originally registered as `steps`, which collided with
the pre-existing `HEALTH_FIELD_ALIASES["steps"] = "steps_series"` —
alias resolution runs before any `_FIELD_MAP` lookup in `query_health()`,
so the new field was unreachable dead code. Renamed to `steps_total`
(no collision; matches the `calories_total` naming already used in this
same release). `steps` itself is unaffected and continues to resolve to
`steps_series` as before.

**New modules:** none.

**Changed modules:**
- `clients/mcp_server.py` — `_fetch_context_field()` helper extracted;
  `CONTEXT_FIELD_ALIASES` and difflib near-match branches in
  `query_context()` now route through it; `FIELD_UNITS` gains 23 entries;
  `get_archive_metadata()` docstring clarified.
- `maps/garmin_health_map.py` — 23 new `_FIELD_MAP` entries
  (`steps_total`, not `steps` — see correction above);
  `_CAPABILITY_FIELDS` gains `calories_active`/`calories_total`.
- `tests/test_mcp.py` — two new checks for the `wind_speed_max` direct
  path (regression) and the alias path (the actual fix); a third new
  check confirming `steps_total` resolves directly without hitting the
  `steps` alias.
- `tests/test_dashboard.py` — capability-field-count delta assertion
  corrected (`-12` → `-14`) for the two new gated fields.

**Test result:** 788 / 299 / 469 / 136 / 186 / 169 / 80 / 16 — all green
(2143 checks total).

## v1.7.1.15 — Ozone Field Ambiguity + Explicit Empty-Result Signal (query_context/query_health)

Two small, independent fixes to field-name resolution, derived from the
2026-09-10/2026-09-12 MCP test runs (MCP_TESTLAUF_BERICHT_2026-09.md).

**Fix 1 — "ozone" now a registered ambiguity case.** The bare word
"ozone" was previously in neither `CONTEXT_FIELD_ALIASES` nor
`CONTEXT_FIELD_AMBIGUOUS` — a deliberately deferred open item since
v1.7.1.12 (several decorated variants like "ozone_max"/"ozon" were
already registered aliases, but the bare word itself was left
unresolved, causing inconsistent model behaviour: refusal, silent
auto-resolve, or self-contradiction across phrasing variants in the
test runs). Added to `CONTEXT_FIELD_AMBIGUOUS` alongside the five
existing air-quality entries (pm25/pm2_5/pm10/no2/air_quality_index),
resolving to the existing error/did_you_mean response shape — no new
response concept. Target field pair (`airquality_ozone`/
`airquality_ozone_series`) was already fully registered in
`airquality_map.py`, no change needed there.

**Fix 2 — `_meta["has_data"]` signal on resolved-but-empty results.**
A field correctly resolved but with no values for the requested date
range previously returned a result structurally identical to an
in-progress/incomplete response (`"context"/"health": {}`) — at least
one model (qwen2.5-coder:7b) repeatedly misread this as a signal to
retry (hitting MAX_TOOL_TURNS) or fabricated a value instead of
reporting "no data" (see test run details). `_enrich_with_units()`
now sets `_meta["has_data"] = False` whenever every "values" array it
finds during its existing unit-enrichment pass is empty — covers both
observed empty shapes (a fully empty domain dict, and a registered
field with an empty "values" list). Deliberately centralized in
`_enrich_with_units()` rather than duplicated across the 8 individual
return sites in `query_context()`/`query_health()` — one place, no
import overhead, automatically covers both domains. `has_data` is only
set on the negative case (never `true` on success), matching the
existing convention for `field_resolved_from`/`field_used`.

**Validation — Lauf 16 (5 models × 9 questions,
question_catalog_patch-v17115.py).** Fix 1: 100% correct
ambiguous-field responses across all 5 models, no regression on
control questions (full field name, existing alias). Fix 2: zero
fabricated values across all models (the original core risk) — one
remaining MAX_TOOL_TURNS case (qwen2.5-coder:7b, query_health) where
the server signal is set correctly but the model still doesn't act on
it; confirmed as a model-behaviour limit, not a server defect (the
same model/field pair succeeds cleanly on the query_context side).
Full analysis in NOTES_v1.7.1.15.md.

**New modules:** none.

**Changed modules:**
- `clients/mcp_server.py` — `"ozone": ["airquality_ozone",
  "airquality_ozone_series"]` added to `CONTEXT_FIELD_AMBIGUOUS`;
  `_enrich_with_units()` extended to set `_meta["has_data"] = False`
  on resolved-but-empty results.
- `tests/test_mcp.py` — 9 new checks: ozone-ambiguity regression test
  (query_context side, mirrors the existing spo2/stress pattern) plus
  a has_data block covering both empty-shape cases on both domains,
  with a success-path guard confirming no `has_data` key on results
  that do carry data.

**Test result:** 179 / 179 — all green.

## v1.7.1.14 — Blood Pressure Integration: Summary Rollup (#7) + Live-Fetch (#9)

Closes the two-part gap Gene-Howard reported: `get_blood_pressure` was
archived correctly but never surfaced in the daily summary or any
dashboard (Issue #7), and the Live/Intraday sync never fetched blood
pressure or body composition data at all (Issue #9). Together the two
issues close the full loop — data arrives (#9) and is visible on the same
day (#7).

**Phase 1 — Composite field type: evaluated, not built.** Before any
code, an open architectural question was resolved: `blood_pressure`'s
`worstReading` value (`{systolic, diastolic, pulse, timestamp}`) is a
tuple, not a scalar — GLA's two existing field types (daily scalar,
intraday series) don't fit it. Two options were weighed: a new,
reusable Composite field type routed through `garmin_health_map.get()`
(Option A), or a plain structured object stored directly in the summary,
outside the broker contract entirely (Option B). Option A was rejected —
Rule-of-Three: only one confirmed use case (blood pressure) exists;
Body Composition was raised as a hypothetical second case but neither
confirmed nor structurally verified, and building a reusable
generalisation on one confirmed case risks a wrong-shaped abstraction if
the second real case turns out structurally different (checked
concretely against the planned v1.8 FIT pipeline, which would need its
own field type regardless — an activity-level, not day-level, structure).
Option A would also have required a contract change to `explorer_
garmin-context_html_dash.py` and `custom_dash_builder.py` — two
generic, working modules — for a single current consumer. **Option B
chosen:** `worstReading` lives as a plain nested object in the
`blood_pressure` summary section, read directly by any consumer that
needs it — not registered in `_FIELD_MAP`, not visible to Explorer/
Custom Dashboard Builder (same pattern already used for
`sleep_score_feedback` via `_EXCLUDE_FROM_DAILY`).

**Issue #7 — BP rollup in daily summary.** `blood_pressure` moves out of
`_RAW_PASSTHROUGH_FIELDS` (13 → 12 entries) — the six day-level aggregate
values (`highSystolic`, `highDiastolic`, `lowSystolic`, `lowDiastolic`,
`numOfMeasurements`, `category`) are pulled 1:1 from Garmin's own daily
aggregate (`raw["get_blood_pressure"]["measurementSummaries"][0]`,
confirmed structure from real multi-reading-day payload data supplied in
the issue thread) and registered as six new `bp_`-prefixed `_FIELD_MAP`
scalars, each gated in `_CAPABILITY_FIELDS` against `get_blood_pressure`
(consistent with the existing Capability-Scan gating for
account-dependent fields — BP requires a compatible measurement device
or manual entry, not universally present). `worstReading` has no
day-level Garmin aggregate for pulse — derived from `measurements[]`:
the individual measurement whose own `category` matches the day's worst
category. When more than one measurement shares that category, the
chronologically latest one wins (sorted by `measurementTimestampLocal`)
— deterministic regardless of the raw list's own order, which real
payload data confirms is not guaranteed chronological. `get_daily_weigh_ins`
was checked during this work for a conflicting registration — none
found: its `_RAW_PASSTHROUGH_FIELDS` entry is independent of the
`body_weight` field (bound to `get_body_composition` in both
`_FIELD_MAP` and `_CAPABILITY_FIELDS`) and needed no change.

**Issue #9 — BP + Body Composition in Live-Fetch.**
`garmin_live_fetch.py::_ENDPOINTS` grows from 8 to 10 entries and its
tuple shape gains a third element, `capability_gate` (`None` for the
eight always-on baseline endpoints, unchanged from before this session;
the Capability-Scan endpoint name for the two new gated entries). A
gated endpoint is fetched only if the user has enabled it via Settings →
API Scan → Edit Config (`capability.load_config()`, same
`enabled_by_user` double-gate the broker already applies) — not attempted
at all otherwise, so a disabled endpoint is never counted against
`fetch_live()`'s success ratio. The log/progress denominator was changed
from the previous static `len(_ENDPOINTS)` to a new `attempted_count`
running total for the same reason: with a static denominator, an account
with both new endpoints disabled would have logged "8/10 endpoints" for
a fetch that in fact succeeded on all eight attempted endpoints.
`get_daily_weigh_ins` deliberately excluded from `_ENDPOINTS` — confirmed
by the issue reporter as a byte-identical duplicate of
`get_body_composition` on accounts without a smart scale (`sourceType:
"MANUAL"`).

**New modules:** none.

**Changed modules:**
- `maps/garmin_health_map.py` — `blood_pressure` removed from
  `_RAW_PASSTHROUGH_FIELDS`. Six new `bp_*` scalar entries added to
  `_FIELD_MAP` (`daily` descriptor only, same shape as existing
  Capability-Scan pilot fields). Six corresponding entries added to
  `_CAPABILITY_FIELDS`, all gated on `get_blood_pressure`.
- `garmin/garmin_normalizer.py` — `summarize()`: new `blood_pressure`
  section — six scalars read from `raw["get_blood_pressure"]
  ["measurementSummaries"][0]`, plus a derived `worstReading` object
  (see Issue #7 above for the tiebreak rule). `CURRENT_SCHEMA_VERSION`
  3 → 4 — purely additive change, but bumped anyway so the self-healing
  / schema-migration loop regenerates already-archived days' summaries
  from `raw/` automatically (which already holds the full
  `get_blood_pressure` payload for those days — the original Issue #7
  gap was archived-but-not-surfaced, not missing data).
- `garmin/garmin_live_fetch.py` — `_ENDPOINTS` tuple shape extended to
  `(method, key, capability_gate)`, grown to 10 entries. `fetch_live()`:
  capability config loaded once per call (same immutable-snapshot
  pattern as the Daily Sync's capability-gated fetch), gated endpoints
  skipped when not `enabled_by_user`. Log/progress denominator changed
  from `len(_ENDPOINTS)` to a new `attempted_count`.

**Test files:**
- `tests/test_broker.py` — two `13`-field assertions corrected to `12`
  (`health_map.list_raw_fields`, `gateway_map.list_raw_fields
  (domain="health")`).
- `tests/test_dashboard.py` — `_SUMMARY` fixture gains a `blood_pressure`
  section (test values from the real multi-reading-day payload in the
  issue thread). New broker-contract check for `bp_high_systolic` as a
  representative of the six new fields. Two further corrections found
  only by the first post-anchor test run, not anticipated by the DEPS
  scan (its patterns targeted `_RAW_PASSTHROUGH_FIELDS` text occurrences,
  not result-assertions derived from that constant's length):
  `list_raw_fields()` direct-call assertion (`13` → `12`, a third
  occurrence beyond the two in `test_broker.py`) and the `active_only`
  exclusion-count assertion (`-6` → `-12`, six old + six new capability
  fields).
- `tests/test_local.py` — `_ENDPOINTS` structure assertions updated to
  the 3-tuple shape and 10-entry count; two new checks added for the
  gated endpoints themselves. Progress-callback completeness check
  scoped to `capability_gate is None` entries only — the Capability
  config is deleted earlier in this test file's run, so the two gated
  endpoints are never attempted in this scenario and must not be
  expected in the progress messages. Found via a runtime crash
  (`ValueError: too many values to unpack`) in the first post-Anchor-8
  test run, not by the DEPS scan.

**Test result:** 788 / 299 / 469 / 136 / 170 / 169 / 80 / 16 — all green.

**Drift-Check (`build_dep_map.py`, 2026-09-12_Run-01 → 2026-09-12_Run-02):**
0 NEU, 0 WEG, 0 GEKIPPT-Regression, 0 GEKIPPT-Verbesserung — clean.

---

## v1.7.1.13 — body_battery Parseability Bug (#6) + HRV lastNight Field Mapping (#8)

Two independent bugfixes from confirmed GitHub issues, bundled into one
session because both are small and risk-free (separate anchors, no
schema impact, no architectural overlap between the two).

**Issue #6 — `assess_quality_fields()` marked `body_battery` as `"failed"`
on nearly every archived day.** Root cause turned out to be different
from the reporter's initial diagnosis: `_assess.py` already had the
two-location fallback (`stress.bodyBatteryValuesArray` /
`body_battery[0].bodyBatteryValuesArray`) introduced in `v1.6.5.8` (F8) —
the actual defect was one level deeper, in `garmin_normalizer.
_parse_list_values()` itself. For list/tuple items, the function always
read `item[1]` regardless of the `dict_key` argument passed in — a call
site passing `dict_key=2` (the `[ts, status, value]`/`[ts, status, value,
extra]` triplet/quadruplet shape `bodyBatteryValuesArray` actually uses,
confirmed against real archive data from the issue reporter,
2026-09-05) silently read the non-numeric status string at index 1
instead of the value at index 2, producing an empty parse result and
therefore a `"failed"`/`"low"` label despite valid underlying data.
`dict_key` is now a real positional index for list/tuple items when
passed as `int` (dict-key lookup unchanged for `dict` items). All
existing callers pass `dict_key=1`, so their behaviour is unchanged
(`item[1] == item[dict_key]` when `dict_key == 1`) — only the previously
broken `dict_key=2` call site in `_assess.py` starts working correctly.
`garmin_normalizer.summarize()`'s own body_battery aggregation was never
affected — it has always used its own inline index-2 loop, independent
of `_parse_list_values()`, which is why the reporter correctly observed
the daily summary computing correct values while the quality label was
wrong.

**Issue #8 — `hrv_last_night_ms` read the wrong Garmin field.**
`summarize()` read `safe_get(hrv_sum, "lastNight") or
safe_get(hrv_sum, "lastNight5MinHigh")` — `"lastNight"` never exists in
the real Garmin payload (the correct key is `"lastNightAvg"`), so the
`or` fallback fired unconditionally, silently substituting the night's
peak 5-minute reading for what the field name promises is an average.
Confirmed via two independent day-by-day comparisons against raw data
(2026-09-07/08). Fixed at three independent locations that each read
the same underlying Garmin field with the same wrong key, found via a
DEPS scan run for this session (only one of the three was known at
session start):
- `garmin_normalizer.py::summarize()` — corrected to `"lastNightAvg"`,
  fallback removed entirely (a missing value now surfaces as `None`
  rather than silently substituting a differently-shaped value).
- `garmin/quality/_assess.py::assess_quality_fields()` — same wrong key
  in the `hrv` field's quality-label check (`"medium"` vs `"low"`),
  independent of `summarize()`. Corrected the same way, no fallback
  added, for consistency with `summarize()` — a `"medium"` label here
  must mean the value actually stored under `hrv_last_night_ms` is
  present.
- `maps/garmin_health_map.py::_FIELD_MAP["hrv_last_night"]["live_nested"]`
  — primary candidate corrected to `"lastNightAvg"`. Unlike the two
  archive-side locations above, the fallback to `"lastNight5MinHigh"` is
  **deliberately kept** here: this is the live-only snapshot path (no
  archive equivalent to fall back to per its own docstring), and Garmin
  may not have finished computing `lastNightAvg` yet at the time of day
  this is typically queried — a peak-value stand-in is judged acceptable
  for a live snapshot in a way it is not for an archived daily value.

**New modules:** none.

**Changed modules:**
- `garmin/garmin_normalizer.py` — `_parse_list_values()`: `dict_key`
  type hint corrected `str` → `int | str`, positional-index branch added
  for list/tuple items. `summarize()`: HRV primary key corrected,
  fallback removed.
- `garmin/quality/_assess.py` — `assess_quality_fields()`: `hrv` field
  primary key corrected, no fallback added.
- `maps/garmin_health_map.py` — `_FIELD_MAP["hrv_last_night"]
  ["live_nested"]`: primary candidate corrected, fallback candidate
  unchanged (deliberate asymmetry, see above).

**Test files:**
- `tests/test_local.py` — new `_parse_list_values` unit checks
  (`dict_key=2` on the real 4-element triplet shape from the issue
  report; `dict_key=1` regression guard; short-tuple-with-`dict_key=2`
  skip, not `IndexError`) and new `assess_quality_fields()` integration
  checks reproducing the real triplet shape from GitHub Issue #6
  (`body_battery` → `"high"`, was `"failed"`). 780 → 786.
- `tests/test_dashboard.py` — `_LIVE_SNAPSHOT`'s HRV fixture updated
  from `"lastNight"` to `"lastNightAvg"` (primary-candidate test);
  `_LIVE_SNAPSHOT_HRV_FALLBACK` fixture unchanged in shape — still
  correctly exercises the deliberately-kept fallback path.

**Found but deliberately not fixed:** `raw["body_battery"]`'s top-level
fallback path (both in `_assess.py` and `garmin_normalizer.summarize()`)
still expects a shape real Garmin data never has in practice (a dict with
a `bodyBatteryValuesArray` key, where the real top-level `body_battery`
is a list of device-segment dicts) — pre-existing, inert, independently
confirmed dead in the `v1.6.5.8` (F8) session and unrelated to either fix
in this session.

**Drift-Check (`build_dep_map.py`, 2026-09-11_Run-01 → 2026-09-12_Run-01):**
0 NEU, 0 WEG, 0 GEKIPPT-Regression, 0 GEKIPPT-Verbesserung — clean.

**Test result:** 786 / 299 / 465 / 136 / 170 / 169 / 80 / 16 — all green,
ruff 0 errors, bandit 0 HIGH.

---

## v1.7.1.12 — Context/Health Field Name Resolution: Alias Tables, Ambiguity Queries, Domain Classification

The field name fallback in `query_context()`/`query_health()` has been refined, building on the `v1.7.1.11` session 5 cutoff reduction (0.8 → 0.65).
Four related corrections, one production release (2026-09-10/11), three of which were found during the actual `test_mcp.py` test run and were not planned in advance.

`CONTEXT_FIELD_ALIASES` (36 entries) addresses curated, empirically confirmed mismatches for short/generic field names — 4 of which were previously identified as cutoff-0.65 mismatches in run 12b (`humidity`, `pressure`, `air_pressure`, `wind_speed`), and 32 more were individually re-verified against the current registry from the run-11 appendix A candidate list. `CONTEXT_FIELD_AMBIGUOUS`/`HEALTH_FIELD_AMBIGUOUS` (7 fields total) introduces a new query mechanism for cases where the requested name does not distinguish between daily value and time series (`pm25`/`pm2_5`/`pm10`/`no2`/`air_quality_index` for Context, `spo2`/`stress` for Health) — deliberately not using a new response format, but reusing the existing `error`/`did_you_mean` schema to avoid burdening weaker local models with an additional concept. `spo2`/`stress` were not originally planned but were discovered as a side effect of the cutoff-0.65 reduction: the documented `v1.7.1.9` decision to deliberately not resolve `spo2` was overridden by the reduced cutoff — a systematic scan of all 26 Health fields revealed the same previously undiscovered error for `stress`.

A more structural correction, also found during the test run: the domain affiliation check in `query_health()`/`query_context()` previously occurred AFTER the difflib similarity check, instead of before — with `cutoff=0.65`, this could cause an exact, registered field from the other domain to be incorrectly resolved to a similarly named field in the wrong domain before the actual domain confusion message was reached. A systematic scan of both field registrations found eight such cases (four in each direction); the correction moves the domain classification before the similarity comparison — "classify first, then compare" instead of the reverse.

Fourth correction: `wind_speed_max`'s existing daily tie-break (`brightsky` before `weather`, `v1.7.1.5`) was only accessible via the bundle path (`field="weather"`)— a direct field query (`field="wind_speed_max"`) completely bypassed it and provided both source values without resolution. Now, the same value priority also applies in the direct path, without location/configuration checks (the fetch-side Germany bounding box in `context_collector.py` already encodes this decision completely into file existence — a value check is equivalent).

Two pure test fixture corrections without changes to production code:
`"sunshine_duratio"` (two test cases) and `"pollenbirch_series"` no longer matched uniquely with `cutoff=0.65` — replacement cases or reformulation as a documented collision case, the latter after confirmation that with `cutoff=0.65`, no `_series` field remains uniquely identifiable for the tested typo pattern (all 19 fields checked) — an open fundamental question, deliberately not resolved today.

**Verified against an actual LLM test run** (`qwen2.5-coder:7b` + `qwen3:8b`, 80 targeted questions × 2 models = 160 cases, targeted run instead of full catalog): 160/160 server-side answers correct — all 36 aliases resolved reliably, all 8 domain regression cases corrected, all 3 `_series` collision examples as documented. Model-dependent variance observed in the ambiguity query (`qwen2.5-coder:7b` respected it in 1/7, `qwen3:8b` in 5/7 cases) — model behavior, not a server finding.

**REFERENCE_MCP.md recreated** — the `## mcp_map.py` section from `REFERENCE_BROKER.md` (more than half of the original file) moves to a separate file, including today's v1.7.1.12 additions. `REFERENCE_BROKER.md` retains only the generic broker basis.

**Changed modules:**
- `clients/mcp_server.py` — `CONTEXT_FIELD_ALIASES`, `CONTEXT_FIELD_AMBIGUOUS`, `HEALTH_FIELD_AMBIGUOUS` added.
  `query_context()`/`query_health()`: Alias/ambiguity check before bundle/difflib check; domain registry check before instead of after the difflib call (both functions); `wind_speed_max` special case in the direct field path (one Fan-Out ratio call instead of two identical calls, `_meta` correctly inherited instead of overwritten — both errors from a previous draft found during review of `mcp_sql.py` and corrected before release).

**Test files:**
- `tests/test_mcp.py` — new checks for all three mechanisms;
  `"sunshine_duratio"` (two instances) → `"condiiton"` (cutoff-0.65 fixture correction); `"pollenbirch_series"` check reformulated to documented collision case (analogous to the existing `airquality_european_aqi_series` case); new `spo2`/`stress` ambiguity test block replaces the previous pure unknown-field check for `spo2`. 168 → 170.

**Documentation:**
- `docs/REFERENCE_MCP.md` — newly created (split from `docs/REFERENCE_BROKER.md`), plus a dedicated `v1.7.1.12` section with all four mechanisms and the LLM test results.
- `docs/REFERENCE_BROKER.md` — MCP section removed (moved to `REFERENCE_MCP.md`), file header and broker overview table now refer to it; three internal "see mcp_map.py section below" references corrected, which would otherwise have pointed to nothing.
- `docs/MAINTENANCE_GLOBAL.md` — two `REFERENCE_BROKER.md` references (spo2 collision analysis, sleep_score Fan-Out ratio bug) corrected to `REFERENCE_MCP.md`.
- `NOTES_v1.7.1.12.md` — complete session documentation: all six goals (original three + three found during testing), rejected alias candidates with justification, open issues for follow-up sessions.

**Test result:** 780 / 299 / 465 / 136 / 170 / 169 / 80 / 16 — all green.

**Addendum (2026-09-19, found while restructuring `REFERENCE_MCP.md`
into a topic-organized reference):** "36 entries"/"all 36 aliases
resolved" above was a miscount, not a later addition — the original
test catalog for this session
(`mcp_test/question_catalog/alt/question_catalog_v17112_context_field_resolution.py`,
ids `cf139`–`cf198`) already covers 60 `CONTEXT_FIELD_ALIASES` cases,
including the German-language variants (`birkenpollen_belaestigung`,
`beifußpollenbelastung`, `olivenpollenbelastung`, etc.) — the table's
own header comment miscounted at the time of writing. `CONTEXT_FIELD_ALIASES`
has been at (approximately) this size since this release, not grown
undocumented afterwards.
---

## v1.7.1.11 — Context-Pipeline Intraday: raw/summary Split + `_series` Fields

Context data for the three hourly sources (pollen/brightsky/airquality)
now preserves the raw hourly readings alongside the existing daily
aggregate, instead of discarding them after aggregation. `context_data/`
splits into `summary/` (daily aggregate — the pre-`v1.7.1.11` `raw/`
meaning, relocated and renamed) and `raw/` (new — hourly, timestamped)
per source. `weather` is unaffected — Open-Meteo Weather has no intraday
resolution to preserve, so it keeps `summary/` only, no `raw/`. Each
hourly source's `_FIELD_MAP` gains one `<field>_series` entry per daily
field, additively — the existing daily field names and their read path
are unchanged. A `_series` field has exactly one read path (`raw/`) —
no daily/intraday fallback branch, `fallback` is always `False`.

`_series` fields flow through the SQLite cache and the sqlite/live
routing weiche exactly like any other context field — same principle
`query_health()`'s own `steps_series` already uses: the field name
itself (the `_series` suffix) tells the caller which shape to expect
(a single daily value vs. a full timeseries), not a response flag.
`_resolve_context_bundle()` is the one exception — it skips `_series`
fields during bundle collection, since the bundle mechanism resolves
daily-value source collisions (e.g. `wind_speed_max` weather-vs-brightsky)
and none of the three affected sources ever has more than one intraday
candidate for a field, so the collision machinery has nothing to
resolve there. A `_series` field remains individually queryable via
`query_context()` outside the bundle path.

Migration is a one-time wipe-and-refetch per source, triggered by
`context_collector.run()`: a source missing `summary/` (the new folder
name) is treated as unmigrated, its entire folder tree is wiped, and
the next sync repopulates both `summary/` and `raw/` from the API.
Idempotent — an accidental second run on an already-migrated source is
a no-op.

**mcp_cache.db reset required:** `mcp_context_days` is a purely derived
cache table (rebuildable from the archive, never a source of truth).
After updating to this version, delete `mcp_cache.db` once and let the
next sync/boot-sync rebuild it — this is what backfills `_series` data
into the cache for all previously-synced days. Skipping this step
leaves `_series` fields answering empty from the cache until the next
manual/automatic full resync.

**New modules:**
- `maps/_context_io.py` — shared read helpers for the four context-side
  field resolvers, replacing four independent `_read_field()`/
  `_date_range()` copies (`weather_map.py`/`pollen_map.py`/
  `brightsky_map.py`/`airquality_map.py`). `read_summary_field()` is
  behaviour-identical to the old per-module `_read_field()`.
  `read_raw_field()` is new — reads a day's `raw/` file and passes its
  already-timestamped `{"ts": str, "value": ...}` entries straight
  through into the broker's series return shape, no reconstruction.

**Changed modules:**
- `garmin/garmin_config.py` — `CONTEXT_WEATHER_DIR`/`CONTEXT_POLLEN_DIR`/
  `CONTEXT_BRIGHTSKY_DIR`/`CONTEXT_AIRQUALITY_DIR` renamed to
  `CONTEXT_*_SUMMARY_DIR`; new `CONTEXT_POLLEN_RAW_DIR`/
  `CONTEXT_BRIGHTSKY_RAW_DIR`/`CONTEXT_AIRQUALITY_RAW_DIR`. No
  `CONTEXT_WEATHER_RAW_DIR` — weather has no `raw/`.
- `context/weather_plugin.py`/`pollen_plugin.py`/`brightsky_plugin.py`/
  `airquality_plugin.py` — `OUTPUT_DIR` repointed to the new
  `*_SUMMARY_DIR` constants. The three hourly plugins gain
  `RAW_OUTPUT_DIR`; `weather_plugin.py` does not.
- `context/context_api.py` — `_parse_hourly_to_daily_max()`/
  `_parse_hourly_to_daily()`/`_parse_brightsky()` now return
  `(summary, raw)` tuples instead of a bare summary dict — `raw` is the
  same `by_date` intermediate these parsers already built before
  reducing to the daily value, now returned instead of discarded, with
  timestamps attached per entry rather than a fixed-length index list
  (a missing/None hourly reading is simply absent from the list, so a
  DST-short/-long day never misaligns an index-based hour lookup).
  `fetch()`'s return shape changes accordingly:
  `{"summary": {date: {field: value}}, "raw": {date: {field: [...]}}}`
  — `"raw"` is always `{}` for `weather` (a daily plugin).
- `context/context_writer.py` — `write()` accepts the new two-part
  `data` shape, writes `raw/` alongside `summary/` for plugins that
  declare `RAW_OUTPUT_DIR` (best-effort — a `raw/` write failure is
  logged but does not affect the `written`/`failed` counts, which stay
  scoped to `summary/` as before). `already_written()` is now a
  two-stage check for those plugins: a day counts as written only if
  both `summary/` and `raw/` files exist — without this, a day with
  `summary/` but not yet `raw/` (e.g. right after the migration wipe)
  would be silently skipped and `raw/` would never backfill.
- `context/context_collector.py` — `run()`'s `OUTPUT_DIR` override
  block updated for the renamed constants and new `RAW_OUTPUT_DIR`
  overrides; new per-source migration wipe-check before the segment
  loop (see migration note above). New `import shutil`.
- `maps/weather_map.py`/`pollen_map.py`/`brightsky_map.py`/
  `airquality_map.py` — local `_read_field()`/`_date_range()` removed,
  replaced by imports from `maps/_context_io.py`. `pollen_map.py`/
  `brightsky_map.py`/`airquality_map.py` additionally gain one
  `<field>_series` entry per daily field in `_FIELD_MAP` and a
  `field.endswith("_series")` dispatch in `get()`, routing to
  `read_raw_field()`/`read_summary_field()` respectively.
  `weather_map.py` is summary-only, no dispatch needed.
- `clients/mcp_server.py` — `_resolve_context_bundle()` skips any
  `_series` field during bundle collection (see architecture note
  above). `query_context()` docstring states explicitly that
  resolution is decided by the field name itself (`_series` suffix),
  same principle as `query_health()`.
- `clients/mcp_update.py` — `_sync_context_days()` syncs the full,
  unfiltered field list (daily and `_series` alike) into
  `mcp_context_days`, same as every other context field.
- `dashboards/explorer_garmin-context_html_dash.py`/
  `dashboards/custom_dash_builder.py` — both apply the same `_series`
  exclusion to their context-field collection that `explorer_...`
  already applied to Garmin fields (`_SERIES_SUFFIX`, pre-existing
  constant, previously only used on the Garmin side). Without this,
  `context_list_fields()`'s newly-doubled field lists (daily + series)
  would have fed a `_series` field into a daily-value dropdown, and
  `_context_by_date()`'s `entry["value"]` lookup would `KeyError` on a
  `_series` entry's `{"date", "series"}` shape.
- `compiler/build_manifest.py` — `maps/_context_io.py` added to
  `SHARED_SCRIPTS`.

**Test files:**
- `tests/test_local_context.py` — constants updated; parser/`fetch()`/
  `write()`/`already_written()` tests updated for the new tuple/dict
  shapes; new checks for `_series` field resolution (`pollen_birch_series`/
  `temperature_avg_series`), the two-stage `already_written()` check,
  and timestamped raw-list construction including the gap case (a null
  hourly reading produces a shorter list, not a placeholder). 265 → 299.
- `tests/test_broker.py` — constants updated; `list_fields()` count
  assertions updated for the now-doubled `pollen`/`brightsky`/
  `airquality` registries (6→12, 9→18, 5→10 — `_series` entries
  included, `weather` unchanged at 6). 130 → 136.
- `tests/test_mcp.py` — constant updated; the `"pollen"` bundle test's
  `mcp_sql.call_count`/result-key assertions compare against the
  daily-only field subset (`_resolve_context_bundle()`'s own `_series`
  skip), plus an explicit sanity check that the registry does contain
  `_series` entries. New coverage for `query_context()`'s `_series`
  handling: SQLite-branch and live-branch routing for a `_series`
  field, typo-resolution landing on a `_series` field, a regression
  guard against the field ever bypassing the routing weiche, and a
  documented case where a `_series`-suffix typo on a short-prefix field
  name legitimately matches both the `_series` field and its daily
  counterpart (no auto-resolution, by design). 158 → 168.

**Documentation:**
- `docs/REFERENCE_CONTEXT.md` — architecture overview, fallback
  behaviour, all three affected field tables (+ `_series` rows),
  complete file-structures section (new `summary/` examples, new
  `raw/` examples with timestamped-list shape).
- `docs/REFERENCE_GLOBAL.md` — `CONTEXT_*_DIR` path table renamed to
  `*_SUMMARY_DIR`/`*_RAW_DIR`; "Data folder structure (runtime)" tree
  updated with the full `summary/`+`raw/` breakdown per source.
- `docs/REFERENCE_BROKER.md` — `v1.7.1.11` entry documents that
  `_series` fields flow through the same sqlite/live routing weiche as
  any other context field, with `_resolve_context_bundle()`'s bundle-
  collision skip as the one documented exception.
- `docs/MAINTENANCE_CONTEXT.md` — pipeline diagram shows two possible
  read paths per source (except `weather`); invariants updated for the
  two-stage `already_written()` check and `fetch()`'s new empty-failure
  shape; debugging section's "No data returned" file-location list
  updated for `summary/`/`raw/`.
- `docs/USER_GUIDE.txt` — Section 9 ("Data Structure") `context_data/`
  tree updated, `airquality/` added (was missing even before this
  session).
- `docs/KNOWN_ISSUES.md` — K14 (`AGGREGATION` vs. `AGGREGATION_MAP`
  naming) closed, as anticipated when it was deferred to this version;
  new cosmetic finding logged — a `PytestUnhandledThreadExceptionWarning`
  in `tests/test_qt_app.py` (`app/panel_archive.py`'s
  `_startup_integrity_check()` daemon thread racing the test fixture's
  teardown) — reproducible, unrelated to this session's changes, test
  suite stays green regardless.

**Not implemented (deferred, matching the original build order's own
placeholder):** `clients/mcp_sql.py`'s SQLite cache schema itself
required no change — `mcp_context_days` already stored arbitrary
per-field payloads, so no new column or table was needed for `_series`
support.

**Test result:** 780 / 299 / 465 / 136 / 168 / 169 / 80 / 16 — all green
(test_local / test_local_context / test_dashboard / test_broker /
test_mcp / test_app_logic / test_qt_app / test_static), ruff 0 errors,
bandit 0 HIGH.

---

## v1.7.1.10 — Docstring Fixes, Dead Config Cleanup, Test Helper Consolidation

**New modules:** none.

**Changed modules — Teil 1 (Docstrings/Kommentare, keine Verhaltenslogik):**
- `garmin/garmin_config.py` — docstring precision fix: "no business
  logic" now unambiguously refers to the module itself (not import
  freedom), "no module reads os.environ directly" unambiguously refers
  to other modules.
- `maps/health_map.py` — stale `garmin_map` → `garmin_health_map`
  reference in the module docstring (rename from `v1.6.7` not
  previously carried through); `resolution="live"` documented in
  `get()`'s docstring.
- `maps/context_map.py` — `airquality` entry added to the module
  docstring's return-shape example (previously undocumented despite
  being a registered source since `v1.7.0.x`).
- `garmin/garmin_quality.py` — removed `update_device_rank_config` from
  the facade docstring's responsibilities list and sub-module overview
  (function no longer exists in the code), replaced with the actually
  re-exported functions (`set_unknown_device_name`,
  `save_device_table`).
- `app/panel_archive.py` — added an `INTENTIONAL DIRECT READ` comment
  at the `device_table.json` read site in `_refresh_archive_info()`,
  referencing `tmp.replace()` atomicity and
  `REFERENCE_GARMIN.md § Documented Exceptions` — matching the existing
  convention already used at all `quality_log.json` direct-read sites
  project-wide, which this specific read site had lacked.
- `layouts/garmin_mobile_landing.py` — identical `INTENTIONAL DIRECT
  READ` comment addition at the `device_table.json` read site in
  `write_index_html()`.
- `maps/garmin_health_map.py` — `resolution="live"` documented in
  `get()`'s docstring (`date_from`/`date_to` ignored when `live`),
  cross-referencing `health_map.get()` as the sync partner.

**Changed modules — Session 2 (small, self-contained code fixes):**
- `context/context_collector.py` — removed a redundant local re-import
  of `date`/`timedelta` under alias (`_date`, `_td`) inside the nested
  segment/plugin loop in `run()`. The module-level import already
  covers this scope; the aliased re-import served no purpose (no name
  collision existed).
- `tests/support.py` — added `skip(name, reason)` alongside the
  existing `check()`/`section()`, with its own `_skip` module-level
  counter; `summary()` now prints an optional `(N skipped)` suffix when
  `_skip > 0`.
- `tests/test_build_output.py` — replaced its own duplicated
  `check()`/`section()`/`skip()` definitions and local state
  (`_pass`, `_fail`, `_skip`, `_failures`) with
  `from support import check, skip, section, summary`; its own
  end-of-run summary block replaced by a single `summary()` call.
  Added a `sys.path` entry for its own directory so the import
  resolves regardless of invocation context (direct script run vs.
  pytest from project root). Root cause: the file previously counted
  against local variables that a shared `check()` import would have
  silently bypassed — verified working via a full Target-2/Target-3
  build run, see below.
- `garmin_app_base.py` — `closeEvent()`'s daemon-thread join loop now
  uses a shared 2.0s time budget (`time.monotonic()`-based deadline,
  decremented per thread) instead of a fixed `timeout=2.0` per thread,
  preventing the worst-case wait from stacking across multiple
  still-running daemon threads at shutdown. Added `import time`.
- `dashboards/dash_runner.py` — removed two dead `plotter_map` registry
  entries (`"pdf": "dash_plotter_pdf"`, `"word": "dash_plotter_word"`)
  referencing plotter modules that do not exist in the project.
  `_load_plotters()`'s existing `mod_path.exists()` guard already
  skipped them silently — functionally a no-op removal, purely
  cleaning up dead configuration.

**Not implemented (with reasoning):**
- M9 (`sleep_score` real but not listed in `REFERENCE_BROKER.md`) —
  finding already closed by `v1.7.1.6`; `REFERENCE_BROKER.md` and
  `REFERENCE_GARMIN.md` both already document `sleep_score`,
  `sleep_score_feedback`, `sleep_score_qualifier` with explicit closure
  notes predating this session.
- K4 (comment in `app/panel_connection.py` allegedly claiming
  delegation while the code duplicates instead) — full-file review
  found no such contradiction. The flagged comment (`_conn_indicators`
  ownership note) accurately describes `_set_indicator()`'s real
  behavior, and `_run_connection_test()` genuinely delegates to
  `garmin_app_controller.check_connection()`. Finding predates this
  session and no longer applies — same pattern as M9 above.
- K14 (`AGGREGATION` vs. `AGGREGATION_MAP` naming inconsistency across
  the four context plugins) — analysis found this is not a naming
  issue but three genuinely different aggregation needs
  (`weather_plugin`: none, API already daily; `pollen_plugin`: single
  rule for all fields; `brightsky_plugin`: per-field rules;
  `airquality_plugin`: has both simultaneously, reason unclear).
  Deferred to `v1.7.1.11`, which will restructure this area as part of
  a larger context-intraday feature (retaining hourly source values
  for charting instead of only the aggregated daily value) — a
  standalone K14 fix would likely be redone by that restructuring.

**Verified:** Part 1 — all 8 core test suites green, 2067/2067 checks
(2026-09-06 19:51–19:52), ruff 0 errors, bandit 0 HIGH findings,
regression guard exactly at baseline — no surprises expected for
docstring/comment-only changes. Session 2 — all 8 core test suites
green again, 2067/2067 checks, ruff 0 errors, bandit 0 HIGH findings,
regression guard exactly at baseline. `test_build_output.py` is not
part of the 8-suite run (standalone script, requires a completed
build) — separately verified via a full Target-2 + Target-3 build run:
the "Post-build: running output validation" section
(= `test_build_output.py`) completed 812/812 checks, 0 failed, printed
in `support.summary()`'s format rather than the file's old inline
format — confirming the import path,
`check()`/`skip()`/`section()`/`summary()` delegation, and exit-code
path all work correctly (the build would have stopped at `sys.exit(1)`
had `_fail` been nonzero; it continued through to the CVE whitelist
check instead). App-logic tests (169/169) and the standalone
self-test also green in the same run.

## v1.7.1.9 — query_health Feldnamen-Fallback + Kurzform-Alias-Mapping

`query_health`'s `v1.7.1.1`/`v1.7.1.6` fixes left the same downstream
ambiguity `query_context` had before its own `v1.7.1.4` fix: an
unregistered `field` value returned the exact same `{"health": {}}`
as a registered field with no data in the requested range — the
caller (LLM or human) could not tell the two cases apart. Quantified
via an automated 2026-09-05 test run (78 questions × 5 local models =
390 cases, `health_fallback_questions.py`/
`evaluate_health_fallback_results.py`): 34.1% correct, 5.6%
`field_wrong_empty_hallucinated`, 1.0% `field_wrong_but_real_data`
(a model picking a completely unrelated but real field — see "Known
gap" below).

A second, structural gap surfaced during that fix's own analysis:
~5 of the 26 health fields have short, natural-language prefixes
(`"steps"`, `"spo2"`, `"hrv"`, `"hill"`, `sleep_score_*`) that fall
below any workable `difflib` cutoff (confirmed down to `cutoff=0.7`,
a structural limit of short-prefix-vs-long-suffix matching, not a
tuning opportunity — see `REFERENCE_BROKER.md`'s `v1.7.1.9` entry for
the full analysis). Addressed in the same version via an explicit
alias mapping, verified against the real field registry rather than
the fallback fix's own test-question-derived candidate list.

**New modules:** none.

**Changed modules:**
- `clients/mcp_server.py` — `query_health()` now validates `field`
  against the live health field registry
  (`mcp_map.list_available_fields(domain="health")`) before the
  `_route_query()` switch, mirroring `query_context`'s `v1.7.1.4` fix.
  Three unknown-field outcomes: (1) an unambiguous near-match via
  `difflib.get_close_matches(cutoff=0.8)` auto-resolves transparently,
  marked via `_meta.field_resolved_from`/`_meta.field_used` — never a
  silent rewrite; (2) a field registered under `query_context` instead
  of `query_health` (including a `_CONTEXT_CATEGORY_BUNDLES` key like
  `"weather"`, checked first) returns a domain-specific error naming
  `query_context`, no `did_you_mean`; (3) anything else returns a
  generic `{"error": "unknown field '<field>'", ...}`, with an
  optional `did_you_mean` list when `difflib` found candidates. A
  valid field's result (with or without data in range) is unchanged —
  none of the above runs unless `field` is unrecognized. `mcp_sql.py`/
  `mcp_map.py`/`mcp_update.py` untouched — read-only consumers of
  their existing public functions, per the `v1.7.1.4` precedent
  (`mcp_sql.py` stays a pure SQLite access layer with no validation
  logic).
- `clients/mcp_server.py` — new `HEALTH_FIELD_ALIASES` dict
  (`{"steps": "steps_series", "hrv": "hrv_last_night", "hill":
  "hill_score"}`), checked in `query_health()` before outcome 1 above
  — an alias hit is more certain than a near-match and should not have
  to pass through it. `"spo2"` deliberately excluded: a real collision
  between `spo2_avg` (daily) and `spo2_series` (intraday) exists in the
  registry, `resolution` is not currently wired to field routing and is
  omitted by callers in 72% of real tool calls (Lauf 7 data) — a fixed
  default would be a silent guess, not a resolution. Stays on the
  generic unknown-field error. `sleep_score_*` short forms handled
  separately below, not via this dict — `sleep_score` is itself already
  a valid, registered field, not an unknown one.
- `clients/mcp_server.py` — `query_health()` gained a dedicated
  `sleep_score` fan-out branch, checked before the bundle check (the
  earliest point in the function), since `sleep_score` already being
  valid means it would never otherwise reach any of the unknown-field
  checks above. A bare `field="sleep_score"` request now returns all
  three closely-related fields (`sleep_score`, `sleep_score_feedback`,
  `sleep_score_qualifier`) together, in the same flattened
  `{field: {"values": ..., "fallback": ..., "source_resolution": ...}}`
  shape `_resolve_context_bundle()` already produces — matching
  `get_health_range()`'s own real return shape, no third shape
  introduced. `_meta.field_resolved_from` is set to `"sleep_score"`;
  no `field_used`, since all three delivered field names are already
  visible as the result's own dict keys. A direct, targeted call to
  `sleep_score_feedback` or `sleep_score_qualifier` is unaffected —
  only the bare `"sleep_score"` triggers the fan-out.

**Verified:** re-run of the 390-case test catalog for the field-name
fallback (before/after comparison) shows silent wrong answers falling
from 35.9% to 8.4%, `field_correct` rising from 26.4% to 33.6%, no
regressions. A second, dedicated 390-case run (Lauf 7 vs. Lauf 9 — an
earlier Lauf 8 attempt is void, see below) verified the alias mapping
and fan-out: `field_correct` 176→180, `field_wrong_empty_honest`
79→58, all three alias fields (`steps`/`hrv`/`hill`) resolving
correctly wherever a matching data point existed, `spo2` unchanged as
intended, `sleep_score` fan-out returning all three fields with real
data. Full before/after breakdowns, both anomaly investigations, and
the Lauf 9 result in `REFERENCE_BROKER.md`'s `v1.7.1.9` entry.

**Bug found and fixed before release:** the first sleep_score fan-out
implementation wrongly assumed an extra `{"garmin": {...}}` layer on
`mcp_sql.get_health_range()`'s return value (confusing it with
`health_map.get()`'s own live-side shape, which does nest under a
source name) — `get_health_range()` already reads through that layer
itself and returns the field directly under `"health"`. Every
extraction silently produced `None`, so all 29 sleep_score calls in
the first post-fix test run (informally "Lauf 8", discarded) returned
empty results despite a correctly-set `_meta.field_resolved_from`.
Found by inspecting `mcp_sql.py`'s actual return value rather than
continuing to guess; fixed in both the implementation and the test
mocks that had made the same wrong assumption. 156/156 unit tests
green after the fix; test catalog re-run as Lauf 9 (see above).

**Test files:**
- `tests/test_mcp.py` — new Section 8c-bis-health, mirroring
  `query_context`'s 8c-bis: typo auto-resolution
  (`_meta.field_resolved_from`/`field_used`), domain confusion
  (`query_context`-owned field named in the error, no `did_you_mean`),
  bundle-name domain confusion (a `_CONTEXT_CATEGORY_BUNDLES` key
  reaching `query_health`, same outcome as plain domain confusion),
  category-name/no-match (generic error, empty `health` key), and a
  success-path byte-identity guard. Deliberately not mocking
  `mcp_map.list_available_fields()` — checks run against the real,
  live field registry.
- `tests/test_mcp.py` — Sections 3b–3f (alias mapping + sleep_score
  fan-out): `"steps"` alias resolution incl. `_meta` keys and
  mcp_map-bypass check; `"hrv"`/`"hill"` alias resolution; `"spo2"`
  confirmed to stay on the generic error; sleep_score fan-out (all
  three fields present, three separate `mcp_sql` calls,
  `_meta.field_resolved_from` set, no `field_used`); targeted
  `sleep_score_feedback` call confirmed unaffected (single call, no
  fan-out). 156/156 total, all green.

---

## v1.7.1.8 — GUI-Theme Switch

Closes the theme-GUI-switcher feature cycle started in the previous
session (dropdown + apply in `panel_settings.py`, `active_theme`
persisted via settings) — test coverage, a build-manifest gap, and a
Maintainer-requested default-theme swap surfaced two further latent test
defects along the way.

**Changed modules:**
- `tests/test_app_logic.py` — Section 1 gains `active_theme default = 1`
  check. New Section 22: `theme.py` fallback behavior — missing
  `active_theme` key and an invalid/unknown number (99) both verified to
  resolve to Theme 1 colors, via `importlib.reload(theme)` after patching
  `garmin_app_settings.load_settings` (module attribute patch, since
  `theme.py` reads it at import time).
- `tests/test_qt_app.py` — new regression test
  `test_collect_settings_preserves_active_theme` in `TestGarminAppBase`,
  guarding the `_collect_settings()` bug fixed in the previous session
  (the key was silently dropped on app close, being bound to no
  Settings-panel widget). Uses `active_theme=3` rather than the default 1
  so the assertion proves pass-through, not coincidence. Patches
  `garmin_app_base.load_settings` — not `garmin_app_settings.load_settings`
  — since `garmin_app_base.py` re-exports the name at import time
  (`load_settings = _settings.load_settings`); patching the origin
  module doesn't reach a name already bound elsewhere.
- `tests/test_dashboard.py` — two fixes surfaced by this session's
  changes, neither caused by them:
  1. `sys.path` gained an `app/` entry. `theme.py`'s
     `import garmin_app_settings as _settings` (added when the
     theme-GUI switcher wired theme.py to the settings layer) crashed
     the whole file with `ModuleNotFoundError` as soon as
     `dash_layout.py` pulled `theme.py` in transitively — Section 3
     onward never ran, silently, until this was the first full
     `test_all` pass since that feature landed.
  2. Section 15b's `live render: dark background token` check was
     hardcoded to `"#12101f"` (THEME_2/Violet's `bg` value) — broke as
     soon as the default theme changed, since `layouts/render/live.py`
     deliberately reads the *active* theme dynamically (`_BG =
     theme.BG`, its own docstring: "Single Source of Truth"). Changed
     to check against `live_render.theme.BG` instead of a duplicated
     fixed literal, so it tracks whichever theme is actually active
     going forward.
- `compiler/build_manifest.py` — `theme.py` was already present in
  `SHARED_SCRIPTS` but missing its trailing comma, silently merging
  with the following string literal into
  `"theme.pycrash_handler.py"` via Python's implicit string
  concatenation — `theme.py` never actually appeared as its own list
  entry. Comma added; new `SCRIPT_SIGNATURES_BASE` entry
  `"theme.py": ["ACTIVE_THEME", "_THEMES"]` added per
  `FINAL_DOKU_PROMPT_v4.md` Schritt 4 (constants used as the signature
  fallback, since the module has no `def`/`class`).
- `theme.py` — `THEME_1` and `THEME_4` color values swapped (maintainer
  preference): Theme 1 (the fallback default) is now Monochrome + Rust
  Accent; Amber & Copper moves to Theme 4. `"(default)"` name marker
  moved accordingly. No structural change — `_THEMES` dict,
  `ACTIVE_THEME` resolution logic, and all fallback docstrings/comments
  referencing "Theme 1" remain valid unchanged, since the fallback
  target (the number 1) didn't move, only its color values.

**Precondition Teil A (Architecture check):** no findings — none of
this session's changed files (`theme.py`, `compiler/build_manifest.py`,
three test files) touch `garmin/`, `context/`, `maps/`, `dashboards/`,
or `layouts/`; none of the five invariants apply.

**Precondition Teil B (Drift-Check):** PFLICHT skipped correctly — no
code in the five watched packages changed this session.
`dep_map_delta.md` (`build_dep_map.py`, 2026-09-01_Run-01 →
2026-09-02_Run-01) showed 3 NEU fileio (`garmin_app_screenshot.py`,
`layouts/dash_layout_html.py`, `layouts/dash_plotter_html_mobile.py`)
— all three traced to the prior `theme01` session's header-chrome
theming work (`anchor_delivery_theme01-01/-03/-04`), confirmed via the
delivered anchor files, not new to this session. 0 GEKIPPT-Regression.

**Test result:** 780 / 265 / 465 / 136 / 117 / 169 / 80 / 16 — all
green (test_local / test_local_context / test_dashboard / test_broker
/ test_mcp / test_app_logic / test_qt_app / test_static).

---

## v1.7.1.7 — Force-Refetch mechanism for individual days

Triggered by a Bluetooth dropout leaving several days with empty
Sleep/HRV/Body-Battery data. Deliberate, opt-in re-fetch of a single
archived day, bypassing the two existing protection guards
(`get_local_dates()`'s missing-only scope, `compare_source()`'s
freeze-when-present guard) that otherwise prevent re-writing a day
already marked final. Two-phase design: Phase 1 snapshots the current
`source/` file, force-fetches, and shows a field-level before/after
comparison — without touching `raw/`, `summary/`, `quality_log.json`,
or backups. Phase 2 writes only for the dates the user explicitly
confirms; rejected dates are restored from the Phase-1 snapshot,
leaving no other silo touched.

**New modules:**
- `garmin/garmin_force_refetch.py` — Sole Owner of
  `backup/force_refetch/`. `snapshot_source()`/`restore_snapshot()`,
  flat one-file-per-day storage (no monthly consolidation — rare,
  deliberate maintenance action, not a high-volume path).
- `garmin/quality/_fieldhash.py` — `compare_source_fields()`, SHA-256
  per-field comparison (`KNOWN_FIELDS`, `json.dumps(..., sort_keys=True)`)
  between old/new `source/` payloads — a label diff alone is too coarse
  to show the user what actually changed. Facade re-export in
  `garmin_quality.py`.
- `app/dialog_force_refetch.py` — `DateToggleCalendar` (multi-date
  toggle selection), `SelectionOnlyCalendar` (read-only quality-status
  calendar, high/standard/failed as background colour),
  `ForceRefetchProgressDialog` (live log + Stop button),
  `ForceRefetchReviewDialog` (per-day quality-before/after + changed
  field names, opt-in Confirm/Reject, Confirm-all/Reject-all).

**Changed modules:**
- `garmin/garmin_source_quality.py::compare_source()` — new `force: bool
  = False` parameter, forces `"write"` regardless of the freeze-when-
  present guard when `True`.
- `garmin/garmin_source_writer.py::write_source()` — new `force`
  parameter, passed through to `compare_source()`.
- `garmin/garmin_collector.py` — new `force` parameter on
  `_fetch_and_assess()`; new orchestrator functions
  `run_force_refetch_preview()` (Phase 1: per-day snapshot → force-fetch
  → field-level compare, no archive writes) and `commit_force_refetch()`
  (Phase 2: writes `raw/`+`summary/`, `record_attempt()`, backup with
  `force=True` for confirmed days; `restore_snapshot()` for rejected
  days); `_start_force_refetch_log()`/`_close_force_refetch_log()` —
  new rolling file log (`log/force_refetch/`, DEBUG, `RedactFilter`),
  same pattern as the existing session log. Bugfix: missing module-level
  `import json` (silently left `old_source` as `None` for the pre-fetch
  comparison side, caught by the existing try/except — no crash, but no
  data — found on first real GUI test run).
- `garmin/garmin_api.py::api_call()` — new `log.debug(f"Fetching
  {label} ...")` line per endpoint, invisible at the normal `INFO`
  level, surfaced when a caller (Force-Refetch's progress dialog) raises
  the root logger to `DEBUG` for the run's duration — reused the
  existing sync-log mechanism instead of a new callback chain.
- `garmin/garmin_backup.py` / `garmin/garmin_backup_source.py` —
  `backup_raw()`/`backup_source()` and `_consolidate_raw_months()`/
  `_consolidate_source_months()` gain a `force`/`force_filenames`
  parameter: replaces an exact filename's entry inside an already-
  consolidated month ZIP (rebuild without the old entry, add the new
  version, integrity-check, atomic rename) — scoped per filename, not
  per month, so other already-good days in the same month are
  untouched. `force_filenames=None` — unchanged prior behaviour. Minor
  footnote: a silent `except Exception: pass` in the force-replace
  cleanup path (best-effort temp-ZIP removal on failure, directory kept
  as fallback) was replaced with `log.debug()` — belongs to this
  Baustein even though the fix itself landed in the Session-4 test pass.
- `garmin/garmin_config.py` — new `FORCE_REFETCH_BACKUP_DIR`,
  `LOG_FORCE_REFETCH_DIR`, `LOG_FORCE_REFETCH_MAX = 30`.
- `app/panel_outputs.py` — new "⚠ Force Refetch" button (Data Collection
  area, neutral colour), worker thread (own login, timer pause/resume,
  `QUALITY_LOCK` per phase), wires calendar → progress → review dialogs
  to `run_force_refetch_preview()`/`commit_force_refetch()`.
- `app/panel_archive.py` — new `_get_quality_by_date()`, read-only
  lookup feeding the calendar's quality-status colouring; dialogs do not
  read `quality_log.json` directly (existing `dialogs.py` convention).

**Test files:**
- `tests/test_local.py` — 30 candidates covering
  `compare_source_fields()`, `compare_source(force=True)`,
  `write_source(force=True)`, `snapshot_source()`/`restore_snapshot()`,
  `run_force_refetch_preview()` (no-prior-file, real field diff,
  exception isolation, stop-event abort), `commit_force_refetch()`
  (confirmed+high, confirmed+failed, reject path with/without an
  existing snapshot, exception during a day's commit,
  `_check_downgrade()` bypass regression guard), log rolling limit and
  DEBUG handler level, `api_call(label="")`. 716 → 780.
- `tests/test_qt_app.py` — `_get_quality_by_date()` (missing file,
  normal entries, `category` fallback, entry without `date` key,
  corrupt JSON, missing `"days"` key). 73 → 79.
- `tests/test_static.py` — three additional findings fixed: unused
  `QSizePolicy` import (`dialog_force_refetch.py`), three files missing
  from `build_manifest.py::SHARED_SCRIPTS` (`app/dialog_force_refetch.py`,
  `garmin/garmin_force_refetch.py`, `garmin/quality/_fieldhash.py`), the
  silent except-handler fix in `garmin_backup.py` noted above. 16/16.

**Known, not fixed (see `KNOWN_ISSUES.md`):**
- `restore_snapshot()` does not delete its own snapshot after a
  successful restore — relevant context for a future Restore-GUI.
- `backfill_raw()`/`backfill_source()` likely share the same filename-
  check gap as the fixed consolidation functions — not part of the
  Force-Refetch call path, not investigated this session.

**Precondition:** Architecture check clean (Sole-Write-Authority
respected — `garmin_force_refetch.py` is the sole new owner of its own
silo, `garmin_collector.py` stays an orchestrator; no Broker-Pattern,
Plugin-Prinzip, or Leaf-Node concerns; QUALITY_LOCK resolved via the
existing timer-pause idiom plus a per-phase lock). Drift-check
(`build_dep_map.py`, 2026-08-31_Run-02 → 2026-09-01_Run-01): 12 NEU
exceptions / 23 NEU fileio / 0 WEG / 0 GEKIPPT-Regression — every new
handler individually reviewed, all intentional (logged, narrow
exception types, or a documented best-effort cleanup), no findings
requiring action.

**Test result:** 780 / 265 / 465 / 136 / 117 / 165 / 79 / 16 — all green
(test_local / test_local_context / test_dashboard / test_broker /
test_mcp / test_app_logic / test_qt_app / test_static).

---

## v1.7.1.6 — MCP Field Units

Every value returned by `query_health()`, `query_context()` (including
its category-bundle path), and `list_available_fields()` now carries an
explicit unit (e.g. "ms", "km/h", "0–100", "—" for fields without a
physical unit) — closing a gap where a local LLM (verified against
`qwen3:14b`, `qwen2.5-coder:7b`, `mistral-nemo`) reported values under
the wrong unit, since the unit previously existed only in human-readable
reference docs (`REFERENCE_BROKER.md`/`REFERENCE_GARMIN.md`/
`REFERENCE_CONTEXT.md`), unreachable from the MCP tool schema itself.

**Changed modules:**
- `clients/mcp_server.py` — new `FIELD_UNITS` dict (51 fields, every
  `query_health()`/`query_context()`-reachable field, no exceptions —
  a mixed state would itself be a new source of LLM misinterpretation),
  `_get_field_unit()` (single lookup point) and `_enrich_with_units()`
  (attaches "unit" per field, handles both the per-source and the
  already-flattened bundle shape). Wired into `query_health()`,
  `query_context()` (both the direct-field and the near-match-resolution
  path), `_resolve_context_bundle()`, and `list_available_fields()`
  (additive `"units"` key, `"fields"` itself unchanged) — applied AFTER
  the `_route_query()` switch in every case, so it covers the SQLite and
  the live branch identically.
- `sleep_score` — pre-existing gap closed (was retrievable but missing
  its own reference-table row): `"0–100"`, see `REFERENCE_BROKER.md`/
  `REFERENCE_GARMIN.md`.

**Architecture note — deliberate MCP-local stopgap:** `FIELD_UNITS` is
NOT placed in `maps/mcp_map.py`, `maps/health_map.py`, `maps/context_map.py`,
or `maps/gateway_map.py`. Two reasons, found during this session's own
review (not in the original session plan): (1) `_route_query()` currently
always returns `"sqlite"` — the SQLite branch never touches `mcp_map.py`
at all, so a unit lookup placed there would silently do nothing for every
real request today; (2) a unit registry placed at the MCP layer would be
an island, unusable by dashboards or any other broker consumer. Kept
MCP-local anyway (scope decision, this session), but isolated behind
`_get_field_unit()`'s narrow signature so a future broker-level
replacement only requires swapping that one function's body. See
`KNOWN_ISSUES.md` Cluster F (extended this session) and
`NOTES_v1716_session2.md` for the full reasoning trail.

**Deliberately not implemented:**
- `maps/mcp_map.py` — untouched this session (see architecture note
  above; all four MCP-facing functions carrying units are in
  `clients/mcp_server.py`).
- Raw-passthrough fields (`query_raw()`, 13 fields) — no unit concept,
  out of scope (see `REFERENCE_GARMIN.md`, "Raw-passthrough fields").
- Consolidation of the pre-existing, unrelated duplicate unit/label
  dicts already living in several dashboard specialists (Cluster F) —
  tracked, not touched.

**New/changed test files:**
- `tests/test_mcp.py` — six new checks: `query_health()` (a field with a
  physical unit, and `vo2max` as the no-physical-unit case), `query_context()`
  direct field, both bundle cases (`"pollen"` — single source; `"weather"` —
  verifies the documented `wind_speed_max` collision keeps one consistent
  unit across the brightsky/weather source switch), and
  `mcp_server.list_available_fields()`'s new `"units"` key.

**Test result:** 117 / 117 (`test_mcp.py`) — all green. Full suite
(`test_local.py`/`test_local_context.py`/`test_dashboard.py`/
`test_app_logic.py`) — see `NOTES_v1716_session2.md` for the pending
final confirmation run.

**Drift-Check (`build_dep_map.py`, 2026-08-31_Run-01 → Run-02):**
0 NEU, 0 WEG, 0 GEKIPPT-Regression, 0 GEKIPPT-Verbesserung — clean.

---

## v1.7.1.5 — query_context Kategorie-Bündel-Auflösung (weather/pollen/air)

`v1.7.1.4`'s unknown-field detection correctly told the caller "this
field doesn't exist", but a category name like `"weather"` still landed
in the generic unknown-field error — the underlying usage goal (asking
"how was the weather" without knowing internal field names) was not yet
addressed. Session split in two: Session 1 (pure analysis) produced
`KONZEPT_query_context_kategorie_aufloesung.md`, weighing a server-side
bundle register against relying on model-driven multi-field selection
via a richer tool description — decided in favour of the deterministic
server-side register (Ansatz A), given the project's explicit Ollama
model-diversity requirement and the real MCP-LLM test run's evidence
that weaker models are already unreliable at the *simpler* single-field
task. Session 2 (this session) implements the kernstück of that concept
— the bundle register and flattening logic — deliberately scoped down
from the concept's full six-point closing list; `_meta.aqi_category`,
a GUI-panel disclaimer, and a `"bundles"` key in
`list_available_fields()` remain for a later session.

**New modules:** none.

**Changed modules:**
- `clients/mcp_server.py` — new `_CONTEXT_CATEGORY_BUNDLES` register
  (`"weather": ["brightsky", "weather"]`, `"pollen": ["pollen"]`,
  `"air": ["airquality"]`) mapping a category name to a PRIORITY-ORDERED
  list of `context_map` source names — not a hardcoded field list; field
  names per source are resolved at call time via
  `mcp_map.list_available_fields(domain="context")`, so a new field
  added to an already-listed source appears in the bundle automatically.
  New `_resolve_context_bundle()`, checked in `query_context()` BEFORE
  the existing `v1.7.1.4` unknown-field block (a bundle name is never
  itself a registered field) — each bundle field still goes through the
  same `_route_query()` sqlite/live switch as a plain field, no bypass
  data-access path. Flattens the normally source-grouped result into one
  value per field name; the sole real naming collision in the current
  registry (`wind_speed_max`, registered by both `weather` and
  `brightsky` under different internal keys and different values —
  Modell vs. Messstation) is resolved PER DAY, not per whole field: for
  each date, the first source in the bundle's priority list with a
  non-`None` value for that specific day wins, so a field's final
  `values` array can be stitched together from more than one source
  across a range. The winning source per collision-day is recorded in
  new `_meta.field_sources` (e.g. `{"wind_speed_max": {"2026-03-01":
  "brightsky", "2026-03-02": "weather"}}`) — only for fields that
  actually had more than one candidate source in the bundle, never for
  a field copied through from a single source unchanged. No direct
  `maps.context_map` import in `clients/` — `mcp_map` remains the sole
  broker-facing surface `clients/` is allowed to call (maintainer decision,
  `NOTES_v1.7.1.5.md`), fixing an intermediate `ruff F821` regression
  from an earlier draft of this session that briefly referenced
  `context_map` directly.
- Deliberately NOT changed: `mcp_sql.py` (pure SQLite access layer, no
  validation/bundle logic — per the `v1.7.1.4` precedent), `mcp_map.py`,
  `context_map.py` — the bundle resolution lives entirely in the
  `mcp_server.py` wrapper, per `KONZEPT_query_context_kategorie_
  aufloesung.md`'s explicit architecture decision.

**Test files:**
- `tests/test_mcp.py` — existing unknown-field test 3 updated: `"weather"`
  no longer exercises the generic-error path (it is now a valid bundle
  name), replaced with `"definitely_unknown_category"` for the same
  original purpose. New Section 8c-ter: single-source bundle flattening
  (`pollen`, no `field_sources` entries expected), and the real
  `wind_speed_max` collision (`weather` bundle) across two days —
  brightsky's value on a day it has data, falling back to weather's
  value on a day it does not, `field_sources` recording the per-day
  winner, non-colliding fields from both sources present with no
  `field_sources` entry. 97 → 107 checks.

**Precondition:** Architecture check clean (no Sole-Write-Authority,
Broker-Pattern, Plugin-Prinzip, Leaf-Node, or QUALITY_LOCK concerns —
scope entirely within `clients/`). Drift-check (`build_dep_map.py`,
2026-08-30_Run-02 → 2026-08-31_Run-01): 0 NEU / 0 WEG / 0
GEKIPPT-Regression / 0 GEKIPPT-Verbesserung across both exceptions and
fileio — clean, no findings to review.

**Test result:** 716 / 265 / 465 / 136 / 107 / 165 / 73 / 16 — all green
(test_local / test_local_context / test_dashboard / test_broker /
test_mcp / test_app_logic / test_qt_app / test_static), ruff 0 errors,
bandit 0 HIGH.

---

## v1.7.1.4 — query_context Unknown-Field Detection + did-you-mean

`query_context`'s `v1.7.1.3` field-filter fix corrected the previous
over-return bug, but left a downstream ambiguity: an unregistered
`field` value (a category name like `"weather"`, or a field belonging
to `query_health` instead) returned the exact same `{"context": {}}`
as a registered field with no data in the requested range — the caller
(LLM or human) could not tell the two cases apart. Found via a second
MCP-LLM test run (2026-08-30, after the `v1.7.1.3` fix) analyzing real
`mcp-proxy` call logs: `mistral-nemo` hallucinated fully invented
weather values on top of the empty result in this exact situation,
while the other four models answered "no data available" — correct,
but equally uninformative about the actual cause (a wrong field name).

**New modules:** none.

**Changed modules:**
- `clients/mcp_server.py` — `query_context()` now validates `field`
  against the live context field registry
  (`mcp_map.list_available_fields(domain="context")`) before the
  `_route_query()` switch, so the check applies regardless of which
  branch (sqlite/live) ends up serving the request. Three unknown-field
  outcomes: (1) an unambiguous near-match via
  `difflib.get_close_matches(cutoff=0.8)` auto-resolves transparently,
  marked via new `_meta.field_resolved_from`/`_meta.field_used` keys —
  never a silent rewrite; (2) a field registered under `query_health`
  instead of `query_context` returns a domain-specific error naming
  `query_health`, no `did_you_mean` (a context-domain suggestion would
  be wrong); (3) anything else (a category name, or no close match)
  returns a generic `{"error": "unknown field '<field>'", ...}`, with
  an optional `did_you_mean` list when `difflib` found candidates. A
  valid field's result (with or without data in range) is unchanged
  from `v1.7.1.3` — none of the above runs unless `field` is
  unrecognized. `mcp_sql.py`/`mcp_map.py`/`context_map.py`/
  `health_map.py` untouched — read-only consumers of their existing
  public functions, no new cross-import (`from maps import mcp_map`
  already existed at this call site).

**Test files:**
- `tests/test_mcp.py` — new Section 8c-bis, four check groups: typo
  auto-resolution (`_meta.field_resolved_from`/`field_used`), domain
  confusion (`query_health`-owned field named in the error, no
  `did_you_mean`), category-name/no-match (generic error, empty
  `context` key), and a success-path byte-identity guard (a valid
  field must show none of the three new keys). Deliberately not
  mocking `mcp_map.list_available_fields()` — checks run against the
  real, live field registry, with an explicit code comment on where a
  future field-registry rename would surface as a fixture-drift
  failure rather than a logic regression. Session note: two of the
  three fixture field names (an intended-typo candidate and a
  domain-confusion candidate) needed replacing mid-session after
  failing against the real, full registry rather than a hand-picked
  subset — see `NOTES_v1.7.1.4.md` for detail. 84 → 97 checks.

**Verification beyond the test suite:** re-ran the same MCP-LLM test
runner (5 models × question catalog) against the fixed server —
`field="weather"` now consistently returns the new `error` key across
all three models that triggered it, and `mistral-nemo` no longer
hallucinates weather values for that case, answering "no information
available" instead. The domain-confusion and auto-resolve branches
were not organically triggered by any model in this particular run
(model phrasing is not deterministic between runs) — covered instead
by the new unit tests above, not left unverified.

**Precondition:** Architecture check clean (no Sole-Write-Authority,
Broker-Pattern, Plugin-Prinzip, Leaf-Node, or QUALITY_LOCK concerns —
scope entirely within `clients/`). Drift-check (`build_dep_map.py`,
2026-08-30_Run-01 → 2026-08-30_Run-02): 0 NEU / 0 WEG / 0
GEKIPPT-Regression / 0 GEKIPPT-Verbesserung across both exceptions and
fileio — clean, no findings to review.

**Test result:** 716 / 265 / 465 / 136 / 97 / 165 / 73 / 16 — all green
(test_local / test_local_context / test_dashboard / test_broker /
test_mcp / test_app_logic / test_qt_app / test_static), ruff 0 errors,
bandit 0 HIGH.

---

## v1.7.1.3 — query_context field-Filter Fix

Same defect class as `query_health`'s `v1.7.1.1`/`v1.7.1.2` field-filter
fix, found via a 5-model × 16-question MCP-LLM test run analyzing real
`mcp-proxy` call logs: `query_context`'s `field` parameter was silently
dropped at the `mcp_server.py` call site — unlike `query_health`, this
was never partially fixed in `v1.7.1.1`, since `get_context_range()`'s
signature never even accepted a `field` argument to begin with. Every
call returned all four context categories (weather/brightsky/
airquality/pollen) regardless of what was asked for, up to 234KB for a
92-day range against a single requested field, inflating a
single-value answer and confusing small local LLMs summarizing the
result — the same downstream effect `query_health`'s fix addressed one
session earlier.

**New modules:** none.

**Changed modules:**
- `clients/mcp_server.py` — `query_context()`'s `field` argument is now
  forwarded to `mcp_sql.get_context_range(date_from, date_to,
  field=field)`, mirroring `query_health()`'s existing forwarding.
- `clients/mcp_sql.py` — `get_context_range()` gained a `field:
  str | None = None` parameter. Filtering happens at field level, not
  source level — a field name can be registered by more than one
  source at once (e.g. `wind_speed_max` under both `weather` and
  `brightsky`, `context_map.py`'s documented naming collision), so the
  filter keeps every source carrying the requested field rather than
  reducing a multi-source field to a single source. `field=None`
  preserves the pre-fix, unfiltered behaviour for any internal caller
  that may rely on it.

**Test files:**
- `tests/test_mcp.py` — the SQLite-branch delegation test for
  `query_context()` updated to expect `field` forwarded as a keyword
  argument, mirroring the equivalent `query_health()` test from
  `v1.7.1.2` — this assertion previously expected the pre-fix call
  shape without `field`, which the fix correctly broke.

**Precondition:** Architecture check clean (no Sole-Write-Authority,
Broker-Pattern, Plugin-Prinzip, Leaf-Node, or QUALITY_LOCK concerns —
scope entirely within `clients/`). Drift-check (`build_dep_map.py`,
2026-08-29_Run-01 → 2026-08-30_Run-01): 2 NEU fileio / 0 NEU exceptions
/ 0 WEG / 0 GEKIPPT-Regression — both NEU fileio hits
(`garmin_app_standalone.py::_run_self_test._out`, write/mkdir +
write/open) traced to an unrelated T3-build-diagnostics logging
addition from a separate session, confirmed intentional, no
Handlungsbedarf.

**Test result:** 716 / 265 / 465 / 136 / 84 / 165 / 73 / 16 — all green
(test_local / test_local_context / test_dashboard / test_broker /
test_mcp / test_app_logic / test_qt_app / test_static), ruff 0 errors,
bandit 0 HIGH.

---

## v1.7.1.2 — SQLite-Proxy: vier Regressionen aus v1.7.1.1 behoben

`v1.7.1.1`'s routing weiche shipped structurally complete but with four
independent defects that only became visible once the SQLite branch
actually held data — the original diagnosis session set out to
investigate a reported meta-question tool-call regression (`qwen3:14b`
occasionally not calling `list_available_fields()`), which live-server
testing ruled out as model sampling variance, not a server defect. The
real defects surfaced one at a time while chasing a single test case
(`resting_heart_rate` on a day with confirmed archive data returning
empty) through the full sync → cache → read → wrapper chain.

**New modules:** none.

**Changed modules:**
- `clients/mcp_update.py` — `sync_all(is_boot: bool = False)`, new
  parameter. The port-bind concurrency guard (`v1.7.1.1`'s "two
  parallel process starts" case) ran unconditionally on every call,
  including from `refresh_cache()` — by the time that tool can be
  called at all, `mcp.run()` already legitimately holds the port, so
  the guard's own bind attempt always failed, making `refresh_cache()`
  unconditionally error out at runtime (`[WinError 10048]`, confirmed
  in live logs on every post-boot call). Guard now runs only when
  `is_boot=True`. `_sync_health_days()`'s and `_sync_structured_log()`'s
  `quality_log` branch both switched their delta compare-value from
  `last_attempt` to `last_checked` — `last_attempt` is written only on
  an actual recheck attempt (`garmin/quality/_maint.py::_upsert_quality()`),
  which never happened for any of this archive's 2809 days
  (`attempts: 0`/`recheck: false` confirmed for all of them via direct
  `quality_log.json` inspection), so the compare-value was `null` for
  100% of days and both sync paths silently synced nothing, every run,
  since `v1.7.1.0`. `last_checked` is written on every upsert (new day
  or recheck alike) and is therefore never null.
- `clients/mcp_server.py` — `_run_startup_sync()` now calls
  `mcp_update.sync_all(is_boot=True)`. `query_health()`'s `field`
  parameter is now forwarded to `mcp_sql.get_health_range()` — it was
  silently dropped since `v1.7.1.1`, so every call returned all ~26
  health fields regardless of what was asked for, including this
  archive's six intraday `*_series` fields (full day-long
  minute-by-minute timeseries), inflating a single-field answer from a
  few hundred bytes to 266KB and — confirmed against the raw tool
  response in this session — causing `qwen3:14b` to fabricate a value
  while summarizing the oversized result rather than reading the
  correct one back out.
- `clients/mcp_sql.py` — `get_health_range()` gained a `field:
  str | None = None` parameter; when given, only that field is
  assembled into the result instead of every field the cached day
  payload holds. Also fixes a second, independent defect found while
  tracing the empty-`resting_heart_rate` case: each field's cached
  value carries a source-name layer (`{"garmin": {"values": ...,
  "fallback": ..., "source_resolution": ...}}`, mirrored unchanged from
  `health_map.get()`'s own result shape by `_sync_health_days()`) that
  this function read straight through — `field_result.get("values")`
  etc. always missed, since those keys live one level deeper, under
  whichever source key is present. Every field on every day silently
  produced an empty values list regardless of what the cache actually
  held, since the very first `v1.7.1.1` sync. Now reads through
  whichever single source is present rather than assuming the field's
  own keys directly — chosen over hard-coding `"garmin"` so this stays
  correct if a second source is ever added upstream without needing
  another correction here.
- `tests/test_mcp.py` — Section 8c's SQLite-branch delegation check
  updated to expect `field` in the `get_health_range()` call shape
  (previously asserted the pre-fix, field-less call, which the field
  filter fix correctly broke). New Section 8g-bis regression guard,
  asserting `field` is actually forwarded rather than only checking
  that the wrapper's return value passes through unchanged (the
  existing 8g check) — the field-drop defect above went unnoticed by
  this suite precisely because no test asserted call arguments for
  this path, only the return value.

**Architecture decisions, this session:**
- **`is_boot` breaks `v1.7.1`'s "one mechanism, two identical callers,
  no second code path" principle for `sync_all()`'s port-bind guard
  specifically** — maintainer-approved trade-off: the port-bind guard's
  underlying assumption (port availability is identical between boot
  and runtime) was simply false, not a symmetry worth preserving. The
  `_REFRESH_LOCK` threading-lock guard (the actual mechanism for
  overlapping `refresh_cache()` calls, case 2 in the module docstring)
  is unaffected and remains identical for both callers.
- **Source-layer read: take whichever source is present (Option A),
  not a hard-coded `"garmin"` (Option B)** — maintainer-approved. More
  robust against a future second health data source without a further
  correction at this call site, at the cost of not explicitly failing
  loudly if an unexpected source key ever appears.
- **`resolution` parameter left functionally unused rather than wired
  into a new daily/intraday branch** — maintainer-approved, after discussing
  and rejecting two alternatives: (1) splitting `query_health()` into
  separate summary/series tools (rejected — would grow the already
  documented `tools/list` context-budget problem, and doesn't remove
  the need for the field filter fix regardless), and (2) using
  `resolution="daily"` to aggregate an intraday series field down to a
  single number (rejected — no single aggregation rule applies across
  fields; a heart-rate series wants an average, a steps series might
  want a sum, deferred pending a concrete need). Each field's own
  stored `source_resolution` already determines whether a request
  returns a single value or a full timeseries, purely from the field
  name requested — no resolution-based decision needed from the
  caller.

**Precondition Teil A (Architecture check):** no findings — none of
this session's changed modules write outside their own ownership, read
a broker's files directly, or touch `quality_log.json` outside the
existing broker path.

**Precondition Teil B (Drift-Check):** PFLICHT this session — three
modules changed (see above). Confirmed via `dep_map_delta.md`
(`build_dep_map.py`, 2026-08-28_Run-01 → 2026-08-29_Run-01): 0 NEU, 0
WEG, 0 GEKIPPT-Regression, 0 GEKIPPT-Verbesserung across both
exceptions and fileio — clean, no findings to review.

**Test result:** 716 / 265 / 465 / 136 / 84 / 165 / 73 / 16 — all green
(test_local / test_local_context / test_dashboard / test_broker /
test_mcp / test_app_logic / test_qt_app / test_static). `test_mcp.py`
required updates to reflect the field-filter fix's new call shape (83
→ 84 checks) — see Changed modules above; no other suite required
changes, all four fixes in this session live entirely inside the
SQLite-proxy layer `test_mcp.py` already covers.

**postscript:** `compiler/build_manifest.py` — `sqlite3`/`_sqlite3` added to `HIDDEN_IMPORTS_T3_EXTRA` (T3.1 self-test was failing to load `clients/mcp_sql.py` and its callers with `ModuleNotFoundError: No module named 'sqlite3'`); `garmin_app_standalone.py::_run_self_test()`'s `_out()` now also appends to `LOG_DIR/selftest_result.log`, since the --windowed build's `sys.stdout` silently swallowed the failure detail `build_all.py` needed to diagnose it.

---

## v1.7.1.1 — Routing-Weiche vollständig (SQLite-Vollabdeckung + Weiche)

Closes the two SQLite-coverage gaps `v1.7.1.0` left open
(`query_health`/`query_context`/`query_raw` had no time-series read
path back out of the cache, only sync-in) and adds the routing decision
point (`_route_query()`) all six query tools now pass through — a
placeholder today (fixed `"sqlite"`), but structurally in place for a
real cost/staleness heuristic later (v1.7.x) without touching any call
site again. Also fixes a completeness gap in `v1.7.1.0`'s original
context sync (`_sync_context_days()`'s existence-only delta silently
froze a day the moment any single row existed, even with three of four
sources still missing) and closes a coverage hole in `get_archive_metadata`'s
own SQLite read path that had no counterpart at all before this session.

**New modules:** none — all additions are new functions inside the
existing `v1.7.1.0` module set (`clients/mcp_sql.py`, `clients/mcp_update.py`,
`clients/mcp_server.py`, `maps/metadata_map.py`, `maps/gateway_map.py`,
`maps/mcp_map.py`).

**Changed modules:**
- `clients/mcp_sql.py` — `get_health_range()`/`get_context_range()`
  (Ziel 1/2), reassembling `mcp_health_days`/`mcp_context_days`'
  per-day cache rows into `query_health()`/`query_context()`-compatible
  read shapes; a day never synced contributes no data for that day,
  same degrade-gracefully principle as the live broker path. Shared
  `_build_range_meta()` weekday-table helper, reimplemented
  independently from `maps/mcp_map.py`'s private `_build_meta()` —
  `clients/` must not reach into `maps/`'s internals. Two new tables,
  `mcp_raw_fields` (field-granular, `recheck`/`attempts`/`last_attempt`
  convention modelled on `garmin/quality/_maint.py`'s pattern but
  deliberately reimplemented rather than imported, to keep `clients/`
  independent of `garmin/quality/`) and `mcp_raw_day_hashes` (one
  SHA-256 content hash per day, the automatic-nachlieferung-detection
  signal `query_raw`'s sync needed — see Architecture decisions below).
  `get_raw_range()` reassembles both into a `query_raw()`-compatible
  result. `mcp_context_days` gained two new columns
  (`complete_sources_json`/`attempted_sources_json`, additive with
  `DEFAULT`) to track per-source completeness rather than a single
  existence flag. New `get_snapshot_metadata()`/`get_structured_log_range()`/
  `get_recent_log_range()`/`get_metadata_range()` (Ziel 2b) — a routing
  function one level below `_route_query()`, deciding which of the two
  underlying cache forms (`mcp_snapshots` vs. `mcp_structured_logs`/
  `mcp_recent_logs`) a given `get_archive_metadata()` `kind` lives in,
  mirroring `gateway_map._DATE_FILTERABLE_KINDS`'s existing
  classification rather than re-deriving it independently.
- `clients/mcp_update.py` — `_sync_raw_fields()`/`_sync_one_raw_field()`
  (Ziel 4): field-granular, hash-gated delta — a day's cached content
  hash is compared against a freshly-read one (`maps/metadata_map.py`'s
  new `get_raw_file_hashes()`, via `mcp_map`); unchanged day → only
  currently-pending fields re-queried, changed or new day → every
  currently-registered raw field re-queried. New
  `RAW_RETRY_WINDOW_DAYS` constant, independent from `garmin_quality.py`'s
  `INTRADAY_RETRY_WINDOW_DAYS` (no factual link between raw-passthrough
  fields and Garmin's own intraday-availability window). `_sync_context_days()`
  rewritten from existence-only to per-source completeness delta — a
  day with any source still missing from `complete_sources` is
  revisited; a source with one prior empty attempt gets exactly one
  more try, then is accepted as permanently empty (no unbounded retry,
  no age-window needed — a context source either answers with data or
  with a definitive "nothing here", unlike raw/health's
  possible-later-availability case). Return value renamed `added` →
  `touched` (a day can now legitimately be revisited more than once).
  `sync_all()`'s result dict gained `raw_days_touched`/`raw_fields_failed`.
- `clients/mcp_server.py` — `_route_query(kind) -> str` (Ziel 5),
  placeholder always returning `"sqlite"`, `TODO v1.7.x` for the real
  heuristic. All six query tools (`query_health`/`query_context`/
  `query_fit_activities`/`query_raw`/`get_archive_metadata`/
  `list_available_fields`) now call it and branch into the matching
  `mcp_sql`/`mcp_map` function; `refresh_cache()` deliberately does
  NOT route (Ziel 6 — a sync trigger, not a data query, categorically
  outside the weiche). `query_fit_activities` and `list_available_fields`
  route through the same decision point as every other tool but both
  branches call the identical `mcp_map` function today (Stöpsel — no
  `fit_map.py`/`mcp_sql.get_fit_range()` until v1.8 for the former, no
  cache benefit at all for a code-registry read for the latter); only
  the SQLite branch's body needs to change once a real counterpart
  exists, no call site. New flat `import mcp_sql`.
- `maps/metadata_map.py` — new `get_raw_file_hashes(date_from, date_to)`,
  a tenth metadata kind (SHA-256 content hash per day, not mtime — a
  mirror/restore rewriting byte-identical content must not look like a
  change, same reasoning the three `list_*_log_filenames()` functions
  already apply to log filenames). Both `date_from`/`date_to` required,
  no 30-day default, unlike the nine existing functions.
- `maps/gateway_map.py` — new `_METADATA_KINDS` entry `raw_file_hashes`,
  requiring `date_from`/`date_to` unconditionally rather than through
  the optional `_DATE_FILTERABLE_KINDS` mechanism the other five
  date-aware kinds use.
- `maps/mcp_map.py` — new `get_raw_file_hashes()`/`list_raw_fields()`
  thin wrappers, internal sync use only, not registered as MCP tools —
  the latter closes a gap discovered mid-session: no existing `mcp_map.py`
  function exposed `gateway_map.list_raw_fields()` to `clients/mcp_update.py`,
  which `_sync_raw_fields()` needs to read the live raw-field registry
  on every sync pass rather than hard-coding a field count.

**Architecture decisions, this session:**
- **Scope expansion, maintainer-approved:** `_route_query()` was originally
  scoped to Health/Context/Raw only (Ziel 1/2/4 were the stated
  prerequisites in the session start prompt). Building it revealed
  `get_archive_metadata`/`list_available_fields` had no SQLite read
  path at all — not part of the original eight-goal list. The maintainer chose
  full wiring today over a half-wired placeholder: Ziel 2b
  (`get_metadata_range()` and its two supporting functions) was added
  mid-session rather than deferred.
- **Nachtraegliche Datenlieferung, automatic detection required:**
  The maintainer rejected a simpler "new days + pending fields only" sync
  strategy for raw-passthrough once its blind spot was identified — a
  day whose recheck window had already closed would never notice a
  later GDPR bulk import or silo repair. mtime was considered and
  rejected (a mirror/restore operation changes mtime without changing
  content — `maps/metadata_map.py`'s own pre-existing filename-vs-mtime
  reasoning for log files applies identically here); a SHA-256 content
  hash was chosen instead, stored in its own `mcp_raw_day_hashes` table
  rather than duplicated into every `mcp_raw_fields` row (redundant
  storage risks silent partial-write inconsistency across a day's
  multiple field rows; a single per-day row is atomic).
- **No code-sharing with `garmin/quality/`:** the `recheck`/`attempts`/
  `last_attempt` convention `mcp_raw_fields` uses was modelled
  explicitly on `garmin/quality/_maint.py::_upsert_quality()`'s
  existing pattern (per the maintainer's direct reference), but neither a direct
  import nor an extracted shared helper was built — `garmin_quality.py`
  is a core-archive module (Archive-First/downgrade protection) that
  should not gain a dependency from a cache-layer concern, and
  `clients/` must not move structurally closer to the broker/garmin
  core layer even where doing so would simplify the implementation.

**Precondition Teil A (Architecture check):** no findings — none of
this session's changed modules write outside their own ownership,
read a broker's files directly, or touch `quality_log.json` outside
the existing `mcp_map.get_archive_metadata()` broker path.

**Precondition Teil B (Drift-Check):** PFLICHT this session — six
modules changed (see above). Confirmed via `dep_map_delta.md`
(`build_dep_map.py`, 2026-08-27_Run-03 → 2026-08-28_Run-01): 2 NEU
exceptions, 9 NEU fileio, 0 WEG, 0 GEKIPPT-Regression — clean. All
eleven NEU findings individually reviewed: both exceptions follow this
module set's own established never-raise/per-unit-catch conventions
(`gewollt=ja`, no handling needed); all nine fileio findings map 1:1 to
this session's own new functions (`gewollt=ja`, no handling needed).

**Test result:** 716 / 265 / 465 / 136 / 83 / 165 / 73 / 16 — all green
(test_local / test_local_context / test_dashboard / test_broker /
test_mcp / test_app_logic / test_qt_app / test_static). `test_broker.py`
and `test_mcp.py` both required updates to reflect the new routing
behaviour (test_broker.py: 130 → 136, a fourteenth `_METADATA_KINDS`
entry needed its own explicit-range test rather than the generic
zero-arg loop; test_mcp.py: 83 checks, Section 8 rebuilt from scratch
after the pre-existing delegation tests silently stopped exercising
the code they were meant to cover once `_route_query()` was wired
in — the routing weiche's SQLite branch called a table that was never
initialized in the test fixture, surfacing as an unhandled
`sqlite3.OperationalError` rather than a normal test failure).

---

## v1.7.1.0 — SQLite Aggregation Proxy

First working version of the SQLite proxy planned since v1.7.0.4
(`KONZEPT_mcp_sqlite_proxy_V2.md`) — a local aggregation cache in front
of `gateway_map.get()`, sitting alongside `mcp_server.py`'s existing
six MCP tools rather than inside the broker chain itself. SQLite is a
pure consumer throughout: every cached row is reconstructible from the
archive via `maps/mcp_map.py`, never the other way round — a lost or
corrupt `mcp_cache.db` forces a full rebuild on the next sync, not data
loss. `garmin_backup.py`/`garmin_mirror.py` remain entirely unaware the
cache file exists.

**New modules:**
- `clients/mcp_sql.py` — pure SQLite data-access layer. Seven tables
  covering all three data shapes already established by
  `maps/metadata_map.py`/`maps/gateway_map.py`: `mcp_health_days`/
  `mcp_context_days`/`mcp_fit_days` (placeholder, stub pattern
  mirroring `gateway_map._DOMAIN_BROKERS['fit': None]`)/`mcp_day_status`
  for daily time series, `mcp_snapshots` for point-in-time archive
  metadata (`stats`/`device_table`/`token_log`/`capability_config`,
  always fully re-fetched, no delta concept), `mcp_structured_logs`/
  `mcp_recent_logs` for `quality_log`/`source_api_log` and the three
  raw-log directories. Single module-level, long-lived connection
  (`check_same_thread=False`, WAL journal mode) — correct for the
  single-process model (only `mcp_server.py` ever opens this database).
  Every function raises on failure rather than degrading internally —
  `clients/mcp_update.py` is responsible for catching and logging
  per-unit failures, so one bad row does not abort an entire sync pass.
  Database file: `BASE_DIR/sqlite/mcp_cache.db`, a new top-level sibling
  to `garmin_data/`/`context_data/`.
- `clients/mcp_update.py` — delta/sync logic, `sync_all()` as the single
  mechanism called both from `mcp_server.py`'s boot sequence and from
  the new `refresh_cache()` MCP tool (result only logged at boot, since
  the LLM is not connected yet at that point; returned directly to the
  LLM as the tool's answer otherwise) — one mechanism, two callers, no
  second code path. Health delta via `quality_log.json`'s `last_attempt`
  (covers both quality improvements and downgrades, since
  `garmin/quality/_maint.py::_upsert_quality()` sets `last_attempt` on
  every write, not only on failure); `source_api_log` delta via
  `max(fetched_at, backfilled_fields values)`, not `fetched_at` alone —
  `garmin_source_writer.py::patch_source_field()` updates only the
  per-field `backfilled_fields` timestamp on an additive backfill, never
  the entry's top-level `fetched_at`, so a `fetched_at`-only comparison
  would miss every backfill. Context delta is existence-only (no
  downgrade concept for context data). The three raw-log directories
  get no delta trigger tied to `mcp_health_days` — a log file's
  filename-encoded date is the sync timestamp, not necessarily the
  archived day it reports on (a recheck weeks later produces a
  recently-dated log file about an old day) — handled instead via a
  full filename diff against `maps/mcp_map.py`'s three new
  `list_*_log_filenames()` functions on every sync. Concurrency: a
  `socket.bind()` on `garmin_config.MCP_HTTP_PORT`, held for the sync's
  duration, closes the gap between two parallel `mcp_server.py` starts
  both reaching their boot sync before either's own `mcp.run()` bind
  guard would catch it; a plain `threading.Lock` (analogous to
  `garmin_quality.py`'s `QUALITY_LOCK`) serializes overlapping
  `refresh_cache()` calls after boot. `sync_all()`'s result dict reports
  both `*_updated` and `*_failed` counts per data category — added after
  `build_dep_map.py` flagged the per-unit `except Exception: log;
  continue` handlers as `risk=silent` (logged, but the caller had no way
  to learn a failure occurred at all), the same gap `KNOWN_ISSUES.md`'s
  Cluster G already names for `context/context_api.py`; see
  `AUDIT_FINDINGS_v1_7_1.md` F-2 for the full analysis, including why
  the scanner will continue to show these five handlers as
  `silent`/`critical` even after the fix (it classifies handler
  structure, not the caller's downstream visibility).

**Changed modules:**
- `maps/metadata_map.py` — three new functions,
  `list_daily_log_filenames`/`list_fail_log_filenames`/
  `list_recent_log_filenames`, filename-only siblings of the existing
  `get_daily_logs`/`get_fail_logs`/`get_recent_logs` (same
  `_filter_log_files()` core, without the subsequent read-and-sanitize
  step) — internal sync bookkeeping for `clients/mcp_update.py`, never
  registered as MCP tools. Same `{"data": [...], "error": ...}` envelope
  and date-range-filter/30-day-default behaviour as the nine existing
  functions.
- `maps/gateway_map.py` — three new `_METADATA_KINDS` entries
  (`daily_log_filenames`/`fail_log_filenames`/`recent_log_filenames`),
  also added to `_DATE_FILTERABLE_KINDS`. No change to `get_metadata()`
  itself — the existing generic dispatch already handles the new kinds
  without a code change.
- `maps/mcp_map.py` — three new thin wrapper functions, same
  no-`"_meta"`-block pattern as `get_archive_metadata()` (a plain
  date-range filter, not a time-series query).
- `clients/mcp_server.py` — new `refresh_cache()`, the seventh
  registered MCP tool (manual sync trigger, delegates to
  `mcp_update.sync_all()`). New `_run_startup_sync()`, called once in
  `main()` before the `MCP_HEADLESS` branch, so both the headless and
  windowed startup paths run the boot sync identically without
  duplicating the call into `clients/mcp_server_gui.py`. Import of
  `mcp_update` is a flat `import mcp_update`, not `from . import
  mcp_update` — this module is invoked as a standalone script
  (`python clients/mcp_server.py`, `mcp_server.exe`), not imported as
  part of a package, so `__package__` is empty and a relative import
  raises `ImportError: attempted relative import with no known parent
  package`; `clients/mcp_update.py`'s own internal `import mcp_sql` is
  flat for the identical reason, since it is itself loaded via this
  same flat import.
- `compiler/build_manifest.py` — `clients/mcp_sql.py`/
  `clients/mcp_update.py` added to `SHARED_SCRIPTS` and
  `SCRIPT_SIGNATURES_BASE`. No new `RUNTIME_DEPS`/hidden-import entries
  — both new modules use only the standard library (`sqlite3`,
  `socket`, `threading`).

**Architecture decision, corrected mid-session:** the filename-only
introspection functions above were initially considered for a direct
`clients/`-to-`maps/metadata_map.py` import, bypassing `gateway_map.py`/
`mcp_map.py`, on the reasoning that they are purely internal and never
LLM-facing. Corrected against the maintainer's binding architecture diagram for
this session: the only crossing point between the `clients/` world and
the broker layer is `mcp_map.py`, with no exception for internal-only
consumers — all three functions therefore go through the full
`metadata_map.py` → `gateway_map.py` → `mcp_map.py` chain like every
other metadata kind, even though `clients/mcp_server.py` itself does
not register them as tools.

**Precondition Teil B (Drift-Check):** PFLICHT this session —
`clients/mcp_sql.py` (new), `clients/mcp_update.py` (new),
`maps/metadata_map.py` changed. Confirmed via `dep_map_delta.md`
(`build_dep_map.py`, 2026-08-27_Run-01 → Run-02): 9 NEU exceptions, 11
NEU fileio, 0 WEG, 0 GEKIPPT-Regression — clean. All NEU handlers
individually reviewed and entered into `AUDIT_FINDINGS_v1_7_1.md` (F-1,
F-2) — both `gewollt=ja`; F-2's silent-failure gap fixed in the same
session (see above), F-1 is a direct continuation of `metadata_map.py`'s
existing never-raise contract.

**Test result:** 716 / 265 / 465 / 130 / 71 / 165 / 73 / 16 — all green
(test_local / test_local_context / test_dashboard / test_broker /
test_mcp / test_app_logic / test_qt_app / test_static).

---

## v1.7.0.4 — Metadata Date-Range Filtering

Fixes `get_archive_metadata` blowing past cloud-LLM token budgets when queried through Open WebUI over MCP. Real `mcp-proxy` logs showed `get_archive_metadata(kind="quality_log")` returning an unfiltered 2.8 MB dump on every single call (~2800 archive days, one entry per day since archive start) — enough to exhaust an 8k–12k TPM budget on Groq/Gemini's free tier in one request, independent of which LLM was asked. Traced through the full call chain (`mcp_server.py` → `mcp_map.py` → `gateway_map.py` → `metadata_map.py`) rather than assumed — the initially suspected fix, the planned v1.7.1 SQLite aggregation proxy, does not apply here: that proxy sits in front of `gateway_map.get()` (health/context time-series queries), while `get_archive_metadata` runs through the entirely separate `gateway_map.get_metadata()` path, which has no time-series/resolution concept to aggregate over.

**Date-range filtering:**
- `maps/metadata_map.py`: five of the nine introspection functions (`get_quality_log`, `get_source_api_log`, `get_daily_logs`, `get_fail_logs`, `get_recent_logs`) gained optional `date_from`/`date_to` (ISO `YYYY-MM-DD`, inclusive). `get_stats`, `get_device_table`, `get_capability_config`, `get_token_log` deliberately untouched — already small/bounded, do not grow with archive length. `get_quality_log`/`get_source_api_log` filter by JSON date-keys; the three log-directory functions filter by *filename* date (`{prefix}_YYYY-MM-DD_HHMMSS.log`, session-per-file model), never by scanning line-by-line inside a file. New `_LOG_FILENAME_DATE_RE` regex anchors on the digit pattern itself, not on a fixed underscore-segment count — real archive filenames include prefixes that themselves contain underscores (`garmin_background_`, `test_connection_`), which a naive first-underscore split would have misparsed.
- Neither given: defaults to the last 30 days, anchored on the latest date actually present in the data (not on today's calendar date, so a slightly stale archive still returns something useful) — plus a `"note"` field in the response explaining the default was applied. Never an error, never the old unfiltered dump.
- No `resolution` parameter and no `mcp_map.py`-style `"_meta"` weekday block added — this is a plain range filter over an already date-indexed collection, not a time-series query; kept structurally distinct from `query_health`/`query_context`'s contract on purpose.
- `maps/gateway_map.py`: `get_metadata()` gained the same optional `date_from`/`date_to`, forwarded only for the five filterable kinds (new `_DATE_FILTERABLE_KINDS` set) — the other four kinds silently ignore the arguments rather than raising, so a caller does not need to know in advance which kinds support filtering.
- `maps/mcp_map.py` / `clients/mcp_server.py`: `get_archive_metadata()` forwards the two new parameters end-to-end; the MCP tool's docstring now also steers the LLM toward `"stats"` for "how big/healthy is my archive" questions instead of `"quality_log"`, which even filtered to a range remains the wrong tool for an overview question.

**Cleanup:**
- `maps/metadata_map.py::_read_log_dir()` removed — had no remaining callers once `get_daily_logs`/`get_fail_logs`/`get_recent_logs` were rewired onto a new shared `_read_filtered_log_dir()` helper (filter + read + sanitize in one place instead of duplicated three times). Removed rather than left as dead code (Cluster D principle).

**Deliberately not implemented:**
- `mcp/`, `mcp_proxy/` log directories NOT added to `metadata_map.py` — these belong to `support-tools/mcp-call-logger/mcp_call_logger.py`, a standalone diagnostic tool alongside GLA, not part of its broker chain. Briefly considered and reversed mid-session once the tool's actual ownership was clarified.
- SQLite aggregation proxy (v1.7.1) — separate, still-planned work; does not apply to this fix (see above).
- `list_available_fields()` payload reduction (`maps/mcp_map.py`) — the second-largest contributor to the original token-budget problem (2186 bytes, called on nearly every chat start per the real proxy logs), scoped out as its own follow-up session; different module, different data flow, own test implications.

**Precondition Teil B (Drift-Check):** PFLICHT this session — `maps/metadata_map.py`, `maps/gateway_map.py`, `maps/mcp_map.py` changed. Confirmed via `dep_map_delta.md` (`build_dep_map.py`, 2026-08-25_Run-02 → 2026-08-27_Run-01): 12 NEU / 1 WEG exceptions, 15 NEU / 3 WEG fileio, 0 GEKIPPT-Regression — clean. The four WEG entries are exactly `_read_log_dir()`'s removal (expected). Two `critical`-flagged entries outside this session's scope reviewed on request: `support-tools/mcp-call-logger/mcp_call_logger.py` is a standalone tool alongside GLA, not evaluated further; `clients/mcp_server.py :: <module>`'s `(FileNotFoundError, ValueError)` handler predates this session (v1.7.0.3's `GARMIN_OUTPUT_DIR` bootstrap fix) and degrades to an already-documented, already-safe fallback — assessed as an existing, acceptable pattern, not a regression.

**Test result:** 716 / 265 / 465 / 123 / 65 / 165 / 73 / 16 — all green (test_local / test_local_context / test_dashboard / test_broker / test_mcp / test_app_logic / test_qt_app / test_static), Total 1888 (`docs/METRICS.md`).
---

## v1.7.0.3 — MCP Server Archive-Path Fix

Fixes silently wrong archive-data reads in the standalone MCP server — `clients/mcp_server.py` resolved `garmin_config.BASE_DIR` (and everything derived from it: `LOG_DIR`, `RAW_DIR`, `SUMMARY_DIR`, `CONTEXT_DIR`) to its hardcoded default (`~/local_archive`) instead of the configured archive path, because `GARMIN_OUTPUT_DIR` was never set before `garmin_config` was imported when running standalone (no GLA process ahead of it to set that ENV var). `garmin_config.MCP_BASE_DIR` — used only for this module's own operational-log path and the GUI's Archive-path display — resolved correctly from the same config file the whole time, producing a silent divergence between what the server showed and what it actually read. First surfaced through a real Open WebUI session: `device_table` queries failed outright (`[Errno 2] No such file or directory` against the wrong path), while health/context queries degraded quietly to `null`/empty values instead of erroring.

**Fix:**
- `clients/mcp_server.py`: new ENV setup block, placed before `import garmin_config as cfg` — reads `MCP_SERVER_CONFIG_FILE` (`~/.garmin_mcp_server_config.json`) directly and sets `os.environ["GARMIN_OUTPUT_DIR"]` from its `base_dir` field if the ENV var is not already set. Mirrors the same caching-at-import-time workaround `scheduler/daily_update.py` already documents and applies at its own Schritt 3. `import os` added (was missing from this module entirely). Single eight-line duplication of `garmin_config._read_mcp_server_config()`'s fallback shape — unavoidable, since `garmin_config` is not importable yet at the point this code runs.
- No other module changed — `garmin_config.py`, `clients/mcp_server_gui.py`, `maps/metadata_map.py`, `maps/health_map.py`, `maps/context_map.py`, `maps/garmin_health_map.py`, `maps/weather_map.py`, `maps/pollen_map.py`, `maps/brightsky_map.py`, `maps/airquality_map.py` were all confirmed as downstream consumers of `BASE_DIR` (nine files, `DEPS_CRITICAL_v1703_01.md`) but the root cause was isolated entirely to `mcp_server.py`'s import-order — fixing it there resolves all nine transitively, with zero changes to the broker chain.
- `_run_headless()` path explicitly checked: `cfg.MCP_HEADLESS` is read only after `garmin_config` is already fully imported, so both the headless and windowed startup paths share the identical bootstrap sequence — one fix location covers both. The `subprocess.Popen`-based Restart button (`clients/mcp_server_gui.py::_on_restart()`) always launches a fresh process through the same `main()` entry point — no in-process reload path exists that could bypass this fix.

**Verified live:** after applying the fix and restarting the server, `get_archive_metadata`, `query_health`, and `query_context` all returned correct, plausible values through Open WebUI (qwen3:14b) against the real `D:/Garmin_Data` archive — all three previously affected tool categories confirmed working.

**Deliberately not implemented:**
- Unifying `BASE_DIR` and `MCP_BASE_DIR` in `garmin_config.py` (e.g. extending `BASE_DIR`'s own fallback to read `MCP_SERVER_CONFIG_FILE`) — considered as an alternative, but would have weakened the deliberately documented separation ("`BASE_DIR` remains the pipeline's sole archive-path source") for no added benefit over the chosen ENV-before-import fix. Left as a possible future architecture discussion, not a bug.

**Precondition Teil B (Drift-Check):** not run this session — scope was an isolated bootstrap-order fix in a single file, no architecture change.

**Test result:** 716 / 265 / 465 / 107 / 64 / 165 / 73 / 16 — all green (test_local / test_local_context / test_dashboard / test_broker / test_mcp / test_app_logic / test_qt_app / test_static), Total 1871 (`docs/METRICS.md`).

---

## v1.7.0.2 — MCP Transport Security (Docker Reachability)

Fixes MCP server reachability for MCP clients running inside Docker (e.g. Open WebUI's own container connecting via `host.docker.internal`) — the `mcp` Python SDK's built-in DNS-rebinding protection rejects any `Host` header outside `127.0.0.1`/`localhost`/`::1` by default, which silently blocked exactly this case. Verified live end-to-end against a real Open WebUI Docker container after the fix, including a real MCP tool call reaching the archive.

**Transport security:**
- `clients/mcp_server.py`: `FastMCP(...)` now passes an explicit `transport_security=TransportSecuritySettings(...)` when the new opt-in is enabled — built from the SDK's own three default hosts/origins (`127.0.0.1`/`localhost`/`::1`, verified directly against the installed `mcp==1.29.0` source, since passing any explicit `TransportSecuritySettings` skips the SDK's own auto-default branch entirely) plus the configured extra host(s). Disabled (default): `transport_security=None`, unchanged SDK auto-default behavior.
- New `garmin_config._parse_extra_hosts(raw)` helper (comma-separated, whitespace-stripped, bare hostnames get `:*` appended so any port matches) plus three new constants — `MCP_EXTRA_ALLOWED_HOSTS_ENABLED` (bool, ENV `GARMIN_MCP_EXTRA_ALLOWED_HOSTS_ENABLED` > `MCP_SERVER_CONFIG_FILE`'s `mcp_extra_hosts_enabled` > default `False`), `MCP_EXTRA_ALLOWED_HOSTS_RAW` (str, same precedence, default `"host.docker.internal"` — a real default, not just a UI placeholder, per session decision), `MCP_EXTRA_ALLOWED_HOSTS` (the parsed list). Same ENV > file > default idiom as `MCP_HTTP_PORT`/`MCP_HEADLESS`.
- `allowed_origins` deliberately left at the SDK's own three defaults, not extended — a server-to-server HTTP client (e.g. Open WebUI's backend) typically sends no `Origin` header at all, and the SDK's own `_validate_origin()` passes automatically when the header is absent. Revisit only if a real `Invalid Origin header` rejection is observed in the log.

**UI (both `app/panel_mcp.py` and `clients/mcp_server_gui.py`):**
- New checkbox ("Extra allowed hosts") gates a comma-separated text field (pre-filled with the real default, `host.docker.internal`) plus a read-only live preview of the parsed entries below it — same `_parse_extra_hosts()` helper drives both the preview and the actual server wiring, so the preview never diverges from what would actually be used. Unchecking the box dims/locks the field but preserves its content (session decision) rather than clearing it.
- Same-session bug found and fixed: `app/panel_mcp.py`'s new field defaulted to `enabled=True` (Qt's own `QLineEdit` default) on construction, regardless of the checkbox's unchecked starting state — only `load_mcp_settings()` explicitly synced the two, so a freshly-constructed panel (before any settings load) showed an active field next to an unchecked box. Fixed by explicitly setting the initial enabled/preview state once at construction time, mirroring the checkbox's own starting value.

**Docs/branding:**
- The small set of German UI strings in these two files translated to English — one pre-existing from v1.7.0.1 (`"Headless starten (ohne Fenster)"` → `"Start headless (no window)"`, both files) and the five introduced by this session's own Extra-Hosts feature (checkbox label, placeholder text, and the two preview messages). `tests/test_qt_app.py`'s three assertions on the old German preview text updated to match.
- `clients/mcp_server_gui.py` gained a `"🦄  GARMIN LOCAL ARCHIVE"` header label above its config section, matching `garmin_app_base.py`'s branding — text/font only, deliberately not the full color-theme parity (would require switching the window's `ttk` theme away from the native Windows look, a bigger, separate change) or a custom titlebar icon (no icon asset exists anywhere in this codebase yet; would need one created and wired into the PyInstaller build).

**Tests:**
- `tests/test_mcp.py` Section 8 grew from eighteen to thirty-three checks: ten new for `_parse_extra_hosts()` edge cases and the `MCP_EXTRA_ALLOWED_HOSTS(_ENABLED/_RAW)` ENV > file > default precedence (8f), five new for the actual `transport_security` wiring on `mcp_server.mcp.settings` itself, enabled and disabled (8g).
- Two of those fifteen new checks initially failed on a real run once the "Extra allowed hosts" checkbox had actually been saved on this machine via live GUI testing — the real `~/.garmin_mcp_server_config.json` then carried `mcp_extra_hosts_enabled: true`, which the "default is False" assertions read straight through (unlike the deliberately file-layer-untested `MCP_HTTP_PORT`/`MCP_HEADLESS` checks above them). Fixed by isolating `Path.home()` to the test's own `_TMPDIR` for just those two reloads, leaving the real config file untouched.
- `tests/test_qt_app.py::TestPanelMcp` grew from 13 to 17 tests — four new (checkbox enables/dims the field, preview reflects parsed hosts, preview shows the disabled message, `get_mcp_settings()` includes both new keys) plus the existing settings-dict-equality tests extended with the two new keys.

**Precondition Teil B (Drift-Check):** PFLICHT this session — `garmin/garmin_config.py` was changed. Confirmed via `dep_map_delta.md` (`build_dep_map.py`, 2026-08-25_Run-01 → 2026-08-25_Run-02): 0 NEU, 0 WEG, 0 GEKIPPT-Regression, 0 GEKIPPT-Verbesserung — clean.

**Deliberately not implemented:**
- Full `ttk` color-theme parity for `clients/mcp_server_gui.py` (would need `ttk.Style().theme_use("clam")` since the native Windows theme mostly ignores custom widget colors — a bigger, separate change) and a custom titlebar icon (no icon asset exists in this codebase; would also need a `build_manifest.py`/PyInstaller bundling entry) — both scoped out this session, "just the unicorn" (text label only).
- `allowed_origins` extension — see Transport security above.
- KNOWN_ISSUES Cluster F ("verstreute lokale Konstanten-Kopien ohne gemeinsame Quelle") — the new `MCP_EXTRA_ALLOWED_HOSTS`/`_ENABLED`/`_RAW` trio technically adds to this existing pattern (same as `MCP_HTTP_PORT`/`MCP_HEADLESS` before them) but wasn't newly introduced by this session — left with the rest of the cluster, unscanned, for its own future session.

**Test result:** 716 / 265 / 465 / 107 / 64 / 165 / 73 / 16 — all green (test_local / test_local_context / test_dashboard / test_broker / test_mcp / test_app_logic / test_qt_app / test_static), Total 1871 (`docs/METRICS.md`).

---

## v1.7.0.1 — MCP HTTP Transport

Migrates the MCP server from stdio to streamable-http transport. The window/server coupling from v1.7.0's Teil (f) — "the window is the server" — is deliberately KEPT as the default (session decision, `NOTES_v1.7.0.1vorbereitung.md` Eckpunkt 6); a new config field adds an explicit, opt-in headless mode for automation instead. Also removes the Ollama model preference field, architecturally misplaced in `garmin_config.py` (no remaining consumer once local-model auto-discovery was dropped from scope).

**Transport:**
- `clients/mcp_server.py`: `mcp.run(transport="streamable-http")` replaces `transport="stdio"`. `FastMCP(..., host="127.0.0.1", port=cfg.MCP_HTTP_PORT)` — host is hardcoded, never configurable; only the port varies.
- New `garmin_config.MCP_HTTP_PORT` — ENV (`GARMIN_MCP_HTTP_PORT`) > `MCP_SERVER_CONFIG_FILE`'s `mcp_http_port` field > default `8756`, same precedence pattern as `MCP_LLM_BACKEND`.
- PID lockfile liveness (`MCP_SERVER_LOCK_FILE`, `tasklist` parsing) removed entirely — replaced by an `OSError` catch at `mcp.run()`'s bind call (start-guard case) and a TCP-connect probe against `127.0.0.1:MCP_HTTP_PORT` (restart-confirmation / health-check case), used in `app/panel_mcp.py::_mcp_server_is_running()` and `clients/mcp_server_gui.py::_is_server_reachable()`. The Restart button's Option C self-relaunch shape (v1.7 Teilbauauftrag h) is otherwise unchanged — only its health-check mechanism moved from lockfile-PID-poll to this TCP probe.

**Headless mode (new, opt-in — NOT the new default):**
- New `garmin_config.MCP_HEADLESS` (bool) — ENV (`GARMIN_MCP_HEADLESS`, `"1"`/`"true"`/`"yes"`) > `MCP_SERVER_CONFIG_FILE`'s `mcp_headless` field > default `False`. Default `False` means `clients/mcp_server.py::main()` still opens `clients/mcp_server_gui.py::run_gui()` by default, coupled to the server exactly as before (window closed = process closed) — only when `MCP_HEADLESS` is true does `main()` route to the new `_run_headless()` instead, running the server directly with no window at all, analogous to `scheduler/daily_update.py`.
- Settable from both `app/panel_mcp.py` (new checkbox, mirrored on save) and `clients/mcp_server_gui.py` itself (new checkbox — takes effect on the *next* start, not the running instance).
- The operational log start (`_start_operational_log()`, `LOG_MCP_MAX = 30`) now lives in `clients/mcp_server.py` (moved out of `mcp_server_gui.py`) since both the headless and windowed paths need it; passed into `run_gui()` as a callable to avoid a circular import.

**Removed:**
- `garmin_config.MCP_OLLAMA_MODEL` and the Ollama model dropdown + "Refresh" button in both `app/panel_mcp.py` and `clients/mcp_server_gui.py`.
- `garmin_config.MCP_SERVER_LOCK_FILE` (see Transport above).

**Configuration:**
- `MCP_SERVER_CONFIG_FILE`'s field set changes from `mcp_llm_backend`/`base_dir`/`mcp_ollama_model` (three fields) to `mcp_llm_backend`/`base_dir`/`mcp_http_port`/`mcp_headless` (four fields) — one field swapped, one added. Both documented writers (`app/panel_mcp.py`, `clients/mcp_server_gui.py`) updated together.

**Build integration:**
- T3.3 (`mcp_server.exe`) `windowed=False` deliberately left unchanged in this Bauauftrag — the original reason (stdio needing real console `stdin`/`stdout`) no longer applies under streamable-http, but flipping it risks `sys.stderr` being invalid under `--windowed`, crashing `logging.basicConfig()` before any log handler exists. Untestable in this environment (no Windows build available) — flip only after a real Windows T3.3 build confirms logging still starts cleanly with no console.

**Deliberately not implemented:**
- `windowed=True` for T3.3 (see Build integration above) — left for the maintainer to test and decide on a real Windows build.

**Tests:**
- `tests/test_mcp.py` Section 8 grew from nine to eighteen checks — nine new checks for `MCP_HTTP_PORT`/`MCP_HEADLESS` ENV > file > default precedence and for the `MCP_SERVER_LOCK_FILE`/`MCP_OLLAMA_MODEL` removal.
- `tests/test_qt_app.py::TestPanelMcp` — six tests corrected to match the new `panel_mcp.py` UI (Ollama model dropdown + Refresh button removed, Port + Headless checkbox added): the two backend-visibility tests no longer assert on the removed `_mcp_ollama_box`, `test_get_mcp_settings_reflects_checkbox_and_backend` now expects `mcp_http_port`/`mcp_headless` instead of `mcp_ollama_model`, and the three `_mcp_on_ollama_models_loaded()` tests were removed outright (tested functionality that no longer exists). 72→69 checks. Found via a full `test_all` run after the initial anchor delivery — not part of the original Bauauftrag scope, fixed in the same session once discovered.

**Precondition Teil B (Drift-Check):** PFLICHT this session — `garmin/garmin_config.py` was changed. Confirmed via `dep_map_delta.md` (`build_dep_map.py`, 2026-08-24_Run-03 → 2026-08-25_Run-01): 12 NEU, 19 WEG, 0 GEKIPPT-Regression, 0 GEKIPPT-Verbesserung. All 12 NEU handlers reviewed individually: either the new TCP-probe/form-validation patterns this Bauauftrag introduces (`_mcp_server_is_running`, `_is_server_reachable`, the port-field `ValueError` guards in `run_gui`) or a pure relocation of `_start_operational_log()` from `mcp_server_gui.py` into `mcp_server.py` (visible as a matching WEG entry in its old location) — no undocumented risk, no Handlungsbedarf. All 19 WEG entries are the expected removal of the lockfile/`tasklist` liveness code and the Ollama-refresh worker, plus that same relocation. New `dep_map_records.json` committed to `docs/` as the baseline for the next session.

**Test result:** 716 / 265 / 465 / 107 / 49 / 165 / 69 / 16 — all green (test_local / test_local_context / test_dashboard / test_broker / test_mcp / test_app_logic / test_qt_app / test_static), ruff 0 errors, bandit 0 HIGH.

---

## v1.7.0 — MCP Server

Exposes GLA's archive to local LLMs via the Model Context Protocol — natural-language queries against health and context data without manual export or file upload. Runs as an independent standalone process, fully decoupled from the main GUI.

**New modules:**
- `maps/mcp_map.py` — thin, stateless protocol translator on top of `gateway_map`. Three domain-separated query functions (`query_health`, `query_context`, `query_fit_activities` — deliberately not a single generic `query(domain=...)`, so a misspelled domain name fails as a Python error, not a silent string mismatch) for time-series data, plus `query_raw` for direct broker pass-through, `get_archive_metadata` (archive-level introspection via `gateway_map`'s metadata registry — coverage stats, device table, quality log, capability config, raw logs; not time-series, one function per known archive file/folder), and `list_available_fields` as a discovery/overview helper across domains and metadata kinds. Every date-bound response carries a `_meta` block with explicit weekday tables, addressing an LLM weekday-hallucination risk identified during design. No write access, no MCP-SDK import — testable in isolation.
- `clients/mcp_server.py` — standalone MCP server process (stdio transport, `mcp>=1.28,<2`). Always opens a Tkinter configuration/log window (`clients/mcp_server_gui.py`) rather than running headless — the window owns the server thread (`mcp.run()` in a daemon thread), live Ollama model refresh, cloud-LLM backend fields, boot/operational log with rotation, and a Start/Restart control surface.
- `app/panel_mcp.py` — new standalone GUI tab (`PanelMcp`), mirroring archive path and backend choice into the same config file the standalone process reads. Includes a "▶️ Start MCP Server" button with PID-lockfile-based duplicate-instance protection, resolving the correct launch target per build (T1 script / T2 batch launcher / T3.3 executable).
- `clients/mcp_server_gui.py` — "🔄 Restart Server" button using a self-relaunch pattern: the new process starts, the old window stays responsive until the new PID is confirmed in the lockfile, then hands over. Avoids a dual-stdio-reader conflict inherent to in-process reloading.

**Configuration:**
- New per-user config file (`~/.garmin_mcp_server_config.json`) holding archive path, LLM backend choice, and Ollama model — written by both `panel_mcp.py` (GUI mirror) and `mcp_server_gui.py` (standalone edits), each aware of the other.
- Optional cloud-LLM backend via a separate plaintext config file (`~/.garmin_mcp_llm_config.json`, provider/api_key/model) — Ollama remains the default and requires no configuration.

**Build integration:**
- New build target T3.3 — standalone `mcp_server.exe`, `--onefile`, no Python required, independent of the main GLA executable. Console window intentionally retained despite the Tkinter GUI: `mcp.run(transport="stdio")` requires real `stdin`/`stdout` streams, unavailable under PyInstaller's windowed mode.
- T2 gains `clients/Starte_MCP_Server.bat` as a loose-script launcher.

**Deliberately not implemented:**
- Health-check on restart — the restart poll confirms a new PID appears in the lockfile, not that the new process is actually operational (e.g. a misconfigured archive path at restart time is not caught). Documented, not fixed — a real health check would need a stdio handshake and is a larger, separate piece of work.
- Cloud-LLM API calls (config storage only; the actual backend integration is v1.7.2), WCM-encrypted cloud credentials (plaintext + on-screen warning is the deliberate v1.7.x choice).

**Test result:** 1846 / 1846 checks across all eight suites — all green (test_local / test_local_context / test_dashboard / test_broker / test_mcp / test_app_logic / test_qt_app / test_static).

---

## v1.6.9.2 — Broker Test Suite (Split + metadata_map Coverage)

Two-part follow-up to v1.6.9.1: the broker-layer routing-contract tests that
sat mixed into `test_dashboard.py` since v1.6.7 move into their own test
file, and the test coverage for `metadata_map.py`/`gateway_map.get_metadata()`
deferred at the end of v1.6.9.1 is added — nine functions plus dispatch,
including edge cases (missing files, corrupt JSON, unreadable raw-log
directories, and a hard-exclusion regression guard for `GARMIN_TOKEN_FILE`).
No production code changed — test-only and documentation session.

**New files:**
- `tests/test_broker.py` — Broker layer. Sections 1–2: `health_map` and
  `gateway_map` routing-contract checks (31 checks), moved verbatim out of
  `test_dashboard.py`, no content changes. Section 3: `metadata_map.py`
  coverage — all nine functions, missing-file/dir cases first, then
  happy-path fixtures, corrupt-JSON handling, and unreadable raw-log
  directories (31 checks). Section 4: `_sanitize_line()` security filter —
  secret-drop and PII-mask paths (17 checks). Section 5:
  `gateway_map.get_metadata()` dispatch (13 checks). 92 checks total.

**Changed modules:**
- `tests/test_dashboard.py` — Section 2 (`health_map` routing) and Section 2b
  (`gateway_map` routing) removed (114 lines), relocated to `tests/test_broker.py`
  without modification. 496→465 checks.
- `run_tests.ps1` / `compiler/build_all.py` — `tests/test_broker.py` added to
  the pre-build test chain, directly after `test_dashboard.py`.
- `docs/MAINTENANCE_GLOBAL.md` — new `tests/test_broker.py` section added;
  `test_dashboard.py` description updated to reflect the split.
- `docs/MAINTENANCE_DASHBOARD.md` — Section 2/2b rows removed from the
  `test_dashboard.py` coverage table; `gateway_map.get()` contract note
  repointed to `tests/test_broker.py`.
- `docs/ROADMAP.md` — `**Currently stable**` bumped to v1.6.9.2.

**Documentation:**
- `docs/CHANGELOG.md` — all pre-existing German-language entries (7 of 114)
  translated to English; no content changed beyond language, including one
  entry title (`v1.6.2.1`). Historical test-result numbers, file names, and
  code identifiers preserved verbatim.

**Bug fixed during implementation:**
- `tests/test_broker.py` — ruff `E741` (ambiguous variable name `l`) on two
  generator-expression loop variables in the raw-log tests; renamed to `line`.

**Precondition Teil B (Drift-Check):** N/A — no code in `garmin/`·`context/`·
`maps/`·`dashboards/`·`layouts/` changed this session (test-only + doc
session). Confirmed via `dep_map_delta.md` (`build_dep_map.py`,
2026-08-22_Run-02 → 2026-08-23_Run-01): 0 NEU, 0 WEG, 0 GEKIPPT-Regression.

**Test result:** 716 / 265 / 465 / 92 / 165 / 59 / 16 — all green
(test_local / test_local_context / test_dashboard / test_broker /
test_app_logic / test_qt_app / test_static), ruff 0 errors, bandit 0 HIGH.

**Addendum — context_map broker-level coverage (delivered as
`anchor_delivery_1692-01`, pending local confirmation):**
- `tests/test_broker.py` — new Section 1b: `context_map` fan-out routing
  (multi-source `get()`, KeyError-skip for fields unknown to a source,
  per-source exception degrade via monkeypatch, `list_fields()`/
  `list_sources()`). Closes the pre-existing gap noted in this file's header
  docstring and in `NOTES_v1692.md` — `health_map` has only one registered
  source, so its own tests never exercised the multi-source fan-out path;
  `context_map` (four sources: weather/pollen/brightsky/airquality) is the
  first place this logic gets real coverage. 15 new checks — 92→107 in
  `tests/test_broker.py`.
- `docs/MAINTENANCE_GLOBAL.md` — `tests/test_broker.py` section text updated
  to reflect the closed gap; "Run after any change to" list extended with
  `context_map` and its four source modules (`weather_map`/`pollen_map`/
  `brightsky_map`/`airquality_map`).
- Verified in isolation this session — Section 1b run standalone (107/107
  green) and `ruff check` against the project's `ruff.toml` (0 errors) —
  not yet run through `run_tests.ps1` on the maintainer's machine.

---

## v1.6.9.1 — metadata_map Broker

Third domain broker in the broker layer (`maps/`), on par with
`health_map`/`context_map`: archive metadata (coverage stats, device table,
quality log, token event log, capability config, raw logs) is now queryable
through the broker layer instead of via four scattered direct import paths.
Pulled forward from a v1.9 roadmap note (see `KNOWN_ISSUES.md`,
block 1b), because `gateway_map.py` is the planned v1.9 MCP docking point —
without this broker, archive metadata would remain unreachable for a future
MCP client. Design cross-checked by a multi-LLM review gate (Gemini, ChatGPT,
Copilot, Le Chat); security filter and error behavior adjusted according to
the feedback.

**New modules:**
- `maps/metadata_map.py` — introspection broker, nine named functions
  (`get_stats`, `get_device_table`, `get_quality_log`, `get_source_api_log`,
  `get_token_log`, `get_capability_config`, `get_daily_logs`,
  `get_fail_logs`, `get_recent_logs`). Not time-series-based — each
  function reads exactly one known archive file or raw-log folder.
  Uniform return envelope `{"data": ..., "error": str | None}`,
  never raising (read/parse errors are caught internally and returned
  degraded — analogous to `health_map`/`context_map`). Hard
  exclusion boundary: `GARMIN_TOKEN_FILE` (`garmin_token.enc`) is not
  referenced anywhere. The three raw-log functions filter every
  line through `_sanitize_line()` — detected auth material (JWT/Base64
  fragments, Bearer/Authorization headers, token keywords, password
  fragments, cookies) is dropped, detected PII (email, IPv4,
  GPS coordinates) is masked rather than removed, to preserve
  diagnostic value.

**Changed modules:**
- `maps/gateway_map.py` — new function `get_metadata(kind: str) -> dict`,
  separate from `get()`, since archive metadata structurally
  doesn't fit the time-series-based `field`/`date_from`/`date_to`/
  `resolution` schema of `get()`. `_METADATA_KINDS` dispatch dict
  (nine entries, 1:1 with `metadata_map`), `ValueError` on unknown
  `kind` — same stability pattern as the existing `domain` handling
  in `get()`. New function `list_metadata_kinds()`. Docstring header
  extended with the metadata registry (previously only the domain
  registry was documented).
- `garmin/garmin_config.py` — new constant `LOG_DAILY_DIR`, additive
  alongside the existing `LOG_RECENT_DIR`/`LOG_FAIL_DIR`.
- `compiler/build_manifest.py` — `maps/metadata_map.py` added to
  `SHARED_SCRIPTS`.

**Deliberately not implemented:**
- Migration of the four existing direct `get_archive_stats()` callers
  (`garmin_app_controller.py`, `panel_archive.py`, `context_collector.py`,
  `garmin_mobile_landing.py`) — left unchanged, the `app/` layer has
  no direct relationship to the broker layer. `garmin_mobile_landing.py`
  additionally remains a documented special case (see `KNOWN_ISSUES.md`
  cluster A), to be adjusted at the next substantive touch.
- `get_schema_versions()` (proposed by the multi-LLM review) —
  deferred: `garmin_normalizer.py`'s `CURRENT_SCHEMA_VERSION` is only
  the target version in code, the module has no file/archive access
  per its own docstring. A real actual-state function would have had to
  search `SUMMARY_DIR` — a different character from the nine single-file
  functions, not built without further analysis.
- Test coverage for `metadata_map.py`/`gateway_map.get_metadata()` —
  deferred to v1.6.9.2, together with a planned extraction of
  all broker tests out of `test_dashboard.py` into a dedicated test file.

**Drift-Check (`build_dep_map.py`, 2026-08-22_Run-01 → Run-02):**
10 NEU exceptions + 5 NEU fileio, all in `maps/metadata_map.py` — nine
broad-`Exception` handlers (architecturally intended, see "never
raising" above) + one narrow `OSError` handler in `_read_log_dir()`, plus
five fileio findings in the two internal read helpers
(`_read_json_file`, `_read_log_dir`). 0 WEG, 0 GEKIPPT-Regression.

**Test result:** 716 / 265 / 496 / 165 / 59 / 16 — all green, ruff 0
errors, bandit 0 HIGH.

---

## v1.6.9 — Review Follow-up / v1.6 Wrap-up

Closes the findings with real data-damage/escalation potential from
code review sessions 1–6 (`REVIEW_GESAMTAUSWERTUNG.md`), before v1.7
(FIT pipeline) and v1.7.1 (MCP/SQLite proxy) build on the same code areas.
Four blocks, as planned in `v1.6.9_ROADMAP_EINTRAG.md`.
Additionally: `garminconnect` dependency update to 0.3.11, T3 rebuilt.

**Block 1a — E2E test for the daily sync-fetch loop:**
- `tests/test_local.py` — new test block, runs `garmin_collector.main()`
  across three fixed days through the real fetch loop (steps 1–9) instead of
  just through the capability-scan branch: clean day (`high`), validator
  `critical` (`failed`, `recheck=True`), downgrade rejection (`high`/`bulk`
  holds against a fresher, lower-rated fetch). 13 new
  checks, `test_local.py` 703→716.

**Block 1b — `quality/_stats.py::get_archive_stats()` device_table fix:**
- `garmin/quality/_stats.py` — removed dead `device_table` construction
  (dead-code block + entire matching branch against `device_rank`, which
  has not been set per day entry since the v1.5.7 migration).
  Removed the `"device_table"` key from the return value. All four real
  callers already use `_io.py::save_device_table()` or read
  `device_table.json` directly — no consumer affected.
- `garmin/garmin_quality.py` — docstring correction (facade doc still
  mentioned `device_table` as part of `get_archive_stats()`).

**Block 2 — QUALITY_LOCK access from `panel_archive.py`:**
- `app/garmin_app_controller.py` — new function
  `rename_unknown_device(s, new_name)`, encapsulates the full
  load-modify-save cycle under `QUALITY_LOCK`, never raises.
- `app/panel_archive.py` — `_archive_on_device_name_click()` now delegates
  to the controller instead of acquiring `QUALITY_LOCK` directly and
  calling private facade functions. Closes the third, undocumented
  access path.
- `GLA_HANDBUCH.md` §10/§14 — updated to fully list all six
  actual lock holders (docs previously named only two);
  documented `garmin_app_controller`'s write access.

**Block 3 — one-liner cleanup batch (8 findings):**
- `layouts/garmin_mobile_landing.py` — corrected the wrong expected file
  name for the sleep dashboard embed (`sleep_garmin_html-xls_dash.html`) to
  the actual specialist output (`sleep_dashboard.html`) — the
  `_read_dash()` call, docstring, and visible HTML label, all three
  spots. This caused the embed on the mobile landing page to remain
  permanently empty, with no logged error.
- `garmin/garmin_config.py` — removed duplicate `LOCAL_CONFIG_FILE` assignment.
- `garmin/garmin_mirror.py` — removed a duplicate, entirely unused
  `EXCLUDE_DIRS` constant (both occurrences; `garmin_container.py`
  uses its own, independent `_EXCLUDE_DIRS`).
- `app/panel_outputs.py` — removed a duplicate `_exe_dir`
  assignment in `_create_task_scheduler_xml()`.
- `maps/pollen_map.py` — removed a commented-out `_FILE_PREFIX` duplicate
  above `_FIELD_MAP`.
- `garmin/quality/_assess.py` — removed a redundant `elif`
  branch (`training_readiness`, field-level); the remaining branch
  already covers the same case.
- `dashboards/health_garmin_html-json_dash.py` — removed a dead
  `vo2_raw` expression (unused, silenced with `# noqa: F841` instead of
  being properly removed).
- `dashboards/dash_runner.py` — removed an unreachable defensive check
  in `scan()` (`dash_runner.py` can structurally never match the
  `*_dash.py` glob).
- `docs/REFERENCE_DASHBOARD.md` — updated the "Dashboard links"
  line (previously named the same wrong sleep dashboard file name as the
  code finding).

**Dependency:**
- `garminconnect` — updated to release 0.3.11.
- `version.py` — `APP_VERSION` set to `1.6.9`, T3 standalone rebuilt.

**Drift-Check (`build_dep_map.py`, baseline 2026-08-16 → 2026-08-22):**
1 NEU exception + 1 NEU fileio (both `garmin_app_controller.py::
rename_unknown_device`, architecturally intended — encapsulates the
load-modify-save cycle, never raises), 1 WEG exception (the removed
`QUALITY_LOCK` block in `panel_archive.py`, superseded by the controller
delegation — an improvement, not a gap). 0 GEKIPPT-Regression.

**Test result:** 716 / 265 / 496 / 165 / 59 / 16 — all green, ruff 0 errors,
bandit 0 HIGH.

---

## v1.6.8.2 — Standalone Log Order Fix

Fixes a display-order bug found in the Standalone build (T3): the
`on_done`/`on_success` callbacks of `_run()` were dispatched directly via
the inherited `_dispatch()` (Qt queued signal, near-immediate delivery),
while regular log output from the running script went through
`_log_queue` + `_poll_log_queue()` (100ms polling). When a callback itself
produced log text — as in the API Capability Scan's "finished" message —
it could overtake log lines still waiting on the next poll tick, showing
the callback's text before lines that logically preceded it. Confirmed via
code reading (both delivery paths in `garmin_app_standalone.py`), not
guessed from the log symptom alone. No data-integrity issue — Standalone
and Target 2 (`garmin_app.py`) produced identical, correct scan results;
only the on-screen line order in the Standalone log widget was affected.
Target 2 was never affected — it has no `_log_queue`/polling architecture,
so no competing delivery path exists there.

**Changed modules:**
- `garmin_app_standalone.py` — `worker()`'s `finally` block: `on_success`
  and `on_done` are now enqueued via `q.put(...)` instead of dispatched
  directly via `self._dispatch(...)`, so they run after any log lines
  already ahead of them in the queue. `_poll_log_queue()` extended to
  handle both queue item types — log-line strings (unchanged path) and
  zero-arg callables (new: invoked directly instead of passed to
  `self._log()`). The `enable_stop`-related `_dispatch()` call (button
  enable/disable, no text output) is unaffected and left unchanged.

**Investigated, not changed:** the `on_done`/`_dispatch()` pattern also
appears in `panel_outputs.py::_run_all_dashboards()` /
`_run_dashboards()` and in the shared `_run()` signature across
`garmin_app.py` / `garmin_app_base.py` / `garmin_app_standalone.py` (DEPS
scan `v1682_01`, confirmed via Scope-Snapshot). Read in full:
`panel_home.py`'s Daily-Sync callback chain (`_on_garmin_done` →
`_on_context_done` → `_on_all_done`) produces no log text of its own, only
chains the next step and re-enables a button — not affected by the
display-order symptom, no change needed. `garmin_app_base.py._dispatch()`
itself (Qt `pyqtSignal` queued connection) is correct and shared by
Target 2, which has no competing queue — left unchanged.

**Test result:** 703 / 265 / 496 / 165 / 59 / 16 — all green, drift-check
clean (`dep_map_delta.md`, 2026-08-16 Run-01 → Run-02: 0 NEU / 0 WEG / 0
GEKIPPT-Regression — no code in `garmin/`·`context/`·`maps/`·
`dashboards/`·`layouts/` changed this session, scan run anyway for extra
confidence).

---

## v1.6.8.1 — Doppel-Gate Filter Extraction + Test Coverage

Closes the one test gap deliberately carried forward from v1.6.8 Session F:
the API-Capability-Scan candidate-selection filter
(`enabled_by_user == True` **and** `status == "found"`) sat inline in
`garmin_collector.py::main()`'s fetch-loop section, not independently unit
testable without invoking the rest of `main()`. Pure refactoring — no
behavior change, no new feature.

**Changed modules:**
- `garmin/garmin_api_capability.py` — new `get_enabled_candidates(config)`,
  placed between `reset_config()` and the `ENDPOINT_ARGS` block (sync-time
  helper, alongside `build_args()`). Pure function, `config.get("endpoints",
  {})` defensive access consistent with the rest of the module's
  never-raise contract. No new import — Leaf-Node status unchanged.
- `garmin/garmin_collector.py` — `main()`'s fetch-loop section now calls
  `capability.get_enabled_candidates(_capability_config)` instead of
  inlining the double-gate list comprehension. `load_config()` stays in
  `main()`, still read once per sync run inside `quality.QUALITY_LOCK` —
  the race-safety snapshot semantics are unchanged, only the filter step
  moved.
- `tests/test_local.py` — 7 new checks for `get_enabled_candidates()`
  (Section K): both gates satisfied, `status`-only, `enabled_by_user`-only,
  missing endpoint key (no `KeyError`), empty `endpoints` dict, multiple
  enabled candidates, return order follows `CANDIDATE_ENDPOINTS`. No mocks
  needed — pure dict fixtures via `_default_config()`/`update_endpoint()`.

**Investigated, not a fix:** DEPS scan flagged `app/panel_outputs.py`
(Edit Config dialog) as a possible shadow-copy of the double-gate filter.
Confirmed false positive after reading the file — it's a single-gate
display filter (`status == "found"` only, decides which endpoints appear
as checkboxes), not a reconstruction of the sync-time double-gate. No
change made.

**Test result:** 703 / 265 / 496 / 165 / 59 / 16 — all green, ruff 0
errors, bandit 0 HIGH. Drift-check clean (`2026-08-14_Run-02` →
`2026-08-16_Run-01`: 3 NEU / 0 WEG / 0 GEKIPPT-Regression, all traced to
`support-tools/login-probe/garmin_login_probe.py` — a standalone
diagnostic tool outside the GLA package tree, unrelated to this session).

---

## v1.6.8 — API Capability Scan + Broker Extension

Detects per-user which of 19 additional Garmin health endpoints — beyond
the 15 hardcoded baseline `fetch_raw()` endpoints — actually return real
data, and wires the confirmed ones into the archive and broker layer.
Baseline-15 stay unconditional (Archive-First: a scan false-negative must
never disable an existing capture). Six sub-sessions.

**New modules:**
- `garmin/garmin_api_capability.py` — Sole-Write-Authority for the new
  `garmin_api_capability_config.json`. Leaf module (`garmin_config` +
  stdlib only). `CANDIDATE_ENDPOINTS` (19 names), `load_config()` /
  `save_config()` (atomic write), `update_endpoint()`, `reset_config()`,
  `ENDPOINT_ARGS` + `build_args()` (5 endpoints need `no_args`/
  `date_range` instead of the default single-date signature).

**Changed modules:**
- `garmin/garmin_config.py` — new `CAPABILITY_CONFIG_FILE` path constant.
- `garmin/garmin_collector.py` — `run_capability_scan(client,
  window_days=7)`: per-candidate isolated try/except, three-valued result
  (`found`/`not_observed`/`error`), runs under the existing
  `quality.QUALITY_LOCK` (no separate lock needed — mutual exclusion with
  the regular sync already guaranteed). New "0b. Capability Scan mode"
  entry point in `main()` (`GARMIN_CAPABILITY_SCAN=1`,
  `GARMIN_CAPABILITY_WINDOW_DAYS`). `_fetch_and_assess()`: new
  `enabled_candidates` param, config read once per sync run as an
  immutable snapshot inside the existing `QUALITY_LOCK` block, filtered by
  double-gate (`enabled_by_user == True` **and** `status == "found"`).
- `garmin/garmin_api.py` — `fetch_raw()`: new `extra_endpoints` param,
  appended to the fixed 15-endpoint baseline list. Stays config-blind.
- `garmin/garmin_dataformat.json` — 19 new optional fields
  (`{"type": "any", "required": false}`), `schema_version` unchanged
  (`"1.1"`) — no re-validation wave for already-archived days.
- `garmin/garmin_normalizer.py` — `CURRENT_SCHEMA_VERSION` 2 → 3.
  `summarize()` extended for 6 of the 19 candidates: `s["day"]
  ["calories_resting"]`, `s["body_composition"]["weight_g"]`,
  `s["hydration"]["hydration_ml"]`, `s["training"]["endurance_score"]`,
  `s["training"]["hill_score"]`, `s["fitness_age"]`. Remaining 13
  candidates stay archive-only (structurally not day-values, or unclear
  schema) — reachable via the new raw-passthrough path below, no
  `summarize()` interpretation.
- `maps/garmin_health_map.py` — 6 new `_FIELD_MAP` entries (existing
  `"daily"` descriptor, no new broker mechanism). New
  `_CAPABILITY_FIELDS` whitelist + `list_fields(active_only=False)` —
  filters capability-derived fields by `enabled_by_user` when `True`;
  baseline fields always visible; default unchanged. New
  `_RAW_PASSTHROUGH_FIELDS` dict (separate from `_FIELD_MAP`) +
  `list_raw_fields()`/`get_raw()` for the remaining 13 candidates — reads
  directly from `raw/`, no interpretation, existing `get()`/`list_fields()`
  contracts untouched.
- `maps/health_map.py` — `list_fields(source, active_only=False)` and new
  `get_raw()`/`list_raw_fields()` pass `active_only`/raw-access through to
  `source="garmin"` only (sole source with a capability concept); other
  sources unaffected.
- `maps/gateway_map.py` — `get_raw()`/`list_raw_fields()` added,
  symmetric to `get()`/`list_domains()` (unknown domain → `ValueError`,
  unregistered/unsupported domain → degraded `{"error": ...}` result).
  Cross-domain raw access for the future MCP server (v1.9).
- `app/panel_outputs.py` — new "🔍 API Scan" button in DATA COLLECTION,
  popup with Start Scan / Edit Config / Clear Config
  (`_open_capability_scan_popup()` + three dialogs). Start Scan reuses the
  existing subprocess mechanism (`self._app._run("garmin_collector.py",
  env_overrides={...})`); Edit/Clear Config run in-process. Edit Config
  only offers confirmed `found` candidates (double-gate holds). Two call
  sites (`garmin_list_fields()`) switched to `active_only=True` —
  governance decision: Custom Dashboard / Explorer show only
  user-activated capability fields, no new import into `dashboards/`
  (the `active_only` param travels through the existing broker path
  instead).
- `custom_dash_builder.py`, `explorer_garmin-context_html_dash.py` — one
  line each, `garmin_list_fields(active_only=True)`.
- `tests/test_local.py` — schema-version check now dynamic
  (`normalizer.CURRENT_SCHEMA_VERSION`, no longer hardcoded `== 2`); two
  outdated E4b mock signatures fixed (`extra_endpoints=None` added — a
  pre-existing gap from Bauauftrag 03, unrelated to the pilot itself, hit
  by chance in this session's test run).

**External tooling, not part of this repo:** `test_capability_fetch.py` —
ad-hoc diagnostic script (real-account payload inspection across all 19
candidates), lives outside `src/`, not part of the build.

**Documentation:**
- `REFERENCE_GARMIN.md` — broker-visibility invariant (6 interpreted / 13
  raw, deduplicated from an earlier "2 wired / 17 open" note),
  `active_only` invariant, new "Raw-passthrough fields" section (13
  entries, open-GitHub-issue status note), Summary-JSON table
  (`hydration` new, `training` extended).
- `REFERENCE_BROKER.md` — new `health_map.get_raw()` section, Auxiliary
  Functions table extended (`active_only`/`list_raw_fields`),
  `gateway_map` section extended (`get_raw()`/`list_raw_fields()`), field
  index 21 → 25 registered fields + new 13-field raw-passthrough table.
- `MAINTENANCE_GARMIN.md` — known-open-point resolved,
  `get_fitnessAge()`/`get_fitnessage_data()` naming-collision quirk
  clarified, test-gap notes for the four untested new paths
  (`active_only`, `get_raw()`/`list_raw_fields()` at both broker levels).
- `GLA_HANDBUCH.md` — Broker-Pattern section (§3): raw-passthrough noted
  as a documented, deliberate exception.

**What does not change:**
- Baseline 15 `fetch_raw()` endpoints — always run, regardless of scan
  result.
- `garmin_live_fetch.py` — separate 8-field live-snapshot path for the
  Ollama Chat panel, explicitly out of scope, not touched.
- No dedicated `NETZ 2` core module touched at any point in this arc.

**Known open points, carried forward (not part of this entry):**
- GitHub issue + feedback template for the 13 raw-passthrough fields
  (community input on aggregation/display, real filled examples needed).
- Suspected duplicate `get_body_composition` / `get_daily_weigh_ins` and
  the assumed gram unit for `weight_g` — both only verifiable by a user
  with a real Garmin-compatible scale, to be raised in the GitHub issue
  above, not resolved here.
- Netz-2 diagnosis for `run_netz2_steps_async.py` /
  `run_netz2_stop_abort.py` / `run_netz2_bulk_import.py` not re-run since
  the capability-scan changes to `garmin_collector.py` (baseline
  `v167_01` predates them) — hash-confirmed change, no regression
  expected, re-run not scheduled for this release.
- Inline double-gate candidate-filter logic in `garmin_collector.py::main()`
  (fetch-loop section) has no independent unit coverage — would require
  extracting it out of `main()` first. Planned as its own small fix+test
  follow-up, see `MAINTENANCE_GARMIN.md`.

**Test coverage addendum (Session F, 2026-08-14):** dedicated test
Bauauftrag for this arc's new paths completed post-release —
`garmin_api_capability.py`, `run_capability_scan()`, the `main()` step-0b
entry point, `fetch_raw()`'s `extra_endpoints`, `list_fields(active_only=True)`,
and both `get_raw()`/`list_raw_fields()` broker levels are now covered
(`test_local.py` 631→696, `test_dashboard.py` 464→496). See
`NOTES_v168_F_01.md`. One narrower gap remains, carried forward above.

**Test result:** 696 / 265 / 496 / 165 / 59 / 16 — all green, ruff 0
errors, bandit 0 HIGH. Drift-check clean throughout (final delta
`2026-08-14_Run-01` → `Run-02`: 4 NEU / 0 WEG / 0 GEKIPPT-Regression, all
traced to the raw-passthrough addition).

---

## v1.6.7 — Broker Layer Restructuring (health_map / garmin_health_map / gateway_map)

Prepares the Broker Layer for the v1.7 FIT Pipeline: `field_map.py` and
`garmin_map.py` become true domain-prefixed peers to the upcoming
`fit_map.py`/`garmin_fit_map.py`, and a new `gateway_map.py` broker adds a
selective cross-domain entry point for future consumers (`mcp_map`, v1.9)
without rerouting any existing named specialist. Alongside this, full test
coverage was added for the v1.6.6 Ollama Chat interface. Four sub-sessions,
each with its own DEPS-Scan + Scope-Snapshot pair.

**New modules:**
- `maps/health_map.py` — renamed from `maps/field_map.py`. Functional code
  unchanged, docstring references updated. True peer to `context_map.py`
  and the future `fit_map.py`.
- `maps/garmin_health_map.py` — renamed from `maps/garmin_map.py`.
  Domain-prefix convention established: sources that can plausibly serve
  multiple domains (device/platform vendors — Garmin, Apple, Fitbit) get
  the prefix from day one; single-domain external APIs (Weather, Pollen,
  Brightsky) do not. `_FIELD_MAP` and all functional code unchanged.
- `maps/gateway_map.py` — new broker, pass-through routing over
  `_DOMAIN_BROKERS` (`{"health": health_map, "fit": None, "context":
  context_map}`, `fit` key reserved for v1.7). Unknown domain string →
  `ValueError`; known but unregistered domain → degraded result with an
  `error` key, never a hard fail on a broker exception. No unwrapping —
  passes each domain broker's return value through unchanged
  (`result[domain][source] = {"values", "fallback",
  "source_resolution", "error"?}`). `list_domains()` added, analogous to
  `list_sources()` in `health_map`/`context_map`. Scope is deliberately
  selective, not universal — named specialists keep importing their
  domain broker directly; `gateway_map` exists for future cross-domain
  consumers only.

**Changed modules:**
- `compiler/build_manifest.py` — `SHARED_SCRIPTS`: `maps/field_map.py` →
  `maps/health_map.py`, `maps/garmin_map.py` → `maps/garmin_health_map.py`,
  new entry `maps/gateway_map.py` added.
- `maps/context_map.py` — comment fix ("Structurally identical to
  health_map.py").
- 11 dashboard/test files — import line + all `field_get` call sites
  renamed to `health_get` (full rename, no alias):
  `custom_dash_builder.py`, `explorer_garmin-context_html_dash.py`,
  `health_garmin-weather-pollen_html-xls_dash.py`,
  `health_garmin_html-json_dash.py`, `heatmap_garmin_html_dash.py`,
  `live_tracking_html_dash.py`, `overview_garmin_xls_dash.py`,
  `sleep_garmin_html-xls_dash.py`, `sleep_recovery_context_dash.py`,
  `timeseries_garmin_html-xls_dash.py`, `tests/test_dashboard.py`.
- `garmin/quality/_assess.py`, `garmin/garmin_config.py`,
  `garmin/garmin_live_fetch.py`, `dashboards/heatmap_garmin_html_dash.py`
  — comment-only references to `garmin_map` updated to
  `garmin_health_map`.
- `tests/test_dashboard.py` — import line, 3 section headers, and all
  `garmin_map.get(...)`/`.list_fields()` call sites renamed (39 anchors);
  new section "2b. gateway_map — routing" added (11 checks: `domain=None`
  fan-out, single-domain queries, unknown-domain `ValueError`,
  `list_domains()`).
- `tests/test_app_logic.py` — new Section 21: full-depth coverage for
  `clients/ollama_client.py` (`is_reachable()`, `list_models()`, `chat()`
  — 2 success + 9 error paths). First `requests`-mocking pattern in the
  test tree (`unittest.mock.patch`).
- `tests/test_qt_app.py` — new `TestPanelChat` class (13 smoke-level
  tests), inserted before `TestGarminAppBase`.

**Documentation:**
- `REFERENCE_BROKER.md` — broker table gains `gateway_map.py`, `mcp_map.py`
  row corrected (protocol translation, not aggregator), new
  `gateway_map.get()` contract section, "Future brokers" section
  corrected (third correction of this section).
- `REFERENCE_GARMIN.md`, `REFERENCE_DASHBOARD.md` — rename references
  updated.
- `GLA_HANDBUCH.md` — architecture diagram (§2), Broker-Pattern text (§3),
  hard-rule line (§4) updated to `health_map`; new paragraph on
  `gateway_map`.
- `MAINTENANCE_DASHBOARD.md`, `MAINTENANCE_GLOBAL.md` — pipeline
  diagrams, "Run after any change to" lists, test section tables updated.

**Test result:** 631 / 265 / 464 / 165 / 59 / 16 — all green, ruff 0
errors, bandit 0 HIGH. `test_dashboard.py` 453 → 464 (+11, exactly the new
`gateway_map` checks — no silent loss/gain elsewhere). Drift-check
(`build_dep_map.py`, 2026-08-13 vs. 2026-08-11 baseline): 0 GEKIPPT-
Regression, all NEU/WEG entries traced to the `garmin_map`→
`garmin_health_map` rename plus one genuinely new, intentional broad
exception handler in `gateway_map.get()`.

---

## v1.6.6.1 — Log Timestamp Consistency (Context/Dashboard Pipeline)

Closes Punkt 3 from the v1.6.6.1 candidate list (`ROADMAP.md`) — the Garmin
page uses the `logging` module (timestamp added automatically), while the
Context/Dashboard pipeline (`context_collector.py`, `dash_runner.py`) used
only `log_callback(str)`/`log(str)` with no timestamp, producing
inconsistent console output when both appear in the same GUI log widget
(e.g. during Daily Sync). Purely cosmetic, no functional bug. Implements a
refined version of the two options the roadmap entry weighed: option (a)
(timestamp prefix at the callback) without touching each individual
`log(...)` call site individually — the callback is wrapped once, at
function entry, instead.

**New modules:**
- `log_utils.py` — new Leaf-Node in `src/`, alongside `frozen_paths.py`,
  `crash_handler.py`, `qwebengine_hardening.py`. One function,
  `with_timestamp(log_fn)`: wraps a log callback so every message gets a
  `"%Y-%m-%d %H:%M:%S "` prefix, matching the format `logging.Formatter`
  already uses everywhere else in the project. Pass-through — returns
  `None` unchanged if `log_fn` is `None`, so existing `if log is None:`
  guards in callers keep working without modification.

**Changed modules:**
- `context/context_collector.py` — `run()`: `log_callback` wrapped via
  `log_utils.with_timestamp()` once at function entry — applies to every
  message emitted through the callback without touching the single
  `log_callback(...)` call site itself. New `sys.path.insert()` (reaching
  `src/`, alongside the existing insert for `src/garmin/`) + `import
  log_utils`.
- `dashboards/dash_runner.py` — `scan()` and `build()`: same wrap
  pattern, applied before the existing `if log is None: log = lambda msg:
  None` fallback so the headless no-op path is unaffected. New `sys.path`
  anchor + `import log_utils` — the module previously had zero
  project-module imports.
- `compiler/build_manifest.py` — `log_utils.py` added to `SHARED_SCRIPTS`
  (next to `frozen_paths.py`) and to `SCRIPT_SIGNATURES_BASE`
  (`["def with_timestamp"]`).

**Architecture note:** deliberately not added to `garmin/garmin_utils.py`
despite that module's own "no project-module imports" Leaf-Node
docstring — `dashboards/` has zero project-module imports today by
design (kept independent of `garmin/`), and importing `garmin_utils`
from there would have created exactly the cross-domain dependency the
project avoids elsewhere (see the `clients/` vs. `garmin/` boundary,
v1.6.6). Follows the `frozen_paths.py` precedent instead — a
domain-less Leaf-Node at the `src/` root, importable by any package
without creating a domain dependency.

**Deliberately not touched:**
- `scheduler/daily_update.py` — its headless `dash_runner.build()` call
  already wraps `log=` with `log.info(f"  {msg}")` (the `logging`
  module, timestamped by its own `Formatter`). Wrapping the source as
  well means headless `log/daily/*.log` lines now carry two timestamps
  back-to-back for dashboard-build messages — cosmetic only, never
  visible in the GUI, accepted rather than adding special-case logic to
  strip it.

**Known open item:** verified against `test_local.py` /
`test_local_context.py` / `test_dashboard.py` / `test_app_logic.py` /
`test_qt_app.py` / `test_static.py` (T1/Dev) — a T2/T3 `build_all.py` run
has not yet confirmed `log_utils.py` resolves cleanly via `dash_runner.py`'s
new `sys.path` anchor inside a frozen build (`_load_plotters()` elsewhere
in the same file notes `__file__` can point into a `_MEIPASS` temp path in
T3 — same class of risk, not yet ruled out for this change).

**Test result:** 631 / 265 / 453 / 145 / 46 / 15 — all green, ruff 0
errors, bandit 0 HIGH.

---

## v1.6.6 — In-App Ollama Chat Panel

Native chat panel against a local Ollama instance, directly inside the GUI —
no external tool (Open WebUI/AnythingLLM) required for the existing
Health-Analysis-Prompt exports. Fourth tab ("Ollama-Chat"), non-streaming
requests only (`"stream": false`) — one request/response cycle per message,
fits the existing Worker-Thread + `_dispatch()` pattern without a new
threading concept. Full concept: `docs/KONZEPT_ollama_chat_panel.md`.

**Currently, the chat only works against summary data - full intraday resolution will be added in version 1.9 mcp_map.py.**

**New modules:**
- `clients/__init__.py` — package marker for a new top-level package,
  dedicated to stateless external tool/service clients (no data silo, no
  Sole-Write-Authority) — distinct from `garmin/`'s Garmin-pipeline scope
  and from the `context/`-plugin data-source meaning reserved for v2.0.
  Flat-import style like `garmin/`/`app/`, no `sys.modules` package
  registration (no relative imports inside `clients/`).
- `clients/ollama_client.py` — Leaf-Node. Wraps `POST /api/chat` and
  `GET /api/tags` against `http://localhost:11434`. Typed exceptions for
  all six documented failure modes (unreachable, no models, timeout,
  model not found, context-limit exceeded, generic HTTP error). Known,
  documented trade-off: context-limit detection uses a substring check on
  the HTTP 400 body — Ollama exposes no dedicated status code for this —
  flagged in-code and in `NOTES_v1.6.6.md` as a case for the next
  architecture scan, not a clean finding.
- `app/panel_chat.py` — `PanelChat(QWidget)`, Composition (no Mixin, D-1).
  Status box (context-file age + Ollama reachability + Start button)
  always visible; model dropdown, chat history, input only unlock after
  "Start" — no active chat prep or network traffic beyond a lightweight
  reachability ping on tab-open. "Neuer Chat" resets history + system
  prompt; model switch does the same automatically (different models,
  different context limits). Own design decision, not concept-mandated: a
  failed send removes the just-appended user message from history again,
  so a retry doesn't duplicate it.

**Changed modules:**
- `garmin_app_base.py` — `PanelChat` imported and instantiated
  (`self._panel_chat`), added as fourth tab ("Ollama-Chat", index 3, no
  reindexing of existing tabs). `_on_tab_changed()` gains an `elif index
  == 3` branch — same pattern as the existing Files-tab branch, no new
  tab-change mechanism.
- `garmin_app.py` — `clients/` added to both `sys.path` setup loops
  (frozen + dev). `script_path()` deliberately left untouched —
  `ollama_client.py` is never subprocess-launched.
- `garmin_app_standalone.py` — `clients/` added to the dev-mode loop and
  to `_register_embedded_packages()` (frozen), flat `sys.path.insert`
  alongside `garmin_dir`/`app_dir` — not the `sys.modules` package loop.
- `compiler/build_manifest.py` — new `clients` block in `SHARED_SCRIPTS`
  (`__init__.py` + `ollama_client.py`), `app/panel_chat.py` added to
  `SHARED_SCRIPTS`, both modules added to `SCRIPT_SIGNATURES_BASE`.
- `requirements.txt` — `requests` added explicitly. Cosmetic, not a build
  fix: `RUNTIME_DEPS` and `HIDDEN_IMPORTS_T3_EXTRA` in `build_manifest.py`
  already covered it, `requirements.txt` was the only place missing it.

**What does not change:**
- `dash_plotter_json.py` / `dash_prompt_templates.py` /
  `health_garmin_html-json_dash.py` — unchanged, consumed as-is by the new
  panel (`health_garmin.json` / `health_garmin_prompt.md` age display +
  system-prompt load). Broker layer untouched.
- `daily_update.py` — deliberately not wired to `clients/`; chat is a
  GUI-only feature, never needed headless.

**Found but deliberately not fixed here:**
- Precondition Teil B (Drift-Check) flagged one broad `except Exception`
  in `panel_chat.py::_chat_refresh_age_display` — narrowed to `(OSError,
  ValueError, AttributeError)` in the same session (confirmed by a
  follow-up `dep_map_delta.md` run: broad → ok, clean swap, no
  side-effect). A second flagged handler
  (`ollama_client.py::is_reachable`, tool risk-class "critical") was
  reviewed and left as-is — documented with reasoning in
  `AUDIT_FINDINGS_v166.md` rather than changed.
- Dedicated test coverage for `clients/ollama_client.py` and
  `app/panel_chat.py` — deliberately deferred, own Bewerten-round
  documented in `NOTES_v1.6.6.md`. Decision: no new test file, extend
  `test_app_logic.py` (mocked `requests`, analogous to the existing
  `context_api — fetch (mocked)` section) and `test_qt_app.py`
  (`TestPanelChat`, analogous to `TestPanelOutputs`/`TestPanelTimer`).
  Test depth (smoke-level vs. full worker-thread flows) still open.
- Intraday data in the Ollama chat context (`health_garmin.json` currently
  daily-aggregate only) — roadmap note added, explicitly deferred to the
  v1.9 `mcp_map.py` on-demand query model rather than a static second
  export file, to avoid worsening the context-window problem this session
  just addressed. See `ROADMAP.md`.

**Test result:** 631 / 265 / 453 / 145 / 46 / 15 — all green, ruff 0
errors, bandit 0 HIGH. `dep_map_delta.md` (Precondition Teil B): 1 NEU / 1
WEG / 0 GEKIPPT-Regression against the pre-narrowing baseline of this same
session (broad-exception fix, see above).

**Dependency review (post-release, 2026-08-11):**
- `garminconnect` 0.3.6 → 0.3.9: Breaking changes check performed (no code changed – purely an evaluation triggered by a `check_deps.py` notification).
  Result: low risk. Issue #386 (widget/MFA login strategy) fully resolved with versions 0.3.7+0.3.9. No impact on GLAs used endpoints. The `requirements.txt` file is intentionally unpinned – the update was performed outside the repository (`pip install --upgrade`).
  Details: `NOTES_token_log_observation.md`, commit 3b.

## v1.6.5.11 — Auto-size Rollout (Explorer + Heatmap)

Closes the rollout deferred in v1.6.5.10: the last two of eight dashboard
specialists now use `layouts/dash_autosize.py` instead of a fixed
`date_from → date_to` subtitle. Both needed a small adaptation rather than
a drop-in — their date data isn't a simple `{date: value}` dict like the
original six call sites.

**Changed modules:**
- `dashboards/explorer_garmin-context_html_dash.py` — new `garmin_dates`
  set (Garmin daily fields + sleep phases + sleep score feedback/qualifier,
  filtered to `v is not None`), fed to `compute_autosize_bounds()`/
  `autosize_note()`. Context fields excluded from the boundary, same
  rationale as `health-weather-pollen`/`sleep_recovery_context`. `build()`
  return shape unchanged.
- `dashboards/heatmap_garmin_html_dash.py` — new `_dates_with_data(metric)`
  helper: a metric's padded `dates` list (every requested day gets a row,
  see `_build_metric_matrix()`) filtered down to dates whose matrix row has
  at least one non-`None` value. Pooled (union) across all six metrics
  into `garmin_dates` before the bounds call. Subtitle base case also
  switched from the literal word `"to"` to `→`, matching the other
  seven specialists — incidental to the same line being rewritten, not a
  separate pass.

**What does not change:**
- `layouts/dash_autosize.py` — untouched, both new call sites use the
  existing `compute_autosize_bounds()`/`autosize_note()` signatures as-is.
- No specialist's public `build()` signature or return dict shape changed.
- `layouts/render/heatmap.py` / `layouts/render/explorer.py` — verified via
  DEPS-Scan that neither parses the `subtitle` string; both pass it through
  verbatim to `layout_html.build_header()`. Confirms the subtitle content
  change is safe.

**Known gap found, not fixed this session:** `overview_garmin_xls_dash.py`
builds its `all_dates` set without filtering `v is not None` — unlike the
other seven `dash_autosize` call sites. Since `field_get(resolution="daily")`
pads every requested day with an entry regardless of data presence,
`all_dates` there always equals the full requested range, so its auto-size
call never actually adjusts the boundary. Latent, harmless. See
`docs/REFERENCE_DASHBOARD.md` → `dash_autosize.py` → "Known gap".

**Test result:** 631 / 265 / 453 / 145 / 46 / 15 — all green (1555/1555 total,
`docs/METRICS.md`), ruff/bandit unchanged. `dep_map_delta.md` (Precondition
Teil B): 0 NEU / 0 WEG / 0 GEKIPPT-Regression against v1.6.5.10 baseline.
Netz-2 hash check (`NETZ2_DELTA_v16511_01.md`): all six core modules
unchanged — expected, this session never touched them.

## v1.6.5.10 — Auto-size Helper-Extract

Extracts the auto-size boundary logic — duplicated near-identically across
six dashboard specialists since v1.4.6 — into a shared `layouts/dash_autosize.py`
helper. Pure refactor for five of the six call sites; `health_garmin_html-json_dash.py`
additionally gets a latent bug fix found during the extraction (see below).
Rollout to the two specialists still without auto-size (`explorer_garmin-context_html_dash.py`,
`heatmap_garmin_html_dash.py`) deferred to a separate session — different
underlying data shape (matrix vs. flat series), not a drop-in of this helper.

**New modules:**
- `layouts/dash_autosize.py` — Leaf-Node (stdlib only), analogous to
  `layouts/reference_ranges.py`. Two functions, deliberately separate:
  `compute_autosize_bounds(dates, date_from, date_to)` — pure boundary
  calculation, identical across all six call sites, no text formatting.
  `autosize_note(bounds, date_from, date_to)` — optional formatting helper
  for the recurring `" · adjusted to available data (requested: X → Y)"`
  subtitle fragment. Called by specialists — never by plotters.

**Changed modules:**
- `dashboards/health_garmin-weather-pollen_html-xls_dash.py` — boundary
  calculation + subtitle assembly now via `dash_autosize`. No behaviour change.
- `dashboards/overview_garmin_xls_dash.py` — same.
- `dashboards/sleep_garmin_html-xls_dash.py` — same.
- `dashboards/sleep_recovery_context_dash.py` — same.
- `dashboards/timeseries_garmin_html-xls_dash.py` — same.
- `dashboards/health_garmin_html-json_dash.py` — same, plus bugfix:
  the previous subtitle fragment used `{adjusted_from}` without an
  `or date_from` fallback, unlike the other five specialists. When only
  the end of the range was clipped (`adjusted_to` set, `adjusted_from`
  still `None`), the subtitle rendered the literal text `requested: None →
  ...`. `autosize_note()` closes this — the fallback is now identical
  across all six specialists by construction, not by convention.
- `compiler/build_manifest.py` — `layouts/dash_autosize.py` added to
  `SHARED_SCRIPTS`.

**What does not change:**
- `explorer_garmin-context_html_dash.py`, `heatmap_garmin_html_dash.py` —
  still no auto-size, unchanged, deferred (see above).
- `custom_dash_builder.py` — not evaluated this session.
- No specialist's return dict shape or public `build()` signature changed.

**Test result:** 631 / 265 / 453 / 145 / 46 / 15 — all green, ruff 0 errors,
bandit 0 HIGH.

---

## v1.6.5.9 — Headless Login Hardening

Closes the deferred `skip_strategies`/retry-lock item from `v1.6.5.2`'s
token-lifecycle analysis — reframed after reading the actual
`garminconnect` source: headless callers (`garmin_collector.py`'s
subprocess and Daily Sync paths) never had an interactive MFA callback to
begin with, so the real risk was a doomed automatic SSO retry on every
subsequent run once an account requires MFA. Fixed with a token-log-based
marker instead of a generic failure counter, plus GUI-side MFA observation
and richer rejection-cause logging found along the way.

**Changed modules:**
- `garmin/garmin_security.py` — new `has_unresolved_mfa_block()`,
  read-side counterpart to `log_token_event()`. Fail-open: unreadable or
  malformed `garmin_token_log.json` → `False` (no block). Scans events
  newest-first; `blocked`/`mfa_required_no_callback` blocks further
  headless SSO until a `created`/`sso_login` event (necessarily
  interactive) appears after it. Deliberately not cleared by
  `clear_token()`/manual reset — a deleted token says nothing about
  whether the MFA problem itself is resolved.
- `garmin/garmin_api.py` — `login()`: new guard before Path 3, active
  only when `on_mfa_required is None` (covers both the headless Daily
  Sync path and the GUI's own background sync subprocess — neither has
  ever had a way to resolve MFA interactively, confirmed via DEPS scan of
  all real `login()` callers). New `_is_mfa_no_callback_error(e)` —
  detects garminconnect's exact `"MFA Required but no prompt_mfa
  mechanism supplied"` message (`client.py::resolve_mfa()`, raised only
  once every login strategy in the 5-strategy chain has required MFA)
  and logs `"blocked"/"mfa_required_no_callback"` instead of falling
  through to the generic failure path. Interactive callers
  (`on_mfa_required` set) now go through a `_logged_mfa_prompt()`
  wrapper that logs `"mfa"/"challenge_presented"` with the
  resolved/cancelled outcome (`solved="yes"|"no"`) in a single entry,
  try/finally so a crash inside the callback itself still gets logged.
  New `_cause_fields(e)` — extracts `e.__cause__` (Python exception
  chaining) for `log_token_event()`'s optional extra fields; applied to
  both existing Path-1 exception sites (`rate_limited`,
  `rejected_by_garmin`). Motivation: `garminconnect`'s
  `_load_profile_and_settings()` masks the real cause behind a fixed
  `"Failed to retrieve social profile"` string after three retries — all
  four historical `invalidated` entries in the token log carried this
  same uninformative detail regardless of the actual underlying failure.
- `tests/test_local.py` — 4 new checks for `has_unresolved_mfa_block()`
  (Section 7), new Section J (6 checks) for the two new pure
  `garmin_api.py` helpers — no live Garmin Connect credentials required
  for either.

**What does not change:**
- No existing function signature changed. `login()`'s callback contract
  (`on_key_required`/`on_token_expired`/`on_mfa_required`/`on_sso_required`)
  is unchanged.
- `garminconnect`'s own native `skip_strategies` attribute (found while
  reading `client.py` for this session) is a separate, unrelated
  mechanism — not used here, scoped to its own roadmap entry
  (`v1.6.6.1`) instead.

**Found but not fixed here:** `panel_timer.py`'s own connection test runs
with `caller="timer_connection_test"` — a seventh value missing from
`REFERENCE_GARMIN.md`'s previous six-value list. Pure doc gap, corrected
in the same documentation pass (see `REFERENCE_GARMIN.md`), not a code
change.

**Test result:** 631 / 265 / 453 / 145 / 46 / 15 — all green (baseline at
session start: 621 / 265 / 453 / 145 / 46 / 15), ruff 0 errors, bandit 0
HIGH.

---

## v1.6.5.8 — Netz 2: Fixtures + Tests, Sessionende-Fixes

Closes the last open item from the `v1.6.5.7` KONZEPT-Reihenfolge — Netz 2
(fixture-based headless functional tests), full scope (all six Class-I
actions from `BESTANDSAUFNAHME_schadensklassen.md`, not just the
Mirror-Container subset originally listed in `KONZEPT_fehlersichtbarkeit_v2.md`).
Diagnosis-first workflow throughout: a non-asserting `gla-netz2/` workshop
(external, not part of this repo) observed each error state against the
real core functions before any assertion was written — avoiding the
v1.6.3.1 failure mode where a test fixture itself was wrongly shaped and
never verified against real data.

**Four priorities diagnosed, two with full regression coverage:**

- **Priority 1 — Mirror-Container + Silo-Repair (#1/#3/#7):** Mirror-Import
  error states turned out already covered by `v1.6.5.7`'s Netz-3-Kandidat-1
  work (wrong password, missing file, junk file, tampered HMAC, unknown
  source) — only a version-mismatch gutfall check was missing, added.
  Silo-Repair's three remaining test gaps (`#1` backfill edge case,
  `#3`/`#7` replay path) closed with real fixtures derived from an actual
  archive file, not invented shapes.
- **Priority 2 — Source-/Steps-Backfill:** the GP-2 integrity gap assumed
  in the original Bestandsaufnahme did not exist — both functions already
  call `record_attempt()` per day (confirmed in `v1.6.5.7`'s own Netz-4
  correction). Actual remaining points: Steps-Backfill's `raw/`/`source/`
  silo-async state on a permanently failing `patch_source_field()` (now
  empirically confirmed, including that the candidate filter correctly
  excludes the day on the next run), and mid-loop abort atomicity for both
  functions (confirmed clean — no partial writes, no corrupted
  `quality_log.json`).
- **Priority 3 — Restore Data:** `restore_raw_days()` had no protection of
  its own against overwriting an already-current, high-quality file with
  an older backup — the only observed protection was an accidental
  side-effect of `write_day()` → `backup_raw()` timing, not a real
  mechanism. Diagnosed, then fixed (see below).
- **Priority 4 — Import Bulk Export:** the suspected `sys.executable`
  subprocess issue (same class as the `v1.6.5.7` trigger) does not apply —
  already fixed years earlier in `v1.3.0b` via delegated entry points.
  Actual finding: `run_import()`'s `ok`/`skipped`/`failed` counting did
  not reflect a day's actual quality outcome. Diagnosed, then fixed (see
  below).

**Three silent-failure fixes, found during diagnosis, closed at session
end:**

**F8 — `assess_quality_fields()` field-level parseability guard:**
- `garmin/quality/_assess.py` — the per-field `"high"` check for
  `heart_rates`, `stress`, `spo2`, `respiration`, `body_battery` required
  only a non-empty intraday array — a structurally malformed array (e.g. a
  flat list instead of `[ts,val]` pairs) still passed, silently degrading
  a derived value (e.g. `avg_bpm`) to `None` while keeping the label
  `"high"`. Now reuses `garmin_normalizer._parse_list_values()` to verify
  the array actually yields parseable values before labeling `"high"`; on
  failure the label falls through the existing tier chain instead of
  staying `"high"` on unusable data. `body_battery` checks whichever of
  its two possible raw-form sources actually holds data (verified against
  a real archived raw file, not assumed).
- `garmin/quality/_maint.py` — new `entry["field_downgrades"]` in
  `quality_log.json`, additive, carries a short per-field reason when a
  downgrade occurred; removed again on a clean re-assessment.
- Found but deliberately not fixed: `raw["body_battery"]`'s top-level
  fallback path (both in `_assess.py` and `garmin_normalizer.summarize()`)
  expects a shape real Garmin data never has — pre-existing, inert,
  independent of this fix.
- Deliberately not retroactive: days already labeled `"high"` under the
  old, incorrect check are not re-assessed by this fix.

**Fix 2 — `restore_raw_days()` own downgrade guard:**
- `garmin/garmin_backup.py` — reads `quality_log.json` directly (same
  pattern as `check_raw_integrity()`, no `garmin_quality` import, avoiding
  the circular import this module deliberately does not have) and skips a
  date into the new `skipped_already_current` return key if a raw file
  already exists for it and its logged quality is already `"high"`.
  Restore Data's original purpose — filling in a genuinely missing file —
  is unaffected; only `"standard"`/no-entry cases are left unblocked.
- `app/panel_archive.py` — `_do_restore()` surfaces the new category in
  its log line.

**Fix 3 — `run_import()` quality-failed counting:**
- `garmin/garmin_collector.py` — a day with `quality: "failed"`
  (deliberately not written, insufficient data) previously counted as
  `"ok"` in the return value, even though `quality_log.json` already
  recorded it correctly. Now counted in `failed`. `main()`'s delegated
  exit code for bulk-import mode follows this more honest count — a GDPR
  export with even one low-quality day now returns exit 1, even if the
  rest imported cleanly (confirmed acceptable, not decoupled).
- Found but deliberately not unified: two structurally identical error
  cases (a missing endpoint for one day) are handled inconsistently — one
  variant drops the day entirely, the other writes it with a gap. Left
  as-is, no unilateral behavior change.

**New/changed test files:**
- `tests/fixtures_netz2.py` — new, laufzeit-generierte Fixture-Generatoren
  für Netz 2, keine eingecheckten Fixture-Dateien (Staleness-Risiko,
  siehe v1.6.3.1). Erste Health-Pipeline-Bausteine, strukturell offen für
  spätere Andockung durch `v1.7.0.1` (FIT) und `v1.8` (Context/Output).
- `tests/test_local.py` — new checks across Sections C/E/E2/I for all four
  priorities plus the three fixes above.

**External tooling, not part of this repo:** `gla-netz2/` — non-asserting
diagnosis workshop, five `run_netz2_*.py` scenario scripts, reports under
`gla-netz2/output/`. `netz2_delta.py` (change-detection for the six Netz-2
core modules, analogous to `build_dep_map.py`'s delta feature) scoped and
deferred to its own session, to avoid growing this one further.

**Test result:** 621 / 265 / 453 / 145 / 46 / 15 — all green (baseline at
session start: 536 / 265 / 453 / 145 / 46 / 15), ruff 0 errors, bandit 0
HIGH.

---

## v1.6.5.7.1 — Token Log: valid Event + Mixed Serialization

Adds the previously missing silent success path to `garmin_token_log.json`
(Path 1 in `garmin_api.py::login()` — token still valid, no SSO needed),
switches serialization to a mixed format: `valid` events collapse to a
single compact line, while all other events (`created`/`invalidated`/
`blocked`) keep the existing multi-line `indent=2` format unchanged, and
adds a `caller` field identifying which of the six login entry points
(GUI Sync, Bulk Import, Daily Sync, Background Timer, GUI Test Connection,
Live Update) produced a given event. A pure observation-layer extension for
the open causality question from `ANALYSE_headless_mfa_login_2026-07-08.md`
— no effect on the login flow itself.

**Changed modules:**
- `garmin/garmin_api.py` — `login()` Path 1: new call
  `garmin_security.log_token_event("valid", "token_reused")` right before
  `return client`, after the successful probe (`get_user_summary()`).
- `garmin/garmin_security.py` — `log_token_event()`: new local
  `_format_event()` — serializes `valid` events compactly
  (`json.dumps(e, separators=(",", ":"))`), all other events still with
  `indent=2`, both forms assembled manually into one shared JSON array.
  New `caller` field, read directly from the `GARMIN_SESSION_LOG_PREFIX`
  ENV var (not `cfg.SESSION_LOG_PREFIX` — the latter is a module-level
  constant computed once at import time and would go stale in T3's shared
  process). Reuses the four values already set for that ENV elsewhere
  (`garmin`, `garmin_bulk`, `garmin_background`, `daily`) at no extra cost.
- `garmin/garmin_live_fetch.py` — `fetch_live()`: sets
  `GARMIN_SESSION_LOG_PREFIX = "live_update"` before its own `login()` call.
  New `import os` (previously unused in this module).
- `app/garmin_app_controller.py` — `check_connection()`'s worker: sets
  `GARMIN_SESSION_LOG_PREFIX = "test_connection"` alongside the existing
  ENV assignments, before its own `login()` call.
- `app/panel_timer.py` — `_timer_loop()`'s one-time connection test: sets
  `GARMIN_SESSION_LOG_PREFIX = "timer_connection_test"` alongside the
  existing ENV assignments, before its own `login()` call.

**Test result:** 536 / 265 / 453 / 145 / 46 / 15 — all green, ruff 0
errors, bandit 0 HIGH.

---

## v1.6.5.7 — T3.1 Silent-Failure Investigation (Netz 0/1/3/4 + Silo-Repair-Kern-Extraktion)

Trigger: `_on_silo_repair()`'s repair path #3 called
`subprocess.run([sys.executable, ...])` directly — in any frozen build,
`sys.executable` is the EXE itself, not a Python interpreter. Found while
tracing P1-07 (v1.6.5.5). Investigated via a three-net concept: Netz 1
(module loadability self-test), Netz 3 (error audibility for the four
highest-risk write paths), Netz 4 (crash-resilience for quality_log.json
writes), Netz 0 (static-analysis regression guards) — Netz 2
(fixture-based headless functional tests) split off as its own arc,
`v1.6.5.8`. Session 1's architecture decision: `silo_repair` gets a real
headless-callable core (`garmin_silo_repair.py`) rather than staying a
GUI-T2-only limitation.

**Changed modules — Netz 1 (Laufzeit-Selbsttest):**
- `garmin_app_standalone.py` — new `_run_self_test()`, called via
  `--self-test` before any GUI initialisation. Loads every module in
  `build_manifest.SHARED_SCRIPTS` directly from disk via
  `importlib.util.spec_from_file_location()` — the same technique already
  used by `dash_runner._load_specialist()`. Exercises the real runtime
  import machinery, not a parallel one. `_import_family_submodule()`
  handles the two coexisting import conventions for `app/`, `context/`,
  `maps/`, `dashboards/`, `layouts/` (flat vs. package-qualified for the
  six `panel_*.py` files and `dialogs.py`) — tries flat first, falls back
  to dotted, found via a real self-test run rather than assumed. `_out()`
  is a best-effort console print (never raises — `--windowed` builds may
  have no usable `sys.stdout`), independent of the actual pass/fail signal
  (`failures` list + return code).
- `compiler/build_all.py` — self-test wired into the build gate (Session 1
  Schritt 3).

**Changed modules — Netz 3 (Fehler-Hörbarkeit, vier Kandidaten):**
- **Kandidat 1 — Mirror-Import:** `garmin_import_mirror.py` — `run_import_mirror()`
  and `mirror()` gain an `error` field on hard-stop failures (unrecognised
  source, `unlock_meta()` failure, unreadable `mirror_meta.json`/quality_log)
  — absent when `ok=False` comes from per-item errors during processing
  instead, which are individually logged and counted. `garmin_mirror.py`
  — same `error` field when the mirror cannot start at all (missing
  source directory). `app/panel_archive.py` — dry-run failures show the
  actual cause instead of a generic "check log for details"; the live-run
  message now shows ✓/⚠/✗ depending on outcome instead of always ✓.
- **Kandidat 2 — Backup/Restore:** `garmin_backup.py` — three previously
  silent `except: pass`/bare-except handlers now log
  (`_consolidate_log_years`, the unreadable-raw-file branch in
  `check_raw_integrity`, `check_raw_backfill_needed`); `restore_raw_days()`
  gains an `errors: dict[str, str]` (date → reason) alongside the existing
  `failed` list; `check_raw_integrity()` gains an `error` field for when
  the check itself could not complete (e.g. unreadable quality_log), kept
  distinct from "checked, nothing missing". `app/garmin_app_controller.py`
  — `check_integrity()` passes the new `error` field through instead of
  swallowing every failure into empty lists. `app/panel_archive.py` — the
  startup integrity check logs a failed check explicitly instead of
  looking identical to a clean archive; the restore-data flow lists each
  failed date's reason (capped at 10, with a count for the rest).
- **Kandidat 3 — Security:** `garmin_security.py` — `log_token_event()`'s
  `version.py` import fallback now logs at debug; new
  `get_enc_key_status()` is the sole WCM-read implementation, returning
  `(key, None)` on success/genuine absence or `(None, error_detail)` on a
  WCM read failure — `get_enc_key()` becomes a thin wrapper kept for its
  five existing presence-only callers; `clear_token()` now returns `bool`
  instead of `None`. `app/panel_connection.py` — `_reset_token()` surfaces
  an incomplete `clear_token()` instead of always claiming success.
  `app/garmin_app_controller.py` — connection check distinguishes "key
  genuinely absent" from "WCM read failed", with the specific reason in
  the log line. `garmin_api.py` — a failed `store_enc_key()` or
  `save_token()` now logs a warning instead of silently proceeding as if
  the token were safely persisted.
- **Kandidat 4 — Writer:** `garmin_writer.py` — `read_summary()` now logs
  a missing-file case the same way `read_raw()` already did.
  `garmin_collector.py` — the schema-migration loop logs when a day is
  skipped for having no summary file at all, instead of silently
  continuing.

**Changed modules — Silo-Repair-Kern-Extraktion (KONZEPT-Schritt 5, Blocker):**
- `garmin/quality/_maint.py` — new `is_downgrade()`, the canonical
  downgrade-rank comparison, re-exported via `garmin_quality.py`. Replaces
  duplicated logic in `garmin_collector.py::_check_downgrade()` and
  `export/regenerate_raw.py`'s `_rank()`/`_existing_label()` pair — both
  now call the shared helper (sibling-sweep finding).
- `app/panel_archive.py` — repair path #3 (source without raw) rewritten
  in-process (`normalize()` → `summarize()` → `assess_quality()` →
  `write_day()` → `record_attempt()`), replacing the `subprocess.run([sys.
  executable, ...])` call that triggered this whole investigation. A
  missing `garmin_quality` import introduced during this rewrite was
  caught and fixed in the same session (F-823-style scan finding).
- **New module `garmin/garmin_silo_repair.py`** — `repair_silos(fresh:
  dict) -> dict`, headless-callable, Qt-free. Holds the four repair
  categories (#1/#3/#5/#7) that previously lived only as a Qt-bound
  closure inside `panel_archive.py::_on_silo_repair()`, with no entry
  point callable without a live `PanelArchive`/`QApplication` instance.
  This supersedes the v1.6.0.4.7 decision ("Repair stays in
  `panel_archive` and delegates to existing owners") — a deliberate
  architecture change, not an oversight; that decision predates the T3.1
  headless-callable-core requirement. `panel_archive.py::_do_repair()` now
  only formats the structured result for the GUI log.
- `compiler/build_manifest.py` — `garmin_silo_repair.py` added to
  `SHARED_SCRIPTS` and `SCRIPT_SIGNATURES_BASE`.

**Changed modules — Netz 4 (Umsetzung, GP-2-Muster + Steps-Backfill-Retry):**
- `garmin_collector.py::run_import()` and
  `garmin_import_mirror.py::run_import_mirror()` (both the container path
  and the deprecated folder fallback) now persist `quality_log.json` after
  every processed day (`skip_backup=True`), not only once after the whole
  batch — matching `main()`'s existing per-day pattern. A bulk import or
  mirror import aborted mid-run no longer leaves already-written raw
  files invisible to `quality_log.json`. `_run_source_backfill()` and
  `_run_steps_backfill()` already had this pattern via `record_attempt()`
  — confirmed by reading the current files, not assumed from the original
  KONZEPT Bestandsaufnahme, which had over-counted this as four affected
  functions instead of two.
- `garmin_collector.py::_run_steps_backfill()` — one automatic retry for a
  failed `patch_source_field()` call; logs at `error` level (not
  `warning`) if the retry also fails, since `source/` will not be
  auto-retried on a future run (the candidate filter checks `fields` from
  `raw/`, which is already correct after `write_day()`).

**Changed modules — Netz 0 (vier neue Regeln in `tests/test_static.py`):**
- SHARED_SCRIPTS-Manifest-Vollständigkeit, bidirektional: jeder gelistete
  Pfad existiert; jede `.py`-Datei in den vollständig erfassten Ordnern
  (`app`, `garmin`, `garmin/quality`, `context`, `maps`, `dashboards`,
  `layouts`, `layouts/render`, `export`) ist gelistet, mit einer
  Ausnahmeliste für bewusst nicht gebaute Dev-/Maintenance-Skripte
  (`export/backfill_source_backup.py`, `export/backfill_source_intraday.py`,
  `export/regenerate_summaries.py`, `garmin_app_screenshot.py`).
- AST-basierter Regressions-Wächter für stille `except: pass`-Handler in
  den vier Netz-3-Kandidatenmodulen, mit gemessener Baseline statt
  Nullforderung (5/0/0/2).
- Verbotene Importmuster: Leaf-Node-Invariante für `garmin_utils.py` und
  `garmin_validator.py` (mit dokumentierter Ausnahme `garmin_config` für
  Letzteres — steht in dessen eigenem Docstring); Lazy-Import-Pflicht für
  `garmin_config` in `garmin_security.py`.
- AST-basierter Regressions-Wächter für `spec_from_file_location`-Fundstellen
  in `SHARED_SCRIPTS`, Baseline 10 (alle mit berechnetem statt
  literalem Zielpfad — echter Manifest-Abgleich bereits über die erste
  Regel abgedeckt).

**Precondition-Fix (vor der Doku-Kette gefunden, nicht Teil der ursprünglichen
KONZEPT-Liste):**
- `garmin_silo_repair.py::repair_silos()` — Kategorie #3 hielt
  `QUALITY_LOCK` nur für den initialen Load, gab ihn danach frei und
  re-acquired ihn nur pro Tag für den jeweiligen `record_attempt()`-Save.
  Ein konkurrierender `quality_log`-Schreiber in diesem Fenster hätte
  seine Änderungen durch die veraltete In-Memory-Kopie dieser Schleife
  überschrieben bekommen — gefunden während der Architektur-Precondition,
  nicht während des ursprünglichen Bauauftrags. Jetzt ein durchgehender
  Lock-Hold für den gesamten Load-Modify-Save-Zyklus, wie überall sonst in
  der Pipeline (`main()`, `run_import()`, `_run_source_backfill()`,
  `_run_steps_backfill()`, sowie Kategorie #1 direkt daneben in derselben
  Datei).
- `template/build_dep_map/build_dep_map_config.py` /
  `build_dep_map.py` (GLA-NeedfulThings, nicht Teil dieses Repos) — neue
  `ACCEPTED_GEKIPPT`-Whitelist für zwei Fälle, in denen die
  Klassifikations-Heuristik (nur `raise`/Reraise gilt als „ok") ein
  bewusst gewähltes Muster — Fehler über strukturierten Rückgabewert statt
  Exception — fälschlich als Regression einstuft. Bleibt im Delta-Report
  sichtbar, zählt aber nicht mehr in die Blocker-Summe.

**Found but deliberately not fixed here:**
- Testlücken in `garmin_silo_repair.py` — #1 fehlt
  (`_backfill_quality_log()`s interner Kontrakt nicht gelesen), #3/#7
  fehlen (bräuchten eine `normalize()`-taugliche Rohdaten-Fixture).
  Kandidat für `v1.6.5.8` (Netz 2).
- `main()`'s Fetch-Loop: `record_attempt()` (löst bereits einen Backup pro
  Tag aus) gefolgt von einem expliziten
  `_save_quality_log(..., skip_backup=True)` sieht nach doppeltem Save pro
  Tag aus — nur vermerkt, nicht untersucht.
- `_run_steps_backfill()`s Retry deckt nur transiente
  `patch_source_field()`-Fehler ab. Eine dauerhafte Lösung (feldbasierte
  Candidate-Erkennung statt reiner `fields`-Prüfung) bräuchte
  `garmin_app_controller.py` — eigener Bauauftrag, nicht Teil dieser
  Session.
- P3-03-Verifikation (Dashboard-Tab + XLSX-Preview im T3.1-Build öffnen),
  `os.environ`-Mutation in Worker-Threads (Finding F5, 13 Stellen),
  `panel_archive.py::_clean_archive()` (toter Code), fehlender
  `layouts/render/heatmap.py`-Signatureintrag in `build_manifest.py`, und
  `scheduler/daily_update.py`'s `crash_handler.install()`-Adoption — alle
  ursprünglich für diese Session vorgesehen, nicht angefasst, laut NOTES
  weiterhin offen. Verschoben zu `v1.6.5.8`.

**Test result:** 536 / 265 / 453 / 145 / 46 / 15 — all green, ruff 0
errors, bandit 0 HIGH.

---

## v1.6.5.6 — Intraday Timestamp Timezone Bug

Intraday series timestamps were rendered in GMT/UTC instead of the recording
device's local time, across two independent code paths inside `garmin_map.py`.
Fixed by deriving the device's UTC offset from each day's own archived
GMT/Local timestamp metadata — no `zoneinfo`, no system clock — with
DST-transition days detected and flagged rather than silently mis-rendered.

**Changed modules:**
- `maps/garmin_map.py` — new `_OFFSET_SOURCE_SECTIONS`, `_parse_naive()`,
  `_section_offset()`, `_device_offset()`: derives the day's device UTC
  offset from the first available section's `startTimestampGMT/Local` +
  `endTimestampGMT/Local` pair (priority `heart_rates → stress →
  respiration → spo2`), and flags `dst_transition` when start-of-day and
  end-of-day offset differ. `_ts_to_iso()` and `_extract_series()` gained
  an `offset_hours` parameter (default `0.0`, backward compatible);
  timestamps stay naive (no offset suffix) — Plotly's `xaxis:
  {type:'date'}` would otherwise reapply the browser's own timezone and
  reintroduce the bug one layer up. `_read_intraday()` / `_read_live()`
  now compute the offset once per file and add `dst_transition: bool` to
  every `values` entry in the intraday/live response contract. Root
  cause: the five array-based series (`heart_rate_series`,
  `stress_series`, `spo2_series`, `body_battery_series`,
  `respiration_series`) never actually read `"ts_key": "startGMT"` (dead
  configuration — `ts_index` is set, so `_extract_series()`'s dict-branch
  was unreachable); `steps_series` used the dict-branch and inherited the
  same UTC bug through a different mechanism.
- `layouts/dash_layout.py` — new `TIME_BASIS_NOTE` constant +
  `get_time_basis_note()` getter, alongside `DISCLAIMER`/`FOOTER`.
- `layouts/dash_layout_html.py` — `build_header()` gained an optional
  `time_basis_note` parameter (default `None`, backward compatible);
  renders as an extra `<p class="time-basis">` line when provided. New
  `.time-basis` CSS rule.
- `layouts/render/heatmap.py`, `layouts/render/sleep.py`,
  `layouts/render/recovery_context.py` — pass
  `dash_layout.get_time_basis_note()` into `build_header()`.
- `layouts/render/live.py` — own dark-theme markup line for the same note
  text (this renderer never used `dash_layout_html.build_header()` — see
  module docstring), sourced from the same getter.
- `tests/test_dashboard.py` — 8 new checks: offset shift on a synthetic
  day with real GMT/Local metadata (epoch-ms and GMT-string paths both),
  `dst_transition` detection on 2026-03-29 (real EU spring-forward date)
  with the series still using the start-of-day offset, `dst_transition =
  False` fallback on a day with no offset metadata at all, and two
  `dst_transition`-key checks added to the Broker-Contract section.

**Found but deliberately not fixed here** (see `docs/NOTES_v1656.md` for
full detail):
- `context/context_api.py`'s hourly-to-daily aggregation was checked as
  part of the sibling-sweep — confirmed unaffected, both Open-Meteo and
  Brightsky requests specify localized timestamps at the API level
  (`timezone: "auto"` / `tz: "Europe/Berlin"`).
- `garmin_utils.py::parse_device_date()` uses the same UTC-epoch-to-string
  pattern via the deprecated (Python 3.12+) `datetime.utcfromtimestamp()`
  — a day-level sibling of this bug, out of this session's scope, carried
  to ROADMAP.
- Duplicate intraday chart code between `layouts/render/recovery_context.py`
  and `layouts/dash_plotter_html_complex.py` (M-2 pattern) — found during
  the sibling-sweep, unrelated to the bug itself.
- Timestamp-metadata field naming drift (`Z`-suffixed UTC strings vs.
  naive `datetime.now()`) across five write-time-stamping modules —
  cosmetic, carried to ROADMAP.

**Also in this session (out of original scope, approved ad hoc):**
`MAINTENANCE_CONTEXT.md`, `MAINTENANCE_DASHBOARD.md`, and the three
`MAINTENANCE_GLOBAL.md` sections for `test_local.py` /
`test_local_context.py` / `test_dashboard.py` no longer restate hardcoded
"Current count: N checks" numbers — brought in line with the convention
`MAINTENANCE_GARMIN.md` already used, after the count mismatch this
session's own doc updates produced (445 vs. 453) surfaced the duplication
risk directly. `docs/METRICS.md` is now the single stated source for these
three files too; `tools/doc_guard.py` required no change — it already
treats an absent count line as `no_count_claimed`, not drift.

**Test result:** 498 / 261 / 453 / 145 / 46 / 4 — all green, ruff 0
errors, bandit 0 HIGH.

---

## v1.6.5.5 — Hidden-Import Consolidation + Test + P1-07

Closes P3-02, P7-03, and (as a bonus, combined with P7-02) P7-01 from the
v1.6.5.2 standalone-parity audit (`docs/AUDIT_FINDINGS_standalone_parity_v1652.md`),
plus P1-07 in a deliberately narrow scope. Order was binding: consolidation
before test, since a test against a still-duplicated list would have tested
the wrong target.

**Changed modules:**
- `compiler/build_manifest.py` — new `HIDDEN_IMPORTS_COMMON` (19 entries,
  needed by the GUI build T2, Python required on target) and
  `HIDDEN_IMPORTS_T3_EXTRA` (10 entries, only needed by T3's full embed —
  `openpyxl.styles/chart/utils`, `cryptography` + three submodules,
  `requests`, `lxml` + `lxml.etree`). Deliberately not a single merged
  list: a fresh diff showed `build.py`'s 19 entries are already a full
  subset of `build_standalone.py`'s current 29 — merging them would give
  T2 ten unverified hidden-imports it has never needed, an unrelated
  behaviour change outside this session's scope. Also new: `embed_dest()`
  (see below) — new `SHARED_SCRIPTS` entry `export/regenerate_raw.py`
  (P1-07, see below).
- `compiler/build.py` — the 19 literal `--hidden-import` pairs in
  `build_exe()`'s `cmd` list replaced by a loop over
  `manifest.HIDDEN_IMPORTS_COMMON`. Identical resulting PyInstaller
  command.
- `compiler/build_standalone.py` — the 29-entry literal `hidden` list in
  `build_exe()` replaced by `manifest.HIDDEN_IMPORTS_COMMON +
  manifest.HIDDEN_IMPORTS_T3_EXTRA`. New function `embed_dest(subfolder)`
  — single source of truth for the `--add-data` destination path under
  `scripts/`, used both by `build_exe()` itself (for `EMBEDDED_SCRIPTS`
  and `REQUIRED_DATA_FILES`) and imported directly by
  `tests/test_build_output.py` §8 (P7-02) instead of being reconstructed
  there as a private, drift-prone copy.
- `tests/test_build_output.py` — §1: seven new checks guarding
  `HIDDEN_IMPORTS_COMMON`/`_T3_EXTRA` against silent drift (not empty, no
  internal duplicates, no overlap between the two lists, and the four
  known lazy deps — `curl_cffi`, `curl_cffi.requests`, `ua_generator`,
  `openpyxl.cell._writer` — explicitly present in `HIDDEN_IMPORTS_COMMON`).
  Closes P7-03: previously no test asserted anything about the
  hidden-import lists at all. §8: now imports `embed_dest` from
  `build_standalone` instead of reconstructing the destination logic
  locally (P7-02); the `REQUIRED_DATA_FILES` check that used to be a bare
  `check(..., True)` tautology (P7-01) now asserts the real computed
  destination equals the expected `scripts/{subdir}` path. P7-01 could not
  be fixed independently of P7-02 — `REQUIRED_DATA_FILES`'s destination
  has no non-trivial transform of its own to test against; the file's
  existence is already verified in §2, so the only meaningful fix was
  testing against the real function.
- `compiler/build_manifest.py` — P1-07: `export/regenerate_raw.py` added
  to `SHARED_SCRIPTS`. It is called via `subprocess` from
  `app/panel_archive.py::_on_silo_repair()` but was entirely missing from
  the manifest, so T2's `prepare_scripts_dir()` never copied it to
  `scripts/export/` — Silo-Repair finding #3 (source without raw) would
  fail against a built T2 EXE. Verified via a real `build_all.py` run:
  `scripts/export/regenerate_raw.py` now present in the T2 `scripts/`
  folder and ZIP, and embedded in T3.

**Found but deliberately not fixed here:**
- While tracing P1-07, `_on_silo_repair()`'s repair path was found to use
  `subprocess.run([sys.executable, str(regen_script), ...])` directly,
  bypassing the established `_find_python()` pattern `garmin_app.py` uses
  elsewhere for exactly this reason. In a frozen build, `sys.executable`
  is the EXE itself, not a Python interpreter — the call cannot work as
  written in either T2 or T3. Worse for T3: `garmin_app_standalone.py` has
  no subprocess execution model at all (`_run_module()` uses `importlib`
  in-process) — this is the concrete architecture gap already flagged as
  "`silo_repair` has no headless-callable core" for the T3.1
  silent-failure investigation. Fixing it here would have pre-empted that
  investigation's own Netz 1–3 work without using it; fed into that
  investigation instead, not fixed in this session.
- P7-01/P7-02 optional split (per the session prompt) — done together, see
  above; treated as one combined change rather than two independent ones.

**Test result:** 498 / 261 / 445 / 4 — all green, ruff 0 errors, bandit 0
HIGH. `test_build_output.py`: 679 / 679 after a full `build_all.py` run
(T2 + T3, both verified). `test_app_logic.py`: 145 / 145.

---

## v1.6.5.4 — Frozen-Path Centralization

Closes P1-01, P1-02, P1-04 from the v1.6.5.2 standalone-parity audit
(`docs/AUDIT_FINDINGS_standalone_parity_v1652.md`), plus a fifth,
previously unlisted finding (P1-05) that surfaced while re-reading
`_run_live_fetch()` for this session. Five deliveries, each independently
verified — the isolated bug fix (P1-05) shipped before the six-site
sweep, so the new helper had a real proof point before being applied
everywhere else.

**New modules:**
- `frozen_paths.py` — new Leaf-Node in `src/`, alongside `crash_handler.py`
  and `qwebengine_hardening.py`. Three deliberately separate functions:
  `scripts_root()` (seiteneffektfrei, canonical T2/T3 distinguisher —
  checks `dash_runner.py` under `scripts/dashboards/`, not just `scripts/`
  itself, resolving the P1-02 doc-drift against `MAINTENANCE_GLOBAL.md`),
  `add_to_path(root, *subs)` (explicit `sys.path` mutation, kept separate
  since one call site needs the root without any path insertion),
  `doc_path(filename)` (mirrors `compiler/build.py::prepare_scripts_dir()`'s
  three-step search chain: repo root → `src/docs/` → `src/scheduler/`).

**Changed modules:**
- `compiler/build_manifest.py` — `frozen_paths.py` added to `SHARED_SCRIPTS`
  and `SCRIPT_SIGNATURES_BASE`.
- `app/panel_outputs.py` — P1-05: `_run_live_fetch()` had no frozen branch
  at all (`root = Path(__file__).parent.parent` unconditionally) — broke
  silently in T3 (`ℹ Live Tracking update skipped: ...`). Verified broken,
  then fixed via `frozen_paths.scripts_root()` in an actual T3 build (log
  now shows `✓ Live Tracking updated`) before touching any other call site.
  P1-01/P1-02: all six copies of the non-centralized 3-way root branch
  (Context-Sync, Create Reports, Encrypted Export, Custom-Dashboard-Encrypt,
  Custom-Dashboard-Encrypted-ad-hoc, All-Dashboards) replaced with
  `frozen_paths.scripts_root()` + `frozen_paths.add_to_path()`. Three
  different loop-variable names (`s`/`sp`/`_s`) across the copies — itself
  evidence of the drift P1-01 described — removed along with the
  duplication. One site (`_run_custom_dashboard_encrypted`) never added to
  `sys.path` in the original; that difference is preserved, not
  harmonized. P1-04: README-link lookup (bug fix — dev-mode fallback used
  `Path(__file__).parent / "docs"`, resolving to `src/app/docs/` instead of
  `src/docs/`; link was silently dead in T1) and Task-Scheduler-XML
  template lookup both replaced with `frozen_paths.doc_path()`. A follow-up
  correction restored a locally-scoped `_exe_dir` variable inside
  `_create_task_scheduler_xml()` that is still used by `_default_path()`
  for T2/T3 entry-point defaults — unrelated to the doc lookup, missed on
  first read of the function.
- `app/panel_home.py` — P1-04: `_home_docs_dialog._open()`'s two-way
  branch (no fallback chain) replaced with `frozen_paths.doc_path()` —
  gains the same three-step chain as the other two sites. Was previously
  the only hard frozen-branch without a candidate list (audit note).
  `import sys` removed (dead after the replacement).
- `docs/AUDIT_FINDINGS_standalone_parity_v1652.md` — P1-01, P1-02, P1-04,
  P1-05 marked resolved.

**What does not change:**
- `garmin_app.py` / `garmin_app_standalone.py` — their own `script_dir()`/
  `script_path()` helpers are a different root concept (point at
  `garmin/` in dev mode, not the project root) and were deliberately left
  untouched — no scope creep onto functioning code.
- `dashboards/dash_runner.py::_load_plotters()` and
  `layouts/dash_plotter_html_complex.py` — both use `__file__`-relative
  resolution within their own package boundary, a structurally different
  and already-safe case. Reviewed, not touched.
- `scheduler/daily_update.py::_setup_paths()` — reviewed as a sibling,
  left as its own, already-consistent implementation.

**Test result:** 1399 / 1399 — all green (498 + 261 + 445 + 145 + 46 + 4),
test_build_output 665 / 665, ruff 0 errors, bandit 0 HIGH.

---

## v1.6.5.3 — Standalone Parity: Quick Fixes

Four independent, low-risk fixes from the v1.6.5.2 standalone-parity audit
(`docs/AUDIT_FINDINGS_standalone_parity_v1652.md`), each confined to its own
file. No shared scope between them — each shipped as its own anchor and
verified independently.

**Changed modules:**
- `compiler/build_standalone.py` — four hidden-import entries missing
  against `build.py` (T2) added to the `hidden` list: `curl_cffi`,
  `curl_cffi.requests`, `ua_generator` (garminconnect transport, lazy
  imported by the library itself), `openpyxl.cell._writer` (Excel write
  internals). Build-breaking in the sense that `ImportError` on these four
  only surfaces at runtime — on the first real API call or the first `.xlsx`
  export — never in the PyInstaller build log. Verified via a real T3 build
  with an actual Garmin login/sync and four Excel-format dashboard exports;
  both succeeded.
- `compiler/build_manifest.py` — five package `__init__.py` files were
  present on disk but missing from `SHARED_SCRIPTS`
  (`context/`, `dashboards/`, `garmin/`, `layouts/`, `maps/` — only
  `app/__init__.py`, `garmin/quality/__init__.py`, and
  `layouts/render/__init__.py` were listed). All eight are code-free;
  decision was to list all eight rather than leave the omission
  undocumented, since `build_manifest.py` is the single source of truth for
  script lists. `SCRIPTS`, `EMBEDDED_SCRIPTS`, `ALL_SCRIPTS` update
  automatically (all three are derived from `SHARED_SCRIPTS`).
- `garmin_app_base.py` — removed `_find_script()`, dead code confirmed via a
  project-wide reference scan (exactly one match: the definition itself, no
  callers). Removing it left `import sys` unused (`sys.executable` was its
  only use in the file) — removed in the same fix, caught by the
  `test_static.py` ruff gate before the build proceeded.
- `docs/MAINTENANCE_GLOBAL.md` — documented that `daily_update.py`
  intentionally has no equivalent to the GUI Timer's maintenance modes
  (`repair`, `quality`, `fill`, `source_backfill`, `steps_backfill`,
  `bulk_recheck`, `check_integrity`). Same reasoning already applied to
  excluding `_run_live_fetch()` from headless (v1.6.5): these are
  interventions on the archive that benefit from someone watching and able
  to abort.

**Not in scope (deferred):**
- Frozen-path centralization (P1-01, P1-02, P1-04) — v1.6.5.4.
- Hidden-import consolidation + tests (P3-02, P7-01–03) — v1.6.5.5.
- `garmin_map.py` / `startGMT` timezone bug — v1.6.5.6.
- New finding surfaced during T3 verification: `dash_runner.py` path
  resolution fails in the frozen Standalone EXE (`_internal/dashboards/
  dash_runner.py` not found, Live Tracking update silently skipped) — same
  category as the deferred frozen-path work, logged in
  `docs/AUDIT_FINDINGS_standalone_parity_v1652.md` for v1.6.5.4, not fixed
  here.

**Test result:** 1399 / 1399 — all green (498 + 261 + 445 + 145 + 46 + 4),
test_build_output 656 / 656, ruff 0 errors, bandit 0 HIGH.

## v1.6.5.2 — Token Lifecycle Log

Observation-only addition, triggered by an unresolved MFA login failure in the
headless path (analysis: `ANALYSE_headless_mfa_login_2026-07-08.md`). Before
deciding whether to throttle the login cascade, actual token lifetime needed
to be measurable instead of guessed. No existing behaviour changes — four new
log calls at already-existing call sites, one new observation-only file.

**Changed modules:**
- `garmin/garmin_security.py` — new function `log_token_event(event, trigger,
  **extra)`, sole write authority for the new `garmin_token_log.json` (in
  `LOG_DIR`). Best-effort, catches all exceptions internally — a logging
  failure must never affect the login flow. Records only metadata (timestamp,
  event/trigger type, `app_version`, exception type name, truncated detail
  string) — no credentials, no token content. `save_token()` calls it on
  success (`"created"`, `"sso_login"`).
- `garmin/garmin_api.py` — `login()`: three new call sites. Path 1 rate-limit
  branch logs `"blocked"`/`"rate_limited"` (token is deliberately *not*
  deleted there, kept separate from `"invalidated"` to avoid skewing
  lifetime analysis). Path 1 genuine rejection logs `"invalidated"`/
  `"rejected_by_garmin"`. Path 3b (encryption key missing from WCM) logs
  `"invalidated"`/`"enc_key_missing_wcm"`.
- `app/panel_connection.py` — `_reset_token()` logs `"invalidated"`/
  `"manual_reset"`.

**What does not change:**
- No existing function signature or return value changed.
- No new dependency, no `build_manifest.py` entry needed — no new module,
  only additions inside three already-listed files.
- `skip_strategies` / retry-lock on the login cascade — considered during
  this session's analysis, deliberately deferred, not implemented here (see
  `ANALYSE_headless_mfa_login_2026-07-08.md`, Section 6).

**Test result:** 1399 / 1399 — all green (498 + 261 + 445 + 145 + 46 + 4),
ruff 0 errors, bandit 0 HIGH.

## v1.6.5.1 — Live Tracking Follow-ups

Three follow-ups to the v1.6.5 Live Tracking Dashboard, all confined to
`garmin_live_fetch.py` and `panel_outputs.py`. Live-fetch connection-status
indicators — the app-wide Token/Login/API Access/Data dots didn't react at
all when triggered via `fetch_live()` (only via the Daily Sync path).

**Changed modules:**
- `garmin/garmin_live_fetch.py` — new optional `state_cb(key, state)`
  parameter on `fetch_live()`, default no-op (backward compatible). Fires
  token/login right after login succeeds or fails. Fires api/data via a
  lightweight probe (`client.get_user_profile()` / `client.get_stats(today)`)
  immediately after login — same probe pattern as
  `garmin_app_controller.check_connection()` — instead of waiting for the
  full ~30-60s, 8-endpoint fetch to complete. Probe result is independent of
  the endpoint loop's own `failed_endpoints` tracking.
- `app/panel_outputs.py` — `_run_live_fetch()` wires `state_cb` into the
  same `self._app._dispatch(...)` pattern already established in
  `panel_timer.py` for background-thread → GUI updates. No new dispatch
  mechanism introduced.

**Test result:** 1399 / 1399 — all green (498 + 261 + 445 + 145 + 46 + 4).

## v1.6.5 — Live Tracking Dashboard

Adds an always-current snapshot dashboard — today's intraday progression
(Body Battery, Heart Rate, Steps, Stress) plus last night's sleep summary,
refreshed automatically after every GUI Sync Garmin and on demand via a new
"Update Live" button. Introduces a new, lightweight live-fetch path
alongside the existing daily archive pipeline — deliberately separate, no
shared file access, no shared write authority.

**New modules:**
- `garmin/garmin_live_fetch.py` — Worker, sole write authority over
  `garmin_data/live/live.json`. Fetches sleep + HRV + all six intraday
  endpoints for the current calendar day via the existing `garmin_api`
  (reused login/api_call, no second auth path, no own 429 handling).
  Single-file snapshot, no history, overwritten on every fetch. Optional
  `progress` callback for GUI-visible fetch progress (deliberately not
  named `log` — the module already has a `log = logging.getLogger(...)`
  a same-named parameter would shadow).
- `dashboards/live_tracking_html_dash.py` — Specialist. Fetches exclusively
  via `field_map.get(..., resolution="live")`. Precedence rule for the
  sleep block: a single representative field (`sleep_score`) decides the
  source — falls back to the full archive block if live is unavailable,
  never mixes live and archive data for the same night. Steps summed as a
  cumulative counter, not read as a single intraday point.
- `layouts/render/live.py` — Render module for the new `"live"` layout key.
  Deliberately diverges from the shared renderer pattern: dark theme
  matching the app's own palette (not the shared light-theme dashboard
  CSS), no Plotly (inline SVG sparklines — four small charts don't justify
  the full bundle), self-built header/disclaimer/footer markup (disclaimer
  text still sourced from `dash_layout.get_disclaimer()`, only its wrapper
  markup is local).

**Changed modules:**
- `garmin/garmin_config.py` — `LIVE_DIR` / `LIVE_FILE` path constants,
  analogous to the existing `SOURCE_DIR` pattern.
- `maps/garmin_map.py` — new `resolution="live"` value, bypasses the
  daily/intraday fallback logic entirely (analogous to the existing
  `raw_pct` bypass). Three new internal descriptor types: `"live"`
  (intraday series, six fields), `"live_pct"` (percentage math against the
  live snapshot, four sleep-phase fields), `"live_nested"` (dotted-path
  lookup with an optional fallback chain and optional divisor, five
  fields: `hrv_last_night`, `sleep_score`, `sleep_score_feedback`,
  `sleep_score_qualifier`, `sleep_duration`). Missing `live.json` or
  missing field → `fallback=True`, empty values, never an exception.
- `layouts/dash_plotter_html_complex.py` — one `_REGISTRY` entry for the
  new `"live"` layout key, same pattern as the Heatmap dashboard. No
  change to existing dispatch logic.
- `app/panel_outputs.py` — `_run_collector()`'s `_internal_done()` now
  fires `_run_live_fetch()` after every GUI Sync Garmin (headless
  `daily_update.py` deliberately excluded — a headless run has no one
  watching a "live" view). New method `_run_live_fetch()`: background
  thread, fetches, builds only the Live Tracking specialist via the
  regular `dash_runner.scan()`/`build()` path, then auto-loads it into the
  dashboard viewer. Fire-and-forget — any failure is logged and swallowed,
  never affects the rest of the sync chain.
- `app/panel_home.py` — new "Update Live" button, next to "Daily Sync".
  Handler calls the same `panel_outputs._run_live_fetch()` used by the
  automatic sync hook — no separate fetch/build logic.
- `tests/test_local.py` — new Section H: `garmin_live_fetch.py` coverage
  (`_ENDPOINTS` structure, fetch success/partial-failure/login paths,
  `_write_live()`, `progress` callback). +29 checks (469 → 498).
- `tests/test_dashboard.py` — Section 15 extended (`garmin_map`'s new
  live-route descriptor types, including the HRV fallback chain and
  missing-file behaviour) and new Section 15b (`layouts/render/live.py` —
  structure, formatting, archive-fallback note, error handling). +36
  checks (409 → 445).
- `version.py` — `APP_VERSION` bumped to `1.6.5`.

**What does not change:**
- No archive silo touched — `raw/`, `summary/`, `source/` untouched by the
  live-fetch path.
- `daily_update.py` / headless T3.2 path — completely untouched, no live
  fetch triggered there.
- `field_map.py` — untouched. Pure passthrough already supported the new
  `resolution="live"` value without modification.

**Known follow-ups (see NOTES_v1_6_5.md):**
- Live Tracking currently also appears in the manual "Create Reports"
  dialog (auto-discovery doesn't yet exclude it) — a dedicated trigger was
  the design intent.
- Connection-status indicators (Token/Login/API Access/Data) don't react
  to the in-process live fetch — deferred to v1.6.5.1.
- `fetch_live(client=None)` in the GUI path triggers a second, independent
  login shortly after the Sync Garmin subprocess's own login (subprocess
  architecture prevents client reuse) — structurally the same concern as
  the open T3.2 MFA-cascade investigation, not resolved here.

**Test result:** 498 / 261 / 445 / 145 / 46 / 4 — all green, ruff 0 errors,
bandit 0 HIGH

---

## v1.6.4.2 — Settings Cleanup & Update Notice

Two small, self-contained fixes — no new feature.

**Changed modules:**
- `export/backfill_source_backup.py` — `sys.path` extended to include `app/`; `SETTINGS_FILE` is now imported from `garmin_app_settings` instead of being independently hardcoded (`Path.home() / ".garmin_archive_settings.json"`). Finding from the v1.6.4 session's DEPS scan (`settings_persistence_pattern`). Behavior identical, just a single source of truth for the path now.
- `garmin_app_base.py` — `_check_version()`: now additionally reads the `name` field from the GitHub Release API response (`title = data.get("name", "").strip() or latest`, falling back to `tag_name`). `_show_update_popup()` gets a new `title` parameter and displays the full release title (e.g. "v1.6.4 — Custom Dashboard Builder") instead of just the version number. Comparison logic unchanged — still compares against `tag_name`. `scheduler/daily_update.py`'s standalone, headless `_check_version()` copy is deliberately left untouched (no popup there).
- `version.py` — `APP_VERSION` bumped to 1.6.4.2.

**What does not change:**
- No pipeline touched — both changes live in the App/Script layer
- `garmin_config`, `garmin_backup_source`, `daily_update.py` — unchanged
- No new field, no new constant needed in `REFERENCE_GLOBAL.md`

**Test result:** 469 / 261 / 409 / 145 / 46 / 4 — all green, ruff 0 errors, bandit 0 HIGH

---

## v1.6.4.1 — Broker Layer Reference

Consolidates the Broker Layer's outward-facing API contract into its own
reference file. Documentation-only change — no code touched.

**New file:**
- `docs/REFERENCE_BROKER.md` — single reference for `field_map.get()` and
  `context_map.get()`: signatures, request/response contract, error
  behaviour, broker overview table. Field-level internal mappings stay in
  `REFERENCE_GARMIN.md` / `REFERENCE_CONTEXT.md` — referenced, not
  duplicated. Includes a names-only field index across all five registered
  sources (garmin/weather/pollen/brightsky/airquality) as a quick lookup —
  not the source of truth, `list_fields()` remains authoritative. Notes the
  `wind_speed_max` naming collision between `weather` and `brightsky`
  (independently defined, different internal keys). Placeholder section for
  `fit_map` (v1.7) and `mcp_map` (v1.9).

**Changed files:**
- `REFERENCE_DASHBOARD.md` — "Broker interface" section replaced with a
  pointer to `REFERENCE_BROKER.md`. Plotter interface section unchanged.
- `REFERENCE_GARMIN.md` — header note added, pointing to
  `REFERENCE_BROKER.md` for the broker contract.
- `REFERENCE_CONTEXT.md` — same header note added.
- `MAINTENANCE_DASHBOARD.md` — header corrected: interface reference split
  between `REFERENCE_DASHBOARD.md` (specialist/plotter) and
  `REFERENCE_BROKER.md` (broker contract).
- `REFERENCE_GLOBAL.md` — `REFERENCE_BROKER.md` added to the documentation
  file list.
- `version.py` — `APP_VERSION` bumped to `1.6.4.1`.

**What does not change:**
- No code touched — `field_map.py`, `context_map.py`, and all `*_map.py`
  modules are untouched.
- No test suite impact — documentation-only change.

---

## v1.6.4 — Custom Dashboard Builder

A dialog in `panel_outputs.py` that replaces the fixed specialist list with
free field selection. The user picks Garmin and Context daily fields, sets a
date range and output format, and the app assembles and renders the result
directly — no specialist file is written to disk. Presets let a chosen field
selection be saved, reloaded, or deleted by name. An "Encrypt" option reuses
the existing password/AES-256 flow for the HTML output.

Confirmed during analysis: `dash_runner.build()` requires no changes — it
only needs an object with `.META`, `.build()`, and `.__name__`, satisfied by
an in-memory `types.ModuleType`. The file-based assumptions found in
`dash_runner.scan()` / `_load_specialist()` only apply to the auto-discovery
checkbox popup ("Create Reports"), which the Custom Dashboard Builder never
goes through.

**New modules:**
- `dashboards/custom_dash_builder.py` — Builds an ad-hoc, in-memory
  specialist from a user field selection. Deliberately not named `*_dash.py`
  so `dash_runner.scan()`'s glob never picks it up as a real specialist.
  `list_available_fields()` mirrors the Explorer specialist's Daily-field
  enumeration (local copy of its exclusion set, by design — specialists are
  standalone, no cross-specialist imports). Output shape matches the
  existing `health_garmin-weather-pollen_html-xls_dash` contract
  (`"fields"` list with `"days"`) — renders via the existing
  `dash_plotter_html_mobile` and `dash_plotter_excel`, no new plotter, no
  new `dash_plotter_html_complex` layout key.
- `app/garmin_dashboard_presets.py` — Sole Owner of the Custom Dashboard
  preset file (`~/.garmin_dashboard_presets.json`), mirroring the
  persistence pattern in `garmin_app_settings.py`. `load_presets()` /
  `save_preset()` / `delete_preset()`. Preset schema includes `"encrypt"`
  (bool) — the password itself is never persisted, only the on/off
  preference.

**Changed modules:**
- `app/panel_outputs.py` — New "🎛 Custom Dashboard" button in the Export
  section. New `_open_custom_dashboard_popup()`: field picker (Garmin +
  Context), date range (fixed or relative "days back"), format checkboxes
  (HTML / Excel), preset load/save/delete. `_run_dashboards()` extended with
  optional `date_from`/`date_to` parameters (default `None` → unchanged
  behaviour, falls back to Settings) so the Custom Dashboard can use its own
  date range without touching the existing Create Reports call site. New
  `_run_custom_dashboard_encrypted()` — a structural copy of
  `_run_encrypted_dashboards()`, applied to the ad-hoc module and the
  dialog's own date range instead of a full specialist scan and the global
  Settings range; `_run_encrypted_dashboards()` itself is untouched. The
  "Encrypt" checkbox disables and clears "Excel" while active — the app has
  no Excel encryption anywhere, made explicit here rather than silently
  dropped later.
- `compiler/build_manifest.py` — both new modules added to `SHARED_SCRIPTS`
  and `SCRIPT_SIGNATURES_BASE`.

**What does not change:**
- `dash_runner.py`, `dash_plotter_html_mobile.py`, `dash_plotter_excel.py`,
  `dash_plotter_html_complex.py` — no changes needed
- Existing specialists and the Create Reports flow — unaffected
- `_run_encrypted_dashboards()` — unaffected, left as-is

**Test result:** 469 / 261 / 409 / 145 / 46 / 4 — all green, ruff 0 errors,
bandit 0 HIGH

---

## v1.6.3.1 — Heatmap Dashboard + spo2/respiration Fix + Mirror Password Mode

Ships the Heatmap dashboard specialist deferred from v1.6.3, and uncovers two
independent, pre-existing bugs along the way — both found only because the
new SpO2/Respiration panels stayed empty instead of showing data, reaching
well beyond the heatmap itself.

**New modules:**
- `dashboards/heatmap_garmin_html_dash.py` — Specialist. Pivots six intraday
  fields (Heart Rate, Steps, Stress, Body Battery, SpO2, Respiration) into
  date × hourly-bin matrices. Aggregation: mean for continuous metrics, sum
  for Steps (a count metric). Pivot logic deliberately lives in the
  specialist, not the renderer — it's a data transformation, not a rendering
  decision, consistent with the existing sleep-phase-percentage pattern.
- `layouts/render/heatmap.py` — Renderer. One Plotly heatmap panel per
  metric, tab navigation (analogous to Recovery Context). Colorscales:
  HR = `RdYlBu` (reversed), Steps = `Viridis`, Body Battery = `RdYlGn` —
  library scales. Stress/SpO2/Respiration = custom scales derived from each
  metric's own brand color in `dash_layout.METRIC_META`, for consistency
  with the rest of the app rather than generic library colors for metrics
  that already have a fixed color everywhere else.

**Changed modules:**
- `layouts/dash_plotter_html_complex.py` — one entry `"heatmap"` in
  `_REGISTRY`. The Render Registry pattern (v1.6.0.5) worked exactly as
  designed — no `if/elif` edit needed.
- `layouts/dash_layout.py` — `METRIC_META` entry for `steps_series` added
  (was missing entirely, even though the field has existed since v1.6.3).
- `compiler/build_manifest.py` — two new entries in `SHARED_SCRIPTS`.
- `tests/test_dashboard.py` — new Section 18 (META, `build()` structure,
  hourly aggregation, HTML render, ValueError guard).

**Bug found #1 — `maps/garmin_map.py`: `spo2_series`/`respiration_series`
have been returning empty data for every consumer, for an unknown amount of
time:**
The real Garmin raw data (`spO2HourlyAverages`, `respirationValuesArray`) is
a list of `[epoch_ms, value]` pairs — exactly like `heartRateValues`/
`stressValuesArray`. `_FIELD_MAP` expected a dict structure for both fields
instead (`ts_index`/`val_index` = `None`). Every item fell through both
extraction branches in `_extract_series()` and hit `else: continue` — the
series was empty for every day, for every existing consumer
(`timeseries_garmin`, `explorer_garmin-context`, `sleep_recovery_context`),
not just the new heatmap. Went unnoticed because the test fixtures in
`test_dashboard.py` were themselves built dict-shaped — they validated the
wrong assumption against itself. No data loss: `raw/` stores the API
response unmodified, this was a pure read-path bug in the broker.
- `maps/garmin_map.py` — `ts_index`/`val_index` changed from `None` to
  `0`/`1` for both fields, matching the already-correct pattern used by
  `heart_rate_series`/`stress_series`/`body_battery_series`.
- `tests/test_dashboard.py` — fixtures switched to the real list-pair
  structure.

**Bug found #2 — `garmin/quality/_assess.py`: wrong key name for
respiration quality assessment:**
Caught incidentally by the DEPS scan for bug #1. `assess_quality_fields()`
reads `resp.get("respirationValues")` — a key that doesn't exist anywhere
(the real key is `respirationValuesArray`). `resp_values` is therefore
always `None`, so the respiration field-level label can never become
`"high"`. Independent of bug #1 (different module, different failure mode —
a key-name typo, not a structural misassumption). Only affects the
field-level quality label, does not feed into `assess_quality()`'s
top-level label (precedent: SpO2/Body Battery/Respiration/Steps) — no
downgrade risk, but a wrong diagnosis nonetheless.
- `garmin/quality/_assess.py` — key corrected.
- `tests/test_local.py` — the `raw_fields_high` fixture had no
  `respiration` entry at all; added, including a new check.

**Bug found #3 — `app/dialogs.py`: Mirror Import shows a meaningless
confirm-password field:**
`_on_import_mirror()` used the same `PasswordConfirmDialog` (password +
confirm) as `_on_mirror()` (export). But import enters an already-existing
password — `unlock_meta()` verifies it regardless, so a confirm field
serves no purpose.
- `app/dialogs.py` — `PasswordConfirmDialog` gains `mode: str = "setup"`
  (default preserves existing behavior for export + Encrypted Dashboards).
  `mode="unlock"` hides the confirm field and the match check. Pattern
  borrowed from `panel_connection.py`'s encryption-key dialog, which
  already does this.
- `app/panel_archive.py` — `_on_import_mirror()` now calls the dialog with
  `mode="unlock"`.
- `tests/test_qt_app.py` — new `TestPasswordConfirmDialog` class (4 checks).

**Carry-over from v1.6.3:**
- `garmin/garmin_collector.py` — `_run_steps_backfill()` now checks the
  return value of `patch_source_field()`. Separate counter
  `source_patch_failed` (not counted in `ok`/`failed`, since raw/summary/
  quality_log had already been written successfully before the patch is
  attempted) — visibility without skewing the statistics.

**Open, deliberately deferred:** The respiration raw data also contains
`wellnessEpochRespirationDataDTOList` (dict-shaped) — an apparently newer,
parallel Garmin structure alongside the still-populated
`respirationValuesArray`. Not touched, no urgency. Candidate for its own
analysis session.

**DEPS scans this session:** `v1631_01` (Heatmap render-registry shadow,
build-manifest, steps_series consumers — clean, one known documented
exception in `dash_plotter_excel.py`), `v1631_02` (spo2/respiration
dict-key shadow, consumer-empty-assumption — also caught bug #2).

**Test result:** 469 / 261 / 377 / 145 / 46 / 4 — all green, ruff 0 errors, bandit 0 HIGH

---

## v1.6.3 — Steps Intraday Foundation + Backfill

Adds Steps Intraday data (15-minute bins via `get_steps_data`) as the 15th archive endpoint, plus a sixth background timer mode that incrementally backfills this field into already archived high-quality days from the last 140 days (assumed limit at the time: older days no longer fully reachable via the API; this assumption was refuted on 2026-09-26, see v1.7.3 — Garmin does not delete data). The backfill updates both `raw/` and `source/` without downgrade risk and without re-fetching the other 13 endpoints. Originally planned as part of the Heatmap Dashboard, the feature was resequenced during development into a Foundation + Backfill implementation, while the Heatmap itself was deferred to v1.6.3.1 (Archive-First priority: at the time the backfill window was assumed to be time-limited, the dashboard not — refuted on 2026-09-26, see v1.7.3).

New module:

- `garmin/garmin_merge.py` — Leaf node. `merge_field()` implements additive field merge logic that never overwrites an already populated value and never mutates the input object.

Changed modules:

- `garmin/garmin_api.py` — `fetch_raw()` adds the new `get_steps_data` endpoint (15th endpoint).
- `garmin/garmin_dataformat.json` — adds optional `steps` field (`type: list`); schema version updated from 1.0 to 1.1.
- `maps/garmin_map.py` — adds `_FIELD_MAP` entry `steps_series`, using dictionary-based intraday extraction analogous to `respiration_series`.
- `garmin/quality/_assess.py` — `assess_quality_fields()` gains a new `steps` block (high/medium/low/failed), reusing `has_steps` from the statistics block. Intentionally excluded from the top-level `assess_quality()` label to preserve the existing precedence of SpO₂, Body Battery, and Respiration.
- `garmin/garmin_source_writer.py` — adds `patch_source_field()` for additive updates within `source/`. Deliberately bypasses `compare_source()` because full-file replacement semantics are unsuitable for additive patches. Writes `backfilled_fields` directly into `source_api_log.json` without using `update_log()`.
- `garmin/quality/_maint.py` — `_upsert_quality()` and `record_attempt()` gain an optional `backfilled_fields` parameter, merged additively using the existing `fields` pattern.
- `app/garmin_app_controller.py` — adds `timer_run_steps_backfill()`, selecting candidates where `quality == "high"`, `source == "api"`, `"steps"` is absent from `fields`, and the date is within the last 140 days (window removed in v1.7.3: the assumption behind it was refuted on 2026-09-26). Self-terminating by design: candidates disappear automatically once the `steps` field has been backfilled.
- `app/panel_timer.py` — introduces a sixth timer mode (`steps_backfill`) with the lowest priority after Source Backfill. Updates `_mode_cycle`, label dictionary, batch selection, delegate dispatch, and adds the `GARMIN_STEPS_BACKFILL` environment override. Replaces `% 4` with `% len(_mode_cycle)` at both dispatch points as an additional robustness improvement.
- `garmin/garmin_collector.py` — adds `_run_steps_backfill()`, a narrow worker performing one API call per day via `api.api_call()` (instead of the 14 calls used by Source Backfill). Workflow: `read_raw()` → `merge_field()` → `normalize()` + `summarize()` → `write_day()` → `record_attempt()` → `patch_source_field()`. Adds `GARMIN_STEPS_BACKFILL` handling in `main()` (step 5d).
- `compiler/build_manifest.py` — registers `garmin_merge.py` in `SHARED_SCRIPTS` and `SCRIPT_SIGNATURES_BASE`, and updates signatures for `garmin_app_controller.py` and `garmin_collector.py`.

Live correction during development:

- The `GARMIN_STEPS_BACKFILL` flag was initially missing from the `env_overrides` dictionary in `panel_timer.py`. The issue was discovered during an actual timer run: candidates were correctly identified, but the collector never entered the new worker path. A one-line fix was applied and verified successfully in a subsequent live run.

Known non-blocking issue (see `NOTES_v1_6_3.md`, §9):

- `_run_steps_backfill()` currently ignores the return value of `patch_source_field()`. This creates a debugging blind spot but carries no data loss risk. A fix is scheduled for v1.6.3.1.

Test results:

- 468 / 261 / 336 / 145 / 42 / 4 — all green
- Ruff: 0 errors
- Bandit: 0 HIGH findings

---

## v1.6.2.1 — Build: T3 ZIP Structure + Docs Path

Hotfix for two build errors in T3 (Standalone). The documentation files
QUICKSTART.txt, USER_GUIDE.txt and README_APP.md were missing from the
T3 package because the info-copy path src/docs/ was unknown. Additionally,
info/ ended up next to instead of inside the standalone folder after
extraction — the Documentation button couldn't find the files. Both
errors fixed.

**Changed modules:**
- `compiler/build_standalone.py` — info-copy loop: added a third search
  path `src/docs/` (QUICKSTART.txt, USER_GUIDE.txt, README_APP.md).
  `build_combined_zip()`: switched ZIP layout to flat
  (`f.relative_to(t31_dir)` instead of `f.relative_to(root)`) — EXE,
  `_internal/`, `daily_update.exe` and `info/` sit directly at the root
  after extraction.
- `compiler/build.py` — info-copy loop: added the identical third search
  path `src/docs/`.
- `tests/test_build_output.py` — updated ZIP checks section 7 for the flat
  structure: EXE + `_internal/` flat at the root, `info/QUICKSTART.txt`
  checked.

**Test result:** 439 / 261 / 332 / 136 / 42 / 4 — all green, ruff 0 errors, bandit 0 HIGH

---

## v1.6.2 — Sleep Dashboard + Intraday Explorer

Extends the Sleep Dashboard with an embedded intraday explorer section.
Each row in the sleep table carries a click handler — clicking a row jumps
to the Intraday Detail section below and selects the correct date automatically.
The explorer shows four fixed intraday traces (Heart Rate, Stress, Body Battery,
Respiration) rendered inline via Plotly with no companion file required.
Single self-contained HTML output — no second file, no relative links.

**Changed modules:**
- `dashboards/sleep_garmin_html-xls_dash.py` — `build()` fetches four intraday
  fields (heart_rate_series, stress_series, body_battery_series, respiration_series)
  via `field_map.get(..., resolution="intraday")`. New helper `_intraday_by_date()`.
  New `_INTRADAY_FIELDS` constant. Return dict gains `"intraday"` key
  (`{date: {heart_rate, stress, body_battery, respiration}}`). Excel render
  unaffected — plotter ignores `"intraday"` key.
- `layouts/render/sleep.py` — `import json` added. `_LAYOUTS_DIR` module constant.
  `_render_sleep()` extended: calls new `_build_intraday_explorer()`, embeds
  Plotly inline (conditional — only when intraday data present). Plotly loaded
  before explorer script to avoid race condition. Row `<tr>` elements carry
  `onclick="sleepJumpToDay(date)"` for direct navigation. New private function
  `_build_intraday_explorer()`: Date dropdown, Plotly chart (4 traces, 4 Y-axes),
  `sleepUpdateIntraday()` + `sleepJumpToDay()` JS functions.
- `tests/test_dashboard.py` — 12 new checks in Section 14: `"intraday"` key in
  build return dict, intraday day structure, HTML contains explorer div + chart id
  + Plotly + JS functions + trace names.

**Architecture note — Plotly load order:**
`plotly_script` must appear in the HTML **before** `explorer_div`. The explorer
script calls `Plotly.react()` immediately on load — if Plotly is not yet defined,
the call fails silently and the chart never renders. Pattern to follow in all
future renderers that embed Plotly inline.

**What does not change:**
- `dash_runner.py` — no companion file, no second output, unchanged.
- `layouts/render/explorer.py` — standalone Explorer unaffected.
- `dash_plotter_excel.py` — ignores `"intraday"` key, Excel output unchanged.
- `build_manifest.py` — `layouts/render/sleep.py` already listed, no change.

**Test result:** 439 / 261 / 332 / 136 / 42 / 4 — all green, ruff 0 errors, bandit 0 HIGH

---

## v1.6.1 — Encrypted Dashboard Export

Adds password-protected HTML dashboard export for secure transport on USB drives
or other removable media. All HTML dashboards are built via the standard pipeline
and then encrypted with AES-256-GCM — the encrypted file is self-contained and
decrypts fully in the browser via Web Crypto API. No server, no Python callback,
no external asset required.

**New modules:**
- `layouts/dash_encryptor.py` — Sole Owner of HTML encryption logic. Leaf-Node
  (stdlib + cryptography only). `encrypt_html(html_content, password) -> str` —
  takes a finished HTML string, returns a self-decrypting HTML with inline
  password dialog and Web Crypto API decrypt logic. AES-256-GCM, PBKDF2-HMAC-SHA256
  (100,000 iterations), random salt + IV per file.
- `dialogs.py` — Shared `PasswordConfirmDialog` for Mirror and Encrypted Dashboards.
  Two password fields with confirmation, QMessageBox validation, Default-Button-Fix
  (`setAutoDefault(False)`), Enter-flow pw1 → pw2 → OK. Located in `src/` (flat
  import alongside other project modules).

**Changed modules:**
- `app/panel_outputs.py` — new "🔒 Encrypted Dashboards" button in the Export
  section. `_open_encrypted_dashboard_popup()` shows the shared password dialog.
  `_run_encrypted_dashboards()` builds all HTML dashboards (html + html_complex,
  html_mobile excluded), encrypts each file in-place, writes to `basedir/encrypted/`
  with `_enc` suffix (e.g. `health_garmin_enc.html`). Explorer opens automatically.
  Not triggered by Daily Sync or daily_update.py.
- `app/panel_archive.py` — `MirrorPasswordDialog` replaced by `PasswordConfirmDialog`.
  WCM save-checkbox removed — mirror password is always entered manually, never
  cached. Prevents the WCM corruption scenario (typo → manual WCM cleanup required).
- `compiler/build_manifest.py` — `dash_encryptor.py` and `dialogs.py` added to
  `SHARED_SCRIPTS` and `SCRIPT_SIGNATURES_BASE`.
- `version.py` — `APP_VERSION` bumped to `1.6.1`.

**What does not change:**
- Normal "Create Reports" flow — unaffected, no encrypt step.
- Daily Sync / daily_update.py — encrypted export is never triggered automatically.
- `basedir/dashboards/` — unchanged, encrypted files go to `basedir/encrypted/`.
- `garmin_mobile_landing.py` — unaffected (not part of encrypted export).
- All Garmin pipeline modules — unaffected.

**Architecture notes:**
- `basedir/encrypted/` is an isolated silo — no other module reads or writes it.
- `dialogs.py` is a flat module in `src/` — imported as `import dialogs`, same
  pattern as all other project modules. Not in `app/` to avoid package import issues.
- Mirror password WCM helper functions (`_archive_load_mirror_password`,
  `_archive_save_mirror_password`) remain in `panel_archive.py` but are no longer
  called — cleanup deferred.

**Test result:** 439 / 261 / 320 / 136 / 42 / 4 — all green, ruff 0 errors, bandit 0 HIGH

---

## v1.6.0.7 — Determinism Fix, Dropdown Indicators, Device Table Edit, Single Instance

Fixes a flaky pre-build-gate test, adds visual dropdown indicators to all
QComboBox widgets, makes the device name field re-editable after initial
assignment, and prevents multiple simultaneous GLA instances from corrupting
the archive.

**Changed modules:**
- `tests/test_local.py` — Section 11: `_strip_val_timestamp()` helper strips
  `val_result["timestamp"]` (generated via `datetime.now()`) before comparing
  two `_fetch_and_assess()` calls — eliminates flaky determinism check.
- `app/panel_home.py` — `_dash_combo`: wrapped in `QHBoxLayout` with `▼` label
  (Qt6/Windows suppresses native drop-down arrow when any stylesheet is applied);
  `setSelectionMode` changed from `NoSelection` to `SingleSelection` to enable
  `cellDoubleClicked` signal on device table; `::item:selected` hidden via
  stylesheet so table remains visually non-interactive; `setToolTip` added on
  `_dash_combo`.
- `garmin_app_base.py` — `_xlsx_combo` and `_sheet_combo`: `▼` labels added
  after each combo; `self._sheet_arrow` stored as instance attribute so
  `_scan_xlsx_files()` can mirror its visibility with `_sheet_combo`.
- `app/panel_archive.py` — `_refresh_archive_info()`: `device_id` stored as
  `Qt.ItemDataRole.UserRole` on the name item so the edit guard does not rely
  on display text. `_archive_on_device_name_click()`: guard changed from
  `text() != "unknown"` to numeric-ID / `__total__` check — rows with
  non-numeric sentinel IDs (e.g. `__unknown__`) are now re-editable after
  the first name has been set.
- `garmin_app.py` — single-instance guard via `QLocalServer`/`QLocalSocket`
  added before `QApplication` construction: pings named socket, shows warning
  dialog and exits if another instance responds.
- `garmin_app_standalone.py` — identical single-instance guard.
- `compiler/build.py` — `PyQt6.QtNetwork` added as hidden import (required
  by `QLocalServer`/`QLocalSocket` in PyInstaller T2 builds).
- `compiler/build_standalone.py` — `PyQt6.QtNetwork` added to hidden list
  (T3 builds).
- `docs/USER_GUIDE.txt` — note added at end of Section 1 pointing to
  Documentation → README App for full `Connection & Archive Status` field
  reference.
- `version.py` — `APP_VERSION` bumped to `1.6.0.7`.

**Test result:** 439 / 261 / 310 / 136 / 42 / 4 — all green, ruff 0 errors, bandit 0 HIGH

---

## v1.6.0.6 — UI/UX Update: Documentation, Tooltips, Mirror Labels

Adds a Documentation button with in-app access to Quickstart, User Guide and
README. Introduces tooltips on all buttons and input fields across the Settings
and Home panels. Unifies Mirror-related button labels throughout the app.
Widens the Settings left column from 340px to 400px for better readability
at Full HD. Aligns DATA MANAGEMENT buttons to left with equal width.

**New files:**
- `src/docs/QUICKSTART.txt` — first-time setup guide (English)
- `src/docs/USER_GUIDE.txt` — full user guide with all features (English)

**Changed modules:**
- `app/panel_home.py` — Documentation button + `_home_docs_dialog()` (opens
  QUICKSTART.txt / USER_GUIDE.txt / README_APP.md via OS file handler);
  tooltips on Daily Sync, Mirror, Timer, Documentation buttons;
  Mirror dialog titles unified to "Export to Mirror"
- `app/panel_connection.py` — DATA MANAGEMENT buttons left-aligned with equal
  width (`QSizePolicy.Expanding`); `addStretch()` removed; Mirror button
  renamed "⬡  Export to Mirror"; tooltips on all 6 buttons
- `app/panel_archive.py` — `set_mirror_button_state()` calls updated to
  "⬡  Export to Mirror"; all `QMessageBox` titles "Data Mirror" →
  "Export to Mirror"
- `app/panel_settings.py` — tooltips on all input fields and buttons
  (Email, Password, Data folder, Mirror target, Sync Mode, Days/From/To/
  Fallback, Export Date Range From/To, Age, Sex, Delay min/max, Maps URL,
  Set Location, Save Settings, Log Level); Export Date Range tooltips include
  default fallback values (30 days back / today)
- `app/panel_outputs.py` — `_tip()` label fixed width (300px) so all action
  buttons render at equal width
- `garmin_app_base.py` — Settings left column widened 340px → 400px;
  `QApplication.instance().setStyleSheet()` with `QToolTip` selector added
  to activate tooltips globally; `QApplication` added to imports
- `build_manifest.py` — `QUICKSTART.txt` and `USER_GUIDE.txt` added to
  `INFO_INCLUDE_T2` and `INFO_INCLUDE_T3`
- `version.py` — `APP_VERSION` bumped to `1.6.0.6`

**Test result:** 439 / 261 / 310 / 136 / 42 / 4 — all green

---

## v1.6.0.5 — Dashboard Render Registry

Replaces the `if/elif` dispatch in `dash_plotter_html_complex.py` with a
render registry pattern. `dash_plotter_html_complex.py` becomes a pure
facade (67 lines, was 1217): it looks up the renderer for the incoming
layout key and delegates — no layout-specific logic remains. Adding a new
dashboard layout now requires one line in the registry, not an edit to the
plotter. Additionally, `check_source_backfill_needed()` is now called
automatically at the end of each normal Daily Sync (Step 9b in
`garmin_collector.main()`) so unbackedup `source/` files are secured
without any manual script.

**New modules:**
- `layouts/render/__init__.py` — package marker
- `layouts/render/recovery_context.py` — Recovery Context renderer: `_build_tab1`, `_build_tab2`, `_render_recovery_context`, tab navigation (530 lines)
- `layouts/render/sleep.py` — Sleep Dashboard renderer: `_render_sleep` (214 lines)
- `layouts/render/explorer.py` — Explorer renderer: `_build_explorer_tab1`, `_render_explorer` (520 lines)

**Changed modules:**
- `layouts/dash_plotter_html_complex.py` — facade only: `_REGISTRY` dict + `render()` dispatcher. Renderer loading via `importlib.util.spec_from_file_location` — robust against `sys.path` context variations. `render/` registered as package in `sys.modules` on first load.
- `garmin/garmin_collector.py` — Step 9b added after the normal backup cycle: `check_source_backfill_needed() > 0` → `backfill_source()`. Guard: `ok > 0 and GARMIN_SOURCE_BACKFILL != "1"`. Non-fatal (`try/except` → `log.warning`).
- `compiler/build_manifest.py` — four new entries in `SHARED_SCRIPTS` (`layouts/render/__init__.py`, `layouts/render/recovery_context.py`, `layouts/render/sleep.py`, `layouts/render/explorer.py`) + three entries in `SCRIPT_SIGNATURES_BASE`.

**What does not change:**
- Neutral dict contract between specialist and plotter — identical
- `dash_runner.py` — no changes; calls `plotter.render()` as before
- All `*_dash.py` specialists — no changes; layout key in return dict drives dispatch as before
- `test_dashboard.py` — no changes; imports `dash_plotter_html_complex` directly, tests pass against new facade

**Test result:** 439 / 261 / 310 / 136 / 42 / 4 — all green, ruff 0 errors, bandit 0 HIGH

---

## v1.6.0.4.9.3 — Container Security Tests

Extends `test_local.py` with targeted tests for the encrypted mirror
container — the most security-critical module with no direct test coverage
until now. No production code changed.

**Changed modules:**
- `tests/test_local.py` — three new sections (C2, C3, C4): `unlock_meta`
  happy path + wrong password + missing file + non-container file + tampered
  HMAC; `fulfill_order` roundtrip + wrong password + empty order;
  `detect_source` container / nonexistent / plain folder. 18 new checks.
- `version.py` — `APP_VERSION` bumped to `1.6.0.4.9.3`

**Test result:** 439 / 261 / 310 / 136 / 42 / 4 — all green

---

## v1.6.0.4.9.2 — Security Linting Gate (bandit)

Adds `bandit` as a permanent pre-build security linting gate alongside the
existing `ruff` linting gate. No pipeline changes, no new features, no user-
visible behaviour changes.

**Fix — `garmin/garmin_extended_anaysis.py`:**
Three `hashlib.md5()` calls used for pseudo-deterministic date hashing
(Easter Egg — no security context) flagged as HIGH severity by bandit.
Fixed with `usedforsecurity=False` — semantically accurate, silences the
finding without changing behaviour.

**New gate — `tests/test_static.py`:**
Section 2 activated: `bandit -r . --severity-level high --confidence-level high`.
0 HIGH findings required — build aborts on violation. Section 3 slot renamed
to `(reserved) mypy`. Docstring updated.

**New pre-build step — `compiler/build_all.py`:**
`test_static.py` runs as the final pre-build step after `test_local`,
`test_local_context`, and `test_dashboard`. Build aborts if bandit or ruff
report any findings.

**Changed modules:**
- `garmin/garmin_extended_anaysis.py` — three `md5()` calls: `usedforsecurity=False` added
- `tests/test_static.py` — bandit section activated; mypy slot renumbered to 3
- `compiler/build_all.py` — `test_static.py` added as pre-build gate

**Test result:** 420 / 261 / 310 / 136 / 42 / 2 — all green, ruff 0 errors, bandit 0 HIGH

---

## v1.6.0.4.9.1 — Bugfix: Device Name Dialog + BAT Folder

Two GUI bugfixes and a structural cleanup. No pipeline changes, no new modules.

**Fix 1 — `app/panel_archive.py`:**
`_archive_on_device_name_click()` referenced `self._app._panel_connection`
to retrieve `_info_device_table`. The table was moved to `panel_home` in
v1.6.0. Double-click on an unknown device row caused an `AttributeError`
crash. Fix: `_panel_connection` → `_panel_home`.

**Fix 2 — `garmin/quality/_io.py`:**
After `set_unknown_device_name()` wrote the new name into `quality_log.json`,
`save_device_table()` still showed `"unknown"` in the device table — the
display name was hardcoded. Fix: `_names` set accumulated from entries with
`device_id=None`; if all entries carry the same name, it is used as the
display name. Mixed or empty → falls back to `"unknown"`.

**Structural — `src/bat/`:**
Five dev-launcher BAT files moved from `src/` into `src/bat/`. All BATs
updated with `cd /d "%~dp0.."` so they work on double-click without
requiring a specific CWD. `run_tests.ps1` stays in `src/` (called via
relative path from `bat/run_test_all.bat`).

**Changed modules:**
- `app/panel_archive.py` — `_archive_on_device_name_click()`: panel reference fixed
- `garmin/quality/_io.py` — `save_device_table()`: unknown row displays actual device name
- `src/bat/run_T1.bat` — moved + cd fix
- `src/bat/run_build_all.bat` — moved + cd fix
- `src/bat/run_build_all_-_check_deps.bat` — moved + cd fix
- `src/bat/run_cve_check.bat` — moved + cd fix
- `src/bat/run_test_all.bat` — moved + cd fix

**Test result:** 420 / 261 / 310 / 136 / 42 / 2 — all green

---

## v1.6.0.4.9 — Audit Hardening: Silent-Failure-Fixes (F-1 bis F-5)

Closes all five actionable findings from the Dependency Audit (v1.6.0.4.8).
Primary lens: Silent Failure. All fixes reflect existing good patterns
applied to the places they were missing — no new architectural concepts.
F-6 (source backfill surfacing) is already on the ROADMAP and receives no
separate Bauauftrag here.

**F-3 (HOCH) — `garmin/garmin_api.py`:**
Rate-limit detection via substring (`"429" in str(e)`) replaced by typed
exception check. `GarminConnectTooManyRequestsError` is now caught via
`isinstance` (primary); substring remains as fallback (Defense-in-Depth).
Applied to both `api_call()` and `login()` Path 1 Token-Probe.
`GarminConnectAuthenticationError` deliberately excluded from Stelle B —
it also covers 401 (token expired), which must still fall through to SSO.
Multi-LLM review gate passed (Gemini, ChatGPT, Copilot) — intersection
confirmed the 403-substring fallback must be retained.

**F-1 (MITTEL) — `garmin/garmin_source_writer.py`:**
`update_log()`: read failure on existing `source_api_log.json` previously
fell back to `existing = {}`, causing a subsequent write to silently replace
the entire log history with a single entry. Fix: `return False` on read
failure — existing file is left untouched. Log message updated to name the
protection reason explicitly.

**F-5 (NIEDRIG) — `maps/garmin_map.py`:**
`_read_daily()`, `_read_intraday()`, `_read_raw_pct()`: all three had
`except (json.JSONDecodeError, OSError): pass` with no logging. A corrupt
file in the dashboard read path was silently skipped — indistinguishable
from "data never existed". Fix: `log.warning` added (exact pattern of the
four Context Maps since v1.5.5.4). `_read_raw_pct` was not named in the
audit finding — discovered during file read, fixed in the same pass (M-2).
`import logging` + `log = logging.getLogger(__name__)` added (was missing).

**F-4 (NIEDRIG) — `garmin/garmin_source_quality.py`:**
`assess_source_from_file()` returned `None` for both absent and unreadable
files. `compare_source(None, ...) → "write"` always — a degraded API
response could overwrite an unreadable (potentially high-resolution)
`source/` file. Fix: unreadable files now return `{"unreadable": True}`;
`compare_source` handles the new case with `"skip_warn"` (conservative —
file may contain intraday data that cannot be assessed).
`garmin_source_writer.write_source()` unchanged — existing `skip_warn`
handler covers the new case correctly.

**F-2 (NIEDRIG) — `garmin/garmin_collector.py`:**
`write_source()` return value was discarded in `_fetch_and_assess()`.
A `source/` write failure was only a `log.warning`, while `raw/` write
failures surface as `log.error`. Fix: return value captured; `False` →
`log.error`. Exception path also upgraded from `log.warning` to `log.error`.
Visibility parity between `source/` and `raw/` write failures established.
Pipeline remains non-fatal.

**Changed files:**
- `garmin/garmin_api.py`
- `garmin/garmin_source_writer.py`
- `maps/garmin_map.py`
- `garmin/garmin_source_quality.py`
- `garmin/garmin_collector.py`
- `tests/test_local.py` (+2 checks for F-4)

**Test result:** 420 / 261 / 310 / 136 / 42 / 2 — all green, ruff 0 errors

---
 
## v1.6.0.4.8 — Dependency Audit
 
Full systematic dependency audit across all 88 modules (6 clusters).
Read-only session — no code changes. Produces the findings register
`AUDIT_FINDINGS_v1_6_0_4_8.md` that drives the v1.6.0.4.9 hardening series.
 
**Methodology:**
- `build_dep_map.py` Run-04 (2026-06-23) — AST-based full dependency map:
  imports, importers, exception handlers, file I/O, dynamic imports, caller map.
- 6 clusters audited: garmin Write-Core, garmin Pipeline, context,
  maps, layouts + dashboards, app + entry points.
- Primary lens: Silent Failure (unobservable errors that mask data loss).
- Each finding classified on two axes: gewollt (by design) × Handlungsbedarf
  (action required). Only `gewollt=nein + Handlungsbedarf=ja` are fix candidates.
**Findings: 6 total — 1× HOCH, 1× MITTEL, 4× NIEDRIG.**
All five actionable findings fixed in v1.6.0.4.9. F-6 carried to ROADMAP v1.6.0.5.
 
**Cross-check patterns identified:**
- M-1: Aggregat-Writer Read→fallback{}→overwrite — exists only in F-1 (closed).
- M-2 (dominant signal): good patterns not applied everywhere — 4 of 6 findings
  are existing hardening measures missing from sibling locations.
**No changed files** — audit only. No test run.

--- 

## v1.6.0.4.7 — Silo-Reconciliation-Check

Read-only drift detection across the data silos. Surfaces inconsistencies
that the live pipeline does not catch: old gaps, interrupted runs, manual
file operations, and import errors — across raw/, summary/, source/, and
quality_log.json. Repair delegates to existing tools; no new write paths.

**New modules:**
- `garmin/garmin_silo_check.py` — Read-only, Leaf-Node (garmin_config + stdlib
  only). Single public function `check_silos() -> dict`. Covers four checks
  based on the reconstructability principle (KONZEPT §3):
  #1 raw without quality_log entry (orphan — processed but not logged),
  #3 source without raw (raw rebuildable from existing source via regenerate_raw),
  #5 summary without raw (orphan summary — source raw gone),
  #7 raw without summary (derived file missing — rebuildable from raw).
  Check #2 (quality_log entry without raw) remains with
  `garmin_backup.check_raw_integrity()` — not re-implemented (Option C).
  Returns finding lists, totals per silo, counts, and a checked_at timestamp.

**Changed modules:**
- `app/panel_connection.py` — `_silo_check_btn` and `_silo_repair_btn` added
  to DATA MANAGEMENT row. Accessor methods `set_silo_check_button_state()` and
  `set_silo_repair_button_state()` added (same pattern as mirror/restore buttons).
- `app/panel_archive.py` — `_on_silo_check()` and `_on_silo_repair()` added.
  Silo-Check runs in background thread; findings written to `_app._log()` stream.
  Gate: disabled while any pipeline job runs (`_is_running()`, `_ctx_running`,
  `_timer_active`, `_mirror_running`). Repair re-scans before acting (never on
  stale findings). Repair delegation:
  #1 → `garmin_quality._backfill_quality_log()` under QUALITY_LOCK,
  #3 → subprocess `regenerate_raw.py --date`,
  #5 → `Path.unlink()` (orphan summary),
  #7 → inline `garmin_normalizer.summarize()` + `garmin_writer.write_day()`.
- `compiler/build_manifest.py` — `garmin_silo_check.py` in `SHARED_SCRIPTS`
  and `SCRIPT_SIGNATURES_BASE`.
- `export/backfill_source_intraday.py` — pre-existing ruff warnings fixed
  (E402 `# noqa`, F541 bare f-strings removed).
- `tests/test_local.py` — Section G added (37 checks): result structure,
  clean-silo baseline, all four check categories, counts/list consistency,
  date-object type check, Leaf-Node AST check.

**Architecture:**
- `garmin_silo_check` is a pure detection layer — no writes, no imports of
  write modules. Repair stays in `panel_archive` and delegates to existing
  owners. No new Sole-Write-Authority assignments.
- Lockless read is safe (§9a): quality_log is written atomically via
  `os.replace()`, so a concurrent read always sees a complete file.
- Gate via app state (not file lock): established house pattern from
  `_on_import_mirror()`.
- `_extract_date()` implemented inline in `garmin_silo_check` — mirrors
  `garmin_utils.extract_date_from_filename()` logic without importing it,
  preserving Leaf-Node isolation.

**Test result:** 418 / 261 / 310 / 136 / 42 / 2 — all green, ruff 0 errors

---

## v1.6.0.4.6 — Source Quality Guard

Introduces `garmin_source_quality.py` as the sole owner of source quality
assessment logic. Prevents `source/` files from being overwritten by degraded
API responses — the same sync that correctly protects `raw/` from a degraded
re-fetch now also protects `source/`. Sole-Write-Authority for `source/` is
genuinely consolidated: the mirror import path previously bypassed
`garmin_source_writer` and is now routed through it.

**New modules:**
- `garmin/garmin_source_quality.py` — Leaf-Node (stdlib only). Sole owner of
  source quality assessment. Three public functions:
  `assess_source(raw_data) -> dict` — determines `intraday_present` (bool):
  at least one of `heartRateValues`, `stressValuesArray`,
  `bodyBatteryValuesArray` is non-empty/non-null in the raw API response.
  `assess_source_from_file(source_path) -> dict | None` — reads and assesses
  an existing source file from disk; returns `None` if absent or unreadable.
  `compare_source(existing_assessment, new_assessment) -> str` — Conservative
  guard decision: `"write" | "skip" | "skip_warn"`.

**Guard truth table (Conservative — freeze-when-present):**

| Existing file | New response | Action |
|---|---|---|
| none | any | write |
| intraday absent | present | write |
| intraday absent | absent | write (refresh, harmless) |
| intraday present | present | skip (freeze — first good capture wins) |
| intraday present | absent | skip_warn (degradation blocked — core fix) |

**Changed modules:**
- `garmin/garmin_source_writer.py` — imports `garmin_source_quality`.
  `write_source()` reads existing file → `assess_source_from_file` →
  `assess_source` → `compare_source` → write / skip / skip_warn. Backup
  triggered only on actual write. Leaf-Node status removed (now depends on
  `garmin_source_quality`). `update_log()` gains optional `raw_data` parameter;
  stores `intraday_present` in `source_api_log.json` when provided.
- `garmin/garmin_import_mirror.py` — `_import_source_from_bytes()` now
  delegates to `garmin_source_writer.write_source()` (Option 1). Sole-Write-
  Authority for `source/` is genuinely restored — mirror is no longer a second
  undocumented writer. `_analyse_source_delta_container()` comment corrected:
  "overwrite is safe and correct" replaced by correct description.
- `garmin/garmin_collector.py` — both `update_log()` call sites extended with
  `raw_data=raw_data` so `intraday_present` is recorded on every live sync.
- `compiler/build_manifest.py` — `garmin_source_quality.py` in `SHARED_SCRIPTS`
  and `SCRIPT_SIGNATURES_BASE`.
- `tests/test_local.py` — Section D extended: `assess_source` (5 checks),
  `compare_source` truth table (6 checks), `assess_source_from_file` (2 checks),
  `write_source` guard behavior (4 checks), `update_log intraday_present`
  (3 checks), `garmin_source_quality` Leaf-Node AST check (1 check).
  Old `garmin_source_writer` Leaf-Node AST check retired (correct — writer
  now imports `garmin_source_quality`).

**Architecture:**
- `garmin_source_quality` is the new Leaf-Node for source quality logic,
  analogous to the role `garmin_quality` plays for `raw/` quality.
- Binary `intraday_present` flag is sufficient for the documented degradation
  cliff (populated arrays → null, ~13× size drop). Numerical scoring is
  explicitly out of scope.
- `source_backfill` timer inherits the guard automatically — it routes through
  `write_source()` unchanged.

**Invariants updated:**
- `garmin_source_writer.py` is Sole Write Authority for `source/` and
  `source_api_log.json` — now genuinely true (mirror bypass closed).
- `source/` files with intraday data are never overwritten by a degraded
  response, regardless of whether the write originates from a live sync or
  a mirror import.

**Test result:** 382 / 261 / 310 / 136 / 42 / 2 — all green, ruff 0 errors

---

## v1.6.0.4.5 — Reliability Audit follow-up

Closes the remaining open items from the Reliability Audit (GP-2) and
Architecture Check (2026-06-20) that were not part of the v1.6.0.4.4 bucket.

**TODO-2 — Panel-Composition documentation:**
- `docs/GLA_PROMPT_1_Architektur-Check.md` — section "Panel-Mixin-Regeln"
  replaced by "Panel-Composition-Regeln (seit v1.6.0)": Assembler model
  documented, `__init__`/MRO rules removed, `setAutoFillBackground` hint added.
  Analysis section 5 updated to match.

**TODO-3 — _QUALITY_RANK isolation comment:**
- `src/garmin/garmin_import_mirror.py` — explanatory comment added to the
  local `_QUALITY_RANK` copy: documents why it is not imported from
  `quality/_maint` directly (facade principle, no sub-package internals),
  and flags it for manual sync if labels change.

**TODO-5 — Per-day quality_log save (GP-2, High):**
- `src/garmin/garmin_collector.py` — `_save_quality_log` now called after
  every successfully processed day in the fetch loop (Step 8), not only at
  loop-end (Step 9). `skip_backup=True` in-loop — backup triggered once in
  Step 9. Save failure aborts the loop immediately (`raise`) — prevents
  accumulation of orphaned raw files without quality_log entries on hard abort.

**B4 — api_call timeout (T3 hang) — assessed, not implemented:**
- Verified locally: `garminconnect.Garmin.__init__` has no `timeout` parameter.
  `curl_cffi.requests.Session.request` supports timeout but is not reachable
  via the public client API. Thread-wrapper approach rejected (zombie threads,
  maintenance overhead). Worst-case analysis: no data loss, no corrupt state —
  atomic write design holds. Parked as ROADMAP note pending library-side support.

**TODO-6 — Silo-Reconciliation-Check — scoped, moved to v1.6.0.4.6:**
- Full scope defined: `garmin_silo_check.py` (new) — read-only drift detection
  across all five silos (`raw/`, `source/`, `summary/`, `quality_log.json`,
  `source_api_log.json`) plus delegation to `regenerate_raw.py` /
  `regenerate_summaries.py` and GUI integration in `panel_archive.py`.
  Moved to v1.6.0.4.6 (replaces Dependency Audit as that version's content).

**Changed modules:** `src/garmin/garmin_collector.py`,
`src/garmin/garmin_import_mirror.py`,
`docs/GLA_PROMPT_1_Architektur-Check.md`

**Test result:** 361 / 261 / 310 / 136 / 42 / 2 — all green, ruff 0 errors

---

## v1.6.0.4.4.1 — Hotfix: Daily Sync Gap Detection

Fixes a regression introduced in v1.6.0.4.4 where the automated Daily Sync
aborted with "Gap too large — please open the app" despite the archive being
only 1–2 days behind.

**What happened:**

v1.6.0.4.4 added secret redaction (`RedactFilter`) to the daily log file —
a correct security improvement. However, the filter was registered inside
`_start_daily_log()`, which runs before the archive path is written to
`os.environ`. This caused `garmin_config` to be imported with the wrong path,
which in turn caused gap detection to read the wrong `quality_log.json` and
report a false gap count, triggering the hard stop.

**Fix:**

`RedactFilter` registration is now deferred to a new `_attach_redact_filter()`
function, called immediately after the archive path is set. Redaction coverage
is identical at runtime — only the registration timing changes.

**Affected versions:**

- v1.6.0.4.4 only

**Upgrade:**

Replace `scheduler/daily_update.py` and `version.py` with the files from
this release. No other changes required.

---

## v1.6.0.4.4 — Security and Architecture Fixes (small collection)

A collection of small, independent security and verification fixes —
each item built and tested separately, bundled here under one version
number. See `ROADMAP.md` for the original item list (A1–A5, B1–B3, C1–C3).

**A1 — CVE Whitelist Check:**
- `tests/cve_whitelist.py` + `tests/check_cve_whitelist.py` — new.
  `pip-audit -r requirements.txt` wrapped with a whitelist-based verdict
  report (`relevant` / `not_relevant` / `unsure`) — pure report, no
  build-abort criterion. `unsure` findings additionally classified via
  local Ollama (`phi4:14b` default) comparing CVE description against
  actual package usage — upgrades marked `(via Ollama)` for
  traceability. Integrated as final post-build step in `build_all.py`
  (return code ignored); also runnable standalone via `run_cve_check.bat`.
- Real-Ollama verification of the `unsure` path deliberately deferred —
  no synthetic test run; the maintainer will verify reactively the first time a
  real CVE finding triggers an `unsure` classification.

**A2 — Plotly Hash-Pinning + Runtime Consolidation:**
- Plotly bundling consolidated to a single runtime path with SHA-256
  hash verification — removes the previously unchecked CDN fallback at
  runtime. `REQUIRED_DATA_FILES` in `build_manifest.py` generalized to
  tuples to support the hash alongside the filename.
- `check_deps.py` extended with Plotly version monitoring against the
  pinned hash.

**A3 — Secret Redaction in Logs:**
- `garmin/garmin_redact.py` — new. `redact()` replaces the live
  `GARMIN_EMAIL`/`GARMIN_PASSWORD` value with
  `[GARMIN_EMAIL]`/`[GARMIN_PASSWORD]` placeholders — exact-value match
  only, no pattern matching on exception text. `RedactFilter(logging.Filter)`
  applies `redact()` to every `LogRecord`, never suppresses a record.
- `garmin_collector.py._start_session_log()` — `RedactFilter()` registered
  on the session `FileHandler`.
- `garmin_app_base.py._log()` — calls `redact()` before writing to the GUI
  log widget.
- Registered at the handler level (not the root logger) everywhere it's
  used — deliberate: avoids filtering log records from unrelated/third-party
  loggers that may share the root logger.
- **Follow-up fix (B2, this session):** `daily_update.py._start_daily_log()`
  and `garmin_app_standalone.py._run()` (Queue handler for the GUI log)
  were missing the same registration — an oversight, not an intentional
  scope limit. Both now register `RedactFilter()` on their respective
  handler, consistent with the `garmin_collector.py` pattern.
  `garmin_app.py` (subprocess execution model) does not run its own
  `logging` setup — it already masks `GARMIN_PASSWORD` separately via a
  dict comprehension before logging the ENV snapshot on a failed exit;
  left unchanged.

**A4 — Cloud Folder Notice:**
- `SECURITY.md` — new "Plaintext Archive & Cloud Folders" subsection:
  the live archive (`raw/`, `summary/`, `context_data/`) is not encrypted
  by design; placing `garmin_data/` inside a cloud sync folder uploads
  unencrypted health data automatically — the project cannot detect or
  prevent this. Points to the Mirror feature for safe cloud backup.
- `docs/MINDSET.md` — new "Open archive over at-rest encryption"
  principle explaining the design rationale.
- `README.md` — short pointer to `SECURITY.md#container-security`.
- NTFS ACLs on `garmin_data/` deliberately not implemented — pure user
  responsibility, out of scope.

**A5 — QWebEngineSettings Hardening + HTML/JS Escaping:**
- `src/qwebengine_hardening.py` — new Leaf-Node. `harden(view)` disables
  `LocalContentCanAccessFileUrls`, `LocalContentCanAccessRemoteUrls`,
  `JavascriptCanOpenWindows`, `PluginsEnabled`,
  `JavascriptCanAccessClipboard` on a `QWebEngineView`.
  `JavascriptEnabled` stays enabled — Plotly requires it. Called from
  `panel_home.py` (dashboard viewer) and `garmin_app_base.py` (XLSX
  preview) after each `QWebEngineView()` instantiation. A second,
  previously undocumented `QWebEngineView` instance (XLSX preview) was
  discovered during the dependency scan for this item.
- `dash_layout_html.py`, `dash_plotter_html.py`,
  `dash_plotter_html_mobile.py`, `dash_plotter_html_complex.py` —
  specialist-sourced text fields (labels, units, dates, qualifiers,
  feedback text) now escaped before HTML interpolation (`html.escape()`,
  imported as `html_escape` to avoid a naming collision with an existing
  local variable named `html`) or serialized via `json.dumps()` before
  JS string-literal interpolation (Plotly trace `name`/`hovertemplate`).
  A new JS-side `_escapeHtml()` helper covers HTML assembled at JS
  runtime via `innerHTML` (Explorer sleep quality log).

**B1 — Code Signing Status:**
- Confirmed: the released EXEs are not code-signed, and this is not
  planned — a recurring certificate cost doesn't fit a free,
  single-developer tool. Documented in `SECURITY.md` as an accepted,
  known state (Windows SmartScreen warning on first run is expected
  behaviour).

**B2 — Log Path Credential Audit:**
- Audited all logging entry points for credential exposure. Found and
  fixed the `RedactFilter` registration gap described under A3 above.

**B3 — `base_dir` Cloud-Sync Verification:**
- Confirmed: both default sources (`garmin_config.BASE_DIR`,
  `garmin_app_settings.DEFAULT_SETTINGS["base_dir"]`) resolve to the
  plain home directory (`~/local_archive`) — never a cloud-sync path by
  default. No code change required.

**C1 / C2 — Documentation:**
- `docs/MINDSET.md` — "Open archive over at-rest encryption" principle
  (see A4 above).
- `SECURITY.md` — plaintext status of live data + cloud folder note (see
  A4 above).

**Also verified — ROADMAP "Architecture Check (2026-06-15)" TODO-1:**
- The reported `_should_write` discrepancy between code and
  `test_local.py` does not exist — `garmin_collector._should_write()`
  already returns `label in ("high", "standard")`, matching the test
  exactly. Closed with no code change.

**Test result:** 361 / 261 / 310 / 136 / 42 / 2 — all green, ruff 0 errors.

---

## v1.6.0.4.3 — Global Exception Capture (Crash Visibility)

Forensic analysis of a `Garmin_Local_Archive.exe` Windows crash report
(`0xc0000409` / `FATAL_APP_EXIT`, Qt6Core.dll) found that uncaught exceptions
on the GUI's main thread or in background `threading.Thread` workers
terminated the process via `qFatal`/`abort` with no trace on disk — the GUI
process had no own file logging; only an active sync session ever wrote to
`recent/`/`fail/`/`daily/`. This crash class was invisible by design.

**New modules:**
- `crash_handler.py` — Leaf-Node (stdlib only, no project imports). Installs
  global crash capture at process start: `sys.excepthook` (main thread,
  fail-loud — writes crash log, flushes, best-effort message box, `exit(1)`),
  `threading.excepthook` (daemon workers, fail-isolated — writes crash log,
  thread dies, GUI stays alive — per the existing worker rule: file-only,
  never touches widgets), and an optional `qInstallMessageHandler` for Qt's
  own fatal/critical messages. `QThread` surfaces are intentionally out of
  scope — the project does not use `QThread` (see architecture decision).
  A true native segfault remains outside Python's reach — acknowledged limit.
  Crash logs are written to a **fixed local path**
  (`%LOCALAPPDATA%\GarminLocalArchive\crash\`, falling back to `%TEMP%` then
  cwd) — deliberately *not* under the configurable `base_dir/garmin_data/log/`
  tree, because the crash itself may be caused by `base_dir` being unwritable
  or unreachable. Rotation: `CRASH_LOG_MAX = 30`, analogous to the existing
  `LOG_RECENT_MAX` / `LOG_DAILY_MAX` pattern. Entry-point agnostic
  (`install(log_dir, app_version, exit_on_main)`) so headless entry points
  (`daily_update.py`, `garmin_collector.main()`) can adopt it in a future step.

**Changed modules:**
- `garmin_app.py` — `crash_handler.install(...)` called at the top of
  `__main__`, before `QApplication` is constructed.
- `garmin_app_standalone.py` — same install, identical placement. Both entry
  points written out explicitly per project convention.
- `compiler/build_manifest.py` — `crash_handler.py` added to `SHARED_SCRIPTS`
  (flat src-root, alongside `version.py` / `garmin_app_base.py`) and to
  `SCRIPT_SIGNATURES_BASE` (`["def install"]`).
- `export/backfill_source_backup.py` — two extraneous `f`-string prefixes
  removed (`F541`, no placeholders present) — unrelated ruff finding caught
  by the same test run, fixed in passing.
- `version.py` — `APP_VERSION` bumped to `1.6.0.4.3`.

**What does not change:**
- No change to `garmin_collector`, `daily_update`, or any pipeline module.
- The April `AppHang` cluster and the May `RADAR_PRE_LEAK` event found during
  the same forensic session are separate, unrelated issues and are not
  addressed here — tracked separately for future investigation.

**Test result:** 361 / 261 / 303 / 136 / 42 — all green, ruff 0 errors

---

## v1.6.0.4.2 — Dashboard Output Path Fix

Daily Sync (both GUI and headless `daily_update.py`) wrote dashboard files
to `garmin_data/dashboards/` instead of `dashboards/`. The Dashboard viewer
and Create Reports both read from `dashboards/`, so after a Daily Sync the
viewer showed stale files from the previous manual build — missing the most
recent day.

Root cause: `_run_all_dashboards()` in `panel_outputs.py` and
`_run_dashboards()` in `daily_update.py` both used
`base / "garmin_data" / "dashboards"` as output path. All other consumers
(`_scan_dashboards`, `_scan_xlsx_files`, `_run_dashboards` manual build,
`garmin_mobile_landing.py`) already used the correct `base / "dashboards"`.

**Changed modules:**
- `app/panel_outputs.py` — `_run_all_dashboards()`: output path changed from
  `base / "garmin_data" / "dashboards"` to `base / "dashboards"`
- `scheduler/daily_update.py` — `_run_dashboards()`: output path changed from
  `base / "garmin_data" / "dashboards"` to `base / "dashboards"`
- `garmin_app_base.py` — `_scan_dashboards()` docstring corrected
  ("garmin_data/dashboards/" → "dashboards/")
- `version.py` — `APP_VERSION` bumped to `1.6.0.4.2`

**What does not change:**
- No archive data affected — `garmin_data/` contents untouched
- No dashboard rendering logic changed — only the output directory
- No new dependencies

**Manual cleanup:** Delete `garmin_data/dashboards/` if present — it is no
longer written to and contains stale files.

**Verified via DEPS-Scan (`v1604_01`):** all dashboard path references checked
project-wide. The two fixed locations are the only ones using the wrong path.

---

## v1.6.0.4.1 — Login Failure Masking Fix

`daily_update.py` reported success even when the entire Garmin sync failed
due to a login error (e.g. MFA required in headless mode, or a rate-limited
token probe after an invalid refresh token). Root cause: `garmin_collector.main()`
caught `GarminLoginError` and returned silently — no exception, no exit code —
so every caller saw a normal return and reported success regardless.

**Changed modules:**
- `garmin/garmin_collector.py` — `main()`: `except api.GarminLoginError` branch
  now calls `sys.exit(1)` instead of a bare `return`, after the session log is
  closed exactly as before. Matches the existing pattern already used in the
  bulk-import branch of the same function.
- `version.py` — `APP_VERSION` bumped to `1.6.0.4.1`.

**Verified via DEPS-Scan (`v16005_01`):** isolated to this one location —
`garmin_api.py`'s own `except GarminLoginError: raise` already re-raises
correctly, no shadow copies elsewhere. All three real callers of `main()`
already handle a non-zero exit correctly, no changes needed there:
`daily_update.py` (`except SystemExit`), T1/T2 GUI subprocess
(`proc.returncode` check), T3 Standalone (`except SystemExit` around
`module.main(...)`).

**What does not change:**
- No callback/MFA handling added — headless mode still cannot resolve an
  MFA challenge interactively. The fix only makes that failure visible
  (Exit-Code 3, `daily_update.py` log landet unter `log/fail/`) statt stumm.
- No GUI behaviour change.

---

## v1.6.0.4 — Source Replay + Source Status + Source Backup

Closes the source archive triad: replay from source, backup of source,
and live status display. Together with v1.6.0.2 (Source Archive) and
v1.6.0.3 (Source Backfill), `source/` is now a fully protected and
operationally visible data silo.

**New modules:**
- `export/regenerate_raw.py` — Source Replay. Reads `garmin_data/source/`,
  runs each day through `normalize()` → `assess_quality()` → `write_day()` →
  `_upsert_quality()`. Identical output to a live pipeline run. No API call,
  no login required. Analog to `export/regenerate_summaries.py`.
  Flags: `--dry-run` (show without writing), `--date YYYY-MM-DD` (single day).
  Downgrade protection: days with a higher quality label in `quality_log.json`
  than the replay produces are skipped entirely — no file write, no log update.
  Protects days captured at full intraday resolution before Garmin's 180-day
  degradation boundary. Documented Exception: reads/writes `quality_log.json`
  directly via `_load_quality_log` / `_save_quality_log` — offline maintenance
  utility, outside the live pipeline.
- `garmin/garmin_backup_source.py` — Source Backup. Sole Owner of
  `garmin_data/backup/source/`. Leaf-Node: only `garmin_config` + stdlib.
  Three public functions: `backup_source(date_str)` (copy one file after write),
  `backfill_source()` (copy all missing files, one-time), `check_source_backfill_needed()`
  (count without copying). Flat copy strategy — no monthly consolidation.

**Changed modules:**
- `garmin/garmin_source_writer.py` — lazy import of `garmin_backup_source`
  after each successful `write_source()`. Non-fatal — pipeline continues on
  failure. Analog to `garmin_writer` → `garmin_backup`.
- `garmin/garmin_config.py` — `SOURCE_BACKUP_DIR = BACKUP_DIR / "source"` added.
- `compiler/build_manifest.py` — `garmin_backup_source.py` added to
  `SHARED_SCRIPTS` and `SCRIPT_SIGNATURES_BASE`.
- `app/garmin_app_controller.py` — `get_source_stats(s)` added. INTENTIONAL
  DIRECT READ: scans `source/` directory, returns `{"total": int, "present": int}`.
  `total` = all source files on disk (no time limit). `present` = source files
  within the last 180 calendar days. No `quality_log.json` access required.
- `app/panel_home.py` — Source status label `_info_source` added to Row 1 of
  the Archive Status block (inline with fail / Recheck / Missing), separated
  by `||`. Always displayed as `Source: N days · M/180d`.
- `app/panel_archive.py` — `_refresh_archive_info()` extended: calls
  `get_source_stats()`, formats and sets `_info_source` label.

**Invariant refinement:**
- Previous: `garmin_backup.py` — Sole Owner of `garmin_data/backup/`
- Revised: `garmin_backup.py` — Sole Owner of `backup/raw/` + `backup/log/`
           `garmin_backup_source.py` — Sole Owner of `backup/source/`

**Documented Exception added:**
- `regenerate_raw.py` — reads `quality_log.json` directly and writes via
  `garmin_writer`. Offline maintenance utility, not a runtime path.
  Analog to existing exception for `regenerate_summaries.py`.

**Test result:** 344 / 261 / 303 / 136 / 42 — all green, ruff 0 errors

---

## v1.6.0.3 — Source Backfill (Background Timer)

Closes the gap between the `source/` archive introduced in v1.6.0.2 and
historical API days fetched before v1.6.0.2 was active.

**What is added:**
- `garmin_collector._run_source_backfill(client, quality_data)` — re-fetches
  API days passed via `GARMIN_SYNC_DATES` + `GARMIN_SOURCE_BACKFILL=1`. Called
  at step 5c in `main()` (after login, after device_id backfill). Non-fatal:
  per-day errors are logged as warnings, loop continues. No-op if `SYNC_DATES`
  is empty.
- `app/garmin_app_controller.timer_run_source_backfill(s)` — identifies api-sourced
  days within the last 180 days that have no `garmin_data/source/` file. Returns
  sorted list oldest-first. `None` if complete. INTENTIONAL DIRECT READ.
- `app/panel_timer.py` — `source_backfill` added as fourth timer mode in
  `_mode_cycle`. Oldest-first pick (`days[:n_days]`), analogous to bulk.
  `GARMIN_SOURCE_BACKFILL=1` set only when `mode == "source_backfill"`.
  `_timer_run_source_backfill()` delegate added. Timer button text fixed:
  `"⏱  Timer: On"` when active (was missing), `"⏱  Syncing · N"` during sync.
- `compiler/build_manifest.py` — signature check for `_run_source_backfill`.

**Architecture:**
- Candidates are determined by the Controller (`timer_run_source_backfill`),
  not by the Collector — consistent with repair / quality / fill / bulk pattern.
- `_run_source_backfill()` reads `cfg.SYNC_DATES` directly — no internal
  candidate scan, no new quality log fields.
- `source/` Sole-Write-Authority unchanged: only `garmin_source_writer.write_source()`
  writes source files — backfill uses the same call as the live pipeline.

**What does not change:**
- `garmin_source_writer.py` — untouched
- `quality_log.json` — no new fields; existing entries updated as normal
- Regular GUI sync and `daily_update.py` — unaffected

**Test result:** `344 / 261 / 303 / 136 / 42 — all green, ruff 0 errors`

---

## v1.6.0.2 — Source Archive

Introduces the third data silo: `garmin_data/source/` stores the unmodified
API response for every day, permanently and before any pipeline processing.
`source_api_log.json` records fetch metadata per day (validator status,
endpoints, byte size). Mirror container extended to include the source section.
Mirror import extended to transfer source files to the target device.

**Motivation:** Garmin silently degrades historical intraday data resolution
over time. What is not saved today cannot be recovered later. `source/` is the
permanent, pipeline-independent record of what the Garmin API actually delivered.
`raw/` is derived from it and reproducible; `source/` is not.

**New modules:**
- `garmin/garmin_source_writer.py` — Sole Owner of `garmin_data/source/` and
  `source_api_log.json`. Leaf-Node: only `garmin_config` + stdlib. Two public
  functions: `write_source()` (called before validator, atomic write) and
  `update_log()` (called after validator, records status + endpoints). Both
  non-fatal — failures are logged as warnings, pipeline continues.

**Changed modules:**
- `garmin/garmin_config.py` — `SOURCE_DIR` and `SOURCE_API_LOG` constants added.
- `garmin/garmin_collector.py` — `_fetch_and_assess()` extended with two non-fatal
  call sites: `write_source()` before `validator.validate()`, `update_log()` after
  the critical check. Both wrapped in `try/except` — pipeline never blocked.
- `garmin/garmin_container.py` — `_SECTIONS` extended with `"source"`.
  `_classify_file()` extended to classify `garmin_data/source/**` into the
  `source` section. Existing containers without the section import silently.
- `garmin/garmin_import_mirror.py` — source section added to container import
  path: `list_files("source")`, `_analyse_source_delta_container()`,
  `_import_source_from_bytes()`. `dry_run` return dict extended with
  `source_to_copy`. Return dict extended with `source_copied`.
- `compiler/build_manifest.py` — `garmin_source_writer.py` in `SHARED_SCRIPTS`
  and `SCRIPT_SIGNATURES_BASE`.
- `tests/test_local.py` — new Section D (18 checks): `SOURCE_DIR` + `SOURCE_API_LOG`
  path derivation, `write_source` round-trip + overwrite + error cases, `update_log`
  round-trip + overwrite + multi-date, Leaf-Node AST check.

**Invariants:**
- `source/` contains exclusively live API responses. Bulk import never writes
  to `source/` — not even during backfill.
- Days without a `source/` file after the 180-day window cannot be recovered
  (Garmin degrades intraday resolution permanently beyond that boundary).
- `garmin_source_writer.py` is the sole write authority for `source/` and
  `source_api_log.json`. No other module writes to these paths.

**Windows note:** `os.fsync()` is silently ignored on Windows filesystems that
do not support it (`OSError` caught). `os.replace()` provides atomicity on all
platforms.

**Test result:** 339 / 261 / 303 / 128 / 42 — all green, ruff 0 errors

---

## v1.6.0.1 — Repository /src Layout

Structural refactoring — no logic changes, no new features.

All source files moved from repo root into `src/`. Repository root now contains
only `README.md`, `SECURITY.md`, and `requirements.txt`.

**What changed:**
- New `src/` folder — contains all modules, folders, scripts, and assets
- `README.md`, `SECURITY.md`, `requirements.txt` — remain in repo root
- `compiler/build.py` + `compiler/build_standalone.py` — README path updated:
  `root / "README.md"` → `root.parent / "README.md"` (README lives one level above `src/`)
- `compiler/build.py` + `compiler/build_standalone.py` — comments updated:
  `# compiler/ → Root/` → `# compiler/ → src/`
- `README.md` — all screenshot paths updated: `screenshots/` → `src/screenshots/`

**What did not change:**
- No module imports
- No `sys.path` anchors in pipeline modules
- No test paths
- No architectural invariants

**Test result:** 316 / 261 / 303 / 128 / 42 — all green, ruff 0 errors

---

## v1.6.0 — Home Tab & Daily Workflow Refactor

Complete redesign of the main window layout. The Settings sidebar is removed;
all panels move into a scrollable Settings tab. A new fixed top area shows
connection status, archive stats, and the device table at all times — visible
regardless of which tab is active. Daily actions (Sync, Mirror, Timer) are
permanently accessible without switching tabs.

**New modules:**
- `app/panel_home.py` — owns the fixed top area (connection indicators,
  archive status labels, device table) and the Home tab content (Dashboard
  viewer). Also owns the Daily Sync orchestration (gap detection → Garmin
  Sync → Context Sync → Create All), Mirror dialogs, and the Daily Actions
  button group.

**Changed modules:**
- `garmin_app_base.py` — `_build_ui()` rebuilt: Settings sidebar + Splitter
  removed; new fixed top (`_panel_home`) above a QTabWidget with three tabs:
  Dashboard / Files / Settings. Log height reduced to 90px. Default dashboard
  (`health_garmin`) and default XLSX (`overview_garmin`) selected on startup.
- `app/panel_connection.py` — `_conn_indicators` dict, all `_info_*` labels,
  and `_info_device_table` removed (moved to `panel_home`). `_set_indicator()`
  now delegates to `self._app._panel_home._conn_indicators`.
- `app/panel_archive.py` — `_refresh_archive_info()` `_update()` lambda
  retargeted from `panel_connection` to `panel_home`.
- `app/panel_timer.py` — `_timer_update_btn()` and countdown lambda retargeted
  to `self._app._panel_home._timer_btn`.
- `garmin_app_standalone.py` — `days_left` lambda retargeted to
  `self._app._panel_home._timer_btn`.
- `garmin_app_screenshot.py` — `_scan_dashboards()` retargeted to
  `self._panel_home._dash_combo` / `._dash_view`.
- `tests/test_qt_app.py` — `TestPanelConnection` indicator tests updated:
  `app_mock._panel_home._conn_indicators` pre-populated with real QLabel
  objects so `_set_indicator()` can call `setStyleSheet()` on real widgets.
- `version.py` — bumped to `1.6.0`.
- `ruff.toml` — added; `E501` and `W292` ignored globally. Per-file ignores
  for test files, entry points, and intentional Easter Egg style.

**Test result:** 316 / 261 / 303 / 128 / 42 — all green, ruff 0 errors

---

## v1.5.9 — Standalone EXE: --onedir Migration + Code-Hygiene

Replaces `--onefile` with `--onedir` for T3.1 (GUI standalone), eliminating
per-launch extraction to `%TEMP%\_MEIxxxxxx`. Startup time drops significantly.
T3.2 (`daily_update.exe`) stays `--onefile` — Task Scheduler launches are
infrequent and startup time is irrelevant there. Also fixes two real `NameError`
bugs found via `ruff`, cleans the entire codebase to `ruff check . → 0 errors`,
and removes zombie `export/` references from the build system. Additionally
upgrades the mobile landing page (`index.html`) to a single-page layout — both
dashboards are now embedded directly, making them accessible on OneDrive mobile
without broken relative links.

**Changed modules:**
- `compiler/build_standalone.py` — `build_exe()` gets `onedir` parameter;
  T3.1 uses `--onedir`, T3.2 stays `--onefile`. `cmd.append("--windowed")`
  replaces position-dependent `cmd.insert(3, ...)`. `build_combined_zip()`
  packs the `Garmin_Local_Archive_Standalone/` folder recursively; `daily_update.exe`
  remains flat in ZIP root. Abort with message if folder/EXE missing.
- `tests/test_build_output.py` — T3 checks updated for `--onedir` folder
  structure: `_T3_DIR`, `_T3_EXE`, `_T3_BUILT` use new paths; Section 7
  checks for `_internal/` and updated ZIP paths.
- `context/context_collector.py` — `prev_ds = dates[0]` initialised before
  `for` loop in `_split_into_segments()` — fixes `NameError` on first location
  segment change.
- `scheduler/daily_update.py` — `import json` added to top-level imports —
  fixes `NameError` in `_check_schema_migration()` and `_check_version()`.
- `garmin/garmin_collector.py` — `QUALITY_RANK` imported from `garmin_quality`
  facade (not directly from `quality._maint`). Duplicate import and `known_dates`
  unused variable removed.
- `garmin/quality/_stats.py` — unused `device_map = {}` removed.
- `app/panel_archive.py` — unused `total` variable removed; theme variable
  assignments split onto separate lines (E702).
- `compiler/build.py` — `export/` mkdir removed from `prepare_scripts_dir()`;
  unused `sep` and `scripts_dir` variables removed.
- `garmin_app.py` — `"export"` removed from `script_path()` subfolder list.
- `garmin_app_standalone.py` — `"export"` removed from `script_path()` subfolder list.
- `layouts/dash_layout_html.py` — duplicate `get_plotly_cdn()` definition removed (F811).
- `layouts/garmin_mobile_landing.py` — single-page embed: `_render_html()`
  accepts `dash_mobile` + `dash_sleep` parameters; `_read_dash()` extracts
  `<script>` tags from `<head>` + `<body>` content (drops `<style>` to prevent
  CSS override); dashboard buttons switch inline views via JS; `html` element
  gets explicit dark background. `write_index_html()` also triggered from
  `panel_outputs.py` after "Create Dashboards" — ensures fresh dashboard content.
- `app/panel_outputs.py` — `write_index_html()` called in `on_done` after
  `_scan_dashboards()` to regenerate `index.html` with freshly built dashboards.
- `dashboards/dash_runner.py` — `# noqa: E731` on lambda noop.
- `dashboards/health_garmin_html-json_dash.py` — `# noqa: F841` on `vo2_raw`.
- `ruff.toml` (new) — `per-file-ignores` for `garmin_quality.py` (F401),
  `tests/*` (E712, E402, E702, E731, F841), entry points (E402), `tools/*` (E402),
  `garmin_extended_anaysis.py` (E701, F841, B, SIM),
  `sleep_recovery_context_dash.py` (E701).
- `scheduler/daily_update.py` — `yesterday` unused variable removed.
- `version.py` — `APP_VERSION` → `"1.5.9"`.

**Test result:** 316 / 261 / 303 / 128 / 42 — all green

---

## v1.5.8.1 — Mobile Landing Page

Adds a local mobile landing page (`index.html`) that is automatically
generated in `BASE_DIR/dashboards/` after every sync and on app start.
The page shows archive status, device table, and links to the two main
dashboards — readable in any mobile browser via local file access.

**New modules:**
- `layouts/garmin_mobile_landing.py` — generates `index.html` with archive
  status and device table embedded as a JS variable (`window.__GLA_STATUS__`).
  No `fetch()` — works with `file://` protocol. `write_index_html(base_dir)`
  always regenerates; `ensure_index_html(base_dir)` writes only if absent.

**Changed modules:**
- `app/panel_archive.py` — `_refresh_archive_info()` calls
  `write_index_html(base_dir)` after every refresh.
- `garmin_app_base.py` — `QTimer.singleShot(400, self._ensure_mobile_landing)`
  added to `__init__`. New method `_ensure_mobile_landing()` writes
  `index.html` on app start if not yet present.
- `compiler/build_manifest.py` — `layouts/garmin_mobile_landing.py` added
  to `SHARED_SCRIPTS` and `SCRIPT_SIGNATURES_BASE`.

**Test result:** 316 / 261 / 303 / 128 / 42 — all green (unchanged)

---

## v1.5.8 — In-App File Viewer

Third tab ("Files") added to the existing `QTabWidget` (Tab 1 "Actions",
Tab 2 "Dashboards"). Renders XLSX dashboard output directly inside the app
via openpyxl + `QWebEngineView`. Sheet selector appears automatically for
multi-sheet files. Chart sheets (`- Chart` suffix) are filtered out — only
data sheets shown. Sleep phase bar enhanced with per-cell letters (D/L/R/A)
in contrast color. No new Python dependencies — openpyxl and PyQt6-WebEngine
already in stack.

**Changed modules:**
- `garmin_app_base.py` — Tab 3 "Files" added to `QTabWidget`. `QComboBox`
  (`_xlsx_combo`) scans `dashboards/*.xlsx` on tab switch via `_on_tab_changed()`.
  Second `QComboBox` (`_sheet_combo`) for sheet selection — hidden for
  single-sheet files, visible for multi-sheet. `QWebEngineView` (`_xlsx_view`)
  renders selected sheet as HTML. "Open File" button calls `os.startfile()`.
  `_render_sheet()` writes HTML to `%TEMP%/gla_xlsx_view.html` and loads via
  `setUrl()` — avoids `setHtml()` stale-render on large sheets.
  Single-char columns (D/L/R/A phase bar) detected automatically and rendered
  with `width:10px` in HTML. `_right_tabs` stored as `self._right_tabs`.
- `app/panel_outputs.py` — `_scan_xlsx_files()` called after `_scan_dashboards()`
  in `on_done` — Tab 3 refreshes automatically after dashboard build.
- `garmin_app_screenshot.py` — `_scan_xlsx_files()` override: loads
  `DEMO_XLSX_HTML` (10 demo rows: Date, Steps, Resting HR, Body Battery,
  Sleep, Quality) into Tab 3. No file I/O. Docstring updated.
- `layouts/dash_plotter_excel.py` — `_write_sleep_sheet()`: every phase-bar
  cell now contains a letter (D/L/R/A) in contrast color. Phase-bar column
  width reduced from 1.5 to 1.0.
- `tests/test_qt_app.py` — `_xlsx_combo` + `_xlsx_view` added to
  `test_all_panels_created`.

**What does not change:**
- Tab 1 and Tab 2 — unchanged
- Dashboard build pipeline — no changes to specialists or plotters
- JSON workflow — Open Folder in Tab 1 remains the access path
- No new Python dependencies

**Test result:** 316 / 261 / 303 / 128 / 42 — all green

**Mirror Fixes**

Two bugs fixed in the mirror pipeline, no new version.

**T2 Mirror — cryptography hidden imports:**
`compiler/build.py` was missing five `--hidden-import` entries for
`cryptography.hazmat` submodules (`kdf.pbkdf2`, `kdf.hkdf`,
`ciphers.aead`, `hmac`, `hashes`). All are imported lazily inside
functions in `garmin_container.py` — PyInstaller did not detect them
automatically. Result: T2 Mirror returned `0 files packed, 1 errors`
while T1 and T3 worked correctly.

**device_table.json added to mirror container:**
`garmin_container._classify_file()` extended to include
`device_table.json` in the `quality_log` section alongside
`quality_log.json`. `unlock_meta()` updated to extract
`quality_log.json` by explicit key instead of `next(iter())`.
`garmin_import_mirror._run_import_container()` gains Step 8:
`_restore_device_table()` writes `device_table.json` from the
fulfilled order to `garmin_data/log/` on the target device. Silent
if absent (older containers).

**Changed files:**
- `compiler/build.py` — 5 hidden-imports added for `cryptography.hazmat`
- `garmin/garmin_container.py` — `_classify_file()`, `unlock_meta()`
- `garmin/garmin_import_mirror.py` — `_run_import_container()`, `_restore_device_table()` (new)

---

## v1.5.7.2 — Legacy Quality Label Cleanup

Removes all remaining references to the old `high / medium / low` quality label
system from productive code. The `high / standard / failed` system introduced in
v1.5.7 was complete in logic but still had stale strings in docstrings, a
dead filter branch, and a now-obsolete config constant. No behavior changes.

**Changed modules:**
- `garmin/garmin_collector.py` — `_fetch_and_assess()` docstring: label
  string updated to `"high" | "standard" | "failed"`.
- `garmin/quality/_scan.py` — `get_low_quality_dates()`: docstring, filter
  condition (`q in ("low", "failed")` → `q == "failed"`), and log message
  updated. Dead `"low"` branch removed — `assess_quality()` never returns
  `"low"` since v1.5.7.
- `garmin/quality/_stats.py` — `get_archive_stats()` docstring: `medium int`
  and `low int` entries replaced with `standard int`.
- `garmin/garmin_config.py` — `LOW_QUALITY_MAX_ATTEMPTS` constant and its
  3-line comment block removed. Was kept for test backward-compatibility;
  no longer needed.
- `tests/test_local.py` — `check("LOW_QUALITY_MAX_ATTEMPTS = 3", ...)` removed
  from Section 1. Section 4 loop already hardcoded in a prior session.

**Test result:** 316 / 261 / 303 / 128 / 42 — all green

---

## v1.5.7.1 — Mirror Import Patch

Fixes two gaps in `garmin_import_mirror.py` discovered during the v1.5.7
architecture review. Both import paths now correctly extract and forward
`device_id` / `device_name` from raw files to `_upsert_quality` — imported
days are no longer written with `device_id = None` regardless of device info
present in the raw data. The backfill on next Garmin sync still resolves
any entries already imported without device info, so no data loss occurs.

**Changed modules:**
- `garmin/garmin_import_mirror.py` — new private helper `_extract_device(raw)`.
  Extracts `device_id` + `device_name` from
  `training_status → mostRecentTrainingStatus → recordedDevices[0]`.
  Mirrors `garmin_collector` device lookup — no `latestTrainingStatusData` Keys
  fallback. Both `_import_raw_from_bytes` (container path) and `_import_raw_folder`
  (deprecated folder fallback) now call `_extract_device()` and pass the result
  to `_upsert_quality`. `prev_high` intentionally not forwarded — mirror import
  has no prior-day context.

**Test result:** 317 / 261 / 303 / 128 / 42 — all green

---

## v1.5.7 — Quality System Redefinition

Replaces the `high / medium / low` quality label system with `high / standard / failed`.
Archive analysis showed that 2492 of 2725 entries were `medium` — the label was
factually incorrect. The new `standard` label describes what the device actually
delivers: full daily data without intraday. Device identity (`device_id`,
`device_name`) is now stored per entry, sourced from
`training_status → recordedDevices`. A `device_table.json` written after each
sync drives a new device breakdown table in the GUI. Startup integrity check
now correctly uses the configured data directory instead of the default path.

**New files:**
- `garmin_data/log/device_table.json` — written by `garmin_quality` after each
  sync. Read directly by `panel_archive` (INTENTIONAL DIRECT READ). JSON array
  sorted by `date_to` descending; `__total__` row at end filtered by GUI.

**Changed modules:**
- `garmin/quality/_assess.py` — `assess_quality()`: `medium`/`low` → `standard`.
  Sleep-distinction removed (was only needed for medium vs. low).
- `garmin/quality/_maint.py` — `QUALITY_RANK = {"high": 2, "standard": 1, "failed": 0}`
  (public, no leading underscore). `_upsert_quality()`: `device_id` + `device_name`
  parameters added; `standard` recheck logic: `day_age < 180 AND prev_high`.
  `record_attempt()`: `device_id` + `device_name` + `prev_high` forwarded.
  New `set_unknown_device_name(data, name)`: sets `device_name` on all entries
  with `device_id = None`. Returns count updated.
- `garmin/quality/_io.py` — on-load migration: `device_id = None` + `device_name = ""`
  added to entries missing these fields. New `save_device_table(data)`: groups
  entries by `device_id`, writes `device_table.json` atomically.
- `garmin/quality/_stats.py` — counts: `medium`/`low` → `standard`.
- `garmin/garmin_quality.py` — facade exports: `QUALITY_RANK` (was `_QUALITY_RANK`),
  `save_device_table`, `set_unknown_device_name` added.
- `garmin/garmin_config.py` — `INTRADAY_RETRY_WINDOW_DAYS = 180` added.
  `DEVICE_TABLE_FILE = LOG_DIR / "device_table.json"` added.
- `garmin/garmin_collector.py` — `_should_write`: `("high", "standard")`.
  Fetch loop: `device_id`/`device_name` lookup from `recordedDevices`.
  `prev_high` lookup per day. Retry window uses `cfg.INTRADAY_RETRY_WINDOW_DAYS`.
  `_QUALITY_RANK` local dict removed → `from quality._maint import QUALITY_RANK`.
  `_run_self_healing()`: recheck only on `failed`.
  `run_import()`: skip condition `("high", "standard")`.
  Backfill (Step 5b in `main()`): entries with `device_id = None` resolved from
  raw files on first run. 881 entries set (fenix 7X + fenix 5x).
- `garmin/garmin_import_mirror.py` — `_QUALITY_RANK`: `{"high": 2, "standard": 1, "failed": 0}`.
- `app/garmin_app_controller.py` — `check_integrity()`: sets `GARMIN_OUTPUT_DIR`
  from `s["base_dir"]` and reloads `garmin_config` before check. Fixes false
  positives when configured data directory differs from default.
- `app/panel_archive.py` — device table rendered in `_refresh_archive_info()`.
  Double-click on "unknown" row opens `QInputDialog` → calls
  `set_unknown_device_name()` → saves log + device table → refreshes.
  `_check_failed_days_popup`: filter `== "failed"` (was `in ("failed", "low")`).
- `app/panel_connection.py` — `_QCOLORS`: `"standard"` replaces `"medium"`/`"low"`.
  `_info_qdots` loop: `("standard", "std")`. Row 3: `QTableWidget` 6 columns
  (From / To / Device / High / Standard / Total). All columns `ResizeToContents`.
- `garmin_app_screenshot.py` — demo values updated for new label set.
- `tests/test_local.py` — all `medium`/`low` expectations updated to `standard`.
  New baseline: 317 checks.
- `tools/migrate_quality_reclassify_v2.py` — one-time migration script.
  2727 entries: 218 high → unchanged, 2509 medium/low → standard. Run before
  session start.

**Known devices in archive:**
- fenix 7X Sapphire Solar (ID: 3425438179) — 2025-03-10 → 2026-06-06
- fenix 5x (ID: 3952922857) — 2024-01-01 → 2025-03-02
- vívoactive 3 era (device_id = None) — 2018-12-19 → ~2024

**Test result:** 317 / 261 / 303 / 128 / 42 — all green

---

## v1.5.6.3 — Code Quality Patch

Maintenance release addressing seven findings from two independent code reviews
of v1.5.6.1 (Claude direct review + Gemini blind review). No new features, no
pipeline changes, no user-visible behaviour changes. One real behaviour change:
the validator now returns `critical` instead of `ok` when its schema file is
missing — pipeline already handles `critical` (day flagged for recheck, no
data lost).

The largest change architecturally is F4: the `_STOP_EVENT` monkey-patching
via `module.__dict__` is replaced by explicit module-level setters
(`set_stop_event(ev)`) on both `garmin_collector` and `garmin_api`. The
collector is now the stop orchestrator — it distributes the event to
`garmin_api`. The Standalone GUI no longer needs to know about `garmin_api`.

**Changed modules:**
- `garmin/garmin_collector.py` — `_QUALITY_RANK` removed (now imported from
  `quality._maint`). `_STOP_EVENT` global removed; `_stop_event` module
  variable + `set_stop_event(ev)` added; setter distributes to `garmin_api`.
  `main(stop_event=None)` and `run_import(..., stop_event=None)` accept and
  register the event.
- `garmin/garmin_api.py` — `_STOP_EVENT` global removed; `_stop_event` +
  `set_stop_event(ev)` added (same pattern as collector). 429 rate-limit
  handler reads `_stop_event` directly instead of `globals().get()`. Module
  docstring updated.
- `garmin/garmin_validator.py` — Fail-Open → Fail-Closed: schema absent now
  returns `critical` with a `missing_required` issue on `field: "schema"`,
  not `ok`.
- `garmin/garmin_normalizer.py` — `log.warning()` added in `summarize()` when
  `sleepTimeSeconds` is `None` (structurally absent). `None`-trigger only;
  `0` is a legitimate value (no sleep recorded) and stays silent.
- `app/garmin_app_controller.py` — three `INTENTIONAL DIRECT READ` comments
  extended with the `os.replace()` atomicity rationale (reader always sees
  either the old or the new complete file).
- `app/panel_archive.py` — `INTENTIONAL DIRECT READ` comment added to
  `_check_failed_days_popup()` quality_log.json read (was undocumented).
- `garmin_app_standalone.py` — `module.__dict__["_STOP_EVENT"]` double
  injection (collector + garmin_api) replaced by
  `module.main(stop_event=effective_stop)`. The GUI no longer references
  `garmin_api` directly.
- `scheduler/daily_update.py` — `SETTINGS_FILE` literal and local
  `DEFAULT_SETTINGS` removed. `_load_settings()` delegates to
  `garmin_app_settings.load_settings()` (lazy import after `_setup_paths()`)
  and filters to `_DAILY_SETTINGS_KEYS` — the eight fields the scheduler
  actually uses. Removed keys (`sync_mode`, `timer_*`, `mirror_dir`,
  `date_from/to`, `sync_auto_fallback`) were either ignored by `_build_env`
  or never read.
- `docs/REFERENCE_GARMIN.md` — `set_stop_event(ev)` documented for both
  `garmin_api` and `garmin_collector`. `_is_stopped()` description updated.

**Test changes:**
- `tests/test_local.py` Section 6: `_STOP_EVENT` direct assignment replaced
  by `set_stop_event(ev)`. Two new checks verify cross-module distribution
  (collector → garmin_api) and bilateral clearing on `set_stop_event(None)`.
  Explicit cleanup at section end against state leak.
- `tests/test_local.py` Section 9: F6 fail-closed test added with guaranteed
  schema restore via `reload_schema()`.

**What does not change:**
- Pipeline behaviour — identical (F6 only affects schema-absent edge case)
- Quality log format — unchanged
- 429 self-stop chain — preserved, same event object across both modules
- Subprocess mode (T1/T2) — `stop_event=None`, behaviour identical to before
- User-visible behaviour — unchanged

**Test result:** 316 / 261 / 303 / 128 / 42 — all green

---

## v1.5.6.2 — assess_quality Fix + Retroactive Migration

Bug fix in `assess_quality()`: the inner condition `if has_sleep or has_steps:`
was always True when reached via `has_steps`, making `return "low"` unreachable.
Days with only `totalSteps` and no sleep or restingHR were silently classified
as `medium`. Fixed to `if has_sleep or has_hr_resting:`. One new test case added.
Standalone migration script provided for retroactive correction of existing entries.

**New modules:**
- `tools/migrate_quality_reclassify.py` — standalone migration script. Reads
  `quality_log.json`, re-runs `assess_quality()` on all `medium` entries, corrects
  any that now return `"low"`. Creates timestamped backup before writing.
  Run once with app closed. Not in `build_manifest.py` — one-time tool.
- `tools/extract_device_per_day.py` — analysis tool. Extracts recorded device per
  day from all raw files. Output: CSV + console summary (device, days, avg/min/max KB).
  Used for archive-quality analysis. Not in `build_manifest.py`.

**Changed modules:**
- `garmin/quality/_assess.py` — one-line fix: `if has_sleep or has_steps:` →
  `if has_sleep or has_hr_resting:`. Steps alone no longer sufficient for `medium`.
- `tests/test_local.py` — one new check: `assess: steps-only → low`.

**Note:** Migration script ran against live archive — 0 entries corrected. The
specific bug pattern (steps-only, no sleep, no restingHR) does not occur in this
archive because Garmin always includes sleep and stress blocks. Fix remains correct
for archives where the pattern may occur.

**Test result:** 310 / 261 / 303 / 128 / 42 — all green

---

## v1.5.6.1 — Encrypted Mirror Container

Replaces the plain mirror folder with a single encrypted container file (`mirror.gla`).
Health data on USB, NAS, or a cloud folder of choice is unreadable without the password.
No cloud dependency, no third-party service — extends the local-first philosophy to transport.

**New modules:**
- `garmin/garmin_container.py` — Sole Owner of `mirror.gla`. Section-based AES-256-GCM
  container with independent encrypted sections (quality_log, raw, summary, context).
  Key derivation: PBKDF2-HMAC-SHA256 (600,000 iterations) → master key → HKDF-Expand →
  per-section keys. Plaintext header authenticated via HMAC-SHA256. Atomic writes via
  `mirror.gla.tmp` → `fsync()` → `os.replace()`. API: `lock()`, `unlock_meta()`,
  `fulfill_order()`, `is_container()`, `list_files()`.

**Changed modules:**
- `garmin/garmin_mirror.py` — delegates to `garmin_container.lock()` instead of
  `shutil.copy2()`. `password` parameter added. `_collect_files()`, `_remove_empty_dirs()`,
  `_run_spot_check()`, `_write_mirror_meta()` removed — superseded by container logic.
  `is_reachable()` now checks parent directory existence (container file may not exist yet
  on first mirror). `is_import_ready()` uses `garmin_container.is_container()`.
- `garmin/garmin_import_mirror.py` — reads via `garmin_container.unlock_meta()` and
  `fulfill_order()`. `list_files()` used for context delta analysis (header-only, no
  decryption). Summary fast-path: if `schema_version` matches, summary taken from container;
  otherwise `summarize()` regenerated on target. Plain folder fallback retained for
  v1.5.6 compatibility (`detect_source()` dispatches). `password` parameter added.
  Dead import (`garmin_config`) removed.
- `app/panel_archive.py` — `MirrorPasswordDialog` added (password entry + optional WCM
  save checkbox). `_on_mirror()`: WCM lookup first, dialog if not stored, password forwarded
  to `run_mirror()`. `_on_import_mirror()`: always manual password dialog (no WCM),
  password forwarded to `run_import_mirror()`. Spot-check output removed from log.
  Module-level WCM helpers: `_archive_load_mirror_password()`, `_archive_save_mirror_password()`.
- `compiler/build_manifest.py` — `garmin_container.py` added to `SHARED_SCRIPTS` and
  `SCRIPT_SIGNATURES_BASE`.
- `tests/test_local.py` — Section C rewritten for container model. `_collect_files`,
  `_remove_empty_dirs`, `copied/skipped/deleted` tests replaced by container round-trip
  tests: `is_reachable`, `is_import_ready`, `run_mirror` → `mirror.gla`, `is_container`.
  `sys.modules` stubs for `version` + `garmin_normalizer` added (test path isolation).

**What does not change:**
- Import protocol from delta analysis onward — identical to v1.5.6
- Pipeline entry point (`summarize()`), sole owner principle, all existing invariants
- No new package dependencies (`cryptography` already required)
- `garmin_writer`, `garmin_quality`, `context_writer` — unmodified

**Compatibility:** Plain mirror folder (v1.5.6 format) remains importable for one release
cycle via folder fallback in `garmin_import_mirror.py`. Folder support will be removed
in a future version.

**Post-release fixes (Session 2):**
- `garmin_app_standalone.py` — Splash Screen vollständig entfernt (war als "removed"
  dokumentiert aber noch aktiv). `__main__`-Block auf 4 Zeilen reduziert.
  `QEventLoop`-Blockade entfällt — T3.1 startet direkt ohne Hänger.
- `garmin_app_base.py` — `_splash_base_path()` + `build_splash_pixmap()` gelöscht.
  Kein toter Code mehr.
- `compiler/build_manifest.py` — `ASSET_FILES` (splash_base.png) entfernt.
  `is_import_ready` aus Mirror-Signaturliste entfernt.
- `compiler/build_standalone.py` — `ASSET_FILES`-Loop entfernt. cryptography
  Hidden Imports vervollständigt: `.kdf.pbkdf2`, `.kdf.hkdf`, `.hashes`, `.hmac`,
  `.ciphers.aead`, `cryptography.hazmat.backends`, `cryptography.exceptions` —
  behebt `cannot import name 'hmac'` und `No module named kdf` in T3.
- `compiler/build.py` — `ASSET_FILES`-Loop entfernt.
- `garmin/garmin_mirror.py` — `is_import_ready()` gelöscht (toter Code).
- `app/panel_archive.py` — `_startup_mirror_check()`: Import-Button immer aktiv,
  `is_import_ready`-Pfad-Check entfernt. `_on_import_mirror()`: `QFileDialog.
  getOpenFileName` statt gespeichertem `mirror_dir` — Gerät 2 kann `.gla` direkt
  per Datei-Picker laden, ohne Mirror-Pfad konfigurieren zu müssen.
- `garmin/garmin_import_mirror.py` — Pfad-Bug behoben: Raw-Dateien liegen flach
  (`garmin_data/raw/garmin_raw_YYYY-MM-DD.json`), Import-Code erwartete fälschlich
  einen Unterordner pro Tag. Alle vier betroffenen Key-Ausdrücke korrigiert
  (`raw_rel_paths`, `summary_rel_paths`, `raw_rel`, `sum_rel`). Ohne Fix:
  0 raw imported, 199 errors. Nach Fix: 197 raw imported, 0 path errors.

**Test result:** 311 / 261 / 303 / 128 / 42 — all green

---

## v1.5.6 — Mirror Import

Multi-device support via selective import from a mirrored archive. A second device
running GLA can import raw days and context files from a mirror folder created by the
primary device. Only days that are missing or have better quality than the local archive
are imported. Summary files are always regenerated locally — schema version conflicts
are structurally eliminated.

**New modules:**
- `garmin/garmin_import_mirror.py` — Sole Owner of the mirror import operation.
  Reads `mirror_meta.json` for version checks. Quality-log-based delta analysis:
  raw days imported by rank (`high` > `medium` > `low` > `failed`), downgrade
  protected via `_upsert_quality()`. Context files: source wins (overwrite existing).
  Pipeline entry at `summarize()` — `normalize()` skipped (raw already normalized).
  Dry-run mode returns delta counts before import. Returns
  `{"raw_copied", "raw_skipped", "context_copied", "errors", "ok"}`.

**Changed modules:**
- `garmin/garmin_mirror.py` — writes `mirror_meta.json` after successful `run_mirror()`
  (`ok=True` only). New public function `is_import_ready(mirror_dir)` — returns `True`
  if folder is reachable and contains `mirror_meta.json`. Internal `_write_mirror_meta()`
  is atomic and non-fatal on error.
- `context/context_writer.py` — new `write_file(dest_path, data)` function. Atomic
  write via temp file + `os.replace()`. Preserves sole-write-authority for `context_data/`
  when called from `garmin_import_mirror`.
- `compiler/build_manifest.py` — `garmin_import_mirror.py` added to `SHARED_SCRIPTS`
  and `SCRIPT_SIGNATURES_BASE`.
- `app/panel_archive.py` — new `_on_import_mirror()` method. Dry-run dialog shows delta
  before import. Background thread, timer pause/resume (same pattern as Bulk Import).
  `_startup_mirror_check()` extended to also set Import from Mirror button state.
- `app/panel_connection.py` — `_import_mirror_btn` widget added.
  `set_import_mirror_button_state()` accessor added (same pattern as mirror/restore buttons).

**What does not change:**
- `garmin_writer`, `garmin_quality`, `garmin_mirror` core logic — unmodified
- `normalize()` — never called during mirror import
- No new package dependencies

**Additional changes (post-build fixes):**
- `garmin_app.py` + `garmin_app_standalone.py` — Splash Screen removed.
  `QEventLoop`, `processEvents()`, and `QThread.msleep()` all tested — none
  rendered reliably on Windows with background thread dispatching active.
  `build_splash_pixmap()` remains in `garmin_app_base.py` as reserve.
- `app/panel_connection.py` — "Clean Archive" button removed (legacy relikt).
  `_clean_archive()` in `panel_archive.py` retained as inactive code.
- `app/panel_archive.py` — `_startup_mirror_check()` made fully non-blocking
  (no `join()`) to prevent startup delay on network mirror paths.

**Test result:** 319 / 261 / 303 / 128 / 42 — all green

---

## v1.5.5.5 — Sync Mode Input Validation & Daily Update Fix

Two targeted fixes for the same failure chain. `daily_update.py` set
`GARMIN_SYNC_MODE = range` on both branches of `_build_env()` — including
the normal "up to date" path. `garmin_sync.py` crashed with `ValueError`
if `SYNC_FROM` / `SYNC_TO` were empty strings, because `garmin_config.py`
only applies its default when the ENV key is entirely absent.

**Changed modules:**
- `scheduler/daily_update.py` — `_build_env()`: both branches now set
  `GARMIN_SYNC_MODE = "recent"`. `GARMIN_SYNC_START` and `GARMIN_SYNC_END`
  removed from the ENV dict. Invariant documented in comment:
  `# daily_update setzt immer recent — nie range oder auto`.
  Gap-detected date range is used for logging only; the collector determines
  the fetch window via `GARMIN_DAYS_BACK`.
- `garmin/garmin_sync.py` — new `ConfigurationError` exception class.
  `resolve_date_range()` `range`-branch: `date.fromisoformat()` calls wrapped
  in `try/except (ValueError, TypeError)` — raises `ConfigurationError` with a
  human-readable message before any API call is made.

**Test result:** 319 / 261 / 303 / 128 / 42 — all green

---

## v1.5.5.4 — Test Infrastructure Consolidation + Maps Logging + AST-Guard

Duplicate test-tracking boilerplate extracted from four manual test scripts
into a shared `tests/support.py` module. All four suites now import `check()`,
`section()`, and `summary()` as free functions — no inline implementation.
Summary output unified to a single format. Four Maps modules gain `log.warning()`
in their `_read_field()` except-blocks — previously silent JSON/OS errors are now
observable. New AST-based regression guard in `test_qt_app.py` verifies that
`scheduler/daily_update.py` stays GUI-free.

**New modules:**
- `tests/support.py` — shared test runner: `check()`, `section()`, `summary()`.
  Free functions, no class wrapper. Import via `from support import check, section, summary`.

**Changed modules:**
- `tests/test_local.py` — imports from `support.py`. Inline boilerplate removed.
  Local variable `summary` → `summary_data` (collision with imported `summary()`).
  Summary format unified to Option A.
- `tests/test_local_context.py` — imports from `support.py`. Inline boilerplate removed.
  Summary format unified.
- `tests/test_dashboard.py` — imports from `support.py`. Inline boilerplate removed.
  Summary format unchanged (already Option A).
- `tests/test_app_logic.py` — imports from `support.py`. Inline boilerplate removed.
  Summary format unified.
- `maps/weather_map.py` — `import logging`, `log = logging.getLogger(__name__)`,
  `except`-block extended with `log.warning(f"weather_map: could not read {f}: {e}")`.
- `maps/pollen_map.py` — same treatment as `weather_map.py`.
- `maps/brightsky_map.py` — same treatment as `weather_map.py`.
- `maps/airquality_map.py` — same treatment as `weather_map.py`.
- `tests/test_qt_app.py` — new test `test_daily_update_gui_free` in `TestQtSmoke`.
  AST-based guard: verifies `scheduler/daily_update.py` contains no GUI imports
  (tkinter, PyQt6, PyQt5, PySide6, PySide2).

**Test result:** 319 / 261 / 303 / 128 / 42 — all green

---

## v1.5.5.3 — Unified Date Parser

Duplicate inline date-parsing code eliminated across three quality sub-module
functions. A new shared helper `extract_date_from_filename()` in `garmin_utils.py`
replaces four identical `try/except`-wrapped `date.fromisoformat(f.stem.replace(...))`
blocks in `_scan.py` and `_maint.py`. Leaf-node invariant preserved — only stdlib
imports. Five new checks added to `test_local.py` Sektion 8.

**Changed modules:**
- `garmin/garmin_utils.py` — new `extract_date_from_filename(path, prefix)`.
  Returns `date | None`. No exception propagation. Default prefix `"garmin_raw_"`.
  Added `from pathlib import Path` import.
- `garmin/quality/_scan.py` — `_backfill_quality_log()` and `get_low_quality_dates()`
  use `extract_date_from_filename()`. `ValueError` removed from `get_low_quality_dates`
  except-clause — date parsing no longer raises there.
- `garmin/quality/_maint.py` — `cleanup_before_first_day()` uses
  `extract_date_from_filename()` for both raw/ (default prefix) and summary/
  (`prefix="garmin_"`). Both `try/except ValueError` blocks removed.
- `tests/test_local.py` — 5 new checks in section 8: valid raw, valid summary
  with explicit prefix, invalid format → None, wrong prefix → None, str path works.

**Test result:** 319 / 261 / 303 / 128 / 41 — all green

---

## v1.5.5.2 — Splash Screen + Quality Log Transaction API

Splash screen added to both GUI entry points. Appears immediately after PyQt6
initializes — version number and animated progress bar painted dynamically at
runtime onto a base image. No manual asset update required on future releases.
Internally, quality log writes are now atomic: `record_attempt()` replaces the
scattered `_upsert_quality + _save_quality_log` call pattern in the collector.

**Changed modules:**
- `garmin_app_base.py` — new module-level functions `_splash_base_path()` and
  `build_splash_pixmap(version)`. Shared by both entry points. Paints title,
  version, and progress bar track onto `screenshots/splash_base.png` at runtime.
- `garmin_app.py` — `__main__` block: `QSplashScreen` + `QProgressBar` with
  2.5s minimum display time via `QEventLoop`
- `garmin_app_standalone.py` — identical to `garmin_app.py` (explicit)
- `compiler/build_manifest.py` — new `ASSET_FILES` list for optional build assets
- `compiler/build_standalone.py` — iterates `ASSET_FILES` for `--add-data`;
  duplicate hardcoded splash block removed
- `compiler/build.py` — iterates `ASSET_FILES` instead of hardcoded splash path
- `garmin/quality/_maint.py` — new `record_attempt()`: atomically calls
  `_upsert_quality` + `_save_quality_log` as a single unit. Caller must hold
  `QUALITY_LOCK`. Lazy import of `_save_quality_log` avoids cross-module cycle.
- `garmin/garmin_quality.py` — `record_attempt` added to facade re-exports
- `garmin/garmin_collector.py` — three `_upsert_quality + _save_quality_log`
  pairs replaced with `record_attempt()`. Downgrade-bulk path kept as direct
  call (`# INTENTIONAL DIRECT CALL`) — manual recheck/attempts patch after
  upsert makes atomic wrapper unsuitable there.

**New assets:**
- `screenshots/splash_base.png` — base image (frame without text); painted at runtime

**Test result:** 314 / 261 / 303 / 128 / 41 — all green

---

## v1.5.5.1 — Quality Module Refactoring

`garmin_quality.py` (~934 lines) converted to a facade. Implementation split into five sub-modules under `garmin/quality/`. All callers remain unchanged — the facade re-exports every public symbol identically.

**New modules:**
- `garmin/quality/__init__.py` — package init, empty
- `garmin/quality/_io.py` — Load, Save, Checksum, Defective log, `_safe_get`, `_parse_device_date` alias
- `garmin/quality/_assess.py` — `assess_quality`, `assess_quality_fields`
- `garmin/quality/_scan.py` — `get_low_quality_dates`, `_backfill_quality_log`
- `garmin/quality/_maint.py` — `_QUALITY_RANK`, `_upsert_quality`, `_set_first_day`, `cleanup_before_first_day`
- `garmin/quality/_stats.py` — `get_archive_stats`

**Changed modules:**
- `garmin/garmin_quality.py` — converted to facade; all logic delegated to sub-modules via flat imports (`from quality._io import ...`). `QUALITY_LOCK` remains here — never in sub-modules.
- `compiler/build_manifest.py` — six new entries in `SHARED_SCRIPTS`; signature check for `garmin_quality.py` updated to `from quality._maint import` + `QUALITY_LOCK`.

**Architecture note:** Sub-modules use flat imports (`from quality._io import ...`, not relative `from ._io import ...`) because `garmin/` is on `sys.path` directly — same pattern as `context/`, `maps/`, `dashboards/`.

**Test result:** 314 / 261 / 303 / 128 / 41 — all green · T2 + T3 build clean · GUI verified

---

## v1.5.5 — Content Validation & Backup Hardening

Three independent improvements to integrity detection, UI feedback, and mirror verification.

**Changed modules:**
- `garmin/garmin_quality.py` — `_compute_checksum()` extended from 2 to 4 fields (`date`, `write`, `quality`, `source`). `_compute_checksum_legacy()` added as migration bridge (TODO: remove after v1.6): on first load after upgrade, a legacy-algorithm match is detected and treated as a planned migration — no restore, no warning, new checksum written on next save. `med → medium` migration removed (obsolete since v1.2.0, all archives already migrated).
- `garmin/garmin_mirror.py` — CRC32 spot-check after copy phase: up to 10 random files compared between source and mirror. Result added to return dict as `spot_check: {"sampled": N, "mismatches": M}`. New helper `_run_spot_check()`. `import random`, `import zlib` added.
- `app/panel_archive.py` — `_refresh_archive_info()` now evaluates `stats["integrity_warnings"]` and sets `_integrity_warning_lbl` in `PanelConnection` (widget already existed, was never populated). Mirror log output extended with spot-check result when mismatches > 0.
- `tests/test_local.py` — `med → medium` migration test removed. `source=legacy` migration test fixed (direct file write, no `_save` → no checksum conflict). Section A `_data_save` extended with `source` field.
- `tests/test_local_context.py` — Section A `_data_save` extended with `source` field (same fix as `test_local.py`).

**Test result:** 314 / 261 / 303 / 128 / 41 — all green

---

## v1.5.4.4 — Auth Flow Cleanup, Fresh Archive Fixes & Architecture Hygiene

Three independent fix groups, each separately releasable.

**Step a — Architecture Repair:**
- `app/panel_archive.py`: `do_delete()` now delegates to `garmin_quality.cleanup_before_first_day()` — fixes ownership violation (direct write to `quality_log.json` without `QUALITY_LOCK`, without backup trigger). Dialog and file list preview unchanged.
- `app/garmin_app_controller.py`: Timer direct reads of `quality_log.json` documented as intentional exceptions (`INTENTIONAL DIRECT READ` comment in `timer_run_repair`, `timer_run_bulk_recheck`, `timer_run_quality`).
- `docs/REFERENCE_GARMIN.md`: New `§ Documented Exceptions` section — three intentional invariant deviations documented: `regenerate_summaries.py`, `garmin_validator` → `garmin_config`, Controller timer reads.

**Step b — Fresh Archive Fixes:**
- `app/panel_outputs.py`: `_on_import_done()` wrapper pops `GARMIN_IMPORT_PATH` from `os.environ` after bulk import — prevents T3 timer from re-entering import path on next cycle.
- `garmin/garmin_collector.py`: `run_import()` updates `first_day` after bulk import if GDPR export predates device history — guard: only when `ok > 0`.
- `garmin/garmin_quality.py`: `get_archive_stats()` uses `first_day` as range start when earlier than `date_min` — fixes understated missing count on fresh archives.

**Step c — Auth + Sync Fixes:**
- `context/context_collector.py`: `run()` accepts optional `log_callback=None` — called every 25 days written per plugin. `daily_update.py` unaffected (passes `None`).
- `app/panel_outputs.py`: `_run_context_sync()` passes `log_callback=self._app._log_bg` to context collector.
- Items 1 (SsoRequiredDialog) and 5 (GARMIN_DAYS_BACK) — traced and closed: no bug found. Dialog blocks correctly in PyQt6. `_collect_settings()` already used in `_run()`.

**Pre-session fix (T2 EXE):**
- `compiler/build.py`: Added `keyring`, `keyring.backends`, `keyring.backends.Windows` as hidden imports — fixes password field empty on every T2 start.
- `docs/MAINTENANCE_GLOBAL.md`: Known hidden imports table updated.

**Post-release fix (same version):**
- `app/panel_archive.py`: `_refresh_archive_info()` now uses `get_archive_stats()` instead of local calculation — fixes `Missing` showing `low+failed` count instead of actual absent days, fixes `Last API` / `Last Bulk` always showing `—` (wrong key names), fixes `Coverage` not using `first_day` as range base.

**Test result:** 315 / 261 / 303 / 128 / 41 — all green

## v1.5.4.3 — UI Bug Fixes, Backup Integrity & Settings Persistence

Six bugs fixed across three sessions. No new features.

**Changed modules:**
- `garmin/garmin_backup.py` — Three bugs fixed in the backup pipeline:
  (1) `backfill_raw()`: `zip_path.exists()` used as skip-guard without checking
  whether the specific file is inside the ZIP — files were silently lost.
  Fixed via `_zip_contains()` (already present, unused here). (CRITICAL)
  (2) `check_raw_backfill_needed()`: same guard logic → backfill need
  systematically underestimated when a monthly ZIP already existed. (MEDIUM)
  (3) `_consolidate_raw_months()`: ZIP + directory coexist (e.g. after Background
  Timer fetches a historical day) → directory silently skipped, never consolidated,
  grows unbounded. Fixed: missing files appended to existing ZIP via `zipfile 'a'`
  mode with integrity check; directory deleted afterwards. (HIGH)
- `app/panel_archive.py` — `_refresh_archive_info()`: `Missing:` label showed
  count of `low`+`failed` quality entries instead of physically absent days in
  the tracked date range. Fixed: `missing = (possible days in range) - total`.
  Added `RuntimeError` guard against pytest-qt widget teardown race.
- `app/panel_outputs.py` — Create Reports dialog: (1) individual checkboxes
  unresponsive — Qt6 on Windows disables native hit-testing on QCheckBox widgets
  that inherit a background from a styled QDialog parent. Fixed: full explicit
  stylesheet with all indicator states (normal, checked, hover) and explicit
  width/height. Container transparent style also removed. (2) "Abbrechen" → "Cancel".
- `compiler/build.py` — T2 EXE: `garminconnect`, `curl_cffi`, `curl_cffi.requests`,
  `ua_generator` added as hidden imports. These transitive dependencies of
  garminconnect 0.3.0+ are not auto-detected by PyInstaller. T3 already had them;
  T2 was missing them since v1.5.4.1 (deferred at the time, now resolved).
- `app/garmin_app_settings.py` — `read_text()` / `write_text()` without explicit
  `encoding="utf-8"` — on Windows under PyInstaller the default encoding is
  non-deterministic. Settings were silently unreadable → `except: pass` →
  defaults returned and written back on close, wiping all user settings on every
  update. Fixed: `encoding="utf-8"` explicit in both calls. (CRITICAL)
- `garmin_app_base.py` — `closeEvent()`: `_collect_settings()` wrapped in
  `try/except RuntimeError` as secondary guard for edge cases where widgets
  are deleted before close completes.
- `tests/test_qt_app.py` — `_TestApp` in all four `TestGarminAppBase` tests
  overrides `closeEvent` with `event.accept()` — prevents pytest-qt teardown
  from triggering settings save with empty widget values into the real
  `~/.garmin_archive_settings.json`.
- `tests/test_local_context.py` — 6 new checks for `garmin_backup` bug fixes
  (Bug 1: backfill skips correctly; Bug 2: count correctly > 0; Bug 3: append
  + directory removal verified).

**Test result:** 41 / 315 / 267 / 303 / 128 — all green
(test_qt_app / test_local / test_local_context / test_dashboard / test_app_logic)

---

## v1.5.4.2 — InApp Dashboards

QWebEngineView integrated as a second tab on the right side of the app.
HTML dashboards are now viewable directly inside the app without an external
browser. The Screenshot/Demo mode loads an embedded demo dashboard with
synthetic data — no real user data exposed.

**Changed modules:**
- `garmin_app_base.py` — right side replaced by `QTabWidget`: Tab 1 "Actions" (unchanged content), Tab 2 "Dashboards" with `QComboBox` dropdown + `QWebEngineView` fullscreen. `_scan_dashboards()` and `_load_selected_dashboard()` added as methods on `GarminApp`. Startup scan via `QTimer.singleShot(300)`. New imports: `QTabWidget`, `QComboBox`, `QUrl`, `QWebEngineView`.
- `app/panel_outputs.py` — `on_done` in `_run_dashboards()` calls `self._app._scan_dashboards(auto_load=...)` after a build to rescan and auto-load the new dashboard in Tab 2. No WebEngine code in this module.
- `garmin_app_screenshot.py` — `_scan_dashboards()` overridden: loads `DEMO_HTML` (embedded as string constant, `dashboard_desktop.html` with synthetic data) via `setHtml()` into Tab 2. No file access, no real data.
- `requirements.txt` — `PyQt6-WebEngine` added (direct import dependency).

**Dependencies note:** `curl_cffi` and `ua-generator` (mandatory since garminconnect 0.3.0) are installed transitively — not added explicitly since neither is imported directly by this project.

**Test result:** 315 / 255 / 303 / 128 — all green
(test_local / test_local_context / test_dashboard / test_app_logic)

---

## v1.5.4.1 — Auth Hardening

Four independent improvements to the login flow and dependency monitoring.
Trigger: rate-limit incident 2026-05-19 (settings lost during UI migration
→ token unusable → automatic SSO login → immediate 429 → account-side
block 48h+).

**Changed modules:**
- `garmin/garmin_api.py` — `login()`: new optional callback `on_sso_required()` (Path 3) — user explicitly confirms before garminconnect sends the first SSO request. Headless/Standalone: default `None`, SSO starts automatically as before. Auto-generates encryption key via `generate_enc_key()` if no key is present and no manual callback is provided.
- `garmin/garmin_security.py` — new function `generate_enc_key()`: generates a 256-bit key via `os.urandom(32)`, stores it as a hex string directly in WCM. No user input, no password dialog.
- `app/garmin_app_controller.py` — `check_connection()`: `on_sso_required` wired into `login()` call, callback documentation updated.
- `app/panel_connection.py` — new `SsoRequiredDialog` (analogous to `TokenExpiredDialog`), `_prompt_sso_required()`, `_show_prompt` branch `"sso_required"`. Dialog informs the user about automatic key generation and 429 risk in a single step.
- `tests/check_deps.py` — optional probe call against Garmin Connect after findings display: token status, 429, 401, no token. Read-only, never deletes token. Order: findings → probe? → start anyway?

**Item 3 deferred:** `requirements.txt` + `build_manifest.py` (`curl_cffi` / `ua-generator`) — pending `garminconnect 0.3.4` PyPI release. Released to PyPI during this session (0.3.4 ✓) — follows in a patch or v1.5.4.2.

**Test result:** 315 / 255 / 303 / 128 — all green
(test_local / test_local_context / test_dashboard / test_app_logic)

---

## v1.5.4 — PyQt6 Migration

tkinter replaced entirely by PyQt6. All five panel mixins were rebuilt as
standalone QWidget subclasses. GarminAppBase became
GarminApp(QMainWindow) as a pure assembler. Thread-safe dispatch via
pyqtSignal replaced self.after(). No behavior changed — pure
toolkit migration in preparation for QWebEngineView (v1.5.4.1).

**Changed modules:**
- `garmin_app_base.py` — GarminApp(QMainWindow), pyqtSignal-based _dispatch(), composition instead of mixin inheritance
- `garmin_app.py` — entry point T1/T2, Qt event loop, subprocess model unchanged
- `garmin_app_standalone.py` — entry point T3, QTimer instead of self.after() for _poll_log_queue
- `app/panel_settings.py` — PanelSettings(QWidget), QLineEdit/QComboBox instead of StringVar
- `app/panel_connection.py` — PanelConnection(QWidget), pyqtSignal for modal dialogs (D-2), EncKeyDialog/TokenExpiredDialog/MfaDialog as QDialog subclasses
- `app/panel_archive.py` — PanelArchive(QWidget), QDialog for Clean Archive
- `app/panel_timer.py` — PanelTimer(QWidget), timer loop unchanged
- `app/panel_outputs.py` — PanelOutputs(QWidget), QDialog for dashboard popup and Task Scheduler XML

**New files:**
- `tests/conftest.py` — pytest-qt QApplication fixture
- `tests/test_qt_app.py` — 41 checks, 7 classes
- `tests/run_qt_tests.bat` — quick start

**Test result:** 315 / 255 / 303 / 128 / 41 — all green
(test_local / test_local_context / test_dashboard / test_app_logic / test_qt_app)

**Critical fix found during implementation:**
- `_dispatch()` initially used `QTimer.singleShot()` from worker threads —
  not thread-safe in PyQt6. Fixed via `pyqtSignal(object)` at class level
  with an `@pyqtSlot(object)` receiver. Qt queues cross-thread emissions
  automatically. Rule: `QTimer.singleShot()` from Main Thread only.

---

## v1.5.3.1 — State Hardening
 
Hardening step in preparation for the PyQt6 migration. No behaviour changes,
no new features. Cross-LLM review (Gemini) identified a critical Event-recycling
risk in the original plan (`clear()` on shared Event = potential Zombie-Thread);
corrected to per-run `threading.Event()` instantiation with Dummy-Event in Base-Init.
 
**Changed modules:**
- `garmin_app_base.py` — State-Block: `_ctx_running = False` and `_context_stop_event = threading.Event()` added with owner + thread-rule comments; `hasattr`-guard in `_on_close` removed (direct call)
- `panel_outputs.py` — `_stop_context_sync`: `hasattr`-guard removed (direct call)
- `panel_archive.py` — `_on_mirror`: `getattr`-guard replaced by direct `self._ctx_running` access; all direct `self._mirror_btn.config()` and `self._restore_btn.config()` calls replaced by accessor calls
- `panel_connection.py` — `_set_mirror_button_state()` and `_set_restore_button_state()` accessor methods added; sole authorised write-path for cross-panel button access
**Architecture decisions:**
- `_context_stop_event` initialised as `threading.Event()` (not `None`) in Base-Init — eliminates `hasattr`-guards; per-run reassignment (`= threading.Event()`) retained so each sync thread holds its own Event reference (no `clear()` recycling)
- Accessor methods carry no threading logic — `self.after()` wrappers remain explicit in `panel_archive` as Qt migration markers for v1.5.4
- E-7 prefix audit: no collision risk found — Phase 3 skipped by design
**Test result:** 128 / 128 — all green.
 
**Hotfix (post-release):** T2 and T3 EXEs failed to start with `ImportError: cannot import name 'filedialog' from 'tkinter'`. PyInstaller does not auto-detect tkinter submodules — `tkinter.filedialog`, `tkinter.messagebox`, `tkinter.ttk`, `tkinter.scrolledtext` added as explicit hidden imports in `build.py` and `build_standalone.py`. `cloudscraper` removed from T3 hidden imports (leftover from pre-March 2026 `garth` era, not used since `garminconnect 0.3.x`). Both targets confirmed working after fix.
 
---

## v1.5.3 — UI Panel Decomposition

Structural refactoring — no logic changes, no new features.

`garmin_app_base.py` (~1952 lines after v1.5.2) decomposed into five dedicated
panel Mixin modules. The base class becomes a pure assembler (~440 lines).
Panel-by-panel decomposition enables mechanical translation to PyQt6 in v1.5.4.
Cross-LLM review (Gemini + ChatGPT) identified `_ctx_running` bug and confirmed
Mixin as the correct architectural pattern for Qt migration.

**New modules:**
- `app/panel_settings.py` — `PanelSettingsMixin`: credentials, paths, sync config, context location
- `app/panel_connection.py` — `PanelConnectionMixin`: connection test, status indicators, enc-key/MFA/token prompts, reset token, archive info panel
- `app/panel_archive.py` — `PanelArchiveMixin`: archive info refresh, integrity check, restore data, clean archive, schema migration popup, failed-days popup, mirror operation
- `app/panel_timer.py` — `PanelTimerMixin`: timer UI, toggle, resume-after-sync, timer loop, controller delegates
- `app/panel_outputs.py` — `PanelOutputsMixin`: data collection (sync, import, context sync), dashboard popup, output buttons; includes `_ctx_running` bug fix

**Changed modules:**
- `garmin_app_base.py` — rewritten as pure assembler: inherits all five Mixins (`PanelSettingsMixin, PanelConnectionMixin, PanelArchiveMixin, PanelTimerMixin, PanelOutputsMixin, tk.Tk`); MRO order documented and binding; shared state block with owner + thread-rule per flag; `_stop_collector` abstract hook added; 440 lines (was ~2500 at v1.5.2 start, ~1952 after v1.5.2)
- `compiler/build_manifest.py` — five new entries in `SHARED_SCRIPTS` (`app/panel_settings.py`, `app/panel_connection.py`, `app/panel_archive.py`, `app/panel_timer.py`, `app/panel_outputs.py`)
- `tests/test_app_logic.py` — tkinter mock updated (`_tk_mock.Tk = type("Tk", (object,), {})`); Section 12 `patch.dict` extended with panel mocks; Section 14 `_timer_run_bulk_recheck` migrated to `PanelTimerMixin`

**Architecture decisions:**
- Mixin pattern (not function delegation) — enables panel-by-panel PyQt6 translation without wrapper layer
- MRO order: Settings → Connection → Archive → Timer → Outputs → tk.Tk
- Invariant: no Mixin may define `__init__`
- Panel-private helpers use `_{panel}_*` prefix to prevent silent MRO collisions (E-7)
- `_ctx_running` bug fixed in `panel_outputs.py` (no setter existed — context sync never blocked mirror)

**Test result:** 315 / 255 / 303 / 128 — all green.

---

## v1.5.2 — GUI / Controller Separation

Structural refactoring — no logic changes, no new features.

`garmin_app_base.py` (~2500 lines) separated into three distinct layers.

**New modules:**
- `app/garmin_app_settings.py` — Layer 1: settings persistence, keyring helpers, constants. No tkinter dependency — importable in any context including headless.
- `app/garmin_app_controller.py` — Layer 3: application logic (ENV construction, archive stats, connection testing, timer calculations, startup integrity/mirror checks). No tkinter, no Qt — pure functions, return values and callbacks only.
- `app/__init__.py` — package marker

**Changed modules:**
- `garmin_app_base.py` — becomes pure View (Layer 4): imports settings and controller via module references. All former settings/keyring functions replaced by re-exports from `garmin_app_settings`. All former logic methods delegated to `garmin_app_controller`. New `_safe_save()` wrapper centralises OSError handling for `save_settings()` calls. Layer 4 Schicht-4-Blockkommentar set before mixed-callback methods (`_create_task_scheduler_xml`, `_open_dashboard_popup`, `_on_mirror`, `_on_restore_data`, `_check_version`).
- `garmin_app.py` — `sys.path` extended with `app/`; `load_password`/`save_password` imported directly from `garmin_app_settings` (Option B — no re-export via base)
- `garmin_app_standalone.py` — `sys.path` + `_register_embedded_packages()` extended with `app/`; same direct import pattern
- `compiler/build_manifest.py` — three new entries in `SHARED_SCRIPTS` (`app/__init__.py`, `app/garmin_app_settings.py`, `app/garmin_app_controller.py`) + corresponding `SCRIPT_SIGNATURES_BASE` entries
- `tests/test_app_logic.py` — import paths updated (Sections 3–5, 11); `garmin_app_controller` imported and tested (Sections 15–18); B15 AST-test added

**Callback contract (v1.5.3-ready):**
Controller communicates with View exclusively via return values and callbacks. No tkinter-specific types in parameters or return values. In v1.5.3, the View replaces lambda callbacks with `pyqtSignal` emitters — the controller remains unchanged.

**Test result:** 315 / 255 / 303 / 129 / 356 — all green.

---

## v1.5.1.1 — Log Improvement

Daily logs and GUI session logs are now always written in detail mode (DEBUG). Fixes a structural bug: `logging.basicConfig()` is idempotent — the file handler was set to DEBUG, but the root logger filtered at INFO, so DEBUG messages never reached the handler. Additionally, the token-expired warning now logs the exact exception type and text.

**Changed modules:**
- `daily_update.py` — root logger and `GARMIN_LOG_LEVEL` ENV changed from `INFO` to `DEBUG`
- `garmin_app_base.py` — `GARMIN_LOG_LEVEL` ENV changed from `getattr(self, "_log_level", "INFO")` to `"DEBUG"`
- `garmin_api.py` — token-expired warning now includes `type(e).__name__` and `str(e)`

**Test result:** 315 / 217 / 303 / 102 — all green.

---

## v1.5.1 — Archive Integrity & Backup

Protection of the local archive against software errors and silent data loss.

**New modules:**
- `garmin/garmin_backup.py` — Sole Owner of `garmin_data/backup/`. Incremental raw backup after each write, monthly ZIP consolidation, `quality_log.json` monthly snapshots + yearly consolidation, restore from backup, startup integrity check (raw files vs. quality log).
- `garmin/garmin_mirror.py` — Sole Owner of mirror operation. Mirrors `BASE_DIR` → user-configured target (NAS, USB, OneDrive). Comparison: filename + filesize. Excludes `__pycache__`, `garmin_token`.

**Changed modules:**
- `garmin/garmin_config.py` — 4 new paths: `BACKUP_DIR`, `LOG_BACKUP_DIR`, `RAW_BACKUP_DIR`, `AUTORESTORE_DIR`.
- `garmin/garmin_quality.py` — `_save_quality_log()`: `skip_backup` parameter, sorts `days` by date, computes SHA-256 checksum over stable core fields (`date` + `write`), triggers `garmin_backup.backup_quality_log()`. `_load_quality_log()`: verifies checksum after load, populates `integrity_warnings` list, triggers auto-restore from backup on mismatch. New helpers: `_compute_checksum()`, `_save_defective_log()`. `get_archive_stats()`: passes `integrity_warnings` through.
- `garmin/garmin_writer.py` — `write_day()`: triggers `garmin_backup.backup_raw()` after successful write (lazy import, failure non-fatal).
- `garmin_app_base.py` — `DEFAULT_SETTINGS`: `mirror_dir`. Storage panel: Mirror folder field + `…` button. CONNECTION & ARCHIVE STATUS: `Restore Data` button (raw integrity check at startup, restore from backup), `Data Mirror` button (disabled when unreachable, race condition guard). New methods: `_startup_integrity_check()`, `_on_restore_data()`, `_startup_mirror_check()`, `_browse_mirror_folder()`, `_on_mirror()`. `_integrity_warning_lbl`: yellow label in Archive Info Panel on checksum mismatch.

**Backup structure:**
garmin_data/backup/
log/    — quality_log_YYYY-MM.zip (monthly), quality_log_YYYY.zip (yearly)
raw/    — YYYY-MM/ (open month), raw_backup_YYYY-MM.zip (completed months)
autorestore/ — auto-restore-YYYY-MM-DD.zip (defective log before restore)

**Test result:** 315 / 217 / 303 / 102 — all green.

**Nachtrag — Raw Backfill:**
- `garmin/garmin_backup.py`: `check_raw_backfill_needed()` + `backfill_raw()` — einmalige Sicherung aller bestehenden Raw-Dateien die noch kein Backup haben. Idempotent.
- `garmin_app_base.py`: `_check_raw_backfill_popup()` — wird beim ersten Sync aufgerufen. Zeigt Popup mit Anzahl ungesicherter Dateien und Option zur Sicherung im Hintergrund. Flag `backup_raw_backfill_asked` in Settings verhindert wiederholte Anzeige.

---

## v1.5.0.1 — API Hotfix & Dependency Pinning

**Fixed: Broken login flow due to Garmin SSO changes.**

Garmin tightened security for login endpoints (Cloudflare/Rate-Limiting), resulting in HTTP 429 errors. This release restores synchronization functionality.

- **Dependency:** Pinned `garminconnect==0.3.4` in `requirements.txt` to resolve 429 Rate-Limit issues caused by Garmin SSO changes.
- **Verification:** Confirmed existing 429-protection logic in `garmin_api.py` and token-based login are fully operational with the updated library.

**Changed files:**
- `requirements.txt` — Fixed version to `0.3.4`

**New column: HRV 7d Ø** — added to Sleep Dashboard (HTML + Excel).

Displays the 7-day rolling average of nightly HRV per row.
Calculated in `sleep_garmin_html-xls_dash.py` from archived data — no new API field required.
Color-coded using the same HRV reference range as the daily value.

**Changed files:**
- `sleep_garmin_html-xls_dash.py` — `build()`: computes `hrv_7d_avg` per row
- `dash_plotter_html_complex.py` — `_render_sleep()`: new column in HTML table
- `dash_plotter_excel.py` — `_write_sleep_sheet()`: new column `COL_HRV7D`

---

## v1.5.0 — Root Cleanup

**Structural refactoring — no logic changes, no new features.**

Root reduced from 18 to 10 files. Build scripts and scheduler files moved to dedicated subfolders.

**New folders:**
- `compiler/` — `build.py`, `build_all.py`, `build_manifest.py`, `build_standalone.py`
- `scheduler/` — `daily_update.py`, `daily_update.bat`, `daily_update_task.xml`

**Removed from root:** `generate_tree.bat`, `struktur.md` (local dev tools, not repo content)

**Path changes:**
- All build scripts: `root = Path(__file__).parent.parent` — anchors on repo root, not `compiler/`
- `.spec` files: `--specpath` → `compiler/` — spec files stay in `compiler/` alongside build scripts
- `build.py` ZIP: `daily_update.bat` sourced from `scheduler/`
- `build_standalone.py`: `daily_update.py` entry point sourced from `scheduler/`
- `build_all.py`: all five test paths updated to `parent.parent / "tests" / ...`
- `daily_update.py`: sys.path root anchor inserted before `from version import APP_VERSION`; T1/T2 branch: `_root = Path(__file__).parent.parent`
- `garmin_app_base.py`: `_default_path()` T2 → `scheduler/daily_update.bat`; template candidate → `scheduler/daily_update_task.xml`
- `test_build_output.py`: `build_manifest` import from `compiler/`; existence checks for `compiler/build_manifest.py` and `scheduler/daily_update.py`; signature lookup uses path override for `daily_update.py`
- Both BAT launchers: `python .\build_all.py` → `python .\compiler\build_all.py`

**Test result:** 227 / 217 / 303 / 102 / 313 — all green.

**T2 ZIP distribution fix (post-release patch):**
- `scheduler/` preserved as subfolder in ZIP — `daily_update.py` requires `.parent.parent = ZIP-Root` for module resolution
- `Starte_Daily_Sync.bat` added to ZIP root — single user entry point; `cd`s into `scheduler/` before calling `daily_update.py`
- `build.py` `validate_scripts()`: scheduler files (`daily_update.bat`, `daily_update.py`, `daily_update_task.xml`, `Starte_Daily_Sync.bat`) now checked before build
- `scheduler/daily_update.py`: `_scripts_early` path inserted before `from version import APP_VERSION` (T2 fix); `_ctx_dir` corrected to `_base / "context"`
- `tests/test_build_output.py`: Section 2 + Section 6 extended with scheduler file checks
- `docs/WORKFLOW_TEMPLATE.md`: "Analysestrategie — Laufzeitfehler" added

---

## v1.4.9.1 — New Design & Archive Stats

**Changed — new design:**
- Color palette updated: Navy/Red → Dark-Purple/Violet accent
  (`ACCENT #e94560 → #a259f7`, `ACCENT2 #533483 → #6e3fcf`,
  `BG #1a1a2e → #12101f`, `BG2 #16213e → #1a1729`, `BG3 #0f3460 → #231f38`)
- Header icon updated: `⌚` → `🦄`
- Visual identity now aligned with project logo and GLA-Translate aesthetic
- HTML dashboard titles now prefixed with `🦄 GARMIN LOCAL ARCHIVE — `
  across all HTML plotters (`dash_plotter_html.py`, `dash_plotter_html_complex.py`,
  `dash_plotter_html_mobile.py`) — Excel and JSON unaffected
- HTML dashboard header color updated: Navy `#1F3864` → Dark-Purple `#231f38` (background)
  and `#6e3fcf` (accents/borders) across `dash_layout_html.py` and
  `dash_plotter_html_mobile.py` — visual identity now consistent with GUI palette

**Fix:**
- `dash_plotter_html.py` — replaced f-string HTML assembly with string concatenation to prevent NameError when CSS or JS contains unescaped curly braces

**Project & Ecosystem:**
- **Needful Things Repo**: Formalized the separation of the tools ecosystem. The [GLA-NeedfulThings](https://github.com/Wewoc/GLA-NeedfulThings) repository provides independent utilities (Translator, Chat Pipeline, etc.) that function without a local GLA installation.

**Archive Info Panel — Missing Days:**
- `garmin_quality.py` — `get_archive_stats()`: `missing` key added (`possible - present`). If determined in the same calculation step as `coverage_pct`, no additional run.
- `garmin_app_base.py` — Widget `_info_missing` inserted in `row1` after `_info_recheck`. `_refresh_archive_info()`: Label is filled from `stats['missing']`.
- `garmin_app_screenshot.py` — Demo value `Missing: 37` added.

---

## v1.4.9 — GarminAppBase · Daily Sync

**New: `garmin_app_base.py`:**
- `GarminAppBase(tk.Tk)` — shared base class for all GUI entry points.
- Contains all UI constants, `DEFAULT_SETTINGS`, `load_settings()`, `save_settings()`, keyring helpers, `apply_style()`, full GUI layout, all settings methods, all business methods, all timer methods.
- Three abstract hooks: `_run()`, `_log_bg()`, `_is_running()` — subclasses implement per execution model. Template Method Pattern.
- `_build_env_dict(s, refresh_failed) → dict` — pure ENV builder, no side effects. Both entry points call this; App passes result to `Popen`, Standalone writes to `os.environ`.
- `DEFAULT_SETTINGS` unified: `context_latitude` + `context_longitude` added (were missing in Standalone).
- `APP_VERSION = "v1.4.9"` replaced by `from version import APP_VERSION`.
- New method `_create_task_scheduler_xml()` — generates a configured `daily_update_task.xml` for Windows Task Scheduler.
- New button "🗓  Create Task Scheduler XML" in Output section. Dialog: target selection (T2/T3/T1), entry point path auto-filled from current exe location (T2/T3), Browse button, Generate & Save. XML written as UTF-16 (required by Windows Task Scheduler). Template sourced from `info/daily_update_task.xml` (builds) or `docs/daily_update_task.xml` (dev).
- Bugs fixed during consolidation: `s` not defined in `_run_collector` (Standalone), `_clean_archive` ownership violation (Standalone inline → Quality module), `toggle_btn` double definition (Standalone), `FONT_MONO` missing (Standalone), `_timer_generation` double increment (Standalone), inline `root`-path logic replaced with `script_dir()`.

**`garmin_app.py` — Target 1+2:**
- Now subclasses `GarminAppBase`. Retains only: `script_dir()`, `script_path()`, `_find_python()`, subprocess `_run()`, `_log_bg()`, `_is_running()`, `_stop_collector()`.
- Reduced from 2476 → 228 lines.

**`garmin_app_standalone.py` — Target 3:**
- Now subclasses `GarminAppBase`. Retains only: `script_dir()`, `script_path()`, `_register_embedded_packages()`, `_QueueWriter`, `_QueueHandler`, importlib `_run()`, `_log_bg()`, `_is_running()`, `_stop_collector()`, `_poll_log_queue()`.
- Reduced from 2467 → 279 lines.

**New: `version.py`:**
- Single source of truth for `APP_VERSION` in repo root.
- No tkinter dependency — safe for all build targets.
- Imported by `garmin_app_base.py` and `daily_update.py`.

**New: `daily_update.py`:**
- Thin headless entry point for automated daily operation via Windows Task Scheduler.
- Workflow: preconditions → version check → gap detection → Garmin sync → context sync → dashboards → exit.
- Gap detection: reads `quality_log.json` — gaps ≤ 7 days healed automatically, gaps > 7 days → hard stop with message.
- Error logic: both APIs run through even on error; dashboards skipped if any API had errors.
- Exit codes: 0 = success, 1 = migration required, 2 = settings missing, 3 = API error, 4 = dashboard error, 5 = update available.
- Logging: `BASE_DIR/garmin_data/log/daily/` — rolling 30 files, prefix `daily`.
- Console closes automatically on success (exit 0); stays open with message on any other exit.
- Reads `~/.garmin_archive_settings.json` and Windows Credential Manager — identical to GUI config.
- All project module imports lazy (after `os.environ` set) — `garmin_config` safe.
- `APP_VERSION` import replaced by `from version import APP_VERSION` — sync warning removed.
- `context` package registered as `types.ModuleType` in `sys.modules` — relative imports resolve correctly.
- `_setup_paths()`: all package subdirs (`dashboards/`, `layouts/`, `maps/`, `context/`) added to `sys.path` — flat imports (`import dash_runner`) work correctly in T3.2 frozen context.

**`garmin_api.py` + `garmin_security.py` — WinError 5 fix:**
- Root cause: `garminconnect` stores `_tokenstore_path` internally and writes back to `garmin_tokens.json` on token refresh — after `login()` returns. `shutil.rmtree` failed because the library was actively re-creating the file.
- Fix: `client._tokenstore_path = None` before `_clear_token_dir()` — library can no longer write back.
- `_clear_token_dir()` retry-loop extended: 3× 200 ms → 5× 1 s as secondary safety net.

**New: `daily_update.bat` — T2 wrapper:**
- Calls `python daily_update.py` — Task Scheduler entry point for Target 2.

**New: `docs/daily_update_task.xml` — Task Scheduler template:**
- Ready-to-import XML with placeholder `{ENTRY_POINT_PATH}` — ships in `info/` (T2/T3) and `docs/` (T1).

**`build_manifest.py`:**
- `"garmin_app_base.py"` added as first entry in `SHARED_SCRIPTS`.
- `"version.py"` added to `SHARED_SCRIPTS`.
- `daily_update.py` added to `ALL_SCRIPTS`.
- `daily_update_task.xml` added to `INFO_INCLUDE_T2` + `INFO_INCLUDE_T3`.

**`build_standalone.py`:**
- `build_exe()` parametrized: `name`, `entry_point`, `windowed`.
- `build_combined_zip()` — T3.1 + T3.2 EXEs in one ZIP (`Garmin_Local_Archive_Standalone.zip`).
- T3.2 (`daily_update.exe`) built without `--windowed` — console visible for Task Scheduler exit code.
- `validate_scripts()` extended: `daily_update.py` + signature `"def main"`.

**`build.py`:**
- `daily_update.bat` packed into T2 ZIP.

**`build_all.py`:**
- Console output updated — T2 and T3 blocks labelled separately.
- `test_app_logic.py` added as final post-build step after `test_build_output.py`.

**`tests/test_app_logic.py`:**
- Sections 1–5, 11–12 updated: Settings, keyring, password tests moved to `garmin_app_base`. Re-export checks confirm `app` and `standalone` share base functions.
- Section 12 replaced: Hook implementation tests — `_run`, `_log_bg`, `_is_running` override verification; `_build_env_dict` unit test (keys, `GARMIN_REFRESH_FAILED`, no `os.environ` side-effect).
- **Total: 102/102 passed.**

**`tests/test_build_output.py`:**
- Section 1: `ALL_SCRIPTS contains daily_update.py` added.
- Section 2: `daily_update.py exists` + signature `"def main"` added.
- Section 7: extended — both EXEs + combined ZIP checked.
- **Total: 306/306 passed.**

---

## v1.4.8 — Sleep Dashboard + Pipeline Hardening

**New: `dashboards/sleep_garmin_html-xls_dash.py`:**
- Specialist: one row per night — sleep phases (segmented bar), duration, score, quality badge, feedback text, HRV, Body Battery.
- `layout = "sleep"` in return dict — dispatched by both `dash_plotter_html_complex` and `dash_plotter_excel`.
- `refs` dict passes age/sex/fitness-adjusted reference ranges to plotters.
- Age-cast with `int(float(...))` fallback — consistent with other specialists.

**`maps/garmin_map.py`:**
- `sleep_score` registered as daily field reading from `summary/sleep/score`.

**`layouts/dash_plotter_html_complex.py`:**
- `render()` dispatch extended: `"sleep"` → `_render_sleep()` (new), `"explorer"` → `_render_explorer()`, otherwise → `_render_recovery_context()`.
- `_render_sleep()` — pure HTML/CSS table render, no Plotly dependency. Phase bar as CSS flex with proportional segments. Colored numbers via HSL interpolation (continuous gradient, no discrete buckets). Qualifier as colored badge. Feedback as cleaned plain text (enum → readable label).

**`layouts/dash_plotter_excel.py`:**
- `render()` dispatch: `layout == "sleep"` checked before `"rows"` check to prevent collision with Overview mode.
- `_write_sleep_sheet()` — phase bar as 20 narrow `PatternFill` cells. Colored numbers via font color from HSL anchor-point interpolation. Qualifier with background fill. HRV column with medium left border as visual separator.

**`build_manifest.py`:**
- `dashboards/sleep_garmin_html-xls_dash.py` added to `SHARED_SCRIPTS`.

**`tests/test_dashboard.py`:**
- Section 14 added: 26 checks — META, `build()` return structure, all field values, HTML render, Excel render, ValueError guards for both plotters.
- Section 15 added: `garmin_map` broker contract — `values` (list), `fallback` (bool), `source_resolution` (str); fallback behaviour daily/intraday; `KeyError` on unknown field; `ValueError` on invalid resolution; `list_fields()`.
- Section 16 added: Specialist return contract — all 6 specialists called with synthetic data; mandatory keys per specialist verified.
- **Total: 303/303 passed.**

**Pipeline hardening:**

**`dashboards/dash_runner.py`:**
- `_load_plotters()`: import errors no longer silently discarded. Error string stored as `plotters["{fmt}_err"]`. `build()` returns `success=False` with exact import error in `"error"` field when a format's plotter failed to load.

**`garmin_app.py` + `garmin_app_standalone.py`:**
- `save_settings()`: `write_text()` wrapped in try/except. `OSError` → `messagebox.showerror()`. Previously a non-writable settings file caused a silent unhandled exception in the GUI thread.
- Create Reports popup: **Select/Deselect All** toggle button added bottom-left, next to Create. State resets on each popup open.

**`dashboards/sleep_recovery_context_dash.py` + `dashboards/health_garmin_html-json_dash.py`:**
- `age`-cast hardened: `int(float(settings.get("age") or 35))` with `(TypeError, ValueError)` guard, fallback 35. Prevents crash on float-string input (`"35.5"`) or invalid value.

**`garmin/garmin_collector.py`:**
- Bulk recheck flagging: all days with `source=bulk` + date ≤ 180 days → `recheck=True` on every startup (quality irrelevant). Previously: only `medium` + ≤90 days.
- Downgrade path: if API result inferior to existing bulk entry, `attempts` is incremented manually after `_upsert_quality()`. After 2 failed attempts `recheck=False` — bulk quality accepted as final.

**`garmin_app.py` + `garmin_app_standalone.py` — Background Timer:**
- `_timer_run_bulk_recheck()` added: returns bulk recheck candidates (`source=bulk` + `recheck=True` + ≤180 days), sorted oldest first. Returns `None` if empty.
- `_timer_loop()`: Bulk Recheck runs as priority mode before the normal Repair → Quality → Fill cycle. While candidates exist, only bulk days are processed — oldest first, no random selection. Label `"Bulk Recheck"` in log.

**`tests/test_app_logic.py`:**
- Sections 11–13 added: OSError handling for `save_settings()` in both app files; structural source-check for `age`-cast guard in both dash specialists.
- Section 14 added: `_timer_run_bulk_recheck()` exists in both app classes; returns `None` without log file; filters candidates correctly by source, recheck, and 180-day window.
- **Total: 293/293 passed.**

**`tests/test_local_context.py`:**
- Broker contract added: `weather_map.get()`, `pollen_map.get()`, `context_map.get()` — same contract as `garmin_map`; fallback behaviour; `KeyError`; `list_fields()`; `list_sources()`.
- **Total: 217/217 passed.**

**`REFERENCE_GARMIN.md`:** Bulk recheck logic updated (180 days, quality irrelevant, downgrade behaviour); `_timer_run_bulk_recheck()` added to app method table.

**`MAINTENANCE_GARMIN.md`:** Pipeline diagram updated; Background Timer description extended with Bulk Recheck priority mode; Quality table: `medium` + `source=bulk` exception noted.

**`MAINTENANCE_DASHBOARD.md`:** Test section table updated (248→303, sections 14→16).

**`README.md`:** Background Timer description updated to include Bulk Recheck.

**`README_APP.md`:** Background Timer section fully rewritten — 4 modes with priority order documented.

**`REFERENCE_DASHBOARD.md`:** New section "Broker interface" — `field_map.get()` and `context_map.get()` contract fully documented including `weather_map`/`pollen_map` deviation.

**`MAINTENANCE_DASHBOARD.md`:** Test section table updated (248→303, 14→16 sections); broker contract and specialist return contract notes added.

**Documentation:**
- `README.md`: Link in dashboard table adjusted — AI guide referenced inline instead of "at the end of this README".
- `README_APP.md`: Standalone troubleshooting — CMD-block replaced with log file navigation via Windows Explorer (`garmin_data\log\fail\`).
- `MAINTENANCE_GARMIN.md`: `first_day` caution added — not protected against manual edits or ENV overrides; derived from device history API, not guaranteed complete. Integrity note added — `quality_log.json` has no checksums; corruption is not automatically detected.

---

## v1.4.7.1 — Context Pipeline Extension & Explorer Dashboard

**`maps/context_map.py`:**
- `airquality_map` imported and registered in `_SOURCES` as `"airquality"`.
- `list_sources()` now returns `{"weather", "pollen", "brightsky", "airquality"}`.

**`maps/field_map.py`:**
- `airquality_map` import and `_SOURCES` entry removed — air quality is a context source, not a Garmin source. Corrected from Session 1.

**`context/context_collector.py`:**
- Bounding-box guard before plugin dispatch: lat 47.2–55.1, lon 5.8–15.1. `brightsky_plugin` skipped for segments outside Germany. Log entry written on skip.
- `airquality_plugin` imported, added to `_PLUGINS` and `OUTPUT_DIR` override block.

**New: `context/airquality_plugin.py`:**
- Metadata-only plugin. Open-Meteo Air Quality endpoint, no API key. 5 fields: `pm2_5`, `pm10`, `european_aqi`, `nitrogen_dioxide`, `ozone`. `AGGREGATION_MAP` (all mean), `CHUNK_DAYS = 30`.

**New: `maps/airquality_map.py`:**
- Field resolver for `context_data/airquality/raw/`. Generic names → internal JSON keys. `get_label()` returns `(label, unit)` per field.

**`garmin/garmin_config.py`:**
- `CONTEXT_AIRQUALITY_DIR` added after `CONTEXT_BRIGHTSKY_DIR`.

**`context/context_api.py`:**
- `_parse_hourly_to_daily(response, fields, aggregation_map)` — new parser for mean-aggregated hourly fields. Dispatch via `hasattr(plugin, "AGGREGATION_MAP")` before existing `else` branch.

**`garmin/garmin_normalizer.py`:**
- `sleep_score_feedback` from `dailySleepDTO.sleepScoreFeedback` added to `s["sleep"]`.
- `sleep_score_qualifier` from `dailySleepDTO.sleepScores.overall.qualifierKey` added to `s["sleep"]`.
- `CURRENT_SCHEMA_VERSION` bumped from `1` to `2`.

**`maps/garmin_map.py`:**
- `sleep_score_feedback` and `sleep_score_qualifier` registered in `_FIELD_MAP` as daily fields reading from `summary/sleep/`.

**New: `dashboards/explorer_garmin-context_html_dash.py`:**
- Specialist: free metric exploration across all Garmin daily fields and context sources.
- Single page: 4 freely selectable metric dropdowns → line traces on shared X-axis, each with own Y-axis. Fixed lower panel: stacked sleep phase bars + vertical sleep score text labels per day (Plotly text trace, colour from `qualifier`).

**`layouts/dash_plotter_html_complex.py`:**
- `render()` now dispatches by `data.get("layout")`: `"explorer"` → `_render_explorer()`, otherwise → `_render_recovery_context()` (unchanged).
- New: `_build_explorer_tab1()`, `_render_explorer()`. Explorer renders as single page — no tab navigation.
- Sleep score chips replaced by Plotly text trace (`mode='text'`, `textangle=-90`, `y=2`) inside sleep phase panel.
- `_TAB_SWITCH_JS` updated: `showComplexTab()` now receives full element ID — no implicit `"chart-"` prefix. `_build_tab_buttons()` updated accordingly.
- Dead `tab1_div.replace()` call removed from `_render_recovery_context()`.

**`tests/test_local_context.py`:**
- Section 11: `list_sources` expected set updated to include `"airquality"`.
- 6 new checks for `airquality_plugin` and `_parse_hourly_to_daily` (Session 1).
- **Total: 187/187 passed.**

**`tests/test_local.py`:**
- 4 new checks for `sleep_score_feedback` + `sleep_score_qualifier`. `schema_version` expectation updated to `2`.
- Section 15: 8 new checks for `_check_downgrade` — covers no-entry, same label, downgrade, upgrade, missing-quality-key edge case.
- Section 16: 7 new checks for `_run_self_healing` — covers no-candidate, missing raw file, status improved, status unchanged.
- **Total: 237/237 passed.**

**`layouts/dash_plotter_html_complex.py` — Explorer refinements:**
- Sleep score annotation: after multiple iterations, reverted to stable stacked bar only — text/marker traces caused data loss and layout instability at scale. Score data (`_scores`) retained in JS for future use.
- Three collapsible panels added below the chart:
  - **Sleep Quality Log** — chronological table (newest first) with qualifier badge + short feedback label per day.
  - **Field Descriptions** — one-line explanation per field in the dataset. Garmin fields brief; context fields with units and context.
  - **Air Quality Guide** — visible only when airquality fields are present. AQI scale with colour-coded thresholds, PM2.5/PM10/NO₂/Ozone interpretation, WHO/EU reference values, correlation tips.
- `_FEEDBACK_SHORT` mapping added — 26 Garmin `sleepScoreFeedback` enum values mapped to short display labels.
- `_FIELD_DESCRIPTIONS` added — descriptions for all airquality, pollen, weather, and key Garmin fields.

**`tests/test_dashboard.py`:**
- Explorer specialist picked up by auto-discovery (section 7). 214/214 passed.

---

## v1.4.7 — Brightsky DWD Context Plugin

New context source: Brightsky API (Deutscher Wetterdienst) as third plugin alongside Open-Meteo weather and pollen.

**Architecture extension — `context/context_api.py`:**
- `from statistics import mean, mode as stats_mode` added.
- `_parse_brightsky(response, aggregation_map)` — new parser for Brightsky `weather[]` array structure. Aggregates hourly entries to daily values with field-specific methods (mean / sum / max / mode).
- `_fetch_chunk()` — new `adapter` parameter (`default="open_meteo"`). Brightsky uses different URL parameters (`lat`, `lon`, `date`, `last_date`, `tz`, `units`) vs. Open-Meteo (`latitude`, `longitude`, `start_date`, `end_date`). Dispatch by adapter string — not by URL.
- `fetch()` — reads `FETCH_ADAPTER` from plugin via `getattr`. Passes adapter to `_fetch_chunk()` and routes to `_parse_brightsky()` when `adapter == "brightsky"`. Open-Meteo path unchanged.

**New: `context/brightsky_plugin.py`:**
- Metadata-only plugin. `FETCH_ADAPTER = "brightsky"`, `AGGREGATION_MAP` with per-field method (mean/sum/max/mode), `CHUNK_DAYS = 30`, `SOURCE_TAG = "brightsky-dwd"`.
- `API_URL_HISTORICAL` and `API_URL_FORECAST` both point to single Brightsky endpoint — no split needed. `HISTORICAL_LAG_DAYS = 0`.

**New: `maps/brightsky_map.py`:**
- Field resolver for `context_data/brightsky/raw/`. Generic names → internal Brightsky keys. 9 fields: `temperature_avg`, `humidity_avg`, `precipitation_sum`, `sunshine_sum`, `wind_speed_max`, `wind_gust_max`, `cloud_cover_avg`, `pressure_avg`, `condition`.

**`context/context_collector.py`:**
- `brightsky_plugin` imported and added to `_PLUGINS`.
- `brightsky_plugin.OUTPUT_DIR` override added to `base_dir` block in `run()`.

**`maps/context_map.py`:**
- `brightsky_map` imported and registered in `_SOURCES` as `"brightsky"`.

**`garmin/garmin_config.py`:**
- `CONTEXT_BRIGHTSKY_DIR = CONTEXT_DIR / "brightsky" / "raw"` added.

**`build_manifest.py`:**
- `maps/brightsky_map.py` and `context/brightsky_plugin.py` added to `SHARED_SCRIPTS`.
- Signatures for both new modules added to `SCRIPT_SIGNATURES_BASE`.

**`garmin/garmin_writer.py`:**
- `read_summary(date_str)` — new function. Reads and returns a summary JSON file. Used by schema migration loop. Sole owner contract maintained.

**`garmin/garmin_collector.py`:**
- `_run_schema_migration(quality_data)` — new function. Iterates quality log days, checks `schema_version` against `CURRENT_SCHEMA_VERSION`, rewrites summary from raw if outdated. Log output per day `[i/total]`. No API call, no login required.
- Step 3c in `main()`: runs `_run_schema_migration()` when `GARMIN_SCHEMA_MIGRATE=1`.

**`garmin/garmin_app.py` + `garmin/garmin_app_standalone.py`:**
- `_check_schema_migration()` — new method. Scans `summary/` for outdated `schema_version`, shows backup warning popup (English) if candidates found. Returns `True` if user confirms.
- Sync trigger: sets `GARMIN_SCHEMA_MIGRATE=1` in env overrides when migration confirmed.

**`build_manifest.py`:**
- `maps/airquality_map.py`, `context/airquality_plugin.py`, `dashboards/explorer_garmin-context_html_dash.py` added to `SHARED_SCRIPTS`.
- `SCRIPT_SIGNATURES_BASE` — new entries: `airquality_plugin`, `airquality_map`, `garmin_writer.read_summary`, `garmin_collector._run_schema_migration`. Duplicate `garmin_collector` key removed.

**`tests/test_local_context.py`:**
- Section 4 added: `brightsky_plugin` metadata checks (FETCH_ADAPTER, AGGREGATION_MAP keys + methods, no AGGREGATION string).
- Section 6 extended: `_parse_brightsky()` — mean/sum/max/mode aggregation, null values, single-entry day.
- Section 10 added: `brightsky_map` field resolution, condition string field, intraday fallback, KeyError for unknown.
- Section 11 extended: `context_map` — `list_sources()` includes `"brightsky"`, `list_fields("brightsky")` correct, `get()` routes to brightsky.
- Section 13 extended: `run()` — brightsky plugin present in result, written=2, files on disk, source tag correct, skip on second run, network error → written=0.
- All section numbers updated (old 4–11 → new 5–12, new sections inserted at 4 and 10).

---

## v1.4.6 — Dashboard Features

**`dashboards/health_garmin_html-json_dash.py`:**
- Auto-size: actual data boundaries determined across all fields. `d_from`/`d_to` adjusted if requested range exceeds available data. Subtitle shows adjusted range + original request.
- Flag guard `sleep_duration`: `0.0h` treated as missing data (`val = None`) — Garmin delivers `0.0` when no sleep was recorded (device not worn).
- Local `_fitness_level` / `_reference_ranges` replaced by import from `layouts/reference_ranges.py`.
- New format target: `html_mobile` → `health_garmin_mobile.html`.

**`dashboards/timeseries_garmin_html-xls_dash.py`:**
- Auto-size: actual data boundaries determined from intraday timestamps. Subtitle shows adjusted range if applicable.

**`dashboards/health_garmin-weather-pollen_html-xls_dash.py`:**
- Auto-size: boundaries determined from Garmin fields only — context data excluded. Subtitle shows adjusted range if applicable.

**`dashboards/sleep_recovery_context_dash.py`:**
- Auto-size: boundaries determined from Garmin fields only. Subtitle shows adjusted range if applicable.
- Dynamic reference ranges: reads `age`/`sex` from `settings`, fetches VO2max, computes fitness level and thresholds via `layouts/reference_ranges.py`.
- Per-day status fields added to `daily` output: `hrv_status`, `body_battery_status`, `sleep_status`.

**`dashboards/overview_garmin_xls_dash.py`:**
- Auto-size: boundaries determined from loaded rows. `subtitle` key added to return dict.

**`layouts/dash_plotter_html.py`:**
- Flagged Day Markers: per-point `marker.color` and `marker.size` based on `status`. `customdata` passes status string to hovertemplate.
- Null values render as gaps via Plotly native `null` handling — no guard needed.

**`layouts/dash_plotter_html_complex.py`:**
- Flagged day markers: HRV, Body Battery, Sleep traces in Tab 1 use per-point `marker.color` and `marker.size`. Flagged points (`low`/`high`) rendered in red, larger size.

**`layouts/dash_layout.py`:**
- Measurement accuracy disclaimer added to `DISCLAIMER`. Applies to all HTML dashboards and Excel automatically.

**New: `layouts/reference_ranges.py`:**
- Shared reference range logic extracted from `health_garmin_html-json_dash.py`.
- Provides `fitness_level(age, sex, vo2max)` and `reference_ranges(age, sex, fitness)`.
- Used by `health_garmin_html-json_dash.py` and `sleep_recovery_context_dash.py`.

**New: `layouts/dash_plotter_html_mobile.py`:**
- Mobile-optimised HTML plotter for landscape phone viewing.
- All metrics stacked vertically — no tabs.
- Global range dropdown (All / last 7d / 30d / 90d / calendar months / calendar weeks) controls all charts simultaneously.
- Zoom/drag disabled. Reference band, baseline, and flagged markers included.

**`dashboards/dash_runner.py`:**
- `html_mobile` registered in plotter registry.
- `display_label()` returns `"mobile"` for `html_mobile`.

---

## v1.4.5 — Write Robustness + API Resilience

**`garmin/garmin_writer.py`:**
- `write_day()`: atomic writes via temp file + `os.replace()` — partial writes on crash no longer possible. Cleanup of temp files on failure.

**`context/context_writer.py`:**
- `write()`: atomic writes via temp file + `os.replace()` per day file.
- `datetime.utcnow()` replaced with `datetime.now(timezone.utc)` — fixes Python 3.12 deprecation warning.

**`garmin/garmin_security.py`:**
- `_clear_token_dir()`: retry loop (3 attempts, 200 ms delay) — fixes intermittent WinError 5 when garminconnect briefly holds the token file handle after login.

**`garmin_app.py` / `garmin_app_standalone.py`:**
- Sync completion message changed from `✓ Done.` to `✓ Done. — please update context`.

**`context/context_api.py`:**
- `_fetch_chunk()`: retry with exponential backoff (3 attempts, 1s → 2s) — silent failures on HTTP 429/500 or unstable connections now logged and retried.
- New module-level constants: `_RETRY_COUNT = 3`, `_RETRY_BACKOFF = 1.0`.

---

## v1.4.4 — Token Path Fix (garmin_security lazy cfg)

Root cause fix for token not being found after app start or Reset Token, causing
an unexpected encryption key prompt on every sync.

**`garmin/garmin_security.py`:**
- Removed `import garmin_config as cfg` at module level — `cfg` was frozen
  at first import and ignored later `importlib.reload(cfg)` calls from the GUI.
- All four functions using `cfg` (`_clear_token_dir`, `save_token`,
  `load_token`, `clear_token`) now read `cfg` lazily via a local import at
  call time — always the current state after a reload.

**`garmin_app.py` / `garmin_app_standalone.py`:**
- Token indicator after login: state is now read from the actual
  disk state after login (`cfg.GARMIN_TOKEN_FILE.exists()`) instead of the
  pre-login boolean — indicator now correctly shows green after SSO.

**Diagnosis path:** Live log + Windows Credential Manager check → multi-LLM review
(Gemini, Copilot, Le Chat) → consensus: lazy cfg in `garmin_security.py` is
the right fix, not `importlib.reload(garmin_security)` in the GUI.

---

## v1.4.3 — Test Suite Extension + Value Range Validation + Standalone Hotfix

**Test Suite Extension (App Logic + Build Output):**

Two new test modules completing the test suite. No changes to production code.

**`tests/test_app_logic.py`** — new, 80 checks, 10 sections:
- `DEFAULT_SETTINGS` completeness — both entry points (`garmin_app`, `garmin_app_standalone`)
- `load_settings` / `save_settings` — roundtrip, password strip, corrupt JSON → defaults, missing file → defaults
- `load_password` / `save_password` — keyring mock, None → empty string, exception → empty string, empty pw → delete
- `script_dir()` / `script_path()` — dev mode and frozen mode (mocked `sys.frozen` / `sys._MEIPASS` / `sys.executable`) for both entry points
- v1.4.2 regression check: `script_path()` frozen — file at wrong location (`scripts/garmin_collector.py` instead of `scripts/garmin/`) is not returned as correct path
- `_find_python()` — dev mode returns `sys.executable`; frozen mode returns `shutil.which()` result

**`tests/test_build_output.py`** — new, 8 sections:
- Section 1: `build_manifest` consistency — list invariants, no duplicates, signature keys valid
- Section 2: source integrity — all `SHARED_SCRIPTS` present in project folder, `REQUIRED_DATA_FILES` present, all signatures match (always runs, no build required)
- Section 3–6: Target 2 — EXE exists, `scripts/` folder structure complete, `py_compile` syntax check on all scripts, ZIP contents match manifest (runs after build)
- Section 7: Target 3 — Standalone EXE exists, larger than T2 EXE, ZIP contains EXE and no `scripts/` folder (embedded)
- Section 8: Target 3 embed validation — reconstructs `--add-data` destination paths exactly as `build_standalone.py` builds them; verifies all scripts land under `scripts/{subfolder}/`, never flat in `scripts/`; all subdirectories covered; `EMBEDDED_SCRIPTS == SHARED_SCRIPTS`

**`build_all.py`:**
- Post-build step added: `test_build_output.py` runs after both builds complete. Exit code 1 aborts and prints failed checks.

**Value Range Validation + Test Hardening:**

Semantic validation of numeric field values against defined min/max ranges. Test suite extended to 218 checks.

**`garmin/garmin_dataformat.json`:**
- `sub_fields` added to `stress`, `heart_rates`, `respiration`, `spo2` — each sub_field carries `type`, `min`, `max` for range validation.
- `body_battery`, `training_readiness`, `max_metrics`, `activities` corrected to `type: "any"` — Garmin API delivers inconsistent types for these fields (list or dict depending on date/device). Eliminates persistent false-positive type_mismatch warnings.

**`garmin/garmin_validator.py`:**
- New issue type `out_of_range` (severity: `warning`) — emitted when a numeric sub_field value falls outside the schema-defined `min`/`max` range.
- Range check runs after structural type check. Only applies to numeric values (`int`, `float`). Sub_field absent → no issue.
- Issue field format: `parent_field.sub_key` (e.g. `heart_rates.restingHeartRate`).

**`garmin/garmin_collector.py`:**
- Range-warning downgrade: after `assess_quality()`, if `validator_result` contains > 3 `out_of_range` warnings and label is `high` or `medium`, label is capped to `low`.
- `assess_quality()` remains a pure function — downgrade decision stays in the collector.
- `low` label triggers standard recheck cycle: 3 attempts via `LOW_QUALITY_MAX_ATTEMPTS`, then `recheck: false`. Raw file is written and fully accessible regardless of label.

**`tests/test_local_context.py`:**
- 134 checks (up from 123). New checks across sections 4, 5, 6, 10, 11:
  - Section 4: `write({}, lat, lon)` → written=0, failed=0 (empty dict, no crash)
  - Section 5: `_parse_hourly_to_daily_max` with null values in arrays (Open-Meteo delivers null for missing entries) → no crash, max of non-null values correct, all-null field tolerated
  - Section 6: `fetch()` with network error (OSError) → returns empty dict, does not raise
  - Section 10: `_load_csv()` with malformed row → valid rows kept, bad row skipped
  - Section 11: `run()` with network error → returns dict, stopped=False, written=0

**`tests/test_dashboard.py`:**
- 211 checks (up from 193). New checks across sections 1, 6, 7, 10, 11, plus new `_NULL_DATE`/`_NULL_RAW` fixture:
  - Section 1: garmin_map with null intraday arrays in raw (heartRateValues=None, stressValuesArray=None, bodyBatteryValuesArray=None, empty spo2/respiration dicts) → series is None for all 5 series, no crash
  - Section 6: HTML output contains dataset title
  - Section 7: `dash_runner.build()` with invalid format key → success=False, error key present, no crash
  - Section 10: health specialist `build()` with summary missing `hrv_last_night_ms` → returns dict, field absent or value=None
  - Section 11: overview specialist `build()` over two dates → 2 rows returned, sorted ascending
  - Test isolation fix: after the no-hrv test in section 10, original `_SUMMARY` file is restored — prevents summary file overwrite from breaking section 12

**`tests/test_local.py`:**
- 218 checks (up from 199). New checks across sections 1, 3, 7, 9, and new section 14:
  - Section 1: `garmin_config` reload follows `GARMIN_OUTPUT_DIR`; `GARMIN_TOKEN_FILE` stays under `BASE_DIR`
  - Section 3: `garmin_normalizer.normalize({})` — no crash on empty dict
  - Section 7: `load_token` with corrupt `.enc` file → `False`; `save_token` with missing `garmin_tokens.json` → `False`
  - Section 9: `validate(None)` → no crash; `validate({})` → critical; `out_of_range` issue type and field name correct; in-range value → no issue
  - Section 14: downgrade count logic; threshold boundary (exactly 3 → no downgrade); `assess_quality()` pure function confirmed

**Standalone Frozen-Path Hotfix:**

Fixed three path bugs in the standalone EXE — reported via user feedback.

**`garmin_app_standalone.py`:**
- `script_path()` — subfolder lookup (`garmin/`, `maps/`, `dashboards/`, `layouts/`, `context/`, `export/`) now runs through `script_dir()` as the base in both modes (dev + frozen). In frozen mode the subfolder was previously ignored, leading to `Script not found: …/scripts/garmin_collector.py`.
- Context collector: corrected `_root` in frozen mode from `_MEIPASS` to `_MEIPASS/scripts/` — `context/` lives under `scripts/context/`, not directly under `_MEIPASS`.

**`build_standalone.py`:**
- Corrected the `garmin_dataformat.json` packaging target from `scripts` to `scripts/garmin` — `garmin_config.py` looks up the file via `Path(__file__).parent`, which resolves to `scripts/garmin/` in frozen mode.

---

## v1.4.2 — Bulk Upgrade + Downgrade Protection

Automatic upgrade of bulk-imported days to API quality within the 90-day API window, with full downgrade protection and per-day resume safety.

**`garmin/garmin_collector.py`:**
- `_process_day()` split into `_fetch_and_assess()` (fetch + normalize + assess, no write) and `_write_assessed()` (write only). Required for correct downgrade protection — write decision now happens after quality comparison.
- Step 3: bulk upgrade flagging — on every startup, days with `source: bulk` + `quality: medium` + date ≤ 90 days old are automatically flagged `recheck: true` for API re-fetch.
- Step 7: `bulk_upgrade_dates` set — bulk recheck days are always excluded from `local_dates`, regardless of `REFRESH_FAILED`. Normal failed/low recheck path unchanged.
- Step 8: downgrade protection — after `_fetch_and_assess()`, new label is compared to existing. If inferior: file not written, existing quality log entry preserved, `recheck: false` set to prevent repeat. Equal or better: write + upsert as `source: api`.
- Step 8: chunk logic removed. `_save_quality_log()` now called after every individual day — in all three paths (upgrade, downgrade, error). Every day is an atomic resume point. `SYNC_CHUNK_SIZE` config constant deprecated (no longer used).

---

## v1.4.1 — Auth Hotfix (garminconnect 0.3.x)

Garmin changed their authentication infrastructure in mid-March 2026. The `garth` library is deprecated, `garminconnect < 0.3.0` no longer works. This release updates the auth stack and fixes a config path bug in the connection test.

**`garmin/garmin_api.py`:**
- Path 3 (SSO) rewritten for `garminconnect 0.3.x`: `return_on_mfa=True` + `resume_login()` removed, replaced by `prompt_mfa=on_mfa_required` in constructor and `client.login(token_dir)`. `cfg.GARMIN_TOKEN_DIR.mkdir()` added before login call.
- Path 1 (token probe): 429/403 responses no longer fall back to SSO — `GarminLoginError` is raised immediately. Prevents cascading rate-limit hits (Garmin rate-limits by IP + clientId + account email combined).

**`garmin_app.py` / `garmin_app_standalone.py`:**
- `_run_connection_test()` worker: `GARMIN_OUTPUT_DIR`, `GARMIN_EMAIL`, `GARMIN_PASSWORD` are now set before `garmin_config` is imported, followed by `importlib.reload(cfg)`. Fixes a bug where `cfg` resolved to `~/local_archive` instead of the configured data folder, causing Path 1 to miss the saved token and fall through to SSO.
- `_timer_loop()` `_test_conn()`: same fix applied. Previously used raw `Garmin(email, pw)` + `client.login()` — bypassing token, ENV setup, and 429 protection entirely. Now routes through `garmin_api.login()` identically to `_run_connection_test()`.

**`requirements.txt`:**
- `garminconnect` minimum version bumped to `>=0.3.0`.

---

## v1.4.0 — Dashboard Architecture Refactoring

Replaces four monolithic export scripts with a modular specialist/plotter architecture. No new dashboard content — pure architectural work. Serves as v2.0 testbed: validates the `field_map` / `context_map` data broker pattern with real Garmin and Open-Meteo data before a second source makes a redesign expensive.

**New architecture:**

| Layer | Module | Role |
|---|---|---|
| Runner | `dashboards/dash_runner.py` | Auto-discovery of specialists, popup matrix, orchestration |
| Specialist | `dashboards/*_dash.py` | Declares META, fetches data via brokers, returns neutral Dict |
| Plotter | `layouts/dash_plotter_*.py` | Renders Dict to output format — no knowledge of data sources |
| Layout | `layouts/dash_layout*.py` | Passive resources: CSS, color tokens, disclaimer, footer, prompt templates |
| Broker | `maps/field_map.py` | Routes specialist requests → `garmin_map` → `garmin_data/` |
| Broker | `maps/context_map.py` | Routes specialist requests → `weather_map` / `pollen_map` / `brightsky_map` → `context_data/` |

**New modules:**

- `dashboards/dash_runner.py` — scans `dashboards/` at startup, builds GUI popup matrix, orchestrates build
- `dashboards/timeseries_garmin_html-xls_dash.py` — intraday HR, Stress, SpO2, Body Battery, Respiration
- `dashboards/health_garmin_html-json_dash.py` — HRV, Resting HR, SpO2, Sleep, Body Battery, Stress with 90-day baseline + age/fitness-adjusted reference ranges
- `dashboards/overview_garmin_xls_dash.py` — daily summary table, all fields, Activities sheet
- `dashboards/health_garmin-weather-pollen_html-xls_dash.py` — Garmin health + Weather + Pollen context (first multi-source specialist)
- `layouts/dash_layout.py` — shared color tokens, metric metadata, disclaimer, footer
- `layouts/dash_layout_html.py` — HTML-specific CSS, Plotly CDN, template builders
- `layouts/dash_plotter_html.py` — renders Dict → self-contained HTML with Plotly charts + tabs. Supports Timeseries (single trace) and Analysis (4 traces: value, baseline, reference band) chart types
- `layouts/dash_plotter_excel.py` — renders Dict → .xlsx. Timeseries/Analysis mode: per-field data + chart sheets. Overview mode: broad flat table
- `layouts/dash_plotter_json.py` — renders Dict → .json data dump + `_prompt.md` start prompt (always together)
- `layouts/dash_prompt_templates.py` — passive resource: Markdown prompt templates per specialist type for Open WebUI / Ollama

**Changed modules:**

- `garmin_map.py` — intraday normalization: `_FIELD_MAP` extended with `extract` descriptor per field (`ts_index`, `val_index`, `ts_key`, `val_key`, `val_min`, `offset_key`). New `_ts_to_iso()` and `_extract_series()` — raw Garmin arrays normalized to `[{"ts": str, "value": float}, ...]` before leaving the module. Garmin-internal knowledge stays entirely inside `garmin_map`
- `maps/api_map.py` renamed to `maps/context_map.py` — name reflects actual function (reads local context archive, never calls live APIs)
- `garmin_app.py` / `garmin_app_standalone.py` — four individual export buttons replaced by single "📊 Berichte erstellen" button. Opens popup matrix: rows = specialists, columns = available formats, checkboxes for selection. Build runs in background thread with progress log
- `build_manifest.py` — `dashboards/` and `layouts/` modules added
- `build_all.py` — `test_dashboard.py` added to pre-build test sequence

**Removed:**

- `export/garmin_timeseries_html.py` — replaced by `timeseries_garmin_html-xls_dash.py` + `dash_plotter_html.py`
- `export/garmin_timeseries_excel.py` — replaced by `timeseries_garmin_html-xls_dash.py` + `dash_plotter_excel.py`
- `export/garmin_analysis_html.py` — replaced by `health_garmin_html-json_dash.py` + `dash_plotter_html.py` + `dash_plotter_json.py`
- `export/garmin_to_excel.py` — replaced by `overview_garmin_xls_dash.py` + `dash_plotter_excel.py`

**Testing:**

- `tests/test_dashboard.py` — 166 checks, 12 sections, no network, no GUI. Covers full pipeline: `garmin_map` intraday normalization → `field_map` routing → layout resources → all specialists → all plotters → runner

**Dashboard Features — Sleep & Recovery Context (added later in this release):**
- ✅ **Sleep & Recovery Context Dashboard** — `sleep_recovery_context_dash.py` + `dash_plotter_html_complex.py`. HRV, Body Battery, Sleep with sleep phase composition (Deep/Light/REM/Awake %) + temperature and pollen context. Tab 1: daily dual-Y overview + stacked sleep phase bars. Tab 2: intraday drill-down per day. New `raw_pct` field type in `garmin_map`.
- ✅ **Disclaimer strengthened** — medical disclaimer now includes source citations (AHA, ACSM, Garmin/Firstbeat) and individual variation note.
- ✅ **Baseline note** — `health_garmin_html-json_dash` adds human-readable explanation of the 90-day dashed baseline line to the disclaimer area.

**Deferred to Stufe 2 (Sleep & Recovery):**
- Sleep window as shaded band on X-axis (requires `sleepStartTimestampGMT` / `sleepEndTimestampGMT` — data available in raw/)
- Humidity trace (requires `weather_plugin.py` + `weather_map.py` extension + re-collect)
- Sleep phase optimal range bands (`sleepScores.remPercentage.optimalStart` etc. available in raw/)

**Hotfix — garminconnect 0.3.x compatibility (April 2026):**

- `garmin/garmin_api.py` — Path 3 (SSO) angepasst: `return_on_mfa=True` + `resume_login()` entfernt, ersetzt durch `prompt_mfa=on_mfa_required` im Konstruktor und `client.login(token_dir)`. Hintergrund: Garmin hat im März 2026 den Auth-Flow geändert, `garth` ist deprecated, `garminconnect ≥ 0.3.0` verwendet neuen Mobile-SSO-Flow mit `curl_cffi`. Frischer SSO-Login nach Update erforderlich (alter Token inkompatibel).

---

## v1.3.4 — API Structure Validation

Introduces a dedicated validation layer at the pipeline entry point. Closes the gap between raw API data and the normalizer, which previously assumed structural correctness without verification.

**New modules:**
- `garmin_validator.py` — structural integrity check against `garmin_dataformat.json`. Runs before `garmin_normalizer.py` on every incoming raw dict — both API sync and bulk import paths. Degraded mode: no hard stop on warning, critical skips the day. Returns a structured result object per call. Leaf-node: imports only `garmin_config` and standard libs.
- `garmin_dataformat.json` — schema definition: 15 fields, `required`/`optional` categories, expected types, schema version `1.0`. Minor version for optional changes, major version for required-field changes.

**Changed modules:**
- `garmin_config.py` — `DATAFORMAT_FILE` path constant added.
- `garmin_normalizer.py` — `_EXPECTED_DICT` / `_EXPECTED_LIST` type checks removed. Structural validation is now the sole responsibility of `garmin_validator.py`. Minimal guard remains: `ValueError` on non-dict input.
- `garmin_quality.py` — `_upsert_quality()` extended with optional `validator_result` parameter (dict, default `None`). Three new fields per day entry in `quality_log.json`: `validator_result` (`"ok"` / `"warning"` / `"critical"`), `validator_issues` (structured list), `validator_schema_version`. Existing callers without the parameter are unaffected.
- `garmin_writer.py` — `read_raw(date_str) → dict` added. Sole read access to `raw/` — used exclusively by the self-healing loop. Returns `{}` on missing or corrupt file.
- `garmin_collector.py` — validator wired into both pipeline paths. `_process_day()` returns `(label, written, fields, val_result)`. `run_import()` skips days with `critical` validator result. New `_run_self_healing()` function: runs at every process start, revalidates days with open issues when schema version has changed — no API call, reads from `raw/` only. Quality re-evaluated only if validator result actually changes.

**Validator issue types:**

| Type | Trigger | Status |
|---|---|---|
| `missing_required` | required field absent or wrong type | `critical` |
| `type_mismatch` | known field present but wrong type | `warning` / `critical` if required |
| `missing_optional` | optional field absent | `ok` — logged only |
| `unexpected_field` | field not in schema | `warning` |

**Testing:**
- `test_local.py` — Section 6 updated (new `_process_day` signature), Section 4 extended (validator fields in quality log), Section 9 added (garmin_validator — 18 checks), Section 10 added (garmin_writer read_raw — 4 checks). Total: 177 checks.

---

## v1.3.3 — Error Log Access + Chunked Sync + QoL

**Error log access:**
- `garmin_app.py` / `garmin_app_standalone.py` — new "📋 Copy Last Error Log" button in Output section. Reads the most recent file from `log/fail/`, copies its contents to the clipboard. `self.update()` called after `clipboard_append()` to ensure Windows retains the clipboard contents after focus changes. If `log/fail/` is absent or empty, a clear message is written to the GUI log instead.

**Chunked sync:**
- `garmin_config.py` — new `SYNC_CHUNK_SIZE` constant (ENV: `GARMIN_SYNC_CHUNK_SIZE`, default: 10). Set to `0` to disable chunking (single pass, previous behaviour).
- `garmin_collector.py` — fetch loop restructured: `batch` is split into sub-lists of `SYNC_CHUNK_SIZE` days. `quality_log.json` is flushed to disk after each chunk via `_save_quality_log()`, within the existing `QUALITY_LOCK`. If a sync is interrupted mid-run, the next run resumes automatically from the first unwritten day — no separate checkpoint state needed. Stop-event aborts the current chunk cleanly via `for/else` pattern. `run_import()` is unaffected — chunking applies to API sync only.

**QoL:**
- `garmin_app_standalone.py` — header label updated from `"local · private · yours"` to `"local · private · yours · Standalone"`. Makes the build variant immediately visible in screenshots and support contexts.

**Testing:**
- `test_local.py` — 1 new check: `SYNC_CHUNK_SIZE` default value. Total: 142 checks.

---

## v1.3.2 — Auth Stack Rebuild + Version Check + QoL

**Auth stack rebuild (garminconnect ≥ 0.2.40):**
- `garmin_config.py` — `GARMIN_TOKEN_DIR = LOG_DIR / "garmin_token"` added (temporary working dir for library). `GARMIN_TOKEN_FILE` unchanged.
- `garmin_security.py` — `save_token()` now reads `garmin_tokens.json` written by the library, encrypts its contents, writes `garmin_token.enc`, then removes the working dir. `load_token()` decrypts `garmin_token.enc` and writes `garmin_tokens.json` back into `GARMIN_TOKEN_DIR` so the library can read it directly — returns `bool` instead of `str`. `clear_token()` also removes `GARMIN_TOKEN_DIR`. New internal helper `_clear_token_dir()`. AES-256-GCM and WCM/keyring unchanged.
- `garmin_api.py` — `login()` rewritten for new library API: token path uses `Garmin()` + `garmin.login(token_dir)` instead of `garth.loads()`. SSO path uses `Garmin(email, pw, return_on_mfa=True)`. New `on_mfa_required` callback — returns MFA code or `None` to cancel. `_clear_token_dir()` called after token login to remove plaintext from disk.
- `garmin_app.py` / `garmin_app_standalone.py` — new `_prompt_mfa()` popup (non-blocking input dialog). `on_mfa_required` callback wired into `garmin_api.login()`.
- `test_local.py` — security tests updated for new `bool` return values and file-based round-trip. `GARMIN_TOKEN_DIR` path check added.

**Version check on startup:**
- `garmin_app.py` / `garmin_app_standalone.py` — `APP_VERSION` constant added (replaces hardcoded version string in header). Background thread checks GitHub API on startup, shows non-blocking update popup if a newer release is available. Silent on no internet or no update.

**QoL:**
- `garmin_app.py` / `garmin_app_standalone.py` — "→ Open README" link added next to "Request export at garmin.com". Opens `README_APP.md` in the system default text editor.

---

## v1.3.1 — Archive Info Panel

**New feature:**
- `garmin_quality.py` — new `get_archive_stats(quality_log_path=None)` function: reads `quality_log.json` directly from a given path (no ENV required) and returns a plain dict with total days, quality breakdown, recheck count, date range, coverage %, last API date, last bulk date. No API call, no side effects.
- `garmin_app.py` / `garmin_app_standalone.py` — CONNECTION section replaced with **CONNECTION & ARCHIVE STATUS** panel. Status indicators (Token / Login / API Access / Data) moved inline into the button row. Archive info panel added below: two compact rows showing Days, quality breakdown with colour-coded dots, Recheck count, date range, coverage %, Last API, Last Bulk. Populated on startup from Settings path — no sync required. Refreshes automatically after every Sync and Bulk Import.
- Test Connection button removed — it had no assigned command and was never clickable.

---

## v1.3.0c — Bulk Import Summary Fix

**Bug fix:**
- `garmin_normalizer.py` — `_normalize_import()`: HR aggregate values (`restingHeartRate`, `minHeartRate`, `maxHeartRate`) were present in `user_summary` after bulk import but not accessible to `summarize()`, which reads from `heart_rates`. Fix: `_normalize_import()` now copies these fields into `heart_rates` when the key is absent.
- `garmin_normalizer.py` — `summarize()`: stress fields (`stress_avg`, `stress_max`) were always `None` after bulk import because `summarize()` computed them from `stressValuesArray` — an intraday array not present in GDPR exports. Fix: fallback to precomputed aggregate fields `averageStressLevel` / `maxStressLevel` when no array is available. API path unaffected.

**Notes:**
- Body Battery, HRV, SpO2, Respiration remain `null` after bulk import — these fields are not included in the Garmin GDPR export.
- Users who ran bulk import before this fix and have a `quality_log.json` without `source` fields can use the one-time migration script `fix_quality_source.py` (sets `source="api"` for all entries without a source field) to restore correct skip behaviour before re-importing.

---

## v1.3.0b — Bulk Import Subprocess Fix

**Bug fix:**
- `garmin_app.py` + `garmin_app_standalone.py`: `_run_import()` ran the bulk import in-process via `importlib.reload()`. `garmin_config` was already cached in memory — `cfg.RAW_DIR` pointed to the default path (`~/garmin_data/raw/`) instead of the configured folder. Files were written there silently; the configured archive received nothing.
- Fix: `garmin_collector.main()` now checks `GARMIN_IMPORT_PATH` at startup (before login, before sync). If set, it calls `run_import()` and exits. `_run_import()` in both GUIs now delegates to `_run_script()` (Target 1+2) and `_run_module()` (Target 3) with `env_overrides={"GARMIN_IMPORT_PATH": path}` — identical pattern to the normal API sync. `garmin_config` is always loaded fresh in the new process/module context.
- Stop button is now active during bulk import (consistent with API sync).
- Log prefix `garmin_bulk` — import sessions produce `garmin_bulk_YYYY-MM-DD_HHMMSS.log`, separate from API sync logs.

**Architecture:**
- `garmin_collector.main()` now supports delegated entry points via ENV flags. Pattern is extensible for v2.0 (`STRAVA_IMPORT_PATH`, `KOMOOT_IMPORT_PATH` etc.) — one entry point, multiple source modes.

**Docs:**
- `REFERENCE.md`: `GARMIN_IMPORT_PATH` added to ENV variable table.

---

## v1.3.0a — Hotfix + Polish

**Bug fix:**
- `garmin_app.py` + `garmin_app_standalone.py`: `_run_import()` now pauses the background timer before starting the import thread and resumes it in a `finally` block after completion. Previously the timer and import could write to `raw/` and `summary/` concurrently — the Writer has no own lock, only `QUALITY_LOCK` protects `quality_log.json`.

**GUI:**
- Import button: link to Garmin export page added below the button (`→ Request export at garmin.com`)
- Import button description updated to include "recommended for history"

**Docs:**
- README: test count corrected (98 → 136), Bulk Import section added prominently, Download table added, second pipeline flow diagram for bulk import added, Garmin export link added
- MAINTENANCE: Timer + bulk import interaction documented

---

## v1.3.0 — Bulk Import + Field-Level Quality

Garmin GDPR export import and per-endpoint quality tracking. Two independent features delivered together.

**Bulk Import:**
- `garmin_import.py` — fully implemented (was placeholder since v1.2.0). `load_bulk(path)` reads a Garmin GDPR export ZIP or unpacked folder and yields one raw dict per day. `parse_day(entries, date_str)` assembles a day from UDSFile (steps, HR, calories, stress aggregates), sleepData (sleep stages), TrainingReadinessDTO (readiness level), and summarizedActivities. Iterator design: read → build → write → repeat — partial imports survive aborts.
- `garmin_collector.py`: `run_import(path)` — new public function. Iterates `load_bulk()`, runs each day through the full pipeline (normalize → summarize → assess → write), skips days already present with `high`/`medium` quality from API, writes quality log after each day. Returns `{"ok", "skipped", "failed"}`.
- `garmin_normalizer.py`: `_normalize_import()` fully implemented — applies same type validation as `_normalize_api()`. Bulk data maps directly to canonical schema via `parse_day()`.
- Bulk data characteristics: no intraday data in GDPR export → quality always `medium` or `low`, never `high`. `recheck=False` for all bulk entries — no live source to re-fetch from. `source="bulk"` in quality log.
- `garmin_app.py` + `garmin_app_standalone.py`: Import button added to DATA COLLECTION section. ZIP/folder choice dialog. Runs in background thread, progress logged to existing log window.

**Field-Level Quality:**
- `garmin_quality.py`: `assess_quality_fields(raw) → dict` — new pure function. Returns one quality label (`high`/`medium`/`low`/`failed`) per endpoint: `heart_rates`, `stress`, `sleep`, `hrv`, `spo2`, `stats`, `body_battery`, `respiration`, `activities`, `training_status`, `training_readiness`, `race_predictions`, `max_metrics`.
- `garmin_quality.py`: `_upsert_quality()` extended with optional `fields` parameter — stores per-endpoint scores in quality log entry. Existing calls without `fields` are unchanged.
- `garmin_quality.py`: `_load_quality_log()` migration — existing entries without `fields` receive `"fields": {}` on first load.
- `garmin_collector.py`: `_process_day()` now calls `assess_quality_fields()` and passes result to `_upsert_quality()`. Return value extended to `(label, written, fields)`.
- Top-level `quality` field unchanged — all existing logic (timer, recheck, collector) continues to work against it. `fields` is additive.
- `build_manifest.py`: signatures for `garmin_import.py` (`load_bulk`, `parse_day`) and `run_import` in `garmin_collector.py` added.

**Testing:**
- `test_local.py`: 20 new checks — `assess_quality_fields` (high/medium/failed), `_upsert_quality` with fields (new entry, update, None→no key), migration `fields={}`, `_process_day` fields return. Total: 136 checks (previously 116).

---

## v1.2.2a — Rate Limit Hotfix

Hotfix for HTTP 429 (Too Many Requests) handling. No architectural changes.

**Rate limit protection:**
- `garmin_api.py`: HTTP 429 is now explicitly detected in `api_call()` and triggers an immediate stop via `_STOP_EVENT` instead of being treated as a regular warning and continuing. A `CRITICAL` log entry is written on stop.
- `garmin_api.py`: `fetch_raw()` now checks for a stop request at the start of each endpoint iteration. A 10–20 sec inter-day pause is added after all 14 endpoints of a day have been processed (skipped if stopped).
- `garmin_config.py` / `garmin_app.py` / `garmin_app_standalone.py`: Default request delays raised from 1/3 sec to 5/20 sec to protect new installations from rate-limit bans out of the box.

---

## v1.2.2 — Schema Versioning

Introduces schema versioning for summary files and origin tracking for quality log entries. No architectural changes.

**Schema versioning:**
- `garmin_normalizer.py`: `CURRENT_SCHEMA_VERSION = 1` added as module constant. Increment when fields in `summarize()` are added, removed, or renamed.
- `garmin_normalizer.py`: `summarize()` now writes `"schema_version": CURRENT_SCHEMA_VERSION` into every summary dict. Basis for Smart Regeneration in v1.3.x — summaries where `schema_version < CURRENT_SCHEMA_VERSION` can be detected and regenerated without hitting the Garmin API.

**Origin tracking:**
- `garmin_quality.py`: `_upsert_quality()` extended with `source` parameter (`"api"` | `"bulk"` | `"csv"` | `"manual"` | `"legacy"`). Default: `"legacy"`. Stored in every quality log entry. Most recent write always wins.
- `garmin_quality.py`: `_load_quality_log()` migration — existing entries without `source` field receive `"source": "legacy"` on first load.
- `garmin_quality.py`: `_backfill_quality_log()` passes `source="legacy"` explicitly.
- `garmin_collector.py`: active API pull passes `source="api"` to `_upsert_quality()`. Scan for newly discovered low/failed files retains default `"legacy"`.

**Tests:**
- `test_local.py`: 4 new checks — `schema_version=1` in summary output, `source=legacy` (default), `source=api` (explicit), migration `source=legacy` for existing entries. Total: 116 checks.

---

## v1.2.1b — Code Hygiene

Technical debt cleanup. No functional changes.

**Build:**
- `build_manifest.py` added — single source of truth for all script lists and signatures shared between build scripts. `SHARED_SCRIPTS`, `SCRIPT_SIGNATURES_BASE`, `RUNTIME_DEPS`, `INFO_INCLUDE_T2/T3`, `DOCS` defined here. Both build scripts import from it — adding a new module requires one edit in one place.
- `build.py` + `build_standalone.py`: all hardcoded lists removed, imported from `build_manifest`. Step numbering unified to `[1/4]`–`[4/4]`.
- `build_all.py` added — runs both build targets sequentially. Standalone build is not started if the standard build fails.

**Shared utilities:**
- `garmin_utils.py` added — shared helpers with no project-module dependencies. Contains `parse_device_date()` (consolidated from `garmin_api.py` and `garmin_quality.py`) and `parse_sync_dates()` (extracted from `garmin_config.py`).
- `garmin_config.py`: SYNC_DATES parsing loop replaced by `garmin_utils.parse_sync_dates()`. `from datetime import date` import removed. Docstring principle ("no logic") now holds.
- `garmin_api.py` + `garmin_quality.py`: local `_parse_device_date()` definitions removed, replaced with `_parse_device_date = utils.parse_device_date` alias.

**Testing:**
- `test_local.py`: new section 8 (`garmin_utils`) with 11 checks covering `parse_device_date` and `parse_sync_dates`. Makes import failures from `garmin_utils` immediately identifiable instead of surfacing as a cascading `ImportError` in section 1.

---

## v1.2.1 — Bug Fixes + Security + Polish

Bug fixes, security improvements, and GUI polish. No architectural changes.

**Bug fixes:**
- `garmin_api.py`: `login()` no longer calls `sys.exit(1)` on failure — replaced with `GarminLoginError` exception. `sys.exit(0)` on user cancel replaced with `return None`. `garmin_collector.py` catches both cases and closes the session log cleanly in all exit paths.
- `garmin_api.py`: `fetch_raw()` now returns `(raw, failed_endpoints)` tuple instead of just `raw`. Failed endpoints are explicitly tracked and logged as warnings by the collector. Previously the `success` flag from `api_call()` was silently discarded.
- `garmin_normalizer.py`: `_normalize_api()` now validates types of all known structured keys before passing data downstream. Keys with unexpected types (e.g. a string where a dict is expected) are removed and logged. Prevents silent corruption from unexpected Garmin API responses.
- `garmin_quality.py`: `QUALITY_LOCK = threading.Lock()` added at module level. `garmin_collector.py` acquires it around all quality log read-modify-write sequences (steps 3, 6, and 8+9). Preventive — the UI mutex already prevents concurrent access in practice, but the lock makes the invariant explicit and safe for future features.

**Security:**
- `garmin_security.py`: Fixed salt replaced with `os.urandom(16)` random salt generated on each `save_token()`. New token file format: `[salt 16B][nonce 12B][ciphertext]`. Salt is read back on `load_token()`. Eliminates fixed-salt weakness — each save produces a unique ciphertext. Existing token files in the old format will fail to decrypt on first run — a clean re-login is required (no health data lost).
- `garmin_app.py` + `garmin_app_standalone.py`: Recovery dialog text corrected — previously implied that re-entering the encryption key would restore the saved token. With random salt this is no longer possible; the dialog now correctly states that a re-login will follow.

**GUI:**
- All remaining German labels translated to English: "Min. Tage pro Run" → "Min. Days per Run", "Max. Tage pro Run" → "Max. Days per Run", messagebox "Fehlerhafte Datensätze gefunden" → "Incomplete records found".
- Request delay changed from fixed `1.5s` to random float between configurable min/max (default `1.0`–`3.0s`). GUI shows two fields: "Delay min (s)" / "Delay max (s)". ENV: `GARMIN_REQUEST_DELAY_MIN` / `GARMIN_REQUEST_DELAY_MAX`.
- Export date range: leaving "From" or "To" empty now defaults to the oldest/newest file in `summary/` instead of a hardcoded 90-day window.
- Default data folder changed from `C:\garmin` to `Path.home() / "garmin_data"` — works on all systems regardless of drive letter.

**Testing:**
- `test_local.py`: 3 new QUALITY_LOCK tests, 2 `fetch_raw` mocks updated to tuple return, `_derive_aes_key` tests updated for salt parameter, `import threading` moved to top-level. Total: 112 checks (previously 98).

---

## v1.2.0 — Collector Refactoring + Token Persistence + Architecture Extension

Architectural overhaul of the collector pipeline plus encrypted token persistence. The collector changes have no end-user impact. Token persistence eliminates repeated SSO logins that triggered Captcha/MFA, especially critical in the Standalone version.

**New modules:**
- `garmin_config.py` — all ENV variables, constants, and derived paths centralised here. No module reads `os.environ` directly anymore.
- `garmin_api.py` — login, `api_call`, `fetch_raw`, `get_devices` extracted from collector. `login()` is now a standalone function. `_STOP_EVENT` injection extended here for standalone stop support.
- `garmin_normalizer.py` — new adapter layer between data sources and the pipeline. `normalize(raw, source)` as single entry point. `summarize()` moved here from collector. Extensible for future import sources (bulk, CSV, manual).
- `garmin_quality.py` — sole owner of `quality_log.json`. All quality functions extracted from collector. `cleanup_before_first_day()` now called by GUI Clean Archive button instead of inline write logic.
- `garmin_sync.py` — date strategy extracted from collector. `resolve_date_range` receives `first_day` as parameter, `get_local_dates` receives `recheck_dates` as parameter — no internal file reads.
- `garmin_import.py` — placeholder for future Garmin bulk export import. Structure and interfaces defined, implementation planned for a later version.
- `garmin_writer.py` — new module. Sole owner of `raw/` and `summary/`. Single public entry point: `write_day(normalized, summary, date_str) -> bool`.

**Collector changes:**
- `garmin_collector.py` reduced to thin orchestrator — coordinates modules, no write logic, no business logic
- `_should_write(label)` — isolated decision function: returns `True` if quality label is acceptable for writing
- `_process_day(client, date_str)` — isolated processing function: fetch → normalize → summarize → assess → write. Returns `(label, written)`
- `summarize()`, `safe_get()`, `_parse_list_values()` moved to `garmin_normalizer.py`
- Direct file writes (`json.dump` to `raw/` and `summary/`) replaced by `garmin_writer.write_day()`
- Config block (60 lines) replaced by `import garmin_config as cfg`
- 19 functions removed (moved to their respective modules)
- 5 legacy aliases removed (`_upsert_failed`, `_remove_failed`, `_load_failed_days`, `_save_failed_days`, `_mark_quality_ok`)
- `MAX_DAYS_PER_SESSION` (default 30) applied in fetch loop — `0` = unlimited

**Quality log changes:**
- Quality level `"med"` renamed to `"medium"` throughout — `assess_quality()`, `_upsert_quality()`, all log strings
- Automatic migration: existing `"med"` entries in `quality_log.json` are upgraded to `"medium"` on first load
- `write` field added to every day entry: `true` = files written successfully, `false` = write skipped or failed, `null` = pre-v1.2.0 entry (unknown)
- `_upsert_quality()` extended with `written` parameter — collector passes the result from `garmin_writer`

**App changes:**
- `garmin_app.py` + `garmin_app_standalone.py`: Clean Archive Button now calls `garmin_quality.cleanup_before_first_day()` instead of writing `quality_log.json` directly
- `garmin_app_standalone.py`: `_STOP_EVENT` injection extended to `garmin_api` module
- Version bumped to v1.2.0 in both GUI files

**Token Persistence (new in v1.2.0):**
- `garmin_security.py` — new module. Sole authority over token encryption/decryption. AES-256-GCM + PBKDF2-HMAC-SHA256 (600k iterations). No plaintext on disk
- `garmin_api.py`: `login()` extended with 3-path token flow — token valid → no SSO; token expired → 429 warning popup → SSO; no token → SSO + save
- `garmin_config.py`: `GARMIN_TOKEN_FILE = LOG_DIR / "garmin_token.enc"` added
- `garmin_app.py` + `garmin_app_standalone.py`: Token lamp added (4th indicator, shown before Login), Test Connection button click removed (check runs automatically on Sync/Timer), Reset Token button added, enc-key setup popup and token-expired warning popup added
- New dependency: `cryptography` (AES-256-GCM)
- Token file stored in `LOG_DIR` — not in `BASE_DIR` root to avoid accidental deletion

**Build changes:**
- `build.py` + `build_standalone.py`: `garmin_security.py`, `garmin_writer.py`, and `cryptography` added to script lists and dependency checks
- `validate_scripts()` added to both build scripts — pre-build check that verifies all required scripts are present and contain their expected function/class signatures. Build aborts immediately with a clear message if any check fails. Catches missing files and accidentally replaced file content before PyInstaller runs

**Testing:**
- `test_local.py` added — local test script covering all core modules (98 checks: config, sync, normalizer, quality incl. migrations, writer, collector internals, security crypto layer). No network, no API, no GUI required. Run with `python test_local.py`

---

## v1.1.2 — First Day Patch
- `first_day` anchor added to `quality_log.json` — detected once on first run (devices → account profile → fallback → oldest local file), never overwritten
- Device history (`name`, `id`, `first_used`, `last_used`) stored in `quality_log.json`, refreshed on every successful login
- One-time backfill on upgrade: all existing `raw/` files (including `high`/`med` quality) are now registered in the quality log — previously only `low` and `failed` days were tracked
- Auto mode and background timer now read `first_day` directly — no repeated device API calls on every sync
- **Clean Archive** button added to CONNECTION section — preview popup lists all files before `first_day`, deletes on confirm
- Bug fix: device dates stored as Unix timestamps are now correctly converted to ISO dates on read and write
- `_parse_device_date()` helper added for robust timestamp normalisation
- `_backfill_quality_log()`, `_set_first_day()`, `cleanup_before_first_day()` added to `garmin_collector.py`

---

## v1.1.1 — Background Timer + Quality Level
- Background timer added — automatically repairs and fills the archive while the app is open
- Three modes per cycle: **Repair** (failed days), **Quality** (low-content days), **Fill** (completely missing days)
- Configurable interval (min/max) and days-per-run (min/max)
- Live countdown shown in timer button
- Own connection test before first run
- Stops cleanly on app close or when all queues are empty
- Background sessions logged with `garmin_background_` prefix — source immediately identifiable in `log/fail/`
- `quality_log.json` replaces `failed_days.json` — automatic migration on first run
- `GARMIN_REFRESH_FAILED=1` flag: days with `recheck=true` treated as missing and re-fetched
- Content-based quality assessment replaces file-size heuristic
- `assess_quality(raw)` returns `high`, `medium`, `low`, or `failed` based on actual data content
- `high`: intraday data present (HR values, stress curve, sleep stages)
- `medium`: daily aggregates only — expected for Garmin data older than ~1–2 years
- `low`: minimal summary-level data only
- `failed`: API error, no usable file
- `LOW_QUALITY_MAX_ATTEMPTS` (default 3): after N attempts without improvement, `low` days set `recheck=false` permanently

---

## v1.1.0 — Failed Days + Session Logging
- Failed and incomplete days tracked in `failed_days.json`
- Popup before sync: re-fetch failed days in current range (Ja/Nein)
- Session logging: every sync writes a full DEBUG log to `log/recent/`
- Sessions with errors or incomplete downloads copied to `log/fail/` permanently
- Rolling limit: 30 files in `log/recent/`

---

## v1.0 — Standalone EXE
- Target 3 introduced: fully self-contained standalone EXE — no Python required on target machine
- `garmin_app_standalone.py` — uses `_run_module()` instead of `_run_script()`, scripts run as imported modules in threads
- Output capture via `_QueueWriter` / `_QueueHandler` → Queue → 50ms poll → GUI log
- Stop mechanism via `threading.Event` injected into module dict
- `build_standalone.py` added
- Log level toggle added: Simple (INFO) / Detailed (DEBUG)
- Hint shown in GUI if log level is changed while a sync is running
- Connection test indicators added: Login / API Access / Data
- Each indicator turns green on success, red on failure
- Connection test result cached for the session — subsequent syncs skip re-testing
- GUI polish and visual refinements

---

## v0.9 — Rename + ZIP Cleanup
- File and folder naming cleaned up
- ZIP packaging refined for distribution

---

## v0.6 — Window Size + Export Range
- Window size adjustments
- Export date range fields added to GUI

---

## v0.5 — Config
- Settings saved to `~/.garmin_archive_settings.json`
- All config fields editable in GUI without touching source files

---

## v0.4 — Keyring
- Password stored in Windows Credential Manager via `keyring`
- Never written to disk as plain text

---

## v0.3 — ZIP
- Build output packaged as ZIP for distribution

---

## v0.2 — Stop + Link
- Stop button added for collector
- GitHub link added to header

---

## v0.1 — Folder Structure
- `raw/` and `summary/` two-layer archive structure established
- `scripts/` and `info/` subfolders introduced

---

## v0 — Stable Baseline
- Initial working version: Target 2 standard EXE (Python required on target)
- GUI with basic settings, sync, and export buttons
- `garmin_collector.py` fetches and archives Garmin Connect data
- Excel and HTML export scripts

## Pre-v0 — Early Experiments
- Basic idea
- First Python scripts
