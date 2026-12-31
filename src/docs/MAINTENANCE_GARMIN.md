# Garmin Local Archive — Garmin Pipeline Maintenance Guide

Maintenance, debugging, and extension guide for the Garmin data pipeline (`garmin/`).
For build and release process see `MAINTENANCE_GLOBAL.md`.
For complete function reference see `REFERENCE_GARMIN.md`.

---

## Pipeline architecture

```
garmin_app.py (GUI)
  └── build_env_dict() / apply_env()
        └── garmin_collector.main()
              ├── garmin_quality._load_quality_log()
              ├── garmin_quality._backfill_quality_log()   (first run only)
              ├── garmin_quality.get_low_quality_dates()
              ├── bulk recheck flagging                   (source:bulk + ≤130d → recheck:true, quality irrelevant)
              ├── garmin_api.login()
              ├── garmin_api.get_devices()
              ├── garmin_collector._device_id_backfill()  (einmalig — Einträge ohne device_id aus raw-Files befüllen)
              ├── garmin_quality.save_device_table()       (nach Backfill — device_table.json schreiben)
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
              │       └── garmin_quality.assess_quality()
              │     downgrade check                        → skip write if new < existing
              │     garmin_collector._write_assessed()     → skipped on downgrade
              │     garmin_quality.record_attempt()        (upsert + save, atomic)
              │     garmin_quality._save_quality_log()     (per-day crash-resilience, skip_backup=True)
              └── garmin_quality._save_quality_log()       (final safety-net save after loop)
```

**API-Capability-Scan (v1.6.8) — separate delegated entry, not part of the diagram above:**
`main()` step 0b, triggered by `GARMIN_CAPABILITY_SCAN=1`, bypasses the entire
regular sync flow with its own login and its own exit. See `REFERENCE_GARMIN.md`
→ `garmin_api_capability.py` / `run_capability_scan()` for the full contract.
Persistence (`garmin_api_capability_config.json`) is read once per *regular*
sync run too — inside the fetch loop's `QUALITY_LOCK`, before the per-day
loop — so the diagram above is accurate for the regular sync path, this note
only covers the scan's own separate entry.

**Personal API run (v1.7.9.x) — a second separate entry, not part of the diagram above:** one run of Build B is `garmin_personal_orchestrator.run_personal()`: which days, connect, the loop over the days, the finish step (`summary/`, quality-log entries and marks), the backup of the store, the result and the exit code. There is no branch for it in `garmin_collector.main()`. Since v1.7.9.7 it is started only through `garmin_personal_entry.main()` (the Sync buttons of the app in variant B and `scheduler/daily_update.py`), and it takes the Personal lock first (`personal/personal_run.lock`, block P6c). The collector touches the store in one place: `_run_personal_backup()` at the sync start (step 3g-2, before the login) backs up the Personal files. The Personal Force-Refetch (v1.7.9.6, `garmin_personal_force.py`: `preview()` fetches days again into memory, `commit()` writes what the user confirmed, always through the owners) is started from the app in variant B (`app/outputs/force_refetch_personal.py` through `garmin_personal_force_run`, v1.7.9.7). The modules and their jobs are listed under "The Personal API run, the store and the key" in "Common tasks".
```

### Atomic writes (v1.7.8.2)

Every file the program writes "atomically" (temporary file, then swap) goes through `garmin/atomic_io.py`; the rules are in `REFERENCE_INVARIANTS.md` ("Atomic writes") and `REFERENCE_GARMIN.md` (`atomic_io.py`). To write a new file the same way: `import atomic_io as aio` (flat, in `garmin/`), then `aio.write_atomic(dst, payload, fsync=..., attempts=..., tmp=...)` inside the caller's own `try` (the helper raises, the caller logs and returns its usual failure value). Choose the mode by the kind of file: archive data `aio.FSYNC_SOFT` and `aio.REPLACE_ATTEMPTS` (also `garmin_token.enc`, written by `garmin_security._write_encrypted()` since v1.7.8.3 — `garmin_security.py` imports `atomic_io` at module level, which is findable from `garmin/`; note that the `python -I` import probe of `tests/test_atomic_io.py` works from a fixed module list that does not contain `garmin_security`, so that import path is covered by reading, not by that probe); a file that can be made again `fsync` off and one attempt; keep the old temporary name with `tmp=` when a test or a reader depends on it.
Two files swapped one after the other (`garmin_writer.write_day`): `aio.write_tmp` for both, then `aio.replace_with_retry` for both, and the caller's own cleanup of the temporary files in its `except` block.
Do not copy the pattern into another module: `tests/test_static.py` section 7 fails on a new `os.replace`, `os.rename`, `os.fsync`, one-argument `.replace` / `.rename` or `except PermissionError` outside `atomic_io.py` (its exception list names the three ZIP writers, `crash_handler.py` and `diary_writer._remove`, each with an exact count and a reason). A module of `garmin/` may import at module level only what is found from `garmin/` alone (the collector subprocess); a new leaf node that imports `atomic_io` needs an entry in `_LEAF_NODE_FILE_EXCEPTIONS` there.
When a test has to make a write fail or a file look locked, patch `os.replace` or `os.fsync` (the helper uses the `os` module, so a patch on the module name works) and `time.sleep` (the retry pauses); a patch of `Path.write_text` or `json.dump` of the old code no longer reaches the write.
Tools outside the repo: the Cosmic Ray runner has entries for `atomic_io` and the converted modules (`MAINTENANCE_MUTATION.md`, round v1.7.8.2) and the Netz-2 delta tool hashes `quality/_io.py` and `atomic_io.py` for `garmin_quality` and `atomic_io.py` for `garmin_bulk_writer`.

### Personal store (v1.7.9.3) — known open point

`garmin/garmin_personal_writer.py` is the sole writer of `garmin_data/personal/raw/` and `garmin_data/personal/source/`. One point is open on purpose (found 2026-12-04, decided by the maintainer the same day); it is written down here so that nobody discovers it again.

**A stored file whose `schema_version` is not an integer is replaced.** In `_plan()` a readable day file whose version is a text, a bool, `null`, a float or missing counts as "not a version of this module" and is written again, even by answers that hold fewer values than the stored ones (the rule "source/ is never replaced by fewer values" does not reach it). A damaged file (no JSON, no object) is replaced as well; an integer above the current version is the opposite case and is never replaced (`KEPT`). `garmin_bulk_writer` treats a non-integer version the same way (`day_status`).

Why it was accepted: the writer swaps every file atomically (temporary file, then replace), so a half-written file with a valid JSON head cannot come from the writer itself; a truncated file is no valid JSON and counts as damaged anyway. What is left is a hand edit, a foreign tool, or a later program version that counts its versions differently (for example `"2.0"`), the only case with a real loss. The alternative that was weighed: treat a non-integer version like a newer schema (`KEPT`, a warning with the date and the way out: check or delete the file by hand). It is small (a new result of `_plan()`, a branch in `write_day()`, the four test cases in `tests/test_personal_writer.py` that expect "the file is replaced" turn around) and was not built because the case is hypothetical.

If it ever happens: `raw/` can be built again from `source/`; the answers in `source/` can only be had again by a new fetch, which may hold fewer values. The check of the Personal store exists since v1.7.9.5 (`garmin_personal_writer.check_store()`, block P4d-2): it reports such a file under `head` (a version that is no positive whole number) as one of the lines #10 to #12 of the Archive tab, and it only reports. A repair is not built (block P4d-3, option C, decided 2026-12-12): it does not belong in the writer (it builds no raw day) and would be built the way the other repairs are (in the app, found by content, dry run, safety copy) when a real run shows a damaged day. What helps for a reported day is listed under "When something goes wrong" in "The Personal API run, the store and the key".

### garmin/quality/ — known design decisions

`_safe_get()` is defined separately in both `_io.py` and `_assess.py` — intentional
duplication to avoid a cross-import between the two base modules. Both are leaf nodes
within the quality package; neither should import the other. If this redundancy becomes
a maintenance concern, `garmin_utils.py` is the correct consolidation point (v1.5.5.3
or later).

**Known scope boundary — no cross-field plausibility check:** the quality system
checks presence (structural intraday data, `garmin_source_quality.py`) and range
(value against fixed schema bounds, `garmin_validator.py` `out_of_range`). It does
not check internal consistency between two values from the same response (e.g.
finalized resting HR vs. intraday HR minimum). This check class is not relevant for
the current collection path: GLA is API-first, with bulk import as a documented
fallback — both paths receive already-finalized values via `garminconnect`. The
specific failure mode this check class would catch (provisional on-device value
vs. finalized value) only arises with direct on-device FIT reading, which is out
of scope.

| Module | Sole write authority |
|---|---|
| `garmin_writer.py` | `raw/` and `summary/` (since v1.7.6.1 `summary/` is resolved from the API data and the day's aggregates) |
| `garmin_quality.py` (facade → `quality/`) | `quality_log.json` and `device_table.json` |
| `garmin_security.py` | `garmin_token.enc` (the content only through `_write_encrypted()`, via `atomic_io`) and `garmin_token_log.json` (`log_token_event()`) |
| `garmin_backup.py` | `garmin_data/backup/raw/` + `backup/log/` (v1.6.0.4: split with garmin_backup_source); the raw-file part is a thin shell over `garmin_backup_common` since v1.7.6.2.1 |
| `garmin_backup_source.py` | `garmin_data/backup/source/` (v1.6.0.4) — a thin shell over `garmin_backup_common` since v1.7.6.2.1 |
| `garmin_backup_bulk.py` | `garmin_data/backup/bulk/` (v1.7.6.2) — reads the bulk store, never writes it; nothing raises |
| `garmin_backup_common.py` | none — leaf node (v1.7.6.2), the monthly folder / ZIP flow shared by the raw, source and bulk day-file backups, parameterised by a `BackupKind`; since v1.7.6.2.1 a ZIP that does not open or fails its check is never appended to or replaced |
| `garmin_source_writer.py` | `garmin_data/source/` and `source_api_log.json` (v1.6.0.2) |
| `garmin_mirror.py` | mirror operation — delegates to `garmin_container.py` |
| `garmin_container.py` | `mirror.gla` — sole owner, no other module touches the container file |
| `garmin_import_mirror.py` | mirror import operation — orchestrates only; bulk files go through `garmin_bulk_writer` (`import_day_file`, `store_original`, v1.7.6.2) |
| `garmin_api_capability.py` | `garmin_api_capability_config.json` (v1.6.8) |
| `garmin_force_refetch.py` | `garmin_data/backup/force_refetch/` (v1.7.1.7; since v1.7.9.6 also `backup/force_refetch/personal/` and `personal/summary/`) |
| `garmin_repair_devices.py` (removable) | none — owns no files; writes only through `garmin_quality` (`record_device_from_files()`, `_save_quality_log()`, `save_device_table()`) and `garmin_migration_snapshot.create_snapshot(stores=("quality_log",))`; reads `bulk/` (v1.7.6.9) |
| `garmin_repair_predictions.py` (removable) | none — owns no files; writes only through `garmin_writer.write_day()`, `garmin_quality` (`touch_last_checked()`, `record_field_labels()`, `_save_quality_log()`) and `garmin_migration_snapshot.create_snapshot(stores=("raw", "quality_log"))` (v1.7.6.10) |
| `garmin_catchup_predictions.py` (removable) | none — owns no files; writes only through `garmin_writer.write_day()`, `garmin_source_writer.patch_source_field()`, `garmin_quality` (`touch_last_checked()`, `record_field_labels()`, `record_field_given_up()`, `_save_quality_log()`) and `garmin_migration_snapshot.create_snapshot()` (v1.7.6.11.2) |
| `garmin_repair_resting_hr.py` (removable) | none — owns no files; writes only through `garmin_writer.write_day()` and `garmin_quality` (v1.7.5.7) |
| `garmin_track_migration.py` (removable) | none — owns no files; writes only through `garmin_writer` (`write_day()`, `rebuild_summary()`) and `garmin_quality` (`touch_last_checked()`) (v1.7.6.3) |
| `garmin_migration_snapshot.py` (removable) | `garmin_data/backup/migration/` (v1.7.6.3); puts files back only through `garmin_writer.restore_day_files()` and `garmin_quality` |
| `garmin_bulk_writer.py` | `garmin_data/bulk/raw/`, `garmin_data/bulk/aggregates/` (v1.7.6.1) and `garmin_data/bulk/source/` (v1.7.6) |
| `garmin_bulk_import.py` | none — orchestrates the four other bulk modules; writes only through `garmin_bulk_writer` (v1.7.6) |
| `garmin_bulk_json_import.py` | none — daily-values phase of the import; writes only through `garmin_bulk_writer`; touches no quality log, `raw/`, `summary/` or backup (v1.7.6.1); its result carries the inventory of the export (v1.7.6.7); with a read function handed in by the caller it compares the export with the API days of `raw/` and reads nothing itself (v1.7.6.8) |
| `garmin_bulk_rebuild.py` (removable) | none — owns no files; reads the originals in `bulk/source`, writes only through `garmin_bulk_json_import.store_day()` → `garmin_bulk_writer`; touches no quality log, `raw/`, `summary/` or backup (v1.7.6.5) |
| `garmin_export_scan.py` (removable) | `export_scan_report.json` and `.txt` in the folder its caller names (v1.7.7); reads the export, nothing else |
| `garmin_export_scan_fit.py` (removable) | none — reads the export with the bulk modules, writes nothing (v1.7.7) |
| `garmin_export_scan_day.py` (removable) | none — reads the export with the bulk modules, writes nothing (v1.7.7) |

### Invariants

- `garmin_validator.py` always runs before `garmin_normalizer.py`
- `garmin_utils.py` and `garmin_validator.py` are leaf nodes — no project-module imports
- `QUALITY_LOCK` must be held around all load-modify-save sequences on `quality_log.json`
- **`first_day` is not protected against manual edits or ENV overrides.** It is derived from Garmin's device history API, which does not guarantee completeness — older devices may not appear. `first_day` reflects the earliest known device registration, not necessarily the actual start of data collection. The GDPR Bulk Import is the only reliable source for data predating the oldest listed device. Incorrect `first_day` values can create archive gaps silently. Since v1.7.6.1 only the old import into `raw/` (`run_import()`) moves `first_day` back to the earliest imported day; the import of the daily values into the bulk store does not (`_finish_aggregates()` and the json phase never touch it). An export day older than `first_day` or older than the 180-day window therefore stays an export day: it has a `summary/` and counts as present, so the API sync does not fetch it.
- **`quality_log.json` is protected by a SHA-256 checksum** over stable core fields (`date` + `write`) stored in `_checksum`. Computed on every save, verified on every load. Mismatch triggers auto-restore from `backup/log/` and a yellow warning label in the GUI. Checksum covers only fields that never change through migration — adding new fields to entries does not invalidate it. Handle backups carefully — the schema migration creates a timestamped backup before any destructive operation, but ongoing integrity is the user's responsibility.
- `fetch_raw()` always returns `(raw, failed_endpoints)` — never raises
- `_fetch_and_assess()` always returns `(label, normalized, summary, fields, val_result)` — never raises
- A race prediction is filed only under its own date (v1.7.6.10): `fetch_raw()` asks `get_race_predictions(day, day, "daily")` and keeps only the entry of the day (`_prediction_of_day()`; an empty list means no field, not a failed endpoint); `garmin_normalizer.normalize(..., source="api")` additionally leaves out a prediction dated another day (`own_day_prediction()`; also for days the silo repair #3 and the track migration rebuild from old `source/` files; `source/` is written before and keeps the answer as `fetch_raw()` returned it)
- `_write_assessed()` is only called after downgrade check passes — file never written if API result is inferior
- Downgrade protection is in `garmin_collector.main()` — not in `_upsert_quality()`
- `_save_quality_log()` is called after every successfully processed day in the fetch loop
  (`skip_backup=True`) and once more at loop-end as final safety-net (`skip_backup=False`).
  Every day is an atomic resume point — a hard abort cannot leave a raw file without a
  quality_log entry.
- No module reads `os.environ` directly — all config via `garmin_config`
- **A step that changes the quality log inside `garmin_collector.main()` works on the run's own `quality_data`** (like the backfills), never on a copy it loads itself: `main()` saves its in-memory log again after the sync, and a second copy's changes would be overwritten (v1.7.5.7, found on a real archive with the resting-HR repair — `last_checked` was lost and the MCP cache kept the old values)
- **Import mode is the exception to the rule above (v1.7.6):** it exits right after its phases and holds no quality log of its own, so `_mark_bulk_days()` and `_finish_aggregates()` (v1.7.6.1) load the log under `QUALITY_LOCK`, mark the days and save once. A step added to import mode that continues into the sync must hand its log over instead (the sync-start catch-up `_run_bulk_mark_catch_up()` does: it works on the run's own `quality_data`)
- **`entry["bulk"]` is not `entry["source"] == "bulk"` (v1.7.6):** every bulk-recheck rule (flagging, `bulk_upgrade_dates`, the timer's Bulk Recheck, `last_bulk` in the archive stats) reads `source`. `entry["bulk"]["intraday"]` and `entry["bulk"]["aggregates"]` are only written by `record_bulk_intraday()` / `record_bulk_aggregates()`; they take effect through `last_checked` (MCP cache) and are read by the catch-up of missing marks (`unmarked_bulk_days()`, v1.7.6.1, F-3). An export-only day (no `raw/`) has an entry with `source` `bulk` and `write` false: the bulk recheck then asks the API for it inside the retry window (130 days), and the integrity check does not call it missing
- **Raising the bulk schema (v1.7.6):** `BULK_SCHEMA_VERSION` (`garmin_bulk_writer.py`) and `_BULK_MAX_SCHEMA` (`garmin_health_map.py`) are raised together — `tests/test_broker.py` pins that they are equal; the same for `AGG_SCHEMA_VERSION` and `_BULK_AGG_MAX_SCHEMA` (v1.7.6.1; both 2 since v1.7.6.5). A day with an older schema is written again the next time the same export is imported (same files, older schema → `update`) or when the rebuild from the kept originals runs; a day with a newer schema is kept and not read by an older reader. `tests/test_broker.py` and `tests/test_bulk_writer.py` take the "newer number" from `AGG_SCHEMA_VERSION + 1`, so the next raise does not break them
- **Raising the Personal schema (v1.7.9.3 to v1.7.9.5):** `PERSONAL_SCHEMA_VERSION` (`garmin_personal_writer.py`, 1) has one owner and one checked copy, `_PERSONAL_MAX_SCHEMA` (`garmin_health_map.py`); `tests/test_broker.py` pins that they are equal, and `tests/test_static.py` section 7c fails on any other assignment of a Personal schema constant outside those two files. `garmin_writer._usable_personal` and `garmin_personal_finish` read the owner's constant directly, they hold no copy. `EMPTY_SCHEMA_VERSION` (1) belongs to the counter file alone and is independent of the day files (pinned in `tests/test_personal_writer.py`). A day file of a newer schema is kept by the writer and not read by an older reader; raise the number only together with the readers named here
- **The Personal store has one writer (v1.7.9.3):** `garmin_personal_writer.py` alone writes `garmin_data/personal/raw/`, `source/` and the counter file. It builds no raw day (`garmin_personal_adapter`), writes no `summary/` (`garmin_writer`) and marks nothing in the quality log (`garmin_quality`, driven by `garmin_personal_finish`). It may not import `garmin_quality` (static guard), so the rule "an invalid counter value is 0" exists twice, in `garmin_quality.empty_answer_count` and in the writer; a table test (`tests/test_personal_writer.py`, P2c-1.8) holds the two equal. Since v1.7.9.6 only the Personal Force-Refetch modules (`garmin_force_refetch`, `garmin_personal_force`) may name `force_write_day` and `restore_personal_day_file` (`tests/test_static.py` guard 7d), and `check_store()` lists the two folders strictly (`_list_strict`) while `list_days()` stays lenient
- **The Personal API key stays out of everything (v1.7.9.2):** `garmin_personal_key.py` alone reads and writes `personal_key.enc` and the Credential Manager entry `personal_api_enc_key`. The key and the token are registered with `garmin_redact`; an error text is fixed text, never an exception message, a URL, a response body or a key id; the file sits in `garmin_data/log/`, outside every mirror and backup rule. A new mirror section, backup kind or log line near the Personal modules must not change that: `tests/test_personal_key.py` sections 8, 10 and 11 search every result, log record and error text for the key and fail if it shows up
- **One rule for "the side with more content wins" (v1.7.9.4):** it lives in `garmin_density.py` (a leaf node) and nowhere else. The order of the sources of a day is API (`raw/`), Personal store, export; a tie goes to `raw/`. A new reader that compares two sources of the same day calls `richer()` or `merge_sides()`, never a copy of the rule
- **Marks and entries of Personal days live in the one quality log (O12, decided 2026-12-11, variant A):** a day in the Personal store carries `entry["personal"]` and a pure Personal day an entry with `source` `"personal"`, both in the one `quality_log.json`; the Personal run never changes `quality`, `source`, `write` or `recheck` of an existing entry. A second log with the source chosen in the map is not built (the weighing is in the PROTOKOLL, "Analyse O12"); a mark that an earlier run or import did not set is made good by `catch_up_personal_days()` (v1.7.9.5, block P4d-1)
- **The collector is not changed for Personal days (decision D5, 2026-12-06):** `garmin_collector` treats an entry of source `personal` like any other in the downgrade branch, does not upgrade it like a bulk day (`bulk_upgrade_dates` holds only `source` `bulk`), and `get_archive_stats` counts it like any source. This is pinned as it is (`tests/test_collector.py` blocks (j) and (k), `tests/test_quality.py` "P3c-3 Ist-Stand"); whether the old access should treat `personal` like `bulk` is decided with the A/B switch (P6)
- **The Personal Force-Refetch writes only through the owners (v1.7.9.6, blocks P5a to P5e):** `garmin_personal_force.py` owns no file. `preview()` reads and writes nothing; `commit()` makes no API call and writes the silo and the counter through `garmin_personal_writer` (`force_write_day`, `restore_personal_day_file`, `reset_empty_answer`), `summary/` through `garmin_writer.rebuild_summary()`, the safety copies through `garmin_force_refetch` (`backup/force_refetch/personal/` and `.../summary/`) and the quality-log entry and mark through `garmin_personal_finish` on a log it loads and saves once under `QUALITY_LOCK`. Its imports are pinned (`tests/test_static.py` guard 7f), `garmin_force_refetch` takes the Personal writer only inside its Personal functions (guard 7e), and `garmin_writer.day_winners()` only reads (guard 5j2). A confirmed day is the one case in which an existing `summary/` file is made again (after the safety copies are made); a way back (`restore_personal`, `restore_summary`) puts the secured state back where a copy exists. A new caller does not add a writer: it asks one of these functions
- **The result of a write is never ignored (v1.7.6.1, F-4/F-5/F-6):** `garmin_writer.write_day()` / `write_summary_only()` / `rebuild_summary()` answer `False` when nothing was written — also for a day whose aggregates file cannot be read (a summary without the export's values must not replace a complete one). A new caller counts that as an error of the day (`RuntimeError` inside the existing `except`, or `errors += 1`), never as done. Known open case: `commit_force_refetch()` and `_run_source_backfill()` call `_write_assessed()` and record the entry without looking at the answer (not examined for v1.7.6.1)
- **Resolved summary (v1.7.6.1):** a day with an aggregates file gets `summary/` from the API data plus the export's values (the API data win; a key or field the API lacks or holds empty comes from the export, field by field inside a section and one level deep since v1.7.6.3, F-11; `activities` is left out), `raw/` keeps API data only. Where the two sources define a value differently (floors climbed, sleep duration, minimum/maximum heart rate, the stress block of the day) the API value is used; the differences are listed in `REFERENCE_GARMIN.md`
- **API-Capability-Scan (v1.6.8):** the 15 baseline `fetch_raw()` endpoints
  always run — the capability config can only add optional candidates, never
  disable a baseline endpoint. Candidates are double-gated before joining a
  sync run (`enabled_by_user == True` **and** `status == "found"`), so a
  hand-edited config file cannot activate an unconfirmed endpoint.
  `run_capability_scan()` reuses `quality.QUALITY_LOCK` rather than a second,
  purpose-built lock — it never writes `quality_log.json` itself, but shares
  the Garmin client with the regular sync, and the two must never run
  concurrently.
- **Resolved (v1.6.8 Session 4):** all 19 capability-scan candidate fields
  are now broker-reachable — 6 interpreted into `summary/` fields
  (`body_weight`, `calories_resting`, `hydration_ml`, `endurance_score`,
  `hill_score`, `fitness_age`) via `get()`/`list_fields()`, the remaining
  13 exposed as archived in `raw/` (no value extraction) via the new
  `get_raw()`/`list_raw_fields()` path.
  Custom Dashboard/Explorer additionally gate the 6 interpreted fields by
  `enabled_by_user` (`list_fields(active_only=True)`, "Governance B"). See
  `REFERENCE_GARMIN.md` → "Raw-passthrough fields" and `NOTES_v168_D_01.md`/
  `NOTES_v168_D_02.md` for the full session history.
- **Resolved (v1.6.8 Session F, 2026-08-14):** dedicated test coverage
  added for `garmin_api_capability.py` (`load_config()`/`save_config()`/
  `update_endpoint()`/`reset_config()`/`build_args()`), `run_capability_scan()`,
  the `main()` step-0b entry point, `fetch_raw()`'s `extra_endpoints`
  param, `_fetch_and_assess()`'s `enabled_candidates` → `extra_endpoints`
  construction, `list_fields(active_only=True)`, `garmin_health_map`'s
  `get_raw()`/`list_raw_fields()`, and `health_map`/`gateway_map`'s
  passthroughs of both. `test_local.py` 631→696, `test_dashboard.py`
  464→496. See `NOTES_v168_F_01.md`.
- **Resolved (v1.6.8.1, 2026-08-16):** the inline double-gate
  candidate-selection filter (`enabled_by_user == True` **and**
  `status == "found"`) is extracted into
  `garmin_api_capability.get_enabled_candidates(config)` — a pure
  function, same double-gate condition, no behavior change.
  `garmin_collector.py::main()`'s fetch-loop section now calls it instead
  of inlining the filter; `load_config()` stays in `main()`, still read
  once per sync run inside `quality.QUALITY_LOCK`. 7 new checks added
  (`test_local.py` Section K): both gates satisfied, each gate alone,
  missing endpoint key, empty `endpoints` dict, multiple candidates,
  return order. `test_local.py` 696→703. DEPS scan also flagged
  `app/panel_outputs.py` as a possible shadow-copy — confirmed false
  positive (single-gate display filter, not the sync-time double-gate),
  no change made there. See `NOTES_v1681_01.md`.
- **Resolved (v1.6.9, Block 1a, 2026-08-21):** `garmin_collector.main()`'s
  regular sync fetch loop (Steps 1–9) now has dedicated end-to-end coverage —
  previously `main()` was only exercised via the step-0b Capability-Scan
  branch, never through the actual daily fetch path. New test runs `main()`
  against three fixed dates inside the existing `_TMPDIR` sandbox (`api.login`/
  `api.get_devices`/`api.fetch_raw` mocked, everything else — quality log,
  writer, validator, sync — real), covering all three outcomes in one pass:
  a clean `high` day (write confirmed on disk), a validator-`critical` `failed`
  day (write confirmed skipped, `recheck=True`), and a downgrade rejection
  (pre-existing `high`/`bulk` entry kept over a fresh, lower-ranked fetch) —
  the first test to exercise the downgrade guard (line 93 above) inside the
  real fetch loop rather than via the isolated `_check_downgrade()` unit
  tests (Section 15). `test_local.py` 703→716. See `NOTES_v169_01.md`.
- **Added (v1.7.1.7, 2026-08-31/09-01):** Force-Refetch mechanism — a
  deliberate, user-initiated opt-in to re-fetch a single day that two
  existing guards otherwise protect against overwriting
  (`garmin_sync.get_local_dates()`'s local-file presence check;
  `garmin_source_quality.compare_source()`'s freeze-when-present guard).
  Both guards remain fully intact for the normal sync path — Force-Refetch
  adds a `force` bypass parameter, it does not weaken either guard's
  default behavior. Two-phase design in `garmin_collector.py`
  (`run_force_refetch_preview()` / `commit_force_refetch()`) — considered
  and rejected a one-shot write-then-restore model, because reverting after
  writing would have to unwind four silos at once (`source/`,
  `raw/`+`summary/`, `quality_log.json`, backup ZIP); splitting fetch+compare
  from commit means nothing outside `source/` is touched until the user has
  confirmed the before/after comparison. New Sole-Write-Authority module
  `garmin_force_refetch.py` (snapshot + restore, `source/` only for the Build A pair; the Personal pair of v1.7.9.6 is described under "The Personal API run" — `raw`/
  `summary` are derivable from `source` for the API origin). `get_local_dates()`
  deliberately NOT extended with a `force_dates` parameter — the orchestrator
  calls `_fetch_and_assess()` directly per date (same pattern as
  `_run_source_backfill()`), never routes through `main()`/the `missing`
  calculation, keeping the normal sync path's complexity (device history,
  `_check_downgrade()`, bulk-upgrade candidates, `MAX_DAYS_PER_SESSION`)
  completely unchanged and untouched by this feature. Field-level comparison
  (`quality/_fieldhash.py::compare_source_fields()`, new `KNOWN_FIELDS`
  constant in `quality/_assess.py`) is a label diff plus a per-field SHA-256
  hash diff — a label alone is too coarse, since two different payloads can
  coincidentally share a label. GUI (calendar dialog, confirmation flow)
  deferred to a later session. See `KNOWN_ISSUES.md` for the resolved entry
  and the two follow-up notes it left behind (`backfill_raw()`/
  `backfill_source()` name-check pattern unchecked; `garmin_writer.py`
  raw/summary atomicity gap now more relevant since Force-Refetch touches
  deliberately-risky days). (v1.7.8.2: `write_day` now writes both temporary files first and swaps raw before summary through `atomic_io`; the gap between the two swaps stays, and it can be up to 1 s long when a swap has to wait for a locked file.)
- **Resolved (v1.7.3):** `_run_bulk_field_backfill()` is a deliberate
  exception to the `_write_assessed()`-only-after-downgrade-check
  invariant above — it never calls `_write_assessed()`/`_check_downgrade()`
  at all. Instead every top-level raw key from the fresh fetch is merged
  additively into the existing `raw/` file via `garmin_merge.merge_field()`
  (never overwrites a non-empty value), which cannot downgrade a field by
  construction — a separate downgrade check would be redundant. Found live:
  bulk and api use incompatible raw shapes for fields bulk already
  populates (e.g. `stress.restDuration` vs. `stress.restStressDuration`),
  so a full-day replace (the mode's first, superseded implementation)
  could silently downgrade such a field even though the day's overall
  quality label never regressed. New generic give-up mechanism,
  independent of the existing day-level `attempts`/`recheck` bookkeeping:
  `quality.record_field_backfill_failure()` (single field) /
  `record_field_backfill_failures()` (batched — one persist/backup call
  for several fields, not one per field) increment
  `entry["field_backfill_attempts"][field]`; `timer_run_steps_backfill()`
  and the new `timer_run_bulk_field_backfill()` both read it via
  `FIELD_BACKFILL_ATTEMPT_LIMIT = 2` (mirrors `bulk_recheck`'s existing
  day-level "2 attempts, then final" pattern). See
  `changelog/anchor_delivery_bulk-field-backfill-additive-merge-fix.md`
  and the two anchor-deliveries preceding it for the full diagnosis
  history (live-verified, including a full `mirror.gla` restore
  specifically to re-run the days first touched by the superseded
  full-replace implementation).
- **Resolved (v1.7.4.0.4, 2026-10-06):** six gaps a mutation test pinned
  as current behaviour in v1.7.4.0.3 are now actually fixed, each with
  an extended test contract (not just "doesn't break"). Quality-log
  recovery: `_load_quality_log()` saves and tries to restore an
  unreadable file instead of silently starting empty, and now checks
  every entry's `date` on *every* load (not just once in `main()`) —
  moved here deliberately so the warning survives an independent call,
  e.g. the Archive Info panel's own refresh ("Variante B", chosen over
  a `main()`-local patch for exactly that reason). Found and fixed in
  the same pass: `_compute_checksum()` computed `source` before vs.
  after migration defaults were applied, causing a false mismatch (and
  a spurious restore) for any entry without an explicit `source` field —
  previously masked because `backup_quality_log()` always overwrote the
  monthly snapshot unconditionally; the new data-loss guard (below)
  surfaced it. Backup: `backup_raw()`/`backup_source()`'s Force-Refetch
  branch now actually runs (previously dead — see `REFERENCE_GARMIN.md`);
  `backup_quality_log()` refuses to overwrite a snapshot with less than
  half its day count. Collector: a negative `MAX_DAYS_PER_SESSION` is
  rejected instead of silently reaching `missing[:-1]`; a day can no
  longer be counted in both the saved and the error tally; `main()`
  tolerates an unparseable quality-log date instead of crashing before
  login. GDPR import (`run_import()`): downgrade protection now uses
  `_check_downgrade()` for every source, not just `source == "api"`
  (previously an existing `legacy`/non-API day with intraday data could
  be silently replaced by the export's aggregate-only version); date
  validated before any write (`except (ValueError, TypeError)` — a
  non-string date from a malformed entry used to crash it); stop event
  actually checked (`_is_stopped()` was registered but never read).
  `garmin_import.py`'s four bulk-entry loops tolerate a malformed
  (non-object) entry instead of aborting the whole generator. Schema
  migration: `_run_schema_migration()` now uses the new
  `write_summary_only()` — `raw/` is genuinely untouched, not just by
  convention (the log line/docstring claim was previously not quite
  true). Full detail per fix: `changelog/anchor_delivery_v1741-*.md`
  through `anchor_delivery_v1746-*.md`; decisions and the two
  self-found bugs above: `PROTOKOLL.md`, Baustein 6 and 8.

---

## garmin_app.py (Target 1 + 2)

Desktop GUI built with PyQt6. Target 2 is distributed as a PyInstaller `.exe` — `scripts/` must stay next to it at runtime.

### Key design decisions

**Script execution** — scripts run as subprocesses via locally installed `python.exe`. `_find_python()` searches PATH and common Windows install locations. `build_env_dict()` sets all `GARMIN_*` ENV variables before launch.

**Configuration** — all config passed via `os.environ`. `build_env_dict()` builds the full env dict from UI settings. No source patching, no temp files.

**Password security** — stored in Windows Credential Manager via `keyring`. Never written to disk. Passed to subprocesses via `GARMIN_PASSWORD` env var only.

**Token persistence** — after first SSO login, `garmin_security.save_token()` encrypts the OAuth token with AES-256-GCM. Library writes `garmin_tokens.json` to `GARMIN_TOKEN_DIR` — `save_token()` reads, encrypts, writes `.enc` (through `_write_encrypted()`, atomic), removes dir. On subsequent runs `garmin_api.login()` takes the decrypted token from `garmin_security.read_token_json()` — a string in memory — and hands it to the library as a JSON string: nothing is written to disk and the library keeps no token store path (v1.7.8.3; before, `load_token()` wrote the plaintext file back for the library and removed it after the login). The encryption key is stored in WCM under `GarminLocalArchive / token_enc_key`.

**Token renewal (v1.7.8.3, issue #25)** — `garminconnect` renews the token pair (access + refresh token) by itself, at login and before a request when less than 15 minutes are left and after a 401; Garmin invalidates the old refresh token at that moment. Everything that makes sure the new pair reaches `garmin_token.enc` is in two places: `garmin_api.persist_token_if_changed(client)` (compares the client's pair, `client.client.dumps()`, with the one it started with; state in the attribute `_gla_token_state` on the client object, no module state) and `garmin_security.save_token_json()` (encrypts and writes, never raises). `persist_token_if_changed()` runs after `client.login()`, after the probe call, before the `blocked` event on 429/403, and in the `finally` of `api_call()` — so on every way out. Things to keep in mind when changing this:
- **Never let a save stop the sync.** Both functions catch everything; a failed save is reported at the first failed try of a pair (warning + event `refreshed` / `token_refresh_save_failed`), retried at the next checks up to `_TOKEN_SAVE_ATTEMPTS` (3), then given up for that pair. A login-only caller (the connection tests) checks a pair twice at most, which is why the first failure is the reported one.
- **Do not log or store a token value.** Log lines and events carry fixed texts, the exception type and text, and at most 100 characters of detail; `tests/test_api.py` section 4m and `tests/test_security.py` section 7d check that no token text appears.
- **Pass the token to the library as a JSON string, not as a path.** With a folder path the library keeps `_tokenstore_path` and writes the plaintext back after a renewal (this was the second bug of issue #25). Path 3 (SSO) still logs in with the folder, so there a renewal re-creates `garmin_tokens.json` until the next `login()` removes the folder — a known limit.
- **A new call site that uses the client directly** (outside `api_call()`) does not check the pair; a renewal there is saved at the next `api_call()` or `login()`. If such a call can run long on its own, call `persist_token_if_changed(client)` after it.
- **`garminconnect` has a minimum version but no upper bound** (`requirements.txt`), so a new release can still change it, and `client.client.dumps()` is a library detail. The minimum (checked by `tests/test_variant.py`) makes pip stop on a Python that is too old: `garminconnect` needs Python 3.12+ since 0.3.3, and without the minimum pip silently installs an old version. `tests/test_api.py` section 4m has a canary that runs against the installed library (no network): it checks that `Garmin.login` still takes the `tokenstore` argument, that the inner client has `dumps()` and `loads()`, that `dumps()` returns the pair `loads()` was given, and that a client loaded from a JSON string has no token store path — and fails (not skips) when one of these no longer holds. A red canary after a library update means: read what changed in `garminconnect/api/base.py` and `client/tokens.py` before changing anything here.
- **Reading the result of a real run:** `refreshed` / `token_refresh_saved` entries in `garmin_token_log.json`, `valid` / `token_reused` on the next day without an `invalidated` in between. A `refreshed` entry with `token_refresh_save_failed` means the pair was lost for the next run (the next login needs SSO and MFA).
- **The watch line (v1.7.8.4).** After a successful login `garmin_api._log_token_watch()` writes one INFO line, `Token watch active — pair unchanged since login` or `... pair renewed and saved at login`, so the fix shows in the first run. It only reads the state of the client (`start`, `saved`, `pending`, `given_up`, `error_logged`) and must stay silent whenever a warning already says that the pair is not saved or could not be checked — "unchanged" would be untrue there. It runs inside the `try` block of `login()`, where an exception would count as a rejected token and invalidate the saved token, so it must not raise (it reads with `.get()`). The event log is not extended on purpose.

**Pitfall — lazy cfg in garmin_security:** `garmin_config` is imported lazily inside each function, not at module level. Reason: the GUI sets `GARMIN_OUTPUT_DIR` and calls `importlib.reload(cfg)` after the module is first imported — a module-level import would freeze the wrong path. Any future function added to `garmin_security.py` that needs `cfg` must follow this pattern: `import garmin_config as cfg` as the first line of the function body, never at module level.

**Stop button** — `self._active_proc` holds subprocess reference. `_stop_collector()` calls `proc.terminate()`, waits 5s, then `proc.kill()`.

**Background Timer** — daemon thread with priority mode: **Bulk Recheck** runs first as long as candidates exist (`source=bulk` + `recheck=True` + ≤130 days, not given up), oldest first — no random selection. Once exhausted, cycles through Repair → Quality → Fill. Repair re-fetches `failed` days, Quality re-checks `low` days, Fill fetches completely missing days. Each normal mode draws a random subset. Timer pauses during manual sync and resumes afterwards. Since v1.7.9.1 Bulk Recheck is outside the rotation and leaves the cycle position alone, and Repair, Quality and Bulk Recheck skip days the catch-up gave up.

**Thread safety** — timer threads carry a `generation` integer. `_timer_generation` increments on Start/Stop — stale threads exit immediately.

---

## garmin_app_standalone.py (Target 3)

No subprocesses — runs collector in a thread via `_run()`. The settings go through `garmin_app_controller.apply_env()`, which also reloads `garmin_config`; without the reload the first sync ran with the default values (fixed in v1.7.9.9). A value that cannot be used starts nothing. After the run the environment, the configuration and the stop signal in `garmin_api` are put back. Uses `importlib` to load modules dynamically from `sys._MEIPASS/scripts/`. Stop handled via `module.main(stop_event=ev)` — the collector registers the event with itself and `garmin_api` via `set_stop_event()`. No `module.__dict__` injection (v1.5.6.3).

---

## `test_local.py`

> **Since v1.7.4.0.2 the sections below live in one file per module** (see `MAINTENANCE_GLOBAL.md`, "Test suite"); the numbers and letters (1–16, A–L, 4b–4m) are the historical section labels, still used in test comments and the changelog. Mapping: 1, 2, 8 → `test_basics.py`; 3 → `test_normalizer.py`; 4, 4b–4e, A → `test_quality.py`; 4f, B, F → `test_backup.py`; D → `test_source_writer.py`; 4g, C, C2, C3 → `test_container_mirror.py`; 4h, C4 → `test_import_mirror.py`; 4i, 4j, 6, 15, E, E2–E5, 16 → `test_collector.py`; 4k and Fix 3 → `test_garmin_import.py`; 4l, 4l2, 4m, J → `test_api.py`; K → `test_api_capability.py`; H → `test_live_fetch.py`; 5, 5b, 10 → `test_writer.py`; 7, 7b–7d → `test_security.py`; R → `test_redact.py`; 9, 9b, 14 → `test_validator.py`; G → `test_silo_check.py`; I, I2 → `test_silo_repair.py`; L → `test_force_refetch.py`; 11, 12, 13 → `test_local.py` (cross-module).

`compare_source` truth table (8 checks — +2 für unreadable→skip_warn, v1.6.0.4.9)
`unlock_meta` / `fulfill_order` / `detect_source` error-path tests (18 checks — v1.6.0.4.9.3)


```bash
python tests/test_local.py
```

### What is tested

1. `garmin_config` — ENV parsing, path derivation, constants
2. `garmin_sync` — all three sync modes, `date_range()`, `get_local_dates()`
3. `garmin_normalizer` — `normalize()`, `safe_get()`, `_parse_list_values()` (dict-key lookup for list-of-dicts, positional index for list/tuple items — the latter fixed in v1.7.1.13, Issue #6, previously always read `item[1]` regardless of the index passed), `summarize()` (HRV `lastNightAvg` primary key, no fallback — v1.7.1.13, Issue #8; `blood_pressure` section added — six scalars from `get_blood_pressure`'s daily aggregate plus a derived `worstReading` object, same-category tiebreak on chronologically latest measurement — v1.7.1.14, Issue #7). `CURRENT_SCHEMA_VERSION` 3 → 4 alongside the new section (purely additive, but bumped so the self-healing/schema-migration loop regenerates already-archived summaries from `raw/` automatically)
4. `garmin_quality` — `high`/`standard`/`failed` labels (v1.5.7), upsert, round-trip, migrations, thread safety, device_id fields, field-level parseability guard (F8, v1.6.5.8 — malformed intraday arrays no longer labeled `high`; `field_downgrades` recorded and removed again on clean re-assessment). `body_battery`'s real `[ts,status,value]`/`[ts,status,value,extra]` triplet shape now correctly reaches `"high"` (v1.7.1.13, Issue #6 — regression-guarded against the `dict_key=1` path and short-tuple inputs). `hrv` field quality label reads `hrvSummary.lastNightAvg`, no fallback (v1.7.1.13, Issue #8)
5. `garmin_writer` — `write_day()`, file content, `read_raw()`
6. `garmin_collector` internals — `_fetch_and_assess()` tuple, `val_result` structure, `set_stop_event()` distribution to `garmin_api` and bilateral clearing (v1.5.6.3), `run_import()` quality-failed counting (Fix 3, v1.6.5.8 — `quality: "failed"` days counted in `failed`, not `ok`; tested via mocked `garmin_import.load_bulk()`). `main()`'s regular Steps 1–9 fetch loop — ok/failed/downgrade in one pass, mocked `api.login`/`api.get_devices`/`api.fetch_raw` against the real quality log + writer inside `_TMPDIR` (v1.6.9, Block 1a — see Invariants below)
7. `garmin_validator` — schema load, all issue types, status escalation
8. `garmin_writer` — `read_raw()` edge cases, `_should_write()`, `_is_stopped()`
9. `garmin_validator` — schema load, all issue types, status escalation, Fail-Closed when schema absent (v1.5.6.3)
10. `garmin_security` — AES key derivation, `save_token()` / `read_token_json()` round-trip, wrong key, clear (sections 7, 7b); the token event log, the MFA block (7c); `save_token_json()` and `read_token_json()` (7d, v1.7.8.3): the stored file layout, the atomic swap through `write_atomic` (soft `fsync`, five attempts; a failing swap leaves the stored token untouched and no `.tmp`), no token text in any event or log line, a failed save reported with `report_failure=True` and only as a debug line with `False`, the warning saying that a retry follows (v1.7.8.4); section 7 also checks that `load_token()` no longer exists
10b. `garmin_api` token renewal (`test_api.py` section 4m, v1.7.8.3) — a pair renewed inside `login()`, inside the probe call or during the sync (`api_call()`, also after a 429, a stop request and an interruption that is no `Exception`) is saved once and in order; an unchanged pair saves nothing; one changed token of the two counts as a new pair; a failing save never stops the login or the sync and is reported at the first try (`[True, False, False]` per pair, a login-only caller `[True, False]`); clients without state (a `MagicMock`, a plain object) are left alone; the log hygiene check; and the canary against the real installed `garminconnect`; since v1.7.8.4 also the INFO line after a login (`_log_token_watch()`: once, "unchanged" or "renewed and saved", after the line `Login via saved token`; the same line after an SSO login; silent when a renewed pair is not saved, when nothing can be watched, when a check failed, when the probe or the login fails; the function on its own with every state)
11. `garmin_utils` — `parse_device_date()`, `parse_sync_dates()`, `extract_date_from_filename()`
11. `INVARIANTS` — `fetch_raw` return type, `_process_day` tuple length, write-only ownership
12. `ROBUSTNESS` — empty raw, corrupt JSON, stop event, non-dict input
13. `PIPELINE_E2E` — full day through pipeline: write → quality → read
14. `v1.4.3` — value range validation, downgrade logic
15. `_check_downgrade` — all edge cases
16. `_run_self_healing` — schema version bump, status improvement
A. `garmin_quality` v1.5.1 — checksum, backup trigger, integrity warnings
B. `garmin_backup` — raw backup, consolidation, quality log snapshot, restore, integrity check, own downgrade guard in `restore_raw_days()` (Fix 2, v1.6.5.8 — `skipped_already_current` when an existing file is already at `"high"` quality). v1.7.5.6 (`test_backup.py` 4f3/4f4, both modules via `_BK_KINDS`): a rewritten day replaces its ZIP entry right away through `backup_raw()`/`write_day()` (and `patch_source_field()` for source), unchanged content leaves the ZIP byte-identical; `check_*_stale_backups()`/`refresh_*_backups()` — changed ZIP entry, same-size/other-content (CRC32), changed copy in the open month folder, no backup at all (not counted), identical (nothing), two months in one run, invalid file (broken JSON, list, for raw a wrong `date`) reported and not copied, copy failure counted, missing folders, unreadable ZIP; the collector step 3d in `test_collector.py` (runs once per store, also with a cancelled login or a login error, a failing check/refresh is a warning, the import mode returns before it). One check per write path pins that the monthly ZIP holds the rewritten day (each first moves the day into the ZIP, then runs the path): steps backfill (E2) and bulk field backfill (E5) in `test_collector.py`, mirror import in `test_import_mirror.py`, silo repair #3 and #7 in `test_silo_repair.py`; the collector helper reads the ZIP entry after the next consolidation, which is what exposes a stale backup. The old checks "file stays in the month folder" and "existing ZIP entry is kept" were turned around on purpose, in `test_backup.py`, `test_local_context.py` and `test_garmin_import.py`. v1.7.6.2.1: the module functions are thin shells over `garmin_backup_common`, so these checks also pin the wiring (names, return keys, the module's logger — `_blogged` swaps the module's `log`); the `testzip` patches count calls (check before the append, after it, of a rebuilt ZIP) and follow the order of the shared flow; the one `_zip_contains` probe patches `garmin_backup_common.zip_contains`
C. `garmin_mirror` — `is_reachable`, `run_mirror` → container, `is_container`, `garmin_token` exclusion. `device_table.json` in `quality_log`-Section (pack + restore). T2 Hidden-Import-Fix (`cryptography.hazmat.primitives.kdf`). `garmin_import_mirror._restore_device_table` puts the table of a container back with a plain `write_bytes` (not atomic, not through `garmin_quality`: a documented exception to the sole write authority; tested in `test_import_mirror.py`).
C2. `garmin_container` — `unlock_meta`: happy path + wrong password + missing file + non-container + tampered HMAC (10 checks). `fulfill_order`: roundtrip + wrong password + empty order (5 checks). (v1.6.0.4.9.3)

**Steps Intraday Foundation + Backfill (v1.6.3):** `steps_series` in `garmin_map._FIELD_MAP`
(covered in `test_dashboard.py`, not here — see `MAINTENANCE_DASHBOARD.md`). In this suite:
`assess_quality_fields()` — `steps` field high/medium/failed (3 checks, Section 4).
`garmin_merge.merge_field()` — additive merge, no-overwrite, non-dict guard (6 checks).
`garmin_source_writer.patch_source_field()` — file patch, log annotation, no-op on
missing source file (6 checks). `_upsert_quality()` / `record_attempt()` —
`backfilled_fields` parameter, additive merge across calls (4 checks). Section E2:
`garmin_collector._run_steps_backfill()` — no-op on empty `SYNC_DATES`, correct
`api.api_call()` invocation, merge result in `raw/`, `backfilled_fields` + `fields`
recorded, stop-event respected, per-day error resilience, `write_day()` failure and
the generic `except Exception` path both increment `field_backfill_attempts.steps`
(v1.7.3 — previously only two of four failure paths were tracked, found while
live-verifying the give-up limit), plus a downgrade-guard case where `write_day()`
succeeds but `record_attempt()`'s `quality_log` update is itself silently blocked
by `_upsert_quality()`'s day-level downgrade guard — the success path still
increments `field_backfill_attempts.steps` in that case (found via an external
diagnostic tool after the rest of this section was written) (16 checks).

C3. `garmin_import_mirror` — `detect_source`: container / nonexistent path / plain folder (3 checks). (v1.6.0.4.9.3)
D. `garmin_source_writer` + `garmin_source_quality` (v1.6.0.2 / v1.6.0.4.6) — `SOURCE_DIR` + `SOURCE_API_LOG` path derivation, `write_source` round-trip + overwrite + error cases (None/str input), `update_log` round-trip + overwrite + multi-date + `intraday_present`. `assess_source` (5 checks), `compare_source` truth table (6 checks), `assess_source_from_file` (2 checks), `write_source` guard behavior — skip + skip_warn (4 checks), `update_log intraday_present` (3 checks). Leaf-Node AST check migrated to `garmin_source_quality` (stdlib-only).
E. `garmin_collector._run_source_backfill` (v1.6.0.3) — no-op when `SYNC_DATES` empty, fetch called with correct date when `SYNC_DATES` set, stop event respected, per-day error does not crash loop.
F. `garmin_backup_source` (v1.6.0.4) — `SOURCE_BACKUP_DIR` path derivation, `backup_source` round-trip + missing source → False, monthly dir write, `_consolidate_source_months` ZIP + skip current month, `backfill_source` copy + idempotent, `check_source_backfill_needed` count, `_zip_contains`, Leaf-Node AST check. v1.7.5.6: a changed source file replaces its ZIP entry, `check_source_stale_backups`/`refresh_source_backups` (same cases as for raw, see B), `patch_source_field` backs up the patched file and a failing backup does not fail the patch.
G. `garmin_silo_check` (v1.6.0.4.7) — result structure (all keys, totals/counts sub-keys, checked_at format), clean-silo baseline (isolated tmpdir), all four check categories (#1 raw without quality, #3 source without raw, #5 summary without raw, #7 raw without summary), counts match list lengths invariant, finding lists contain date objects, Leaf-Node AST check.

H. `garmin_live_fetch` (v1.6.5, extended v1.7.1.14) — `_ENDPOINTS` structure
(10 entries: 8 always-on baseline incl. `get_hrv_data`, plus `get_blood_pressure`/
`get_body_composition` gated behind `capability_gate` — the tuple shape grew a
third element for this, `(method, key, capability_gate)`), `fetch_live()` success
path (all baseline endpoints, `live.json` written correctly; gated endpoints
skipped rather than attempted when not `enabled_by_user`, verified not counted
against the success ratio via the new `attempted_count`), partial-failure
path (one endpoint fails, rest still written, no crash), three login paths (error,
cancelled, own-login reusing an existing client), `progress` callback (messages
received per attempted endpoint + completion, scoped to baseline-only entries
in the test scenario where the capability config is absent; default no-op
backward compatible), `_write_live()` directory creation. Since v1.7.9.9 also: no endpoint answers
(nothing written, `ok False`), a 429 ends the fetch, the own stop signal is
removed and a foreign one is left alone. Count: `METRICS.md`.

I. `garmin_silo_repair` (v1.6.5.7, extended v1.6.5.8) — return structure
(`ok`/`failed`/`items`), empty-`fresh`-dict no-op, category #5 (orphan
summary) full round-trip: file present → unlinked + `status: "repaired"`,
file already gone → `status: "gone"`. Category #1's remaining edge case
(non-empty `raw_without_quality`, silent-skip on a corrupt raw file, true
error on a failed `_save_quality_log()`) and #3/#7's replay path (against a
`normalize()`-capable raw-data fixture derived from a real archive file)
closed in v1.6.5.8 (Netz 2) — see `tests/fixtures_netz2.py` for the fixture
generators and `NOTES_v1658.md` for the full diagnosis history. v1.7.6.1: a day
with export data (`bulk/aggregates`) — #5 never lists it, #7 rebuilds its
summary with `rebuild_summary()`, #3/#7 write the resolved summary, and a
`write_day()` that wrote nothing is an `error` of the day (F-4); `regenerate_raw.py`
has its first test.

**Netz 3 (v1.6.5.7) — error-visibility regression tests, folded into
existing sections rather than new ones** (see `CHANGELOG.md` v1.6.5.7 for
the full module-by-module list): Section C — `run_import_mirror()`
wrong-password and unknown-source cases now assert an `error` field is
present, not just `ok=False`. Section B — `check_raw_integrity()` asserts
`error is None` on success and set on a corrupt `quality_log.json`;
`restore_raw_days()` asserts the new `errors` dict carries a reason.
Section 10 — `get_enc_key_status()` mocked WCM success/failure, `get_enc_key()`
wrapper behaviour unaffected; `clear_token()` mocked WCM failure asserts
`False` instead of the previous unconditional success. Section 6 —
`read_summary()` missing-file case; `_run_schema_migration()` missing-summary
case asserts no crash.

L. **Force-Refetch (v1.7.1.7, Session 4, 2026-09-01)** — full coverage for
Bausteine 1–5, previously manual-only (single real end-to-end run against
the Garmin API, see `NOTES_v17117.md` "Session-Abschluss (2026-09-01)").
`test_local.py` 716→780 across four anchors:
- `compare_source_fields()` (`quality/_fieldhash.py`, via the
  `garmin_quality` facade) — identical dicts, single-field diff, field
  absent on one side, nested key order irrelevance (`sort_keys=True`),
  unserializable value (`repr()` fallback), `None`/`None` input.
- `garmin_source_quality.compare_source(force=True)` — all four
  existing/new combinations forced to `"write"`, regression check that
  `force=False` leaves the existing truth table untouched.
- `garmin_source_writer.write_source(force=True)` — bypasses the
  freeze-when-present guard against a real high-res file; `force=False`
  regression check confirms the guard still holds.
- `garmin_force_refetch.snapshot_source()` / `restore_snapshot()` —
  `had_prior_data` True/False, snapshot content round-trip, restore with
  and without an existing snapshot. **Documented finding, not fixed this
  session:** `restore_snapshot()` does not delete the snapshot file it
  restores from — asserted as current behaviour (not a bug) so a future
  intentional change shows as a visible diff here, not a silent
  regression; relevant once the deferred Restore GUI is built (see
  `KNOWN_ISSUES.md`).
- `garmin_collector.run_force_refetch_preview()` — no-prior-file case
  (`had_prior_data=False`, `quality_before="failed"`), real field
  difference against an existing `source/` file, per-day exception
  isolation (one day's fetch failure does not stop the rest), stop-event
  mid-list abort.
- `garmin_collector.commit_force_refetch()` — confirmed + `"high"` (write,
  `record_attempt()`, both backups called with `force=True`), confirmed +
  `"failed"` (`_should_write()` still blocks the write, entry still
  recorded), **the previously-never-exercised reject path**
  (`restore_snapshot()` called for real, both with and without an
  existing snapshot — `"no snapshot to restore"` surfaced instead of a
  crash), a preview entry that already carried an `error` (`skipped_error`,
  no crash on the missing `_normalized`/`_summary`/etc. keys), a mid-batch
  exception on one date (`skipped_error` for that date, the rest still
  commit), and a regression check that `_check_downgrade()` is never
  called for confirmed dates (deliberate bypass, see
  `commit_force_refetch()` docstring).
- `garmin_collector._start_force_refetch_log()` /
  `_close_force_refetch_log()` — file creation under
  `LOG_FORCE_REFETCH_DIR`, handler DEBUG level, rolling-limit pruning.
  Two test-harness pitfalls surfaced and were worked around, not found in
  the production code: (1) the log filename has second-resolution
  (`strftime %H%M%S`), so calling the function in a tight loop collides
  on the same file — the rolling-limit check instead pre-creates distinct
  files with controlled `mtime`s and triggers one real close to exercise
  the prune step; (2) `test_local.py` calls `logging.disable(logging.CRITICAL)`
  at the top of the file — a global cutoff that overrides any per-logger
  level, so the DEBUG assertion must also call
  `logging.disable(logging.NOTSET)` before raising the root logger's own
  level, and restore both afterwards.
- `garmin_api.api_call()` — `label=""` falls back to the method name in
  the new debug log line without a format-string error, both on success
  and on an exception.

`test_qt_app.py` 73→79 — `panel_archive.py::_get_quality_by_date()`
(missing file → `{}`, date→label map from a real `quality_log.json`,
`category`-key fallback, an entry missing `date` skipped rather than
crashing, corrupt JSON → `{}`, missing `"days"` key → `{}`). Same category
as the existing `_check_failed_days_popup()` coverage — a pure data
lookup, not a GUI interaction — not an exception to "GUI is not
automated" below.

`test_static.py` — three findings from Baustein 5 fixed in the same
session, not GUI-behaviour related: unused `QSizePolicy` import in
`dialog_force_refetch.py` (ruff); `SHARED_SCRIPTS` manifest missing the
three new files from Bausteine 3–4 (`app/dialog_force_refetch.py`,
`garmin/garmin_force_refetch.py`, `garmin/quality/_fieldhash.py`); one new
silent `except: pass` handler in `garmin_backup.py`'s force-replace
tmp-ZIP cleanup (Baustein 2, `anchor_delivery_17117-04`) — resolved with a
`log.debug()` instead of `pass`, restoring the Baseline-0 guarantee
without changing behaviour (the underlying error was already surfaced via
the enclosing `log.error()` one level up).

M. **Background Timer — Bulk Field Backfill + Steps Backfill fixes (v1.7.3).**
Closes the structural gap `garmin_import.load_bulk()` leaves in `hrv`/
`spo2`/`body_battery`/`respiration`/`training_status`/`race_predictions`/
`max_metrics` regardless of the day's age, live-verified against the real
archive (including a full `mirror.gla` restore) — see
`changelog/anchor_delivery_bulk-field-backfill-additive-merge-fix.md` for
the full diagnosis/fix history.
- `quality/_maint.py` — `record_field_backfill_failure()` (single field,
  persists immediately) and `record_field_backfill_failures()` (batched —
  added after a live run showed the singular function triggering 7-8
  redundant `quality_log.json` writes per bulk day). Both generic,
  independent of the existing day-level `attempts`/`recheck` mechanism.
- `garmin_app_controller.timer_run_steps_backfill()` — filter changed from
  key-presence (`"steps" not in fields`) to value comparison
  (`fields.get("steps") == "high"`); 140-day window removed (the
  underlying "Garmin degrades intraday data after ~135 days" assumption
  was refuted on 2026-09-26. Reason: a live re-fetch of a 2.7-year-old
  bulk day returned its steps intraday array fully intact, so Garmin does
  not delete or thin out older data; see
  `changelog/anchor_delivery_bulk-api-backfill-diagnose.md`), replaced by
  the new `FIELD_BACKFILL_ATTEMPT_LIMIT = 2` give-up threshold.
- `garmin_collector._run_steps_backfill()` success path — found via an
  external diagnostic tool run after the rest of this section shipped:
  `record_attempt()` can itself be silently blocked by
  `_upsert_quality()`'s day-level downgrade guard even though
  `write_day()` already succeeded (freshly assessed whole-day label
  ranks below the entry's stored label, e.g. an already-inconsistent
  archive state) — `steps` then exists in `raw/` but `quality_log.json`
  never reflects it, and the day is re-selected as a candidate forever.
  The success path now re-reads the entry right after `record_attempt()`
  and counts it as a failed attempt too if `fields["steps"]` didn't
  actually land as `"high"` — see
  `changelog/anchor_delivery_steps-backfill-downgrade-guard-fix.md`.
- `garmin_app_controller.timer_run_bulk_field_backfill()` (new) —
  candidate filter tests, all-fields-`"high"` exclusion, `api`-source
  exclusion, attempts-limit exclusion, mixed-fields-still-open inclusion
  (Section 23, `test_app_logic.py`).
- `garmin_collector._run_bulk_field_backfill()` (new, Section E5,
  `test_local.py`) — the actual regression test: an existing non-empty
  raw field (bulk-shaped `stress`) is never overwritten by a fresh fetch
  with a different value; a field bulk never had is merged in additively;
  a field untouched by the fetch response stays exactly as-is; batched
  attempts-recording verified via a spy on the real
  `record_field_backfill_failures()` (confirms one call covering all open
  fields, not one call per field); error path records attempts for all
  still-open fields.

N. **Resting-HR repair (v1.7.5.7, removable).** The GDPR import had stored the
export's 7-day average as the resting heart rate of the day; new imports take
the day value, and `garmin_repair_resting_hr.py` corrects days already
archived (values from `source/`).
- `test_garmin_import.py` — `parse_day()` takes the day value, keeps the
  average as `lastSevenDaysAvgRestingHeartRate`, an absent day value stays empty;
  `normalize()`/`summarize()` carry it through (4 checks that turned the old
  behaviour around).
- `test_quality.py` — `touch_last_checked()` (4 checks: only `last_checked`
  changes, the log checksum stays, unknown day not created, never saves).
- `test_repair_resting_hr.py` — detection, repair of all value cases
  (different, equal, no day value, not a number), summary, quality log (only
  `last_checked`, checksum, one save), backup ZIP, lock, second run, dry run,
  failing days, stop, interruption, changed meanwhile, explicit folders,
  scheduler hint, and the shared quality log of the caller.
- `test_collector.py` section 4u — step 3e: only `"1"` starts it, the variable
  is removed when read, before the login, after migration and backup refresh,
  errors are warnings, import mode returns before it, and an end-to-end run in
  which the repair is followed by a save of the run's own log (the repaired
  day keeps its `last_checked`).
- `test_qt_app.py::TestRestingHrRepairHooks` — the popup (no folder, nothing
  to correct, Yes, No, days without an original, scan error) and the trigger in
  `run_collector()` for the four combinations with the schema migration.
Checked on a copy of a real archive and then on the real archive itself, see
`CHANGELOG.md`.

**Removal list** — everything that belongs to the repair carries the marker
`RESTING-HR-REPAIR v1.7.5.7` (grep for it; the same list is in the docstring of
the module):
1. `garmin/garmin_repair_resting_hr.py` and `tests/test_repair_resting_hr.py`.
2. `compiler/build_manifest.py` — the `SHARED_SCRIPTS` entry, the
   `SCRIPT_SIGNATURES_BASE` entry of the module and `"def _run_resting_hr_repair"`
   in the collector's signatures.
3. `run_tests.ps1` and `tests/conftest.py` — the test file entry.
4. `garmin/garmin_collector.py` — the section "Resting-HR repair"
   (`_run_resting_hr_repair()`) and step 3e in `main()`; in
   `tests/test_collector.py` the blocks "main resting HR repair" (section 4u and
   the end-to-end block).
5. `app/panel_archive.py::_check_resting_hr_repair()` and the three lines in
   `app/outputs/sync.py::run_collector()`; `tests/test_qt_app.py::TestRestingHrRepairHooks`.
6. `scheduler/daily_update.py` — `_check_resting_hr_repair()` and step 4b.
7. Docs — the module section, the exception row, the `_run_resting_hr_repair`
   row and the invariant bullets in `REFERENCE_GARMIN.md`, the three bullets
   in `REFERENCE_INVARIANTS.md`, the variable row and the tree line in
   `REFERENCE_GLOBAL.md`, the module and test rows in `MAINTENANCE_GLOBAL.md`,
   the owner row in `GLA_GUIDELINES.md`, this section and the section in
   `USER_GUIDE.txt`. `CHANGELOG.md` stays as history.

What stays when it is removed: `garmin_quality.touch_last_checked()` (generic,
usable by any repair that rewrites archived days) and the corrected mapping in
`garmin_import.parse_day()` with its tests. The point in time is a decision of
the maintainer: it cannot be known when no archive can still carry days imported
before v1.7.5.7 — a restored old backup or a mirror from an older version can
bring such days back. After removal those days simply stay uncorrected; nothing
else depends on the repair.

O. **Bulk store (v1.7.6).** The heart-rate series of the GDPR export go into
`garmin_data/bulk/`, not into `raw/`. All tests run on synthetic data
(`tests/fit_builder.py` builds the FIT files), none needs a real export.
- `test_bulk_fit_reader.py`, `test_bulk_export_scanner.py`,
  `test_bulk_normalizer.py`, `test_bulk_writer.py`, `test_bulk_import.py` — one
  file per module; `test_bulk_import.py` is the end-to-end test of the whole
  pipeline (preview writes nothing, rerun changes nothing, part of an export
  never shrinks a day, stop, summary without names).
- `test_bulk_writer.py`, block "F-1": a day file that cannot be read for I/O
  reasons is `unreadable` (v1.7.6.1; before, it counted as new and a smaller
  state could replace the stored day): `day_status()`, `write_day()` and the
  untouched file are pinned.
- `test_quality.py` — `record_bulk_intraday()`; `test_collector.py` — the
  phases, `_mark_bulk_days()` and the session log of the import branch;
  `test_broker.py` section 6 and `test_mcp.py` section 15 — the bulk track and
  the cache; `test_qt_app.py::TestBulkImportFlow` — dialog, environment
  variables, confirmation; `test_build_output.py` — hidden imports of the bulk
  modules.
Checked on a copy of a real archive and on the real archive itself, see
`CHANGELOG.md` and `PROTOKOLL.md`.

P. **Daily values in the bulk store (v1.7.6.1).** The daily values of the GDPR
export go into `bulk/aggregates`, `raw/` stays API-only, `summary/` is
resolved. Synthetic data only; the old JSON import tests stay for `run_import()`.
- `test_bulk_json_import.py` (new) — the phase end to end: originals kept by
  hash, rejected days (invalid, too little data) are reported and not a
  failure, preview writes nothing, rerun changes nothing, a fuller day is not
  shrunk, stop, `day_window`, no name from the export in any output.
- `test_bulk_writer.py` — aggregates files (`write_aggregates`,
  `aggregates_status`, `load_aggregates`, `list_days`, `list_aggregate_days`),
  JSON originals, the F-1 states; `test_bulk_normalizer.py` — `has_window()`;
  `test_garmin_import.py` — `load_bulk_with_entries()` and the read hook.
- `test_writer.py` — the resolved summary (`write_day`, `write_summary_only`,
  `rebuild_summary`): API data first, the export fills (field by field since
  v1.7.6.3, section 5g), an unreadable aggregates file writes nothing; `test_quality.py` — `record_bulk_aggregates()`,
  `unmarked_bulk_days()`, the catch-up, `_save_quality_log()` returning a bool.
- `test_collector.py` — the json phase and the finish (`_finish_aggregates()`,
  `_apply_aggregates()`), marks and catch-up (`_mark_bulk_days()`,
  `_run_bulk_mark_catch_up()`, step 3f), and "ways" — every way that writes a
  summary with an export day: the sync fetch (including the downgrade guard
  and an unreadable aggregates file, F-5), steps and field backfill, the
  schema migration (F-4). `test_import_mirror.py` (F-6, resolved summary),
  `test_silo_check.py`, `test_silo_repair.py` (#3, #5, #7 with export days,
  `regenerate_raw.py`, F-4), `test_repair_resting_hr.py` section 10.
- `test_broker.py` sections 7 and 8, `test_mcp.py`, `test_dashboard.py` — the
  `bulk_daily` fields (four stress durations), `sleep_*_pct` from the export,
  units and labels, the cache picking up the new fields.
Checked on a copy of a real archive, see `PROTOKOLL.md`; the run on the real
archive is the maintainer's step.

Q. **Archive protection for the bulk store (v1.7.6.2).** Backup, mirror and silo check cover
`garmin_data/bulk/`. Synthetic data only; the real folder layout (`garmin_data/...`) is built in the
round trip test by a small helper (`_layout_env`) that re-points the `garmin_config` paths.
- `test_backup_common.py` (new) — the shared monthly folder / ZIP flow. Part A pins the module on folders it
  is handed (incl. `BackupKind.log`); Part B runs 27 scenarios per kind through the module of the kind
  (`garmin_backup`, `garmin_backup_source`) and through the shared code on identical folders and compares
  folders, ZIPs, results — the differential tests that carried the conversion of v1.7.6.2.1, since then a net
  for the wiring of the two shells; **Part C (v1.7.6.2.1) is the hardening**: a garbage file, a truncated ZIP
  and a ZIP with a failing entry are left untouched (month folder kept, one error line with the ZIP name and the
  exception type), a damaged month does not stop the next, a new ZIP that could not be finished is removed and
  built again by the next run, a source file the refresh cannot read counts as an error, error lines carry
  the exception type, the traceback goes to debug level (`exc_info`); C4 pins what stays as it was on purpose
  (`zip_contains` silent). `test_backup_bulk.py` (new) — the bulk kinds, the originals (one ZIP per prefix,
  never appended to, a damaged ZIP left untouched and reported, a stop request asked only when there is
  work), progress lines, `read_day_copy` / `read_original_copy`; the state before and after a backup is read
  with two helpers (`_day_work`, `_originals_work`) that do not use the code under test (v1.7.6.2.1: they
  replaced `check_needed()`).
- `test_bulk_writer.py` — `import_day_file` (every refusal, the fuller-wins rule, unreadable, newer
  schema, atomic write), `describe_container_path`, `list_originals`.
- `test_container_mirror.py` — the sections `bulk` / `bulk_source` (older containers stay readable) and `diary` (v1.7.8: classification with all counter cases, packing, a program that does not know the section reads the same container); the diary import is `test_import_mirror.py` section 4h4,
  progress lines of `lock()` and `fulfill_order()`, a callback that raises. `test_import_mirror.py` —
  section 12: the bulk part of the import (bytes equal, export-only day without a raw error — F-8 —,
  fuller day kept or replaced, invalid file, wrong hash, unknown names, order bulk before raw,
  dry run, progress) and section 13: the **round trip** — one bulk day (series, daily values, a FIT
  original) is backed up, mirrored and lost; route A restores it through silo check and repair from
  the backup (one round, also when day file and original are lost together — v1.7.6.2.1; before it took
  two), route B imports the container into an empty archive; every file comes back byte for byte.
- `test_collector.py` — `_run_bulk_backup`, step 3g, the call after the import; `test_silo_check.py`
  (G4, G5, G6) and `test_silo_repair.py` (I7, I8, I9) — finding #8 / #9, F-10, the restore, its statuses and
  order; v1.7.6.2.1 (G6, I9): JSON originals found through the names in the backup ZIPs and restored (items
  with `kind` json), FIT originals found through the backup too (so a lost day file and its original are one
  check), a damaged backup ZIP does not stop the check, the layout is pinned against the real
  `backup_originals()`, the known limit (an original never backed up is invisible) is a test;
  `test_qt_app.py` — silo lines (incl. the JSON line and the "(JSON)" repair lines), import texts,
  progress lines in the log.
Checked against a copy of a real archive (check only, read-only); the first backup of the ~37,000
files and a real mirror import are the maintainer's step. v1.7.6.2.1: the silo check was also run read-only against the real archive (no finding, about 2 s);
the repair and the consolidation of a damaged ZIP are covered by synthetic archives only.

**Marker `BULK-IMPORT-PHASES v1.7.6` (removable)** — the choice of phases and
its GUI hooks carry it (grep): `garmin/garmin_collector.py` (section "Bulk
import phases": `_BULK_PHASES`, `_bulk_phases()`, `_mark_bulk_days()`,
`_apply_bulk_marks()`, `_apply_aggregates()`, `_finish_aggregates()`,
`_run_bulk_import()`; the sync-start catch-up `_run_bulk_mark_catch_up()` and its
call in `main()` (step 3f) belong to the same family but carry the label F-3, not the marker), `app/outputs/bulk_import.py` (`ImportOptionsDialog`,
`build_env()`, `TRIGGER_VARS`), the matching blocks in `tests/test_collector.py`
and `tests/test_qt_app.py::TestBulkImportFlow`, and the rows for
`GARMIN_BULK_PHASES` / `GARMIN_BULK_DRYRUN` in `REFERENCE_GLOBAL.md`. The bulk
modules and the bulk store do not carry the marker.

R. **Migration of the mixed archive (v1.7.6.3, removable).** Days that the
earlier import wrote into `raw/` are made again from `source/`; the daily
summary is resolved field by field. All tests run on synthetic archives; the
migration itself was run on a copy of a real archive and then on the real one
(see `CHANGELOG.md`).
- `test_writer.py` 5g (F-11): an API section that exists with empty fields
  (`heart_rates` with `null` minimum and maximum, `stress` without the series,
  `user_summary` with `null` fields) is filled field by field by the export;
  `0` and `False` are values; one level deep; `activities` keeps the whole-key
  rule; type conflicts (list against dict) keep the API value without an error;
  inputs are not changed. 5e `_expected()` builds the same rule by hand. 5h:
  `resolve_preview()` (states `ok`, `none`, `unreadable`, nothing written).
- `test_track_migration.py` — M1a pins the key form `garmin_import.parse_day()`
  writes per section, that the aggregates file holds the same values, that API
  sections do not look like it, that no existing check finds a mixed day (turns
  red when `garmin_import` changes); M1b detection, classes, coverage and the
  preview on a synthetic archive of every class; M3a/M3b `run_migration` (safety
  copy first and no write without it, stop per day, check again right before
  the write, read-back, quality log only `last_checked`, one save, a failing day,
  rerun finds nothing, dry run, blocked days untouched); M4 `pending()` and the
  scheduler hint; M6a lists in any order (F-13).
- `test_migration_snapshot.py` — M2a pins that the raw backup keeps only the
  newest version of a day and that `write_day()` cannot put a stored summary
  back; M2b the ZIP (all or nothing, checks, stop, free space, name clash,
  tampering with a consistent CRC), `verify_snapshot`, `list_snapshots`,
  `restore_day_files` / `restore_snapshot` (exact bytes, quality log merge,
  repeat), and the command line tool.
- `test_collector.py` section 4u "main track migration" — only `"1"` and
  `"preview"` act, the variable is removed when read, before the login, before
  the schema migration, the backup refresh and the resting heart rate repair,
  a missing module or an error is a warning, the preview ends the run, and an
  end-to-end run with the real module (the run's own save keeps the
  `last_checked` of the migrated day).
- `test_qt_app.py` — the popup (nothing to offer, Migrate, Preview only, Not
  now, waiting days, scan error) and the trigger in `run_collector()`
  (no live fetch after a preview); `test_build_output.py` — the two signatures.
Mutation runs per block are recorded in `PROTOKOLL.md` / `NOTES_v1.7.6.3_PROTOKOLL.md`.

**Removal list** — everything that belongs to the migration carries the marker
`TRACK-MIGRATION v1.7.6.3` (grep for it):
1. `garmin/garmin_track_migration.py`, `garmin/garmin_migration_snapshot.py`,
   `support-tools/archive-maintenance/restore_migration_snapshot.py`,
   `tests/test_track_migration.py`, `tests/test_migration_snapshot.py`.
2. `compiler/build_manifest.py` — the two `SHARED_SCRIPTS` entries, the two
   `SCRIPT_SIGNATURES_BASE` entries and `"def _run_track_migration"` in the
   collector's signatures; `tests/test_build_output.py` — the two checks.
3. `run_tests.ps1` and `tests/conftest.py` — the two test file entries.
4. `garmin/garmin_collector.py` — the section "Track migration"
   (`_run_track_migration()`) and step 3b2 in `main()`; in `tests/test_collector.py`
   the blocks "main track migration".
5. `app/panel_archive.py` — `_ask_track_migration()` and `_check_track_migration()`;
   `app/outputs/sync.py::run_collector()` — the lines for the variable and the
   "no live fetch after a preview" branch; `tests/test_qt_app.py` — the tests of
   the popup and the trigger.
6. `scheduler/daily_update.py` — `_check_track_migration()` and step 4c.
7. `garmin/garmin_config.py` — `MIGRATION_BACKUP_DIR`; `garmin/garmin_writer.py` —
   `restore_day_files()` and `resolve_preview()` (only the migration uses them)
   with their tests in `test_writer.py` 5h and `test_migration_snapshot.py`.
8. Docs — the two module sections, the exception row, the writer rows and the
   invariant bullets in `REFERENCE_GARMIN.md`, the bullets in
   `REFERENCE_INVARIANTS.md`, the variable row, the path row and the tree lines
   in `REFERENCE_GLOBAL.md`, the module and test rows in `MAINTENANCE_GLOBAL.md`,
   the owner rows in `GLA_GUIDELINES.md`, this section and the common task, the
   section in `USER_GUIDE.txt`. `CHANGELOG.md` stays as history.

What stays when it is removed: the field-wise resolution in `garmin_writer`
(`_fill_fields`, F-11; it also fixes days that are never migrated), `touch_last_checked()`
and the safety copies already made (`backup/migration/` stays on disk; the app never
deletes them). The point in time is a decision of the maintainer: an archive restored from
an old backup or a mirror from an older version can bring mixed days back.

S. **Rebuild of the daily values from the kept originals (v1.7.6.5, removable).** `bulk/aggregates`
is built again from the JSON originals in `bulk/source`, without the export; the parser reads the
readiness `score` and `AGG_SCHEMA_VERSION` is 2. All tests run on synthetic archives; the rebuild
itself was run as a preview and then for real on the real archive (see `CHANGELOG.md`).
- `test_garmin_import.py` — `detect_kind()` (each kind, partial rules, ambiguity, empty and broken
  input, pure: the input is unchanged and nothing is logged), the choice between several readiness entries of a date (latest
  `timestamp` in every read order, tie-break, entry without or with an unreadable `timestamp`),
  `days_from_originals()` (kinds from content, unknown files, conflicts, the order the caller gives),
  the seam `_collect_entries()` / `_days_from_entries()` and `parse_day()` reading the `score`.
- `test_bulk_json_import.py` — `store_day()` / `empty_summary()` shared with the import (the import
  behaves as before); `test_bulk_writer.py` — version 2, a day with 1 stays readable, is an `update`
  for the same files and then `unchanged`; `test_broker.py` — the reader takes 1 and 2, not the next.
- `test_bulk_rebuild.py` (new, section B7) — the rebuild brings back what the import wrote (same
  aggregates and `source_files`, a day imported with version 1 becomes 2), preview writes and creates
  nothing, rerun changes nothing, a fuller stored day is kept, damaged originals (unreadable, wrong
  hash, not JSON) make `ok` false and are listed by hash prefix, unknown kinds are listed, conflicts
  are counted, no originals, stop, a failing day, an unexpected error, `format_summary()`, and the
  imports of the module (`garmin_config` only inside a function, no `print`).
- v1.7.6.7 (P3): `test_garmin_import.py` section 4k5 — `parse_day()` with the two new sections (as delivered, events
  in time order also when another key sorts first, empty entries add nothing), the modes of `_KINDS` (single with
  conflict, list without duplicates), reading by name, `detect_kind()` for the two kinds and the kept families
  (no rule), the kept families through the hook and not into a day (ZIP and folder, a name that only ends like a
  family is not kept), `build_inventory()` (counts, folders, hidden folder, no name or address in the result), the
  inventory filled before the first day, unreadable files and the size limit at, below and above the limit (ZIP and
  folder, warning without a name); `test_bulk_json_import.py` — hashes of the new entries, a first export, then one
  with the new entries: only the days that gain an entry are `changed`, the others byte-identical, a day with a
  health status only rejected, originals of the kept families in the store (not the unknown family), preview equals
  import, rerun unchanged, the older export `kept`, inventory lines identical in preview and import and free of
  names, the resolved summary of a day with the new sections, backup and mirror of a kept original;
  `test_bulk_rebuild.py` — the new sections come back from the originals, kept originals are counted not warned about.
  A comparison of the old and the new `garmin_import` on 400 generated exports (all four old kinds, damaged entries,
  conflicts) found no difference; that script was not kept in the repository.
- v1.7.6.8 (P4): `test_bulk_json_import.py` — `compare_day()` for each field of `COMPARE_FIELDS` (equal, differ, added, export
  empty; 0 is a value; a boolean is no number; floors tolerance 1; sleep as the sum of deep, light and REM with
  tolerance 60 s, `sleepTimeSeconds` and awake ignored; the stress name differs between export and API; the pulse extremes
  of the API day are read in `user_summary`; a list counts with its maximum), the counters (`_compare_into`: the first
  three differing days in date order, an API day that is empty, not a dict or unreadable counts as without an API file,
  a raising read function does not stop the import), `comparison_lines()`, the import with a read function (every day of
  the export is asked for once, also the days the import rejects; preview, run and rerun show the same numbers; nothing
  of the comparison is stored; a stopped run compares only what it went through; without a read function the result
  and the stored days are as before); `test_collector.py` — `_raw_for_comparison()` (reads an existing file, does not
  call `writer.read_raw` for a missing one because that warns, a damaged file gives `{}`) and the call of the phase with
  `read_raw`; `test_build_output.py` — the three new signatures. The tests were checked with 29 deliberate faults in a
  copy of the code (tolerances, the 0 rule, the maximum of a list, the paths, the sort and the cut of the dates, the
  order against the stop check, the quiet reading), all caught.
- `test_collector.py` section 4u "main bulk rebuild" — only `"1"` and `"preview"` act, the variable
  is removed when read, the stop check is handed over, the summary is finished on the run's own
  quality log (an end-to-end run inside the sync keeps the entries on that log), a preview
  finishes nothing and ends the run, the order against the track migration, the schema migration
  and the backup refresh, a missing module or an error is a warning.
- `test_qt_app.py::TestBulkRebuildHooks` — the popup (nothing to offer without folders, current
  numbers, original or JSON original; Rebuild, Preview only, Not now; damaged files and invalid
  numbers do not count; folders from `base_dir`; error in the scan) and the trigger in
  `run_collector()` (alone and with the other triggers; not asked after the track-migration preview;
  no live fetch after a preview). `test_build_output.py` — the seven bulk scripts and the signatures.

**Removal list** — everything that belongs to the rebuild carries the marker `BULK-REBUILD v1.7.6.5`
(grep for it):
1. `garmin/garmin_bulk_rebuild.py`, `tests/test_bulk_rebuild.py`.
2. `compiler/build_manifest.py` — the `SHARED_SCRIPTS` entry, the `SCRIPT_SIGNATURES_BASE` entry and
   `"def _run_bulk_rebuild"` in the collector's signatures; `tests/test_build_output.py` — the checks;
   `run_tests.ps1` and `tests/conftest.py` — the test file entry.
3. `garmin/garmin_collector.py` — `_run_bulk_rebuild()` and step 3b3 in `main()`; in
   `tests/test_collector.py` the blocks "main bulk rebuild". The optional `quality_data` parameter of
   `_finish_aggregates()` stays (it is harmless and the import run does not pass it).
4. `app/panel_archive.py` — `_ask_bulk_rebuild()` and `_check_bulk_rebuild()`;
   `app/outputs/sync.py::run_collector()` — the lines for the variable and the "no live fetch after a
   preview" branch; `tests/test_qt_app.py::TestBulkRebuildHooks`.
5. Docs — the module section, the panel row and the collector row in `REFERENCE_GARMIN.md`, the
   bullets in `REFERENCE_INVARIANTS.md`, the variable row and the tree line in `REFERENCE_GLOBAL.md`,
   the module and test rows in `MAINTENANCE_GLOBAL.md`, the owner row in `GLA_GUIDELINES.md`, this
   section. `CHANGELOG.md` stays as history.

What stays when it is removed: reading the `score`, `AGG_SCHEMA_VERSION` 2, `detect_kind()` and
`days_from_originals()` (a content-based way to read originals, small and tested), the order-free
choice of the readiness entry, and `store_day()` shared with the import. Days that already have
version 2 stay as they are. Without the rebuild, days with version 1 get the `score` the next time the
export is imported again.

- v1.7.6.9 (P5a): `test_repair_devices.py` — the pinned Ist-Stand (an id from the account replaces id and name, the log passes
  `device_source` and unknown keys through load and save, `set_unknown_device_name` touches only entries without an id), the
  `device_source` rule in `_upsert_quality`/`record_attempt` (kept without an id, removed with a new id, stored with it, new
  entries), `record_device_from_files` (text id, never overwrites, name of the unknown group dropped and counted, empty id,
  day without entry, checksum and `last_checked` unchanged) and `set_device_name`, `find_candidates` (one, two also with a
  missing original, no day file, missing original, no serial, damaged FIT, damaged or empty day file, a name that is no
  SHA-256 even where a file of that name exists, an entry with an id not looked at, nothing written, each original parsed
  once, explicit folders), `repair_devices` (dry run writes nothing, the real run, existing id stays, device table, one
  checked safety copy before the write with the old state, second run changes nothing, way back of the log-only copy,
  shared quality log, refused copy, `ok` without a ZIP, stop, log that cannot be saved), `create_snapshot(stores=...)`
  (names, manifest, unknown store, same-second name, no log), the mirror import passing `device_source` on, the scheduler
  hint and `rename_device`; `test_collector.py` section 4u "main device repair" (only `"1"`, the variable removed
  when read, the run's log and the stop check handed over, before the login, after backup refresh and bulk backup, a
  missing module or an error is a warning, import mode returns before it, and an end-to-end run in which a later save of
  the run's own log keeps the id); `test_daily_update.py` — step 4d in the order; `test_qt_app.py::TestDeviceRepairHooks`
  (popup, days that stay unknown, writes nothing, trigger in `run_collector()`) and `TestNamingById` (numeric id → naming by
  id, unknown group unchanged, total row nothing). The tests were checked with deliberate faults in a copy of the code
  (see `CHANGELOG.md`).

- v1.7.6.10 (P5b): `test_repair_predictions.py` — the call with the day (the Ist-Stand until v1.7.6.9 was no arguments) and the reduction of
  its list answer (the entry of the day, an empty list, entries of other days, entries without a date, a dict answer, garbage, a failing
  call), `garmin_normalizer.own_day_prediction` and `normalize(source="api")` (own date kept as the same object, next day / earlier day / no date / other date format
  dropped, non-filled fields and non-dict raw untouched, argument not changed, no usable `date` of the day or the import side: nothing judged; the same
  rule for days rebuilt from old `source/` files in `test_silo_repair.py` #3d and `test_track_migration.py` M3b2), `_fetch_and_assess` (`source/` written with the foreign
  answer, the day without it and rated `failed`, an own-date answer kept and `medium`), the label rule in `assess_quality_fields`
  (also `None == None` on a raw without a date), `record_field_labels`, `find_candidates` (placed on the own day, removed copies, own
  prediction not replaced, differing copies, a date without a raw day, no date, a carrier that is itself a target and is listed as
  replaced, identical copies, broken file and bad file name, explicit folder; since v1.7.8.5 also a conflict that a replaced carrier had
  caused, settled in the same plan, with the copy that is left placed and its donor removed), `repair_predictions` (dry run writes nothing, the real
  run field by field, only that field changed, untouched days byte-identical, summaries only for changed days, one `QUALITY_LOCK` hold,
  labels and `last_checked`, one safety copy with the days as they were, second run changes nothing, a waiting day placed once its raw
  day exists, way back, shared quality log, refused copy, stop before and during the loop, a day that cannot be written, a log that
  cannot be saved, a day that changed after the scan) and the scheduler hint; `test_quality.py` — the field label cases;
  `test_garmin_import.py` section 4k6 and `test_bulk_json_import.py` — the export's race predictions (kind, mapping to the API's field
  names, latest timestamp wins in any order, no account or device field, `detect_kind`, `days_from_originals`, inventory, proof of
  origin, original kept, a day with only a prediction rejected); `test_collector.py` section 4u "main prediction repair" (only
  `"1"`, the variable removed when read, before the login, after the device repair, a missing module or an error is a warning,
  import mode returns before it, an end-to-end run); `test_daily_update.py` — step 4e in the order; `test_qt_app.py::
  TestPredictionRepairHooks` (popup, days that stay, writes nothing, trigger in `run_collector()`). The tests were checked with 56
  deliberate faults in a copy of the code (see `CHANGELOG.md`).

- v1.7.6.11.2: `test_catchup_predictions.py` — the constants (the give-up count equals `FIELD_BACKFILL_ATTEMPT_LIMIT`, a range is 365 days), the
  planning of the ranges (365 / 366 days, a leap year, gaps cost nothing), `find_candidates` (what a candidate is, the attempt counters including bad
  values, the basis rule, foreign copies, broken file and bad file name, an empty or non-dict field, the run's own log, explicit folder),
  `catch_up` against a stand-in client that answers like the real API (one entry per day, the bounds of the range in `fromCalendarDate` /
  `toCalendarDate`): dry run, the real run field by field (bounds replaced by the day, only that field changed, untouched days byte-identical,
  summaries, one `QUALITY_LOCK` hold, label, `last_checked`, marks, `source/` patched or not, an own prediction that differs from Garmin's — in all
  values or in one — is kept and reported), second run, safety copy and way back, the start of Garmin's history found from the answers (valid
  entries outside the range and junk entries prove nothing), an archive that believes in predictions while Garmin answers nothing, a failing call,
  an answer that is no list, stop before the call / before the write / during the loop, a day that cannot be written, a log that cannot be saved, a
  refused copy, a day that changed during the calls, a failing `source/` patch, the shared quality log, and the scheduler hint; `test_quality.py` —
  `record_field_given_up`; `test_collector.py` section 4u "main prediction catch-up" (only `"1"`, the variable removed when read and already gone at
  a failed login, needs the login, after the repair and the bulk field backfill, a missing module or an error is a warning, import mode returns
  before it, an end-to-end run with the run's own log); `test_daily_update.py` — step 4f in the order; `test_qt_app.py::TestPredictionCatchupHooks`
  (popup, nothing to ask, an archive without any prediction, days given up, writes nothing and asks Garmin nothing, trigger in `run_collector()`).
  The tests were checked with 67 deliberate faults in a copy of the code: 66 caught, one equivalent (`limit < 1` against `limit < 0` in
  `record_field_given_up`: no counter is negative, so both refuse the same limits) (see `CHANGELOG.md`).

- v1.7.6.11.1 (F-23, F-24): `test_prop_rules.py` section "Rules of v1.7.6.11.1" — `_safe_container_path` (device names of every kind refused, look-alikes accepted,
  way up and absolute path still refused, both container analyses raise the path error) and `parse_day` (sleep seconds of the wrong type as empty and the total of the
  numbers, the stress cases, the single log line with field names and no value, the walk over three days with a bad one in the middle) with properties for
  sleep seconds and `allDayStress` of any JSON shape; `test_import_mirror.py` — a device name in the context or source section stops the whole import in the run and
  in the preview. The tests were checked with 33 deliberate faults in a copy of the code (see `CHANGELOG.md`).

T. **Export Scan (v1.7.7, removable).** The window that shows what the user's export holds. All tests run on exports built from scratch (ZIP, folder, inner ZIP; `tests/fit_builder.py` for the FIT files), none needs a real export.
- `test_export_scan.py` (JSON side), `test_export_scan_fit.py` (FIT counts, the index), `test_export_scan_day.py` (the heart rate of a day, including the same result as a full run of `SampleCollector`); each has a section "mutation round v1.7.7". `test_export_scan.py` also has the sections 10b for `read_rows` and 10c for the mutation round of v1.7.7.1.
- `test_qt_app.py::TestExportScanModel` (tree, tables, Plotly pages, values, the rows of several fields, units, day table) and `::TestExportScanWindow` (the window with a stand-in web view: scan, detail, values, the rows of several fields and their field dialog, day, Help, no value outside the view). QtWebEngine does not start in the tool environment, so the real pages are looked at by hand.
- Privacy is tested with values found nowhere else ("sentinels"): they must not be in a result, a report, the log, the status line or a temporary file; the marker of the account's e-mail address must not be in any output. The rows view has its own sentinels (`test_export_scan.py` 10b and `TestExportScanWindow`).
- The guide `docs/README_EXPORT_SCAN.md` is compared with the window and the modules (buttons including "Rows ...", report files, groups, limits including the 5,000 rows and the 12 fields of the rows view, `INFO_INCLUDE`).

U. **Personal API (v1.7.9.2 to v1.7.9.7).** No test talks to Garmin or to the real Windows Credential Manager: the session of `PersonalApi` is a fake and `keyring` an in-memory stand-in (any use of the real one fails the test). Every file goes to a temporary folder (`gla_testenv.py`); keys and tokens in the tests are sentinel strings that are searched for in files, log records and error texts.
- `test_personal_key.py` — the key file and its Credential Manager entry (round trip, the AES secret reused and never replaced, rollback when the entry cannot be saved, every failure as `(None, text)` without the key, expiry and the one-week warning, `clear_key`, registration with `garmin_redact`), the module-level imports, and that the key and the key file are in no mirror, backup, metadata map or log (sections 8, 10 and 11, the last with a real Personal backup and a real mirror run).
- `test_personal_api.py` — the endpoint table and constants, the exception classes, key handling, token exchange and renewal, the data calls, `connect()` mandatory, 401 and 404 at the token exchange, HTTP 429 and latching, 401 on a data call, request spacing, the call budget, answers of the wrong type, root-logger handlers registered before the key, and `test_connection`.
- `test_personal_adapter.py` — `build_raw` for a whole day, every row of `MAPPING` and of `TEXT_MAPPING` (v1.7.9.7: the follower rule, the texts, the quality label of a day with only texts), the day selection in `dailysummaries_v2`, the input left unchanged, wrong types, `device_ids`, end to end through the normalizer, the summary and the validator, and that the module is pure.
- `test_personal_day.py` — `fetch_answers` and `process_day`: the endpoint list held against the adapter, a stored day and its counter, a clear empty answer counted and given up once at the limit, failed endpoints, a refused day, a counter that cannot be written, a stop error without a trace, no value in a result or a log line, and the real `PersonalApi` on a fake session.
- `test_personal_run.py` — `select_days`: span and order, the three rules, the give-up filter before the budget, the loud argument contract, the end of the range, and with the store and its counters.
- `test_personal_finish.py` — `day_files`, `log_is_usable`, `apply_personal` (a pure Personal day gets summary, entry and mark; what exists stays; a day that cannot be completed; input and the rest of the archive; the catch-up of a missing mark, `caught_up`) and the parity with `garmin_writer._usable_personal`.
- `test_personal_orchestrator.py` — `run_personal`: the shape of the result, a normal run, the day limit and the call budget, empty answers and giving up, the configuration check (exit 1), the date range and the first day, which days count as present, stops (exit 2), outages (exit 3), a stop by the user, the marks (one load, one save, under the lock, never over a damaged log), the finish step on every end of a run, a store folder that cannot be listed, the backup step, and that a result holds no value, no key and only fixed texts.
- `test_personal_writer.py` — the store: the rules of `write_day` (a new day, the same day again, never replaced by fewer values, refused days, the states of the stored files, never raises), the counter file (damaged, unreadable, a newer schema, a version that is no whole number, equal to the quality log's rule) and the takeover functions `import_day_file`, `import_empty_answers` and `describe_container_path` (P4b), including that what the store writes is accepted again. Since v1.7.9.5 and v1.7.9.6 also `check_store` (every state, the strict listing, read only), `force` (a real bool only; it lifts exactly two rules), `force_write_day`, `restore_personal_day_file` and `day_file_path`.
- `test_density.py` — the order of the stages, `is_empty`, `value_count`, `real_value_count`, `richer`, `merge_sides`, and that the writer uses the one count and the module is pure.
- `test_backup_personal.py` — the kinds, `backup_all` on a mixed store, the counter file, damaged files, failures and a stop, reading from the backup, the guards (sole owner, no key) and the round trip through the writer.
- `test_personal_force.py` — the Personal Force-Refetch with the real writers in a temporary archive: `preview` (the states of a stored day, read before any call; the stop words; a stop error without a trace; nothing written in any silo, counter, summary, log or backup; no value in a log line; the argument contract including `today`), `commit` (the order of the four steps with a spy, every failure path and its way back, the quality log looked at once under `QUALITY_LOCK`, the lock contract, `no_snapshot`, `kept`, `log_not_usable`) and `finish_days` (its reasons including `incomplete`). The static guards 7d to 7f in `test_static.py` hold its imports and write paths.
- `test_variant.py` (v1.7.9.7) — the constant `BUILD_VARIANT`, `is_personal_variant()`, `a_only_notice()`, `compiler/select_variant.py` on temporary copies (exactly one line rewritten, everything else refused), `requirements-personal.txt` against `requirements.txt`, and `garmin_api.login()` in a real subprocess stopping in variant B before `garmin_security`, `garminconnect` and `keyring` are imported.
- `test_personal_lock.py` (v1.7.9.7) — `try_lock`: the states, a second handle in the same process, a second process, the byte range, the file that cannot be deleted while held, release and the end of the process, a missing folder, a path with a NUL character, the static rule for the handlers of the module.
- `test_personal_entry.py`, `test_session_log.py` (v1.7.9.7) — the entry point: the exit codes, the flags only for exit code 0, the session log opened and closed in every case (also after an interruption), the masking before the first entry, the copy in `log/fail/`, the cleanup of old files, a log that cannot be made.
- `test_personal_force_run.py`, `test_force_refetch_personal.py` (v1.7.9.7) — the flow of the Force-Refetch: access and stop words, the `ok` rules, one session at a time, `on_line` failures, the session logs, and the flow of the app (preview in a real thread, review, commit, the messages, no value in a log line or a dialog text); the review dialog is the real one in one test.
- `test_personal_sync.py` (v1.7.9.7) — Sync Garmin and the Daily Sync chain in variant B: the Personal entry is started without the `garminconnect` steps of variant A (connection test, repair questions, timer), and since v1.7.9.12 the live fetch after a successful run; every app, folder, key and process function is a stand-in.
- `test_archive_env.py`, `test_key_status.py`, `test_key_mask.py`, `test_key_mask_wiring.py` (v1.7.9.7) — `apply_base_dir`, the states and texts of the key status, the mask (save, remove, test, the busy rule, no key in any text) and its wiring in the settings panel (variant B only, the sentence about the missing metrics).
- `test_home_isolated.py` (v1.7.9.7) — the temporary home of the pytest runs and that the real settings file and lock file stay untouched.
- Other files (v1.7.9.7): `test_qt_app.py` `TestVariantBEntryPoints` (the six entry points in A and B), `test_daily_update.py` (the Personal run in the daily run, the exit codes, the step 0), `test_api.py` (`login()` in B), `test_personal_orchestrator.py` and `test_personal_force.py` (the lock outcomes), `test_personal_key.py` (`key_info`, `clear_key`), `test_static.py` guards 7g to 7r.
- `test_force_refetch.py` P5b and P5c-2a — `snapshot_personal` / `restore_personal` and `snapshot_summary` / `restore_summary`: byte-for-byte copies, every word, a date that is no day, a copy that differs from the original, an older copy removed, a restore of a smaller or older stand, a newer schema left alone, nothing outside the folder.
- Other files: `test_quality.py` — `record_personal_days`, `record_personal_entries`, `unmarked_personal_days`, `catch_up_personal_days` (P4d-1) and the Ist-Stand of `get_archive_stats` for source `personal`; `test_writer.py` P3b — a day without a Personal day is byte for byte as before, the join (stage, real values, tie, one side only) and the states none, not usable and unreadable; P5d — `day_winners` (every state, the winner per key, read only); `test_broker.py` 6b to 6d and 8b — the Personal tracks of `heart_rate_series` and `spo2_series`, bounded log text, the sleep percentages, `_PERSONAL_MAX_SCHEMA` equal to the writer's constant; `test_silo_check.py` G8 and `test_silo_repair.py` I10 — a Personal day is no orphan summary; `test_collector.py` — step 3g-2 (`_run_personal_backup`) and the Ist-Stand blocks (j) and (k) for entries of source `personal`; `test_container_mirror.py` — the sections `personal` and `personal_source` and the packer rule of the two folders (P4h: only day-file names with a real calendar day and the counter file, never `personal_key.enc`; held equal to `describe_container_path`); `test_import_mirror.py` 4h5 — the Personal import, the finish step and the name rules of the context and source sections; 4h6 — the colon rule and `_log_name` (P4f); 4h7 — the Personal silo round trip with the real backup and the real packer; `test_prop_rules.py` R6 — the path guard (also the colon rule); `test_static.py` 7c — the schema constants of the Personal store, 5j2 — `day_winners` only reads, 7d to 7f — the forced writes are named by the Personal Force-Refetch modules only, and the imports and write paths of `garmin_force_refetch` and `garmin_personal_force`; `test_qt_app.py` — the Personal lines of the import texts and the lines #10 to #12 of the silo check.

### What is NOT tested

- GUI (tkinter) — verified manually before release
- The Personal API itself and the real Windows Credential Manager (v1.7.9.x) — no test talks to either; the session is a fake and `keyring` an in-memory stand-in. The measured behaviour of the real API (paths, ranges, limits) comes from the probes of the maintainer, noted in the concept, not from the suite. A run against the real archive is done only on the maintainer's word
- `garmin_api` against the real Garmin Connect — no test talks to Garmin. The
  login paths, `api_call()`, `fetch_raw()` and `get_devices()` run against a fake
  `garminconnect` (`test_api.py` sections 4l, 4l2, 4m, no network, no Credential
  Manager); the pure helpers `_is_mfa_no_callback_error()` and `_cause_fields()`
  (v1.6.5.9) have their own coverage in section J. What stays open (v1.7.8.3):
  the login with a token JSON string and a real renewal of the token pair at
  Garmin — only the canary of section 4m (the installed library, no network) and
  a real run show it (`refreshed` events in `garmin_token_log.json` over the days)
- `garmin_import` — requires actual Garmin GDPR export ZIP
- Export scripts in `export/`
- Full end-to-end with real API data
- `garmin_security.log_token_event()` — covered by `test_security.py` section 7c
  (the entries, the compact `valid` line against the `indent=2` others, the
  `caller` field, the extra fields; the read side `has_unresolved_mfa_block()`
  too) and, for the `refreshed` events of v1.7.8.3, section 7d. (An earlier
  version of this list named it as an open gap; that was true when it was
  written, v1.6.5.2 to v1.6.5.9.) What no test can show is the real Windows
  Credential Manager: the tests patch the key query

### When to run

After any change to: `garmin_config`, `garmin_sync`, `garmin_normalizer`, `garmin_quality`, `garmin_writer`, `garmin_collector`, `garmin_security`, `garmin_api`, `garmin_utils`, `garmin_validator`, `garmin_silo_check`, `garmin_backup`, `garmin_backup_source`, `garmin_live_fetch`, `garmin_bulk_fit_reader`, `garmin_bulk_export_scanner`, `garmin_bulk_normalizer`, `garmin_bulk_writer`, `garmin_bulk_import`, `garmin_bulk_json_import`, `garmin_silo_repair`, `garmin_import_mirror`, `garmin_backup_common`, `garmin_backup_bulk`, `garmin_container`, `garmin_mirror`, `garmin_track_migration`, `garmin_migration_snapshot`.

---

## Common tasks

### Adding a new Garmin API endpoint

In `garmin_api.py`, append to `endpoints` in `fetch_raw()`:
```python
("get_method_name", (date_str,), "key_name"),
```

### Adding a new summary field

1. Add extraction logic to `summarize()` in `garmin_normalizer.py`
2. Run `export/regenerate_summaries.py` to backfill existing files

### Adding a new quality field

Add the endpoint key to `assess_quality_fields()` in `garmin_quality.py`.

### Updating the schema

1. Edit `garmin/garmin_dataformat.json`
2. Increment `schema_version` (minor for optional fields, major for required)
3. Update `CURRENT_SCHEMA_VERSION` in `garmin_normalizer.py` if summary schema changes
4. Self-healing loop will revalidate affected days on next run automatically
5. Schema migration loop will rewrite outdated summaries from raw on next sync — user sees backup popup before migration starts. No API call required. Raw files are never modified.
6. Since v1.7.6.6 the SQLite cache of the MCP layer reads all health days again by itself once every summary carries the new number (`mcp_update._reconcile_summary_schema()`); nothing to do. A new summary field that should be queryable also needs entries in `garmin_health_map._FIELD_MAP` and `mcp_field_registry.FIELD_UNITS` (`test_mcp.py` demands a unit for every registered health field), and a text field belongs in `_EXCLUDE_FROM_DAILY` of the Explorer and the Custom Dashboard (`test_dashboard.py` keeps the two sets equal). A damaged summary file is not repaired by the migration (it is skipped as "no summary file", finding F-16, pinned in `test_collector.py`).

---

### A damaged monthly backup ZIP (v1.7.6.2.1)

- **Symptom:** at each consolidation of that month an error line `... <zip> is damaged (BadZipFile: ...) — not touched, <area>/<month>/ kept as fallback`
  (line prefix `backup`, `backup_source` or `backup_bulk`), and a warning `backup refresh: cannot read <zip>` when the refresh reads its directory.
- **What the code does:** nothing is appended to or replaced in the ZIP; the month folder with the newest days stays where it is. A new ZIP that a call
  began and could not finish is removed again, so it never blocks the next run.
- **Cause:** damage from outside the app (disk, copy, sync client) or an interrupted append (the append mode is not atomic).
- **Rebuild:** (1) check that the daily files (`raw/`, `source/`, `bulk/raw` and `bulk/aggregates`) still exist; (2) move the damaged ZIP aside;
  (3) the bulk backup makes the copies again at the next sync start (`backup_all`), the source backup at the end of the next sync (`backfill_source`),
  the raw backup only through `garmin_backup.backfill_raw()` (offered once by a dialog after an update, no button); (4) read the closing line
  (`backfill_raw: N copied ...`). If the daily files are gone as well, the mirror container is the second copy.
- Not covered: `zip_contains` stays silent, so a damaged ZIP counts as "file missing" in the backfill check; the sync does not read the result of the
  backup refresh (its error count is only in the closing line `backup refresh (...)`).

### The migration of the mixed archive and its safety copy (v1.7.6.3)

- **Symptom of a day that is left:** the popup at the start of a sync still offers days, or the log of a run names blocked days.
  `Preview only` (popup) or `plan_migration()` names every blocked day with the reason: `no_aggregates` (import the Garmin export first), `not_covered`
  (the keys are named: the store holds other values than the raw file for them; import the export again if it is a newer one), `source_unreadable`,
  `raw_unreadable`, `aggregates_unreadable`. A blocked day is never changed.
- **Safety copies:** `garmin_data/backup/migration/migration_YYYY-MM-DD_HHMMSS.zip`, one per run that wrote something; the oldest holds the state before the first
  migration. The app never deletes them (about 25 MB for an archive of 2,900 days); delete old ones by hand when they are not needed any more.
- **Put a copy back:** stop every sync and timer, then `python support-tools/archive-maintenance/restore_migration_snapshot.py --list`, `... --dry-run <name>`,
  `... <name>` (from the source folder, Python needed). Only files that differ are put back (byte for byte, the raw backup follows); days that are not in the ZIP
  stay; the quality-log entries of the restored days come from the ZIP, the others stay. A migrated archive that is restored is offered the migration again.
- **After a restore of the whole copy** the next migration run makes the same days again; it makes a new copy first.
- Not covered: the tool is a command line (no button in the app); a damaged ZIP is refused before anything is written.

### The device repair and its safety copy (v1.7.6.9, removable)

Days of the Garmin export that the API never delivered a training status for have no `device_id` in the quality log;
`garmin_repair_devices.py` reads the device from the kept FIT originals (`bulk/source`, listed per day in the day file of
`bulk/raw`). Before it writes, `garmin_migration_snapshot.create_snapshot(stores=("quality_log",))` copies the quality log to
`backup/migration/quality_log_YYYY-MM-DD_HHMMSS.zip`; without a checked copy nothing is written. Way back: close the app, then
`python support-tools/archive-maintenance/restore_migration_snapshot.py <name>` (the entries of the copy replace the current
ones where they differ; `--dry-run` counts them). The tool lists both kinds of ZIP.

**Removal list** — everything that belongs to the repair carries the marker `DEVICE-REPAIR v1.7.6.9` (grep for it; the
same list is in the docstring of the module):
1. `garmin/garmin_repair_devices.py` and `tests/test_repair_devices.py`.
2. `compiler/build_manifest.py` — the `SHARED_SCRIPTS` entry, the `SCRIPT_SIGNATURES_BASE` entry of the module and
   `"def _run_device_repair"` in the collector's signatures.
3. `run_tests.ps1` and `tests/conftest.py` — the test file entry.
4. `garmin/garmin_collector.py` — the section "Device repair" (`_run_device_repair()`) and step 3h in `main()`; in
   `tests/test_collector.py` the blocks "main device repair" (section 4u and the end-to-end block).
5. `app/panel_archive.py::_check_device_repair()` and the three lines in `app/outputs/sync.py::run_collector()`;
   `tests/test_qt_app.py::TestDeviceRepairHooks`; in `tests/test_qt_app.py` the line `_check_device_repair.return_value = False`
   of the sync tests.
6. `scheduler/daily_update.py` — `_check_device_repair()` and step 4d; in `tests/test_daily_update.py` the `device` hint.
7. Docs — the module section, the exception row, the `_run_device_repair` row and the invariant bullets in
   `REFERENCE_GARMIN.md`, the bullet in `REFERENCE_INVARIANTS.md`, the variable row and the tree line in
   `REFERENCE_GLOBAL.md`, the test row in `MAINTENANCE_GLOBAL.md`, the owner row in `GLA_GUIDELINES.md`, the paragraph in
   `USER_GUIDE.txt`. `CHANGELOG.md` stays as history.

What stays when it is removed: `garmin_quality.record_device_from_files()` and `set_device_name()`, the `device_source` rule in
`_upsert_quality()`, the `stores=` parameter of `create_snapshot()` with the log-only way back, and naming by id in the app
(`controller.rename_device()`, `PanelArchive._archive_rename_device_by_id()`).

### The prediction repair and its safety copy (v1.7.6.10, removable)

`get_race_predictions()` is called without a date and answers with the current prediction, so until v1.7.6.9 every raw day carried a copy
of a prediction that belongs to another day. `garmin_repair_predictions.py` places each prediction on the raw day of its own
`calendarDate` and removes the misdated copies. Before it writes, `garmin_migration_snapshot.create_snapshot(stores=("raw", "quality_log"))`
copies `raw/` and the quality log to `backup/migration/migration_YYYY-MM-DD_HHMMSS.zip`; without a checked copy nothing is written.
Way back: close the app, then `python support-tools/archive-maintenance/restore_migration_snapshot.py <name>`. The answers as the API
delivered them stay in `source/`; the repair never touches that folder.

**Removal list** — everything that belongs to the repair carries the marker `PREDICTION-REPAIR v1.7.6.10` (grep for it; the same list
is in the docstring of the module):
1. `garmin/garmin_repair_predictions.py` and `tests/test_repair_predictions.py` — but only sections P5 to P7 (find/repair, the scheduler hint) go with
   the repair; P0 to P4 test what stays (the fetch, the rule in `normalize()`, the rating, `record_field_labels`) and have to be kept (move them to
   `test_api.py`, `test_normalizer.py`, `test_quality.py`) — the same for the `record_field_labels` and `fetch_raw` parts of the sections of `test_collector.py`.
2. `compiler/build_manifest.py` — the `SHARED_SCRIPTS` entry, the `SCRIPT_SIGNATURES_BASE` entry of the module and
   `"def _run_prediction_repair"` in the collector's signatures.
3. `run_tests.ps1` and `tests/conftest.py` — the test file entry.
4. `garmin/garmin_collector.py` — the section "Prediction repair" (`_run_prediction_repair()`) and step 3i in `main()`; in
   `tests/test_collector.py` the blocks "main prediction repair" (section 4u and the end-to-end block).
5. `app/panel_archive.py::_check_prediction_repair()` and the three lines in `app/outputs/sync.py::run_collector()`;
   `tests/test_qt_app.py::TestPredictionRepairHooks` and the lines `_check_prediction_repair.return_value = False` of the sync tests.
6. `scheduler/daily_update.py` — `_check_prediction_repair()` and step 4e; in `tests/test_daily_update.py` the `prediction` hint.
7. Docs — the module section, the exception row, the `_run_prediction_repair` row and the invariant bullets in `REFERENCE_GARMIN.md`,
   the bullets in `REFERENCE_INVARIANTS.md`, the variable row and the tree line in `REFERENCE_GLOBAL.md`, the test row in
   `MAINTENANCE_GLOBAL.md`, the owner row in `GLA_GUIDELINES.md`, the paragraph in `USER_GUIDE.txt`. `CHANGELOG.md` stays as history.

What stays when it is removed: the call with the day and `_prediction_of_day()` in `garmin_api.fetch_raw()`, `garmin_normalizer.own_day_prediction()` and
its use in `normalize()` (a prediction of another day is not filed under the day), the label rule in `assess_quality_fields()`, `garmin_quality.record_field_labels()`, and the export's race
predictions in `garmin_import` / `garmin_bulk_json_import`.

### The prediction catch-up and its safety copy (v1.7.6.11.2, removable)

`garmin_catchup_predictions.py` asks Garmin for the race predictions of days that hold none (the days the prediction repair cleaned, and days never
fetched with their date) in range calls of at most 365 days. After the calls and before it writes, `garmin_migration_snapshot.create_snapshot()`
copies `raw/` and the quality log (only the log when nothing but marks is written) to `backup/migration/`; without a checked copy nothing is
written. Way back: close the app, then `python support-tools/archive-maintenance/restore_migration_snapshot.py <name>`; it restores the days whose raw
file changed, the marks "asked, answered empty" of days that did not change stay. The marks are `field_backfill_attempts["race_predictions"]`
raised to the give-up count 2 (the field-backfill filters read the same counter).

**Removal list** — everything that belongs to the catch-up carries the marker `PREDICTION-CATCHUP v1.7.6.11.2` (grep for it; the same list is in
the docstring of the module):
1. `garmin/garmin_catchup_predictions.py` and `tests/test_catchup_predictions.py`.
2. `compiler/build_manifest.py` — the `SHARED_SCRIPTS` entry, the `SCRIPT_SIGNATURES_BASE` entry of the module and
   `"def _run_prediction_catchup"` in the collector's signatures.
3. `run_tests.ps1` and `tests/conftest.py` — the test file entry.
4. `garmin/garmin_collector.py` — the section "Prediction catch-up" (`_run_prediction_catchup()`) and the steps 3j and 5f in `main()`; in
   `tests/test_collector.py` the blocks "main prediction catch-up" (section 4u and the end-to-end block).
5. `app/panel_archive.py::_check_prediction_catchup()` and the three lines in `app/outputs/sync.py::run_collector()`;
   `tests/test_qt_app.py::TestPredictionCatchupHooks` and the lines `_check_prediction_catchup.return_value = False` of the sync tests.
6. `scheduler/daily_update.py` — `_check_prediction_catchup()` and step 4f; in `tests/test_daily_update.py` the `catchup` hint.
7. Docs — the module section, the direct-read row, the `_run_prediction_catchup` row and the invariant bullet in `REFERENCE_GARMIN.md`, the bullet
   in `REFERENCE_INVARIANTS.md`, the variable row and the tree line in `REFERENCE_GLOBAL.md`, the module and test rows in `MAINTENANCE_GLOBAL.md`,
   the owner row in `GLA_GUIDELINES.md`, the paragraph in `USER_GUIDE.txt`. `CHANGELOG.md` stays as history.

What stays when it is removed: `garmin_quality.record_field_given_up()` (generic, its tests in `tests/test_quality.py`) and the marks already written
(`field_backfill_attempts["race_predictions"]`, read only by the field-backfill filters).

### The Body Battery repair and its safety copy (v1.7.9.7, removable)

For some months the API answers without a Body Battery series, so the three day values were only in the day aggregates of `raw/`;
`garmin_repair_body_battery.py` fills them into `summary/`. Before it writes,
`garmin_migration_snapshot.create_snapshot(stores=("summary", "quality_log"))` copies `summary/` and the quality log to
`backup/migration/migration_YYYY-MM-DD_HHMMSS.zip`; without a checked copy nothing is written, and no copy is made when no day will be
written. Way back: close the app, then `python support-tools/archive-maintenance/restore_migration_snapshot.py <name>` (`--list` and
`--dry-run <name>` first). It puts back every file of the copy that differs, also summaries that a later sync has changed.

**Removal list** — everything that belongs to the repair carries the marker `BODY-BATTERY-REPAIR v1.7.9.7` (grep for it; the same list
is in the docstring of the module):
1. `garmin/garmin_repair_body_battery.py` and `tests/test_repair_body_battery.py`.
2. `compiler/build_manifest.py` — the file list entry and the `SCRIPT_SIGNATURES_BASE` entry.
3. `run_tests.ps1` and `tests/conftest.py` — the test file entry.
4. `garmin/garmin_collector.py` — the section "Body Battery repair" (`_run_body_battery_repair()`) and step 3i-2 in `main()`, with its
   tests in `tests/test_collector.py`.
5. `app/panel_archive.py::_check_body_battery_repair()`, the lines in `app/outputs/sync.py::run_collector()`, the variable name in
   `app/garmin_app_controller.py`; `tests/test_qt_app.py::TestBodyBatteryRepairHooks` and the mock lines of the sync tests.
6. `scheduler/daily_update.py` — `_check_body_battery_repair()` and step 4e-2; the hint in `tests/test_daily_update.py`; the entry in
   the check lists of `tests/test_static.py` (sections 7n and 7o).
7. Docs — the sections of this repair in the reference, maintenance and user documents. `CHANGELOG.md` stays as history.

What stays when it is removed: the aggregate fallback of `garmin_normalizer.summarize()`, `garmin_writer.write_summary_only()`,
`garmin_quality.touch_last_checked()` and the restore of the run overrides in `garmin_app_standalone.py`.

### The catch-up decision and the give-up counter (v1.7.9.0, K1)

Why: a day Garmin answers clearly with "nothing" (a skeleton day, a bulk day the API delivers worse) was fetched again in every run, and the oldest days without data sat in front of `MAX_DAYS_PER_SESSION` and held up the days behind them. The reference part is in `REFERENCE_GARMIN.md`, "Give-up counter"; here are the decisions and the limits.

- **An own counter, not `attempts`:** `attempts` is raised by every failed run and by the bulk downgrade and decides `recheck`; it also counts network errors. The new key `empty_answers` counts only clear answers and has two writers (`record_empty_answer`, `reset_empty_answers` in `quality/_maint.py`), so old entries with `attempts` ≥ 2 stay untouched and are not read.
- **Counting needs an unambiguous answer:** `_fetch_and_assess` fills an `info` dict (`failed_endpoints`, `stopped`); a day counts only if no endpoint failed, no stop was requested and the validator was not `critical` because of a missing schema or a non-dict input. Otherwise a defective schema entry would give up every missing day after two runs. The stop state is read from `api._is_stopped()`; do not call `collector._is_stopped()` an extra time — the tests feed it a fixed sequence.
- **Reset only where a day is written:** after a successful write in `main()` and for a confirmed date in `commit_force_refetch()`. Not in `_upsert_quality()`: the bulk downgrade branch calls it with the old label and would delete its own counter, and the mirror import, the repairs and the scan would reset as a side effect.
- **Step 7b before `MAX_DAYS_PER_SESSION`:** the filter takes the days at the limit out of `missing` first. The summary line stands before the early return "All days already present". `GARMIN_SYNC_DATES` skips only the filter; those days still count and reset; the timers fetch through `GARMIN_SYNC_DATES` as well (v1.7.9.1), so a day a timer fetches counts and resets like any other.
- **Two give-up rules for bulk days remain:** `attempts` ≥ 2 only switches `recheck` off (as before), `empty_answers` keeps the day out of the lists. Both rules remain in v1.7.9.1: the timers use the counter, and `attempts` ≥ 2 still only switches `recheck` off.
- **Known limits:** a day for which an endpoint fails every time never counts and is fetched in every run (the log names their number at the end of a run). A day without a quality-log entry cannot be counted (a warning). Two runs on the same calendar day count as two answers (decided, no age limit in the counter). Until v1.7.9.1 the background timers (`timer_run_repair`, the bulk recheck and others) read the quality log directly and did not use the counter; since then three of them do (next section). An aborted save of the log leaves the counter in memory until the next successful save. The mirror import neither reads nor writes `attempts`, `field_backfill_attempts` or `empty_answers`; whether a restored day keeps its counter was only read in the code, not tested.
- **Tests:** `test_collector.py` sections K1a (state before the change, stays true) and K1b (the two errors, each cause that must not count, reset, `SYNC_DATES`, bad counter values, the bulk branches, `info` and the five-tuple, no call of `collector._is_stopped()`), `test_quality.py` section K1 (the four functions, the facade, the constant, `_upsert_quality` and `record_attempt` leave the counter alone, the checksum). Cosmic Ray over the changed lines: see `MAINTENANCE_MUTATION.md`, round v1.7.9.0.

### The retry window, open rechecks and the timers (v1.7.9.1, K2)

Why: after v1.7.9.0 the daily run gave up days Garmin answers with "nothing", but the background timers still offered them; the timer loop stopped silently after a Bulk Recheck run; the retry window of 180 days was replaced by 130 (a measurement of 2026-12-02, see the comment at the constant in `garmin_config.py`); the Archive status did not show the given-up days; and `recheck` flags that outlived the window kept counting. The reference part is in `REFERENCE_GARMIN.md` ("Retry window, open rechecks and the timers", the controller table, "Documented Exceptions"); here are the decisions and the limits.

- **One window, two readers:** `garmin_config.INTRADAY_RETRY_WINDOW_DAYS` (130) and the controller's copy read the same environment variable with the same default. The plan check found that a copy that ignored the variable would make a value set in the environment change the collector only, silently; the equality test therefore also runs with the variable set. The display takes the window from `get_source_stats()`, the panel has no literal.
- **Bulk first, outside the cycle:** `_timer_loop` leaves `_timer_next_mode` unchanged after a Bulk Recheck run (decision of the maintainer). Bulk Recheck therefore has strict priority as long as `timer_run_bulk_recheck` returns days. A bulk day for which an endpoint fails every time never counts for the give-up counter and can block the rest of the cycle; accepted, and no log line says so (the same day is chosen again).
- **A filter only where the counter applies:** Repair, Quality and Bulk Recheck skip a given-up day. The source backfill has no filter (its candidate leaves the list after the fetch); steps and bulk-field backfill have their own `field_backfill_attempts`. `_gave_up()` never raises, because the timers swallow every exception and `None` stops the timer as "Archive complete" (since v1.7.9.9 only if `quality_log_readable()` says the log can be read, otherwise with a message of its own); a table test compares it with `should_catch_up()` for the limits 1, 3 and 5.
- **`given_up` of the display** counts a counter at the limit with a quality that is not `high` (a day filled in later keeps its counter and must not be shown), over all days and not only the window, straight from `quality_log.json` so that it also works without `source/`.
- **Stale flags are read away, not removed:** a migration with dry run and backup was the alternative; the maintainer chose the readers (2026-12-03). Measured on a fixture before the change: the statistics counted every flag, and the daily run fetched a stale bulk day once more (with `GARMIN_REFRESH_FAILED` also a stale API `standard` day). `recheck_is_open()` is pure and leaves the file as it is.
- **The edge day differs on purpose:** `_upsert_quality()` keeps `day_age < window`, the timers, the bulk block and `recheck_is_open()` use `date >= today - window`. Aligning them would change what `_upsert_quality()` writes; the tests pin both (age 129, 130, 150).
- **The controller keeps its own read:** the timers test `date >= today - window` themselves, the same rule as `recheck_is_open()` but without a shared helper; whether to merge them is open (maintainer).
- **Known limits:** a day with a permanent endpoint failure (see above). "Recheck: N" counts a given-up `failed` day inside the window, because `recheck_is_open()` does not read `empty_answers`: "Recheck" and "gave up" overlap. An old entry with quality `low` (the migration in `quality/_io.py` sets `recheck` for it) and a flag older than the window follows the window now and is neither counted nor fetched; not measured on the real archive. A window of about 739000 days or more from the environment variable raises `OverflowError` (the collector behaves the same). An entry without the key `quality` counts as `failed` in the statistics but not in `recheck_is_open()`. The label width of the Source line with a several-digit "gave up" was not looked at, and no test leads `_refresh_archive_info` to the label.
- **Tests:** `test_app_logic.py` sections 24 to 27 (window equality with and without the variable, window edges of the timers and of `get_source_stats`, `_gave_up` against `should_catch_up`, the timer filters, no filter in the three backfills, `get_source_stats` with `window` and `given_up`); `test_qt_app.py` (the timer loop driven directly, Bulk Recheck outside the cycle, `_source_status_text`, the popup); `test_quality.py` sections K2 (window default, age edge of `_upsert_quality()`) and K2a (the value table of `recheck_is_open()`, the statistics fixture); `test_collector.py` section K2a (stale flags in `main()`: bulk day at age 100/130 a candidate, 131/180 not, a `failed` day at age 500 keeps its flag, windows 7 and 200, the log lines equal the statistics). Fixtures with fixed 2024 dates in `test_collector.py` and `test_broker.py` now use relative dates. Cosmic Ray over the changed lines (260 mutants, 242 caught in stage 1) found 10 gaps, closed by 4 checks (the conditions of the three timer filters and of the bulk candidates in `main`: other sources, missing `recheck` key); the 8 equivalent changes are EQ-79 to EQ-86 in `MAINTENANCE_MUTATION.md`.

### The Personal API run, the store and the key (v1.7.9.x)

Why: the official Garmin Connect Personal API is a second access next to `garminconnect`. Its answers are kept in a store of their own (`garmin_data/personal/`), joined with `raw/` per key when a summary or a series is read, and never merged into `raw/`. The line is built in blocks P1 to P6; this text covers P1 to P6 (the switch, the key mask, the entry point, the daily run and the Force-Refetch of variant B, v1.7.9.7). The reference for every function is `REFERENCE_GARMIN.md`; here is what a maintainer has to know.

**The modules and their jobs:**

| Module | Job |
|---|---|
| `garmin_personal_key.py` | The encrypted key (and its expiry date) in `personal_key.enc`; the AES secret in the Credential Manager |
| `garmin_personal_api.py` | The token exchange and one request per day or date range; stop errors latch; fixed error texts |
| `garmin_personal_adapter.py` | Pure: the answers of one day into the raw day format (`MAPPING`), and `device_ids` |
| `garmin_personal_day.py` | One day: fetch the eight endpoints, judge the day, store it or count an empty answer |
| `garmin_personal_run.py` | `select_days`: which days to fetch, newest first |
| `garmin_personal_finish.py` | `summary/`, quality-log entry and mark for the stored days, on a log the caller holds |
| `garmin_personal_orchestrator.py` | `run_personal`: the whole run, the exit code, the finish step and the backup step |
| `garmin_personal_force.py` | The Personal Force-Refetch: `preview` (fetch days again into memory, compare), `commit` (write what the user confirmed, through the owners, with a way back), `finish_days` |
| `garmin_personal_force_run.py` | The flow of the Force-Refetch between the library and the dialogs (v1.7.9.7): the access, its own session log (`personal_force`), the lines, the stop and the fixed texts; `run_preview`, `run_commit`; one session at a time |
| `garmin_personal_lock.py` | The lock against two runs at the same time (v1.7.9.7): `try_lock(path)`, a byte lock on `personal/personal_run.lock`; a leaf |
| `garmin_personal_entry.py` | The entry point of a Personal run (v1.7.9.7): console log, session log, masking, exit code, the two flags; the app and `daily_update` start it |
| `garmin_session_log.py` | The session log file of one run (`log/recent/`, a copy in `log/fail/`, old files removed); not a leaf node: `garmin_redact` is imported inside `start()` (v1.7.9.7) |
| `build_variant.py` | The switch `BUILD_VARIANT` ("A" or "B") with `is_personal_variant()` and `a_only_notice()`; written only by `compiler/select_variant.py` (v1.7.9.7) |
| `garmin_force_refetch.py` | The safety copies of the Personal Force-Refetch (`backup/force_refetch/personal/`, `.../summary/`), next to the older `source/` pair |
| `garmin_personal_writer.py` | The store and its counter file; the takeover functions for backup and mirror; the forced write and the restore of the Personal Force-Refetch; `check_store` |
| `garmin_density.py` | The rule "more content wins" (a leaf node) |
| `garmin_backup_personal.py` | The backup of the store (`garmin_data/backup/personal/`) |

Where the pieces meet the rest of the archive: `garmin_writer` (the resolver: API, Personal, export), `maps/garmin_health_map.py` (the Personal tracks of the series and the sleep percentages), `garmin_container` and `garmin_import_mirror` (the sections `personal` and `personal_source`; steps 4c and 5c of the import), `garmin_collector._run_personal_backup` (step 3g-2), `garmin_silo_check` (check 5: a Personal day is no orphan summary), `garmin_silo_repair`, `panel_archive` (the lines #10 to #12 of the silo check, from `check_store()`) and `garmin_writer.day_winners()` (which source a key of a day comes from, for the display of a force refetch).

**Adding an endpoint:** (1) add it to `ENDPOINTS` in `garmin_personal_api.py` (path, query, style `day` or `range`, `max_days`) — only an endpoint whose path and query a probe has confirmed; (2) if the day run should read it, add it to `DAY_ENDPOINTS` in `garmin_personal_day.py` (a test holds that list against the adapter); (3) teach `build_raw` in `garmin_personal_adapter.py` to take it over (a key is set only when its source has the expected type), and `MAPPING` if values go into `user_summary` or `stress`; (4) the tests that hold the three together: `tests/test_personal_api.py` section 1, `tests/test_personal_adapter.py`, `tests/test_personal_day.py` P2c-2a.1. Whether the new key reaches the summary or a series is a separate step (`garmin_writer`, `garmin_health_map._SERIES_TRACKS`).

**When something goes wrong:**

- *The key is rejected* (HTTP 401 or 404 at the token exchange): the run ends before the first day with exit 2 and `stop_reason` `key`; the text is fixed and holds no key. Create the key again and store it again. `garmin_personal_key.expiry_warning()` warns a week before the stored expiry date; nothing in the app calls it yet.
- *The key cannot be read* (Credential Manager unreadable, AES secret missing, file manipulated): `get_key_status()` answers `(None, text)` with a fixed text; `store_key()` refuses when the Credential Manager cannot be read (whether a secret exists is then unknown), so an existing file is never made unreadable.
- *HTTP 429:* the run ends with exit 2 and `stop_reason` `rate_limit`. Garmin publishes no limit; the pace is `REQUEST_DELAY_SECONDS` (1.0 s) and the budget `GARMIN_MAX_DAYS_PER_SESSION`.
- *The counter file is damaged:* every counter reads 0 and the next `record_empty_answer` replaces the file, so days that were given up are fetched again within the budget. A file that cannot be read (an I/O error) or is of a newer or unknown schema is never written: `record` and `reset` return `None`, the result shows `counter_unwritable`, and the same empty day is tried in every run until the file is looked at by hand.
- *One day comes back in every run:* a day that the store refuses (`write_failed`) or whose endpoint fails (`endpoint_failed`) is neither stored nor counted; it keeps a place of the day budget each time. The result shows it (`waiting`, `had_errors`, `had_incomplete`).
- *The log says "log unreadable":* the finish step is left out and logged; the days stay in the store and are made good by a later run once another program has saved a readable log. The mirror import does the same.
- *The backup:* `garmin_backup_personal.backup_all` is non-fatal (`ok` false and a log line). After a stop by the user nothing that is missing is backed up until the next run or the next sync start.
- *The Archive tab reports a Personal day (lines #10 to #12 of the silo check, v1.7.9.5):* the check only reports, no repair is built (block P4d-3, option C). What helps depends on the kind (corrected after the audit of P4, finding F2):
  - *A damaged raw file* (`personal/raw`, no JSON object): delete the file; the next Personal run fetches the day again by the rules of `select_days` (a day no other source holds at any age, a day another source holds only within the window of 130 days, none at the counter limit). Or import a mirror container that holds the day: step 4c of the import writes over a damaged file.
  - *A damaged source file* (`personal/source`): do not delete it. The day counts as present as long as its raw file is there (the run lists only `personal/raw`), so it would never be fetched again. Import a mirror container, or run a Force-Refetch of the day (variant B, the Force Refetch button).
  - *A wrong head* (the date differs from the file name, another origin, a version that is no positive whole number): the import writes over it unless the copy holds fewer values than the stored file or the same content (then the head fault stays); a version that is no whole number is replaced by the next write of the day (see "Personal store — known open point").
  - *A newer schema* (#11): neither delete nor fetch it again: a file of a newer program version would be replaced by one of the current format. The import leaves it (`kept`); read it with the newer version.
  - *A file that cannot be read* (an I/O error): neither a run, an import nor a Force-Refetch touches it; look at the permissions and the disk.
  - *The counter file* (#12): see "The counter file is damaged" above.
- *A Personal Force-Refetch ends with a word (v1.7.9.6, `locked` v1.7.9.7; the words are the contract of `garmin_personal_force`):* `committed` is a day written; `no_snapshot` means a safety copy could not be made and nothing was written; `log_not_usable` means the quality log may not be extended (nothing was written; a log restored from a backup stays closed until another program saves it); `locked` means the Personal lock was not free (another run holds it, or no lock could be taken) and nothing was written; `kept` means a newer schema stands in the store; `write_failed` and `summary_failed` mean the way back ran (read the `restore` words of the result); `error` is an unexpected failure (the way back ran if it came before the end of the summary step). The part for the quality log is in `finish`: with the reason `save_failed` or `error` the days stay written, run `finish_days(out["finish"]["days"])` again (it touches no silo file and no safety copy); `incomplete` means it saved, but a day got no mark (`counts["no_entry"]` or `counts["failed_days"]`): read `counts` and `days`.

**Known limits** (decided between 2026-12-04 and 2026-12-11; each is pinned by a test or named in a docstring):

- Two runs at the same time are refused by the lock (v1.7.9.7, block P6c): `run_personal()` and the commit of the Force-Refetch take `personal/personal_run.lock` first; a second run ends with exit 1 and `locked`. The lock is a byte lock that the system frees at the end of the process, so a run that was killed leaves no stale lock (it can take a moment to free it). `lock_unavailable` is permanent (the folder cannot be made, no access, not Windows): read the log line; the run does nothing. A preview takes no lock.
- A persistent partial failure (for example 7 of 8 endpoints) never ends the run by itself, only the budget does. The stops at a missing key, 401, 429 and the call budget, and the abort after three days in a row without a usable answer, are hard stops in a background run; `GLA_GUIDELINES.md` names them as an exception to "No hard stop in background pipelines".
- The label of a Personal day comes from `assess_quality` alone: the validator of the collector is not run, so its cap ("more than 3 out_of_range warnings: high becomes standard") does not exist for this source. A day whose answers hold values only outside the daily summary and the intraday heart rate (for example only sleep) counts as empty and is not stored. The entry of a pure Personal day takes its label from the Personal day alone, not from the resolved content (decided in P3c, D4); it differs only for a day that also has bulk aggregates and no entry yet.
- A stop in the middle of a day throws away the answers fetched so far. A hard abort (power loss) loses the entries and marks of the run's days; the days stay stored. A mark that is missing on a day that has an entry is made good by the next run or import (`caught_up`, block P4d-1).
- A `summary/` file that exists is never made again by the finish step (decision E9). A day whose `summary/` came from bulk aggregates gets the Personal values with `regenerate_summaries` (an upgrade of Personal days is not built). For a day with a Personal day the summary passed to `write_day()` is replaced, as it is with aggregates.
- `summary/` is written under `QUALITY_LOCK` (as in `garmin_collector._finish_aggregates`); a large backlog holds the lock for as long as it takes. The quality log is read at the start and at the end only, so a collector in another process that keeps the log in memory can overwrite a mark set in between.
- A stored day file whose `schema_version` is no whole number is replaced (see "Personal store — known open point"); the counter file is never replaced when its version is unknown.
- The adapter does not map everything the old access has: respiration, steps, the stress and step curves, training status, training readiness and race predictions are not set; floors, distance and the minimum and maximum heart rate of `user_summary` differ from the old access on the measured days and are not mapped (`REFERENCE_GARMIN.md`, `garmin_personal_adapter.py`).
- Mirror and import: the check for a Windows device name looks at the part before the first dot, and a path with a colon is refused as a whole (block P4f); the texts of a container that a log line names go through `_log_name`, and the guard in `test_static` is a partial net (a concatenation or a format call is not seen by it), so the rule rests on the function and the review; the import texts of the Archive tab do not tell "already here", "fuller here" and "newer schema" apart.
- The readers `read_day_copy` and `read_counter_copy` of `garmin_backup_personal` have no production caller yet (no silo repair of the Personal store is built: block P4d-3, option C).
- The Personal Force-Refetch (v1.7.9.6, variant B only since v1.7.9.7: `app/outputs/force_refetch_personal.py`): the commit takes the Personal lock, a preview takes none, and a second session of the flow is refused by `garmin_personal_force_run` (`busy`); a second commit of the same day overwrites the safety copies of the first, also when it is then refused with `no_snapshot` (both copies are made before that check), so the way back exists only to the state before the last commit; a day without an earlier file has no way back, and if a write breaks half way a half day can stay; a day that had one of its two files is put back in that file only; an existing quality-log entry is never relabelled (the label of a force-fetched day shows as `quality_before` and `quality_after` in the preview only); the log line "check the day by hand" of the way back also stands when nothing was written; `garmin_writer.restore_day_files` logs a line with a path and an error text when it fails (older code).
- Vulture does not report `preview`, `commit` and `day_winners` as unused (the names occur elsewhere); `preview` and `commit` have a production caller since v1.7.9.7 (`garmin_personal_force_run`); `day_winners` has none (the display of the winner is a candidate in the ROADMAP), and no whitelist entry is needed or wanted (TODO P6.9a).

Tests: see block U of "What is tested".

### Variant B: the switch, the key mask and the entry points (v1.7.9.7)

Why: variant B is the same source tree with the Personal API as its only access. What a maintainer has to know when touching it.

- **The switch:** `garmin/build_variant.py` holds `BUILD_VARIANT`; `python compiler/select_variant.py A|B|--check` is the only writer of that line. The tests (`test_variant.py`) hold the constant, the script and `requirements-personal.txt` in step with `requirements.txt` (one line replaced). The build scripts do not know the variant (they build the state of the constant); an executable for variant B is block v1.7.9.8. `run_T1_B.bat` copies `src` to a test copy, selects B there, builds an own venv and starts the program with a test home. The Windows Credential Manager is not redirected: "Save key" in that copy writes the entry `personal_api_enc_key` for the Windows user.
- **One check for what only A can do:** `a_only_notice(what)` (None in A, a fixed sentence in B). `garmin_api.login()` and `daily_update._run_garmin_sync()` stop in B before they import anything; `app/a_only_guard.py` does the same for six entry points of the app (`blocked()`), and `route()` chooses the Personal path for Sync Garmin and Force-Refetch. An unknown variant is an error and is never read as A; a new A-only entry point gets its own `blocked()` call and a line in `TestVariantBEntryPoints` (`test_qt_app.py`).
- **The key mask:** `app/key_status.py` (the states, no Qt), `app/key_mask.py` (the widget, every function passed in) and `app/key_mask_wiring.py` (the one place that imports the key module and the API); built in `PanelSettings._build_key_mask()` in variant B only. Guards 7h, 7k and 7l hold the imports, the names and that only the mask calls `store_key()` and `clear_key()`. The key field is emptied at once, and a message names the type of an error, never its text. While a sync or the context sync runs, the mask does nothing (K5). If the key store cannot be read, the key can be neither removed nor replaced there: fix the Credential Manager, then remove or replace it.
- **The data folder before an action:** `app/archive_env.apply_base_dir()` sets `GARMIN_OUTPUT_DIR` and reloads `garmin_config`; every new place in `app/` that needs the saved folder calls it first (guard 7i names the thirteen older places). pytest runs have a temporary home (`tests/conftest.py`), so no test touches the real settings; a test that needs the real home reads `GLA_REAL_HOME_FOR_TEST` read-only.
- **The Personal run from the app:** `garmin_personal_entry.main()` is the script the Sync buttons start and the function `daily_update` calls (it returns the flags `had_errors` and `had_incomplete` only for exit code 0). Its session logs are in `log/recent/` and, after a failed or incomplete run, in `log/fail/`. In the daily run variant B has no e-mail, no gap detection and no schema migration (since v1.7.9.8 the version check and the opt-in auto-update run as in variant A, with the variant B release files); a `build_variant.py` that cannot be read ends the run with exit code 3.
- **The Force-Refetch of variant B:** `app/outputs/force_refetch_personal.py` runs the preview in a thread (`run_preview`) and the commit in the GUI thread (`run_commit`); days that cannot be written do not reach the review dialog. A stop by the key, Garmin or the budget keeps the days fetched so far. The dialogs are modal, which is the assumption behind the hand-over of the stop event (guards 7q and 7r).
- **Known limits of the block:** closing the program in the middle of a preview is not measured; `garmin_app_standalone._run` replaces the handlers of the root logger as a whole and sets `_running` only in the thread (a narrow window, the dialogs are modal); the steps backfill, the race-prediction catch-up, the capability scan and the connection test are off in variant B; the live fetch there uses the Personal API (v1.7.9.12), its thread does not count as a running run and the live file's date is not checked; a real run with the real Personal API and a real key is not covered by any test (probe run on a copy).

### The Export Scan and its removal (v1.7.7, removable)

The Export Scan reads a Garmin export and shows what it holds; it never writes to the archive. Everything that belongs to it carries the marker `EXPORT-SCAN v1.7.7` (grep for it; the same list is in the docstring of `garmin/garmin_export_scan.py`). The rows view of v1.7.7.1 is in the same files and carries the same marker; it adds no file.

**Removal list:**
1. `garmin/garmin_export_scan.py`, `garmin/garmin_export_scan_fit.py`, `garmin/garmin_export_scan_day.py` and `tests/test_export_scan.py`, `tests/test_export_scan_fit.py`, `tests/test_export_scan_day.py`.
2. `compiler/build_manifest.py` — the `SHARED_SCRIPTS` and `SCRIPT_SIGNATURES_BASE` entries of the three modules and of the three popup modules, and `README_EXPORT_SCAN.md` in `INFO_INCLUDE`.
3. `run_tests.ps1` and `tests/conftest.py` — the three test file entries.
4. `app/popups/export_scan.py`, `app/popups/_export_scan_model.py`, `app/popups/_export_scan_units.py`.
5. `app/panel_outputs.py` — the import of `export_scan`, the "Export Scan" button next to "API Scan" and `_open_export_scan_window()`; `tests/test_qt_app.py` — the classes `TestExportScanModel` and `TestExportScanWindow`.
6. `docs/README_EXPORT_SCAN.md`. Docs: the module sections in `REFERENCE_GARMIN.md`, the invariant bullets in `REFERENCE_GARMIN.md` and `REFERENCE_INVARIANTS.md`, the tree lines and the popup row in `REFERENCE_GLOBAL.md`, the rows in `MAINTENANCE_GLOBAL.md`, the owner rows and the test paragraph T here, the rows in `GLA_GUIDELINES.md`, the paragraph in `USER_GUIDE.txt`, the sentence in `README_APP.md`, the bullets in `README.md` and `REFERENCE_GARMIN_EXPORT.md`. `CHANGELOG.md` stays as history.

What stays when it is removed: nothing of it is used elsewhere (`garmin_bulk_export_scanner`, `garmin_bulk_fit_reader` and `garmin_bulk_normalizer` stay as they are). `garmin_bulk_export_scanner`'s import of `bisect` and `array` is listed for the build as before.

## Quality tracking

Every downloaded file is assessed immediately. Result stored in `quality_log.json`.

**Why content-based quality:**
A response for an older day can contain daily aggregates only — valid JSON, far less content. File size is unreliable. Content inspection is the only safe method.

**Quality levels:**

| Level | Condition | Background Timer |
|---|---|---|
| `high` | Intraday data present (`heartRateValues` or `stressValuesArray` has entries) | Never re-downloaded |
| `standard` | Daily aggregates present, no intraday — as good as it gets for this day | Never re-downloaded unless `source=bulk` within the 130-day retry window |
| `failed` | API error — no usable data | Re-tried until successful, or until given up: after `EMPTY_ANSWER_LIMIT` (2) clear empty answers the daily run (v1.7.9.0) and the timers Repair, Quality and Bulk Recheck (v1.7.9.1) no longer fetch the day |

**Downgrade protection:** `high` stays `high`. No legitimate path exists for a `high` day to become lower quality.

---

## Sync modes

| Mode | Behaviour |
|---|---|
| `"recent"` | Last `SYNC_DAYS` days (default 90) |
| `"range"` | `SYNC_FROM` to `SYNC_TO` |
| `"auto"` | `first_day` → today. `first_day` detected once, stored permanently |

---

## Per-day resume safety

`_save_quality_log()` is called after every individual day (upgrade, downgrade, and error paths alike) — every day is its own atomic resume point. If interrupted, the next run resumes from the first unwritten day. Replaces the earlier chunk-based flushing (`SYNC_CHUNK_SIZE`, removed v1.4.2) — no separate checkpoint state needed. Does not affect `run_import()`.

---

## Known Garmin API quirks

- `get_fitnessAge()` (camelCase, no `_data` suffix) does not exist in
  current `garminconnect` versions — removed. Not to be confused with
  `get_fitnessage_data()` (the actual API-Capability-Scan candidate, wired
  into the broker as `fitness_age` in v1.6.8 Session 4) — different method,
  confirmed present and functional.
- `get_devices()` may return non-dict entries — filtered with `isinstance(d, dict)`.
- **Stress data:** `stress.stressValuesArray` as `[ts_ms, value]` pairs. Subtract `stressChartValueOffset` if present. Negative = unmeasured, filtered out.
- **Body Battery:** `stress.bodyBatteryValuesArray` as `[ts_ms, "MEASURED", level, version]`. Level at index 2.
- Login may require browser captcha on first run or after long inactivity — run manually in terminal.

---

## Session log behaviour

- Manual syncs: `log/recent/garmin_YYYY-MM-DD_HHMMSS.log`
- Background timer: `log/recent/garmin_background_YYYY-MM-DD_HHMMSS.log`
- Daily run, variant A: `log/recent/garmin_daily_YYYY-MM-DD_HHMMSS.log` (since v1.7.9.9; before, these files were named like manual syncs)
- Error sessions additionally copied to `log/fail/`
- `log/recent/` capped at 30 files — oldest deleted automatically
- `log/fail/` has no automatic limit
- Always written at DEBUG regardless of GUI log toggle
- Force-Refetch (v1.7.1.7): own rolling log at
  `log/force_refetch/force_refetch_YYYY-MM-DD_HHMMSS.log`
  (`garmin_collector.py::_start_force_refetch_log()`/
  `_close_force_refetch_log()`), capped at 30 files — same rotation shape
  as `log/recent/` above, own directory, no `log/fail/`-style error copy.
  Always DEBUG — includes `garmin_api.py::api_call()`'s per-endpoint
  "Fetching {label} ..." line, which is silent in a normal sync session
  (default `INFO`)
