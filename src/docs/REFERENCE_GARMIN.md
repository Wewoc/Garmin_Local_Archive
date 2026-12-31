# Garmin Local Archive — Garmin Pipeline Reference

Technical reference for the Garmin data pipeline (`garmin/`).
For shared paths, constants, and project structure see `REFERENCE_GLOBAL.md`.
For the broker request/response contract (`field_map.get()`) see `REFERENCE_BROKER.md`.
For the layout of Garmin's account data export (the input of the bulk import) and its known quirks see `REFERENCE_GARMIN_EXPORT.md`.

---

## Pipeline overview


```
garmin_app.py (GUI)
  └── build_env_dict() / apply_env()
        └── garmin_collector.main()
              ├── garmin_quality._load_quality_log()
              ├── garmin_quality._backfill_quality_log()   (first run only)
              ├── garmin_quality.get_low_quality_dates()
              ├── bulk recheck flagging                    (source:bulk + ≤130d → recheck:true)
              ├── garmin_api.login()
              ├── garmin_api.get_devices()
              ├── garmin_quality._set_first_day()
              ├── garmin_sync.get_local_dates()            (bulk_upgrade_dates always excluded)
              ├── garmin_sync.resolve_date_range()
              ├── garmin_collector._run_self_healing()
              ├── per day:
              │     garmin_collector._fetch_and_assess()
              │       ├── garmin_api.fetch_raw()
              │       ├── garmin_validator.validate()      → label:failed if critical
              │       ├── garmin_normalizer.normalize()
              │       ├── garmin_normalizer.summarize()
              │       └── garmin_quality.assess_quality()  ← pure, no validator param
              │     [range-warning downgrade if >3 out_of_range]
              │     downgrade check                        → skip write if new < existing
              │     garmin_collector._write_assessed()     → skipped on downgrade
              │     garmin_quality.record_attempt()        (upsert + save, atomic)
              │     garmin_quality._save_quality_log()     (per-day crash-resilience, skip_backup=True)
              └── garmin_quality._save_quality_log()       (final safety-net save after loop)
```

**Invariants:**
- `garmin_validator.py` always runs before `garmin_normalizer.py`
- `garmin_writer.py` is sole write authority for `raw/` and `summary/`. `raw/` holds only what the API delivered; since v1.7.6.1 a day with an aggregates file in the bulk store gets a resolved `summary/` (API data first, the export fills what is missing — field by field inside a section since v1.7.6.3) — see `garmin_writer.py` below
- `garmin_writer.write_day()` / `write_summary_only()` / `rebuild_summary()` return `False` when nothing was written (a write error, or an aggregates/raw file of the day that cannot be read); every caller evaluates the result (v1.7.6.1, F-4/F-5/F-6): silo repair #3/#7, `regenerate_raw.py`, the schema migration, the fetch loop of `main()` (for a writable label) and the mirror import count it as an error of the day
- `garmin_quality.py` is sole write authority for `quality_log.json`
- `garmin_backup.py` is sole write authority for `garmin_data/backup/raw/` and `backup/log/`, `garmin_backup_source.py` for `backup/source/`, `garmin_backup_bulk.py` (v1.7.6.2) for `backup/bulk/`. `garmin_backup_common.py` (v1.7.6.2) is the monthly folder / ZIP flow they share and owns nothing; `garmin_backup_bulk.py` only reads the bulk store
- `garmin_source_writer.py` is sole write authority for `garmin_data/source/` and `source_api_log.json` (v1.6.0.2 — genuinely enforced since v1.6.0.4.6: mirror bypass closed)
- `source/` contains exclusively live API responses — bulk import never writes to `source/`, not even during backfill (v1.6.0.2)
- `source/` files with `intraday_present=True` are never overwritten by a degraded response — Conservative guard in `write_source()` (v1.6.0.4.6). `force=True` (v1.7.1.7) bypasses this guard entirely — used exclusively by the deliberate per-day Force-Refetch path (`garmin_collector.run_force_refetch_preview()`), never by the normal sync path
- `garmin_force_refetch.py` is sole write authority for `garmin_data/backup/force_refetch/` (v1.7.1.7) — pre-overwrite `source/` snapshots for Force-Refetch, deliberately separate from `AUTORESTORE_DIR` (different purpose: quality_log-wide defect recovery vs. single-day safety net before an intentional freeze-guard bypass); since v1.7.9.6 (blocks P5b and P5c-2a) it also owns `backup/force_refetch/personal/` (the two Personal day files of a day, byte for byte) and `backup/force_refetch/personal/summary/` (its `summary/` file): the safety copies of the Personal Force-Refetch
- `garmin_migration_snapshot.py` (v1.7.6.3, removable) is sole write authority for `garmin_data/backup/migration/` — the safety copy of `raw/`, `summary/` and the quality log that the migration makes before its first write; `garmin_track_migration.py` owns no files and writes only through `garmin_writer` and `garmin_quality`
- `garmin_collector.py` is the stop-event orchestrator (v1.5.6.3) — `set_stop_event(ev)` registers the event on the collector and distributes it to `garmin_api` in one call. The GUI calls `main(stop_event=ev)`; no module ever reads `_STOP_EVENT` via `globals()`. Since v1.7.9.9 the event does not outlive its run: the standalone `_run()` clears the signal in `garmin_api` afterwards, but only if it is still its own; `garmin_live_fetch` registers its own event when none is set and removes only that one
- `garmin_mirror.py` is sole owner of the mirror operation — delegates to `garmin_container.py` for container creation. `is_import_ready()` removed (v1.5.6.2) — import source selected via file picker, not stored path
- `garmin_container.py` is sole owner of `mirror.gla` — no other module reads or writes the container file directly
- `garmin_import_mirror.py` is sole owner of the mirror import operation — orchestrates only, never writes directly
- `normalize()` is never called during mirror import — raw in mirror is already normalized
- Container keys use POSIX forward-slash separators (`rel.as_posix()`) — cross-platform consistency
- `mirror.gla` is written atomically: `mirror.gla.tmp` → `fsync()` → `os.replace()` — interrupted writes never produce a corrupt container. Since v1.7.8.2 through `atomic_io.write_atomic_stream` with the strict `fsync` mode (an `fsync` error fails the mirror) and up to five attempts on a locked file
- Password for `lock()` may be cached in WCM (user opt-in). Password for `unlock_meta()` / `fulfill_order()` is entered via `QFileDialog` file picker — no path configuration required on import device
- `garmin_utils.py` and `garmin_validator.py` are leaf nodes — no project-module imports
- `garmin_silo_check.py` is a leaf node — imports only `garmin_config` + stdlib. Read-only. No writes, no imports of write modules (v1.6.0.4.7)
- `garmin_repair_devices.py` (v1.7.6.9, removable) never writes a file itself: the quality log only through `garmin_quality.record_device_from_files()` + `_save_quality_log()` + `save_device_table()` under one `QUALITY_LOCK` hold, the safety copy only through `garmin_migration_snapshot.create_snapshot(stores=("quality_log",))`; `bulk/` is only read. A caller that keeps its quality log in memory must hand it over (`quality_data=`)
- `entry["device_source"]` describes the `entry["device_id"]` of the same entry (v1.7.6.9): whoever writes a `device_id` through `_upsert_quality()` / `record_attempt()` replaces the key or, with no `device_source`, removes it; a call without a `device_id` leaves both alone. The mirror import passes the key on. Entries from the account's own data (API) never carry it
- `garmin_repair_predictions.py` (v1.7.6.10, removable) never writes a file itself: `raw/` + `summary/` only through `garmin_writer.write_day()`, the quality log only through `garmin_quality` (`touch_last_checked()` + `record_field_labels()` + `_save_quality_log()`) under one continuous `QUALITY_LOCK` hold, the safety copy only through `garmin_migration_snapshot.create_snapshot(stores=("raw", "quality_log"))`. A caller that keeps its quality log in memory must hand it over (`quality_data=`)
- `garmin_catchup_predictions.py` (v1.7.6.11.2, removable) never writes a file itself: `raw/` + `summary/` only through `garmin_writer.write_day()`, `source/` only through `garmin_source_writer.patch_source_field()` (additive: only for a day that has a source file and an empty field), the quality log only through `garmin_quality` (`touch_last_checked()` + `record_field_labels()` + `record_field_given_up()` + `_save_quality_log()`) under one continuous `QUALITY_LOCK` hold, the safety copy only through `garmin_migration_snapshot.create_snapshot()` after the range calls and before the first write. It never overwrites a `race_predictions` field a day holds (own date or foreign), asks only for days that have an entry in the quality log, no field and a give-up counter below 2, and needs at least one day with a prediction of its own date as basis. A caller that keeps its quality log in memory must hand it over (`quality_data=`)
- `race_predictions` of a day holds only a prediction whose `calendarDate` is that day (v1.7.6.10): until v1.7.6.9 `get_race_predictions()` was called without a date (a snapshot endpoint — the answer is the current prediction, dated with the day of the call) and the answer was filed under the day that was asked for. Since v1.7.6.10 `garmin_api.fetch_raw()` asks `get_race_predictions(day, day, "daily")` (a list, one entry per day of the range) and keeps the entry of the day as the field (a dict, as before); no entry (on the measured account the API held none for a day in 2024) means no field and is not a failed endpoint. `garmin_normalizer.normalize(..., source="api")` additionally leaves out a prediction dated another day than the dict's own `date` (`own_day_prediction()`: the net under it for a dict answer of another day, and the rule for every way that builds a raw day from an API-shaped dict — the fetch, the silo repair #3 and the track migration rebuild days from old `source/` files); `source/` is written before that and keeps the answer as `fetch_raw()` returned it; `assess_quality_fields()` rates the field `medium` only for a matching date, `failed` otherwise
- `garmin_repair_resting_hr.py` (v1.7.5.7, removable) never writes a file itself: `raw/` + `summary/` only through `garmin_writer.write_day()`, `quality_log.json` only through `garmin_quality` (`touch_last_checked()` + `_save_quality_log()`), under one continuous `QUALITY_LOCK` hold. A caller that keeps its quality log in memory must hand it over (`quality_data=`) — a copy loaded by the repair would be overwritten by the caller's next save
- `garmin_repair_body_battery.py` (v1.7.9.7, removable) never writes a file itself: `summary/` only through `garmin_writer.write_summary_only()`, `quality_log.json` only through `garmin_quality` (`touch_last_checked()` + `_save_quality_log()`) under one `QUALITY_LOCK` hold, the safety copy of `summary/` and the log through `garmin_migration_snapshot`; a day is marked and the log saved before its summary is written
- `garmin_bulk_writer.py` (v1.7.6) is sole write authority for `garmin_data/bulk/raw/`, `garmin_data/bulk/aggregates/` (v1.7.6.1) and `garmin_data/bulk/source/`. The API sync never writes there, and the bulk writer never writes `raw/`, `source/` or `summary/`. It decides only whether a day may be replaced; which days and file types are written is the import's business
- A bulk day (series file or aggregates file) is never replaced by a smaller state: fewer source files, or a set that is not a superset, keeps the stored day; a day written by a newer schema version is kept. A day file that cannot be read for I/O reasons is `unreadable` (v1.7.6.1, F-1): it is not touched and the write answers `failed`; a damaged file (not JSON) still counts as `new`, the new write is the repair
- `garmin_bulk_fit_reader.py`, `garmin_bulk_export_scanner.py` and `garmin_bulk_normalizer.py` (v1.7.6) are leaf nodes — stdlib only, no project imports, no `garmin_config`. No entry name of the export is returned, counted or logged (the names carry the account's e-mail address): counters and hashes only
- `garmin_export_scan.py` (v1.7.7, removable, marker `EXPORT-SCAN v1.7.7`) is a leaf node — standard library only, no project import, no `garmin_config`, no logging — and only reads the export; the one thing it writes is the pair of report files (`export_scan_report.json`, `export_scan_report.txt`) into the folder its caller names. `garmin_export_scan_fit.py` and `garmin_export_scan_day.py` import the bulk modules and write nothing. No file name of the export (the names carry the account's e-mail address), no value and no text of an exception is returned or logged by `scan`, `scan_field`, `scan_fit` or the reports; `read_values()`, `read_rows()`, `read_windows()` and `garmin_export_scan_day.read_day()` are the only functions that return values or times, and the window keeps them in memory only
- `garmin_bulk_import.py` (v1.7.6) orchestrates only; it never touches `quality_log.json`, the backup or the API store. The caller marks the written days (`garmin_collector._mark_bulk_days()` → `garmin_quality.record_bulk_intraday()`, under `QUALITY_LOCK`). Since v1.7.6.2 the bulk store is covered by `garmin_backup_bulk.py` (backup), the container sections `bulk` and `bulk_source` (mirror) and the silo check (#5/#7 by the names of the aggregates files, #8/#9 below)
- `garmin_bulk_json_import.py` (v1.7.6.1) orchestrates only, like `garmin_bulk_import.py`: it never touches `quality_log.json`, `raw/`, `summary/` or the backup. The caller makes the summaries of the written days and the quality-log entries and marks (`garmin_collector._finish_aggregates()` → `_apply_aggregates()`, under `QUALITY_LOCK`, one save). A day of the export that is invalid or has too little data is rejected and reported; it is not a failure of the run (a rerun would reject it again). Since v1.7.6.7 the result also carries an inventory of the export (`garmin_import.build_inventory()`: counts per known kind and folder groups of what is not known, never a file name)
- `garmin_bulk_rebuild.py` (v1.7.6.5, removable) orchestrates only, like `garmin_bulk_json_import.py`, and works without the export: it reads the JSON originals kept in `bulk/source` itself (the SHA-256 of the bytes must equal the file name; a file that cannot be read, does not match its name or is not JSON is damaged: counted, skipped, and the run is not `ok`; a file of no known kind is only counted — since v1.7.6.7 without a warning per file, because the kept originals of `gear`, `personalRecord`, `courses` and the zone files, which have no content rule, are among them), lets `garmin_import.days_from_originals()` build the days and writes each one through `garmin_bulk_json_import.store_day()`, the step the import uses; `garmin_bulk_writer` stays the only writer. It creates no original and touches no quality log, `raw/`, `summary/` or backup. The caller (`garmin_collector._run_bulk_rebuild()`) makes the summaries, quality-log entries and marks of the written days with `_finish_aggregates(summary, quality_data)` on the run's own quality log
- `entry["bulk"]` in the quality log (a dict, keys `intraday` and `aggregates` = import date) is not `entry["source"] == "bulk"`: the first marks days with data in the bulk store (series, daily values), the second marks days of the older JSON import and the entries made for export-only days. A day with an aggregates file but no `raw/` file has an entry with `source` `bulk` and `write` false, so the start-up integrity check does not call it missing
- `QUALITY_LOCK` must be held around all load-modify-save sequences
- `garmin_backup_common.py` (v1.7.6.2) is a leaf node — standard library only; it knows no path of `garmin_config` (a `BackupKind` carries them). `garmin_backup_bulk.py` imports it and `garmin_config` (lazily), nothing else; both never raise: an error ends in the returned numbers and the log, a failed bulk backup is a warning at the caller (`garmin_collector._run_bulk_backup()`), never a failed run. Since v1.7.6.2.1 `garmin_backup.py` and `garmin_backup_source.py` are thin shells over `garmin_backup_common` as well (they import it and `garmin_config`, no pipeline module)
- A ZIP of the bulk originals is never appended to (v1.7.6.2): a prefix with new files gets a new ZIP written next to the old one (`<xx>.zip.tmp`: old entries copied, new ones added), verified, swapped in with `os.replace`; a ZIP that cannot be read or fails its check is left untouched and reported (`damaged_zips`). The monthly ZIPs of the day-file backups (raw, source, bulk day files) are checked before anything is appended or replaced (v1.7.6.2.1, finding F-9): a ZIP that does not open or fails its check is left untouched, the month folder stays as the fallback and one error line names the ZIP; a ZIP a call began and could not finish is removed again, so the next run builds it from the folder. The append mode itself is not atomic: an interrupted append can still damage a ZIP, the next run reports it and appends nothing more
- Files of the bulk store come back only through `garmin_bulk_writer` (v1.7.6.2): the mirror import and the silo repair (#8/#9) hand bytes to `import_day_file()` / `store_original()`, which validate them, check the hash and write atomically; the importer and the repair never write a bulk file themselves
- The Personal API store `garmin_data/personal/` (v1.7.9.3 to v1.7.9.5; the whole line is not released yet) has one sole write authority, `garmin_personal_writer.py` (`personal/raw/`, `personal/source/` and the counter file `personal_empty_answers.json`); nothing else writes there, and the writer never writes `raw/`, `source/`, `summary/` or the quality log. It is backed up by `garmin_backup_personal.py` (sole owner of `garmin_data/backup/personal/`) and mirrored as the container sections `personal` and `personal_source`. The modules of the group are described below, after `garmin_backup_bulk.py`
- `garmin_personal_force.py` (v1.7.9.6, blocks P5c-1, P5c-2b and P5e) owns no file. Its `commit()` writes only through the owners: the silo and the counter through `garmin_personal_writer` (`force_write_day`, `restore_personal_day_file`, `reset_empty_answer`), `summary/` through `garmin_writer.rebuild_summary`, the safety copies through `garmin_force_refetch`, and the entry and the mark of the quality log through `garmin_personal_finish` on a log it loads and saves once under `QUALITY_LOCK`. Only the Personal Force-Refetch modules may name `force_write_day` and `restore_personal_day_file` (`tests/test_static.py`, guard 7d); the imports of the module are pinned (guard 7f). `garmin_writer.day_winners()` only reads (guard 5j2)
- `garmin_personal_key.py` is the sole authority over `garmin_data/log/personal_key.enc` and the Credential Manager entry `personal_api_enc_key`: the key is registered with `garmin_redact` and never reaches a log line, an error text, a mirror or a backup
- `garmin_density.py` is a leaf node (standard library only): the one place of the rule "the side with more content wins" (stage, then real values, a tie goes to `raw/`); `garmin_writer` (resolver of the summary), `garmin_health_map` (broker) and `garmin_personal_writer` use it, nobody keeps a second copy
- `fetch_raw()` returns `(raw, failed_endpoints)` — never raises
- `_fetch_and_assess()` returns `(label, normalized, summary, fields, val_result)` — never raises; since v1.7.9.0 an optional last parameter `info` (an out-parameter dict that only `main()` passes) is filled with `failed_endpoints` and `stopped`, the tuple itself did not change
- `garmin_backup` must never import `garmin_writer` or `garmin_quality` — avoids circular imports
- `normalize()` is never called during mirror import — raw in mirror is already normalized
- `garmin_live_fetch.py` is sole write authority for `garmin_data/live/` (v1.6.5) — single-file snapshot of the current day, no history, replaced by every fetch that got an answer (v1.7.9.9: if no endpoint answers, the file stays as it is). No `quality_log.json` contact, no validator/normalizer
- `garmin_health_map.py` shifts every intraday timestamp to the recording device's local time, derived per-day from Garmin's own `startTimestampGMT`/`Local` section metadata — never the system clock, never a hardcoded `zoneinfo` zone (v1.6.5.6, see "Timestamp handling" below)
- `garmin_api_capability.py` is sole write authority for `garmin_api_capability_config.json` — leaf node, imports only `garmin_config`, `atomic_io` (since v1.7.8.2, the shared write helper) + stdlib (v1.6.8)
- The 15 baseline `fetch_raw()` endpoints always run — the API-Capability-Scan config can never disable them, only add optional candidates (v1.6.8, Archive-First)
- API-Capability-Scan candidates are double-gated before joining a sync run: `enabled_by_user == True` **and** `status == "found"` — a hand-edited config file can never activate an endpoint that was never confirmed present (v1.6.8)
- Capability config is read once per sync run as an immutable snapshot, inside the same `QUALITY_LOCK` the sync loop already holds — `run_capability_scan()` reuses this same lock rather than introducing a second one: it never writes `quality_log.json` itself, but does share the Garmin client with the sync, and the two must never run concurrently (v1.6.8)
- API-Capability-Scan candidates reach `summary/` — and therefore `get()`/`list_fields()` — only if `garmin_normalizer.summarize()` is explicitly extended for that candidate; landing in `raw/` alone is not sufficient, `summarize()` is a fixed field list, not a generic passthrough. Seven candidates are wired this way: `body_weight`, `calories_resting` (v1.6.8 pilot), `hydration_ml`, `endurance_score`, `hill_score`, `fitness_age` (v1.6.8 Session 4), `blood_pressure` (six `bp_*` scalar fields, v1.7.1.14, Issue #7). The remaining 12 are exposed as archived in `raw/` (no value extraction) via `get_raw()`/`list_raw_fields()` instead — see "Raw-passthrough fields" below — rather than left archived-but-unreachable
- `list_fields(active_only=True)` additionally excludes API-Capability-Scan candidate fields whose endpoint is not `enabled_by_user` in the capability config — used by the Custom Dashboard field picker and Explorer (v1.6.8 Session 4, "Governance B"). Baseline fields and raw-passthrough fields are unaffected: baseline fields are absent from the gating dict by design, raw-passthrough fields aren't part of `list_fields()`'s registry at all

---

## `garmin_app_controller.py`

Layer 3 — no tkinter, no Qt, no GUI imports. Sits between the GUI layer and
the Garmin pipeline: owns ENV construction, archive stats, connection
testing, and the Background Timer's candidate logic. No file ownership of
its own — reads and decides, never writes a file; `apply_env()` changes only the
environment of the process and the loaded `garmin_config` (v1.7.9.9). See also `GLA_HANDBUCH.md` §14.

| Function | Purpose |
|---|---|
| `build_env_dict(s, refresh_failed=False)` | Pure ENV dict builder — no side effects, no `os.environ` write. Caller decides how to apply (`Popen env=` or `apply_env()`). Empty pause fields become `5.0` / `20.0` (v1.7.9.9) |
| `apply_env(env)` | v1.7.9.9. Writes `env` to `os.environ` and reloads `garmin_config`, which reads the environment only when it is loaded. A value it cannot use raises `ConfigValueError`; the environment and the module are then as before. Callers: `garmin_app_standalone._run()`, `app/outputs/sync.py::run_live_fetch()`. For the data folder alone: `archive_env.apply_base_dir()` |
| `restore_env(before)` | v1.7.9.9. Puts variables back to an earlier state (`None` = the variable was not there) |
| `ConfigValueError` | v1.7.9.9. Raised by `apply_env()`; carries the text of the original error |
| `quality_log_readable(s)` | v1.7.9.9. `False` if `quality_log.json` exists but cannot be read as a log; a missing file is `True`. Asked by `_timer_loop()` before it says "Archive complete". INTENTIONAL DIRECT READ |
| `check_connection(s, callbacks)` | Tests Garmin Connect connectivity in a background thread. Communicates exclusively via callbacks — no GUI access, no `self.after()` |
| `check_integrity(s)` | Runs `garmin_backup.check_raw_integrity()`. Returns `{"missing_days", "no_backup", "total_checked", "error"}` — `error` passed through verbatim from `check_raw_integrity()` or set locally if the ENV/config setup itself fails (v1.6.5.7, Netz 3 Kandidat 2) |
| `get_archive_stats(base_dir)` | Wraps `garmin_quality.get_archive_stats()`. Empty dict on any failure |
| `get_source_stats(s)` | `{"total", "present", "window", "given_up"}` — `total`: all `source/` files; `present`: those within the retry window (`INTRADAY_RETRY_WINDOW_DAYS`, 130 days since v1.7.9.1); `window`: the window itself (the panel takes the number from here and holds no literal); `given_up` (v1.7.9.1, K2.6): the days of `quality_log.json` whose `empty_answers` counter is at the limit and whose quality is not `high`, over all days (no window), counted by `_count_given_up()` straight from the log and independent of `source/`, so it is right even when `source/` is missing; any error gives `0` for `given_up`. INTENTIONAL DIRECT READ. Shown by `panel_archive._source_status_text()` as `Source: N days · x/130d`, plus ` · gave up M` only when M > 0 |
| `_count_given_up(s)` | v1.7.9.1 (K2.6). Number of quality-log entries for which `_gave_up(entry)` holds and whose quality (`quality`, else `category`) is not `high` — a day filled in the meantime does not count. A missing, unreadable or malformed log reads as `0`; never raises. INTENTIONAL DIRECT READ (read-only, no `QUALITY_LOCK`, the same fast-path as the timer functions) |
| `_gave_up(entry)` | v1.7.9.1 (K2.3). `True` when the counter `entry["empty_answers"]` has reached `EMPTY_ANSWER_LIMIT`. The counter counts only as a whole number above 0 (not a bool); a missing key, `None`, text, a float, a negative value and an entry that is no dict read as 0. The controller's own copy of the rule of `garmin_quality.empty_answer_count()` / `should_catch_up()` (a table test compares both); never raises. Used by `timer_run_repair`, `timer_run_quality`, `timer_run_bulk_recheck`, `_count_given_up` and `PanelArchive._check_failed_days_popup` |

Constants (v1.7.9.1): `INTRADAY_RETRY_WINDOW_DAYS` (default 130, environment variable `GARMIN_INTRADAY_RETRY_WINDOW_DAYS`) and `EMPTY_ANSWER_LIMIT` (2) are the controller's own copies of the constants of `garmin_config.py`; the module does not import `garmin/` at module level (see "Documented Exceptions"). Equality tests in `test_app_logic.py` hold the values together, the window with and without the environment variable set.

**Timer-Modi und ihre Kandidaten-Funktionen** — sieben Modi: Bulk Recheck wird in jedem Durchlauf zuerst geprüft; die übrigen sechs wechseln reihum (Repair → Quality → Fill → Source Backfill → Steps Backfill → Bulk Field Backfill), ein Modus ohne Kandidaten wird übersprungen (`panel_timer.py::_timer_loop`, `_mode_cycle`):

| Modus | Funktion | Kandidaten |
|---|---|---|
| Bulk Recheck | `timer_run_bulk_recheck(s)` | `source="bulk"` + `recheck=True` + ≤130 Tage (`INTRADAY_RETRY_WINDOW_DAYS`) + not given up (`_gave_up`), älteste zuerst |
| Repair | `timer_run_repair(s)` | `quality="failed"` + `recheck=True` + not given up (`_gave_up`); no age window |
| Quality | `timer_run_quality(s)` | `quality="standard"` + `recheck=True` + `source≠"bulk"` + ≤130 Tage + not given up (`_gave_up`) |
| Fill | `timer_run_fill(s)` | Tage im Datumsbereich ohne Raw-Datei in `raw/` |
| Source Backfill | `timer_run_source_backfill(s)` | API-Tage (≤130d) ohne `source/`-Datei, kein Bulk |
| Steps Backfill | `timer_run_steps_backfill(s)` | `quality="high"` + `source="api"` + `fields.steps != "high"` (schließt `"medium"`/`"low"`/`"failed"`/fehlend ein) + `field_backfill_attempts.steps < FIELD_BACKFILL_ATTEMPT_LIMIT` (2, analog `bulk_recheck`s Attempts-Limit). Kein Alters-Cutoff mehr (die frühere 140-Tage-Grenze beruhte auf der Annahme, Garmin baue Intraday-Daten älterer Tage ab; widerlegt am 2026-09-26: ein Live-Re-Fetch eines 2,7 Jahre alten Bulk-Tages lieferte das Steps-Intraday-Array vollständig, Garmin löscht oder dünnt keine älteren Daten aus; siehe `changelog/anchor_delivery_bulk-api-backfill-diagnose.md`). Self-terminierend — Kandidat verschwindet sobald `fields.steps` auf `"high"` steht, oder sobald das Attempts-Limit erreicht ist (v1.6.3; Filter auf Wertvergleich + generisches Attempts-Limit statt Alters-Cutoff korrigiert) |
| Bulk Field Backfill | `timer_run_bulk_field_backfill(s)` | `source="bulk"` + mindestens eines von `BULK_GAP_FIELDS` (`hrv`/`spo2`/`body_battery`/`respiration`/`training_status`/`race_predictions`/`max_metrics` — von `load_bulk()` strukturell nie extrahiert) ist `!= "high"` **und** dessen `field_backfill_attempts.<feld> < FIELD_BACKFILL_ATTEMPT_LIMIT`. Kein Alters-Cutoff, kein `recheck`-Flag — getrennt von `bulk_recheck`, das nur das 130-Tage-Fenster abdeckt. Voller Tages-Fetch (`_fetch_and_assess()`, alle 15 Endpunkte auf einmal — ein Bulk-Tag fehlt meist mehrere der 7 Felder gleichzeitig, ein einziger Fetch deckt alle ab), aber additiver Schlüssel-für-Schlüssel-Merge beim Schreiben (`garmin_merge.merge_field()`, dieselbe "nie einen nicht-leeren Wert überschreiben"-Primitive wie bei `steps_backfill`) statt vollem Ersetzen — Bulk und API nutzen für Felder, die Bulk selbst befüllt (z. B. `stress`), inkompatible Roh-Strukturen; ein voller Ersatz könnte ein Feld schlechter machen, obwohl das Tages-Gesamtlabel nicht sinkt (`_check_downgrade()` vergleicht nur das Label, nie einzelne Felder). Kein separater Downgrade-Check nötig — additiver Merge kann per Konstruktion nicht schlechter machen. Self-terminierend pro Feld: ein Tag bleibt Kandidat solange mindestens eines der 7 Felder noch nicht aufgegeben hat, auch wenn andere Felder ihr Limit schon erreicht haben (v1.7.3) |

All seven candidate functions return a sorted `list[date]` (oldest first) or
`None` if there is nothing to do — or if the log cannot be read; `_timer_loop()`
tells the two apart with `quality_log_readable()` (v1.7.9.9). `panel_timer.py`'s `_timer_loop()` checks Bulk
Recheck first, cycles through the other six in rotation
and dispatches the picked batch to
`garmin_collector.py` via `GARMIN_SYNC_DATES` + a mode-specific ENV flag.

Since v1.7.9.1 Bulk Recheck has strict priority and is outside the rotation: as long as `timer_run_bulk_recheck` returns days, every run picks it and `_timer_next_mode` stays where it was (before, the index lookup of `"bulk"` in `_mode_cycle` raised a `ValueError` in the timer thread, which ended silently). A bulk day for which an endpoint fails every time is not counted by the give-up counter and can keep this priority blocked — a known limit. `timer_run_repair`, `timer_run_quality` and `timer_run_bulk_recheck` leave out days the catch-up gave up (`_gave_up()`); `timer_run_source_backfill`, `timer_run_steps_backfill` and `timer_run_bulk_field_backfill` have no such filter. The window functions test `date >= today - window` with the controller's constant; `timer_run_repair` has no window (a `failed` day is a candidate at any age).

---

## Documented Exceptions

Intentional deviations from the invariants above. Each exception is stable by design — not a TODO.

| Exception | Module | Reason |
|---|---|---|
| `regenerate_summaries.py` (the entry as it was until v1.7.6.1: "writes directly to `summary/`") | `support-tools/archive-maintenance/regenerate_summaries.py` | No longer an exception: the tool reads `raw/` and the bulk aggregates and writes `summary/` through `garmin_writer.rebuild_summary()`, so `garmin_writer` stays the sole owner. Kept as a row so that an older reading of this table is not repeated. |
| `regenerate_raw.py` reads/writes `quality_log.json` directly via `_load_quality_log`/`_save_quality_log` | `export/regenerate_raw.py` | Maintenance utility — runs offline, outside the live pipeline, analogous to `regenerate_summaries.py`. Uses `garmin_writer.write_day()` for `raw/`/`summary/` writes (unlike `regenerate_summaries.py`); direct quality-log access is needed to apply downgrade-protected replay. `QUALITY_LOCK` is held correctly around both read and write. |
| `garmin_validator.py` imports `garmin_config` | `garmin/garmin_validator.py` | `garmin_config` is a pure constants module with no project-module imports. `garmin_validator` needs `DATAFORMAT_FILE` path. Leaf-node status refers to pipeline modules — `garmin_config` is infrastructure. |
| `process_status.py` imports `garmin_config` (lazily, inside `is_mcp_running()`) | `process_status.py` | Same reasoning as `garmin_validator.py` above — needs `MCP_HTTP_PORT`, `garmin_config` is infrastructure, not a pipeline import. Kept lazy (not module-level) specifically so this Leaf-Node stays safe to import from `scheduler/daily_update.py` at any point in its startup sequence — a module-level import here would risk the same premature-`GARMIN_OUTPUT_DIR`-caching bug `daily_update.py` already guards against elsewhere (v1.7.2.4). |
| Controller timer functions read `quality_log.json` directly | `app/garmin_app_controller.py` — `timer_run_repair`, `timer_run_bulk_recheck`, `timer_run_quality`, `timer_run_source_backfill`, `timer_run_steps_backfill`, `timer_run_bulk_field_backfill`; since v1.7.9.1 also `get_source_stats` and `_count_given_up`; since v1.7.9.9 `quality_log_readable` | Read-only analytical fast-path. No mutation, no ownership transfer, no `QUALITY_LOCK` required. `garmin_quality` provides no filtered-list API for these queries; adding one would inflate the module into a query gateway. |
| `PanelArchive._check_failed_days_popup()` reads `quality_log.json` | `app/panel_archive.py` | Read-only pre-flight check in GUI context, the same fast-path as the controller's timer functions (no mutation, no `QUALITY_LOCK`): counts the `failed` days of the selected range for the question "Incomplete records found". Since v1.7.9.1 it does not count a day the catch-up gave up (`_ctrl._gave_up()`, the controller's function, so there is no second text of the rule): the collector no longer fetches such a day, and the question would come back at every sync. |
| Controller copies of `INTRADAY_RETRY_WINDOW_DAYS`, `EMPTY_ANSWER_LIMIT` and `_gave_up()` | `app/garmin_app_controller.py` | v1.7.9.1 (K2). The controller imports modules from `garmin/` only lazily, and its timer functions read `quality_log.json` directly (the exception above), so it holds its own copies instead of an import: the window (read from the same environment variable `GARMIN_INTRADAY_RETRY_WINDOW_DAYS`, with the same default and the same `int()` parse as `garmin_config.py`, so a variable set in the environment never makes the two differ), the limit, and the rule of `garmin_quality.empty_answer_count()`. Equality tests in `test_app_logic.py` hold them together (with and without the variable set; `_gave_up` against `should_catch_up` in a written-out table and for the limits 1, 3 and 5). The timers also test the window themselves (`date >= today - window`), the same rule as `recheck_is_open()`, without a shared helper. |
| `PanelArchive._check_resting_hr_repair()` scans `raw/` and tests whether `source/` files exist | `app/panel_archive.py` | Read-only pre-flight check in GUI context (v1.7.5.7, removable), same category as `_check_schema_migration()`: scans the archive of the current settings through `garmin_repair_resting_hr.find_candidates(raw_dir, source_dir)`, writes nothing, no `quality_log.json` access. The folders come from `base_dir`, so it does not depend on what `garmin_config` was imported with. |
| `PanelArchive._check_device_repair()` reads `quality_log.json`, the day files in `bulk/raw` and the FIT originals in `bulk/source` | `app/panel_archive.py` | Read-only pre-flight check in GUI context (v1.7.6.9, removable), same category as `_check_resting_hr_repair()`: looks at the archive of the current settings through `garmin_repair_devices.find_candidates(quality_log_file, bulk_raw_dir, bulk_source_dir)`, writes nothing. The folders come from `base_dir`. |
| `PanelArchive._check_prediction_repair()` scans the `race_predictions` field of every `raw/` day | `app/panel_archive.py` | Read-only pre-flight check in GUI context (v1.7.6.10, removable), same category as `_check_resting_hr_repair()`: `garmin_repair_predictions.find_candidates(raw_dir)` with the folder of the current settings, writes nothing, no `quality_log.json` access. The same scan of `raw/` as the resting-HR check. Days that cannot be settled (differing copies, a prediction of a day without a raw file, no usable date) are not offered. |
| `PanelArchive._check_prediction_catchup()` scans the `race_predictions` field of every `raw/` day and the `field_backfill_attempts` counters of `quality_log.json` | `app/panel_archive.py` | Read-only pre-flight check in GUI context (v1.7.6.11.2, removable), same category as `_check_prediction_repair()` and `_check_device_repair()`: `garmin_catchup_predictions.find_candidates(raw_dir, quality_log_file)` with the folders of the current settings; writes nothing, asks Garmin nothing. The number it names is an upper bound (Garmin holds predictions only from a certain date on). |
| `PanelArchive._check_body_battery_repair()` reads `summary/` of every day and `raw/` of the days whose summary lacks the three Body Battery values | `app/panel_archive.py` | Read-only pre-flight check in GUI context (v1.7.9.7, removable), same category as `_check_prediction_repair()`: `garmin_repair_body_battery.find_candidates(raw_dir, summary_dir)` with the folders of the current settings, writes nothing, no `quality_log.json` access. The number is an upper bound: the run decides on the resolved summary. |
| `PanelArchive._check_track_migration()` scans `raw/` and the file names of `source/` and `bulk/aggregates` | `app/panel_archive.py` | Read-only pre-flight check in GUI context (v1.7.6.3, removable, marker `TRACK-MIGRATION v1.7.6.3`), same category as `_check_resting_hr_repair()`: `garmin_track_migration.pending(scan_archive(raw_dir, source_dir, agg_dir))` with the folders of the current settings, writes nothing, no `quality_log.json` access. The scan cannot check the coverage (the full preview does, in the collector); a day the migration leaves alone is offered again at every start until it is gone. |
| `PanelArchive._check_bulk_rebuild()` scans the `schema_version` of the files in `bulk/aggregates` and the file names of `bulk/source` | `app/panel_archive.py` | Read-only pre-flight check in GUI context (v1.7.6.5, removable, marker `BULK-REBUILD v1.7.6.5`), same category as `_check_track_migration()`: reads the whole number `schema_version` of every `garmin_bulk_agg_*.json` (a damaged file or a non-integer counts as nothing) and compares it with `garmin_bulk_writer.AGG_SCHEMA_VERSION`; asks only if at least one day has an older number and at least one JSON original `<xx>/<64 hex>.json` lies in `bulk/source`. Writes nothing, no `quality_log.json` access. The folders come from `base_dir`. The scan cannot know the coverage: a day the rebuild does not bring to the current number (the stored day is fuller than the originals, `kept`) is offered again at every start. |

---

## `garmin_source_quality.py`

Sole Owner of source quality assessment logic. **Leaf-Node — stdlib only** (no `garmin_config`, no pipeline imports).
Called by `garmin_source_writer` to guard `write_source()` against overwriting high-resolution source files.

| Function | Purpose |
|---|---|
| `assess_source(raw_data)` | Assesses whether a raw API response contains intraday data. Checks `heartRateValues`, `stressValuesArray`, `bodyBatteryValuesArray`. Returns `{"intraday_present": bool}` |
| `assess_source_from_file(source_path)` | Reads existing source file from disk and assesses it. Returns `None` if absent. Returns `{"unreadable": True}` if file exists but cannot be read/parsed (v1.6.0.4.9). Returns `{"intraday_present": bool}` on success |
| `compare_source(existing_assessment, new_assessment, force=False)` | Conservative guard decision. Returns `"write"` \| `"skip"` \| `"skip_warn"`. Truth table: None (absent) → write; `{"unreadable": True}` → skip_warn (v1.6.0.4.9); intraday absent → write; intraday present + new present → skip; intraday present + new absent → skip_warn. `force=True` (v1.7.1.7) short-circuits the entire table, always returns `"write"` |

---

## `garmin_source_writer.py`

Sole Owner of `garmin_data/source/` and `source_api_log.json`. Depends on `garmin_source_quality` + `garmin_config` + `atomic_io` (the shared write helper, v1.7.8.2) + stdlib.
`garmin_config` and `garmin_source_quality` imported lazily inside each function — same pattern as `garmin_security.py`.
After each actual write in `write_source()`: lazy import of `garmin_backup_source.backup_source()` — non-fatal. `patch_source_field()` does the same after a successful patch (v1.7.5.6), so the backup never keeps a version without the patched field.
No longer a Leaf-Node (v1.6.0.4.6) — imports `garmin_source_quality` for the write guard.

| Function | Purpose |
|---|---|
| `write_source(raw_data, date_str, force=False)` | Writes unmodified API response to `source/garmin_source_YYYY-MM-DD.json`. Guard: reads existing file → `assess_source_from_file` → `assess_source` → `compare_source` → write / skip / skip_warn. Atomic through `atomic_io.write_atomic` (v1.7.8.2): `.tmp` → soft `fsync` (on the writing handle: until v1.7.8.1 it opened the `.tmp` a second time for reading, which fails on Windows and was ignored, so nothing was synced there) → `os.replace`, up to five attempts on a locked file; the same for `update_log` and `patch_source_field`. Triggers `backup_source()` only on actual write. Returns `bool`. Non-fatal. `force` (v1.7.1.7) passed straight through to `compare_source()` |
| `update_log(date_str, val_result, endpoints_fetched, endpoints_failed, size_bytes, raw_data=None)` | Upserts entry in `source_api_log.json`. Stores `intraday_present` when `raw_data` provided (via `garmin_source_quality.assess_source()`). Atomic write. Returns `bool`. Non-fatal |
| `patch_source_field(date_str, field, value)` | Additively merges one top-level field into an existing `source/` file (backfill paths only, never the normal sync) and annotates `backfilled_fields` in `source_api_log.json`. No-op without a `source/` file. Since v1.7.5.6 it calls `backup_source()` after a successful patch (lazy import, a failing backup is a warning and does not fail the patch). Returns `bool` |

---

## `garmin_silo_check.py`

Read-only drift detection across the data silos. **Leaf-Node — `garmin_config` + stdlib only.**
No writes. No imports of write modules. Repair delegation lives in `panel_archive.py`.

| Function | Purpose |
|---|---|
| `check_silos()` | Scans raw/, summary/, source/, quality_log.json, the file names in `bulk/aggregates` and `bulk/raw`, the marks of the quality log, the `source_files` of the intraday day files and the entry names of `backup/bulk/source/<xx>.zip` for silo inconsistencies. Returns finding lists, totals, counts, checked_at. Read-only. Lockless (atomic writes guarantee complete-file reads, §9a). A day with an aggregates file counts as *export data* (v1.7.6.1): it may have no `raw/` file, so its summary is neither an orphan (#5 `summary_without_raw` = summary without `raw/`, without aggregates **and** without a Personal day) nor fine without a summary (#7 `raw_without_summary` = `raw/` **or** aggregates, but no summary). Since v1.7.6.2: **#8 bulk file lost** (`bulk_lost_intraday`, `bulk_lost_aggregates`: the quality log marks the day with `entry["bulk"]["intraday"]` / `["aggregates"]` and the file is missing from the store; a damaged file is not detected, a day without a quality-log entry has no mark) and **#9 original missing**: `bulk_originals_missing` lists the FIT originals for which `bulk/source/<xx>/<hash>.fit` is missing — named in `source_files` of an intraday day file (reads every intraday day file) or held by the backup of the originals (v1.7.6.2.1); `bulk_json_originals_missing` (v1.7.6.2.1) lists the JSON originals the backup holds and the store lacks. The backup is read through the entry names of the ZIPs in `backup/bulk/source` (ZIP directories only, nothing is unpacked, a damaged ZIP is skipped), because the `source_files` of an aggregates file are hashes of single source entries, not of the JSON files kept in `bulk/source`. A day file and its original lost together are found by one check. An original lost before it was ever backed up is not found unless a day file names it. A day with a lost aggregates file is not an orphan (#5): its summary is the last copy of the resolved export values (F-10). Since v1.7.9.4 a day with a day file in the Personal store (`personal/raw`) is no orphan either (#5): its summary is made from that file (`garmin_writer.rebuild_summary`), also when the day has no `raw/` file and no export data. Only the file names count, collected inline (`_collect_personal_dates`: the module imports no `garmin_personal_writer`), so a damaged Personal file still protects its summary; this function does not judge the content of the store: since v1.7.9.5 (block P4d-2) `garmin_personal_writer.check_store()` looks at the two Personal folders and the counter file, and the Archive tab shows its findings as the lines #10 to #12 (report only: not in `counts`, no repair button, and no repair is built: option C of block P4d-3). A Personal day without a summary is no finding #7. The keys of #1/#3/#5/#7 keep their names; `totals` gains `aggregates` (count of `garmin_bulk_agg_*.json` files) |

**Result structure:**

```python
{
    "raw_without_quality":    [date, ...],   # #1
    "source_without_raw":     [date, ...],   # #3
    "summary_without_raw":    [date, ...],   # #5 — no raw, no export data, no Personal day file, and not marked as having export data
    "raw_without_summary":    [date, ...],   # #7 — raw or export data exists, summary missing
    "bulk_lost_intraday":     [date, ...],   # #8 (v1.7.6.2) — marked bulk.intraday, file missing
    "bulk_lost_aggregates":   [date, ...],   # #8 (v1.7.6.2) — marked bulk.aggregates, file missing
    "bulk_originals_missing": [str, ...],    # #9 (v1.7.6.2) — SHA-256 (sorted) of a FIT original the store lacks: named by an intraday day file or held by the backup
    "bulk_json_originals_missing": [str, ...],  # #9 (v1.7.6.2.1) — SHA-256 (sorted) of a JSON original the backup holds and the store lacks
    "checked_at": "ISO-8601",
    "totals": {"raw": int, "summary": int, "source": int, "aggregates": int, "quality_days": int},
    "counts": {one count per finding list above},
}
```

`garmin_app_controller` and the panel add up `counts` to decide whether the repair button is enabled; a caller may not assume that exactly four keys exist.

---

## `garmin_backup_source.py`

Sole Owner of `garmin_data/backup/source/`. Since v1.7.6.2.1 a thin shell over `garmin_backup_common`: it imports that, `garmin_config` and the standard library, no pipeline module.

**Invariant refinement (v1.6.0.4):**
- `garmin_backup.py` — Sole Owner of `backup/raw/` + `backup/log/` (previously: all of `backup/`)
- `garmin_backup_source.py` — Sole Owner of `backup/source/`

| Function | Purpose |
|---|---|
| `backup_source(date_str, force=False)` | Copies `garmin_source_YYYY-MM-DD.json` to `backup/source/`. Called by `garmin_source_writer` after write. Returns `bool`. Non-fatal. Since v1.7.5.6 every call consolidates against today's real month, and a file whose content differs from its ZIP entry replaces that entry — see `_consolidate_source_months()`. `force=True` (v1.7.1.7) additionally replaces an entry with identical content |
| `backfill_source()` | Copies all source files without a backup copy. One-time operation. Returns `{"copied", "skipped", "failed"}` |
| *(v1.7.6.2.1)* Shell | Every function here calls `garmin_backup_common` with a `BackupKind` built at each call (`area` `source`, prefix `garmin_source_`, ZIP prefix `source_backup_`, validity = JSON object, `log` = this module's logger, so log lines and test captures stay with the module). `_consolidate_source_months()` and `_zip_contains()` remain as module names (patch points of the tests). `backup_source`, `backfill_source` and `refresh_source_backups` hand the module's own `_consolidate_source_months` to the shared flow |
| `check_source_backfill_needed()` | Returns count of source files without backup. Fast check, no copy |
| `check_source_stale_backups()` | Returns count of source files whose backup copy differs from them (v1.7.5.6). Compares bytes with the copy in the month folder, otherwise CRC32 and size with the monthly ZIP entry — nothing is unpacked. A file without any backup is not counted (that is `backfill_source()`'s job), nor is a file that is not a JSON object. Fast check, no copy |
| `refresh_source_backups()` | Brings those copies up to date (v1.7.5.6): copies the changed files into their month folders, then consolidates once, which replaces the ZIP entries. Content-based and idempotent, never modifies `source/`; a file that is not a JSON object is reported and not copied over its backup; a file that cannot be read counts in `errors` (v1.7.6.2.1). Returns `{"refreshed", "unreadable", "errors"}` |

**Constants:**
- `SOURCE_LOG_SCHEMA_VERSION = 1` — increment when log entry structure changes
- `SOURCE_FILE_PREFIX = "garmin_source_"`

**`source_api_log.json` entry format** (written by `garmin_source_writer.update_log()`, one key per date, the file is replaced atomically):

| Key | Content |
|---|---|
| `fetched_at` | UTC time of the write, `YYYY-MM-DDTHH:MM:SSZ` |
| `source` | always `"api"` |
| `schema_version` | `SOURCE_LOG_SCHEMA_VERSION` |
| `validator_status` | `ok` / `warning` / `critical` / `unknown` |
| `validator_issues` | names of the fields with an issue (type `missing_optional` left out) |
| `endpoints_fetched`, `endpoints_failed` | endpoint labels that delivered / did not deliver data |
| `size_bytes` | approximate size of the response |
| `intraday_present` | bool, only when the caller passed `raw_data` |

---

## `garmin_api.py`

Garmin Connect access: login with the token / SSO flow, the endpoint calls, the device list. Leaf towards the pipeline (no quality log, no writer). Since v1.7.8.3 (issue #25) it also makes sure that a token pair the library renews by itself reaches `garmin_token.enc`: after the login, after the probe call and on every way out of `api_call()` it asks `garmin_security.save_token_json()` to save the pair when it differs from the stored one (see "Token refresh" below). The module writes no file itself; the one writer of the token file stays `garmin_security.py`.

| Function / Symbol | Purpose |
|---|---|
| `GarminLoginError` | Exception raised on unrecoverable login failure. Replaces `sys.exit(1)` |
| `login(on_key_required, on_token_expired, on_mfa_required, on_sso_required)` | Logs in to Garmin Connect. Tries the saved token first (decrypted into memory and handed to the library as a JSON string, no plaintext folder; v1.7.8.3), falls back to SSO. MFA via callback. `on_sso_required` blocks Path 3 until user confirms — `None` (headless/standalone) starts SSO automatically. Returns client or `None` if cancelled. Raises `GarminLoginError` on failure. **Note:** `support-tools/login-probe/garmin_login_probe.py` calls this directly with `on_sso_required=lambda: True` — a signature change here requires updating that tool too |
| `api_call(client, method, *args, label)` | Single API call with random delay and stop-check. Returns `(data, success)`. Logs `log.debug(f"Fetching {label or method} ...")` before the call (v1.7.1.7) — silent at the normal sync's default `INFO` level, visible when a caller raises the root logger to `DEBUG` for its own duration (e.g. Force-Refetch's progress dialog, `panel_outputs.py`). Deliberate reuse of the existing logging mechanism rather than a new `progress`-callback parameter threaded through `fetch_raw()`/`_fetch_and_assess()`/`run_force_refetch_preview()`. Since v1.7.8.3 `api_call()` is a thin wrapper — `try: return _call_once(...)` `finally: persist_token_if_changed(client)` — so a token pair the library renewed before or during the call is saved on **every** way out (success, 429, another error, a stop request); the call itself (stop check, random delay, error handling, 429 handling) moved unchanged into `_call_once()` |
| `fetch_raw(client, date_str, extra_endpoints=None)` | Calls all 15 Garmin API endpoints, plus any `(method, args, key)` tuples passed via `extra_endpoints`. Stays config-blind — only ever receives a ready-made tuple list. `extra_endpoints` (v1.6.8) — used by `garmin_collector` to append user-enabled API-Capability-Scan candidates; baseline 15 always run regardless. Returns `(raw: dict, failed_endpoints: list[str])`. Since v1.7.6.10 `get_race_predictions` is asked with `(day, day, "daily")` and its list answer is reduced to the entry of the day by `_prediction_of_day()`; no entry → no `race_predictions` key |
| `_prediction_of_day(answer, date_str)` | (v1.7.6.10) Pure. The prediction of one day out of the answer of `get_race_predictions(day, day, "daily")`: the dict of a list whose `calendarDate` is exactly `date_str`, else `None` (empty list, entries of other days, entries without a date or no dict). A dict answer is returned as it is (`garmin_normalizer.own_day_prediction()` judges it), anything else is `None`. Used by `fetch_raw()` only |
| `get_devices(client)` | Fetches registered device list. Returns sorted list |
| `set_stop_event(ev)` | Registers the stop event (`threading.Event` or `None`). Same pattern as `garmin_validator.reload_schema()` — explicit setter, no `globals()` injection |
| `_is_stopped()` | Returns `True` if a registered stop event is set. Safe to call without a registered event |
| `_is_mfa_no_callback_error(e)` | Returns `True` if `e`'s message is garminconnect's exact `"MFA Required but no prompt_mfa mechanism supplied"` string — raised by `client.py::resolve_mfa()` once every login strategy in the 5-strategy chain has required MFA. Extracted as its own function so it's unit-testable with a synthetic exception (v1.6.5.9) |
| `_cause_fields(e)` | Best-effort extraction of `e.__cause__` for `log_token_event()`'s optional extra fields (`cause_type`/`cause_detail`). Returns `{}` if no cause chained. garminconnect's `_load_profile_and_settings()` masks the real failure behind a fixed `"Failed to retrieve social profile"` message after 3 retries — the chained cause often holds the actual reason (v1.6.5.9) |
| `_call_once(client, method, *args, label)` | (v1.7.8.3) The call itself, unchanged from the former body of `api_call()`: stop check, debug line, the call, the random pause, 429 handling (sets the stop event), other errors → `(None, False)`. Only `api_call()` calls it |
| `_token_pair(token_json)` | (v1.7.8.3) Pure. `(di_token, di_refresh_token, di_client_id)` of a token JSON string, `None` if it is not readable JSON. The three values are what is compared: a change of any one counts as a new pair |
| `_start_token_watch(client, token_json=None)` | (v1.7.8.3) Remembers the pair the client starts with — `token_json` when given, else read from `client.client.dumps()` — in a dict on the client object (attribute `_gla_token_state`: start pair (v1.7.8.4), saved pair, pending pair, tries, given-up pair, a flag for the one "check failed" warning). Without a readable pair nothing is watched and a loud warning says so: `Token pair of the client unknown (...) — a token the library renews will not be saved`. Called by `login()` before `client.login(...)` (Path 1) and after a successful `save_token()` (Path 3) |
| `persist_token_if_changed(client)` | (v1.7.8.3) Compares the client's current pair (`client.client.dumps()`, the library's own serializer; the `Garmin` wrapper has none) with the remembered one and, when it is new, calls `garmin_security.save_token_json(token_json, report_failure=tries == 1)`. A client without state (a test double, a `MagicMock`) is left alone, `dumps()` is not even called. **Never raises.** A save that fails is tried again at the next check, up to `_TOKEN_SAVE_ATTEMPTS` (3) times per pair, then that pair is given up (no further attempt, no further message); a newer pair starts again with the first try. The first failed try is the reported one (warning + event `refreshed` / `token_refresh_save_failed`, see `garmin_security.py`), so a process that ends after one or two checks (a login-only caller) has still said why the pair was lost. A failure to look at the client at all is warned about once per client: `Token check failed (...) — a token the library renews may not be saved`. Called after `client.login()`, after the probe call, before the `blocked` event on 429/403 and from `api_call()` |
| `_log_token_watch(client)` | (v1.7.8.4) The INFO line after a login: `  Token watch active — pair unchanged since login` when the saved pair still equals the start pair, `  Token watch active — pair renewed and saved at login` when the library renewed the pair during the login and it was saved. Silent when nothing true can be said: no state on the client (no readable pair, a test double), a renewed pair that still waits to be saved or was given up, or a failed check — each of those has a warning of its own. Reads the state only and cannot raise (it runs inside `login()`'s `try` block, where an exception would count as a rejected token). Called by `login()` after the line `✓ Login via saved token` (Path 1) and after `_start_token_watch(client)` (Path 3) |
| `_TOKEN_STATE`, `_TOKEN_SAVE_ATTEMPTS` | (v1.7.8.3) `"_gla_token_state"` (the attribute name) and `3` (tries per new pair) |

**Auth token flow:**

- Path 1 (token valid), since v1.7.8.3: `_clear_token_dir()` once (removes a `garmin_tokens.json` that older versions left behind) → `read_token_json()` (the decrypted token as a string, in memory) → `Garmin()` → `_start_token_watch(client, token_json)` → `client.login(<the JSON string>)` → `persist_token_if_changed(client)` → probe call (`get_user_summary`) → `persist_token_if_changed(client)` — success → `_log_token_watch(client)` (the INFO line, v1.7.8.4) → `log_token_event("valid", "token_reused")` → return client (v1.6.5.7.1). The library gets the token as a JSON string, not as a folder path: it then keeps no token store path and cannot write the plaintext back to disk after a renewal (before v1.7.8.3 it did — `load_token()` wrote the plaintext folder, the library kept the path, and a renewal inside the sync re-created `garmin_tokens.json`); 429/403 on probe → `persist_token_if_changed(client)` (the library may have renewed the pair before it failed) → `log_token_event("blocked", "rate_limited", **_cause_fields(e))` → `GarminLoginError` (no SSO fallback, the token is kept); other probe failure → `log_token_event("invalidated", "rejected_by_garmin", **_cause_fields(e))` → `clear_token()`, nothing is saved for a rejected token (cause-chaining added v1.6.5.9)
- Path 2 (token expired): `clear_token()` → `on_token_expired()` → Path 3
- Path 3 headless guard (v1.6.5.9): if `on_mfa_required is None` (no interactive caller — covers both the headless Daily Sync path and the GUI's own background sync subprocess) and `garmin_security.has_unresolved_mfa_block()` is `True` → `GarminLoginError` immediately, no SSO attempt
- Path 3 (SSO): `on_sso_required()` → confirm → `generate_enc_key()` (auto, no dialog) → `Garmin(email, pw, prompt_mfa=_logged_mfa_prompt if on_mfa_required else None)` → `login(token_dir)` → `save_token()` → `log_token_event("created", "sso_login")` (garminconnect ≥ 0.3.0); after a successful `save_token()` the client is watched too (`_start_token_watch(client)`, state read from `client.client.dumps()`; v1.7.8.3) followed by `_log_token_watch(client)` (v1.7.8.4), a failed `save_token()` leaves nothing to watch. **Path 3 particularity:** this client was logged in with the token folder as its store, so a renewal later in the same session re-creates `garmin_tokens.json` in plaintext in `GARMIN_TOKEN_DIR` until the next `login()` removes the folder at its start; the renewed pair is saved to `garmin_token.enc` all the same (known limit: that plaintext file stays on disk until the next `login()`). `_logged_mfa_prompt()` wraps `on_mfa_required` (when set) — logs `log_token_event("mfa", "challenge_presented", solved="yes"|"no")` with the resolved code or cancellation, try/finally so a crash inside the callback is still logged (v1.6.5.9). If MFA is required and no callback is available, `_is_mfa_no_callback_error(e)` detects it in the except-block → `log_token_event("blocked", "mfa_required_no_callback")` instead of the generic failure path (v1.6.5.9)
- Path 3b (key missing, at the start of `login()`: `garmin_token.enc` exists but the key is gone from the Credential Manager): warning, `generate_enc_key()` (a new key), `log_token_event("invalidated", "enc_key_missing_wcm")`, `clear_token()` (the old token cannot be decrypted any more) → continues with Path 3 (SSO), which saves the new token with the new key. `on_key_required()` is called only in Path 3 when the automatic key generation fails (manual entry); there is no retry of Path 1

**Token refresh (v1.7.8.3, issue #25).** `garminconnect` renews the DI token pair (access + refresh token) on its own — at login and before any request when less than 15 minutes are left, and again after a 401 — and Garmin invalidates the old refresh token at that moment. Until v1.7.8.3 the renewed pair was discarded, so after some days the stored token was refused (`invalid_grant`) and a new SSO login with MFA was needed. The library offers no callback for a renewal, so the client is compared with the pair it started with after every call in which a renewal can happen (see `_start_token_watch()` / `persist_token_if_changed()` above) and a changed pair is written through `garmin_security.save_token_json()`. Behaviour: a failed save never stops the login or the sync (the login has worked); it is reported once per pair, at the first failed try, and retried up to three times; `refreshed` events show in `garmin_token_log.json`. Since v1.7.8.4 the run log says so after every successful login — one INFO line, `Token watch active — pair unchanged since login` or `... pair renewed and saved at login` (`_log_token_watch()`), so the fix is visible in the first run and not only after a renewal; the event log is not extended. The warning at the first failed save ends with `(will be tried again at the next check)`; that holds while another check follows, a process that ends right after its login does not check again after the probe call. How to see that it works: `refreshed` / `token_refresh_saved` entries over the days, `valid` / `token_reused` on the following day without an `invalidated` in between, longer spans between `created` and `invalidated`.

Known limits: (1) a renewal is saved at the next check, not at the moment it happens — after the pause that `_call_once()` makes, so a hard kill of the process in that moment loses one pair; (2) direct calls on the client outside `api_call()` (`get_devices()`, the probes of the connection test, `garmin_live_fetch`, `quality/_maint.py`) do not check themselves, a renewal there is saved at the next `api_call()` or `login()`; (3) two processes that renew at the same time: the last writer wins; (4) Path 3 keeps a plaintext `garmin_tokens.json` after a renewal until the next login (see above); (5) `garminconnect` is not pinned in `requirements.txt` and `dumps()` is a library detail — `tests/test_api.py` section 4m has a canary against the installed library that fails (not skips) when it no longer behaves as this handling relies on; (6) the login with a JSON string and a real renewal were verified against the library's code and with fakes, a real renewal at Garmin shows only in the log over the days.

**Manual reset — removed (v1.7.2.3).** `panel_connection.py::_reset_token()` and its Reset Token button were removed as unused; there is no GUI-triggered manual `clear_token()` call anymore. `clear_token()` itself is unaffected — it is still invoked automatically by the `login()` flow (Paths 1/2/3b above) on an expired, rejected, or missing-key token. Deliberately did NOT clear an unresolved MFA block (v1.6.5.9) while it existed — a deleted token says nothing about whether the MFA problem itself is resolved, only a real successful SSO proves that; this distinction is now moot for the manual path since it no longer exists.

---

## `garmin_silo_repair.py`

Headless-callable core for the five repair paths `garmin_silo_check.check_silos()`
detects. Extracted from `panel_archive.py::_on_silo_repair()` (v1.6.5.7) — the
repair logic previously lived only as a Qt-bound closure, uncallable without a
live `PanelArchive`/`QApplication` instance. Not a Leaf-Node — imports the
sole-write-authority modules it delegates to (`garmin_writer`, `garmin_quality`,
`garmin_normalizer`, and since v1.7.6.2 `garmin_bulk_writer` and `garmin_backup_bulk`). Never writes files directly itself.

| Function | Purpose |
|---|---|
| `repair_silos(fresh)` | Repairs all five silo-drift categories from `fresh` (the return value of `check_silos()` — caller must re-scan immediately before calling, never act on stale findings). Returns `{"ok", "failed", "items"}` — `items` is one dict per processed date/action (`category`, `date`, `status`, plus category/status-specific extra keys; #8 adds `kind` `intraday`/`aggregates`, #9 adds `hash` and has `date` `None`; the items of a JSON original add `kind` `json`, v1.7.6.2.1). The keys `bulk_lost_intraday`, `bulk_lost_aggregates`, `bulk_originals_missing`, `bulk_json_originals_missing` are optional in `fresh` (read with a default of `[]`) |

**Delegation per category:**

| # | Finding | Repair |
|---|---|---|
| 1 | `raw_without_quality` | `garmin_quality._backfill_quality_log()` under `QUALITY_LOCK` |
| 3 | `source_without_raw` | In-process replay: `normalize()` → `summarize()` → `assess_quality()` → `write_day()` → `record_attempt()`, under one continuous `QUALITY_LOCK` hold (v1.6.5.7 precondition fix — previously released the lock between load and per-day save, see `CHANGELOG.md`). `write_day()` returning `False` is an `error` of the day (v1.7.6.1, F-4) |
| 5 | `summary_without_raw` | `Path.unlink()` — removes the orphan summary (a day with export data, or marked as having export data, is never listed here, see `check_silos()`) |
| 7 | `raw_without_summary` | Inline `summarize()` + `write_day()` for a day with `raw/`; a day with export data and no `raw/` file: `writer.rebuild_summary()`, `summary/` only (v1.7.6.1). `False` from the writer is an `error` of the day |
| 8 | `bulk_lost_intraday`, `bulk_lost_aggregates` (v1.7.6.2) | Runs first, so that #3 and #7 see a restored aggregates file. The copy from `backup/bulk` (`garmin_backup_bulk.read_day_copy`) is handed to `garmin_bulk_writer.import_day_file()` (validates, writes atomically); for an aggregates day `writer.rebuild_summary()` follows. Status `repaired`, `present` (the file is back by now, not counted), `no_backup` (no copy: counts as failed, the summary stays untouched), `error` (exception, the writer refuses the copy, a copy with a newer schema than the program knows, the summary cannot be made). No `QUALITY_LOCK`: the quality log is not touched, the marks stay |
| 9 | `bulk_originals_missing` (v1.7.6.2), `bulk_json_originals_missing` (v1.7.6.2.1) | After #8, FIT before JSON. `garmin_backup_bulk.read_original_copy(hash, ".fit" or ".json")` → `garmin_bulk_writer.store_original(hash, data, suffix)` (checks the bytes against the hash). Same statuses as #8; the items of a JSON original carry `kind` `json`. Day file and original lost together: one check finds both (the backup names the original too, v1.7.6.2.1) and one repair restores both |

`panel_archive.py::_do_repair()` only formats this structured result for the
GUI log — no pipeline logic remains in the panel.

**Test coverage (v1.6.5.8, Netz 2):** all four repair categories now covered
in `test_silo_repair.py` Section I — category #1's remaining edge case
(`_backfill_quality_log()` with a non-empty `raw_without_quality`, including
the silent-skip behaviour on a corrupt raw file and the true-error path on a
failed `_save_quality_log()`), and #3/#7's replay path against a
`normalize()`-capable raw-data fixture derived from a real archive file (not
an invented shape — see `KONZEPT_broker_uebersetzungshandbuch.md` for why
that distinction matters). Diagnosed empirically first via the external
`gla-netz2/` workshop before any assertion was written.

---

## `garmin_repair_resting_hr.py`

**Removable (v1.7.5.7).** One-time repair of the resting heart rate of days
that were imported from the Garmin GDPR export before v1.7.5.7: until then
`garmin_import` stored the export's 7-day average as the value of the day.
Everything that belongs to this repair carries the marker
`RESTING-HR-REPAIR v1.7.5.7` (grep for it); the removal list is in the module
docstring and in `MAINTENANCE_GARMIN.md`. Not a Leaf-Node — imports
`garmin_config`, `garmin_normalizer`, `garmin_quality`, `garmin_writer`. Never
writes files directly itself (Sole-Write-Authority unchanged, same principle as
`garmin_silo_repair.py`).

| Function | Purpose |
|---|---|
| `find_candidates(raw_dir=None, source_dir=None)` | Read-only. Returns `{"repairable": [...], "no_source": [...]}` (sorted ISO dates) — `raw/` days in the unrepaired import form, split by whether a `source/` file exists (its content is not read here). `raw_dir`/`source_dir` default to the configured folders; the GUI popup and the scheduler pass the archive of the current settings. Unreadable raw files are skipped |
| `repair_resting_hr(dry_run=False, should_stop=None, quality_data=None)` | Always scans anew, never acts on an earlier finding. Returns `{"ok", "failed", "no_source", "items"}`; `items` has one dict per day (`date`, `status` = `repaired` \| `would_repair` \| `error` \| `skipped`, and `old`/`new`/`avg` or `reason`). `dry_run=True` writes nothing and lists old and new value. `should_stop` ends the loop after the current day. `quality_data`: the caller's quality log — marked and saved in place (see invariants below); without it the log is loaded here |

**Detection (content only, no marker in the quality log):** `raw/` `heart_rates`
holds exactly the three keys the import wrote (`restingHeartRate`,
`minHeartRate`, `maxHeartRate`) and `user_summary` has no
`lastSevenDaysAvgRestingHeartRate`. A repaired day always carries that key (a
value or `None`), so a second run finds nothing. The quality log's `source`
cannot be used for this — on an archive checked in v1.7.5.7 all imported days
carried `source: "api"`.

**Per repaired day:** the day value and the 7-day average are read from the
day's `source/` file (`heart_rates.restingHeartRate`,
`heart_rates.lastSevenDaysAvgRestingHeartRate`; only real numbers count —
booleans and text are treated as missing). Three places in `raw/` change:
`heart_rates.restingHeartRate` (key removed if `source/` has no value),
`user_summary.restingHeartRate`, `user_summary.lastSevenDaysAvgRestingHeartRate`.
The summary is rebuilt from the corrected raw with `summarize()`, written with
`garmin_writer.write_day()` (the raw backup follows, v1.7.5.6). min/max, intraday
data, quality label and source label are not touched. A day without a `source/`
file is reported and left unchanged. One failing day never stops the loop.

**Trigger chain:** `PanelArchive._check_resting_hr_repair(base_dir)` (popup
"Data Correction — Backup Required": count, backup hint, days without an
original; shown at every Sync Garmin start while correctable days exist) →
`sync.run_collector()` adds `GARMIN_RESTING_HR_REPAIR=1` to the run's
environment after a Yes → `garmin_collector.main()` step 3e →
`_run_resting_hr_repair(quality_data)`. `scheduler/daily_update.py` step 4b
(`_check_resting_hr_repair(base_dir)`) only warns with the number of days and
goes on — unlike the schema migration it never stops the run.

**Invariants:**
- `QUALITY_LOCK` is held from loading to the last save; the caller must not hold it (not re-entrant). The log is saved **once** after the loop, also when an unexpected exception ends it — days written so far are recorded.
- `quality_log.json` is touched only through `garmin_quality.touch_last_checked()` (sets `last_checked` and nothing else, so the checksum is unchanged) — the MCP cache then re-reads the corrected days. Failed days are not recorded.
- When the caller keeps its quality log in memory for the rest of the run (`garmin_collector.main()`), it must pass it as `quality_data`. A log loaded here would be overwritten by the caller's next save, the marks would be lost and the MCP cache would keep the old values (found on a real archive, fixed in the same version).

**Limits:** the export as a source (days without `source/`) is not built. The
per-field label `fields["heart_rates"]` in the quality log is not recalculated
(a day whose `source/` has no resting value would keep its old label).
`write_day()` replaces the raw file first and the summary second; if only the
second replace failed, `raw/` would already carry the marker (existing writer
behaviour, all callers).

---

## `garmin_repair_devices.py`

**Removable (v1.7.6.9, P5a).** Gives quality-log entries that have no `device_id` the device that recorded the day,
read from the FIT originals the export import kept. Everything that belongs to it carries the marker
`DEVICE-REPAIR v1.7.6.9` (grep for it); the removal list is in the module docstring and in `MAINTENANCE_GARMIN.md`.
Not a Leaf-Node: imports `garmin_bulk_fit_reader`, `garmin_config`, `garmin_migration_snapshot`, `garmin_quality`.
Writes no file itself (quality log only through `garmin_quality`, the safety copy only through
`garmin_migration_snapshot`); `bulk/` is only read.

| Function | Purpose |
|---|---|
| `find_candidates(quality_data=None, quality_log_file=None, bulk_raw_dir=None, bulk_source_dir=None)` | Read-only. Looks at every entry without a `device_id` and returns `{"one": {date: id}, "two": {date: [ids]}, "no_file": [dates], "incomplete": [dates]}`. `one` = the day file in `bulk/raw` lists originals (`source_files`), every one of them is a readable FIT file with a serial number and all serials are the same. `two` = two or more serials. `no_file` = no bulk day file. `incomplete` = damaged or empty day file, a name that is not a SHA-256, or an original that is missing, damaged or without a serial. The folders default to the configured ones; the popup and the scheduler pass the archive of the current settings. Every original is parsed once per call (the FIT reader checks the CRC of the whole file) |
| `days_per_device(assign)` | `{id: number of days}`, most days first, from the `one` part of `find_candidates()` (the popup shows it) |
| `repair_devices(dry_run=False, should_stop=None, quality_data=None)` | Always scans anew. Returns `{"ok", "failed", "per_device", "two", "no_file", "incomplete", "safety_copy", "stopped", "reason"}`. A dry run writes nothing and makes no copy. A real run first asks `garmin_migration_snapshot.create_snapshot(stores=("quality_log",))` for a safety copy (no checked copy: `failed` 1, nothing written), then under one `QUALITY_LOCK` hold calls `garmin_quality.record_device_from_files()`, saves the log once and rewrites `device_table.json` |

**Where the device comes from:** a day file in `bulk/raw` names in `source_files` the SHA-256 of every FIT file that put a
heart-rate sample on that day; the original lies in `bulk/source/<xx>/<hash>.fit`, and the serial number in the first
`file_id` message (message 0, field 3, via `parse_fit(data, wanted={0})`) is the recording device. On the maintainer's
account the serial is the account's `deviceId` (1559 of 1562 days that have both agree; the three others are overlap days).

**Rules (nothing is guessed):** only entries without a `device_id` are looked at, an existing id stays whatever the FIT
says; two devices, no day file or an incomplete day stay unknown and are reported (warning per day); no reading across
neighbouring days. The entry gets `device_id` (text), `device_name` `""` and `device_source` `"export_fit"`; `quality`,
`source`, `write`, `last_checked` and the log checksum do not change. A name the entry carried for the unknown group is
dropped (it belonged to the group, not to this id) and counted in the log. Names are given in the app (naming by id).

**Trigger chain:** `PanelArchive._check_device_repair(base_dir)` (popup "Device Assignment — Backup Required": number of
days, days per device, days that stay unknown, hint to the safety copy; shown at every Sync Garmin start while days can
get a device) → `sync.run_collector()` adds `GARMIN_DEVICE_REPAIR=1` after a Yes → `garmin_collector.main()` step 3h
(before the login) → `_run_device_repair(quality_data)`. `scheduler/daily_update.py` step 4d (`_check_device_repair`)
only warns with the number and goes on. The first scan of an archive with ~1,300 such days reads ~7,000 FIT files
(a few seconds to about a minute, depending on the disk); later scans only look at the days that stayed unknown.

**Invariants:**
- `QUALITY_LOCK` is held from loading to the save; the caller must not hold it. The safety copy is made before the lock.
- No safety copy, no write. The copy is `backup/migration/quality_log_YYYY-MM-DD_HHMMSS.zip` (log only); its way back is `restore_snapshot()` (the entries of its days replace the current ones where they differ).
- When the caller keeps the quality log in memory for the rest of the run (`garmin_collector.main()`), it passes it as `quality_data`; the repair then marks that object and saves it.
- Idempotent: a second run finds nothing.

**Limits:** a day with two devices stays unknown (the three such days of the measured account are 2022-06-12 to 2022-06-14);
the label `fields` and `quality` are not recalculated; `device_source` is not read by any dashboard, export or the MCP.

---

## `garmin_repair_predictions.py`

**Removable (v1.7.6.10, P5b).** Puts the race predictions of the archive on the day they belong to. Until v1.7.6.9 the answer of
`get_race_predictions()` (called without a date: the current prediction, dated with the day of the call) was filed under the day that
was asked for. Everything that belongs to the repair carries the marker `PREDICTION-REPAIR v1.7.6.10` (grep for it); the removal list
is in the module docstring and in `MAINTENANCE_GARMIN.md`. Not a Leaf-Node: imports `garmin_config`, `garmin_migration_snapshot`,
`garmin_normalizer`, `garmin_quality`, `garmin_writer`. Writes no file itself.

| Function | Purpose |
|---|---|
| `find_candidates(raw_dir=None)` | Read-only. Reads the `race_predictions` field of every raw day and returns `{"set": {day: prediction}, "remove": [days], "kept": n, "conflict": [dates], "waiting": [days], "undated": [days], "replaced": [days]}`. `set` = days that get the prediction dated with that day (replacing the misdated copy they carry); `remove` = days that lose a misdated copy and keep no field; `kept` = days whose field already has their own date. Untouched and reported: `conflict` = dates whose copies differ, `waiting` = carriers of a date that has no raw day yet, `undated` = fields without a usable `calendarDate`. `replaced` = an untouched carrier that is itself the target of another prediction: it gets that one, what it carried stays only in `source/` and the safety copy (always listed). Since v1.7.8.5 the plan is stable: it is worked out again on the archive as it would be after the plan (`_plan_pass()` / `_apply_plan()`, at most one pass more than there are days) until a pass changes nothing, so a conflict that only existed because one of its carriers is replaced is settled in the same plan (the copy that is left is placed) and applying the plan and running again finds nothing. `set`, `remove` and `replaced` are collected over all passes, `kept` is that of the first pass, `conflict`, `waiting` and `undated` those of the last |
| `repair_predictions(dry_run=False, should_stop=None, quality_data=None)` | Always scans anew. Returns `{"set", "removed", "failed", "kept", "conflict", "waiting", "undated", "replaced", "safety_copy", "stopped", "reason"}`. A dry run writes nothing and makes no copy. A real run first asks `create_snapshot(stores=("raw", "quality_log"))` for a safety copy (no checked copy: `failed` 1, nothing written), then under one `QUALITY_LOCK` hold writes each day through `write_day()` (re-checking that the day still needs it), sets the labels with `record_field_labels()` ("medium" where a prediction of the day's own date is stored, "failed" where the field is gone), `touch_last_checked()` and saves the log once |

**Rules (nothing is guessed):** a prediction dated D' on another day is placed on the raw day D' (the dict unchanged) when that day
exists and has no prediction of its own date; the misdated copies are removed. Several copies of one date count as one only when they
are identical. What is removed stays in `source/` (the answer as delivered) and in the safety copy. Detection is by content, no marker is
stored; a second run finds nothing (until v1.7.8.4 this did not hold in one rare case: a conflict that a replaced carrier had caused was only settled by the plan of the second run; found by the property test of the CI, fixed in v1.7.8.5). On the maintainer's archive (probe on a copy): 2,874 days carried copies of 128 predictions, none
dated as the day itself; 127 predictions were placed on their own day, 2,747 copies removed, one unplaceable prediction (for a day with
no raw file yet) reported as replaced.

**Trigger chain:** `PanelArchive._check_prediction_repair(base_dir)` (popup "Race Predictions — Backup Required": days that get their
own prediction, days that lose a copy, days that stay) → `sync.run_collector()` adds `GARMIN_PREDICTION_REPAIR=1` after a Yes →
`garmin_collector.main()` step 3i (before the login) → `_run_prediction_repair(quality_data)`. `scheduler/daily_update.py` step 4e
(`_check_prediction_repair`) only warns with the number and goes on.

**Invariants:**
- `QUALITY_LOCK` is held from loading to the save; the caller must not hold it. The safety copy is made before the lock.
- No safety copy, no write. The copy is `backup/migration/migration_YYYY-MM-DD_HHMMSS.zip` (`raw/` and the log, no summary; about 22 MB for 2,874 days); its way back is `restore_snapshot()`.
- When the caller keeps the quality log in memory for the rest of the run (`garmin_collector.main()`), it passes it as `quality_data`.
- A day is written only if it still needs it when it is reached (it may have changed since the scan).

**Limits:** the repair gives no day a prediction the archive does not hold: the days that lose a copy stay without one until they are
fetched again with their day (`fetch_raw()` does that for every day it fetches; the catch-up of v1.7.6.11.2, `garmin_catchup_predictions.py`,
fills them with range calls).
`BULK_GAP_FIELDS` (collector and controller) lists `race_predictions` and a day can be filled with it now, so the timer's field backfill
for days with source `bulk` is meaningful again. The export is the source for the days of 2025-03 to the end of the export (see
`REFERENCE_GARMIN_EXPORT.md`); on the measured account the API's answer for a day equals the export's latest entry of that date.

---

## `garmin_catchup_predictions.py`

**Removable (v1.7.6.11.2).** Fills the race prediction of the days that hold none of their own date from Garmin with a few range calls
(`get_race_predictions(start, end, "daily")` answers one entry per day of the range). Everything that belongs to it carries the marker
`PREDICTION-CATCHUP v1.7.6.11.2` (grep for it); the removal list is in the module docstring and in `MAINTENANCE_GARMIN.md`. Not a Leaf-Node:
imports `garmin_api`, `garmin_config`, `garmin_migration_snapshot`, `garmin_normalizer`, `garmin_quality`, `garmin_source_writer`,
`garmin_writer`. Writes no file itself. Needs a logged-in client.

| Function | Purpose |
|---|---|
| `find_candidates(raw_dir=None, quality_log_file=None, quality_data=None)` | Read-only, no API call. Returns `{"missing": [days], "calls": n, "kept": n, "foreign": [days], "given_up": n, "basis": bool}`. `missing` = raw days with an entry in the quality log, no `race_predictions` field (missing, empty or not a dict) and `field_backfill_attempts["race_predictions"]` below 2; empty when no day holds a prediction of its own date (`basis` False). `calls` = range calls needed at most; `foreign` = days that hold a prediction of another day (the prediction repair's business, never touched here); `given_up` = days that were asked before |
| `catch_up(client, dry_run=False, should_stop=None, quality_data=None)` | Always scans anew. Returns `{"filled", "given_up", "calls", "failed", "source_failed", "missing", "kept", "foreign", "given_up_before", "differs", "safety_copy", "stopped", "reason"}`. A dry run asks nothing and writes nothing. A real run asks the candidates newest first in ranges of at most 365 days (from the oldest to the newest candidate of a range), then makes the safety copy (`create_snapshot`: `raw` + `quality_log`, only `quality_log` when nothing but marks is written; no checked copy: `failed` + 1, nothing written) and under one `QUALITY_LOCK` hold writes each filled day through `write_day()` (re-checking that the day still holds no prediction), patches the entry into its `source/` file when one exists, sets the label (`medium`), `last_checked` and the marks, and saves the log once |

**Rules (nothing is guessed):** the start of Garmin's history is found from the answers. An answer without any entry in its range, after a newer
range that had entries, means Garmin holds nothing earlier: the older candidates are marked and not asked. An empty answer without such proof
(no entry anywhere yet) is marked for its own range only and the walk goes on. An entry is taken only for a day of the asked range whose
`calendarDate` is exactly that day, and stored with `fromCalendarDate` and `toCalendarDate` set to the day (a range answer carries the bounds
of the range there, the answer for one day carries the day). A candidate in an answered range without an entry is marked "asked, answered
empty": `field_backfill_attempts["race_predictions"]` is raised to 2 (`record_field_given_up`, the give-up threshold of the field backfills),
nothing else of the day changes. A call that fails, an answer that is not a list, a stop or the rate limit marks nothing for its range and the
older ones. A prediction a day holds is never overwritten; when Garmin's values for a day with a prediction of its own date differ, the stored
value stays and the day is listed in `differs` and logged by date, never a value.

**Trigger chain:** `PanelArchive._check_prediction_catchup(base_dir)` (popup "Race Predictions — Ask Garmin": the most days that can be filled and
the number of requests; reads `raw/` and `quality_log.json`, asks Garmin nothing) → `sync.run_collector()` adds `GARMIN_PREDICTION_CATCHUP=1` after
a Yes → `garmin_collector.main()` reads and removes it in step 3j (before the login) → `_run_prediction_catchup(client, quality_data)` in step 5f
(after the login and the bulk field backfill). `scheduler/daily_update.py` step 4f only warns with the number and goes on.

**Invariants:**
- `QUALITY_LOCK` is held from loading to the save; the caller must not hold it. The safety copy is made before the lock, after the range calls.
- No safety copy, no write; nothing is copied when Garmin answered nothing to store. The copy is `backup/migration/migration_*.zip` (`quality_log_*.zip` when only marks are written); its way back is `restore_snapshot()`, which restores the days whose raw file it restores (marks on days that did not change stay).
- When the caller keeps the quality log in memory for the rest of the run (`garmin_collector.main()`), it passes it as `quality_data`; the candidates are then read from that object.
- The log carries day names and counts only, never a value of a prediction.

**Limits:** a day Garmin holds no prediction for is asked once and then marked; there is no re-ask. An empty answer that is a temporary fault of
Garmin marks its days for good (the safety copy restores the log). The popup names an upper bound: it cannot know where Garmin's history
starts before it asks.

---

## `garmin_repair_body_battery.py`

**Removable (v1.7.9.7).** Fills `stress.body_battery_max`, `body_battery_min` and `body_battery_end` in the summary of days that lack all
three although the raw day holds the day aggregates (`bodyBatteryHighestValue`, `bodyBatteryLowestValue`, `bodyBatteryMostRecentValue`).
Until v1.7.9.7 `summarize()` read the three values only from a 3-minute series; for some months the API answers without one. Everything that
belongs to the repair carries the marker `BODY-BATTERY-REPAIR v1.7.9.7`; the removal list is in the module docstring and in
`MAINTENANCE_GARMIN.md`. Not a Leaf-Node: imports `garmin_config`, `garmin_migration_snapshot`, `garmin_normalizer`, `garmin_quality`,
`garmin_writer`. Writes no file itself.

| Function | Purpose |
|---|---|
| `find_candidates(raw_dir=None, summary_dir=None)` | Read-only. Returns `{"repairable": [days], "unusable": [days]}` (ISO, sorted). Detection by content, no marker: a repaired day holds the values, so a second run finds nothing. |
| `repair_body_battery(dry_run=False, should_stop=None, quality_data=None)` | Looks at every candidate without writing, then writes the days to repair. Returns `ok`, `failed`, `differs`, `skipped`, `unusable`, `items`, `safety_copy`, `reason`, `stopped`. |

**Invariants:**
- Only `summary/` and `last_checked` in the quality log change; `raw/` is never written.
- The new summary is the resolved one of `write_summary_only()`; a day on which any other field would change too is `differs`: reported, not written.
- No safety copy, no write; the copy is made only when at least one day will be written.
- `QUALITY_LOCK` is held from loading to the last save; the caller must not hold it. A day is marked and the log saved **before** its summary is written; when the log cannot be saved, no further day is written.

**Trigger chain:** `PanelArchive._check_body_battery_repair(base_dir)` (popup "Body Battery — Backup Required") → `sync.run_collector()` adds
`GARMIN_BODY_BATTERY_REPAIR=1` after a Yes → `garmin_collector.main()` step 3i-2 → `_run_body_battery_repair(quality_data)`.
`scheduler/daily_update.py` step 4e-2 (`_check_body_battery_repair`, variant A only) only warns with the number.

**Limits:** the Body Battery curve (`body_battery_series`) of these days stays empty, the raw day holds no levels. Variant B does not run
this repair. When a write fails, MCP reads the day and the repair is run again on the same day, the MCP cache keeps the empty values until
the day is touched on a later date (`last_checked` is a date). The way back is `restore_snapshot()` of the ZIP (support tool
`restore_migration_snapshot.py`), which also puts back summaries changed later.

---

## `garmin_track_migration.py`

**Removable (v1.7.6.3).** Migration of the mixed archive: days that the earlier
import (until v1.7.6) wrote into `raw/` and that the bulk field backfill
completed with API fields are made again from the archived Garmin originals
(`source/`); the export data stays in the bulk store. Everything that belongs to
it carries the marker `TRACK-MIGRATION v1.7.6.3` (grep for it); the removal list
is in `MAINTENANCE_GARMIN.md`. Not a Leaf-Node
(imports `garmin_bulk_writer`, `garmin_config`, `garmin_migration_snapshot`,
`garmin_normalizer`, `garmin_quality`, `garmin_writer`). Never writes files
directly (Sole-Write-Authority unchanged): `raw/` and `summary/` through
`garmin_writer`, the quality log through `garmin_quality`, the safety copy
through `garmin_migration_snapshot`. No API call, no login.

| Function | Purpose |
|---|---|
| `import_sections(raw)` | The sections of a raw dict that are in import form (sorted): keys a non-empty subset of what `garmin_import.parse_day()` writes for the section (`sleep`: exactly `{dailySleepDTO}`; `activities`: a list whose entries are all in form). No dict: `[]` |
| `classify_day(raw, has_source)` | `"migrate"` (import form, `source/` present), `"convert"` (import form, no `source/`, no other non-empty section), `"unresolved"` (import form plus API sections, no `source/`), `"api"` |
| `scan_archive(raw_dir=None, source_dir=None, agg_dir=None)` | Cheap, read-only: reads `raw/`, looks at file names in `source/` and `bulk/aggregates`. Returns `{"migrate", "convert", "unresolved", "unreadable", "no_aggregates": [ISO dates], "api_only": int}`. The GUI passes the folders of its settings |
| `pending(found)` | What a hook offers, from a scan: `{"ready": [...], "waiting": [...]}` (migrate days with / without an aggregates file). Used by the popup and the scheduler hint. Cannot know the coverage |
| `plan_migration(should_stop=None)` | Full preview, read-only. Returns `{"counts", "years", "items", "field_changes", "stopped"}`; one item per day (`date`, `kind`, `status` `ready` \| `blocked` \| `left`, `reason`/`keys` or `changes`). Includes the refresh days |
| `format_plan(plan, max_dates=5)` / `format_result(result)` | Log lines for the preview and for the result |
| `run_migration(dry_run=False, should_stop=None, quality_data=None)` | The only function that writes. Returns `{"ok", "migrated", "refreshed", "failed": [(date, reason)], "blocked": [(date, reason)], "unresolved", "convert_pending", "label_differs", "years", "snapshot", "log_saved", "stopped", "reason"}`. Always starts with a fresh preview. `quality_data`: the caller's quality log, marked and saved in place; without it the log is loaded here |

**Detection (content only):** the quality log's `source` cannot be used (the
bulk field backfill sets `api` on every day it completes). A day is an import day
when at least one of its sections is in import form; a day can be import form in
one section and API form in another (a day exists whose `heart_rates` is API
form while `sleep` and `stress` are import form), so the check runs per section.

**Coverage (preview, per day, before anything is written):** every non-empty
field of a section in import form must be held by the bulk store with the same
value (the store may hold more fields; lists are compared as the same entries in
any order, duplicates count — F-13); for a `migrate` day every other non-empty
section must equal the same section of `source/`. A day that fails is blocked
with the keys (`not_covered`), a day without a usable aggregates file is blocked
(`no_aggregates`: import the export first), unreadable files give
`raw_unreadable`, `source_unreadable`, `aggregates_unreadable` (since v1.7.9.4 also when the Personal day of that day cannot be read: `garmin_writer.resolve_preview()` answers `unreadable`). A blocked day is
never touched. A day that only the Personal store holds is state `none` for `resolve_preview()`, so the migration does not see it (v1.7.9.4).

**Refresh:** days with an aggregates file whose resolved summary differs from
`summary/` (ignoring `schema_version` and `generated_by`; a missing summary
counts) get `summary/` made again with `garmin_writer.rebuild_summary()`; `raw/`
stays.

**Per migrated day:** `normalize(copy(source), "api")` → `garmin_writer.write_day()`
(also makes the resolved summary) → the written raw file is read back and
compared. The day is checked again right before it is written. Label and `fields`
of the quality entry are not recalculated; a day whose recalculated label or
fields differ is only listed in `label_differs`.

**Trigger chain:** `PanelArchive._check_track_migration(base_dir)` (popup
"Migrate" / "Preview only" / "Not now"; shown at every Sync Garmin start while
`pending()["ready"]` is not empty) → `sync.run_collector()` sets
`GARMIN_TRACK_MIGRATION` (`1` or `preview`) → `garmin_collector.main()` step 3b2
(before 3c schema migration and 3e resting heart rate repair) →
`_run_track_migration(quality_data, preview)`. `"preview"` runs `plan_migration()`
and ends the run (no login, no fetch). The variable is removed with `os.environ.pop`
(T3: `garmin_app_standalone` sets it in `os.environ`, the same way as the resting
heart rate repair). Any error is a warning ("Track migration skipped"), the sync
goes on. `scheduler/daily_update.py` step 4c (`_check_track_migration(base_dir)`)
only warns with the number of days and goes on.

**Invariants:**
- A safety copy is made and checked before the first write; if it fails nothing is written (`reason: "snapshot_failed"`). No copy is made when there is nothing to do.
- `QUALITY_LOCK` is held from loading to the last save; the caller must not hold it (not re-entrant). The log is saved **once**, in a `finally`, also after an unexpected exception.
- `quality_log.json` is touched only through `garmin_quality.touch_last_checked()` for the written days (so the MCP cache re-reads them); no entry is created or recalculated.
- A day that fails stays untouched and the run goes on; the stop request is checked per day.
- A rerun finds what is left (detection by content); a migrated day is never found again.

**Limits:** the `convert` class (pure import days without `source/`) and the
`unresolved` class are reported, not changed. The scan of the popup reads every
`raw/` file (a few seconds on a large archive, on the GUI thread). The bulk timer
modes and the bulk steps of the sync stay in place for archives that still depend
on them.

---

## `garmin_migration_snapshot.py`

**Removable (v1.7.6.3, with the migration).** Sole owner of
`garmin_data/backup/migration/`. The raw backup keeps only the newest version of
a day, so a day rewritten by the migration would be in no backup in its old form;
the snapshot is a ZIP of everything the migration may touch (`raw/`, `summary/`,
`log/quality_log.json`), named `migration_YYYY-MM-DD_HHMMSS.zip` (suffix `_2` for
the same second). Not mirrored, not part of the silo check, never deleted by the
app. Imports `garmin_config`, `garmin_quality`, `garmin_writer`.

| Function | Purpose |
|---|---|
| `create_snapshot(should_stop=None, stores=None)` | `stores` (v1.7.6.9, backup by change list) is a subset of `raw`, `summary`, `quality_log`; the default is all three (`migration_*.zip`). `("quality_log",)` writes `quality_log_YYYY-MM-DD_HHMMSS.zip` with the log only (used by `garmin_repair_devices`); an unknown or empty list is refused (`ok` False, nothing written); the manifest names the stores. `restore_snapshot()` of a log-only ZIP puts the entries of its days back where they differ from the current ones (also later changes to such an entry); entries of other days stay. One ZIP per call, all or nothing: written to a temp file, free space checked (file sizes plus 10 MB), stop request checked per file, then read back (`testzip`, size and CRC of every entry against what was read from the archive, the set of entries, `MANIFEST.json` with time, program version and counts) and only then put in place with `os.replace`. A file that cannot be read stops the copy. Returns `{"ok", "path", "raw", "summary", "log", "bytes", "reason"}`; an archive without these files gives `ok` and no ZIP |
| `verify_snapshot(path)` | The same check for an existing ZIP, plus: only known entry names (no path tricks, valid dates). Returns `{"ok", "problems", ...}` |
| `list_snapshots()` | The ZIPs of the folder, oldest first (the oldest holds the original mixed state); temp files and foreign names are ignored |
| `restore_snapshot(path, dry_run=False, should_stop=None)` | The way back. Verifies the ZIP first (a damaged ZIP changes nothing), puts back only files that differ from the current ones (`unchanged` otherwise) through `garmin_writer.restore_day_files()`, leaves days that are not in the ZIP alone. Quality log: the entries of the restored days come from the ZIP, all other entries, devices and `first_day` stay, one save, new `last_checked` for the restored days; a day whose files could not be written keeps its entry. Returns `{"ok", "restored", "unchanged", "failed", "log_entries", "log_saved", "stopped", "reason", "problems"}` |

The caller of `restore_snapshot()` must not hold `QUALITY_LOCK` and must make sure
nothing else writes to `raw/` and `summary/` (no sync, timer paused). The command
line tool `support-tools/archive-maintenance/restore_migration_snapshot.py`
(`--list`, `--dry-run`, snapshot name; not part of the build, runs from the
source and needs Python) is the only caller in production code.

---

## `garmin_security.py`

**Design note:** `garmin_config` is imported lazily inside each function (not at module level).
This ensures `cfg` paths always reflect the current state after `importlib.reload(cfg)` in the GUI —
avoiding stale paths when `GARMIN_OUTPUT_DIR` is set after the module was first imported.

| Function | Purpose |
|---|---|
| `get_enc_key_status()` | Sole implementation of the WCM read. Returns `(key, None)` on success or genuine absence, `(None, error_detail)` on a WCM read failure (v1.6.5.7, Netz 3 Kandidat 3) |
| `get_enc_key()` | Thin wrapper around `get_enc_key_status()`, kept for its five existing presence-only callers. Returns `None` if not found (absence or WCM failure — indistinguishable at this level) |
| `store_enc_key(enc_key)` | Writes encryption key to WCM. Returns `bool` |
| `generate_enc_key()` | Generates a random 256-bit key via `os.urandom(32)`, stores as hex string in WCM. Called automatically on first setup (Path 3). Returns `bool` |
| `_write_encrypted(plaintext, enc_key)` | (v1.7.8.3) The one place that writes the content of `garmin_token.enc` (used by `save_token()` and `save_token_json()`): fresh 16-byte salt and 12-byte nonce, AES-256-GCM, layout `salt 16 + nonce 12 + ciphertext/tag`, written through `atomic_io.write_atomic` (soft `fsync`, five attempts on a lock) — a failed or interrupted write leaves the stored token untouched. Raises on any failure; the callers catch |
| `save_token()` | Reads `garmin_tokens.json` from `GARMIN_TOKEN_DIR` (written by the library during an SSO login), encrypts it through `_write_encrypted()`, removes the dir. Logs `created` / `sso_login`. Returns `bool`. Before v1.7.8.3 this wrote the file with a plain, non-atomic write |
| `save_token_json(token_json, *, report_failure=True)` | (v1.7.8.3) Encrypts a token JSON **string held in memory** through `_write_encrypted()` — the pair the library renewed during a login or a sync; no folder, no plaintext on disk. Reads the key through `get_enc_key_status()`. **Never raises.** Success: info line `✓ Refreshed token encrypted and saved` and event `refreshed` / `token_refresh_saved`, returns `True`. Failure (empty or non-string text, key missing or unreadable, any write error): returns `False`; with `report_failure=True` also a warning `Refreshed token not saved — <reason> (will be tried again at the next check)` (the hint since v1.7.8.4) and the event `refreshed` / `token_refresh_save_failed` (`detail` ≤ 100 characters, `exception_type` for a write error); with `False` (a repeat whose first failure was already reported) only a debug line. The token is never put into a log line or an event. Caller: `garmin_api.persist_token_if_changed()` |
| `read_token_json()` | (v1.7.8.3, replaces `load_token()`) Decrypts `.enc` into a **string in memory** and returns it — what `garmin_api.login()` hands to the library. Writes nothing to disk. Returns `None` for: file missing, key missing in WCM, decryption failed, or an empty decrypted text (an empty string would make the library fall back to the `GARMINTOKENS` environment variable). Log texts as before (`No saved token found`, `Encryption key not found in WCM — re-entry required`, `✓ Token decrypted successfully`, `Token decryption failed: ...`). `load_token()` no longer exists |
| `clear_token()` | Removes `.enc`, `GARMIN_TOKEN_DIR`, and enc_key from WCM. Returns `bool` — `True` only if both removal steps completed without error (v1.6.5.7, Netz 3 Kandidat 3) |
| `_clear_token_dir()` | Removes `GARMIN_TOKEN_DIR` (five tries, one second apart). Called once at the start of every `login()` (v1.7.8.3: removes a folder older versions or a Path 3 renewal left behind), in `save_token()` (`finally`) and in `clear_token()` |
| `_derive_aes_key(enc_key, salt)` | PBKDF2-HMAC-SHA256, 600k iterations, 32-byte key |
| `log_token_event(event, trigger, **extra)` | Appends one entry to `garmin_token_log.json` (`LOG_DIR`). Best-effort — catches all exceptions internally, never raises. `event`: `created` \| `invalidated` \| `blocked` \| `valid` \| `mfa` \| `refreshed` (v1.6.5.9 adds `mfa`, v1.7.8.3 adds `refreshed`). `trigger`: `sso_login` \| `rejected_by_garmin` \| `enc_key_missing_wcm` \| `manual_reset` \| `rate_limited` \| `token_reused` \| `mfa_required_no_callback` \| `challenge_presented` \| `token_refresh_saved` \| `token_refresh_save_failed` (v1.6.5.9 adds `mfa_required_no_callback` and `challenge_presented`; v1.7.8.3 adds the last two, which belong to `refreshed`: the library renewed the token pair and it was saved / could not be saved, `detail` ≤ 100 characters and `exception_type` on a failure). Records timestamp, `app_version` (read from `version.py`, falls back to `"unknown"`), `caller` (read from the `GARMIN_SESSION_LOG_PREFIX` ENV var — one of `garmin`/`garmin_bulk`/`garmin_background`/`garmin_daily` (the daily run of variant A since v1.7.9.9, `daily` before)/`test_connection`/`live_update`/`timer_connection_test` (v1.6.5.9 — found via DEPS scan, `panel_timer.py`'s own connection test was previously undocumented), `"unknown"` if unset, v1.6.5.7.1), and optional `exception_type`/`detail`/`cause_type`/`cause_detail`/`solved` — no credentials, no token content (v1.6.5.2; `cause_type`/`cause_detail` added v1.6.5.9, see `garmin_api.py::_cause_fields()`; `solved` added v1.6.5.9, see `mfa`/`challenge_presented`). `valid`/`token_reused` events carry no `exception_type`/`detail` and are serialized as a single compact JSON line; all other events keep the multi-line `indent=2` format (v1.6.5.7.1) |
| `has_unresolved_mfa_block()` | Read-side counterpart to `log_token_event()` (v1.6.5.9). Fail-open: unreadable/malformed `garmin_token_log.json` → `False` (no block). Scans events newest-first; `True` if the most recent relevant event is `blocked`/`mfa_required_no_callback` with no `created`/`sso_login` event since. Called from `garmin_api.py::login()`'s Path 3 headless guard |

**`garmin_token_log.json`** (v1.6.5.2) — observation-only file in `LOG_DIR`, sole write authority `garmin_security.py::log_token_event()`. Introduced to measure actual token lifetime empirically instead of guessing — see `ANALYSE_headless_mfa_login_2026-07-08.md`. Structure — one object with the list `events`, newest last; each entry has `ts` (UTC), `event`, `trigger`, `app_version` and `caller`, plus the optional fields of the event (`exception_type`, `detail`, `cause_type`, `cause_detail`, `solved`); never a credential or a token value:

```json
{"events": [
  {"ts": "2026-12-09T16:00:24Z", "event": "valid", "trigger": "token_reused", "app_version": "1.7.8.3", "caller": "live_update"},
  {
    "ts": "2026-12-10T05:31:12Z",
    "event": "refreshed",
    "trigger": "token_refresh_saved",
    "app_version": "1.7.8.3",
    "caller": "live_update"
  }
]}
```

---

## `garmin_validator.py`

| Function | Purpose |
|---|---|
| `validate(raw)` | Validates raw dict against cached schema. Returns `{"status", "schema_version", "timestamp", "issues"}`. Never modifies input. Fail-Closed: returns `"critical"` with a `missing_required` issue on `field: "schema"` if schema is absent (v1.5.6.3) |
| `reload_schema()` | Reloads `garmin_dataformat.json` from disk. Not called in production — schema is already fresh at every app start (loaded at module import), and self-healing runs once right after that. Test-only utility |
| `current_version()` | Returns currently cached schema version string |

**Issue types:**

| Type | Trigger | Severity | Status impact |
|---|---|---|---|
| `missing_required` | Required field absent or wrong type, or schema not loaded | `critical` | `critical` |
| `type_mismatch` | Known field present but wrong type | `critical` / `warning` | depends |
| `missing_optional` | Optional field absent | `info` | none |
| `unexpected_field` | Field not in schema | `warning` | `warning` |

Schema cached at module import. Leaf node.

---

## `atomic_io.py`

The one shared helper for atomic writes (v1.7.8.2) — leaf node: standard library only, no logging, no project import. It lives in `garmin/` because the collector runs as a script in its own process where only `src/garmin` is on `sys.path`; every module of `garmin/` imports it flat (`import atomic_io as aio`; `garmin_security.py` as `import atomic_io`, at module level, v1.7.8.3), the modules of other folders find `garmin/` on their path as well (`context_writer` and `diary` insert it themselves, `mcp_update` imports it as `from garmin import atomic_io`). Every failure raises; the caller catches and logs.

| Function | Purpose |
|---|---|
| `write_atomic(dst, payload, *, fsync="off", attempts=1, pause_s=0.1, encoding="utf-8", newline=None, tmp=None, mkdir=True)` | Writes `payload` (`str` like `Path.write_text`, i.e. the line ends of the system; `bytes` as they are) to a temporary file (`tmp`, default `<name>.tmp` next to `dst`), flushes it (`fsync` by the mode), swaps it over `dst` with `os.replace` (a locked file is tried again) and creates the folder when `mkdir` is set. A failure removes its own `.tmp` and leaves a stored `dst` untouched |
| `write_atomic_stream(dst, write_fn, *, fsync, attempts, pause_s, tmp, mkdir)` | The same for a file written in parts: `write_fn(handle)` writes into the temporary file (bytes) |
| `write_tmp(tmp, payload, *, fsync, encoding, newline, mkdir)`, `replace_with_retry(tmp, dst, *, attempts, pause_s)`, `remove_quietly(path)`, `sync_file(handle, fsync)` | The single steps, for a caller that swaps two files one after the other (`garmin_writer.write_day`) |

`fsync` modes: `off` (flush only), `soft` (`fsync`; an `OSError` is ignored, because not every file system supports it, **except** `EIO`, `ENOSPC`, `EDQUOT` and `EBADF`, which are raised: on Windows every failed `os.fsync` arrives as `EBADF`, measured, so there it is the sign of a disk error), `strict` (every `OSError` raised). `replace_with_retry` tries again only after a `PermissionError` (a virus scanner or a viewer holding the file on Windows): `attempts` tries in all, pauses of `pause_s`, `2 × pause_s`, …; `REPLACE_ATTEMPTS = 5` and `REPLACE_PAUSE_S = 0.1` are the values the writers use (four pauses, 1.0 s in all). The defaults are the conservative ones (`off`, one attempt); each caller passes what its file needs: archive data `soft` with five attempts (since v1.7.8.3 also `garmin_token.enc`, written by `garmin_security._write_encrypted()`: the file is the only valid token, a damaged one forces a new SSO login), the mirror container `strict`, files that can be made again `off` with one attempt. The guard in `tests/test_static.py` (section 7) reports every new own `os.replace` / `os.rename` / `os.fsync` / `except PermissionError` outside this module.

---

## `garmin_utils.py`

Shared utilities — leaf node. No project-module imports.

| Function | Purpose |
|---|---|
| `parse_device_date(val)` | Converts device date value to `YYYY-MM-DD`. Handles ISO strings, ms timestamps, s timestamps. Returns `None` on failure. Internally uses `datetime.utcfromtimestamp()`, deprecated since Python 3.12 — found during the v1.6.5.6 sibling-sweep, not fixed there (see `ROADMAP.md`) |
| `parse_sync_dates(raw)` | Parses comma-separated `YYYY-MM-DD` string. Returns sorted `list[date]` or `None` |
| `extract_date_from_filename(path, prefix)` | Extracts `date` from filename like `garmin_raw_YYYY-MM-DD.json`. Default prefix `"garmin_raw_"`. Returns `None` on invalid format — no exception propagation |

---

## `garmin_merge.py`

Leaf-Node — additive field merge for backfill operations. Used exclusively
by backfill paths (Steps Backfill and any future case retrofitting an
optional field into an already-archived day).

| Function | Purpose |
|---|---|
| `merge_field(raw, field, value)` | Additively merges a single field into a raw dict — only sets `raw[field]` if absent or currently empty (`None`/`[]`/`{}`/`""`/`0`/`False`). Never overwrites an existing non-empty value — by construction incapable of downgrading already-archived content. Never mutates the input; returns a new dict. Returns the input unchanged (not a copy) if it is not a dict |

---

## `garmin_redact.py`

Leaf-Node — secret redaction for log output. Replaces the live
`GARMIN_EMAIL`/`GARMIN_PASSWORD` values with readable placeholders before
text reaches any log sink (file, GUI widget, clipboard). Reads
`garmin_config` fresh on every call — no caching, follows
`importlib.reload(cfg)` automatically. Exact-value match only — no pattern
matching on unknown text.

| Function / Class | Purpose |
|---|---|
| `redact(text)` | Replaces the current `GARMIN_EMAIL`/`GARMIN_PASSWORD` value (if non-empty) with `[GARMIN_EMAIL]`/`[GARMIN_PASSWORD]` |
| `RedactFilter` | `logging.Filter` — redacts both values from every `LogRecord`'s `msg` and string `args` as they pass through (tuple args element-wise; a single dict argument — which `logging` unwraps into `record.args` itself — value-wise, keys untouched). Always returns `True` — never suppresses a record, only mutates its text |

---

## `garmin_normalizer.py`

| Function / Constant | Purpose |
|---|---|
| `CURRENT_SCHEMA_VERSION` | int — summary schema version. Increment on field changes (5 since v1.7.6.6: section `alerts`, section `training` filled, field `training_status_code`) |
| `normalize(raw, source)` | Entry point. `source`: `"api"` or `"bulk"`. For `"api"` (v1.7.6.10) a race prediction dated another day than the dict's `date` is left out (`own_day_prediction()`; the dict is then a shallow copy, an unchanged dict stays the same object); a dict without a usable `date` (`YYYY-MM-DD`) is left alone; `"bulk"` is not touched |
| `own_day_prediction(raw, date_str)` | (v1.7.6.10) Pure. Returns `(raw, dropped)`: `raw` itself when its `race_predictions` is missing, empty, not a dict or has `calendarDate == date_str`; otherwise a shallow copy without the key and the dropped dict. A prediction without a `calendarDate` is not kept either (nothing is guessed). Garmin's own date is taken as it is, no time-zone arithmetic (on the measured account it is the local date of the computation). Used by `_normalize_api()` only. Until v1.7.6.9 the call without a date answered with the current prediction, dated with the day of the call, and old `source/` and `raw/` files still hold such copies |
| `summarize(raw)` | Produces compact daily summary. Writes `schema_version` into every file. Emits `log.warning()` when `sleepTimeSeconds` is `None` (structurally absent — distinct from `0`, which is a legitimate no-sleep-recorded value). v1.5.6.3. `hrv_last_night_ms` reads `hrvSummary.lastNightAvg`, no fallback (v1.7.1.13, Issue #8; was `lastNight` — nonexistent key — falling back unconditionally to `lastNight5MinHigh`, the night's peak 5-min reading, under a field name that promises an average). A missing `lastNightAvg` now surfaces as `None`. Contrast with `garmin_health_map.py`'s `hrv_last_night`/`live_nested` descriptor, which deliberately keeps a fallback to `lastNight5MinHigh` for the live-only snapshot path. Body Battery (v1.7.9.7, P6.10b): a day without a usable 3-minute series (`stress.bodyBatteryValuesArray` or the list `body_battery`; a Personal day holds only a list of pairs) takes `body_battery_max`, `body_battery_min` and `body_battery_end` from `bodyBatteryHighestValue`, `bodyBatteryLowestValue` and `bodyBatteryMostRecentValue` of `user_summary`, then `stats`, field by field (`_first_number`); a day with a series is not changed, the values stay as delivered (a series day holds floats, an aggregate day ints) and `CURRENT_SCHEMA_VERSION` stays 5, so a summary built before keeps its empty values until it is rebuilt |
| `_normalize_api(raw)` | Normalises Garmin API raw dict |
| `_normalize_import(raw)` | Normalises bulk import raw dict. Remaps HR aggregate fields |
| `safe_get(d, *keys, default)` | Safe nested dict traversal |
| `_parse_list_values(lst, dict_key)` | Extracts numeric values from list-of-dicts (`dict_key: str` → dict-key lookup) or list/tuple items (`dict_key: int` → positional index, e.g. `dict_key=2` for a `[ts, status, value]` triplet). v1.7.1.13: previously always read `item[1]` for list/tuple items regardless of `dict_key` — a call site passing `dict_key=2` silently read the wrong element. All pre-existing callers pass `dict_key=1`, unaffected by the fix (Issue #6) |
| `_TRAINING_STATUS_TEXT`, `_latest_entry(entries)`, `_pick_entry(value)`, `_pick_metrics(value)`, `_first_text(*values)`, `_first_count(*values)` (v1.7.6.6) | Helpers of the sections `training` and `alerts` of `summarize()`: the number-to-text table of the training status; the latest of several entries (a readable `timestamp`, ISO text or milliseconds, beats none, the later beats the earlier, at equal time the smaller canonical JSON text wins; the same rule as `garmin_import._later_entry_wins`, kept apart because that is a Netz-2 core module and reads ISO text only); a dict as it is or the latest element of a list; the `max_metrics` element with the newest `generic.calendarDate`; the first non-empty string, the first whole number (never a boolean) |
| `_first_number(*values)` (v1.7.9.7) | The first of the values that is an int (also a huge one) or a finite float, never a boolean; else `None`. No conversion. Used for the Body Battery aggregates in `summarize()` |

---

## `garmin_writer.py`

| Function | Purpose |
|---|---|
| `write_day(normalized, summary, date_str)` | Sole write authority for `raw/` and `summary/`. Triggers `garmin_backup.backup_raw()` after successful write (lazy import, failure non-fatal); since v1.7.5.6 a day that is already in a monthly backup ZIP replaces its entry there when the content differs. Resolved summary (v1.7.6.1): a day with an aggregates file in the bulk store gets `summarize()` of the API data plus the export's values instead of the summary passed in (a key the API lacks or holds empty comes from the export as a whole, `garmin_merge.merge_field`; a section that both hold as a dict is filled field by field, one level deep, `_fill_fields` — v1.7.6.3, F-11: the API value stays when it is not empty, the export fills a field that is missing or `None`/`""`/`[]`/`{}`, `0` and `False` are values; `activities` keeps the whole-key rule); `raw/` keeps what was passed in. An aggregates file that cannot be read for an I/O reason → nothing is written (`raw/` and `summary/` stay as they are), `False`; a missing, damaged or newer-schema file counts as none. Written through `atomic_io` (v1.7.8.2): both temp files first (`garmin_raw_<d>.tmp`, `garmin_<d>.tmp`, soft `fsync`), then raw swapped before summary (up to five attempts per swap); a file swapped before an error stays swapped, the `.tmp` files are removed. Returns `bool` |
| `write_summary_only(summary, date_str)` | Writes only `summary/`; `raw/` and its backup are never touched — not even the temp-file/replace path (v1.7.4.0.4). Used by `_run_schema_migration()`, which must never rewrite the frozen `raw/` file. Same write path as `write_day()` (`atomic_io.write_atomic`, soft `fsync`, five attempts), same resolved summary for a day with export data (v1.7.6.1). Returns `bool` |
| `rebuild_summary(date_str)` | `summary/` only, derived from `raw/` (if the day has a file; an unreadable one → `False`) and the day's aggregates, resolved as in `write_day()` (v1.7.6.1). The way to a summary for a day without a `raw/` file (an imported export day) and to one that has to be made again (schema migration, repair, `regenerate_summaries.py`). Neither raw nor usable aggregates, an unreadable aggregates file, a date that is no date or a write error: `False` (logged). Returns `bool` |
| `resolve_preview(api_raw, date_str)` | Read-only (v1.7.6.3): what the resolution would give for a day, nothing is written. `api_raw` is the API data as `write_day()` would get it (may be empty). Returns `{"state", "export", "summary"}`: `"ok"` (usable aggregates file: `export` = its values normalised like an import day, `summary` = the resolved summary `write_day()` would write), `"none"` (no usable file: `export` `None`, `summary` of the API data alone) or `"unreadable"` (I/O error: both `None`; `write_day()` would write nothing). Used by the migration preview so the resolution is not copied |
| `restore_day_files(date_str, raw_bytes, summary_bytes)` | Puts exact bytes back (v1.7.6.3, the way back of the migration safety copy): per file an `atomic_io` temp file (soft `fsync`) and `os.replace` (five attempts); `None` leaves that file alone; a date that is no date → `False`; a restored raw file triggers the raw backup, so the backup follows the restored version. No resolution, no normalisation. Returns `bool` |
| `read_raw(date_str)` | Reads raw file for a date. Used by self-healing loop only. Returns `{}` on failure |
| `read_summary(date_str)` | Reads summary file for a date. Used by schema migration loop. Returns `{}` on failure |
| `day_winners(date_str)` | Read-only (v1.7.9.6, block P5d; the display of a force refetch): which source each key of the resolved day comes from. The day is resolved as `rebuild_summary()` does it (`raw/`, joined with the Personal day, filled from the export); per key the first side of `raw`, `personal`, `export` that holds the very value of the resolved day is named, so a tie goes to the earlier side; a value that no side holds as it is (a section filled field by field from two sides) is `mixed`. Returns `{"state", "winners", "sources"}`: `state` is `ok` (at least one side holds the day), `nothing` (no raw file, no usable aggregates, no usable Personal day), `unreadable` (the aggregates, the Personal day or `raw/` cannot be read: the day is not resolved) or `bad_date` (nothing is read); `winners` maps a key to `raw`, `personal`, `export` or `mixed` and is empty unless the state is `ok`; `sources` tells with three booleans which sides hold a usable day. Keys without a value and `date` are left out. Writes and logs nothing itself (the loader of the Personal day and `read_raw()` keep their own warnings); a missing `garmin_personal_writer` or `garmin_bulk_writer` module is an `ImportError`. The assignment is per key of the raw day, not per field of the summary: a `summary/` file older than the sources can disagree until `rebuild_summary()` has run (guard 5j2 in `tests/test_static.py`) |

**Personal source (v1.7.9.4, P3b).** A day the Personal store also holds (`personal/raw/`, read only here through `garmin_personal_writer.load_day`) is joined with the API data of `raw/` first; the export's values fill after, as above, so the order of the sources stays API, Personal, export. Per top-level key of the raw day `garmin_density.merge_sides` decides, `raw/` first: the higher stage (`high`, `medium`, `low`, `failed`, from `quality.assess_quality_fields`) wins, at the same stage the side with more real values, and a tie goes to `raw/`. The density rule holds between `raw/` and the Personal day only. `body_battery` and `activities` are not compared: `raw/` wins when the key holds anything and the Personal day only fills a gap (form and units are not proven equal; `summarize()` does not read the Personal body battery). A section both sides hold as a dict is then filled field by field from the side that lost (`_fill_fields`, never `activities` and `body_battery`); with mixed shapes a field of the loser can sit next to the winner's (SpO2 with other names, `max_metrics` `generic.vo2MaxPreciseValue` against a top-level `vo2MaxPreciseValue`, which `summarize()` reads first), and a section of the loser that belongs to another day (`race_predictions`) is filled from as well. `raw/` keeps only what was passed in: the Personal day never reaches `raw/`. A day without a usable Personal day comes out byte for byte as before.

Helpers: `_usable_personal(date_str)` returns `("none", None)`, `("ok", raw day)` or `("unreadable", None)`. A missing day, or a damaged one (the loader warns), is none; a schema version this program does not read, another date or no value besides the date is none with a warning (the same conditions as `garmin_personal_finish`, held together by a test); an I/O error is `unreadable`: nothing is written and the answer is `False`, because a summary that lacks the Personal values must not replace a complete one. `_merge_personal(api_raw, personal_raw)`, `_summarize_day(api_raw, aggregates, personal_raw)` and `_FIRST_WINS` (`activities`, `body_battery`) do the join. A missing `garmin_personal_writer` module is an `ImportError` in `_usable_personal()` and `resolve_preview()` (loud, never "none"); `write_day()`, `write_summary_only()` and `rebuild_summary()` catch it like any error (`False`, logged). With a Personal day the summary passed to `write_day()` is replaced, as it is with aggregates: a caller's own changes to a summary (a repair, a mirror archive's summary) do not survive for that day. `resolve_preview()` still gives `{"state", "export", "summary"}`: `state` and `export` follow the aggregates only, so a Personal day alone is state `"none"` and a migration does not see it; `summary` includes the Personal day.

---

## `garmin_quality.py`

| Function | Purpose |
|---|---|
*Implementation split into `garmin/quality/_io.py`, `_assess.py`, `_scan.py`, `_maint.py`, `_stats.py` — all symbols re-exported from this facade. Callers import from `garmin_quality` as before.*

| `QUALITY_LOCK` | `threading.Lock()` — acquire around all load-modify-save sequences |
| `assess_quality(raw)` | Returns `"high"` / `"standard"` / `"failed"`. Pure function |
| `assess_quality_fields(raw)` | Returns per-endpoint quality dict. Pure function. Reuses `garmin_normalizer._parse_list_values()` to verify an intraday array actually parses into `[ts,val]` pairs (`[ts,status,val]`/`[ts,status,val,extra]` for `body_battery`, `dict_key=2`) before labeling a field `"high"` — a structurally malformed array falls through to the next applicable tier instead (v1.6.5.8, F8). `body_battery`'s `dict_key=2` call was broken until v1.7.1.13 (Issue #6) — see `_parse_list_values()` entry above. The `hrv` field's quality check reads `hrvSummary.lastNightAvg` (v1.7.1.13, Issue #8; was the nonexistent `lastNight` key, always falling to `"low"`), no fallback — consistent with `garmin_normalizer.summarize()`'s own `hrv_last_night_ms` field (see below), which reads the same corrected key. Downgrade reasons are collected under a reserved key inside the returned dict, extracted by `_maint.py` into `entry["field_downgrades"]` — never present in the dict actually stored as `entry["fields"]` |
| `KNOWN_FIELDS` | Constant (tuple, 14 names) in `quality/_assess.py`, re-exported here (v1.7.1.7). Single source of truth for the field names `assess_quality_fields()` assesses — also used by `quality/_fieldhash.py` for `compare_source_fields()` |
| `compare_source_fields(old_source, new_source)` | SHA-256 field-by-field comparison of two `source/`-shaped dicts (v1.7.1.7, `garmin/quality/_fieldhash.py`). Each field's value serialized via `json.dumps(..., sort_keys=True)` before hashing — key order never causes a false difference. Returns `list[str]` — names (from `KNOWN_FIELDS`) of fields that differ, in `KNOWN_FIELDS` order. Used exclusively by `garmin_collector.run_force_refetch_preview()` to show the user what actually changed after a deliberate Force-Refetch |
| `record_attempt(data, day, label, reason, written, source, fields, validator_result, device_id, device_name, prev_high)` | Public API — atomically calls `_upsert_quality` + `_save_quality_log`. Caller must hold `QUALITY_LOCK`. |
| `_upsert_quality(data, day, quality, reason, written, source, fields, validator_result, device_id, device_name, prev_high)` | Adds or updates day entry. Downgrade protection: `high` stays `high`. Stores `device_id` + `device_name` per entry. |
| `record_device_from_files(data, assignments, source)` | Gives days without a `device_id` the id found in their kept files (v1.7.6.9, DEVICE-REPAIR): `assignments` is `{ISO date: id}`, the id is stored as text. Per entry only `device_id`, `device_name` (`""`, a name of the unknown group is dropped) and `device_source` (= `source`) change; an entry that has an id, a day without an entry and an empty id are skipped (never overwrites, never creates); `last_checked` and the checksum stay. Returns `{"assigned", "skipped_has_id", "skipped_empty_id", "skipped_no_entry", "names_dropped"}`. Does NOT save |
| `set_device_name(data, device_id, name)` | Naming by id (v1.7.6.9): sets `device_name` on all entries whose `device_id` is `device_id` — nothing else, no assignment. Empty id or name changes nothing. Returns the number of entries. Does NOT save (the controller function `rename_device()` saves the log and `device_table.json` under `QUALITY_LOCK`) |
| `record_field_labels(data, labels, field)` | Sets the label of ONE field on the entries of the given days (v1.7.6.10, PREDICTION-REPAIR): `labels` is `{ISO date or date: "high"\|"medium"\|"low"\|"failed"}`, `field` the field name. Only `entry["fields"][field]` changes — `quality`, `source`, `write`, `last_checked` and the log checksum stay. Never creates: a day without an entry, an entry without a `fields` dict, an unknown label and an empty field name are skipped and counted. Returns `{"set", "skipped_no_entry", "skipped_no_fields", "skipped_bad_label"}`. Does NOT save (same contract as `touch_last_checked`) |
| `record_field_given_up(data, days, field, limit)` | Marks days as asked for ONE field and answered empty (v1.7.6.11.2, PREDICTION-CATCHUP): raises `entry["field_backfill_attempts"][field]` to `limit` (the give-up threshold the field-backfill filters read), never lowers it. Only that counter changes — `quality`, `source`, `write`, `last_checked`, the labels and the log checksum stay. Never creates: a day without an entry, an empty field name and a limit that is not a positive int are skipped. Returns the number of entries raised. Does NOT save (same contract as `record_field_labels`) |
| `empty_answer_count(entry)` | v1.7.9.0 (K1). The counter `entry["empty_answers"]` as a whole number ≥ 0; no entry, no dict, no key or a bad value (bool, float, text, negative): 0. Never raises |
| `should_catch_up(entry, limit)` | v1.7.9.0 (K1). Pure decision "fetch this day again?": `False` exactly when `empty_answer_count(entry) >= limit`; `entry` may be `None` (never counted: `True`). A `limit` that is not a whole number of at least 1 raises `ValueError` |
| `record_empty_answer(data, day)` | v1.7.9.0 (K1). Sets `entry["empty_answers"]` of the day (a date or an ISO string) to the value read by `empty_answer_count()` plus one, so an entry without the key gets 1. Only that key changes. Returns the new counter, or `None` when the log has no entry for the day (nothing is created). Does NOT save |
| `reset_empty_answers(data, day)` | v1.7.9.0 (K1). Removes the key `empty_answers` from the day's entry (a missing key reads as 0, the log stays free of zeros). Only that key changes. Returns `True` when a counter was removed, `False` when the day has no entry or no counter. Does NOT save |
| `recheck_is_open(entry, today=None)` | v1.7.9.1 (K2.7a). Pure decision "does this recheck flag still count?" in `quality/_maint.py`, re-exported by `garmin_quality`. `False`: `entry` is no dict, or `recheck` is not set (truthiness, as `entry.get("recheck")` was always read). `True` without a window: the day is `failed` (label from `quality`, else `category`) — a failed day keeps its flag at any age. Otherwise `True` exactly while `date >= today - cfg.INTRADAY_RETRY_WINDOW_DAYS` (age at most the window: the rule of the timers and of the bulk block of the collector, not the `<` of `_upsert_quality()`); a missing, wrong-typed or unreadable date: `False`. `today` is a date or `None` (`date.today()`); the window is read at call time. It only reads and never saves: a stale flag stays in the file and is ignored by its readers (`get_archive_stats`, `recheck_dates` and `bulk_upgrade_dates` in `main()`, the two log lines "pending recheck"); no migration. It does not raise for an entry of any kind; a `today` that is not a date, or a window beyond what a date can hold (an environment value from about 739000 days), raises |
| `touch_last_checked(data, days)` | Sets `last_checked` to today on the entries of the given days (date objects or ISO strings) — nothing else: `quality`, `source`, `recheck`, `write`, `attempts`, `fields` and the log checksum stay as they are. Returns the number of entries touched; a day without an entry is skipped, never created. Does **not** save — the caller holds `QUALITY_LOCK` from load to save and saves once after its loop. Purpose: a day whose `raw/`/`summary/` content was corrected in place must be re-read by the MCP cache, which re-reads a day when its `last_checked` differs from the cached value (`mcp_update._sync_health_days`); rotation and recheck do not use `last_checked`. Generic — not specific to one repair (v1.7.5.7) |
| `record_bulk_intraday(data, days)` | Marks days whose heart-rate series are in the bulk store (v1.7.6): `entry["bulk"]["intraday"]` = today's date (import date) and `last_checked` = today — nothing else on the entry changes, so `quality`, `source`, `recheck`, `write`, `attempts`, `fields` and the log checksum stay as they are. `entry["bulk"]` is a dict of its own so later imports can add keys without touching `intraday`; a non-dict value is replaced. A day without an entry is skipped, never created. Returns the number of entries marked. Does **not** save — the caller holds `QUALITY_LOCK` from load to save and saves once. `last_checked` is what makes the MCP cache re-read the day (`mcp_update._sync_health_days`) |
| `record_bulk_aggregates(data, days)` | The same contract for the daily values of the export (v1.7.6.1): `entry["bulk"]["aggregates"]` = today's date and `last_checked` = today, nothing else changes. Shares `_record_bulk_mark()` with `record_bulk_intraday()` |
| `unmarked_bulk_days(data, days, key="intraday")` | The days of `days` that have an entry but no `entry["bulk"][key]` mark (`key` `intraday` or `aggregates`; v1.7.6.1, F-3). Looks only; a day without an entry is not listed, a non-dict `bulk` counts as unmarked. Returns sorted ISO strings |
| `catch_up_bulk_intraday(data, days)` / `catch_up_bulk_aggregates(data, days)` | Mark the still unmarked days of `days` (v1.7.6.1, F-3): make good a mark that failed or could not be made when the data were written. Days that carry the mark keep it and their `last_checked`. Return the number marked; do **not** save |
| `record_personal_days(data, days)` | v1.7.9.3 (P2b). Marks days that are in the Personal store: `entry["personal"]["fetched"]` = today's date and `last_checked` = today (what makes the MCP cache read the day again); the same contract as `record_bulk_intraday()`, in a key of its own. Only `entry["personal"]` and `last_checked` are set, on an entry of any source; `quality`, `reason`, `source`, `write`, `recheck`, `attempts`, `fields` and every other key stay, so the log checksum does not change either. A `personal` value that is no dict is replaced, a dict keeps its other keys. A day without an entry is skipped and counted, never created; an item that is no calendar day (a datetime, a week date, other digits, a number) is skipped, counted and logged without its value. Returns `{"marked", "no_entry", "skipped"}`. Does **not** save (the caller holds `QUALITY_LOCK` from load to save); a log whose `days` is no list raises `TypeError` |
| `record_personal_entries(data, items)` | v1.7.9.4 (P3c-2a). Creates the entry of a day that only the Personal store holds, the one way a pure Personal day gets an entry. `items`: `{"day", "label", "fields"}` with `label` `high` or `standard` (never `failed`: that would set `attempts` and `recheck`) and `fields` a dict or `None`. For a day without an entry `_upsert_quality` creates it with `source` `"personal"`, `write` false (there is no `raw/` file of the API), the reason `Quality: <label> — Personal API`, no validator result, no device id and `prev_high` false, so `recheck` stays false. A day that already has an entry (any source, any label) is left exactly as it is and counted as `existing`: never relabelled, never downgraded. The label is the one the caller took from the Personal day alone, not from the resolved content (decided in P3c, D4). A day listed twice is handled once (the first valid item wins). Returns `{"created", "existing", "skipped"}`. Does **not** save and takes no lock; the mark comes from `record_personal_days()` |
| `unmarked_personal_days(data, days)` | v1.7.9.5 (P4d-1). The days of `days` (date objects or ISO texts) that have an entry in the log but no `entry["personal"]["fetched"]` mark (a `personal` value that is no dict, or a dict without a non-empty `fetched`, counts as unmarked): the days whose data are in the Personal store but which the MCP cache would never read again (a crash before the log was saved, an entry made after the day was stored). Only looks. A day without an entry is not listed; an item that is no calendar day is skipped, counted and logged without its value. Returns the dates as sorted ISO texts; a log whose `days` is no list raises `TypeError` |
| `catch_up_personal_days(data, days)` | v1.7.9.5 (P4d-1). Marks the days of `days` that are still unmarked (`unmarked_personal_days`) with `record_personal_days`: makes good a mark that failed or could not be made when the day was stored. A day that carries the mark is left alone, so its `last_checked` stays. Never creates an entry. Returns the number of entries marked. Does **not** save: the caller holds `QUALITY_LOCK` from load to save and saves once |
| `save_device_table(quality_data)` | Builds and writes `device_table.json`. Called after each sync and after device_id backfill. Groups entries by `device_id`; entries with `device_id=None` appear as `__unknown__` row. Sole write authority: `garmin_quality` (the one exception that writes it too is `garmin_import_mirror._restore_device_table`, which puts the table of a container back with a plain `write_bytes`). Since v1.7.8.2 written through `atomic_io` (`device_table.json.tmp`, soft `fsync`, five attempts on a locked file); a failed write is a warning, never an exception. |
| `get_archive_stats(quality_log_path)` | Returns GUI stats dict: `total`, `high`, `standard`, `failed`, `recheck`, `missing`, `date_min`, `date_max`, `coverage_pct`, `last_api`, `last_bulk`, `integrity_warnings`. Since v1.7.9.1 `recheck` is the number of open rechecks: a flagged entry counts only when `recheck_is_open()` holds (the day is `failed`, or inside the retry window); the other fields are unchanged |
| `_compute_checksum(data)` | SHA-256 over stable core fields (`date`, `write`, `quality`, `source`) of all day entries. Extended in v1.5.5. Migration bridge: `_compute_checksum_legacy()` (TODO: remove after v1.6) |
| `_compute_checksum_legacy(data)` | Pre-v1.5.5 algorithm (`date` + `write` only). Used once on load to detect planned upgrade — never for new saves |
| `_save_defective_log(data)` | Saves defective quality_log state to `AUTORESTORE_DIR` before auto-restore. Best-effort |
| `_save_unreadable_log(source_path)` | Saves an unparseable quality_log file to `AUTORESTORE_DIR` before it gets overwritten (v1.7.4.1, same purpose as `_save_defective_log` but for a file that cannot be read at all) |
| `_load_quality_log()` | Now returns `integrity_warnings: list[str]` — empty if checksum OK, year labels if mismatch, `["log unreadable"]` if the file could not be parsed at all (v1.7.4.1; restore from the newest valid monthly backup is attempted first, same path as a checksum mismatch — the migration-only `failed_days.json` read uses the same function but is excluded, stays empty). Also checks every entry's `date` via `_is_parseable_date()` on every load (not just once in `main()`) and adds a warning per unparseable one — deliberately moved into this function (v1.7.4.0.4, "Variante B") so the warning survives an independent `_load_quality_log()` call too, e.g. from the Archive Info panel's own refresh |
| `_save_quality_log(data, skip_backup)` | `skip_backup=True` suppresses backup trigger. Default `False` triggers `garmin_backup.backup_quality_log()`. Returns `True` when `quality_log.json` was written, `False` when the write failed (logged, never raised; v1.7.6.1) — a failed backup trigger afterwards does not change the result. Callers that ignore the value behave as before; the bulk-import finish and the mark catch-up evaluate it. Since v1.7.8.2 written through `atomic_io` (`quality_log.tmp`, soft `fsync`, up to five attempts on a locked file, so a save under `QUALITY_LOCK` can take up to 1.0 s longer; the `.tmp` of a failed write is removed, before it stayed); `json.dumps` of unserialisable data is `False`, not an exception |
| `get_low_quality_dates(folder, known_dates)` | Scans `raw/` for files not in quality log |
| `_set_first_day(data, client)` | Determines and persists `first_day`. Never overwrites existing value. A device's `first_used` is only accepted if it parses as a real date (`date.fromisoformat`) — a malformed value is logged and skipped, falling through to the next source instead of becoming `first_day` and later crashing sync mode `auto` (v1.7.4.0.4; `"unknown"` was already skipped before) |

**Quality levels (v1.5.7+):**

| Level | Meaning | `recheck` default |
|---|---|---|
| `high` | Intraday data present | `false` — never re-downloaded |
| `standard` | Daily aggregates only — maximum available for this day | `false` unless `prev_high=true` and the day is younger than the retry window (`day_age < INTRADAY_RETRY_WINDOW_DAYS`, 130 days) |
| `failed` | API error — no file | `true` until successful |

**Per-entry device tracking (v1.5.7+):**

Each quality log entry stores `device_id` (str) and `device_name` (str) — set by `garmin_collector` from `training_status → mostRecentTrainingStatus → recordedDevices[0]`. Entries without `training_status` (older devices) have `device_id = None`. The `device_table.json` file is derived from these fields after each sync.

---

## `garmin_force_refetch.py`

Sole Owner of `garmin_data/backup/force_refetch/` (v1.7.1.7). Snapshots the
archived `source/` file for a single day before a deliberate Force-Refetch
overwrite, and can restore it if the new fetch turns out worse than
expected. Deliberately separate from `garmin_backup.py`/`AUTORESTORE_DIR` —
different purpose (single-day pre-overwrite safety net for an intentional
freeze-guard bypass, not quality_log-wide defect recovery). Scope of the first pair (`snapshot_source`, `restore_snapshot`) is
`source/` only, not `raw/` — for the `"api"` origin, `raw`/`summary` are
derived from `source` (`garmin_normalizer._normalize_api()` is a
pass-through apart from a race prediction dated another day, v1.7.6.10), so a `source/` snapshot alone is sufficient to reconstruct
the day. Flat directory, one file per day — no monthly ZIP consolidation
(Force-Refetch is a rare, deliberate maintenance action, not a high-volume
daily path).

| Function | Purpose |
|---|---|
| `snapshot_source(date_str)` | Copies the current `source/garmin_source_YYYY-MM-DD.json` into `backup/force_refetch/` before the guard-bypassing overwrite. Returns `{"snapshotted": bool, "had_prior_data": bool}` — `had_prior_data=False` is a valid, expected case (day was previously `"failed"`, never written), not an error |
| `restore_snapshot(date_str)` | Restores `source/garmin_source_YYYY-MM-DD.json` from a previously written snapshot, overwriting the current `source/` file. No GUI entry point yet (v1.7.1.7) — deferred to a later session. Does not consult `compare_source()` — a deliberate restore-to-known-good-state is, like Force-Refetch itself, an intentional exception to that guard. Returns `bool` — `False` if no snapshot exists or on any error |
| `snapshot_personal(date_str)` | v1.7.9.6 (block P5b). Copies the two Personal day files of a day (`personal/raw`, `personal/source`) byte for byte into `backup/force_refetch/personal/`. Returns `{"snapshotted", "had_prior_data", "raw", "source"}`: `raw` and `source` are `"copied"`, `"absent"` (no such file) or `"failed"`; `had_prior_data` is also True for a file that cannot be read and after an unexpected error, so a caller never reads "nothing to secure" out of an error. A date that is no calendar day gives `"failed"` for both files and touches nothing. An earlier copy of the day is removed when its file is `"absent"` now or its new copy `"failed"`, so a restore never mixes two points in time. The paths come from `garmin_personal_writer.day_file_path()`; a copy is written with `atomic_io` and read back. Never raises |
| `restore_personal(date_str)` | v1.7.9.6 (block P5b). Puts the copies back, source first, then raw, each through `garmin_personal_writer.restore_personal_day_file()` (head and content are checked; a smaller or older stand is written back, that is the purpose; a file of a newer schema and a file that cannot be read stay as they are). Returns `{"restored", "source", "raw"}`: per file `"written"`, `"unchanged"` (same content, not necessarily the same bytes), `"kept"`, `"failed"`, `"no_snapshot"` or, for raw only, `"skipped"` (the source file failed, so the two files stay one point in time); `restored` is True only when both files are `"written"` or `"unchanged"`. A file that did not exist before the forced write is never removed. Never raises; the copies stay |
| `snapshot_summary(date_str)` | v1.7.9.6 (block P5c-2a). The same for `summary/garmin_<day>.json`, into `backup/force_refetch/personal/summary/`. Returns `{"snapshotted", "had_prior_data", "summary"}` with `summary` `"copied"`, `"absent"` or `"failed"`, and the same rules for an earlier copy, for `had_prior_data` and for a date that is no calendar day. Never raises |
| `restore_summary(date_str)` | v1.7.9.6 (block P5c-2a). Puts the copy back through `garmin_writer.restore_day_files()` (atomic). Returns `{"restored", "summary"}` with `summary` `"written"`, `"no_snapshot"` or `"failed"`; a summary that did not exist before the forced rebuild is not removed. Never raises; the copy stays |

The Personal pair (`snapshot_personal`, `restore_personal`, `snapshot_summary`, `restore_summary`) belongs to the Personal Force-Refetch (`garmin_personal_force.py`, described before `garmin_personal_writer.py`). At module level the file imports only `json`, `logging`, `os`, `datetime.date`, `atomic_io` and `garmin_config`; `garmin_personal_writer` is imported only inside `snapshot_personal` and `restore_personal`, `garmin_writer` only inside `restore_summary`, and the path of `summary/` arises only in `_summary_path` (`tests/test_static.py`, guard 7e). A restore never removes a file that did not exist before the forced write, and the copies stay after a restore.

---

## `garmin_sync.py`

| Symbol | Purpose |
|---|---|
| `ConfigurationError` | Raised by `resolve_date_range()` when `SYNC_MODE=range` and `SYNC_FROM` / `SYNC_TO` is empty or not a valid ISO date. Fires before any API call. |
| `resolve_date_range(first_day)` | Returns `(start, end)` based on `cfg.SYNC_MODE` |
| `get_local_dates(folder, recheck_dates)` | Returns set of dates with local data |
| `date_range(start, end)` | Generator — yields every `date` from `start` to `end` inclusive |

---

## `garmin_collector.py`

| Function | Purpose |
|---|---|
| `main()` | Full sync orchestration: negative `GARMIN_MAX_DAYS_PER_SESSION` rejected with a named error before anything else runs (v1.7.4.0.4 — previously silently reached `missing[:-1]` instead of meaning "unlimited") → import mode (0; `_run_bulk_import()`, own session log `garmin_bulk_<timestamp>.log` in `log/recent`, copied to `log/fail` when the run failed, v1.7.6) → Capability Scan mode (0b, delegated entry, own login, v1.6.8) → dirs → session log → quality load → bulk upgrade flagging → self-healing → schema migration → backup refresh (3d, v1.7.5.6) → resting-HR repair (3e, v1.7.5.7, `GARMIN_RESTING_HR_REPAIR=1`) → bulk marks catch-up (3f, v1.7.6.1, `_run_bulk_mark_catch_up()`) → login → devices → device_id backfill → source backfill (5c) → steps backfill (5d) → bulk field backfill (5e, `GARMIN_BULK_FIELD_BACKFILL=1`, v1.7.3) → first_day → date resolution → fetch loop → save. `known_dates`/`recheck_dates`/`bulk_upgrade_dates` built via `_valid_dated_entries()` (v1.7.4.0.4) — a quality-log entry with an unparseable date is skipped with a warning instead of raising before login; a `_day_counted` flag in the fetch loop prevents one day being counted in both the saved and the error tally |
| `_fetch_and_assess(client, date_str, enabled_candidates=None, force=False, info=None)` | Fetch → validate → normalize → assess. No file writes of its own beyond `write_source()` (see below). Returns `(label, normalized, summary, fields, val_result)`. `enabled_candidates` (v1.6.8) — optional list of API-Capability-Scan candidate method names, pre-filtered by the caller (double-gate); turned into `extra_endpoints` for `api.fetch_raw()`. `None` (default) — used by `_run_source_backfill()`, which does not take part in the Capability Scan (scope boundary, v1.6.8). `force` (v1.7.1.7) passed straight through to the internal `write_source()` call — cannot be applied afterwards separately, since `write_source()` is called internally. `info` (v1.7.9.0) — optional dict the caller passes in (only `main()` does); after the fetch it holds `failed_endpoints` (the endpoints that failed, a list) and `stopped` (`api._is_stopped()` at the end of the fetch). An out-parameter only: the return tuple is unchanged and every other caller leaves it `None` (the give-up counter reads it, see "Give-up counter") |
| `_clear_empty_answer(info, val_result)` | v1.7.9.0 (K1). `True` if Garmin gave a clear answer for a day that the fetch judged empty: `info` is a dict, `failed_endpoints` is an empty list, `stopped` is `False` (a stop, also a 429, leaves half an answer) and the validator was not `critical` because it could not work (issue field `schema` or `root`). The caller checks the label. Never raises |
| `_count_empty_answer(quality_data, day, info, val_result)` | v1.7.9.0 (K1). If `_clear_empty_answer()` holds: `quality.record_empty_answer()` on the run's `quality_data` (the entry must exist; the caller saves); a missing entry is logged as a warning; one log line in the run in which the counter reaches `EMPTY_ANSWER_LIMIT`. Returns `True` if the day did not count because an endpoint failed while no stop was requested (`main()` reports their number) |
| `run_capability_scan(client, window_days=7)` | Probes the 19 optional health-endpoint candidates (`garmin_api_capability.CANDIDATE_ENDPOINTS`) over the last `window_days` days. Runs entirely under `quality.QUALITY_LOCK` (reused, not a new lock — see Invariants). Per-candidate try/except — one failing candidate never aborts the rest. Payload discarded, only the tri-state result (`found`/`not_observed`/`error`) persisted via `garmin_api_capability.update_endpoint()`/`save_config()`. Returns `{"scanned", "found", "not_observed", "error"}` (v1.6.8) |
| `_check_downgrade(new_label, existing_entry)` | Compares new quality label against stored entry. Returns `(is_downgrade, existing_label, existing_source)`. Delegates the actual rank comparison to `quality.is_downgrade()` (v1.6.5.7 — canonical location, also used by `export/regenerate_raw.py` and `garmin_silo_repair.py`; previously duplicated in each) |
| `_run_steps_backfill(client, quality_data)` | Backfills `steps_series` for existing high-quality API days. Per day: `api_call()` → `merge_field()` → `normalize()`/`summarize()` → `write_day()` → `record_attempt()` (with `backfilled_fields`) → `patch_source_field()`. On `patch_source_field()` failure: one automatic retry, then `log.error()` (not `warning`) if it still fails — `source/` will not be auto-retried on a future run, since the candidate filter checks `fields` from `raw/`, already correct at that point (v1.6.5.7). All four per-day failure paths (missing `raw/` file, `get_steps_data` returning no data, `write_day()` failing, generic `except Exception`) call `quality.record_field_backfill_failure()` — the give-up counter `timer_run_steps_backfill()`'s candidate filter reads (v1.7.3). Fifth case, found via an external diagnostic tool: `record_attempt()` itself can be silently blocked by `_upsert_quality()`'s day-level downgrade guard even after `write_day()` succeeded (freshly assessed whole-day label ranks below the entry's stored one) — the success path re-reads the entry right after `record_attempt()` and calls `record_field_backfill_failure()` too if `fields["steps"]` didn't actually land as `"high"`, so the give-up limit still applies instead of an infinite retry (v1.7.3) |
| `_run_bulk_field_backfill(client, quality_data)` | Closes the structural gap `garmin_import.load_bulk()` leaves in `hrv`/`spo2`/`body_battery`/`respiration`/`training_status`/`race_predictions`/`max_metrics` (`BULK_GAP_FIELDS`) regardless of the day's age. Per day: `_fetch_and_assess()` (full 15-endpoint fetch) → every top-level raw key merged additively into the existing `raw/` file via `garmin_merge.merge_field()` (never overwrites a field bulk already populated, even in its own incompatible shape) → re-normalize/assess the merged result → `write_day()` → `record_attempt()` → `quality.record_field_backfill_failures()` (batched — one persist call, not one per open field) for every `BULK_GAP_FIELDS` entry still not `"high"`. No day-level downgrade check needed — additive merge cannot regress a field by construction. Never touches `bulk_recheck`'s own day-level `attempts`/`recheck` bookkeeping (v1.7.3) |
| `_write_assessed(normalized, summary, date_str, label)` | Writes pre-assessed day to disk. Returns `bool` — `False` is also the answer for a label that is not written on purpose (`failed`). In the fetch loop of `main()` a `False` for a writable label (`high`/`standard`) is an error of the day (v1.7.6.1, F-5): the existing quality-log entry of an export day stays (the downgrade guard keeps it, `recheck` unchanged), a day without an entry becomes `failed` with `recheck` and is tried again |
| `run_import(path, progress_callback, stop_event)` | Bulk import orchestration via `garmin_import.load_bulk()`. Returns `{"ok", "skipped", "failed"}` — a day with `quality: "failed"` now counts in `failed`, not `ok` (v1.6.5.8, Fix 3; previously only an actual exception in the loop incremented `failed`). `main()`'s delegated exit code for the import mode (`sys.exit(0 if result["failed"] == 0 else 1)`) follows this count. `_is_stopped()` checked first per day — an import can actually be aborted mid-way (v1.7.4.0.4, previously registered but never read). Date validated (`except (ValueError, TypeError)`) before any write. An existing day is protected via `_check_downgrade()` — not worse than the imported day survives, including equal quality from a non-API source (previously only `source == "api"` was protected, and only after `write_day()` had already run) |
| `_run_self_healing(quality_data)` | Revalidates days with stale schema version against local `raw/` files — no API call |
| `_run_schema_migration(quality_data)` | Rewrites outdated summary files from raw when `GARMIN_SCHEMA_MIGRATE=1` (set by `sync.run_collector()` after the popup, or — v1.7.6.4, opt-in `daily_update_auto_migrate` — by `scheduler/daily_update.py` step 7b after a checked safety copy of `garmin_migration_snapshot`). No API call. Uses `writer.write_summary_only()` (v1.7.4.0.4) — `raw/` and its backup genuinely untouched, not just by convention; `False` from the writer is a failed day (v1.7.6.1, F-4). A day without a `raw/` file but with export data (`bulk/aggregates`) is made again with `writer.rebuild_summary()` (summary only, v1.7.6.1); with neither it stays skipped. Log output per day `[i/total]` |
| `_run_backup_refresh()` | Step 3d in `main()` (v1.7.5.6), after the schema migration and before the login. For raw and source: `check_*_stale_backups()`; if anything differs from its backup copy, logs `Backup refresh (raw\|source): N outdated backup copy/copies — refreshing` and calls `refresh_*_backups()`. Content-based and idempotent, so there is no popup, quality-log marker or environment variable. Runs on every normal start — also without new days and when the login fails; the import mode and the capability scan return before it. No API call, never modifies `raw/` or `source/`. Non-fatal: any error is a warning. Catches up archives that were written before a rewritten day replaced its ZIP entry (v1.7.5.6) |
| `_run_device_repair(quality_data)` | Step 3h in `main()` (v1.7.6.9, removable), only with `GARMIN_DEVICE_REPAIR=1` (removed with `os.environ.pop()` when read): starts `garmin_repair_devices.repair_devices(should_stop, quality_data)` with the run's own quality log, before the login. An error or a missing module is a warning, a refused write (no safety copy) a second warning with the reason. |
| `_run_prediction_repair(quality_data)` | Step 3i in `main()` (v1.7.6.10, removable), only with `GARMIN_PREDICTION_REPAIR=1` (removed with `os.environ.pop()` when read), after the device repair and before the login: starts `garmin_repair_predictions.repair_predictions(should_stop, quality_data)` with the run's own quality log. An error or a missing module is a warning, a failed day or a refused write (no safety copy) a second warning with the reason. |
| `_run_prediction_catchup(client, quality_data)` | Step 5f in `main()` (v1.7.6.11.2, removable), after the login and the bulk field backfill, only when `GARMIN_PREDICTION_CATCHUP=1` was set; the variable is read and removed with `os.environ.pop()` in step 3j, before the login, so a failed or cancelled login cannot leave it for a later run in the same process (T3). Starts `garmin_catchup_predictions.catch_up(client, should_stop, quality_data)` with the logged-in client and the run's own quality log. An error or a missing module is a warning, a failed call or write (no safety copy) a second warning with the reason. |
| `_run_body_battery_repair(quality_data)` | Step 3i-2 in `main()` (v1.7.9.7, removable), only with `GARMIN_BODY_BATTERY_REPAIR=1` (removed with `os.environ.pop()` when read), after the prediction repair and before the login: starts `garmin_repair_body_battery.repair_body_battery(should_stop, quality_data)` with the run's own quality log. An error or a missing module is a warning, a failed day or a refused step a second warning with the reason. |
| `_run_resting_hr_repair(quality_data)` | Step 3e in `main()` (v1.7.5.7, removable), after the schema migration and the backup refresh, before the login. Runs only when `GARMIN_RESTING_HR_REPAIR == "1"` (set by `sync.run_collector()` after the popup was confirmed); the variable is removed with `os.environ.pop()` as soon as it is read — in T3 the process, and with it `os.environ`, lives on between runs. Starts `garmin_repair_resting_hr.repair_resting_hr(should_stop=_is_stopped, quality_data=quality_data)`: the run's own quality log is handed over like the backfills get it, because a log loaded by the repair would be overwritten by the next save of this run. No API call. Non-fatal: any error (also a missing module) is a warning `Resting HR repair skipped: …`; failed days are warned about with their number and stay offered at the next start |
| `_bulk_phases()` | Reads and removes `GARMIN_BULK_PHASES` (v1.7.6). Unset or blank → `{"json"}` (the import as before v1.7.6); otherwise a comma list of `json` / `intraday` as a set; anything else → `None`. Removed with `os.environ.pop()` because in T3 the process lives on between runs |
| `_run_bulk_import(path)` | Runs the chosen import phases and returns `{"failed": n}` for the exit code (v1.7.6, changed v1.7.6.1). `json` = `garmin_bulk_json_import.run_aggregates_import()` (daily values and the JSON originals into `bulk/aggregates` and `bulk/source`; since v1.7.6.8 it is called with `read_raw=_raw_for_comparison` and so compares every day of the export with its API day; before v1.7.6.1 `run_import()` into `raw/`, which stays in the module but is no longer started here), `intraday` = `garmin_bulk_import.run_intraday_import()` (heart-rate series into `bulk/raw`). `json` runs first (its `day_window` entries are the second source of the day windows for the intraday phase). `GARMIN_BULK_DRYRUN=1` (also removed when read) makes a preview of both phases. A stop request ends the json phase on its own and the intraday phase is not started. Exit code: a phase whose summary is not `ok`, or a finish that cannot be completed (`_finish_aggregates()` / `_mark_bulk_days()` return `False`), counts as one failure each; a rejected day (invalid, too little data) does not. After the phases (not after a preview) `_run_bulk_backup("after the import")` backs up the bulk store (v1.7.6.2); that never changes the exit code |
| `_raw_for_comparison(date_str)` (v1.7.6.8) | The API day of `raw/` for the comparison of the sources in the export import, or `{}` when there is none. It looks for the file first (`cfg.RAW_DIR / garmin_raw_<date>.json`) because `garmin_writer.read_raw()` warns on every missing file, and an export reaches further back than the API archive; an existing file is read with `writer.read_raw()` (a damaged one gives `{}` and is reported there). Handed to `run_aggregates_import()` as `read_raw` |
| `_finish_aggregates(summary, quality_data=None)` | After a real daily-values phase (the json phase of the import, v1.7.6.1; the rebuild, v1.7.6.5): under `QUALITY_LOCK` loads the quality log, `_apply_aggregates()`, one save. `quality_data` (v1.7.6.5) is the run's own quality log when the phase runs inside a sync (the rebuild): the entries are made and saved on that object, because a log loaded here would be overwritten by the next save of the run; `None` (the import run) loads the log as before. Returns `True` when everything is as it should be, `False` when a day could not be completed or the log could not be written (the next import run makes it good: it looks at the content). Nothing written, nothing rejected and nothing in the store → the log is not even loaded |
| `_apply_aggregates(qdata, written_days, insufficient_days, agg_days)` | The work of the finish on a loaded log (v1.7.6.1): `writer.rebuild_summary()` for every day just written and every store day without an entry or without a summary; a quality-log entry for every such day without one (`source` `bulk`, `write` false, label and fields from the day's values, validator result; an existing entry is never relabelled); an entry `failed` (`source` `bulk`, `write` false) for each day with too little data, so the Fill and Repair timers try the API; the mark `bulk.aggregates` with `last_checked` (`record_bulk_aggregates()` and `catch_up_bulk_aggregates()`). Returns `(changed, failed_days, counts)` |
| `_run_bulk_rebuild(quality_data, preview)` | Step 3b3 of the sync (v1.7.6.5, removable, marker `BULK-REBUILD v1.7.6.5`), after the track migration (3b2) and before the schema migration (3c): `garmin_bulk_rebuild.run_aggregates_rebuild(dry_run=preview, should_stop=_is_stopped)`, after a real run `_finish_aggregates(summary, quality_data)` on the run's own quality log. Runs when `GARMIN_BULK_REBUILD` is `1` (rebuild) or `preview` (only reports; `main()` then ends the run before the login, like the track migration); the variable is removed with `os.environ.pop()` as soon as it is read (T3). Step 3g backs up the rebuilt files at the same start. No API call, no login, no export, no safety copy. Non-fatal: any error is a warning (`Bulk rebuild skipped: …`) and the sync goes on; a day that could not be rebuilt keeps its stored state and is offered again at the next start |
| `_summary_days()` | The ISO dates that have a file in `summary/`, from the file names only (v1.7.6.1) |
| `_mark_bulk_days(days)` | Marks the days of the intraday phase and catches up the unmarked days of the bulk store (`_apply_bulk_marks()`), under `QUALITY_LOCK`, one save (import mode holds no quality log of its own). Returns `True` when the log is as it should be, `False` when marking failed or the log could not be written (v1.7.6.1, F-3; before, it returned nothing and a failure was only a warning): the series are stored either way and the next import run or sync start makes it good, but the run counts it as failed |
| `_apply_bulk_marks(qdata, written_days, silo_days)` | `record_bulk_intraday()` for the written days and `catch_up_bulk_intraday()` for every day with a file in the bulk store (`garmin_bulk_writer.list_days()`), then one save only when something was marked. The caller holds `QUALITY_LOCK` from the load. Returns `(ok, marked, caught_up)` (v1.7.6.1) |
| `_run_bulk_mark_catch_up(quality_data)` | Step 3f of the sync (v1.7.6.1, F-3): marks every day that has a file in the bulk store but no `bulk.intraday` mark, on the run's own quality log, saved at once under `QUALITY_LOCK` (before the login). No API call, no export. Non-fatal: any error is a warning and the next start tries again |
| `_run_bulk_backup(where)` | Step 3g of the sync (v1.7.6.2; also called at the end of `_run_bulk_import`): `garmin_backup_bulk.backup_all(should_stop=_is_stopped)` with the stop request of the run. Looks first and does nothing, silently, when the backup is complete; the first backup of a large store takes minutes and logs a line every 10 % of the folders. Non-fatal: any error or an unsuccessful result is a warning naming `where`, the next sync start tries again (before the login, no API call) |
| `_run_personal_backup(where)` | Step 3g-2 of the sync (v1.7.9.5), right after 3g and before the device repair (3h): `garmin_backup_personal.backup_all(should_stop=_is_stopped)`. Looks first and works only when there is something to do; without a Personal silo it does nothing and creates no folder. A function of its own, because the two stores have their own backup folders and modules; it is not called after a bulk import (the import does not write the Personal silo). Non-fatal: any error, also a module that cannot be imported, or an unsuccessful result is a warning naming `where`, the next sync start tries again (before the login, no API call, no quality log). The same backup runs at the end of a Personal run (`garmin_personal_orchestrator`, step 9) |
| `_run_source_backfill(client, quality_data)` | Re-fetches API days from `cfg.SYNC_DATES` that have no `source/` file. Step 5c in `main()` — after login, triggered by `GARMIN_SOURCE_BACKFILL=1`. Non-fatal per-day errors. No-op if `SYNC_DATES` empty (v1.6.0.3) |
| `run_force_refetch_preview(client, date_strs)` | Force-Refetch, Phase 1 (v1.7.1.7). Per date: snapshot `source/` via `garmin_force_refetch.snapshot_source()` → `_fetch_and_assess(force=True)` (writes `source/`, guard bypassed) → `garmin_quality.compare_source_fields()` against the pre-fetch version. Does NOT write `raw/`/`summary/`, does NOT call `record_attempt()`, does NOT touch backups — those happen only in `commit_force_refetch()` for user-confirmed dates. Two-phase split exists because a one-shot write-then-restore model would have to unwind four silos (`source/`, `raw/`+`summary/`, `quality_log.json`, backup ZIP) on rejection; splitting fetch+compare from commit means nothing outside `source/` is touched until confirmed. Returns `list[dict]`, one entry per date: `date`, `error`, `had_prior_data`, `quality_before`, `quality_after`, `fields_changed`, plus `_normalized`/`_summary`/`_fields`/`_val_result` carried through for Phase 2. Per-date exceptions caught and recorded, do not stop remaining dates |
| `commit_force_refetch(preview_results, confirmed_dates, quality_data)` | Force-Refetch, Phase 2 (v1.7.1.7). For each `preview_results` entry: if `date` is in `confirmed_dates` — `_should_write()` → `_write_assessed()` → `quality.reset_empty_answers()` (v1.7.9.0: the give-up counter starts again from zero, also when the result is `failed`; a reverted date keeps its counter) → `record_attempt()` → `garmin_backup.backup_raw(force=True)` (only if written) + `garmin_backup_source.backup_source(force=True)` (always — `source/` was written in Phase 1 regardless of label); if NOT confirmed — `garmin_force_refetch.restore_snapshot()` reverts `source/` only, since Phase 1 touched nothing else. `_check_downgrade()` deliberately bypassed for confirmed dates — the user has already seen the before/after comparison, which is the human decision `_check_downgrade()` would otherwise stand in for. Returns `list[dict]`: `date`, `action` (`"committed"` \| `"reverted"` \| `"skipped_error"`), `error` |
| `_start_session_log()` | Opens session log file. Returns `(handler, path)` |
| `_close_session_log(fh, path, had_errors, had_incomplete)` | Closes handler, copies to `log/fail/` if errors present |
| `_start_force_refetch_log()` | Opens a rolling Force-Refetch log file under `log/force_refetch/` (v1.7.1.7) — exact shape of `_start_session_log()` above, own directory (`cfg.LOG_FORCE_REFETCH_DIR`, own `LOG_FORCE_REFETCH_MAX = 30`, kept separate from `log/recent/` since Force-Refetch is a distinct, rare maintenance action, not a normal sync session). Fixed at `DEBUG` level (not caller-configurable) — deliberately matches the level the GUI worker raises the root logger to during the run, so the file and the live progress dialog show the same detail. Returns `(handler, path)` |
| `_close_force_refetch_log(fh)` | Closes the Force-Refetch log handler, enforces `LOG_FORCE_REFETCH_MAX` rolling limit. No `log/fail/`-style error-copy step — the dedicated directory is already small and rarely populated, a separate failure copy would be redundant |

**Bulk recheck logic:**

All days with `source: bulk` + date ≤ 130 days old (`INTRADAY_RETRY_WINDOW_DAYS`; 180 up to v1.7.9.0) are automatically flagged `recheck: true` on every startup (Step 3) — quality is irrelevant, source is the trigger. In Step 7, bulk recheck days are collected into `bulk_upgrade_dates` and always excluded from `local_dates` — regardless of `REFRESH_FAILED`. Since v1.7.9.1 `recheck_dates` and `bulk_upgrade_dates` take only open flags (`quality.recheck_is_open()`): a `recheck` flag left over from the time of the 180-day window (a bulk day of age 131 to 180) is ignored and the day counts as present.

**Downgrade during bulk recheck:** If the API result is inferior to the existing bulk entry, `attempts` is incremented manually after `_upsert_quality()`. After 2 failed attempts `recheck` is set to `false` — the bulk quality is accepted as final. Since v1.7.9.0 the same branch also counts a clear empty answer for a `source == "bulk"` day (`quality.record_empty_answer()` after `_upsert_quality()`, see below), so a bulk day the API keeps answering worse stops being flagged and fetched again; `attempts` and `recheck` themselves are unchanged.

**Give-up counter (v1.7.9.0, K1):**

- Entry key `empty_answers` (optional): how many times Garmin has clearly answered the day with "nothing". A whole number; a missing key, a bool, a float, text or a negative value reads as 0. Its own counter — `attempts` and `recheck` keep their meaning and their writers. Not part of the log checksum. Old entries with `attempts` ≥ 2 are not read for it; the counter starts from 0.
- Limit: `cfg.EMPTY_ANSWER_LIMIT` = 2 (a constant in `garmin_config.py`, no environment variable). The one decision "fetch this day again?" is `quality.should_catch_up(entry, limit)` — pure, `False` exactly when the counter has reached the limit, a day without an entry is `True`, a `limit` that is not a whole number of at least 1 raises `ValueError`. The daily run uses it in step 7b and in the block "bulk upgrade candidates".
- What counts (`_clear_empty_answer`): the fetch ended without an exception, the label is `failed` (or a bulk day was downgraded), `failed_endpoints` is empty, no stop was requested by the end of the fetch and the validator did not report `critical` because it could not work (`schema`, `root`). Network errors, a 429, a stop, an exception and a write error do not count. A day whose endpoint failed is fetched again in every run — a known limit, `main()` logs how many days.
- Reset (the key is removed, not set to 0): only after a successful write in `main()` and for a confirmed date in `commit_force_refetch()`; never in `_upsert_quality()`, because its other callers (mirror import, repairs, scan) must not reset it.
- Step 7b takes the days at the limit out of the list **before** `MAX_DAYS_PER_SESSION` cuts it, so they no longer block the days behind them, and logs "N day(s) given up, skipped" ahead of "All days already present". `GARMIN_SYNC_DATES` skips only the filter (the log line says so); those days still count and reset. The block "bulk upgrade candidates" does not flag a day at the limit. Since v1.7.9.1 the background timers use it too (see below).

**Retry window, open rechecks and the timers (v1.7.9.1, K2):**

- Window: `cfg.INTRADAY_RETRY_WINDOW_DAYS`, default **130** (180 up to v1.7.9.0; environment variable `GARMIN_INTRADAY_RETRY_WINDOW_DAYS`); the controller's copy reads the same variable (see "Documented Exceptions"). Readers: `_upsert_quality()` (`day_age < window`: the `recheck` of a `standard` day with `prev_high`), the block "bulk upgrade candidates" of `main()` (`date >= today - window`), `recheck_is_open()` (`date >= today - window`), and in the controller the timers and `get_source_stats()` (`date >= today - window`). At the edge day (age 130) `_upsert_quality()` and the others differ by one day (`False` against `True`): the state as found, recorded in tests, not aligned.
- Open rechecks: `quality.recheck_is_open(entry, today=None)` (see the function table). Used by `get_archive_stats()` (the field `recheck`, which is the number shown in the Archive status and read by the other statistics consumers), by `recheck_dates` and `bulk_upgrade_dates` in `main()` and by both log lines "pending recheck" (start and end of a run). The stale flags stay in `quality_log.json`; nothing rewrites them and there is no migration.
- Timers: `timer_run_repair`, `timer_run_quality` and `timer_run_bulk_recheck` leave out a day with `_gave_up(entry)`; the source, steps and bulk-field backfills do not (see the timer table). The timers set `GARMIN_SYNC_DATES`, which skips only the filter of step 7b, so a day a timer fetches still counts and resets like any other.
- Timer loop: Bulk Recheck is outside the rotation and leaves `_timer_next_mode` unchanged (see above the timer table).
- Display: `get_source_stats()` adds `window` and `given_up`; `panel_archive._source_status_text()` builds `Source: N days · x/{window}d` and ` · gave up M` only when M > 0. The popup "Incomplete records found" (`_check_failed_days_popup`) does not count given-up days.

**Downgrade protection:**

After `_fetch_and_assess()`, `_check_downgrade()` compares the new label against the existing quality log entry using rank `high=2 > standard=1 > failed=0` (`QUALITY_RANK` in `quality/_maint.py`). If the API result is inferior: file is not written, existing entry is preserved. If equal or better: `_write_assessed()` is called and entry is upserted as `source: api`.

**Resume safety:**

`_save_quality_log()` is called after every individual day — in all paths (upgrade, downgrade, error). Every successfully processed day is an atomic resume point. Stopping mid-run resumes from the next unprocessed day on the next start.

---

## `garmin_api_capability.py`

Sole Owner of `garmin_api_capability_config.json` (`cfg.CAPABILITY_CONFIG_FILE`).
Leaf-Node — imports only `garmin_config` + stdlib. No pipeline imports
(`garmin_collector`, `garmin_api`, `garmin_quality`, ...). (v1.6.8)

| Function | Purpose |
|---|---|
| `CANDIDATE_ENDPOINTS` | Module-level list of the 19 optional health-endpoint method names |
| `ENDPOINT_ARGS` | Maps a subset of `CANDIDATE_ENDPOINTS` to their non-default argument shape (`"no_args"` / `"date_range"`) — discovered empirically from real `TypeError`s during the first live scan, not from library docs |
| `build_args(endpoint, date_str)` | Returns the correct positional-args tuple for a candidate. Defaults to `"single_date"` `(date_str,)` for endpoints not listed in `ENDPOINT_ARGS` |
| `load_config()` | Loads the config JSON. Returns a fresh default (all 19 candidates at `not_observed`) if the file is missing or corrupt — never raises |
| `save_config(config)` | Atomic write through `atomic_io` (`.tmp`, soft `fsync`, `os.replace`, five attempts on a lock; v1.7.8.2). Returns `bool` |
| `update_endpoint(config, endpoint, status, **meta)` | Pure function — returns a new config dict with one entry updated, does not save itself. `status` must be one of `"found"` / `"not_observed"` / `"error"` |
| `reset_config()` | Returns a fresh default config. Does not save — public entry point for UI "Clear Config", so callers never need to reach into the private `_default_config()` |
| `get_enabled_candidates(config)` | Returns the subset of `CANDIDATE_ENDPOINTS` double-gated as enabled for a sync run (`status == "found"` **and** `enabled_by_user`). Pure function — takes an already-loaded config snapshot, does not call `load_config()` itself. Extracted from `garmin_collector.py::main()`'s fetch-loop section (v1.6.8.1) — see `NOTES_v1681_01.md` |

**Config entry shape** (per candidate, keyed by method name):
```json
{
  "status": "found",
  "last_scan": "2026-08-13T18:20:22",
  "discovered_at": "2026-08-13T18:20:22",
  "last_seen_with_data": "2026-08-13",
  "enabled_by_user": false
}
```

**Discovery result is tri-state, not binary:** `found` (non-empty data returned at least once in the scan window), `not_observed` (every attempt succeeded but returned nothing), `error` (at least one attempt failed/raised and `found` was never reached) — avoids treating a transient API error as proof of a missing capability.

---

## `garmin_import.py`

| Function | Purpose |
|---|---|
| `load_bulk(path)` | Opens Garmin GDPR export ZIP or folder. Yields one raw dict per day |
| `load_bulk_with_entries(path, read_hook=None, inventory=None)` | Like `load_bulk()`, but yields `(raw dict, entries)` per day (v1.7.6.1): `entries` is the dict `{"uds", "sleep", "readiness", "activities", "health_status", "alert_events"}` (the last two since v1.7.6.7, only the parts the export has for the day) the day was built from, so the caller can form the proof of origin per entry. `read_hook(name, data)` is called with the bytes of every JSON file before it is parsed (to hash and keep the originals); it must not raise — an exception ends the iteration like any unexpected error (logged). `inventory` (a dict, v1.7.6.7) is filled with `build_inventory()` of the file list before the first day comes out; while the files are read, `unreadable` (not readable or not JSON) and `too_large` (over `MAX_JSON_BYTES`, 64 MB: not read, not hashed, not passed to the hook; warned about without a name) count up in it. Besides the four first kinds the files of `_SAVED_FAMILIES` (`gear`, `personalRecord`, `courses`, `zones`) go through the hook and nothing else happens to them. `load_bulk()` is the same generator without the extras |
| `parse_day(entries, date_str)` | Assembles canonical raw dict from export entries. Resting heart rate (v1.7.5.7): `user_summary.restingHeartRate` is the export's value of the day (`currentDayRestingHeartRate`) — an absent day value stays empty, never replaced by the average; the export's own `restingHeartRate` is its 7-day average and is kept as `user_summary.lastSevenDaysAvgRestingHeartRate` (not in `heart_rates`, so the three-key import form of older days stays recognisable). Days imported before v1.7.5.7 are corrected by `garmin_repair_resting_hr.py`. The readiness `score` is read (v1.7.6.5; before, `parse_day` stored `None` and dropped it) and passed on as it is, no type check. Since v1.7.6.7 two optional sections: `health_status` (the entry of the day as delivered) and `alert_events` (the list of pulse alert events of the day as delivered, in the order of `abnormalHrEventGMT` and then of the canonical text, so the import and the rebuild write the same file); a day without such an entry has neither key. A value of the wrong type counts as empty (v1.7.6.11.1, F-24): the four sleep seconds that are no number (`int`/`float`; a text and a `bool` are none) become `None` and `sleepTimeSeconds` is the sum of the numbers that are there; an `allDayStress` that is no object, an `aggregatorList` that is no list or a first aggregate that is no object give no `stress` section; the day is kept, and one warning line per day names the fields (never a value) |
| `detect_kind(data)` (v1.7.6.5) | The kind of a parsed export file from its content, not its name: `"uds"` (an entry with `totalSteps` and `uuid`), `"sleep"` (`sleepStartTimestampGMT` or `deepSleepSeconds`), `"readiness"` (`acwrFactorPercent` or `recoveryTimeFactorPercent`), `"activities"` (the wrapper `summarizedActivitiesExport`), `"health_status"` (an entry with `metrics` and `outliersCount`, v1.7.6.7), `"alert_events"` (`abnormalHrEventGMT`, v1.7.6.7). A kind counts if the rule meets at least one entry; no kind or several → `None`. Something that is not a list → `None`, entries that are not objects are skipped, the date is not checked. Pure: the input is not changed, nothing is logged. The files kept in `bulk/source` carry only their hash as name, so the rebuild needs this. The kept families (`_SAVED_FAMILIES`) have no rule: their layout was not seen, so they stay `None` |
| `days_from_originals(originals, on_unrecognised=None, on_conflict=None)` (v1.7.6.5) | Like `load_bulk_with_entries()`, but from files already read that carry no path (`originals` = iterable of `(label, parsed JSON)`, the caller's order decides): the kind of each file from `detect_kind()`, a file of no known kind goes to `on_unrecognised(label)` and is skipped. Yields `(raw dict, entries)` per day, sorted by date. `on_conflict(kind, date_str)` is called when a UDS or sleep entry replaces a different one of the same date |
| `build_inventory(names)` (v1.7.6.7) | What an export holds in JSON files, from the file names alone: `{"read": {kind: files}` for every kind of `_KINDS` (0 where there is none), `"kept": {family: files}` for every family of `_SAVED_FAMILIES`, `"unknown": {"files": n, "folders": [...]}` (the JSON files of no known kind and the sorted folders they lie in; a folder with an `@` is shown as `<hidden>`, a file at the top as `(top level)`), `"unreadable": 0, "too_large": 0}`. Only names ending in `.json` count. Counts and folder groups only — never a file name, because the names carry the account's e-mail address. Pure: nothing is read, logged or changed. The preview and the import call it through `load_bulk_with_entries()`, so both show the same |

All per-entry loops (UDS, sleep, readiness, health status, alert events, activities) skip a malformed
entry that isn't an object (a bare string/number in the export's own list)
with a warning naming it, instead of crashing the whole `load_bulk()`
generator and silently yielding zero days (v1.7.4.0.4).

**Several entries for one date (v1.7.6.5):** for readiness the entry with the latest `timestamp` wins, whatever order the files were read in (`_later_entry_wins()`: an entry with a readable `timestamp` beats one without, a later one an earlier one; equal time, or none on both sides → the smaller canonical JSON text, so the choice is fixed). Only `YYYY-MM-DD` + `T` or a space + `HH:MM:SS` is read (fraction and zone are ignored; `datetime.fromisoformat` reads `.0` only from Python 3.11, the README says 3.12+). A day with one readiness entry is unchanged. UDS and sleep keep "the entry of the file read last wins", so two files with different entries of one date would give an order-dependent result (none was found in the export measured; the rebuild reads in hash order and counts such a day in `conflicts`). The order of the activities of a day follows the order of the files given. The import reads by name (`load_bulk()`, `_collect_entries()` over `_KINDS`), the rebuild by content (`days_from_originals()`); both use `_index_file()` and `_days_from_entries()`, so they build the same day.

**Supported export files:**

| File | Location in export | Content |
|---|---|---|
| `UDSFile_*.json` | `DI-Connect-Aggregator/` | Steps, HR, calories, stress |
| `*_sleepData.json` | `DI-Connect-Wellness/` | Sleep stage durations |
| `TrainingReadinessDTO_*.json` | `DI-Connect-Metrics/` | Training readiness |
| `*_summarizedActivities.json` | `DI-Connect-Fitness/` | Activity summaries |

This section lists only what `garmin_import.py` reads. The layout of the export, the meaning of its fields, its quirks and its differences from the API data are described in `REFERENCE_GARMIN_EXPORT.md`.

**Not extracted by `load_bulk()` (JSON files only):** intraday HR, stress curve, body battery curve, SpO2 series, respiration series, HRV details, training status. Bulk data always results in `standard` quality — never `high`. The heart-rate series of the same export (FIT files) are read by a separate phase, `garmin_bulk_import.py` (below), into the bulk store — not into `raw/`.

---

## `garmin_bulk_json_import.py`

Daily-values phase of the Garmin export import (v1.7.6.1): reads the JSON files of the export (UDS day aggregates, sleep data, training readiness, activities and, since v1.7.6.7, health status and pulse alert events) and writes the values of every day into the bulk store, `bulk/aggregates` — not into `raw/`. Orchestrates only: `garmin_import` reads the export, `garmin_validator` checks a day, `garmin_quality.assess_quality()` is the only quality call, `garmin_bulk_writer` is the only writer. Touches no quality log, `raw/`, `summary/` or backup; the caller (`garmin_collector._finish_aggregates()`) makes the summaries and the quality-log entries of the written days.

| Function | Purpose |
|---|---|
| `run_aggregates_import(path, dry_run=False, should_stop=None, read_raw=None)` | Hashes every JSON file of the export (SHA-256 of the bytes) and keeps it as an original in `bulk/source/<xx>/<hash>.json`; builds every day as the old import did (`parse_day`); a day invalid (validator `critical`) or with too little data (quality `failed`) is counted as rejected and not stored (a too-little-data day is listed in `insufficient_days` so the API may still deliver it); every other day is written with `write_aggregates` plus `day_window` (the four `wellnessStart/End` fields of the UDS entry, GMT and local, the second source of the day boundaries for the heart-rate phase). `should_stop` is asked before every day. Never raises: errors go into `summary["error"]`. Returns a dict of numbers and dates (`inventory` (v1.7.6.7, see `build_inventory()`), `originals`, `days` with `new`/`changed`/`unchanged`/`kept`/`failed`, `rejected` with `invalid`/`insufficient`, `days_with_window`, `written_days`, `insufficient_days`, and since v1.7.6.8 `comparison`: `None` without `read_raw`, else the counters of the comparison of the sources, see `compare_day()`); `ok` is false only for what a rerun can mend (an error, a day or an original that could not be written) — a rejected day is no failure. `dry_run=True` does the same work and creates and writes nothing, not even folders |
| `format_summary(summary, dry_run)` | The summary as text lines (counts only; no name from the export appears, the names carry the account's e-mail address). Since v1.7.6.7 it includes the inventory lines, since v1.7.6.8 the lines of the comparison (`comparison_lines()`) when the run compared |
| `inventory_lines(inventory)` (v1.7.6.7) | The inventory as text lines: one per known kind (`read, N file(s)`), one per kept family (`kept only, not read, N file(s)`), one `not recognised — N JSON file(s) in M folder(s): …` (the first 20 folders, then `…`), and, if any, one for files not readable or over the size limit. `[]` for no inventory |
| `compare_day(export_day, api_day)` (v1.7.6.8) | One day of the export against the same day of the API (`raw/`), field by field (pure function). Returns `{key: "equal" \| "added" \| "differ"}` for the fields of `COMPARE_FIELDS` the export has a value for: `equal` within the tolerance, `added` the API day has no value, `differ` both have one and they are further apart. A field the export has no value for does not count (both empty, or only the API has one). 0 is a value, a boolean is no number, a list of numbers counts with its maximum. Fields (key: export path / API path, tolerance): `steps` `user_summary.totalSteps` both, 0; `resting_hr`, `min_hr`, `max_hr` `user_summary.restingHeartRate` / `minHeartRate` / `maxHeartRate` both, 0; `stress_avg` `stress.averageStressLevel` / `stress.avgStressLevel`, 0; `sleep` sum of `sleep.dailySleepDTO.deepSleepSeconds`, `lightSleepSeconds`, `remSleepSeconds` both, 60 s; `floors` `user_summary.floorsAscended` both, 1. The API paths were measured on an archive (the pulse extremes of an API day are in `user_summary`; `heart_rates` holds them on few days only) |
| `empty_comparison()`, `comparison_lines(comparison)` (v1.7.6.8) | The counters (`days_compared`, `days_without_api`, per field `equal`, `added`, `differ` and the first three differing days in date order) and their text: one header line (`compare: export against the API files in raw/ — N day(s) compared, M without an API file (not compared); nothing is changed or stored`) and one line per field, with the differing days and `, …` when there are more than three. Counts and dates only. The comparison is made in the day loop of the import, before the day is checked, so also for a day that is rejected; it is not part of `store_day()` (the rebuild has no API day to compare with) |
| `store_day(day, entries, imported_at, dry_run, summary)` (v1.7.6.5) | The step per day, taken out of the loop of `run_aggregates_import` so that the import and the rebuild (`garmin_bulk_rebuild`) share it: validator (`critical` → rejected as invalid), quality check (`failed` → rejected, the date goes to `insufficient_days`), then the aggregates (the day plus `day_window`) and `entry_hashes`, written with `write_aggregates` or, in a preview, only compared. Counts into `summary`; never raises on a rejected day |
| `empty_summary(dry_run)` (v1.7.6.5; was `_empty_summary`) | The result dict with all counters at zero; `garmin_bulk_rebuild` extends it |
| `entry_hashes(entries)` | The sorted SHA-256 of every source entry of a day (UDS, sleep, readiness, health status, each activity, each alert event; canonical JSON with its kind in front, `alert_event` for an alert event) — the proof of origin (`source_files`) of an aggregates file: an export with more entries for a day updates it, the same entries change nothing, fewer never replace a fuller day |
| `day_window(entries)` | The four window fields of the UDS entry as a dict, `None` unless all four are text |

A rerun with the same export changes nothing.

---

## `garmin_bulk_rebuild.py`

Rebuild of the daily values (v1.7.6.5, removable): builds the days in `bulk/aggregates` again from the JSON originals kept in `bulk/source`, without the export — so a change of the parser or of `AGG_SCHEMA_VERSION` reaches days that were imported earlier, also when the export ZIP is gone. Orchestrates only: `garmin_import.days_from_originals()` builds the days, `garmin_bulk_json_import.store_day()` checks and writes each one, `garmin_bulk_writer` is the only writer. Touches no quality log, `raw/`, `summary/` or backup, and creates no original; the caller (`garmin_collector._run_bulk_rebuild()`) makes the summaries, log entries and marks.

| Function | Purpose |
|---|---|
| `run_aggregates_rebuild(dry_run=False, should_stop=None)` | Reads the `.json` originals in the order of their hash (a fixed order). A file is used only if the SHA-256 of its bytes equals its name and it is JSON; otherwise it is damaged (counted, listed by the first 12 characters of its hash, skipped). FIT originals are only counted. A file whose kind `detect_kind()` does not recognise is counted, listed and skipped, never guessed (logged on debug level only since v1.7.6.7; the summary line says the kept originals of the families without a content rule are among them). Where two originals hold different UDS or sleep entries of one date, the one read later wins and the day is counted in `conflicts`. Then every day goes through `store_day()`. `should_stop` is asked before every original and every day. Never raises: an error goes into `summary["error"]`. Returns the dict of `garmin_bulk_json_import.empty_summary()` plus `originals` with `fit` / `damaged` / `unrecognised` / `bytes`, `conflicts`, `damaged_files`, `unrecognised_files`; `ok` is false for an error, a failed day or a damaged original, not for a rejected day or a file of unknown kind. `dry_run=True` does the same work and creates and writes nothing, not even folders |
| `format_summary(summary, dry_run)` | The result as text lines (counts, dates and the first 12 characters of a hash only) |

A day with the same original files and the current schema is `unchanged`, an older schema `changed` (the new `imported_at` is written), a stored day that is fuller than the originals `kept`. A rerun with nothing changed changes nothing. Trigger chain: `PanelArchive._check_bulk_rebuild()` (popup "Rebuild" / "Preview only" / "Not now", shown at every Sync Garmin start while a day has an older `schema_version`) → `sync.run_collector()` sets `GARMIN_BULK_REBUILD` (`1` or `preview`; not asked after "Preview only" of the track migration, no live fetch after a rebuild preview) → `garmin_collector.main()` step 3b3 → `_run_bulk_rebuild()`. The headless `daily_update.py` shows no popup and does not set the variable.

---

## `garmin_bulk_import.py`

Intraday phase of the Garmin export import (v1.7.6). Orchestrates the four modules below; touches no quality log, backup or API store.

| Function | Purpose |
|---|---|
| `run_intraday_import(path, dry_run=False, should_stop=None, keep_types=KEEP_TYPES)` | Reads the FIT files of the export (ZIP, folder, inner ZIP or single `.fit`), stores the originals of the kept FIT types (32, 49, 44, 68, 58, 79, 41) and writes one bulk day per local day with heart-rate samples. `should_stop` is asked once per file and once per day. Never raises: errors go into `summary["error"]` and `ok=False`. Returns a dict of numbers (`scan`, `rejected`, `by_type`, `originals`, `days`, `samples`, `unknown_days`, `planned_days_without_samples`, `written_days`) — no entry name appears in it. `dry_run=True` creates and writes nothing, not even folders |
| `format_summary(summary, dry_run)` | The summary as text lines (counts only) |

Day windows (v1.7.6.1): from `raw/stats` of the archive; a day whose raw file has no usable window, or that has no raw file at all, gets the window the daily-values phase stored with its values (`day_window` in `bulk/aggregates`) — the API's window always wins where it is usable. The status `unreadable` of a day file counts as a failed day in the summary.

A rerun with the same export changes nothing; part of an export never shrinks a day. Stopped while the files are read: no day is written, the originals read so far stay; stopped between two days: the days written stay.

---

## `garmin_bulk_export_scanner.py`

Leaf node. `iter_fit_files(path, stats=None)` yields `(sha256 hex, bytes)` once per different content, sorted by path; `ScanStats` counts `fit_seen`, `fit_yielded`, `duplicates`, `oversize`, `unreadable_entries`, `zips_opened`, `zips_unreadable`, `too_deep`, `ignored`. Limits `MAX_ZIP_DEPTH = 3`, `MAX_FIT_BYTES = 64 MB`. Inner ZIPs go through an anonymous `tempfile.TemporaryFile`. `FileNotFoundError` if the path does not exist.

---

## `garmin_bulk_fit_reader.py`

Leaf node. `parse_fit(data, wanted=())` → `FitFile(file_type, time_created, messages)`. The whole file is checked first (signature, header size, length, header CRC if set, file CRC); `FitFormatError.reason` is one of `not_fit` / `truncated` / `crc` / `structure`. Invalid base-type values become `None`. No plausibility checks, no time conversion.

---

## `garmin_bulk_normalizer.py`

Leaf node, pure calculation. `plan_days(windows)` → `BoundaryPlan`: the boundary at the start of a day is the local midnight taken to UTC with the end offset of the previous full-day window; a boundary that rule cannot give comes from the neighbours; a day with an unknown boundary is listed in `unknown` and gets no samples. `has_window(stats)` (v1.7.6.1) is the test `plan_days()` applies to every window (all four fields, plausible offsets, end after start), for a caller with two possible sources of a day's window. `file_samples(records)` / `complete_timestamp()`: 16-bit timestamps are completed by the nearest distance modulo 65536; records without heart rate or with 0 are dropped and counted. `SampleCollector` assigns samples to days (duplicate seconds: the file with the smaller `(time_created, hash)` wins; same and conflicting duplicates are counted separately); `iter_days()` yields one `DaySamples` at a time.

---

## `garmin_export_scan.py`

Export Scan, JSON side (v1.7.7, removable). Leaf node. Reads the user's own export (ZIP or unpacked folder) and reports what its JSON files hold; the window `app/popups/export_scan.py` shows it. Reads only; the files of a family are found by the import's own folders and name parts (a test compares the tables: `FAMILIES` = the 7 families the import reads, the 4 it keeps and 15 more of the export reference).

| Function | Purpose |
|---|---|
| `scan(path, should_stop=None, progress=None)` | The result: counts of the JSON files, per family the files, rows per year (the year from the date key of the family: ISO string, ISO date-time, epoch milliseconds or list of numbers; else `unknown`) and per field path and year how many rows are `filled`, `zero`, `empty` or `absent`. Paths are generic (`a.b`, `a[].b`, `<id>` for digit or UUID keys, `<key>` for keys with `@`, `.`, over 40 characters or unprintable); at most `MAX_PATHS_PER_FAMILY = 500` paths per family, `MAX_DEPTH = 16` levels. A JSON file over `MAX_JSON_BYTES` (64 MB, the import's limit) is not read; unreadable files are counted. A ZIP that cannot be opened gives `source: "unreadable"`, no error. `FileNotFoundError` without the path if the path does not exist |
| `scan_field(path, family, field, should_stop=None)` | One field by month (the detail of the window): the four states per month, `first` / `last` month with a value. Numbers and months only |
| `read_values(path, family, field, should_stop=None, max_points=20000)` | The numbers of one field by date (the values view): points `[date, number]`, statistics and a histogram of all numbers, thinned evenly above `max_points`. The field must be readable (`values_supported()`: no list in the path, no masked key). One of the functions that return values (with `read_rows` and `read_day`) |
| `read_rows(path, family, fields, should_stop=None, max_rows=5000)` | The numbers and true / false values of 1 to `MAX_ROW_FIELDS = 12` fields of one family, one table row per row of the export, by date (the rows view; v1.7.7.1). `table`: `[date, cell, ...]`, a cell is a number, a true / false value or `None` (text is never returned); per column `numeric`, `bools`, `trues`, `other` (present, but neither), `missing` (absent, null or `""`) and `stats` over the rows with a date; the counts `rows`, `undated` (no readable date: not shown), `empty_rows` (a date, but none of the fields holds a number or a true / false value: not shown), `used` and `cut` (above `max_rows`, default `MAX_ROWS = 5000`, the newest rows stay and the older ones are counted; the column counts use all). Several rows of one day stay several rows, in file order, sorted by date. Every field must be readable (`values_supported()`) and the family must have a date key, else `supported: false` and nothing is read; `ValueError` (naming nothing) for an unknown family, no or non-text fields or more than 12. The files are walked by `_family_rows`, a shared loop used by this function only (the three older loops are unchanged). One of the functions that return values |
| `read_windows(path, should_stop=None)` | The four `wellness*` times of each day of the `UDSFile` files, for the day view; times only |
| `format_report(result)` / `write_report(result, log_dir)` | The text report (names and counts) and the two files `export_scan_report.txt` / `.json`, each replacing the last one (through `atomic_io` since v1.7.8.2: written to a temporary file, then swapped in; no `fsync`, one attempt) |
| `classify(name)` | The family of a JSON file name, or `None` |

The result holds names, generic paths, folder names (a name with `@` as `<hidden>`) and numbers. Test: values found nowhere else in the test export must not appear in a result or a report.

---

## `garmin_export_scan_fit.py`

Export Scan, FIT side (v1.7.7, removable). Not a leaf: imports `garmin_bulk_export_scanner` and `garmin_bulk_fit_reader`. `scan_fit(path, should_stop=None, progress=None, index=None)` walks the export (`iter_fit_files`: a file of the same content comes once) and checks every file with `parse_fit` (without a list of wanted messages): the result counts the files by `file_id` type and by the year of the creation time (`unknown` for a time under `0x10000000`, which is system time, and for a year outside 1990 to 2100), the damaged files by reason and the walk's own counters. `progress(done)` every 250 files and once at the end. `index`: a dict the caller hands in; it receives `{sha256: creation time}` of every monitoring file (type 32) whose creation time is a date, for the day view — not part of the result or of any report. Measured on one export: 34,869 files in 27 to 31 s.

---

## `garmin_export_scan_day.py`

Export Scan, heart rate of one day (v1.7.7, removable). Not a leaf: imports `garmin_bulk_export_scanner`, `garmin_bulk_fit_reader`, `garmin_bulk_normalizer` and `garmin_export_scan`.

| Function | Purpose |
|---|---|
| `prepare(path, index, should_stop=None)` | Reads the windows (`read_windows`), plans the local days with `plan_days` and orders the index; returns `{"plan", "ordered", "days"}` (`days`: the planned days that have at least one candidate file) or `None` (no index, no usable window, stopped, no day) |
| `read_day(path, prepared, day, should_stop=None)` | The heart rate of one day `YYYY-MM-DD`: walks the export once, parses only the candidate files (message 55) and gives them to the import's `SampleCollector`; the result has the keys of `read_values` (`family` `fit_monitoring`, `field` `heartRate`, `points` `[local time, bpm]`, `stats`, `histogram`) plus `state` (`ok`, `unplanned`, `no_files`, `no_samples`, `stopped`), `files`, `read`, `damaged`, `sources`, `offset_hours`, `dst_transition` and the counts of duplicate seconds. Local time = UTC time plus the offset at the start of the day. A day whose boundaries `plan_days` cannot give is `unplanned` (nothing is guessed). The walk ends when every candidate has been found. One of the functions that return values |
| `candidates(prepared, day)` | The files of a day: created in `[start − 25 h, end)` (`LEAD_SECONDS`); a monitoring file starts at its creation time and holds at most 24 h (measured on one export: no file that touches a day was missed on any of 2,855 days) |

---

## `garmin_bulk_writer.py`

Sole owner of `garmin_data/bulk/`. Day file `bulk/raw/garmin_bulk_YYYY-MM-DD.json` (compact JSON, `schema_version` 1: `date`, `generated_by`, `origin`, `imported_at`, `utc_offset_hours`, `utc_offset_end_hours`, `dst_transition`, `offset_source`, `source_files`, `duplicates`, `sections.intraday.heart_rate {count, values [[ms UTC, bpm]]}`); aggregates file `bulk/aggregates/garmin_bulk_agg_YYYY-MM-DD.json` (v1.7.6.1, compact JSON, `schema_version` 2 = `AGG_SCHEMA_VERSION` (1 = before v1.7.6.5, when the training readiness `score` was not read; a file with 1 stays readable, and with the same files an `update` writes it again as 2): `date`, `generated_by`, `origin`, `imported_at`, `source_files` (SHA-256 of every source entry of the export that went into the day — UDS, sleep, readiness, each activity; not of the JSON files kept in `bulk/source`; sorted), `aggregates` = the day's values as `garmin_import.parse_day` delivers them, plus `day_window`); originals in `bulk/source/<xx>/<sha256>.fit` or `.json`. The two kinds of day file never touch each other. `_compare()` is the one place that decides `unchanged` / `update` / `smaller` / `newer` for both.

| Function | Purpose |
|---|---|
| `write_day(plan_day, day_samples, imported_at=None)` | → `written` / `unchanged` / `kept` / `failed`. Atomic through `atomic_io` (`.tmp` → soft `fsync` → `os.replace`, up to 5 tries on a lock); never raises |
| `day_status(date_str, source_files)` | `new` / `unchanged` / `update` / `smaller` / `newer` / `unreadable` (the file cannot be read for an I/O reason: not touched, a write answers `failed`; v1.7.6.1, F-1) |
| `list_days()` | The dates of the day files in `bulk/raw`, from the file names only: nothing is read, a damaged or unreadable file is listed too, no folder is created. `[]` (with a warning) if the folder cannot be listed (v1.7.6.1, F-3) |
| `write_aggregates(date_str, aggregates, source_files, imported_at=None)` | → `written` / `unchanged` / `kept` / `failed`, the same rules and the same atomic write as `write_day` (v1.7.6.1) |
| `aggregates_status(date_str, source_files)` | The same six states for the aggregates file |
| `read_aggregates(date_str)` | The stored aggregates file as a dict, `None` if there is none or it cannot be read |
| `load_aggregates(date_str)` | `(state, dict \| None)`, `state` `missing` / `damaged` / `unreadable` / `ok` — the only way to tell a damaged file from an unreadable one (the same states as the day loader) |
| `list_aggregate_days()` | The dates of the aggregates files, from the file names only |
| `store_original(file_hash, data, suffix=".fit")` / `original_present(file_hash, size, suffix=".fit")` | `written` / `present` / `failed`; the name must be a 64-character SHA-256; `suffix` is `.fit` or `.json` |
| `store_original_json(file_hash, data)` / `original_json_present(file_hash, size)` | The same for a JSON file of the export (`bulk/source/<xx>/<hash>.json`) |
| `import_day_file(kind, date_str, data)` (v1.7.6.2) | Takes over one day file (`kind` `intraday` → `bulk/raw`, `aggregates` → `bulk/aggregates`) of another archive from its bytes: the bytes must pass `_foreign_problem()` (JSON object, date equals the name, `origin` `gdpr_export`, `source_files` SHA-256 list, offsets / samples valid) or the file is refused (`failed`, reason in the log); a schema version newer than the program knows is `kept`; otherwise the stored file decides with the rules of the module (`_compare`): missing or damaged → written, unreadable → `failed`, same set `unchanged`, fuller or newer written, smaller or older `kept`. The bytes are written unchanged, atomically. → `written` / `unchanged` / `kept` / `failed`; never raises |
| `describe_container_path(rel_path)` (v1.7.6.2) | What a path inside a mirror container is, from its name alone: `("intraday", date)`, `("aggregates", date)`, `("original", hash, suffix)` or `None` (another folder or name, a date that is no date, wrong depth, the folder of an original not its first two characters) |
| `list_originals()` (v1.7.6.2) | The names `<hash><suffix>` of the originals in `bulk/source`, from the file names only; a `.tmp` or oddly named file is not listed; `set()` if there is no folder |

`write_day`, `write_aggregates` and `import_day_file` write through one private `_write_atomic(dst, payload)`, a one-line wrapper of `atomic_io.write_atomic` since v1.7.8.2 (`.tmp` → soft `fsync` → `os.replace`, up to 5 tries on a lock; v1.7.6.2, F-11 fixed the header text about `source_files`); `store_original` writes through `atomic_io` without `fsync` (five attempts). The day loader behind `day_status`/`write_day` is the private `_load_day()` (the former public `read_day()` was removed in v1.7.6.1 — only tests used it).

---

## `garmin_import_mirror.py`

Import path for `.gla` mirror containers (encrypted, produced by
`garmin_mirror.py`) and — deprecated, folder-fallback only — a plain
mirror folder. Container path is primary; folder fallback is scheduled
for removal.

| Function | Purpose |
|---|---|
| `run_import_mirror(mirror_path, base_dir, password, dry_run, progress=None)` | Entry point. `progress` (v1.7.6.2) is a callable that gets a line for every section decrypted and for every tenth of the raw days, bulk day files and originals; a callback that raises never fails the import; the folder fallback gives no lines. Detects source type; dry-run previews counts; live-run copies raw + context + source, one `quality_log.json` save per processed day (v1.6.5.7 GP-2 fix — previously saved once at the end of the whole import); aborts the whole import without writing anything if any container path resolves outside `base_dir` (fail-closed, v1.7.4.3) |
| `detect_source(mirror_path)` | Returns `"container"`, `"folder"`, or `"unknown"` |
| `_safe_container_path(base_dir, rel_path)` | The destination of a container path, or `None`: refused when it resolves outside `base_dir` (a way up, an absolute path, a drive) or when a segment names a Windows device (`CON`, `PRN`, `AUX`, `NUL`, `CONIN$`, `CONOUT$`, `COM1`–`COM9`, `LPT1`–`LPT9`, also `¹ ² ³`; any case, any extension, trailing blanks and dots; every platform; v1.7.6.11.1, F-23). The two container analyses raise `_PathTraversalError` for a refused path and the import stops before anything is written (Fall 1). A path that holds a colon is refused as well (v1.7.9.5, block P4f, audit P4 F1): a drive, or an alternate data stream such as `nul:x.json` or `file.json:s`, which Windows opens as the device or as a hidden stream (no file name made on Windows has a colon), so the whole import stops before anything is written. The check for a device name compares the part before the first dot |
| `_log_name(name)` (v1.7.9.5, block P4f) | A text from a container in a log line: its ASCII form (`ascii()`, so a line break or another control character cannot forge a log line) cut to 100 characters. The one rule for every text the container supplies that nothing has validated yet (a file name, the date of an entry of its quality log); `_PathTraversalError` carries the name through it. `tests/test_static.py` guards the f-strings that name `rel_path` or `counter_rel` directly; a concatenation, a format call or the date variable is not seen by it, so the rule for those rests on this function and the review |
| `_under_context_dir(base_dir, dst)` (v1.7.9.5, P4c-2b) | `True` when `dst` (a result of `_safe_container_path`) lies strictly below `base_dir/context_data`, the only place the context section may write (`context_writer.write_file` takes any path it is given); the folder itself does not count. The packer puts only `context_data/**` into that section, so a legitimate container never fails it. A name that fails stops the whole import like a way up: `_PathTraversalError`, nothing is written, the dry run too |
| `_source_name_date(rel_path)` (v1.7.9.5, P4c-2b) | The date of a name of the source section, or `None` unless the name is exactly `garmin_data/source/garmin_source_YYYY-MM-DD.json` with a real calendar date (ASCII digits, lower case, as the packer writes it); `write_source()` builds its file name from the date, so nothing else may reach it. Another name is left out with a warning (the name shortened to 100 characters and written with `ascii()`), never an error, and does not stop the import. The name is checked again where the bytes are written (`_import_source_from_bytes`; the same holds for `_under_context_dir` in `_import_context_from_bytes`): a name that fails there is logged as an error and counted |
| `_run_import_container(...)` / `_run_import_folder(...)` | Per-source-type orchestration, both under `QUALITY_LOCK` |
| `_import_raw_from_bytes(...)` / `_import_raw_folder(...)` | Per-day raw import — `_upsert_quality()` per day, `_save_quality_log(skip_backup=True)` per day (v1.6.5.7), one final save (with backup) after the loop. A day that `writer.write_day()` did not write (`False`: a write error, or an aggregates file of the day that cannot be read) is an error of the day, not a copied one: `errors += 1`, no quality-log entry, `ok` false (v1.7.6.1, F-6). `write_day()` gives a day with export data on this side the resolved summary, so the container's summary (fast path) is replaced for such a day; a day without export data keeps the container's summary as before |
| `_split_export_only(raw_order, raw_files_in_container)` (v1.7.6.2, F-8) | A day of the raw delta whose quality-log entry says `write` false and whose raw file is not in the container is an export-only day, no raw error; `write` true (or missing) without raw bytes stays an error; `write` false with a raw file is imported as a raw day |
| `_analyse_bulk_delta(bulk_files, bulk_source_files)` (v1.7.6.2) | Sorts the container's bulk files with `garmin_bulk_writer.describe_container_path()`: every day file is ordered (the writer decides), an original only when its name is missing here; unknown names are skipped with a warning, never an error |
| `_import_bulk_from_bytes(...)` (v1.7.6.2) | Originals through `store_original` (checks the hash), day files through `import_day_file`; run before the raw days so that `write_day()` resolves the summary with the daily values; each file is taken out of the fulfilled dict after use |
| `_analyse_personal_delta(personal_files, personal_source_files)` (v1.7.9.5, P4c-2) | `(day_files, counter_rel)`: sorts the names of the two Personal sections with `garmin_personal_writer.describe_container_path()`: `day_files` is `[(rel_path, "source" or "raw", date)]`, the source days first, then the raw days (the writer is given a day's source before its raw day), `counter_rel` the counter file or `None`. A name that is none of these, or that stands in the other section, is logged and left out, never an error (a newer container may hold things this version does not know; a container made before the packer rule of block P4h, see `garmin_container.py`, may hold stray names). Nothing is imported when the container has no Personal file |
| `_count_missing_personal(day_files)` (v1.7.9.5) | Dry run: how many of the Personal day files have no file of that kind and day locally, by name (`list_days()` and `list_source_days()` of the Personal writer); the counter file is not counted |
| `_quality_log_exists()` and `_personal_log_usable(qdata, existed)` (v1.7.9.5) | Asked once, right after the quality log is loaded and only when the container has a Personal section: whether the log file existed before the load, and whether the log may be extended with entries and marks of Personal days (`garmin_personal_finish.log_is_usable`) |
| `_import_personal_from_bytes(fulfilled, day_files, counter_rel, progress=None)` (v1.7.9.5, step 4c) | Hands the Personal files to `garmin_personal_writer`, each one taken out of `fulfilled` after use: the day files through `import_day_file` (the writer decides: a fuller stored day stays, a day of a newer schema is kept, a file that is not a Personal day of its name is refused), then the counter file through `import_empty_answers` (the local counters win, nothing is merged). Returns `(written, skipped, errors, dates of the raw days written)`: `written` for `written`, `skipped` for `unchanged` and `kept`, an error for a refused file, bytes that were not delivered, or a counter file the writer refused; the answer for an accepted counter file is only logged |
| `_finish_personal(quality_dst, day_files, written_raw, raw_order, raw_done, log_usable)` (v1.7.9.5, step 5c) | What the Personal days still need, `garmin_personal_finish.apply_personal()` on the log the caller holds under `QUALITY_LOCK`: a `summary/` file for a day that has none, a quality-log entry (source `personal`) for a day that has no entry and no raw file of the API, the mark `entry["personal"]` for the days written. Only the Personal raw days of the container are looked at (`own`: those in the store now; `stored`: those written in this import), so the import touches nothing it had no part in. A day whose raw day of the API could not be imported in this run is left out of both, so that its entry does not stop the next import from fetching it. A log that may not be extended (damaged, restored from a backup, empty), a store that cannot be listed (`garmin_personal_finish.day_files` raises the error) and an exception of the step count one error each and leave the step out; the days stay as they are and the next Personal run does it. Returns `(errors, changed)`; the caller saves the log once (step 7) |
| `_analyse_diary_delta_container(diary_files, base_dir)` (v1.7.8) | `(order, kept)`: the diary files to request (a day missing or damaged here; the field list when there is no readable one here) and the number of readable days that are kept; the path check is the one of the other sections (`_PathTraversalError`); a name that is not the field list or a day file is left out with a warning; a field list here of a newer version stops the section; without the `diary` package the section is skipped with a warning |
| `_diary_keys_fit(day, reference)` (v1.7.8) | True when every key of the day's snapshot is in the reference field list with the same definition (the name may differ); no reference, nothing to contradict |
| `_import_diary_from_bytes(fulfilled, diary_order, base_dir)` (v1.7.8) | Restores the days first (reference: the readable field list here, else the one of the container), then the field list, only through `diary_writer.restore_day()` / `restore_master()` (they check every file again and never replace a readable one). A day that does not fit is a conflict (counted, not an error); a day or a list that fails its checks, a file that was ordered and not delivered, or a failed write is an error. Returns `{"days_copied", "days_skipped", "conflicts", "master": "restored" \| "kept" \| "refused:<reason>", "errors"}` |
| `_import_export_days(...)` (v1.7.6.2) | `writer.rebuild_summary()` for every aggregates day written that was not imported as a raw day (`False` = error), then the quality-log entry of each export-only day that has daily values here (`written=False`, label / fields / source of the other archive; an unknown label is an error); then `catch_up_bulk_intraday` / `catch_up_bulk_aggregates` set the marks |

Order of the writes in a container import: bulk store (step 4b), Personal store (4c), raw days (5), export-only days (5b), what the Personal days need (5c), context (6), source (6b), diary (6c), one save of the quality log (7), device table (8). The bulk and Personal steps run before the raw days so that `write_day()` resolves the summary with the daily values and the Personal values. If the Personal step extended the log and the save fails, that is one error (the entries and marks are only in that log).

**Return contract — `run_import_mirror()`:**
```python
{
    "raw_copied":       int,
    "raw_skipped":      int,
    "context_copied":   int,
    "source_copied":    int,
    "bulk_copied":      int,   # v1.7.6.2 — bulk day files written (container only)
    "bulk_skipped":     int,   #            already there / fuller here
    "originals_copied": int,   #            originals taken over
    "export_days":      int,   #            export-only days that got their entry
    "errors":           int,
    "ok":               bool,
    "error":            str,   # v1.6.5.7 — present only on early hard-stop
                               # failures (unrecognised source, unlock_meta
                               # failure, unreadable mirror_meta.json/
                               # quality_log). Absent when "ok" is False due
                               # to per-item errors during processing —
                               # those are individually logged, "errors" is
                               # their count.
}
```

When the container has a diary section (v1.7.8), four more keys: `diary_days_copied`, `diary_days_skipped`, `diary_conflicts` (days left out, their field keys do not fit) and `diary_master` (`"restored"`, `"kept"` or `"refused:<reason>"`); the dry run adds `diary_to_copy` (an upper bound: the fit is only known with the bytes). A container without a diary adds none of them.

When the container has a Personal section (v1.7.9.5, P4c), two more keys: `personal_copied` (day files written) and `personal_skipped` (day files already there, fuller here or of a newer schema; the three cases are not told apart); the dry run adds `personal_to_copy` (day files missing here by name, the counter file not counted). A container without the two sections adds none of them and imports as before. A mark that an earlier import or run did not set is made good by this step for every Personal day of the store that has an entry (`caught_up`, block P4d-1); the log line of the step reads `N marks, M made good, K failed day(s)`. Known limits: there is no lock against a Personal run that is going at the same time (entry point of block P6.5); the Archive tab (`panel_archive`) shows both counts as lines of their own but cannot tell the three skipped cases apart.
The dry run returns `raw_to_copy`, `context_to_copy`, `source_to_copy`, `bulk_to_copy` (day files missing here by name), `originals_to_copy`, `version_warning`, `ok` (and `error`). The backup of the imported bulk files is not made by the import: the next sync start (step 3g) backs them up.

---

## `garmin_backup.py`

Sole Owner of `garmin_data/backup/`. Does not import `garmin_writer` or `garmin_quality`. Since v1.7.6.2.1 the raw-file part (backup, consolidation, backfill, refresh) is a thin shell over `garmin_backup_common` (one `BackupKind` built at each call: `area` `raw`, prefix `garmin_raw_`, ZIP prefix `raw_backup_`, validity = JSON object with the matching `date`, `log` = this module's logger); the quality-log snapshots, `check_raw_integrity()` and `restore_raw_days()` stay here with their own code. Public names, return values (`backfill_raw` answers `errors`) and the module names `_consolidate_raw_months()` and `_zip_contains()` are unchanged.

| Function | Purpose |
|---|---|
| `backup_raw(date_str, force=False)` | Copies `garmin_raw_YYYY-MM-DD.json` into `backup/raw/YYYY-MM/`. Triggers `_consolidate_raw_months()`. Returns `bool`. Since v1.7.5.6 every call consolidates against today's real month, so a completed month is packed right away, and a file whose content differs from its ZIP entry replaces that entry — a rewritten day (backfill, mirror import, silo repair) no longer keeps its old version in the ZIP. `force=True` (v1.7.1.7) additionally replaces an entry with identical content. History: until v1.7.4.0.4 the replace branch was dead code (the call consolidated against the written day's own month, which the consolidation step then skips as "current"); until v1.7.5.6 only `force=True` consolidated against today's month. `backup_source()`/`garmin_backup_source.py` has the identical fix, kept deliberately separate (backup integrity) |
| `backup_quality_log()` | Creates monthly snapshot of `quality_log.json` as `quality_log_YYYY-MM.zip`. Triggers yearly consolidation. Refuses to overwrite a snapshot with a log whose day count is less than half the existing snapshot's (v1.7.4.0.4 data-loss guard) |
| `restore_quality_log()` | Restores from latest valid monthly ZIP. Returns loaded `dict` or `None` |
| `check_raw_integrity()` | Compares `write=True` quality log entries vs. existing raw files. Returns `{"missing_days", "no_backup", "total_checked", "error"}` — `error` is `None` on success, set if `quality_log.json` itself could not be read (v1.6.5.7, Netz 3 Kandidat 2). Called via `garmin_app_controller.check_integrity()` which sets `GARMIN_OUTPUT_DIR` first |
| `restore_raw_days(date_strs)` | Restores raw files from backup (dir first, then ZIP). Returns `{"restored", "skipped_already_current", "failed", "errors"}` — `errors` is `dict[str, str]`, one reason per date in `failed` (v1.6.5.7, Netz 3 Kandidat 2). Own downgrade guard (v1.6.5.8, Fix 2): a date is skipped into `skipped_already_current` if a raw file already exists for it and its `quality_log` entry is already `"high"` — reads `quality_log.json` directly, same pattern as `check_raw_integrity()`, no `garmin_quality` import (this module deliberately has none) |
| `_consolidate_raw_months(current_month, force_filenames=None)` | ZIPs completed month dirs, deletes dir after ZIP verified. `force_filenames` (v1.7.1.7) — set of filenames replaced even when the content is identical; since v1.7.5.6 a file in the month folder replaces its same-named ZIP entry whenever the bytes differ. Scope is per-filename, never per-month, so an unrelated batch of already-good consolidated days in the same month is never touched. `zipfile` has no in-place replace — a replace rebuilds the ZIP without the old entry, adds the new version, verifies integrity, then atomically swaps it in. `None` (default) — only files whose bytes differ from the ZIP entry are replaced (v1.7.5.6; before that nothing was replaced) |
| `_consolidate_log_years(current_year)` | Creates `quality_log_YYYY.zip` for completed years without yearly ZIP |
| `_zip_contains(zip_path, filename)` | Returns `True` if filename exists in ZIP. Silent on error |
| `check_raw_backfill_needed()` | Returns count of raw files without backup. Fast, no copy. Returns 0 if complete |
| `backfill_raw()` | Copies all unbackedup raw files into `backup/raw/`. Consolidates completed months. Idempotent. Returns `{"copied", "skipped", "errors"}` |
| `check_raw_stale_backups()` | Returns count of raw files whose backup copy differs from them (v1.7.5.6). Compares bytes with the copy in the month folder, otherwise CRC32 and size with the monthly ZIP entry — nothing is unpacked. A file without any backup is not counted (that is `backfill_raw()`'s job), nor is a file that is not a valid day file. Fast check, no copy |
| `refresh_raw_backups()` | Brings those copies up to date (v1.7.5.6): copies the changed files into their month folders, then consolidates once, which replaces the ZIP entries. Content-based and idempotent, never modifies `raw/`. A raw file that is not a JSON object, or whose `date` does not match its file name, is reported and not copied over its backup; a file that cannot be read counts in `errors` (v1.7.6.2.1). Returns `{"refreshed", "unreadable", "errors"}` |

**Backup directory structure:**
```
garmin_data/backup/
  log/         — quality_log_YYYY-MM.zip, quality_log_YYYY.zip
  raw/         — YYYY-MM/ (open month), raw_backup_YYYY-MM.zip (completed)
  autorestore/ — auto-restore-YYYY-MM-DD.zip (defective log before restore)
  source/      — see `garmin_backup_source.py`
  bulk/        — see `garmin_backup_bulk.py` (v1.7.6.2)
```

---

## `garmin_backup_common.py`

Leaf node (v1.7.6.2): the monthly folder / ZIP flow of the raw backup, once, parameterised by a `BackupKind` (area, source and backup folder, file prefix, ZIP prefix, validity check, log prefix). Standard library only; no path of `garmin_config` inside. Built for the bulk day files; since v1.7.6.2.1 `garmin_backup.py` (raw) and `garmin_backup_source.py` (source) are thin shells over it as well. `test_backup_common.py` pins the module on folders it is handed (Part A), that the two shells behave like it (Part B) and the hardening of v1.7.6.2.1 (Part C).

| Function | Purpose |
|---|---|
| `BackupKind` | Frozen dataclass; `suffix`, `date_of(path)` derive from the prefix. `log` (v1.7.6.2.1, optional): the logger the kind's messages go to — a module that wraps this one hands in its own; `None` = this module's logger, looked up at call time |
| `backup_file(kind, date_str, force=False, consolidate=None)` | Copies one day file into its month folder and consolidates completed months. `bool` |
| `consolidate_months(kind, current_month, force_filenames=None)` | ZIPs completed month folders, verifies, removes the folder; a file in the month folder replaces its ZIP entry when the bytes differ (rebuild without the old entry, verify, atomic swap). Since v1.7.6.2.1 an existing ZIP is opened and checked entry by entry (`testzip`) before anything is appended or replaced: one that fails is not touched, the month folder stays and one error line names the ZIP and the reason; a new ZIP that could not be finished is removed again |
| `check_backfill_needed(kind)` / `backfill(kind)` | Count / copy the files without any backup copy; `backfill` consolidates once |
| `find_outdated(kind)` / `check_stale(kind)` / `refresh(kind)` | Files whose copy differs (bytes against the month folder, otherwise CRC32 and size against the ZIP entry, nothing unpacked); `refresh` copies them and consolidates once. A file that cannot be read is in neither list; `refresh` counts it as an error (internal `_scan`, v1.7.6.2.1), `find_outdated` keeps its two-list form |
| `zip_index(zip_path, logger=None)`, `zip_contains(zip_path, name)` | `{name: (crc, size)}` of a ZIP (`{}` and a warning with the name and the exception type if it cannot be read) / presence of one entry; `zip_contains` swallows errors on purpose (a damaged ZIP counts as "file missing" in the backfill check; the consolidation reports the ZIP) |
| `read_copy(kind, name)` | The backup copy of one file: the month folder first, otherwise the ZIP entry; `None` if there is none or it cannot be read |
| `is_dated_object(data, date_str)`, `is_json_object(data, date_str)` | Ready-made validity checks for `BackupKind.is_valid` |

**Messages (v1.7.6.2.1):** every error or warning line of the module carries the exception type (`PermissionError: ...`), an unexpected error adds the traceback as a debug line (`exc_info`), and every line about a ZIP names it ("... failed for 2024-08 (raw_backup_2024-08.zip): OSError: ..."). A damaged ZIP is not repaired by the module: delete it and let a backfill make the copies again while the daily files exist — the source backup does that at the end of a sync, the raw backup through `backfill_raw()` (offered once by a dialog, no button).

---

## `garmin_backup_bulk.py`

Sole Owner of `garmin_data/backup/bulk/` (v1.7.6.2). Reads the bulk store, never writes it. Imports `garmin_backup_common` and `garmin_config` (lazily). Everything is non-fatal: an error ends in the returned numbers (and `ok` false) and the log; nothing raises.

| Folder | What | Scheme |
|---|---|---|
| `backup/bulk/raw/` | `bulk/raw/garmin_bulk_<date>.json` | month folder → `bulk_raw_backup_YYYY-MM.zip` (shared flow); a changed day replaces its copy |
| `backup/bulk/aggregates/` | `bulk/aggregates/garmin_bulk_agg_<date>.json` | the same, `bulk_aggregates_backup_YYYY-MM.zip` |
| `backup/bulk/source/` | `bulk/source/<xx>/<sha256>.fit` or `.json` | no dates, never changing: one `<xx>.zip` per first two hash characters, entries only added; a ZIP is never appended to — a new one is written (`.tmp`, old entries copied, new ones added, verified) and swapped in with `os.replace`; a ZIP that cannot be read or fails its check is not touched and reported |

| Function | Purpose |
|---|---|
| `backup_all(should_stop=None)` | Brings the bulk backup up to date: copies what has no backup, refreshes what changed, adds missing originals. Looks first and asks `should_stop` only when there is work. Returns `{"raw", "aggregates", "source", "ok", "stopped"}`; a first backup of many originals logs a line every 10 % of the folders |
| `backup_originals(should_stop=None)` | The originals only; `{"copied", "present", "failed", "damaged_zips", "stopped"}` |
| `read_day_copy(which, date_str)` | `"raw"` or `"aggregates"`; the backup copy as bytes, `None` if there is none |
| `read_original_copy(file_hash, suffix=".fit")` | The backup copy of one original; `None` if there is none |
| `day_kinds()` | The two `BackupKind`s, built from the paths of `garmin_config` now |

Callers: `garmin_collector._run_bulk_backup(where)` — at the sync start (step 3g, before the login) and after a bulk import; `garmin_silo_repair` (#8/#9) through `read_day_copy` / `read_original_copy`. The backup is not triggered per write (a day file is written thousands of times in one import): it runs after the import and at the next start.

---

## `garmin_personal_key.py`

Sole authority over the encrypted Garmin Personal API key (v1.7.9.2, block P1a). The same protection as the Garmin token (`garmin_security.py`), but its own file, its own Windows Credential Manager entry and its own AES key, so the two never share a secret. Module-level imports: standard library, `atomic_io`, `garmin_security` (which has no module-level project import); `garmin_config`, `garmin_redact` and `keyring` only inside the functions (a module-level import of `garmin_config` would freeze `BASE_DIR` at import time).

| What | Detail |
|---|---|
| File | `garmin_data/log/personal_key.enc` (`LOG_DIR`, next to `quality_log.json`): salt (16) + nonce (12) + AES-256-GCM ciphertext of the JSON `{"key": text, "expires": "YYYY-MM-DD" or null}`; written through `atomic_io` |
| AES secret | Windows Credential Manager entry `GarminLocalArchive` / `personal_api_enc_key` — 64 hex characters from `os.urandom(32)`, created by the first `store_key()` and never replaced while it exists (a replaced secret would make an existing file unreadable). Not `token_enc_key`, which belongs to `garmin_security`. The AES key is derived with `garmin_security._derive_aes_key` (PBKDF2, as for the token) |
| Never in a mirror or a backup | The mirror and the backups collect named files only (`garmin_container._classify_file`, the `BackupKind` patterns), never the whole folder; `test_personal_key.py` pins it |
| Secrets | No fallback to plaintext. An error text holds fixed words and the name of an exception type, never the key, the secret or an exception message (those can quote the key). A key that is read or stored is registered with `garmin_redact` under the label `PERSONAL_API_KEY`, so it cannot reach a log line |

Constants: `KEYRING_SERVICE` (the one service name of the project, taken from `garmin_security`), `KEYRING_PERSONAL_USER` (`"personal_api_enc_key"`), `KEY_FILE_NAME` (`"personal_key.enc"`), `REDACT_LABEL` (`"PERSONAL_API_KEY"`), `EXPIRY_WARNING_DAYS` (7).

| Function | Purpose |
|---|---|
| `get_key_status()` | `(key, None)` on success (the key is registered with `garmin_redact` on the way), `(None, None)` when no key is stored, `(None, text)` on a failure (Credential Manager unreadable, AES key missing or wrong, file manipulated or unreadable, broken content, key not registrable). The sole implementation of the read |
| `load_key()` | A thin wrapper: the key or `None`; an error is logged without any key content |
| `has_key()` | `True` when a key is stored and can be read |
| `store_key(key, expires=None)` | Encrypts the trimmed key and the optional expiry (a date, a `"YYYY-MM-DD"` text or `None`) into the file. An empty key is refused (`False`); a wrong expiry format raises `ValueError` with a fixed text. Order: reuse the existing AES secret (a new one only when there is none), encrypt, write the file atomically, then — for a new secret — set the Credential Manager entry; if that fails, the file is removed again and the answer is `False`. After a success the key is registered |
| `clear_key()` | Removes the file and the Credential Manager entry; "not there" counts as success; `False` if a step failed. Since v1.7.9.7 (K3) it reads the AES secret first and, when the Credential Manager cannot be read, removes nothing and returns `False` (a removed file with a secret that stays behind would leave a state the mask could not explain) |
| `get_expiry()` | The stored expiry date, or `None` (no date, no key, or a file that cannot be read) |
| `key_info()` | v1.7.9.7 (block P6d-0). `(info, error)`: `({"expires": date or None}, None)` for a readable key, `(None, None)` without a file, `(None, text)` for every failure (the same fixed text as `get_key_status()`). One read, built from `payload["expires"]` alone: the key never leaves the function, nothing is logged, written or registered. It closes the gap of `get_expiry()`, which answers `None` for both "no date" and "cannot be read" |
| `days_until_expiry(today=None)` | Days from `today` to the expiry date, negative once it has passed; `None` without a date or key |
| `expiry_warning(today=None)` | `True` when the key expires in `EXPIRY_WARNING_DAYS` days or fewer, or has expired |

Callers: `garmin_personal_api.PersonalApi` (it reads the key); since v1.7.9.7 the key mask of the settings (`app/key_status.py` reads it through `key_info()`, `app/key_mask.py` stores and removes it through `store_key()` and `clear_key()`, see "Variant B in the app" below).

---

## `garmin_personal_api.py`

Access module for the official Garmin Connect Personal API (v1.7.9.2, block P1b). It exchanges the stored key for a token and fetches one calendar day or one date range of one named endpoint. It returns the parsed JSON, interprets nothing and writes no file. Module-level imports: standard library and `garmin_personal_key`; `requests`, `garmin_config` and `garmin_redact` only inside the functions.

Flow: `POST <BASE_URL><TOKEN_PATH>` with `Authorization: ApiKey <key>` returns the token (a JWT); `GET <BASE_URL><path>` with `Authorization: Bearer <token>` returns JSON.

| Rule | Detail |
|---|---|
| `connect()` is mandatory | No auto-connect. It surfaces a bad key before the first day: HTTP 401 and 404 on the token exchange end the run early and loudly (`PersonalKeyError`) — the documented exception to "no hard stop in background pipelines" |
| Token | Exchanged per run, renewed after `TOKEN_RENEW_SECONDS` (it is valid for 24 h, there is no refresh token); a 401 on a data call renews it once and repeats the call |
| Pace and budget | At least `REQUEST_DELAY_SECONDS` between the start of two requests (token requests and the repeat after a 401 included). HTTP 429 stops the run. `max_calls` counts every HTTP request, the token exchange included |
| Latching | After a stop error (`PersonalStopError` and subclasses) every further `fetch_day`, `fetch_range` or `connect()` raises the same error again without a request. The continue cases (`PersonalRequestError`, `PersonalTruncatedError`) do not latch |
| Secrets | Key and token are registered with `garmin_redact` (label `PERSONAL_API_TOKEN` for the token). Error texts are fixed text: never the key, the token, a key id, a URL, a response body or the message of a foreign exception. A foreign exception from sending is wrapped outside its `except` block, so the new error has no `__cause__` and no `__context__`. Log lines name only the endpoint and the status code |
| Thread safety | A `PersonalApi` instance is not thread-safe: one thread per instance. `BASE_URL` is a constant, not a parameter; tests hand in a fake session |

Constants: `BASE_URL` (`https://personal.connectapi.garmin.com`), `TOKEN_PATH`, `REQUEST_DELAY_SECONDS` (1.0), `TIMEOUT_SECONDS` (30), `TOKEN_RENEW_SECONDS` (23 h), `TOKEN_REDACT_LABEL`, `MIN_TOKEN_LENGTH` (8), `ENDPOINTS`.

`ENDPOINTS` holds the verified endpoints only (path and query confirmed by the probe of 2026-12-01/02). Style `day`: one calendar day per request; style `range`: a date range per request (a single day is start == end); `max_days`: the longest range per request, measured (start and end included), `None` = not measured, no check.

| Name | Style | `max_days` |
|---|---|---|
| `sleep_day`, `heartrate_day`, `hrv_day`, `spo2_day` | day | — |
| `dailysummaries_v2` | range | 366 |
| `sleep_summaries` | range | 32 |
| `body_battery` | range | 31 |
| `steps_daily`, `stress_daily` | range | 28 |
| `hrv_daily_range` | range | 367 |
| `maxmet_daily` | range | None |
| `activities_search` | range (query `start` 0, `limit` 100) | None |

| Exception | Meaning |
|---|---|
| `PersonalApiError` | Base of all; `.status` is the HTTP status or `None` |
| `PersonalStopError` | Base of the stop cases (the run must end; latches) |
| `PersonalKeyError` | No key stored, key unreadable or too short to mask, or rejected (401 or 404 on the token exchange) |
| `PersonalRateLimited` | HTTP 429 |
| `PersonalAuthError` | HTTP 401 on a data call, also after one token renewal |
| `PersonalBudgetExhausted` | `max_calls` reached |
| `PersonalRequestError` | Continue case: network, timeout, another HTTP error, an answer that is not JSON, an unusable token |
| `PersonalTruncatedError` | Continue case: `activities_search` returned exactly `limit` entries, so it may be cut off (loud instead of silent) |

| Function / method | Purpose |
|---|---|
| `PersonalApi(key=None, session=None, clock=None, sleep=None, max_calls=None)` | One run's connection. The key comes from `garmin_personal_key` unless handed in; `calls_made` counts every HTTP request. `key`, `session`, `clock` and `sleep` can be handed in (tests do) |
| `PersonalApi.connect()` | Exchanges the key for the token; mandatory before the first fetch |
| `PersonalApi.fetch_day(name, day)` | One calendar day of the endpoint `name` (range endpoints are called with start == end). Returns `(status, parsed JSON)`, or `(status, None)` for HTTP 204 or an empty body. A name that is unknown, a `day` that is not a date, or a call before `connect()` is an error |
| `PersonalApi.fetch_range(name, start, end)` | The range `start`..`end` (both included) of a range endpoint; the length is checked against `max_days` before the call (`ValueError`) |
| `PersonalApi.close()` | Closes the session; a failure to close is not an error of the run |
| `test_connection(key=None, session=None, clock=None, sleep=None, today=None)` | For a button or a pre-flight check: a new `PersonalApi`, `connect()`, then `dailysummaries_v2` for yesterday; any 2xx answer counts. Returns `(True, fixed text)` or `(False, text)`; never the key, the token or any content of an answer. The session is always closed |

Callers: `garmin_personal_day` (the fetch), `garmin_personal_orchestrator` (`PersonalApi`, `connect`, the exception classes). `test_connection` has no caller yet (a button of a later block).

---

## `garmin_personal_adapter.py`

Adapter from the answers of the Personal API into the raw day format (v1.7.9.2, block P1c). Pure functions: no file, no network, no logging, no ENV; standard library only. The result has the shape the normalizer, the validator and the summary already read. The argument is never changed: the result is built from a deep copy. A value of the wrong type inside an answer counts as not present — never a crash, never an exception with a value in its text.

| Function | Purpose |
|---|---|
| `build_raw(day, responses)` | The raw day of one calendar day (`day`: a date or a `YYYY-MM-DD` text; `responses`: endpoint name → parsed JSON or `None`; anything else is a `ValueError` with a fixed text). The result starts with `{"date": ...}`; a key is set only when its source has the expected type |
| `device_ids(responses)` | The device ids the answers name, as text, unique and sorted numerically: `bodyBattery.activityEvents[*].deviceId` of every entry of `dailysummaries_v2` and `sleepNeed.deviceId` / `nextSleepNeed.deviceId` of `sleep_day`. Only an int above 0 counts. A partial source: there are no device names in these answers, and the device table is not decided here |

Taken over (key of the raw day ← source): `sleep` ← `sleep_day`, wrapped as `{"dailySleepDTO": <answer>}`; `heart_rates` ← `heartrate_day`; `hrv` ← `hrv_day`; `spo2` ← `spo2_day`; `body_battery` ← `body_battery`; `activities` ← `activities_search`; `max_metrics` ← `maxmet_daily` (all unchanged); `user_summary`, `stats` and `stress` ← the entry of `dailysummaries_v2` whose `calendarDate` is the day, through the tables `MAPPING` (numbers, the one place that holds the names of the numbers; a value counts only when it is a finite int or float, not a bool) and `TEXT_MAPPING` (texts, v1.7.9.7, P6.10b). The three numbers of `_FOLLOWERS` (`user_summary.bodyBatteryHighestValue`, `bodyBatteryLowestValue` and `bodyBatteryMostRecentValue`) and the texts count only next to another number of their section: an entry that holds only them sets nothing, because the day would otherwise become a day with data and change its quality label. `stats` is a copy of `user_summary`.

| `MAPPING` target | Source path inside the entry |
|---|---|
| `user_summary.totalSteps` / `dailyStepGoal` | `movement.steps.value` / `movement.steps.goal` |
| `user_summary.totalKilocalories` / `activeKilocalories` | `calories.burnedTotal` / `calories.burnedActive` |
| `user_summary.moderateIntensityMinutes` / `vigorousIntensityMinutes` | `intensityMinutes.moderate` / `intensityMinutes.vigorous` |
| `user_summary.restingHeartRate` | `heartRate.restingValue` |
| `user_summary.bodyBatteryHighestValue` / `bodyBatteryLowestValue` / `bodyBatteryMostRecentValue` (followers, v1.7.9.7) | `bodyBattery.maxValue` / `bodyBattery.minValue` / `bodyBattery.latestValue` |
| `stress.averageStressLevel` / `maxStressLevel` | `stress.avgLevel` / `stress.maxLevel` |

| `TEXT_MAPPING` target (v1.7.9.7) | Source path inside the entry |
|---|---|
| `user_summary.bodyBatteryDynamicFeedbackEvent.bodyBatteryLevel` | `bodyBattery.dynamicFeedbackEvent.bodyBatteryLevel` |
| `user_summary.endOfDayBodyBatteryDynamicFeedbackEvent.bodyBatteryLevel` | `bodyBattery.endOfDayDynamicFeedbackEvent.bodyBatteryLevel` |
| `user_summary.stressQualifier` | `stress.qualifier` |

A text counts only when it is a string of at most 32 characters made of letters and underscores; it is stored in capitals (`_text`, `_put`, `_mapped_texts`). Any other value is dropped without a trace.

Known differences (measured by the maintainer on 2026-12-04 on 19 days, counts only): not set at all are `respiration`, `steps`, the stress and step curves, `training_status`, `training_readiness`, `race_predictions`, and in `user_summary` `floorsAscended`, `totalDistanceMeters`, `minHeartRate` and `maxHeartRate` (floors equal on 7 of 19 days, distance on 17 of 19, min and max heart rate differ). Sleep comes without the movement series but with the highest and lowest respiration; SpO2 has four more names and an hourly list (`monitoringEnvironmentValues`); body battery arrives as pairs `[timestamp, value]`, not triples, and its day values and levels sit in the day entry of `dailysummaries_v2` (`bodyBattery.maxValue`, `minValue`, `latestValue` and the two feedback events), which the tables above take over; the day series (heart rate, HRV, SpO2, body battery) exist only up to an age of 123 days. The quality level of a Personal day is decided by later blocks, not by the adapter.

Callers: `garmin_personal_day.process_day`.

---

## `garmin_personal_day.py`

One day of the Personal run (v1.7.9.3, block P2c-2a): fetches one calendar day, judges it and hands it to the store. The run around it is `garmin_personal_orchestrator.py`, which calls `process_day()` per day. It imports `garmin_config`, `garmin_normalizer`, `garmin_personal_adapter`, `garmin_personal_api`, `garmin_personal_writer` and `garmin_quality`. No validator, no quality log, no lock, no `sys.exit`: it fetches, judges and calls the store.

Constants: `DAY_ENDPOINTS` (the eight endpoints `build_raw` reads: `sleep_day`, `heartrate_day`, `hrv_day`, `spo2_day`, `dailysummaries_v2`, `body_battery`, `activities_search`, `maxmet_daily`; a test holds the list against the adapter) and the outcome words `STORED`, `WRITE_FAILED`, `EMPTY`, `ENDPOINT_FAILED`.

| Function | Purpose |
|---|---|
| `fetch_answers(api, day)` | `(responses, failed)`: one call per endpoint of `DAY_ENDPOINTS`. `PersonalRequestError` and `PersonalTruncatedError` end only that endpoint (its name goes to `failed`, its answer is missing); "no content" (204, an empty body) is an answer (`None`). A stop error of the access module and every other exception leave the function |
| `process_day(api, day, today=None)` | Fetch, build the raw day, normalize (source `"api"`), judge with `garmin_quality.assess_quality`, decide as the collector does. `day`: a `YYYY-MM-DD` text, a real day before `today` (else `ValueError` before any call) |

Decision per label: `"high"` or `"standard"` → `write_day` and outcome `stored` (written, unchanged and kept all count as stored), the day's empty-answer counter starts over; `"write_failed"` if the store refused. `"failed"` with a failed endpoint → `endpoint_failed` (not stored, not counted: a failing endpoint is no answer). `"failed"` without a failed endpoint → `empty`, a clear empty answer, counted with `record_empty_answer`; the line "given up" is logged when the counter reaches `EMPTY_ANSWER_LIMIT`. A counter that could not be written is flagged (`counter_unwritable`).

Result dict of `process_day`: `day`, `outcome`, `label`, `failed_endpoints`, `written` (the word of `write_day`, `None` when it was not called), `counter` (for `empty`), `counter_unwritable`, `given_up`. A stop error (`PersonalStopError`) leaves the function with nothing written and nothing counted.

Known limits (decided 2026-12-05, pinned by tests): the label comes from `assess_quality` only (no validator, so the "more than 3 out_of_range warnings" cap does not exist for this source); a day whose answers hold values only outside the daily summary and the intraday heart rate has the label `failed` and counts as empty; a `write_failed` day is fetched again in every run and not counted; a day stored with failed endpoints is not completed automatically (the silo check or the forced new fetch will).

Callers: `garmin_personal_orchestrator`.

---

## `garmin_personal_run.py`

The choice of days for the Personal run (v1.7.9.3, block P2c-1; the argument `end` since P2c-2b-1). One pure function: it reads nothing, writes nothing, fetches nothing and logs nothing. It needs `garmin_quality` (`should_catch_up`) and through it `garmin_config`; no network, no key.

Constant: `MAX_SPAN_DAYS` (36500, about 100 years: a limit against an absurd start or window).

| Function | Purpose |
|---|---|
| `select_days(today, start, window_days, own, elsewhere, empties, limit, budget, end=None)` | `(days, given_up)`: the ISO days to fetch, newest first (at most `budget` when `budget` > 0; 0 = unlimited), and the number of days skipped only because they are given up. Raises `TypeError` or `ValueError` for an argument that breaks the contract, nothing else |

A day is fetched when none of these holds: (1) the Personal store holds it (`own`); (2) another source holds it (`elsewhere`: raw, bulk) and it is not younger than the window (`day >= today - window_days` counts as younger); (3) its empty-answer counter has reached `limit` (`quality.should_catch_up` with the entry `{"empty_answers": n}`, the same rule as the daily run). A day no source holds is fetched at every age, bound only by the counter. The give-up filter works before the cut to the budget, so a given-up day uses no place of the run. The range ends yesterday, or at `end` (an `end` of today or later is cut back to yesterday; before `start` gives no day).

Contract: `today`, `start`, `end` are `datetime.date` (not a datetime); `window_days` an int from 1 to `MAX_SPAN_DAYS`; `own` and `elsewhere` a set, list or tuple of ISO days (a single text is refused); `empties` `None` or `{ISO day: entry}`; `limit` an int of at least 1; `budget` an int of at least 0. A wrong argument is a loud error: a day that is silently not recognised would be fetched in every run. `own` holds the days the caller accepts as present; today that is every day that has a file.

Callers: `garmin_personal_orchestrator` (step 4).

---

## `garmin_personal_finish.py`

What the Personal run leaves to be done in the archive (v1.7.9.4, block P3c-2b): after a run, the days of the Personal store need a `summary/` file, an entry in the quality log and the mark `entry["personal"]`. The module works on a quality log the caller holds; the pattern is `garmin_collector._apply_aggregates`. It takes no lock, saves no log and touches no file except through the owners: `summary/` through `garmin_writer.rebuild_summary`, entries and marks through `garmin_quality.record_personal_entries` and `record_personal_days`, the store only read (`garmin_personal_writer.load_day`). The caller holds `QUALITY_LOCK` from loading the log until it has saved it.

| Function | Purpose |
|---|---|
| `day_files(folder, prefix)` | The ISO days of the files `prefix<day>.json` in a folder, from the file names only. A folder that does not exist has no day; any other `OSError` of the listing is raised — never read as "no day" (`os.listdir`, not `Path.glob`, which swallows the error) |
| `log_is_usable(qdata, existed)` | May the log be extended and saved? `True` only when `"days"` is a list, `"log unreadable"` is not among the integrity warnings, and the file did not exist before the load (a new archive) or the log has a day or a `first_day`. A log restored from a backup stays closed to this module until another program saves it |
| `apply_personal(qdata, stored, own)` | `(changed, counts)`. `stored`: the days this run stored; `own`: the days the store holds now; both ISO texts (anything else is skipped and counted). Pending = stored days plus own days that lack a `summary/` file or lack an entry and a raw file of the API |

Steps of `apply_personal`: for a pending day without `summary/`, `rebuild_summary` (a failure makes it a failed day); a summary that exists is never made again. For a pending day without an entry and without a raw file of the API, the Personal day is read (readable, a schema this program reads, its own date, a content that gives the label `"high"` or `"standard"`), normalized as `"api"`, judged with `assess_quality` and `assess_quality_fields`, and entered (source `"personal"`). The label comes from the Personal day alone, not from the resolved content (decided P3c, D4). The mark `entry["personal"]` is set for the days of `stored` and the days that just got an entry, minus the failed days. A failed day gets neither entry nor mark and is pending again next run. After that the catch-up (block P4d-1): every other Personal day of `own` that has an entry but no mark (`quality.unmarked_personal_days`) is marked (`quality.catch_up_personal_days`; a day that carries the mark keeps its `last_checked`). `counts`: `summaries`, `entries`, `existing`, `marked`, `caught_up`, `no_entry`, `failed_days`, `skipped`. A log whose `"days"` is not a list is a `TypeError`.

Known limits: a day whose Personal file cannot be used and that has neither a raw file nor a `summary/` stays pending in every run (a warning each time); a mark that an earlier run did not set (a crash before the marks were saved) is made good in a later run or import (`caught_up`, block P4d-1); the `summary/` of a day that came from bulk aggregates is not made again (the Personal values reach it with the later upgrade of Personal days or with `regenerate_summaries`); the test of the Personal day repeats the conditions of `garmin_writer._usable_personal` (a test holds both together).

Callers: `garmin_personal_orchestrator` (step 8), `garmin_import_mirror` (step 5c, `_finish_personal`) and, since v1.7.9.6, `garmin_personal_force` (`finish_days`, which loads and saves the log itself under `QUALITY_LOCK`).

---

## `garmin_personal_orchestrator.py`

The Personal API run (v1.7.9.3, block P2c-2b-2; finish step v1.7.9.4; backup step v1.7.9.5): one run of Build B — which days, connect, the loop, the finish step, the backup, the result and the exit code. A thin orchestrator over the modules above; there is no branch in the collector's `main()`. It has no `sys.exit`, no session log and no `print`: the entry point `garmin_personal_entry.py` (v1.7.9.7, below) wraps it. Since v1.7.9.7 (block P6c-2) a run takes the Personal lock first (below).

Constants: `EXIT_OK` (0), `EXIT_START` (1), `EXIT_STOP` (2), `EXIT_ABORT` (3), `OUTAGE_ABORT_DAYS` (3).

| Function | Purpose |
|---|---|
| `run_personal(stop_event=None)` | One run. `stop_event` is a `threading.Event` or anything with `is_set()`, or `None`. Never raises an `Exception`: every failure ends in the result (`exit_code`, `stop_reason`, `message`). An `is_set()` that itself raises leaves the function after the connection is closed and the finish step has run (the one exception: in the backup step it counts as a failure of the backup) |

Steps: (1) check the configuration before any call (exit 1): `GARMIN_MAX_DAYS_PER_SESSION` below 0, `GARMIN_SYNC_DATES` set (not supported in Build B: refused, not ignored), `GARMIN_SYNC_MODE` unknown, a `stop_event` without `is_set()`; (2) first day: the quality log is loaded for a moment and `quality._set_first_day` works it out in memory, never saved, with the entries of source `"personal"` left out (decision E10); (3) `garmin_sync.resolve_date_range`; (4) `garmin_personal_run.select_days` (window `PERSONAL_WINDOW_DAYS` (130) and limit `EMPTY_ANSWER_LIMIT` from `garmin_config`; `own` = the store's days listed with `day_files`, `elsewhere` = the days with a raw file in `raw/` or in `bulk/raw`, `empties` = the store's counters; the budget is `GARMIN_MAX_DAYS_PER_SESSION`); (5) no day: a message and exit 0 without a connect, the finish step still runs; (6) `PersonalApi(max_calls=...)` and `connect()` (a stop error is exit 2, any other failure exit 3); (7) the loop: `stop_event` checked before each day (a stop by the user is exit 0), `process_day` per day, a stop error ends the run (exit 2, `stop_reason` `key`, `rate_limit`, `auth` or `budget`), any other exception of a day is counted and the run goes on, three days in a row without a usable answer end the run (exit 3, `outage` or `errors`); (8) always at the end, also after a stop or a `KeyboardInterrupt`: `api.close()`, then the finish step (`garmin_personal_finish`), with the log loaded once and saved once under `QUALITY_LOCK`, only if an entry was made or a mark set, and only if the log is demonstrably readable (decision E8); (9) last of all, the backup of the Personal store (`garmin_backup_personal.backup_all`) on every end of the run except a start error; a backup that is not `ok` is one warning and the field `backup`, the exit code does not change.

Lock (v1.7.9.7, block P6c-2): after the check of the configuration (which creates nothing) `run_personal()` calls `garmin_personal_lock.try_lock(garmin_personal_writer.lock_path())`. A lock that is not `held` ends the run with exit 1 and the stop reason `locked` (another run holds it) or `lock_unavailable` (no lock could be taken for another reason): a fixed text, no `PersonalApi`, nothing read, nothing written, no flags, no waiting. When the lock is held, the run is `_run_locked()` (the earlier body, unchanged) and the lock is released in a `finally`; it covers the loader of the quality log, the connection, the days, the finish step and the backup. `call_budget(day_count)` (public, v1.7.9.7) is the budget of calls for a number of days, used also by the Force-Refetch flow.

Exit codes: 0 the run ended normally (problems on single days included; also a stop by the user and an empty range); 1 the start failed (nothing fetched; also `locked` and `lock_unavailable`); 2 a stop by the key, Garmin or the call budget; 3 the run was aborted (no connection, or three days in a row without a usable answer).

Result keys: `exit_code`, `stop_reason`, `message`, `selected`, `waiting`, `given_up_before`, `processed`, `stored`, `empty`, `endpoint_failed`, `write_failed`, `errors`, `given_up_now`, `counter_unwritable`, `stored_incomplete`, `finish` (the counts of `apply_personal`, or `None`), `finish_saved` (`None`, `True` or `False`), `had_errors`, `had_incomplete`, `backup` (`None` when the step did not run, else `{"ok", "stopped"}`). Nothing in a log line or in the result is a value of a day, the key or a token.

Known limits (decided 2026-12-06): two runs at the same time are kept apart by the lock since v1.7.9.7 (a second process or a second start in the same process ends with exit 1 and `locked`); a persistent partial failure never ends the run by itself; a day that comes back in every run without being stored or counted (`write_failed`, `endpoint_failed`) keeps a place of the day budget each time; a hard abort loses the entries and marks of the run's days (the days stay stored; the silo check makes the marks good); the quality log is read at the start and at the end only; the stops at the call budget, a missing key, 401, 429 and the abort after three days are hard stops in a background run (named as an exception in `GLA_GUIDELINES.md`); after a stop by the user the backup does nothing that is missing.

Callers: `garmin_personal_entry.main()` (the Sync buttons of the app and `scheduler/daily_update.py` in variant B, both since v1.7.9.7); tests.

---

## `garmin_personal_force.py`

The Personal Force-Refetch (v1.7.9.6, blocks P5c-1, P5c-2b and P5e): fetch days again that the Personal store already holds (or holds damaged), compare them with the stored ones, show what would change and write what the user confirmed. Phase 1, `preview()`, reads and writes nothing (no silo file, no counter, no `summary/`, no quality log, no backup): the days are fetched into memory, judged with the steps of the Personal run (`garmin_personal_adapter.build_raw`, the normalizer with source `"api"`, `assess_quality`) and compared with the stored raw day (`garmin_quality.compare_source_fields`, the 14 known fields; a field the Personal API never gives is `None` on both sides and never counts as changed). Phase 2, `commit()`, makes no API call and writes only through the owners (see the owner lines of this reference). Nothing calls the module in the application yet (block P6: key mask and dialog). It imports a fixed set of modules, pinned by `tests/test_static.py` (guard 7f).

| Function | Purpose |
|---|---|
| `preview(api, days, should_stop=None, today=None)` | `{"results", "stop_reason"}`: one entry per day in the order given (a day listed twice is handled once); `stop_reason` is `None`, `"user"`, `"key"`, `"rate_limit"`, `"auth"`, `"budget"` or `"stop"`. `days` must be a list of texts `YYYY-MM-DD` and `today` a `datetime.date` or `None` (a `datetime` is not one); anything else raises `ValueError` once, before the first day and before any call. `should_stop()` is asked before every day. Per day: the day must be a real calendar day before `today` (else the error `invalid_day`, nothing fetched); the stored day is read before any call (an I/O error gives `stored_unreadable`; a schema newer than this program writes gives `stored_newer_schema`: nothing is fetched, because the store never replaces such a file; a damaged file is fetched and compared against an empty base; a missing file is fetched); the 8 endpoints are fetched (a stop error of the access module is not caught: it ends the preview and the day it came on has no entry; any other exception becomes the error `error`, only its type is logged); an endpoint that failed gives `endpoints_failed` (not writable, nothing compared); then the day is built, judged and compared (`quality_before`, `quality_after`, `fields_changed`). `writable` is True only for a day with no error and the label `high` or `standard` |
| `commit(results, confirmed)` | `{"results", "finish"}`. `results` is `preview()["results"]`, `confirmed` the days the user kept (a list, tuple or set of texts). Per confirmed and writable day, in this order: (1) `snapshot_personal()` and `snapshot_summary()`: if one of the three files is `failed`, nothing is written (outcome `no_snapshot`; a file that did not exist is `absent` and allows it); (2) `force_write_day()`: `kept` (a newer schema stands in the store) gives the outcome `kept`, `failed` runs `restore_personal()` and gives `write_failed`, `written` and `unchanged` go on; (3) `rebuild_summary()`: `False` runs `restore_personal()` and, if the summary was copied, `restore_summary()`, outcome `summary_failed`; (4) `reset_empty_answer()`: only now, so that a way back never has to touch the counter (`None` sets `counter_unwritable`). After step 3 nothing is rolled back; an unexpected exception rolls back only if it came before the end of step 3 (outcome `error`). A day that is not confirmed is `rejected`, one confirmed but not writable `not_writable`, one confirmed but not in `results` `not_in_preview`; none of them is touched. Once, before the first write, the quality log is looked at under `QUALITY_LOCK`: a log that `garmin_personal_finish.log_is_usable()` refuses writes no day (`log_not_usable`), because a day written without its mark would keep the MCP cache on the old values for good. After the days `finish_days()` runs once for the days written. A day word is `committed`, `rejected`, `not_writable`, `not_in_preview`, `no_snapshot`, `log_not_usable`, `kept`, `write_failed`, `summary_failed` or `error`; whether the log got its entry and mark is in `finish` (read it) |
| `finish_days(days)` | The part for the quality log, public so that it can be run again. Under `QUALITY_LOCK`: load the log, `garmin_personal_finish.apply_personal(data, days, days)` (the entry of a day that has none, the mark `entry["personal"]` and `last_checked` of every day; an existing entry is never relabelled; no other day is touched), save once if something changed. Returns `{"ran", "days", "saved", "changed", "counts", "reason"}`; `reason` is `None`, `"log_not_usable"`, `"save_failed"` or `"error"` (`saved` is False for these three, `None` if nothing had to be saved), or `"incomplete"` (it saved or had nothing to save, but `counts["no_entry"]` or `counts["failed_days"]` is above 0: a day got no mark, read `counts` and `days`; the three others come first) |

An entry of `results` always has the keys `date` (`""` for an item that is no text), `error` (`None` or `invalid_day`, `stored_unreadable`, `stored_newer_schema`, `endpoints_failed`, `error`), `prior_state` (`ok`, `damaged`, `missing`, `unreadable`, `newer`; `None` if the day was not read), `had_prior_data`, `quality_before`, `quality_after`, `fields_changed`, `failed_endpoints`, `writable`, and `_responses` and `_raw` (the fetched answers and the raw day, only for a writable day; they live in memory and are never logged). The words are the constants `ERR_*` (preview), `OUT_*` (a commit day) and `FIN_*` (the reasons of `finish_days`); a caller compares with these.

Contract for the caller: `QUALITY_LOCK` must not be held when `commit()` or `finish_days()` is called (it is a plain lock, not re-entrant). Both take it themselves, `commit()` only around the look at the log and around `finish_days()`, not around the days (a second writer of a Personal day is kept out by the Personal lock, which `commit()` takes itself since v1.7.9.7: with a lock that is not held every day of the commit gets the outcome `locked` and `finish["reason"]` is `locked` or `lock_unavailable`). If `finish_days()` did not save, the days stay written and the caller runs `finish_days(out["finish"]["days"])` again: it touches no silo file and no safety copy (a second commit of a day would overwrite the copies with the new state).

Known limits: a stored day is compared in the raw form (the source file is read only for its state and schema); the label of an existing quality-log entry is not looked at and never relabelled (the preview shows `quality_before` and `quality_after` of the days themselves); a `should_stop()` that raises leaves `preview()` with the exception; a preview takes no lock and can run beside a Personal run (only the commit takes the lock), two sessions of the flow at the same time are kept apart by `garmin_personal_force_run`, not by this module; a day without an earlier file has no way back, and if a write breaks half way a half day can stay; a day that had only one of its two files is put back in that file only; a second commit of the same day overwrites the safety copies of the first, also when it is then refused with `no_snapshot` (both copies are made before that check), so a way back exists only to the state before the last commit; `garmin_writer.restore_day_files` logs a line with a path and an error text when it fails (older code); the log line "check the day by hand" of the way back also stands when nothing was written; a summary that did not exist before is not removed by the way back. Nothing in a log line or an entry (but `_responses` and `_raw`) is a value of a day, the key or a token.

Callers: `garmin_personal_force_run` (v1.7.9.7, below), which the Force-Refetch of variant B in the app runs; tests.

---

## `garmin_personal_writer.py`

Sole write authority for the Personal store `garmin_data/personal/raw/`, `garmin_data/personal/source/` and the counter file `garmin_data/personal/personal_empty_answers.json` (v1.7.9.3, blocks P2a and P2c-1; the takeover functions v1.7.9.5, block P4b). The Personal API has a store of its own, apart from `raw/`, `source/`, `summary/` and `bulk/`. It imports only the standard library, `atomic_io` and `garmin_density` (both leaf nodes in `garmin/`, the only project folder on the `sys.path` of the collector subprocess); `garmin_config` only inside the functions. It builds no raw day, fetches nothing, writes no `summary/` file, marks nothing in the quality log and has no reader for the consumers. It takes neither a key nor a token. Messages go to the standard logging, never with a value of a day. No function raises; there is no lock — one Personal run at a time is the only caller.

| File | Content |
|---|---|
| `personal/source/garmin_personal_source_YYYY-MM-DD.json` | The answers as they came (endpoint name → parsed JSON), in the key `responses` |
| `personal/raw/garmin_personal_YYYY-MM-DD.json` | The raw day built from them (`garmin_personal_adapter.build_raw`), in the key `raw` |
| `personal/personal_empty_answers.json` | The counters: `{"schema_version": 1, "days": {"YYYY-MM-DD": {"empty_answers": n}}}` in the root of the store (not in `raw/` or `source/`, so the day lists never see it). The entry has the shape of the quality log, so `quality.should_catch_up` decides "give up" with one rule |

Both day files have a head: `date`, `schema_version`, `generated_by`, `origin` (`"personal_api"`), `fetched_at` (local time, to the second).

Constants: `PERSONAL_SCHEMA_VERSION` (1), `EMPTY_SCHEMA_VERSION` (1, of the counter file, independent of the day files), `GENERATED_BY` (`"garmin_personal_writer"`), `ORIGIN` (`"personal_api"`), and the answer words `WRITTEN`, `UNCHANGED`, `KEPT`, `FAILED`.

| Function | Purpose |
|---|---|
| `write_day(date_str, responses, raw, fetched_at=None, force=False)` | `"written"`, `"unchanged"`, `"kept"` or `"failed"`. A day that cannot be written as it is is refused before anything is written (a date that is no calendar day in ASCII digits, answers that are no dict or hold no value, a raw day without a value besides its date or with another date, a value that is no valid JSON). A file that cannot be read for an I/O reason stops the day; a damaged file counts as missing. A file of a newer schema is never replaced (`kept`). `source/` is replaced only by answers with no fewer values than the stored ones (`garmin_density.value_count`); fewer → `kept`, `raw/` untouched; the same content → nothing written. `raw/` follows `source/` (also when the answers are unchanged but the stored raw day is missing or differs). `source/` is written first, then `raw/`; a failure of the second leaves the first and answers `failed`. `force` (v1.7.9.6, block P5a): `True` lets the answers replace the stored day also when they hold fewer values; every other rule stays (a newer schema is kept, a file that cannot be read stops the day, no day without a value); a value that is no bool is refused (`failed`); only `force_write_day()` passes it |
| `load_day(date_str)`, `load_source(date_str)` | `(state, doc)` with state `missing`, `damaged`, `unreadable` or `ok` |
| `list_days()`, `list_source_days()` | The dates in `personal/raw` and `personal/source` (file names only, nothing is read; a listing error reads as no day — callers that must not do this list with `garmin_personal_finish.day_files`) |
| `load_empty_answers()` | `{date: {"empty_answers": n}}`, entries as the quality log has them |
| `record_empty_answer(date_str)` | The counter of the day plus 1, written; `None` when it was not written |
| `reset_empty_answer(date_str)` | `True` (the entry was removed), `False` (nothing to remove), `None` (not written) |
| `import_day_file(which, date_str, data, force=False)` | Takes over a day file of another archive (a backup copy, a mirror container) from its bytes; `which` is `"raw"` or `"source"`. The head must be right (day, origin, version) or it is `failed`; a newer schema is `kept`; then the stored file decides with the rule of `write_day`; with as many values and another content, a copy whose `fetched_at` is older than the stored file's is `kept` (a restore must not turn a later fetch back). The bytes are written as they came, nothing else is touched (no counter, no mark, no `summary/` file) |
| `import_empty_answers(data)` | Takes over the counter file of another archive: the bytes must be a JSON object with a whole `schema_version` of at least 1 and a `days` object; a newer schema is `kept`; a missing or damaged local file, or one without a valid counter, is replaced; otherwise the same content is `unchanged` and anything else `kept` — the local counters win, nothing is merged |
| `describe_container_path(rel_path)` | What a path inside a mirror container is, from its name alone: `("raw", date)`, `("source", date)`, `("counter",)` or `None` (paths use forward slashes) |
| `check_store()` | v1.7.9.5 (block P4d-2). What is wrong in the store: `{"damaged", "unreadable", "newer", "head"}` (each `{"raw": [day], "source": [day]}`, sorted ISO days from the file names), `"counter"` (`missing`, `ok`, `damaged`, `unreadable`, `newer` or `unsupported`) and `"failed"`. Reads every day file once, writes nothing, takes no lock and never raises; the values of a day are not judged. A folder that does not exist has no day; a folder that cannot be listed (a file in its place, no permission) is a failed check (`failed` True), never an empty store: `check_store()` lists with `_list_strict` (block P4g), while `list_days()` stays lenient. The Archive tab shows the findings as the lines #10 to #12 of the silo check (report only) |
| `day_file_path(which, date_str)` | v1.7.9.6 (block P5b). The path of a stored day file (`"raw"` or `"source"`), or `None` for a date that is no calendar day or a `which` that is neither (so a text such as `../x` never becomes a path). Nothing is read, listed or created; for the snapshot of the Personal Force-Refetch, writing stays here |
| `force_write_day(date_str, responses, raw, fetched_at=None)` | v1.7.9.6 (block P5a). `write_day(..., force=True)`: a forced new fetch of a day replaces the stored day also with fewer values. Same answers as `write_day`, never raises. Only the Personal Force-Refetch modules may name it (`tests/test_static.py`, guard 7d) |
| `lock_path()` | v1.7.9.7 (block P6c-2). The path of the lock file, `personal/personal_run.lock` (the name from `garmin_config.PERSONAL_LOCK_FILE_NAME`). It creates `personal/` (the writer owns the folder; an `OSError` is swallowed, because `try_lock` reports a missing folder as `unavailable`) and returns the path. One place for both callers (the run and the commit); the writer does not know the lock module |
| `restore_personal_day_file(which, date_str, data)` | v1.7.9.6 (block P5a). `import_day_file(..., force=True)`: puts a snapshot of a day file back, also when it is smaller or older than the stored file (the way back of a Force-Refetch). The head and the content of the bytes must be right, a newer schema is kept, a stored file that cannot be read stops it. Same answers as `import_day_file`, never raises. Only the Personal Force-Refetch modules may name it (guard 7d) |

Counter file rules: a missing file means every counter 0; a damaged file means 0 with a message, and the next `record_empty_answer` replaces it (all counters are lost, given-up days are fetched again within the run's budget); an unreadable file (an I/O error) is never written and `record`/`reset` return `None`; a file of a newer schema, or with a `schema_version` that is no whole number, is read best effort and never written (maintainer decision 2026-12-05: unlike the day files, whose non-whole version is replaced, the counter file is never replaced when its version is unknown). A caller that gets `None` must say so loudly, otherwise the same day is tried in every run. The module may not import `garmin_quality` (static guard), so the rule "an invalid value counts 0" is kept once more here; a table test holds it equal to `quality.empty_answer_count`. Every file is written through `atomic_io` (soft fsync, tried again when the file is locked).

Callers: `garmin_personal_day` (`write_day`, the counter), `garmin_personal_finish` (`load_day`), `garmin_personal_orchestrator` (`load_empty_answers`; the days of the store it lists with `garmin_personal_finish.day_files`), `garmin_import_mirror` (`import_day_file`, `import_empty_answers`, `describe_container_path`, `list_days`, `list_source_days`), `garmin_writer` (`load_day`, in `_usable_personal`). Since v1.7.9.5 also `panel_archive` (`check_store`, in `_personal_store_lines`); since v1.7.9.6 also `garmin_force_refetch` (`day_file_path`, `restore_personal_day_file`) and `garmin_personal_force` (`force_write_day`, `load_day`, `load_source`, `reset_empty_answer`).

---

## `garmin_personal_lock.py`

The lock against two runs at the same time that write the Personal store (v1.7.9.7, block P6c-1; connected in P6c-2). A leaf: standard library only (`msvcrt` is imported inside the function), no import of `garmin_config`; the caller passes the path.

`try_lock(path) -> PersonalLock`. The lock object has a state: `"held"` (this process holds the lock; `release()` or the end of the process frees it), `"busy"` (another handle holds it: another run, in this process or in another one), `"unavailable"` (no lock could be taken for another reason: the folder is missing, no access, not Windows, no `msvcrt`, or a path with an embedded NUL character; a permanent condition, not a wait), `"released"`. `bool(lock)` is true only for `"held"`; a caller reads `if not lock:` and then `lock.state` for the message.

How it works: the file is opened (created if missing; empty, never written) and one byte far behind the end of the empty file is locked with `msvcrt.locking(LK_NBLCK)`, so nothing that reads or copies the file touches the locked range. The system frees a byte lock when the handle is closed or the process ends, also when it is killed: there is no process number in the file and no stale lock to take over. A second handle in the same process is refused like another process. The file is never deleted; while held it cannot be deleted or renamed. No waiting: a busy lock returns at once. Windows only (on any other system the state is `"unavailable"`). Never raises for the system (every `OSError` becomes `busy` or `unavailable`); only a wrong argument type is a `ValueError` with a fixed text.

Callers: `garmin_personal_orchestrator.run_personal()` and `garmin_personal_force.commit()`; the path comes from `garmin_personal_writer.lock_path()`. Tests: `test_personal_lock.py`, guard 7g in `test_static.py`.

---

## `garmin_personal_entry.py`

The entry point of a Personal run (v1.7.9.7, block P6e-1; the flags P6e-3a): the script the app starts for a run of variant B (like `garmin_collector.py` for variant A) and that `scheduler/daily_update.py` calls in its own process. It does what `run_personal()` does not do: console logging with the masking of secrets (`RedactFilter` on every handler), the session log file, the exit code and two flags.

`main(stop_event=None) -> dict`. Steps: logging as in the collector; `garmin_session_log.start(cfg.LOG_RECENT_DIR, cfg.LOG_FAIL_DIR, cfg.GARMIN_SESSION_LOG_PREFIX)` (a session log that cannot be made ends the run with exit 1 before anything is fetched); `run_personal(stop_event)`; in every case, also after a `KeyboardInterrupt`, the session log is closed and copied to `log/fail/` when the run ended with an exit code other than 0, with errors or with incomplete days. `main()` returns normally when the exit code is 0 and raises `SystemExit(exit_code)` otherwise (1 the start failed, also `locked`; 2 a stop by the key, Garmin or the budget; 3 an abort). On the normal return it hands back `{"had_errors": bool, "had_incomplete": bool}` and nothing else (no text and no count), the only way for a caller in the same process to see them. No check of the variant here: the callers decide.

Callers: `app/outputs/sync.py` (`_run_personal_sync` and the daily sync chain of the app, as a script call like the collector) and `scheduler/daily_update.py` (`_run_personal_sync`, in this process). Tests: `test_personal_entry.py`.

---

## `garmin_session_log.py`

The session log file of one run (v1.7.9.7, block P6e-1). A leaf for the entry point and the flow of the Force-Refetch: one log file per run in `log/recent/`, a copy in `log/fail/` after a run with errors or incomplete days, the old files of the same prefix removed. The folders, the prefix and the number of files to keep come from the caller; the module reads no setting and imports no project module.

`start(log_dir, fail_dir, prefix) -> SessionLog` (raises `OSError` when the folders or the file fail). `SessionLog.close(had_errors=False, had_incomplete=False, keep=30)` closes the file, copies it to `log/fail/` when the run was not clean and removes older files of the prefix beyond `keep` (this run's file counts as one of them); it never raises: each failing step is one warning line with the type of the exception. The name is `<prefix>_<YYYY-MM-DD>_<HHMMSS>.log`.

Callers: `garmin_personal_entry` (prefix `GARMIN_SESSION_LOG_PREFIX`) and `garmin_personal_force_run` (prefix `personal_force`). Tests: `test_session_log.py`.

---

## `garmin_personal_force_run.py`

The flow of the Personal Force-Refetch (v1.7.9.7, block P6f-1): the part between the library (`garmin_personal_force`: `preview()` and `commit()`, which know no access and no log) and the dialogs of the app. It does the access, the session log, the lines for the progress dialog, the stop and the fixed texts. No Qt and no thread: it is synchronous; the app runs `run_preview()` in a thread and `run_commit()` in the GUI thread.

| Function | Purpose |
|---|---|
| `run_preview(days, should_stop=None, on_line=None, today=None)` | `{"ok", "results", "stop_reason", "message"}`. Opens one session (session log with the prefix `personal_force`, a handler on the root logger that hands every line to `on_line`, the access through `PersonalApi`), calls `garmin_personal_force.preview()` and closes the access. `ok` is false for a failure of the access or the log; a stop by the user, the key, Garmin or the budget returns the days fetched so far |
| `run_commit(results, confirmed, on_line=None)` | `{"ok", "results", "finish", "lines", "message"}`. Calls `garmin_personal_force.commit()` under its own session log; the `ok` rules: failing outcomes (`no_snapshot`, `log_not_usable`, `locked`, `write_failed`, `summary_failed`, `error`) and failing finish reasons make `ok` false, `incomplete` stays `ok` with a warning; days the user confirmed but that were not written are named in the message |

Stop words: `STOP_USER`, `STOP_CONNECT`, `STOP_LOG`, `STOP_BUSY` (another step of the flow runs: one session at a time, taken without waiting), `STOP_ERROR`. The caller sets the data folder first (`app/archive_env.apply_base_dir`), because the module reads `garmin_config` when it is called. A text in a log line or a message holds fixed words or the type of an exception, never a value of a day, the key or a token; the lines of the libraries below it are unchanged and go to the session log (older code logs `{e}` in places).

Callers: `app/outputs/force_refetch_personal.py`. Tests: `test_personal_force_run.py`, `test_force_refetch_personal.py`, guards 7q and 7r in `test_static.py`.

---

## `build_variant.py`

The switch between the two builds (v1.7.9.7, blocks P6a and P6b-1). Lives in `garmin/` on purpose: the collector runs as its own process and finds only the folder of its script on `sys.path`. No imports, no third-party code.

`BUILD_VARIANT` (`"A"` or `"B"`, written by `compiler/select_variant.py`), `VARIANTS`, `REQUIREMENTS_BY_VARIANT` (`{"A": "requirements.txt", "B": "requirements-personal.txt"}`), `is_personal_variant()` (a `ValueError` with a fixed text for any other value, never read as `"A"`) and `a_only_notice(what)`: `None` in variant A, in variant B one fixed sentence (`what` is a fixed word of the caller, never data). `compiler/select_variant.py` (`python compiler/select_variant.py A|B|--check`) rewrites exactly one line of the file, replacing it as a whole; `requirements-personal.txt` is `requirements.txt` with the `garminconnect` line replaced by a comment (a test keeps the two in step).

Readers: `garmin_api.login()` (variant B stops it before `garmin_security`, `garminconnect` and `keyring` are touched), `scheduler/daily_update.py` (step 0 and `_run_garmin_sync`), `app/a_only_guard.py`, `app/panel_settings.py`. Tests: `test_variant.py`.

---

## `garmin_density.py`

A leaf node (v1.7.9.4, block P3a): the measure of "how much content" and the rule "the side with more content wins". Pure functions, standard library only, no file, no log, no state; no argument is changed. Two stores can hold the same day: `raw/` (the old access) and the Personal store. The concept decides per key of the raw day: the higher stage wins, at the same stage the side with more real values wins, and at a real tie `raw/` wins. The rule is held once here; the resolver of the summary (`garmin_writer`) and the readers of the broker (`garmin_health_map`) use it, nobody keeps a second copy. The stages (`high`, `medium`, `low`, `failed`) are worked out by `quality/_assess.assess_quality_fields`; a leaf may not import it, so the caller passes them in.

Two counts, because there are two questions. `value_count` counts every leaf that is not `None` and not `""` (0 and `False` are values): the guard of the Personal writer ("never replace a stored day by one with fewer values"); a text counts as a value there, which is right for a data-loss guard and wrong for "which side holds more content". `real_value_count` counts only measured values: a finite int or float, never a bool, never a text (decided 2026-12-06, "M2"); it compares two sides of the same key and does not judge whether a value is right. A key whose content is only text counts 0 on both sides: a tie, so the old access wins. Known bias, named in the docs: the Personal side has other names and shapes at some keys (SpO2 has more names, body battery has pairs instead of triplets), so the count favours one side there; a caller can switch the stage off for a key (`density_only`). Both counts go through a nested dict, list or tuple; a cycle or a nesting deeper than the interpreter allows is a `RecursionError` (the arguments are parsed JSON).

Constant: `STAGE_RANK` (`{"high": 3, "medium": 2, "low": 1, "failed": 0}`).

| Function | Purpose |
|---|---|
| `stage_rank(label)` | The order of a stage label; `None` for no or an unknown label (also a non-text) |
| `is_empty(value)` | `None`, `""`, `[]` and `{}` are empty; 0 and `False` are values |
| `value_count(node)` | See above (the guard of the writer) |
| `real_value_count(node)` | See above (the measure of the comparison) |
| `richer(first, second, first_stage=None, second_stage=None)` | `True` only when `second` wins: a strictly higher stage (only when both stages are known and differ), otherwise strictly more real values. Every other case, a tie included, is `False`: `first` wins. The caller puts the old access (`raw/`) first |
| `merge_sides(first, second, first_stages=None, second_stages=None, density_only=())` | `(merged dict, winners dict)` from two raw days; `winners` is `{key: "first" or "second"}`. Per key: `"date"` is never decided (first's); a key only one side holds with content comes from that side; a key both sides hold empty keeps first's value (second's if first has no such key), so no key is lost; a key both hold with content is decided by `richer()` with the stages of that key, unless the key is in `density_only` (then only the real values count). The result holds the very objects of the inputs. Wrong arguments are a `TypeError` with a fixed text |

Callers: `garmin_personal_writer` (`value_count`), `garmin_writer` (`merge_sides`, in `_merge_personal`), `maps/garmin_health_map` (`real_value_count`, `richer`).

---

## `garmin_backup_personal.py`

Sole Owner of `garmin_data/backup/personal/` (v1.7.9.5, block P4a). It reads the Personal store (read only, files owned by `garmin_personal_writer`) and writes only to the backup. It imports `garmin_config` (lazily), `garmin_backup_common` and `atomic_io`; no pipeline module, no quality log, no key or key store. Everything is non-fatal: an error ends in the returned numbers (and `ok` false) and the log; nothing raises (the one exception is the `ValueError` of `read_day_copy` for an unknown part, a mistake of the caller). Messages carry no value of a day.

| Folder | What | Scheme |
|---|---|---|
| `backup/personal/raw/` | `personal/raw/garmin_personal_<date>.json` | month folder → `personal_raw_backup_YYYY-MM.zip` (the shared flow of `garmin_backup_common`); a changed day (a fuller day, a newer schema) replaces its copy |
| `backup/personal/source/` | `personal/source/garmin_personal_source_<date>.json` | the same, `personal_source_backup_YYYY-MM.zip` |
| `backup/personal/personal_empty_answers.json` | the counter file | one single copy, replaced when its content changed. Replaced only by a file that is a JSON object with a whole-number `schema_version` (no bool); a damaged file leaves the copy as it is and is reported; a file of a newer schema is copied byte for byte. One generation only |

The two day kinds look only for names of the form `<prefix><YYYY-MM-DD>.json` (a date glob, not the `*` of the plain kind): a stray file such as `garmin_personal_source_*.json` in `personal/raw/` is not backed up into a month folder of its own.

Constant: `LOG_PREFIX` (`"backup_personal"`).

| Function | Purpose |
|---|---|
| `backup_all(should_stop=None)` | Brings the whole backup up to date: copies the day files that have no backup, refreshes the ones that changed, keeps the copy of the counter file. Looks first and asks `should_stop` only when there is work. Returns `{"raw", "source", "counter", "ok", "stopped"}`: `raw` and `source` hold `copied`, `skipped`, `failed`, `refreshed`, `unreadable`, `errors` (or `{"error": text}` when the part failed); `ok` is false for a failed file, an error, a damaged counter file or a part that raised (a stop is not a failure); after a stop the later parts have no key |
| `backup_counter(should_stop=None)` | The counter file only: `{"copied", "present", "failed", "damaged", "stopped"}` (0 or 1 each, `stopped` a bool); no counter file means all zero |
| `read_day_copy(which, date_str)` | The backup copy of one day file (`"raw"` or `"source"`) as bytes; `None` if there is none or the date is no `YYYY-MM-DD` with ASCII digits |
| `read_counter_copy()` | The backup copy of the counter file; `None` if there is none or it cannot be read |
| `day_kinds()` | The two `BackupKind`s (`"raw"`, `"source"`), built from the paths of `garmin_config` now |

Callers: `garmin_collector._run_personal_backup(where)` (at the sync start, step 3g-2, before the login) and `garmin_personal_orchestrator` (step 9, after the run). The readers `read_day_copy` and `read_counter_copy` have no production caller yet (no silo repair of the Personal store is built: block P4d-3, option C; the readers stay for a later one).

---

## `garmin_container.py`

Sole Owner of `mirror.gla`. No other module reads or writes the container file directly.
All paths from caller — no `garmin_config` import.

| Function | Purpose |
|---|---|
| `lock(source_dir, container_path, password, progress=None)` | Creates/overwrites `mirror.gla` atomically (`atomic_io.write_atomic_stream`, strict `fsync`, five attempts on a lock; v1.7.8.2). Packs the sections quality_log (quality_log.json + device_table.json), raw, summary, context, source and, since v1.7.6.2, bulk and bulk_source and, since v1.7.8, diary and, since v1.7.9.5, personal and personal_source. `progress` (v1.7.6.2) gets a line for the reading ("N files to read", then every 10 % with the real percentage), each section packed and the write; a callback that raises never fails the mirror. Returns `{"files_packed", "errors", "ok"}` |
| `unlock_meta(container_path, password)` | Verifies header HMAC, decrypts quality_log section, extracts quality_log.json by explicit key. Returns `{"ok", "container_meta", "quality_log", "error"}` |
| `fulfill_order(container_path, password, order, progress=None)` | Verifies HMAC, decrypts only ordered sections. Returns `{rel_path: bytes}`. `progress` (v1.7.6.2) gets a line before and after each section it decrypts (a section takes up to a quarter of a minute) |
| `report_progress(progress, text)` | Public since v1.7.6.2 (the import uses it): passes one line to the callback; no callback is a no-op, a callback that raises is logged at debug level |
| `list_files(container_path, section)` | Returns file list from header — no decryption, no password. Returns `list[str]` |
| `is_container(path)` | Checks magic bytes `GLA1`. Fast, no password. Returns `bool` |

**Container format:**

```
magic_bytes      4 bytes   "GLA1"
format_version   1 byte    0x01   (unchanged by the bulk sections: a program that does not know them never asks for them)
salt             16 bytes  PBKDF2 salt (random per lock())
header_hmac      32 bytes  HMAC-SHA256 over header_json with the master key
header_len       4 bytes   big-endian uint32
header_json      N bytes   UTF-8 JSON: container_meta + section_index
[section data]             AES-256-GCM, one blob per section: nonce (12 bytes) + ciphertext
```

Key derivation: PBKDF2-HMAC-SHA256 (600 000 iterations) → master key; HKDF-Expand(master, `gla-{section}`) → section key. Sections: `quality_log`, `raw`, `summary`, `context`, `source`, `bulk`, `bulk_source`, `diary` (v1.7.8: `diary_data/fields.json` and `diary_data/days/diary_YYYY-MM-DD.json` only — no `.tmp`, no `.damaged`, no backup file; the format version stays `0x01`, an older program never asks for the section), `personal` and `personal_source` (v1.7.9.5, see below). `bulk` holds `garmin_data/bulk/raw/**` and `garmin_data/bulk/aggregates/**`, `bulk_source` holds `garmin_data/bulk/source/**` (v1.7.6.2); `_classify_file()` is a fixed mapping — a folder it does not name is silently not mirrored. A container made before v1.7.6.2 has neither section and stays readable (`list_files()` answers `[]`). A section is encrypted whole, so `fulfill_order()` decrypts a whole section per request. Measured on a copy of a real archive (2026-10-23): `lock()` 50 s → 116 s with the bulk store, container 58 → 233 MB, peak memory 3.85 → 4.11 GB (every byte is held as a JSON number while packing).

Personal sections (v1.7.9.5): `personal` holds `garmin_data/personal/raw/**` and the counter file of the Personal run, `garmin_data/personal/personal_empty_answers.json` (exactly that name at the root of the folder, `_PERSONAL_COUNTER_FILE`); `personal_source` holds `garmin_data/personal/source/**`. The packer takes only what the store itself writes (v1.7.9.5, block P4h): in `raw/` a file named exactly `garmin_personal_<YYYY-MM-DD>.json`, in `source/` exactly `garmin_personal_source_<YYYY-MM-DD>.json`, each with a real calendar day (a full match: `2026-02-30` and month 13 are out), no deeper folder, and at the root of `personal/` only the counter file. A stray file is not packed, not counted and not warned about (as for `diary_data`). The rule is a local copy of `garmin_personal_writer.describe_container_path()` (the container imports no Personal module); a test holds both together. The key file of the Personal API (`garmin_data/log/personal_key.enc`) and the backup of the store (`garmin_data/backup/personal/`) are outside these rules and never packed. A container made before has neither section (`list_files()` answers `[]`); the format version stays `0x01`. A file `personal_key.enc` put by hand under `personal/raw/` or `personal/source/` is not packed (audit P4, closed by block P4h).

---

## `garmin_mirror.py`

Sole owner of the mirror operation; delegates the container to `garmin_container`. `run_mirror(source_dir, container_path, password, progress=None)` calls `lock()` (the callback is handed on only when there is one) and returns its result. `panel_archive._do_mirror` logs the progress lines indented in the GUI log.

---

## `garmin_dataformat.json`

Schema for `garmin_validator.py`. Located at `garmin/garmin_dataformat.json`.

**Current version:** `1.1` (unchanged by v1.6.8 — field-only addition, see below;
no re-validation wave needed for already-archived days)

| Field | Type | Required |
|---|---|---|
| `date` | str | ✅ |
| `sleep` | dict | — |
| `stress` | dict | — |
| `body_battery` | dict | — |
| `heart_rates` | dict | — |
| `respiration` | dict | — |
| `spo2` | dict | — |
| `stats` | dict | — |
| `steps` | list | — |
| `user_summary` | dict | — |
| `training_status` | dict | — |
| `training_readiness` | dict | — |
| `hrv` | dict | — |
| `race_predictions` | dict | — (v1.7.6.10: a day holds only the prediction whose `calendarDate` is that day) |
| `max_metrics` | dict | — |
| `activities` | list | — |

**API-Capability-Scan candidate fields (v1.6.8):** 19 fields, all `type: any`,
`required: false`. Keyed by raw method name (not a short label like the 15
above — `CANDIDATE_ENDPOINTS` defines no short-name convention yet).

| Field |
|---|
| `get_body_composition` |
| `get_daily_weigh_ins` |
| `get_blood_pressure` |
| `get_hydration_data` |
| `get_menstrual_calendar_data` |
| `get_pregnancy_summary` |
| `get_lifestyle_logging_data` |
| `get_nutrition_daily_food_log` |
| `get_nutrition_daily_meals` |
| `get_nutrition_daily_settings` |
| `get_calories_daily` |
| `get_floors` |
| `get_intensity_minutes_data` |
| `get_body_battery_events` |
| `get_endurance_score` |
| `get_fitnessage_data` |
| `get_hill_score` |
| `get_lactate_threshold` |
| `get_running_tolerance` |

As of v1.6.8 Session 4, all 19 are broker-reachable in some form. 7 are
interpreted into `summary/` fields (`body_weight`, `calories_resting`,
`hydration_ml`, `endurance_score`, `hill_score`, `fitness_age`,
`blood_pressure` — the last added v1.7.1.14, Issue #7), the remaining 12
are exposed as archived in `raw/` (no value extraction) via `get_raw()`/`list_raw_fields()` — see
"Raw-passthrough fields" below. `get_daily_weigh_ins`'s suspected
duplicate status against `get_body_composition` is now confirmed —
byte-identical on accounts without a smart scale (`sourceType:
"MANUAL"`, confirmed by a real-data report, v1.7.1.14 Issue #9) —
deliberately excluded from `garmin_live_fetch.py::_ENDPOINTS` for that
reason, but its `_RAW_PASSTHROUGH_FIELDS` registration is unaffected and
unchanged.

---

## Data structures

### `quality_log.json`

```json
{
  "first_day": "2021-05-10",
  "devices": [{"name": "...", "id": 0, "first_used": "...", "last_used": "..."}],
  "_checksum": "sha256hex...",
  "days": [
    {
      "date": "2025-11-15",
      "quality": "high",
      "reason": "Quality: high",
      "write": true,
      "source": "api",
      "recheck": false,
      "attempts": 0,
      "last_checked": "2026-03-22",
      "last_attempt": "2026-03-22T14:32:11",
      "device_id": "3952922857",
      "device_name": "fenix 5x",
      "validator_result": "ok",
      "validator_issues": [],
      "validator_schema_version": "1.1",
      "fields": {
        "heart_rates": "high", "stress": "high", "sleep": "high",
        "hrv": "medium", "spo2": "high", "stats": "high", "steps": "high",
        "body_battery": "high", "respiration": "high", "activities": "failed",
        "training_status": "medium", "training_readiness": "failed",
        "race_predictions": "medium", "max_metrics": "failed"
      },
      "backfilled_fields": {
        "steps": "2026-09-26T11:35:23"
      },
      "field_backfill_attempts": {
        "max_metrics": 1
      },
      "bulk": {
        "intraday": "2026-10-17",
        "aggregates": "2026-10-20"
      }
    }
  ]
}
```

`device_source` (v1.7.6.9, optional, not in the example) is present only on entries whose `device_id` was read from the kept export files by the device repair (`"export_fit"`); entries whose `device_id` comes from the account's own data never carry it, and whoever writes a `device_id` replaces or removes it (see `garmin_repair_devices.py`).

`empty_answers` (v1.7.9.0, optional, not in the example) is the give-up counter of the daily run: a whole number ≥ 1, present only on a day Garmin has answered clearly with "nothing" and not yet reset; see "Give-up counter".

`personal` (v1.7.9.3, optional, not in the example) is the mark of a day that is in the Personal store: a dict `{"fetched": date}` set by `record_personal_days()` on an entry of any source, independent of `source`. A day that only the Personal store holds has an entry made by `record_personal_entries()`: `source` `"personal"`, `write` false, `recheck` false.

`bulk.intraday` (v1.7.6) is set only on days whose heart-rate series were written to the bulk store by an import; the value is the import date. `bulk.aggregates` (v1.7.6.1) is the same mark for the daily values of the export in `bulk/aggregates`. Both are independent of `source`. A day that exists only in the export has an entry made at the end of the import: `source` `bulk`, `write` false (there is no `raw/` file), label and fields from the day's values; a day with too little data has an entry `failed` (`source` `bulk`, `write` false) so that the Fill and Repair timers try the API.

### Summary JSON (`summary/garmin_YYYY-MM-DD.json`)

| Field | Description |
|---|---|
| `date` | ISO date string |
| `generated_by` | Always `"garmin_normalizer.py"` |
| `schema_version` | Number of the summary schema (`CURRENT_SCHEMA_VERSION`); 5 since v1.7.6.6 |
| `sleep` | Duration, stages, score, SpO2, HRV, sleep_score_feedback, sleep_score_qualifier |
| `heartrate` | Resting, max, min, average BPM |
| `stress` | Stress average/max, Body Battery max/min/end (the Body Battery values from the day aggregates when the day has no series, see `summarize()`) |
| `day` | Steps, calories (active/total/resting), intensity minutes, distance |
| `body_composition` | Body weight in grams, raw from `get_body_composition` (v1.6.8 capability-scan pilot, unit unverified against real scale data) |
| `hydration` | Fluid intake in ml, raw from `get_hydration_data` (v1.6.8 Session 4) |
| `training` | Readiness (`readiness_score`, `readiness_level`, `readiness_feedback`), training status as text (`training_status`) and as number (`training_status_code`), `training_load_7d`, `vo2max`, `endurance_score`, `hill_score`, `fitness_age` (v1.6.8 Session 4; filled from the shapes of the API day since v1.7.6.6, see below) |
| `alerts` | `hr_alert_count`, `breathing_disruption`, `acwr_status`, `body_battery_level`, `body_battery_level_end_of_day`, `stress_qualifier` (v1.7.6.6, schema 5) |
| `activities` | List of activity objects |

Resolved summary (v1.7.6.1): for a day with an aggregates file in the bulk store the file is not `summarize()` of the API data alone but of the day resolved from the API data and the export's values (see `garmin_writer.py`). The structure above is the same; only where a value comes from differs. Known differences between the two sources for the same value (measured on a real archive): floors climbed are the API's value rounded; the sleep duration differs by up to 46 s on about 5 % of the days (the stages are equal); minimum/maximum heart rate and the stress block of the day are defined differently by the export on about 350 days that have an API series. Where both exist the API value is used. Since v1.7.6.3 (F-11) a field the API lacks or holds as `null` is filled from the export, also inside a section the API delivered: for old days the minimum/maximum heart rate (from the export's `user_summary`), the stress average (`averageStressLevel`) and fields such as the active calories now reach `summary/`; a value the API has is never replaced. `activities` is not filled from the export: its list carries the duration in milliseconds and the distance in centimetres, `summarize()` reads seconds and metres, and the activity lists in summaries made by the earlier import show duration and distance in those wrong units.

Schema 5 (v1.7.6.6): `summarize()` reads the shapes of the API day for `training`: `training_readiness` and `max_metrics` are lists of objects and the training status sits under `mostRecentTrainingStatus.latestTrainingStatusData.<device id>`; the older dict forms and keys stay valid (the export's values hold the readiness as a dict). Where several entries compete (the readiness entries of a day, the device entries of the training status, the elements of `max_metrics`) the one with the latest `timestamp` wins, whatever the order of the list (`max_metrics`: the newest `generic.calendarDate`, the first on a tie); an entry with a readable time beats one without, and at equal time the smaller canonical JSON text wins. `training.training_status` is the text for the number in `trainingStatus` (0 `NO_STATUS`, 1 `DETRAINING`, 3 `OVERREACHING`, 4 `MAINTAINING`, 5 `RECOVERY`, 7 `PRODUCTIVE`); the table is the one observed in the API data of the archive, where the number and the first word of `trainingStatusFeedbackPhrase` agree (origin class A), not taken from a Garmin document. `training_status_code` is the number as delivered; a number outside the table has no text and keeps its code. `training_status_code` is a field of the summary only, the broker has no field for it. `training_load_7d`, `endurance_score` and `hill_score` stay empty unless the older dict form or the capability endpoints supply them. `alerts`: `hr_alert_count` (a whole number; on the measured archive the field exists only on days with an alert), `breathing_disruption` (`sleep.dailySleepDTO.breathingDisruptionSeverity`), `acwr_status` (`acuteTrainingLoadDTO.acwrStatus` of the same device entry as the training status), `body_battery_level` and `body_battery_level_end_of_day` (`bodyBatteryLevel` of `bodyBatteryDynamicFeedbackEvent` and `endOfDayBodyBatteryDynamicFeedbackEvent`) and `stress_qualifier`; `user_summary` first, `stats` second. Texts are passed on as delivered (`NONE` and `UNKNOWN` are values), a value of another type is `None`. The two body battery levels follow the body battery value at the time of the event, the first in the evening and the end-of-day event later, near bedtime; observed on one archive, not a Garmin definition. The Garmin export carries none of these fields, so a day without an API day has `alerts` with all fields `None`.

---

## `garmin_live_fetch.py`

Worker — sole write authority over `garmin_data/live/live.json` (v1.6.5). Depends on `garmin_api` (reuses `login()` / `api_call()` — no second auth path; it registers its own stop event with `garmin_api` when none is set, so a 429 ends the fetch, v1.7.9.9).
Single-file snapshot of the current calendar day ("heute Nacht bis jetzt") — no history, replaced by every fetch that got an answer. No archive write access, no `quality_log.json` contact, no validator/normalizer — data is written as-is.

| Function | Purpose |
|---|---|
| `fetch_live(client=None, progress=None, state_cb=None)` | Fetches sleep + HRV + all eight baseline intraday endpoints for today, plus `get_blood_pressure`/`get_body_composition` if capability-enabled (v1.7.1.14, Issue #9 — see `_ENDPOINTS` below; corrected from a previously inaccurate "six" here, which predates this session — the baseline was always 8). `client=None` logs in headless (or reuses an already-authenticated client, e.g. right after a Daily Sync run). `progress`: optional `callable(str) -> None` for GUI-visible fetch progress — deliberately not named `log`, which would shadow the module logger. `state_cb` (v1.6.5.1): optional `callable(key: str, state: str) -> None` for GUI connection-status indicators (token/login/api/data × ok/fail) — fires token+login right after the login step, then api+data via a lightweight probe (`client.get_user_profile()` / `client.get_stats(today)`, same pattern as `garmin_app_controller.check_connection()`) immediately after, independent of the endpoint loop's own per-endpoint tracking. Returns `{"ok": bool, "failed_endpoints": list[str]}`. `ok=False` on login failure/unavailability and, since v1.7.9.9, when no endpoint answered (then `live.json` is not written) — individual endpoint failures never abort the fetch, a 429 ends it |

**`_ENDPOINTS` (v1.7.1.14):** list of `(method, key, capability_gate)`
3-tuples, 10 entries — 8 baseline (`capability_gate=None`, always fetched
unconditionally, unchanged since before this session) plus
`get_blood_pressure`/`get_body_composition` (`capability_gate` set to the
matching Capability-Scan endpoint name — fetched only if the user has
enabled it via Settings → API Scan → Edit Config, same `enabled_by_user`
double-gate the broker's `_CAPABILITY_FIELDS` already applies).
`get_daily_weigh_ins` deliberately excluded — confirmed byte-identical
duplicate of `get_body_composition` on accounts without a smart scale.
`fetch_live()`'s success ratio in its log/progress output is computed
against `attempted_count` (only endpoints actually fetched, i.e. not
skipped by a gate), not the static list length — a disabled gated
endpoint must not lower the reported ratio for an otherwise fully
successful fetch.
| `_write_live(live_data)` | Writes the snapshot to `cfg.LIVE_FILE`. Plain write, no atomic tmp/fsync/replace sequence — `live.json` has no history to protect |

**Variant B (v1.7.9.12):** `fetch_live()` hands over to `_fetch_live_personal(progress)` (no `garminconnect`, no
`client`, no `state_cb`): `PersonalApi(max_calls=7)` (token, four calls, one token renewal and its repeat) fetches
`_PERSONAL_ENDPOINTS` for today: `sleep_day`, `heartrate_day`, `hrv_day` and `dailysummaries_v2` (→ `user_summary`,
`stress`), shaped by `garmin_personal_adapter.build_raw()`. Same return form. `live.json` is written only when at
least one section has data; a stop error (429, key) or no data leaves the file as it is, byte for byte. A single
failed call is named in `failed_endpoints`, the others are written. Key and token appear in no file and no log.

---

## `garmin_health_map.py`

Field resolver for the dashboard broker architecture. Called exclusively by `health_map.py` — never directly by specialists.

**Personal tracks (v1.7.9.4, P3d).** `_SERIES_TRACKS` lists `heart_rate_series` as `("api", "personal", "bulk")` and `spo2_series` as `("api", "personal")`. The API track is read first; the Personal track (the raw day in `personal/raw/`, read only when the day has a Personal file) wins against it only with strictly more real values (`garmin_density.richer`, a tie goes to the API); the bulk track follows only for a day neither has a series for. A series wins whole: a day is never mixed from two tracks. `body_battery_series` has no Personal track on purpose (the Personal day holds only the day report `body_battery`, a handful of change points at uneven intervals, a different measure than the 3-minute series); stress, respiration and steps have no series in the Personal day at all (pinned in `tests/test_broker.py`). `_load_personal_raw(ds)` is the one place that decides whether a Personal day file is usable (a file that cannot be read or is no UTF-8, not a JSON object, a `schema_version` unknown or newer, `raw` no object or of another day): a warning once per day and process and `None`, never an exception. `_PERSONAL_MAX_SCHEMA` (1) must equal `garmin_personal_writer.PERSONAL_SCHEMA_VERSION` (`tests/test_broker.py` pins that); raise it together with the reader. `_read_personal_series(field, ds, section, array_key, extract)` returns the series in the form of an API series, shifted by the start-of-day offset of the section's own GMT/Local pair; a day without a complete pair is not used (a warning, no guessed offset, no UTC fallback). The percentage fields `sleep_*_pct` take their object whole from one source per day, in the order `raw/`, Personal store, bulk aggregates (`_pct_dto`): the first track with a usable object wins, there is no comparison of the amount of data, and a track that is not needed is not read.

### `_FIELD_MAP` — descriptor types

Each field in `_FIELD_MAP` uses one of seven descriptor types:

| Type | Key | Resolution | Source |
|---|---|---|---|
| `daily` | `("section", "key")` | daily | `summary/garmin_YYYY-MM-DD.json` |
| `intraday` | `("section", "array_key", extract_dict)` | intraday | `raw/garmin_raw_YYYY-MM-DD.json` (for fields in `_SERIES_TRACKS` also `bulk/raw/garmin_bulk_YYYY-MM-DD.json`, v1.7.6) |
| `raw_pct` | `("section", "dto_key", "seconds_key", "total_key")` | daily | `raw/garmin_raw_YYYY-MM-DD.json`; for a day whose `raw/` has no usable object (no total above 0, or a raw file that cannot be read) the same object from `bulk/aggregates/garmin_bulk_agg_YYYY-MM-DD.json` (v1.7.6.1) — one source per day, never mixed |
| `bulk_daily` | `("section", "key")` | daily | `bulk/aggregates/garmin_bulk_agg_YYYY-MM-DD.json`, `aggregates.<section>.<key>` — fields only the Garmin export has (v1.7.6.1). `daily` and `intraday` of such a field are `None`; an intraday request gets the daily values with `fallback=True`. A day that cannot be used (no file, damaged, not an object, newer `schema_version` than `_BULK_AGG_MAX_SCHEMA`, no `aggregates` object) or a value that is not a number gives `None` for the day (a warning, once per day and process) |
| `live` | `("section", "array_key", extract_dict)` | live | `garmin_data/live/live.json` |
| `live_pct` | `("section", "dto_key", "seconds_key", "total_key")` | live | `garmin_data/live/live.json` |
| `live_nested` | `[("section", "dotted_key"), ...]` — each candidate may also be a 3-tuple `("section", "dotted_key", divisor)` | live | `garmin_data/live/live.json` |

`raw_pct` is used for fields that require percentage calculation from two seconds-based values in the raw file. `get()` detects `raw_pct` and bypasses the standard daily/intraday resolution fallback logic. A `raw_pct` field whose day has no usable object in `raw/` (a day that exists only in the export) reads the same object from `bulk/aggregates` (v1.7.6.1); `get_raw()` does not: it still reads `raw/` only, so it answers nothing for an export-only day.

The three `live*` types (v1.6.5) exist only for `resolution="live"` — a single always-current snapshot, no archive equivalent to fall back to, `date_from`/`date_to` are ignored. `live` mirrors the `intraday` array-extraction logic against `live.json` instead of a dated `raw/` file. `live_pct` mirrors `raw_pct`'s percentage math. `live_nested` resolves a dotted key path, trying each candidate in an ordered fallback chain until one is non-`None`; an optional divisor divides the raw value (e.g. `sleepTimeSeconds / 3600` → hours). Missing `live.json` or no field/candidate found → `fallback=True`, empty `values`, never an exception — handled directly inside `garmin_health_map.py` (`_read_live`/`_read_live_pct`/`_read_live_nested`), not via `field_map`'s generic exception catch.

### Registered fields

| Generic field | Type | Source path | Notes |
|---|---|---|---|
| `hrv_last_night` | daily | `sleep.hrv_last_night_ms` | ms |
| `resting_heart_rate` | daily | `heartrate.resting_bpm` | bpm |
| `spo2_avg` | daily | `sleep.spo2_avg` | % |
| `sleep_duration` | daily | `sleep.duration_h` | hours |
| `body_battery_max` | daily | `stress.body_battery_max` | 0–100 |
| `stress_avg` | daily | `stress.stress_avg` | 0–100 |
| `stress_rest_duration` | bulk_daily | `stress.restDuration` from `bulk/aggregates` | seconds per day, only in the Garmin export (v1.7.6.1) |
| `stress_low_duration` | bulk_daily | `stress.lowDuration` from `bulk/aggregates` | seconds per day (v1.7.6.1) |
| `stress_medium_duration` | bulk_daily | `stress.mediumDuration` from `bulk/aggregates` | seconds per day (v1.7.6.1) |
| `stress_high_duration` | bulk_daily | `stress.highDuration` from `bulk/aggregates` | seconds per day (v1.7.6.1); the export's `stressDuration` is low + medium + high and is not registered |
| `vo2max` | daily | `training.vo2max` | — |
| `sleep_score_feedback` | daily | `sleep.sleep_score_feedback` | z.B. `POSITIVE_DEEP` |
| `sleep_score_qualifier` | daily | `sleep.sleep_score_qualifier` | z.B. `FAIR`, `EXCELLENT` |
| `sleep_deep_pct` | raw_pct | `sleep.dailySleepDTO`: `deepSleepSeconds / sleepTimeSeconds * 100` | % |
| `sleep_light_pct` | raw_pct | `sleep.dailySleepDTO`: `lightSleepSeconds / sleepTimeSeconds * 100` | % |
| `sleep_rem_pct` | raw_pct | `sleep.dailySleepDTO`: `remSleepSeconds / sleepTimeSeconds * 100` | % |
| `sleep_awake_pct` | raw_pct | `sleep.dailySleepDTO`: `awakeSleepSeconds / sleepTimeSeconds * 100` | % |
| `heart_rate_series` | intraday | `heart_rates.heartRateValues` | `[{"ts", "value"}]`; second track from the bulk store (`sections.intraday.heart_rate.values`) when the API has none, see `REFERENCE_BROKER.md` (v1.7.6) |
| `stress_series` | intraday | `stress.stressValuesArray` | offset applied |
| `spo2_series` | intraday | `spo2.spO2HourlyAverages` | List of `[epoch_ms, value]` pairs — corrected in v1.6.3.1 (previously misread as dict-shaped, series was silently empty for every consumer) |
| `body_battery_series` | intraday | `stress.bodyBatteryValuesArray` | — |
| `respiration_series` | intraday | `respiration.respirationValuesArray` | List of `[epoch_ms, value]` pairs — same v1.6.3.1 fix as spo2_series. Raw data also contains a newer, parallel `wellnessEpochRespirationDataDTOList` (dict-shaped) — absent in all 4 raw files sampled during v1.6.5.6 (2024-03-07, 2025-03-10, 2025-03-30, 2026-07-01/27); not conclusive, still not evaluated as a data source, see `NOTES_v1656.md` |
| `steps_series` | intraday | `steps` (bare list at top level, not nested under a sub-key) | 15-min bins, `{"startGMT", "steps"}`. `_read_intraday()` handles this via its existing `isinstance(section_data, list)` branch — no code change needed for this shape |
| `body_weight` | daily | `body_composition.weight_g` | grams, raw/unconverted — Garmin's gram convention assumed but not verified against real data (no scale connected during pilot). First API-Capability-Scan candidate wired into the broker (v1.6.8) |
| `calories_resting` | daily | `day.calories_resting` | kcal — resting/basal calories from `get_calories_daily`. Second API-Capability-Scan candidate wired into the broker (v1.6.8). `active`/`total` from this same candidate's response were left unadopted at the time (redundant-seeming against `user_summary`'s own fields) — later confirmed as a distinct, unregistered pair and adopted as `calories_active`/`calories_total` (v1.7.1.16) |
| `hydration_ml` | daily | `hydration.value_ml` | ml, from `get_hydration_data` — only `valueInML` adopted, `goalInML` (a user-set target, not a measurement) intentionally excluded (v1.6.8 Session 4) |
| `endurance_score` | daily | `training.endurance_score` | index, from `get_endurance_score` — checked against `vo2max` for redundancy (Multi-LLM hint), none found — distinct, device-calculated index (v1.6.8 Session 4) |
| `hill_score` | daily | `training.hill_score` | index, from `get_hill_score` — not to be confused with that same endpoint's own internal `enduranceScore` sub-field, unrelated to the `endurance_score` field above (v1.6.8 Session 4) |
| `fitness_age` | daily | `training.fitness_age` | years, from `get_fitnessage_data` — only `fitnessAge` adopted; `chronologicalAge`/`achievableFitnessAge`/`previousFitnessAge`/`components` intentionally excluded (v1.6.8 Session 4) |
| `bp_high_systolic` | daily | `blood_pressure.high_systolic` | mmHg, from `get_blood_pressure` — day's highest systolic reading, 1:1 from Garmin's own daily aggregate (v1.7.1.14, Issue #7) |
| `bp_high_diastolic` | daily | `blood_pressure.high_diastolic` | mmHg, same source/rollup as above |
| `bp_low_systolic` | daily | `blood_pressure.low_systolic` | mmHg, same source/rollup as above |
| `bp_low_diastolic` | daily | `blood_pressure.low_diastolic` | mmHg, same source/rollup as above |
| `bp_num_measurements` | daily | `blood_pressure.num_measurements` | count, measurements logged that day |
| `bp_category` | daily | `blood_pressure.category` | text, e.g. `STAGE_2_HIGH` — reflects the day's worst individual reading, not an average |
| `hrv_weekly_avg` | daily | `sleep.hrv_weekly_avg_ms` | ms — sibling of `hrv_last_night`, previously computed but unregistered (v1.7.1.16) |
| `hrv_status` | daily | `sleep.hrv_status` | text, e.g. `BALANCED` (v1.7.1.16) |
| `hrv_feedback` | daily | `sleep.hrv_feedback` | text (v1.7.1.16) |
| `stress_max` | daily | `stress.stress_max` | 0–100, sibling of `stress_avg` (v1.7.1.16) |
| `body_battery_min` | daily | `stress.body_battery_min` | 0–100, sibling of `body_battery_max` (v1.7.1.16) |
| `body_battery_end` | daily | `stress.body_battery_end` | 0–100 (v1.7.1.16) |
| `heart_rate_max` | daily | `heartrate.max_bpm` | bpm, sibling of `resting_heart_rate` (v1.7.1.16) |
| `heart_rate_min` | daily | `heartrate.min_bpm` | bpm (v1.7.1.16) |
| `heart_rate_avg` | daily | `heartrate.avg_bpm` | bpm (v1.7.1.16) |
| `steps_total` | daily | `day.steps` | steps, daily total — distinct from `steps_series` (intraday 15-min bins). Registered as `steps_total`, not `steps` — `steps` is already a `HEALTH_FIELD_ALIASES` entry pointing to `steps_series`, caught live after initial deploy (v1.7.1.16, see `NOTES_v1_7_1_16.md`) |
| `steps_goal` | daily | `day.steps_goal` | steps (v1.7.1.16) |
| `floors_climbed` | daily | `day.floors_climbed` (`user_summary.floorsAscended`) | floors — distinct from the still-unverified raw-passthrough candidate `floors`/`get_floors` (v1.7.1.16) |
| `intensity_min_moderate` | daily | `day.intensity_min_moderate` | minutes (v1.7.1.16) |
| `intensity_min_vigorous` | daily | `day.intensity_min_vigorous` | minutes (v1.7.1.16) |
| `distance` | daily | `day.distance_km` | km (v1.7.1.16) |
| `calories_active` | daily | `day.calories_active` | kcal, from `get_calories_daily` — same candidate as `calories_resting`, previously left unadopted (v1.7.1.16) |
| `calories_total` | daily | `day.calories_total` | kcal, same source (v1.7.1.16) |
| `readiness_score` | daily | `training.readiness_score` | 0–100 (v1.7.1.16) |
| `readiness_level` | daily | `training.readiness_level` | text (v1.7.1.16) |
| `readiness_feedback` | daily | `training.readiness_feedback` | text (v1.7.1.16) |
| `training_status` | daily | `training.training_status` | text, e.g. `PRODUCTIVE` (v1.7.1.16) |
| `training_load_7d` | daily | `training.training_load_7d` | unit/scale not independently verified (v1.7.1.16) |
| `respiration_avg` | daily | `sleep.respiration_avg` | breaths/min — sibling of `spo2_avg`, previously only reachable via `respiration_series` (intraday, ~70 KB/day) (v1.7.1.16) |

All six `bp_*` fields gated in `_CAPABILITY_FIELDS` against
`get_blood_pressure` (v1.7.1.14, Issue #7). A seventh value,
`worstReading` (`{systolic, diastolic, pulse, timestamp}` — the
individual measurement that produced the day's `bp_category`;
tiebreak on same-category ties: chronologically latest measurement
wins, by `measurementTimestampLocal`), is deliberately NOT part of
`_FIELD_MAP` — it has no single scalar shape. It lives as a plain nested
object under `blood_pressure.worstReading` in the summary JSON, read
directly by any consumer that needs it — same treatment as
`sleep_score_feedback` (excluded from Explorer/Custom Dashboard's daily
field iteration via `_EXCLUDE_FROM_DAILY`). See `CHANGELOG.md` v1.7.1.14
for the Composite-field-type evaluation (Option A vs. B) that led to
this choice, and `REFERENCE_BROKER.md`'s field index for the broker-side
table.

**Live route (v1.6.5):** 19 of the fields above also support `resolution="live"` (reads `garmin_data/live/live.json`, written by `garmin_live_fetch.py`, instead of the archive): `heart_rate_series`, `stress_series`, `spo2_series`, `body_battery_series`, `respiration_series`, `steps_series` (via `live`); `sleep_deep_pct`, `sleep_light_pct`, `sleep_rem_pct`, `sleep_awake_pct` (via `live_pct`); `hrv_last_night`, `sleep_score`, `sleep_score_feedback`, `sleep_score_qualifier`, `sleep_duration`, and since v1.7.9.12 `steps_total`, `stress_avg`, `body_battery_end` (via `live_nested`; only a live file of variant B holds these three). Fields with no live route (`resting_heart_rate`, `spo2_avg`, `body_battery_max`, `vo2max`) return `fallback=True`, empty `values`, for `resolution="live"`. Consumer: `dashboards/live_tracking_html_dash.py`.

*(v1.7.1.6)* `sleep_score` (the numeric score itself, distinct from its `_feedback`/`_qualifier` companions) previously had a `live_nested` route (`sleep.dailySleepDTO.sleepScores.overall.value`) and a `daily` route (`sleep.score`) but was missing its own row in both the Registered-fields table above and the live-route count/list — a pre-existing gap, not introduced in v1.6.5. Both closed this session (see `REFERENCE_BROKER.md`'s "Field index" for the added `0–100` unit row; the live-route count above corrected from 15 to 16 and `sleep_score` added to the `live_nested` list).

### Raw-passthrough fields (v1.6.8 Session 4)

12 of the 19 original API-Capability-Scan candidates have no known
daily-value extraction — list-of-entries structure, empty/unknown schema
at the pilot account, or event-log structure (see `NOTES_v168_D_02.md`
"Blocker-Typen" for the per-field reasoning; `blood_pressure` moved out
of this group in v1.7.1.14, Issue #7 — see below). Rather than leave
them archived-but-broker-invisible, `garmin_health_map.py` exposes them
as archived in `raw/` (no value extraction) via a second, deliberately separate access path — kept
entirely out of `_FIELD_MAP`/`get()`/`list_fields()` so existing
dashboards (which all assume the scalar `{"values": [{"date", "value"}]}`
shape) are structurally unaffected:

```python
def get_raw(field: str, date_from: str, date_to: str) -> dict:
    # Returns {"values": [{"date": str, "raw": any|None}, ...],
    #          "source_resolution": "raw"}
```

Unlike `get()`, there is no `"value"` extraction — the caller receives
exactly what Garmin returned for that day and is responsible for
interpreting it. `raw` is `None` if the day's `raw/` file is missing or
does not contain that endpoint's key. `health_map.py`/`gateway_map.py`
provide thin passthroughs — see `REFERENCE_BROKER.md`.

**Status:** open for community feedback — GitHub issue with a feedback
template pending (v1.6.8 doc-closure). Any of the 12 fields with a
concrete aggregation/display proposal backed by real filled data can move
to a proper `summarize()` field later, same as the seven already wired —
`blood_pressure` did exactly that in v1.7.1.14 (Issue #7), once a real
multi-reading-day payload from a GitHub issue report gave the extraction
shape needed.

| Field | Source endpoint |
|---|---|
| `daily_weigh_ins` | `get_daily_weigh_ins` |
| `menstrual_calendar_data` | `get_menstrual_calendar_data` |
| `pregnancy_summary` | `get_pregnancy_summary` |
| `lifestyle_logging_data` | `get_lifestyle_logging_data` |
| `nutrition_daily_food_log` | `get_nutrition_daily_food_log` |
| `nutrition_daily_meals` | `get_nutrition_daily_meals` |
| `nutrition_daily_settings` | `get_nutrition_daily_settings` |
| `floors` | `get_floors` |
| `intensity_minutes_data` | `get_intensity_minutes_data` |
| `body_battery_events` | `get_body_battery_events` |
| `lactate_threshold` | `get_lactate_threshold` |
| `running_tolerance` | `get_running_tolerance` |

### Timestamp handling (v1.6.5.6)

Intraday timestamps returned by `_extract_series()` are shifted to the
device's local time — not the system clock's timezone, not a hardcoded
reference zone. The offset is derived per raw/live file from Garmin's own
section metadata; no `zoneinfo`, no new hidden-import.

| Function | Purpose |
|---|---|
| `_device_offset(data)` | Returns `(offset_hours, dst_transition)` for one raw/live file's `data` dict. Tries `_OFFSET_SOURCE_SECTIONS` in order (`heart_rates → stress → respiration → spo2`), first section with a complete `startTimestampGMT/Local` + `endTimestampGMT/Local` pair wins. `dst_transition=True` when start-of-day and end-of-day offset differ (day crosses a DST change) — the offset used is always the start-of-day value, matching how Garmin Connect itself renders the day (it does not correct mid-day either). No usable section → `(0.0, False)` with a `log.warning` — never a silent UTC fallback, never an exception. The warning fires at most once per calendar day per process run (`_warned_offset_days`, Baustein 27) — not once per field that reads that day |
| `_section_offset(section_data)` | Computes `(start_offset_hours, end_offset_hours)` from one section's GMT/Local timestamp pair. Returns `None` if either pair is missing or malformed |
| `_parse_naive(ts)` | Parses a Garmin ISO timestamp string to a naive `datetime`, ignoring sub-second digits (`ts[:19]`) |
| `_ts_to_iso(ts, offset_hours=0.0)` | Normalizes an epoch-ms value or ISO string to an ISO-8601 string, shifted by `offset_hours`. Stays naive — no offset suffix. A suffix would be reapplied by Plotly's `xaxis: {type:'date'}` in the browser's own timezone, reintroducing the original bug at a different layer |
| `_extract_series(arr, section_data, extract, offset_hours=0.0)` | Extraction logic unchanged; `offset_hours` passed straight through to `_ts_to_iso()`. Not to be confused with `extract["offset_key"]` — Garmin's own *value* offset (e.g. `stressChartValueOffset`), a different concept entirely |

`_OFFSET_SOURCE_SECTIONS = ("heart_rates", "stress", "respiration", "spo2")`
— deliberately excludes `body_battery`: Body Battery data lives inside the
`stress` section's `bodyBatteryValuesArray` (see `body_battery_series`
above); there is no separate `body_battery` section that `garmin_health_map.py`
itself reads.

`_read_intraday()` and `_read_live()` both call `_device_offset()` once per
file and add `"dst_transition": bool` to every entry in `values` — part of
the broker response contract, see `REFERENCE_BROKER.md`.

**Architecture boundary:** Any Garmin-internal key (`section.field`, `dailySleepDTO`, etc.) appearing outside `garmin_health_map.py` is an architecture violation — detectable by name format alone.

---

## `garmin_app.py` / `garmin_app_standalone.py`

| Function | Purpose |
|---|---|
| `_run(script_name, ...)` | Starts a script: `garmin_app.py` as a subprocess with `_build_env_dict()` as its environment, `garmin_app_standalone.py` in a thread of its own process after `garmin_app_controller.apply_env()`. The standalone version puts the environment and `garmin_config` back after the run, clears its own stop signal, and starts nothing when a setting cannot be used (v1.7.9.9) |
| `_sync_stopped` | v1.7.9.9. Mark on the app: the last run with a Stop button was stopped (standalone: or did not start, or ended after a 429). `sync.run_collector()` then starts no live fetch. In variant B the live fetch follows only a run that ended successfully (v1.7.9.12). Set only by `_run()` and `_stop_collector()`; timer runs never touch it |
| `_check_failed_days_popup(...)` | Yes/No popup "Incomplete records found" (a `PanelArchive` method): counts the `failed` days of the selected range, without the days the catch-up gave up (`_gave_up()`, since v1.7.9.1). Direct read of `quality_log.json` (see "Documented Exceptions") |
| `_prompt_enc_key(mode)` | Modal encryption key input — `"setup"` or `"recovery"` |
| `_prompt_token_expired()` | Warning popup for 429 risk on SSO fallback |
| `_test_conn()` | Inner function in `_timer_loop()` — uses `garmin_api.login()` with full ENV setup and reload. No raw SSO. |
| `_toggle_log_level()` | Switches GUI log display between INFO and DEBUG |
| `_toggle_timer()` | Starts or stops background timer |
| `_timer_loop(generation)` | Main timer loop, in `panel_timer.py` — Bulk Recheck first and outside the rotation (it leaves `_timer_next_mode` unchanged, v1.7.9.1), then six modes in rotation; candidate logic delegated to `garmin_app_controller.py` (see its own section below). A quality log that cannot be read stops the timer with its own message instead of "Archive complete" (v1.7.9.9) |
| `_copy_last_error_log()` | Copies most recent fail log to clipboard |

---

## Force-Refetch GUI (v1.7.1.7, Baustein 5)

`app/dialog_force_refetch.py` (new file — deliberately not `app/dialogs.py`,
too large/multi-part a feature for the shared-dialog file) plus additions
to `panel_outputs.py` and `panel_archive.py`. No project-module imports in
`dialog_force_refetch.py` itself (same rule as `dialogs.py`) —
`quality_by_date`/`results` are always handed in by the caller, never read
by the dialog file itself.

| Symbol | Purpose |
|---|---|
| `panel_outputs.py::_on_force_refetch()` | Force-Refetch GUI orchestrator. Precondition check (`_is_running()`/timer/context-sync — same pattern as `_on_mirror()`/`_on_silo_check()`) before opening the calendar dialog, avoiding a collision on the module-global `garmin_collector._stop_event`. Timer paused for the whole interaction (calendar selection through commit/cancel), not just during the fetch. Opens `ForceRefetchDialog` → background worker thread (own `garmin_api.login()`, same pattern as `garmin_live_fetch.fetch_live()` — NOT `self._app._run()`/`main()`, since `run_force_refetch_preview()` needs an actual `client` object) → `ForceRefetchProgressDialog` (live) → `ForceRefetchReviewDialog` (confirm/reject) → `commit_force_refetch()` under `quality.QUALITY_LOCK` held by the caller for load+call+save (different contract than `_run_source_backfill()`, which holds the lock internally) |
| `panel_archive.py::_get_quality_by_date()` | Read-only `{date: label}` lookup from `quality_log.json` — same documented direct-read exception as `_check_failed_days_popup()` (see Documented Exceptions above). Own function rather than an extension of `_check_failed_days_popup()` — different return shape (full date→label map vs. a filtered count), not a variant of the same query |
| `dialog_force_refetch.py::EnglishCalendar` | Base class of every calendar widget of the app (v1.7.8.1): fixed locale `en_GB` (English day and month names) and Monday as the first day of the week, whatever the system language. Sole owner of the calendar locale; `DateToggleCalendar`, `SelectionOnlyCalendar` and `DiaryCalendar` (`app/panel_diary.py`) derive from it. The ISO date strings the callers read and write do not depend on the locale. |
| `dialog_force_refetch.py::DateToggleCalendar` | Reusable `QCalendarWidget` (via `EnglishCalendar`) — click toggles a date in/out of an internal `set[str]`. Two independent color layers: an optional quality-status background (green/yellow/red, from a caller-supplied `{date: label}` dict, purely informational, set once at construction) and a selection highlight (bold + underline in the theme accent color — deliberately not red, which is reserved for `"failed"`). Known, accepted Qt limitation: `setDateTextFormat()` reliably shows only the most-recently-clicked cell's format; earlier selections can visually revert on a later click (selection state itself — `_selected`/`get_selected_dates()` — remains correct throughout). Not worked around — the `QListWidget` selection list is the reliable display |
| `dialog_force_refetch.py::SelectionOnlyCalendar` | Read-only calendar for the progress dialog — highlights a fixed, pre-given set of dates, no click interaction, no quality background. Separate class rather than a `read_only` flag on `DateToggleCalendar` — one class, one job |
| `dialog_force_refetch.py::ForceRefetchDialog` | Calendar-selection dialog. Hosts `DateToggleCalendar` + a mirrored `QListWidget` (clicking a list entry also deselects — second way to deselect, matching the calendar's own toggle) + Start button. `get_selected_dates()` returns the confirmed selection |
| `dialog_force_refetch.py::ForceRefetchProgressDialog` | Read-only `SelectionOnlyCalendar` + live `QPlainTextEdit` log + Stop button (`stop_requested` signal). `append_log()` — Main Thread only, caller dispatches from the worker thread. Pure UI + a thread-safe log sink — does not call `run_force_refetch_preview()` itself |
| `dialog_force_refetch.py::ForceRefetchReviewDialog` | One row per `run_force_refetch_preview()` result entry — quality-before → quality-after, changed-field count with field names shown (from `entry["fields_changed"]`), checkbox per day starting UNCHECKED (deliberate opt-in, not pre-confirmed), Confirm-all/Reject-all buttons. Error entries shown for information only, no checkbox — `commit_force_refetch()` already treats any non-confirmed date as rejected. `get_confirmed_dates()` returns the checked set |


---

## Variant B in the app (v1.7.9.7)

The files below belong to the app layer; they are listed here because they carry the rules of variant B that touch the Personal store and the key.

| File | Purpose |
|---|---|
| `app/a_only_guard.py` | `blocked(app, what) -> bool` and `route(app)`. In variant A `blocked()` is `False` and logs nothing; in B it logs one fixed sentence and returns `True`. `route(app)` returns `"A"` or `"B"` for the entry points that have a Personal path (Sync Garmin, Update Live, Force-Refetch); an unknown variant logs one fixed line and returns `None` (callers then do nothing). `blocked()` guards the connection test, the start of the background timer (stopping stays possible) and the capability scan |
| `app/archive_env.py` | `apply_base_dir(base_dir)`: sets `GARMIN_OUTPUT_DIR` and reloads `garmin_config` so that the process uses the saved data folder; a `ValueError` with a fixed text for anything but a non-empty text. The one helper for the thirteen older places in `app/`, `scheduler/daily_update.py` and `clients/mcp_server.py` (guard 7i); a whole set of variables goes through `garmin_app_controller.apply_env()` (v1.7.9.9) |
| `app/key_status.py` | The status of the key without Qt: `describe(today=None)` returns the state (`no_key`, `stored`, `expiring`, `expired`, `unreadable`), the date, the days left and a fixed text, and reads the key only through `key_info()`; `expiry_from_choice(choice, today=None)` turns "30 days", "90 days", "180 days", "1 year" or `YYYY-MM-DD` into a date or raises `ValueError` with a fixed text |
| `app/key_mask.py` | `KeyMask`: the widget of the settings (password field, runtime, buttons Save, Remove, Test connection, status line) with all functions passed in. The field is emptied the moment the key is read from it; "saved" and "removed" are said only after a fresh read of the state; an error shows only the type of the exception. `is_busy` (v1.7.9.7, K5): while it says a sync or the context sync is running, saving, removing and testing do nothing and say so, and `refresh()` does not reload a mask that is ready |
| `app/key_mask_wiring.py` | `make_key_mask(app, parent=None)`: the one place that imports the key module, `garmin_personal_api`, `archive_env` and the dialogs; the test of the connection runs in a thread and reports through the dispatcher of the app. Imported only in `PanelSettings._build_key_mask()` and only in variant B |
| `app/outputs/force_refetch_personal.py` | `run_personal_force_refetch(panel)`: the Force-Refetch of variant B (calendar, progress dialog, review dialog, commit). Preconditions as in variant A (no sync, no timer, no context sync), `apply_base_dir` before anything, the preview in a worker thread with `run_preview`, days that cannot be written left out of the review, `run_commit` in the GUI thread. `app/outputs/force_refetch.py` routes to it through `a_only_guard.route()` |

The settings panel in variant B hides the Garmin e-mail and password fields and builds the section "Personal API key" with the mask, a line about the data folder and a sentence about the metrics that variant B does not deliver (`README.md`, table "What variant B does not deliver").
