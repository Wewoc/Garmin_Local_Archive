# Garmin Local Archive — Mutation Testing Guide

How the tests are checked for blind spots, which rounds have been run, and the list of
mutants that are known to be equivalent (changes the tests cannot and need not notice).
For the test suite itself see `MAINTENANCE_GLOBAL.md`.

> A mutation test changes one spot in the code (for example `<` to `<=`) and runs the
> tests. If a test fails, the change was **caught**. If every test still passes, the
> mutant **survived**: either the tests miss a behaviour, or the change is harmless
> (an **equivalent** mutant). The repository is never touched; all runs work on a copy.

---

## Tools

Both tools live outside the repository (maintainer tooling, not shipped).

| Tool | Use |
|---|---|
| `run_mutation.py` (Cosmic Ray 8.7.0) | Systematic run over one module at a time against its own test file (stage 1), then every survivor against all other test files (stage 2). `--lines` limits a run to given source lines (one module), `--resume` continues an interrupted run. New modules need an entry in its `TEST_FOR` table, otherwise they are skipped silently. |
| Hand-picked mutant lists (`mutate_vX.py`) | One list per build step: a fresh copy of `src/`, one exact-text replacement per mutant, the suite named for it must go red. Used for rules that a generic operator does not reach (limits, order of checks, the choice of a source). |

Both start from a fresh copy of `src/`; a run on the working tree is never done.

## How a round runs

1. Fix the scope: new modules completely, changed modules on the changed lines only
   (`git diff` against the last measured state gives the line ranges).
2. Stage 1 per module, then stage 2 for the survivors.
3. Judge every survivor: add a test (a regression check that fails on the mutant), or
   record it below as equivalent with the reason. Survivors that only touch log text or
   formatting are judged like any other; the tool's "format/log" label is only a guess.
4. Re-run the mutants of the new tests (`MUT_ONLY` for hand lists, `--lines` for Cosmic Ray).
5. Only tests and this file change in a mutation round, never the behaviour. A behaviour
   problem found on the way goes to the ROADMAP as a finding.

## Writing tests that a mutant cannot pass by chance

Every one of these cost a surviving mutant at least once:

- Choose data so that the mutated and the original code give **different** results: a
  boundary test needs a value exactly on the boundary; a counter test needs a counter
  that is not already at its limit; a type test needs a value of the wrong type.
- A check that only runs on days which already hold the target value cannot catch `<=`
  instead of `<`.
- A test that checks log lines has to lift the suite's global `logging.disable` itself
  and restore it afterwards.
- No test with a fixed date that becomes "today" tomorrow.
- Count the anchor hits per mutant (exactly one); a mutant whose anchor does not hit is
  not a mutant.
- A test run is red only through its exit code or a failing check with a number above 0
  before "failed" — the word "failed" alone also appears in "0 failed".

## Rounds

| Round | Method | Scope | Result |
|---|---|---|---|
| v1.7.4.0.3 / v1.7.4.0.4 | Cosmic Ray, stage 1 + 2 (2026-10-05) | `src/garmin/` as of v1.7.4 (27 modules) | Gaps closed in v1.7.4.0.3; behaviour findings fixed in v1.7.4.0.4. Survivors that were not individually judged stay in the run's `survivors.json` and are **not** listed as equivalent here. |
| v1.7.6.9 | hand list | device repair | 56 mutants |
| v1.7.6.10 | hand list | race-prediction repair, normalizer | 56 mutants, all caught |
| v1.7.6.11 | hand list against the property tests | bulk writer, normalizer, rules, prediction plan, backup, FIT reader, export scanner | 74 mutants, 73 caught, 1 equivalent (not named in the notes) |
| v1.7.6.11.1 | hand list | import path check and robustness | 33 mutants, 31 caught, 2 equivalent (EQ-12, EQ-13) |
| v1.7.6.11.2 | hand list | prediction catch-up and its wiring | 67 mutants, 66 caught, 1 equivalent (EQ-14) |
| v1.7.6.12 | Cosmic Ray, stage 1 + 2 (2026-11-09) | all modules built in v1.7.6.x; changed lines of the core modules and of the mirror import | 9905 mutants in stage 1, 8343 caught; every survivor judged, 434 new checks, the rest equivalent (EQ-16 to EQ-46), see below |
| v1.7.7 | Cosmic Ray, stage 1, then the survivor lines again (2026-11-13) | the three modules of the Export Scan: `garmin_export_scan`, `garmin_export_scan_fit`, `garmin_export_scan_day` | 1884 mutants, 1626 caught in stage 1; every survivor judged, 64 new checks, the rest equivalent (EQ-48 to EQ-55), see below |
| v1.7.7.1 | Cosmic Ray, stage 1, then the survivor lines again (2026-11-17), and hand lists for the model and the window | the new lines of `garmin_export_scan` (`read_rows`, `_family_rows`, `_cell`, the two constants); the model and the window by hand lists | 159 mutants, 147 caught in stage 1; every survivor judged, 5 new checks, the rest equivalent (EQ-56, EQ-57), see below |
| v1.7.8 | Cosmic Ray, stage 1, then the survivor lines again (2026-11-18) | the five modules of the package `diary/` (catalogue, model, reader, writer, backup); the tab, the dialogs and the entry editor by hand tests only (decision of the maintainer) | 1697 mutants, 1491 caught in stage 1; every survivor judged, 77 new checks, the rest equivalent (EQ-58 to EQ-61), see below |
| v1.7.8.1 | Cosmic Ray, stage 1, then the survivor lines again (2026-11-20) | the new modules of the diary connection: `maps/diary_map`, `clients/mcp_diary`, `layouts/dash_diary`, `layouts/dash_intraday`, and the search rules of `diary/diary_model` (lines 491-515); the HTML and JavaScript of the day view, the opt-in, the cache and the export wiring by their tests only | 550 mutants, 469 caught in stage 1; every survivor judged, 31 new checks, the rest equivalent (EQ-62 to EQ-66), see below |
| v1.7.9.0 | Cosmic Ray, stage 1, then the survivor lines again and stage 2 for the constant (2026-12-03) | the changed lines of K1: `quality/_maint` (the four counter functions), `garmin_collector` (give-up filter, counting, reset), `garmin_config` (`EMPTY_ANSWER_LIMIT`); the facade `garmin_quality` has no operator to change | 178 mutants, 165 caught in stage 1; every survivor judged, 4 new checks, 6 equivalent (EQ-74 to EQ-78), the 2 on the constant caught by `test_quality.py`, see below |
| v1.7.9.1 | Cosmic Ray, stage 1, then the survivor lines again (2026-12-03) | the changed lines of K2: `quality/_maint` (`recheck_is_open`), `quality/_stats`, `garmin_collector` (candidate lists, log lines), `garmin_config` (window default), `app/garmin_app_controller` (window, `_gave_up`, `get_source_stats`, timer filters), `app/panel_timer` (loop change), `app/panel_archive` (Source line, popup filter); the GUI wiring of the Archive panel by its tests only | 260 mutants, 242 caught in stage 1; every survivor judged, 4 new checks, 8 equivalent (EQ-79 to EQ-86), see below |

### v1.7.6.12

Scope: the modules built during v1.7.6.x in full; `garmin_import_mirror` and the core modules they touched (`garmin_collector`, `garmin_writer`, `garmin_normalizer`,
`garmin_import`, `garmin_api`, `quality/*`) on the changed lines only. `garmin_extended_anaysis.py` is left out on purpose (easter egg, no tests).

Stage 1 (every mutant against the tests of its own module), 32 modules:

| Group | Modules | Mutants | Caught | Survived |
|---|---|---:|---:|---:|
| Bulk store, backups, repairs, migration | `garmin_backup_bulk`, `garmin_backup_common`, `garmin_bulk_export_scanner`, `garmin_bulk_fit_reader`, `garmin_bulk_import`, `garmin_bulk_json_import`, `garmin_bulk_normalizer`, `garmin_bulk_rebuild`, `garmin_bulk_writer`, `garmin_catchup_predictions`, `garmin_migration_snapshot`, `garmin_repair_devices`, `garmin_repair_predictions`, `garmin_repair_resting_hr`, `garmin_track_migration` | 6539 | 5491 | 1041 |
| Backup, container, silo, import | `garmin_backup`, `garmin_backup_source`, `garmin_container`, `garmin_mirror`, `garmin_import`, `garmin_silo_check`, `garmin_silo_repair` | 1978 | 1833 | 143 |
| Mirror import (changed lines) | `garmin_import_mirror` | 333 | 284 | 49 |
| Core modules (changed lines) | `garmin_collector`, `garmin_normalizer`, `garmin_writer`, `quality/_maint`, `garmin_api`, `garmin_config`, `garmin_source_writer`, `quality/_io`, `quality/_assess` | 1055 | 735 | 320 |
| **Total** | 32 modules | **9905** | **8343** | **1553** |

The difference between the mutants and caught plus survived (9 in all) are mutants that could not be run (incompetent: the changed code did not compile or the test run did not start).
The caught share of the first stage depends on how much a module does with text (progress and result lines, stop reasons) and with boundaries; the numbers say where to look, not how good a module is.
Every survivor was run against all other suites (stage 2; `garmin_normalizer` could not be cross-checked because its baseline was red in stage 2 and was judged in full) and then judged one by one. After the new tests,
the changed lines were run again, repeatedly, until only the equivalent changes of the list below were left. 434 new checks in 26 existing test files (sections "mutation round v1.7.6.12"); no new test file;
no production code changed.

What the round found in the tests (none of it in the code): progress and result lines with numbers that equalled their input by chance (ten folders: `10 * done // 10 == done`); a stop reason compared with `>=`;
a `break` that no test told from a `continue`; a ZIP entry identical to a file outside the ZIP; limits of counters and sizes without a value exactly on the boundary; negative milliseconds, path parts and `..`;
the device and field marks of the quality log; comparisons of values that come from the environment at run time; a boundary of seconds tested only with `:00`; a cleanup that an earlier test had already made invisible.
One finding concerns the code, not the tests (F-29, register `AUDIT_FINDINGS_v1_7_6.md`, not fixed): the date check `_valid_date` exists in nine near-identical copies and on Python 3.11 and later passes the ISO week form
(`2025-W35-3`) in seven of them.

Not tested: the mutants that only an input the program never produces can tell apart (EQ-20); the first-stage survivors of `garmin_import_mirror` outside the changed lines.

### v1.7.7

Scope: the three modules of the Export Scan that live in `src/garmin/` in full (`garmin_export_scan`, `garmin_export_scan_fit`, `garmin_export_scan_day`); the window, the model, the units table and the Help
button live in `src/app/popups/`, which the tool does not reach: they were checked with hand lists during the build steps (not counted here). No stage 2: these modules are reached by their own test files and by the
Export Scan tests of `test_qt_app.py`, which stage 2 leaves out on purpose.

Stage 1 (every mutant against the tests of its own module):

| Module | Test file | Mutants | Caught | Survived |
|---|---|---:|---:|---:|
| `garmin_export_scan` | `test_export_scan.py` | 1440 | 1230 | 210 |
| `garmin_export_scan_fit` | `test_export_scan_fit.py` | 215 | 186 | 29 |
| `garmin_export_scan_day` | `test_export_scan_day.py` | 229 | 210 | 19 |
| **Total** | | **1884** | **1626** | **258** |

All 258 survivors were judged one by one. 64 new checks in the three test files (sections "mutation round v1.7.7": 48 in `test_export_scan.py`, 10 in `test_export_scan_fit.py`, 6 in `test_export_scan_day.py`); no new test file;
no production code changed. The survivor lines were run again twice: 87 mutants were left after the first re-run, 84 after the second (the three that were left because of a test gap were closed), and those 84 are the equivalent
changes of EQ-48 to EQ-55.

What the round found in the tests (none of it in the code): the limits without a value exactly on the border (500 fields per family, 16 levels of depth, 200 folders, the 25 hours of the day finder, the year range); a bad file, a file that is
too large or a row that is no object that no test followed by a good one (a `continue` against a `break`); a stop that was asked again for every file that was left; a progress number that was right but reported one file too early; the
defaults of a result; the lines of the text report (each of the "or" conditions needs a case where only that one holds); a median, a mean and a histogram checked with numbers that every wrong operator also gets right; two floats that are one
object because the compiler folded them.

### v1.7.7.1

Scope: the new lines of `garmin_export_scan` (`read_rows`, `_family_rows`, `_cell` and the two constants: lines 581-582 and 697-811, run with `--only garmin_export_scan --lines`). The model and the window live in `src/app/popups/`, which the tool does not reach: they were checked with hand lists during the build steps and are not counted in the table (58 mutants for `read_rows` and `_family_rows` with 57 caught and one equivalent, 60 for the rows part of the model all caught, 75 for the window, the field dialog and `rows_fields` with 69 caught and six equivalent or redundant, 7 changes of the guide test all caught). No stage 2.

Stage 1: `garmin_export_scan` against `test_export_scan.py`: 159 mutants, 147 caught, 12 survived. All 12 were judged one by one: 5 gaps in the tests and 7 equivalent changes (EQ-56, EQ-57). 5 new checks (section "10c. mutation round v1.7.7.1" of `test_export_scan.py`); no new test file; no production code changed. The survivor lines were run again: 74 mutants, 67 caught; the 7 that are left are the equivalent changes of EQ-56 and EQ-57.

What the round found in the tests (none of it in the code): a stop that does not end the walk (a `break` against a `continue`: a stop function that says yes only once went unnoticed, because the tests used one that always says yes); a damaged or too large file in the middle of the files (only one at the end was tested: a `continue` against a `break`); the counts of an unsupported read, which have to stay at 0 (the starting values were not looked at); the count of true values, tested with as many true as false values, so that counting the false ones gave the same number. The hand lists found gaps of the same kinds before the round: a column without a value, a count that equals the number of rows by chance, the border of exactly four columns, a text for only one of two counts, the check of an unknown export.

### v1.7.8

Scope: the package `diary/` in full (`diary_catalog`, `diary_model`, `diary_reader`, `diary_writer`, `diary_backup`, run with `--only diary`; the tool takes modules outside `src/garmin/` and test files that run with pytest since this round).
The tab, the dialogs and the entry editor live in `src/app/` and were not run through the tool (decision of the maintainer: the hand tests of the build steps are enough there). No stage 2: the package is reached by its own test file,
`test_diary.py`, and the mirror import of the diary by `test_import_mirror.py`, which is not part of this run.

Stage 1 (every mutant against `test_diary.py`):

| Module | Mutants | Caught | Survived |
|---|---:|---:|---:|
| `diary_catalog` | 11 | 11 | 0 |
| `diary_model` | 577 | 526 | 51 |
| `diary_reader` | 196 | 179 | 17 |
| `diary_writer` | 611 | 522 | 89 |
| `diary_backup` | 302 | 253 | 49 |
| **Total** | **1697** | **1491** | **206** |

All 206 survivors were judged one by one. 77 new checks in `test_diary.py` (section "11. Gaps found by the mutation round (v1.7.8)", 611 to 688); no new test file; no production code changed. The survivor lines were run again
(the lines around them, 1,282 mutants, and the three constants and two lines of the writer once more): 68 mutants are left, and they are the equivalent changes of EQ-58 to EQ-61.

What the round found in the tests (none of it in the code): the retry on a locked file was tested for the number of tries but not for the pauses (0.1, 0.2, 0.3, 0.4 s) and not for the error that is raised after the last try; a `.tmp` that cannot be removed
while the write already failed; `fsync` that the file system does not support; the limits of the note, the unit, the label and the number of values only with the constant of the module itself (a changed constant moved the test with it: the tests now
carry the literal values); an empty list of one field that ends the loop (`continue` against `break`) in `save_day`, and the loops over entries, definitions, fields and history items that stop at the first problem (each loop needs a case with a problem
before and after); `recover_master` for a newer or damaged list with and without days, with a day of a newer version in between, with catalogue keys only (`next_id` 1) and with a catalogue definition that differs from the one in the day; `restore_history`
for a note that sorts higher than the present one and for a state that differs only in its entries; `restore_master` with a day of a newer version; the flags taken off again (`True` to `False`); a catalogue field renamed to its own name in other capitals
(the key is not the same object as the catalogue key); a snippet that starts exactly 40 characters in, and one that ends with the match in a long note; the whole answer of a refused search; the count of days read when a search stops at its limit;
`next_id` 1 as the smallest valid value and 0 as the first invalid one with no field to catch it by another rule; a schema version below 1; a snapshot definition that no entry uses; a copy that is longer than the file and sorts higher (`old >= data`);
a valid backup copy given back (the first condition of `read_valid_*_copy`); the sum of failed copies and failed refreshes with both different from zero (`|` and `^` look like `+` with one zero); a backup copy inside a monthly ZIP behind a stray file in the folder.

Not tested: the mutants that no input can tell apart (EQ-58 to EQ-61), the retry on a locked file at the exact fifth try (a sixth try never happens, the fifth raises), and the app modules of the diary (hand tests only).

### v1.7.8.1

Scope: the new modules of the connection of the diary (`maps/diary_map`, `clients/mcp_diary`, `layouts/dash_diary`, `layouts/dash_intraday`) and the lines 491-515 of `diary/diary_model` (`parse_query`, `note_snippet`: the search rules the reader and the MCP tool share),
run with `--only <module>` and for `diary_model` with `--lines 491-515`. The runner got the four modules in `EXTRA_PATH` and `TEST_FOR`, and `maps` is copied into the work folder now (before, `src/maps` was left out of the copy: `diary_map` and the tests of this round need it).
Not run through the tool: `layouts/render/intraday_block.py` and the renderers (HTML and JavaScript; tests plus the look of the maintainer), the tab, the opt-in (`garmin_config`), the cache (`mcp_sql`, `mcp_update`, `gateway_map`) and the export wiring (their own tests).

Stage 1 (every mutant against the test file of its module):

| Module | Test file | Mutants | Caught | Survived |
|---|---|---:|---:|---:|
| `maps/diary_map` | `test_diary_map.py` | 94 | 85 | 9 |
| `clients/mcp_diary` | `test_mcp_diary.py` | 283 | 226 | 57 |
| `layouts/dash_diary` | `test_dash_diary.py` | 79 | 67 | 12 |
| `layouts/dash_intraday` | `test_dash_diary.py` | 11 | 10 | 1 |
| `diary/diary_model` (lines 491-515) | `test_diary.py` | 83 | 81 | 2 |
| **Total** | | **550** | **469** | **81** |

All 81 survivors were judged one by one: 42 gaps in the tests and 39 equivalent changes (EQ-62 to EQ-66). 31 new checks: `test_diary_map.py` 79 to 81, `test_dash_diary.py` 66 to 73, `test_mcp_diary.py` 137 to 159; no new test file; no production code changed.
The survivor lines were run again (348 mutants: `mcp_diary` 207, `dash_diary` 42, `dash_intraday` 10, `diary_map` 51, `diary_model` 38): 309 caught, 39 left, and they are exactly the equivalent changes of EQ-62 to EQ-66 (none of them is new against the first run).

What the round found in the tests (none of it in the code): the finding of a field was tested only through `query_diary` with names that the substring step catches, so the near-match step (the flag that marks a substitution, the near names of an unknown field, `did_you_mean` that must be absent when there is no near name),
the minimum length of three letters (a part of two letters must not be looked for), keys and names that sort before and after what is typed (the flag of a substitution) and a blank or non-text field name went unnoticed; the limits of the search (50 by default, 200 at most) only with two notes in the cache,
so a changed constant could not be seen (the tests now put 205 notes into the cache for the run and remove them again); `searched` and the stop after the limit; a limit of 2 (a limit that is not 1); a range of one day (`from > to` against `>=`) and the real number of days in the error of a too long range (an odd number of days: `+ 1` against `| 1` and `^ 1`);
`empty` that must come only when there is neither an entry nor a note (a day with entries and no note asked for, a day with a note and no entries); a field filter that skips the first key of a day (`continue` against `break`); the default values of a field without the optional keys; an error inside `diary_pointer` that must not reach the caller;
the cut of the list of fields at 30; in `dash_diary` the text of numbers (a float cut to ten digits, a whole float that is not written in the e-form, a large int), the state "unsupported" that sorts after "ok" in three functions, and the loop of `build_payload` that must go on after a day without content and after a day that went bad between the two reads (counted once);
in `diary_map` a field list of a newer version (state "unsupported") that sorts after "ok" in `get_presence`.

Not tested: the mutants that no input can tell apart (EQ-62 to EQ-66), the HTML and JavaScript of the day view and the diary box (checked by tests on the page text and by the look of the maintainer), and the tab and the opt-in dialogs (hand tests).

### v1.7.8.2

Scope: `atomic_io` (the whole module) and the changed lines of the writers that moved to it (the blocks that write through `atomic_io`): one run per module with `--only <module> --lines <ranges>`, started in a row by a small batch file (a work folder per run, four seconds between two starts, home and archive of the tests in a scratch folder).
The runner got entries for the new modules: `atomic_io` in `TEST_FOR`; `context/context_writer`, `clients/chat_session_store`, `clients/mcp_update` and `layouts/garmin_mobile_landing` in `EXTRA_PATH` and `TEST_FOR`; `test_chat_session_store` is a pytest file (`PYTEST_ARGS`). Not run through the tool: the ZIP writers (not converted) and `crash_handler`.

Stage 1 (every mutant against the test file of its module; stage 2 was not run, the survivors are judged one by one below):

| Module | Test file | Mutants | Caught | Survived |
|---|---|---:|---:|---:|
| `atomic_io` | `test_atomic_io.py` | 172 | 164 | 8 |
| `garmin_writer` (write blocks) | `test_writer.py` | 91 | 90 | 1 |
| `quality/_io` (write blocks) | `test_quality.py` | 23 | 22 | 1 |
| `garmin_source_writer` (write blocks) | `test_source_writer.py` | 15 | 14 | 1 |
| `garmin_bulk_writer` (write blocks) | `test_bulk_writer.py` | 38 | 38 | 0 |
| `garmin_container` (write block) | `test_container_mirror.py` | 3 | 2 | 1 |
| `garmin_api_capability` (`save_config`) | `test_api_capability.py` | 5 | 5 | 0 |
| `garmin_export_scan` (`write_report`) | `test_export_scan.py` | 16 | 16 | 0 |
| `diary/diary_writer` (write blocks) | `test_diary.py` | 81 | 78 | 3 |
| `diary/diary_backup` (`_write_atomic`) | `test_diary.py` | 0 | 0 | 0 |
| `context/context_writer` | `test_local_context.py` | 67 | 66 | 1 |
| `clients/chat_session_store` (`save_session`) | `test_chat_session_store.py` | 33 | 31 | 2 |
| `clients/mcp_update` (`_write_context_resync_ack`) | `test_mcp.py` | 3 | 3 | 0 |
| `layouts/garmin_mobile_landing` (`write_index_html`) | `test_dashboard.py` | 13 | 13 | 0 |
| **Total** | | **560** | **542** | **18** |

All 18 survivors were judged one by one: 3 gaps in the tests and 15 equivalent changes (EQ-67 to EQ-73). The three gaps (none in the code): a failing source backup inside `patch_source_field` is only a warning and the patch still counts (`test_source_writer.py` 106 to 107); the raw file of `context_writer` was checked with ASCII text only, so `ensure_ascii` could change unseen (the example holds non-ASCII text now); a chat session without the key `datasource` must save with `source_hash` `None` (`test_chat_session_store.py` 39 to 40). The three lines were run again: caught (the one left on the line of the third is the equivalent `is`, EQ-73).
`diary_backup._write_atomic` has no mutable operator in its changed lines, so that run had no mutant. The tests of the converted modules also pin what the old code did (written before the change and green on the old module), count `fsync` and the pauses of the retry, and the tests of the helper pin which `fsync` errors the soft mode raises.

### v1.7.9.0

Scope: the changed lines of K1 (the retry decision and the counter `empty_answers`): one run per module with `--only <module> --lines <ranges>` (`quality/_maint` 346-409, `garmin_collector` 17 ranges, `garmin_config` 233-238), started in a row by a small batch file; then the survivor lines again; stage 2 for the one module whose own test file does not cover its constant. Home and archive of the tests in a scratch folder. The facade `garmin_quality.py` only re-exports names and holds no operator.

Stage 1 (every mutant against the test file of its module):

| Module | Test file | Mutants | Caught | Survived |
|---|---|---:|---:|---:|
| `quality/_maint` (counter functions) | `test_quality.py` | 80 | 77 | 3 |
| `garmin_collector` (K1 lines) | `test_collector.py` | 96 | 88 | 8 |
| `garmin_config` (`EMPTY_ANSWER_LIMIT`) | `test_basics.py` | 2 | 0 | 2 |
| **Total** | | **178** | **165** | **13** |

All 13 survivors were judged one by one: 5 gaps in the tests (none in the code), 6 equivalent changes (EQ-74 to EQ-78; EQ-74 covers two mutants) and the 2 mutants on the constant, which `test_basics.py` does not read: stage 2 showed `test_quality.py` catches both (it pins `EMPTY_ANSWER_LIMIT == 2`), so they are covered, not gaps (the runner maps `garmin_config` to `test_basics`).

The five gaps: `reset_empty_answers` took the first entry whose date is *later* than the key (`==` → `>=`; a later date listed first is now in `test_quality.py`); `_clear_empty_answer` accepted `stopped` equal to a 0 (`is not False` → `!= False`); `_count_empty_answer` returned the "did not count" signal for a day that counted (`return False` → `True`) and, in two mutants of the stop test, treated a 0 or a missing `stopped` like "no stop" (`is False` → `==` / `<=`; the second raises on a missing key). The four checks are in `test_collector.py` (section K1b (i)). The survivor lines were run again: the five are caught, only the equivalents are left.

### v1.7.9.1

Scope: the changed lines of K2 (the retry window, `recheck_is_open`, the timer filters, the Source line): one run per module with `--only <module> --lines <ranges>`, started in a row by a small batch file; then the survivor lines again. The runner got entries for `app/garmin_app_controller`, `app/panel_timer` and `app/panel_archive` for this round (outside the repo); each is run against `test_app_logic.py` (controller) or `test_qt_app.py` (the two panels). Home and archive of the tests in a scratch folder.

Stage 1 (every mutant against the test file of its module):

| Module | Test file | Mutants | Caught | Survived |
|---|---|---:|---:|---:|
| `quality/_maint` (`recheck_is_open`) | `test_quality.py` | 38 | 38 | 0 |
| `quality/_stats` | `test_quality.py` | 1 | 1 | 0 |
| `garmin_config` (window default) | `test_basics.py` | 0 | 0 | 0 |
| `garmin_collector` (K2 lines) | `test_collector.py` | 12 | 11 | 1 |
| `app/garmin_app_controller` | `test_app_logic.py` | 161 | 149 | 12 |
| `app/panel_timer` | `test_qt_app.py` | 32 | 29 | 3 |
| `app/panel_archive` | `test_qt_app.py` | 16 | 14 | 2 |
| **Total** | | **260** | **242** | **18** |

All 18 survivors were judged one by one: 10 gaps in the tests (none in the code) and 8 equivalent changes (EQ-79 to EQ-86; the 3 on `_gave_up` at the first run too).

The gaps: in `timer_run_repair` the condition `quality == "failed"` read as `<=` and the default of `recheck` (True) read as False were not told apart (a failed day without the key `recheck` was not in any test); in `timer_run_bulk_recheck` the condition `source == "bulk"` read as `<=`, `>=` and `is not` and the default of `recheck` (False) read as True survived; in `timer_run_quality` the condition `source != "bulk"` read as `<`, `<=` and `is not` survived; in `garmin_collector` (`main`, the bulk candidates) `source == "bulk"` read as `>=` survived, because no test had a day of a source that sorts after `bulk`. Three new checks in `test_app_logic.py` (section 26, one per timer, with days of the sources `api`, `bulk` and `personal` and with missing keys) and one in `test_collector.py` (section K2a, a `personal` day with `recheck` set is no bulk candidate). The survivor lines were run again: the controller keeps only the 3 equivalent changes on `_gave_up` (EQ-79 to EQ-81; 40 of 43 caught), the collector has none left (8 of 8 caught).

The equivalent changes: see EQ-79 to EQ-86 below. The three on `panel_timer` and the two on `panel_archive` were judged without a second run: no input can make them differ (reason in the table).

### v1.7.9.10

Cosmic Ray over the modules of v1.7.9.x (new modules completely, changed modules on their changed lines), run
2026-12-29 and 2026-12-30 with Python 3.14, together with two new property test files
(`test_prop_personal_rules.py`, `test_prop_personal_store.py`). `garmin_live_fetch` and the stop-signal places
were left out. Stage 2 ran each survivor against the test files that name its module, not against the whole suite.

| | Mutants |
|---|---:|
| Run in stage 1 | 6,948 |
| Caught by the module's own test file | 5,756 |
| Could not run | 3 |
| Survived stage 1 | 1,189 |
| - caught by another test file | 77 |
| - a changed type annotation (not evaluated by Python 3.14, EQ-87) | 319 |
| - open after stage 2 | 793 |

The 793 open mutants were read line by line. 106 touched archive data, the key and access, deletion or publishing
and were given to new tests (`test_gaps_archive.py`, `test_gaps_access.py`, `test_gaps_build.py`): 83 are caught,
23 turned out to be equivalent (EQ-88 to EQ-96). The rest stays open and is **not** listed as equivalent: 409 judged
as not worth a test (log text, counters, display) and 278 judged from the code to have no effect, without a test run
that proves it.

## Equivalent mutants

An entry is only made when a protocol names it. Where an older protocol only says "one
equivalent" without naming it, the entry says so; the reason is then not recorded and
must not be assumed.

| ID | Version | Module | Mutation | Why it is equivalent |
|---|---|---|---|---|
| EQ-01 | v1.7.6.1 | `garmin_bulk_writer.py` | `new >= old` | Not recorded in the protocol (named as equivalent). |
| EQ-02 | v1.7.6.1 | `garmin_writer.py` | the date check in `rebuild_summary` | Changes nothing in the result; stays as a clear error message. |
| EQ-03 | v1.7.6.1 | `garmin_import.py` | default value of a function that is never called without a value | The default is never used. |
| EQ-04 | v1.7.6.1 | collector / quality block | one mutant, not named | Not recorded in the protocol. |
| EQ-05 | v1.7.6.1 | bulk import / bulk normalizer | one mutant, not named | Not recorded in the protocol. |
| EQ-06 | v1.7.6.1 | `garmin_bulk_normalizer.py` (`plan_days`) | `isinstance` check replaced by `if window:` | `plan_days` discards non-dicts itself. |
| EQ-07 | v1.7.6.1 | `maps/garmin_health_map.py` (bulk daily values) | `isinstance(section_data, dict)` | `_get_nested` already handles it. |
| EQ-08 | v1.7.6.2 | `garmin_backup_bulk.py` | "every folder counts as a prefix" (B3) | The name check (file name starts with the folder name) makes the folder-name check redundant. |
| EQ-09 | v1.7.6.3 | `garmin_writer.py` (`_fill_fields`, fill step of the migration) | empty API section `{}` filled field by field instead of as a whole (M7) | `_fill_fields({}, x)` gives the same result as `merge_field`. |
| EQ-10 | v1.7.6.3 | migration | source not copied before `normalize` (R19) | `normalize(api)` passes the dict through unchanged and the copy is not used afterwards; the copy stays as protection. |
| EQ-11 | v1.7.6.4 | `app/dialog_docs.py` (outside `src/garmin`) | `.lower()` removed from the URL scheme (M11) | `QUrl` normalizes the scheme to lower case when parsing (checked). |
| EQ-12 | v1.7.6.11.1 | `garmin_import.py` (call of `_total_sleep`) | `_total_sleep(sleep)` instead of `_total_sleep(secs)` | The helper skips non-numbers itself; same result. |
| EQ-13 | v1.7.6.11.1 | import (path check) | `.strip(" ")` instead of `.rstrip(" ")` in the name | A space before `NUL` is also rejected (fail closed); names with spaces at the edge are deliberately left to the system. |
| EQ-14 | v1.7.6.11.2 | `quality/_maint.py` (`record_field_given_up`) | `limit < 1` instead of `limit < 0` | No counter is negative; both reject the same limits. Since v1.7.6.12 a test pins the difference with a hand-made negative counter, so the mutant is caught there. |
| EQ-15 | v1.7.6.11 | rules / bulk / backup (one mutant, not named) | not named | Proven equivalent at the time; the protocol does not name it. |
| EQ-16 | v1.7.6.12 | `garmin_backup_bulk.py` (`_write_prefix_zip`) | `added == 0` → `added <= 0` | `added` counts files and is never negative. |
| EQ-17 | v1.7.6.12 | `garmin_backup_bulk.py` (`backup_originals`, progress) | `10 * done // total > last_step` → `!=` / `is not` | `done` only grows, so the step never falls below `last_step`: `!=` and `>` answer alike in every call. |
| EQ-18 | v1.7.6.12 | `garmin_backup_bulk.py` (`backup_originals`, progress) | `last_step = 10 * done // total` → `/` | A float `last_step` is not below the integer step and below the integer step plus one, so `step > last_step` is decided the same way. |
| EQ-19 | v1.7.6.12 | `garmin_backup_common.py` (`consolidate_months`) | `continue` → `break` at a month that is not complete | The month folders are visited in sorted order: every folder after the first current-or-later one is current or later too. |
| EQ-20 | v1.7.6.12 | `garmin_backup_common.py` (`_scan`) | `crc32(data) & 0xFFFFFFFF` → `% 0xFFFFFFFF` | Differs only for a CRC32 of exactly `0xFFFFFFFF` (one file in 4.3 billion). Not forced by a test: a file with that CRC would have to be crafted. Accepted. |
| EQ-21 | v1.7.6.12 | `garmin_backup_common.py` (`refresh`) | `mkdir(parents=True)` → `parents=False` | The parent of a month folder is `backup_dir`; it exists whenever a backup copy exists, and a copy is why the file is refreshed. |
| EQ-22 | v1.7.6.12 | `_valid_date` of the repair, catch-up and migration modules (devices, resting HR, predictions, catch-up, track migration) | `len(value) != 10` → `len(value) < 10` | `date.fromisoformat` rejects every string longer than ten characters itself. (`> 10` is not equivalent: the 8-character form `20220304` is valid for it; a test pins that.) |
| EQ-23 | v1.7.6.12 | `garmin_repair_devices.py` (`_serial_of`) | `serial <= 0` → `< 0` / `== 0` / `<= -1` | The FIT reader returns no value for a serial of 0 (invalid `uint32z`) and cannot return a negative one. |
| EQ-24 | v1.7.6.12 | `garmin_repair_devices.py` (`find_candidates`) | `len(serials) == 1` → `<= 1` / `>= 1` | The branch before it takes `> 1`; with `complete` true there is at least one serial. |
| EQ-25 | v1.7.6.12 | `garmin_repair_devices.py` (`days_per_device`) | `-kv[1]` → `~kv[1]` | `~x` is `-x - 1`, which orders like `-x`. |
| EQ-26 | v1.7.6.12 | `garmin_repair_resting_hr.py` | `total == 0` → `total <= 0` | A length is never negative. |
| EQ-27 | v1.7.6.12 | `garmin_catchup_predictions.py` (`_ranges`) | `MAX_RANGE_DAYS - 1` → `MAX_RANGE_DAYS ^ 1` | 365 is odd, so `365 ^ 1` is 364; the constant is pinned by a test (C0). |
| EQ-28 | v1.7.6.12 | `garmin_repair_predictions.py` | `len({...}) > 1` → `!= 1`; `set(plan_set) \| set(plan_remove)` → `^` | The set is never empty; `plan_set` and `plan_remove` are disjoint by construction (`remove - set(out["set"])`). |
| EQ-29 | v1.7.6.12 | `garmin_repair_predictions.py` (`repair_predictions`) | `label == 'medium'` → `>=` / `is` | The labels are `medium` and `failed`; `failed` sorts before `medium`. `is` compares the module's own literals. |
| EQ-30 | v1.7.6.12 | `garmin_bulk_import.py`, `garmin_bulk_json_import.py`, `garmin_bulk_rebuild.py` (`run_*`: `ok`) | `failed == 0` → `<= 0` (originals, days; `read % PROGRESS_EVERY == 0` too) | Counts and remainders are never negative. |
| EQ-31 | v1.7.6.12 | `garmin_bulk_import.py` (`_work`), `garmin_bulk_json_import.py` (`store_day`) | `result == bw.WRITTEN` → `>=` / `is`; `status == "new"` → `<=` / `is`; `validator status == "critical"` → `<=` / `is`; `assess_quality(...) == "failed"` → `<=` / `is` | Each is a string of the program's own set of answers and sorts first or last in it (`written` after `present`, `kept`, `failed`, `unchanged`; `new` before `unchanged`, `unreadable`, `update`; `critical` before `ok`, `warning`; `failed` before `high`, `standard`). `is` compares the same literals. |
| EQ-32 | v1.7.6.12 | `garmin_bulk_json_import.py` (`comparison_lines`, `_compare_into`) | `field[DIFFER] > len(differ_days)` → `!=` / `is not`; `state == DIFFER` → `is` | The count is never below the number of listed days; the small numbers are the same objects; the state strings are the module's literals. |
| EQ-33 | v1.7.6.12 | `garmin_bulk_json_import.py` (`inventory_lines`) | the MB figure of the 64 MB limit with `1024 * 1023` | 64 MB // (1023 KiB) is 64 as well. |
| EQ-34 | v1.7.6.12 | `garmin_bulk_export_scanner.py` (`_walk_nested`) | the buffer size of `copyfileobj` (`1024 * 1024` with another operator or ±1; 0 and negative values mean "default") and `tmp.seek(0)` → `seek(1)` | The buffer size changes the speed only; `ZipFile` seeks by itself. |
| EQ-35 | v1.7.6.12 | `garmin_bulk_fit_reader.py` | the small mode numbers compared with `is` / `<=` (`mode == _MODE_SCALAR`, `kind == _STRING`, `count == 1`, `size == 0`, `gmn == 0`), `[0]` → `[-1]` of a one-element tuple, `split(b"\x00", 2)[0]`, `not isinstance(data, bytes)`, `n < 12` → `n < 11`, `needed < n` → `!=`, `header_size == 14` → `>= 14`, `stored_header_crc != 0` → `> 0`, `h & 0x40` / `h & 0x80` → `//`, `bool(h & 0x80)` → `//`, `pos < end` → `!=`, `253 in rec` → 254 / 252, `v != 0xFFFFFFFF` → `<`, `compressed and ts is not None` → `or` | Small integers are the same objects; the modes are 0..3 in order; the second element of a one-value `unpack_from` is the first; the first element of `split` ends at the first zero either way; `bytearray` and `memoryview` behave like `bytes` downstream; an 11-byte file has no signature at 8..12 either; `needed > n` is refused before; only header sizes 12 and 14 reach the comparison; the CRC is unsigned; the truth value of an 8-bit flag is the same with `//`; `pos` never exceeds `end`; field 253 read from the record or from its bytes gives the same number; `0xFFFFFFFF` is the largest value; a compressed record of a wanted message without a reference is refused before, of any other message its record is not returned. |
| EQ-36 | v1.7.6.12 | `garmin_migration_snapshot.py` | `_valid_date`: `len == 10` → `>= 10`; `_cleanup`: `missing_ok=False`; `create_snapshot`: `wanted == {"quality_log"}` → `<=` and the MB figure `// 1048577` / `// 1048575`; `_check_zip`: `set(expected) \| {MANIFEST}` → `^`, kind `== "raw"` / `"summary"` → `is` / `>=`; `restore_snapshot`: `res["log_saved"] is False` → `==` / `<` / `<=` | `fromisoformat` rejects strings above ten characters; an OS error of the missing file is caught either way; `wanted` is never empty there; the size of a ZIP cannot be set to a value that tells a divisor of 1048575 or 1048577 from 1048576; `MANIFEST` is never in `expected`; `summary` is the largest kind; `log_saved` is True, False or None (None == False is False). |
| EQ-37 | v1.7.6.12 | `garmin_track_migration.py` | string comparisons against the module's own kinds, statuses, states and reasons (`kind == KIND_MIGRATE` → `>=` / `<=` / `is`, `prev["state"] == "unreadable"` → `>=` / `is`, `prev["state"] != "ok"` → `<` / `is not`, `status == "ready"` → `>=` / `is`, `status == "blocked"` → `<=` / `is`, `kind == KIND_CONVERT` / `KIND_REFRESH` in the counts → `>=` / `<=` / `is`, `copy_made["reason"] == "stopped"` → `is`, `reason == "snapshot_failed"` / `"preview_stopped"` → `is`, `_is_empty`: `value == ""` → `is`); `handled` set union → `^` / `-`; `_valid_date` `!= 10` → `< 10` (EQ-22); `_entries` / `_migrate_day`: `ensure_ascii` flag; `format_plan`: `len(group) > max_dates` → `is not`; `_plan_import_day`: `kind != KIND_MIGRATE or new_api.get(key) != value` → `>` / `<` / `is not` | Kinds are migrate, convert, refresh, unresolved, api; states ok, none, unreadable; statuses ready, blocked, left. In the places where the mutant selects more than the original, the extra members carry another status ("left") or cannot reach the line (for `_plan_import_day` only migrate and convert days do; a convert day has `new_api == {}`, so `new_api.get(key) != value` is true for every non-empty value either way). The disjoint kinds of one day make union and symmetric difference equal. `ensure_ascii` is applied on both sides of a comparison or to a text that is read back. Small numbers are the same objects. |
| EQ-38 | v1.7.6.12 | `garmin_silo_repair.py` (`repair_silos`), `garmin_silo_check.py` | results of the bulk writer compared with `is` (`UNCHANGED`, `KEPT`, `PRESENT`, `!= WRITTEN` → `is not`), `kind == "aggregates"` → `is` / `<=`, `load_aggregates(...)[0] == "missing"` → `is`; `_collect_backup_original_hashes`: `not z.is_file() or not regex` → `and`, `m.group(2) == ".fit"` → `<=` | The writer's answers and the kinds are the module's literals; `intraday` sorts after `aggregates`; a ZIP whose name is not two hex characters can never equal the first two characters of an entry name that matches the hash pattern; `.fit` sorts before `.json`. |
| EQ-39 | v1.7.6.12 | `garmin_backup.py` (`backup_quality_log`) | `old_days > 0` → `>= 0` / `!= 0` / `> -1` | With no day in the old snapshot, `new_days < 0` cannot hold. |
| EQ-40 | v1.7.6.12 | `garmin_bulk_writer.py` | `_cleanup`: `missing_ok=False`; `_replace`: `attempt == REPLACE_ATTEMPTS - 1` → `^ 1` / `>=` / `is`; `_compare`: `stored_version == current_version` → `>=` / `is`, `new > old` → `>=`; the stored-state, status and kind comparisons with `"unreadable"`, `"unchanged"`, `"ok"`, `"intraday"`, `"aggregates"`, `"raw"` → `is` / `>=` / `<=`; `write_day`: `ensure_ascii` flag (the day file holds ASCII only); `describe_container_path`: `len(parts) < 4` → `< 3`, `len(parts) == 4` → `<= 4`, `len(parts) == 5` → `<= 5`, `m.group(1)[:2]` → `m.group(0)[:2]` | An OS error of a missing file is caught either way; `5 ^ 1` is 4 and `attempt` never exceeds 4; the larger-version case is handled before; `new == old` before; the strings are the module's literals and sort first or last in their sets (states missing, damaged, ok, unreadable; statuses new, unchanged, update, smaller, newer, unreadable; kinds intraday, aggregates; areas raw, aggregates, source); the day file has no non-ASCII text; a path with three parts has no area and name; four-part and five-part paths are tested for their exact shape; the first two characters of the whole match are those of the hash. |
| EQ-41 | v1.7.6.12 | `garmin_bulk_normalizer.py` | `plan_days`: `boundary = [None] * (n + 1)` → `n + 2` / `<<`; `i = 0` → `1` / `-1`; `i = j + 1` → `j + 2`; `left = boundary[i - 1][0] if i > 0` → `i != 0`; `a[1] == "prev_day_end"` → `>=` / `is`; `file_samples`: `bpm == 0` → `<= 0`; `_ranks`: `rank = [0] * len(files)` → `[1]` / `[-1]`, `files[i][0] is not None` → `files[i][1]` / `[-1]`, `else 0` → `else 1` / `-1`; `_resolve`: `bpms[k] == values[-1][1]` → `>=` / `is` | A longer list is never indexed beyond `n`; the first boundary has no left neighbour whatever the start; the element at `j + 1` is filled, so skipping it changes nothing; `i` is never negative; `neighbours` sorts before `prev_day_end`; a heart rate is never below 0; every entry of `rank` is overwritten; the hash of a file is never None; the constant in the key of files without a creation time is the same for all of them; small numbers are the same objects. |
| EQ-42 | v1.7.6.12 | `garmin_writer.py` (`_usable_aggregates`, `_is_empty`, `write_day`, `write_summary_only`, `rebuild_summary`, `resolve_preview`) | the state strings compared with `is` / `>=` / `<` (`state == "unreadable"` → `>=` / `is`, `state != "ok"` → `<` / `is not`, `agg_state == "ok"` → `>=` / `is`), `value == ""` → `is ""` | The states come from the module's own literals (`missing`, `damaged`, `ok`, `unreadable`; after `_usable_aggregates` only `none`, `ok`, `unreadable`); `unreadable` sorts last, and `none`, `damaged` and `missing` sort before `ok`. The empty string is one object in CPython. (`agg_state <= "ok"` in `rebuild_summary` is **not** equivalent: it sends a day without aggregates through the export merge and puts `"unknown"` into `date`; a test pins that.) |
| EQ-43 | v1.7.6.12 | `quality/_maint.py` (`record_field_given_up`) | `attempts.get(field, 0)` → `attempts.get(field, -1)` | The limit is at least 1 there (smaller limits are refused first), so a missing counter (0 or -1) is below it either way. |
| EQ-44 | v1.7.6.12 | `garmin_normalizer.py` (`_is_iso_date`, `own_day_prediction`, `_latest_entry`) | `len(text) != 10` → `< 10` (EQ-22); `k != "race_predictions"` → `is not`; `t > best_t` → `>=` | The first is the `fromisoformat` case of EQ-22; the key is the module's own literal; inside the `t != best_t` branch equal times are already left out. |
| EQ-45 | v1.7.6.12 | `garmin_container.py` (`list_files`, `is_container`, `_open_and_verify`, `_collect_sections`, `_classify_file`) | `unpack(">I", ...)[0]` / `f.read(1)[0]` → `[-1]`; `fmt_ver != _FORMAT_VER` → `is not`; `not p.exists() or not p.is_file()` → `and`; the progress step (`10 * i // total > last_step` → `!=` / `is not`, `last_step = 10 * i // total` → `/`); `len(parts) > 1` → `!= 1` | The first element and the last element of a one-value tuple or one byte are the same; the format number is a small int (the same object); for a folder instead of a file `open()` raises an error that is caught and answers `False` too; the progress step only grows (EQ-17, EQ-18); `parts` has at least one element there. |
| EQ-46 | v1.7.6.12 | `garmin_collector.py` (`_mark_bulk_days`, `main`) | `len(days) > marked` → `!=` (`is not` is caught with 300 days: equal numbers above 256 are not one object); `_track_mode == "preview"` / `_rebuild_mode == "preview"` → `>=` | `marked` never exceeds the number of days; only `"1"` and `"preview"` reach the comparison, and `"1"` sorts before `"preview"`. (`is` is **not** equivalent: the value comes from the environment at run time, a string made then, not the program's literal; a test uses `b"preview".decode()`.) |
| EQ-47 | v1.7.6.12 | `garmin_import_mirror.py` (`_run_import_container`, `_RESERVED_DEVICE_NAMES`, `_is_reserved_name`, `_analyse_bulk_delta`, `_report_tenth`, `_import_bulk_from_bytes`) | `errors == 0` → `<= 0`; `\| {COM…}` and `\| {LPT…}` → `^` (`-` on the LPT set is caught); `split(".", 1)[0]` → `split(".", 2)[0]`; `info[0] == "original"` → `>=` / `is`; `result == "written"` → `>=` / `is`; `result != "present"` → `is not`; `kind == "aggregates"` → `<=` / `is`; `_report_tenth`: `total <= 0` → `== 0` / `< 0` / `<= 1` / `<= -1`, `progress is None or …` → `and`, and the tenth test written with `/` for one `//` or with `!=` / `is not` instead of `<` | A count is never negative; the COM and LPT names are not in the first set, so `^` joins like `\|`; the first piece of `split` ends at the first dot either way; the kinds and answers are the literals of the bulk writer and sort as in EQ-31 (`original` after `aggregates` and `intraday`, `written` last); for `done >= total` the function returns before, so `total <= 1`, `<= -1`, `== 0`, `< 0` change nothing (`total` is the length of a list that is walked from 1); `report_progress` does nothing without a callback, so `and` changes nothing; `x // 10 < y // 10` with `x <= y` decides like `x / 10 < y // 10`, like `x // 10 < y / 10` and like `!=`. (`101` in place of `100` and a loop that starts at 2 are **not** equivalent: a test with 29 items, which do not divide 100, and a marker per item catches them.) |
| EQ-48 | v1.7.7 | `garmin_export_scan.py` (`_year_of`, `_month_of`, `_date_of`) | the border `abs(value) >= 1e11` → `!=` / `>` / `>= 100000000001.0` / `>= 99999999999.0`; `value / 1000` → `value // 1000` | Values around 1e11 milliseconds are the year 1973, outside the accepted range 1990 to 2100, so the border cannot be seen; cutting the part of a second never changes the day, month or year. |
| EQ-49 | v1.7.7 | `garmin_export_scan.py`, `garmin_export_scan_fit.py` (`_year_order`, `_type_order`) | `year == UNKNOWN_YEAR` → `<=` / `>` / `>=` / `is`; `key == NO_TYPE` → `>=` / `is`; `else 0` → `1` / `-1` | "unknown" and "none" sort after every year and every number as text anyway, and there is one such key at most per result, so the first element of the sort key repeats what the order of the strings gives and the second is never compared. |
| EQ-50 | v1.7.7 | `garmin_export_scan_fit.py` (`FIRST_YEAR`, `_year_of`) | `FIRST_YEAR` → 1989 / 1991; `FIRST_YEAR <= year` → `!=` / `<` / `is not` | A creation time under 0x10000000 is no date (the year 1998 is the first possible), so no year under 1998 reaches the check and the lower border cannot be seen. The JSON side (`garmin_export_scan.py`) can reach it and is tested at 1989 / 1990. |
| EQ-51 | v1.7.7 | `garmin_export_scan_fit.py` (`scan_fit`) | `reported != total` → `<`; `done % PROGRESS_STEP == 0` → `<= 0`; `fit.file_type == MONITORING_TYPE` → `is` | The last number reported never exceeds the total; a remainder is never negative; a small number is one object. |
| EQ-52 | v1.7.7 | `garmin_export_scan.py` (`_scan_names`, `read_values`, `read_windows`, `scan_field`, `_leaf_state`, `_segment`, `values_supported`, `_empty_result`, `format_report`) | the state words: `state == "ok"` → `<=` / `is`, `state == "too_large"` → `<=` / `is`, `state != "ok"` → `>` / `is not`, `state == "unreadable"` → `>=` / `is`; `value == ""` / `key == ""` → `<=` / `is`; `_segment(part) == part` → `is`; `fam.group == key` → `is`; `classify(name) is not fam` → `!=`; `m != UNKNOWN_YEAR` → `<` / `is not`; `fam["files"] == 0` → `<= 0` | The three state words ("ok", "too_large", "unreadable") order the same way against each of them in every place where the comparison is used; the strings are literals of one module and so the same objects, or a function returns its argument unchanged; "" is the smallest string; two families never compare equal; a count is never negative. |
| EQ-53 | v1.7.7 | `garmin_export_scan.py` (`_put`, `_flatten`, `_add_row`) | `state > out.get(path, -1)` → `>=`, default `-1` → `-2` / `~1`; `depth >= MAX_DEPTH` → `==` / `is`; `len(fields) >= MAX_PATHS_PER_FAMILY` → `==` | A state that equals the stored one replaces it by itself, and the default only has to be below 0; depth and the number of fields grow by one, so they reach the limit exactly and never pass it. |
| EQ-54 | v1.7.7 | `garmin_export_scan.py` (`scan_field`, `_histogram`) | `filled + zero > 0` → `\|` / `!= 0`; `low == high` → `>=` / `is`; `int((v - low) / width)` → `//` | The two counts are never negative, so the sum and the bitwise or are 0 together; `low` is never above `high`; `min` and `max` of equal values return the same object; `v - low` is not negative, so the whole part of a quotient equals its floor. |
| EQ-55 | v1.7.7 | `garmin_export_scan_day.py` (`prepare`, `read_day`) | `first < len(ordered)` → `!=` / `is not`; `met == len(wanted)` → `>=` / `is`; `ms // 1000` → `ms / 1000` | `first` and `met` never pass their limit (the sweep stops at the end, each file of the walk is met once), and a small number is one object; the milliseconds are whole seconds, so the division gives the same time. |
| EQ-56 | v1.7.7.1 | `garmin_export_scan.py` (`_family_rows`) | `classify(name) is not fam` → `!=`; `state != "ok"` → `>` / `is not`; `state == "unreadable"` → `>=` / `is` | `classify` returns the family itself or `None`, and two families are never equal; the three state words order the same against each of them ("ok" < "too_large" < "unreadable", as in EQ-52) and a literal is one object. |
| EQ-57 | v1.7.7.1 | `garmin_export_scan.py` (`read_rows`) | `value == ""` → `is`; `len(kept) > limit` → `>=` | The empty text of a parsed file is the one empty-string object (as in EQ-52); with exactly `limit` rows nothing is cut (`cut` is 0 and `kept[-limit:]` keeps all of them). |
| EQ-58 | v1.7.8 | `diary_model.py` (`_check_groups`, `_check_value_definition`, `check_entries`, `check_master`, `check_day`) | `positions[-1] - positions[0] + 1 != len(positions)` → `>` / `is not`; `len(used_groups) != len(set(used_groups))` → `>` / `is not`; `value_type == TYPE_NUMBER` → `<=`; `types[label] == TYPE_NUMBER` / `== TYPE_TEXT` → `<=`; `schema_version != SCHEMA_VERSION` → `is not` (master and day) | The positions are distinct and sorted, so the span is never smaller than their number; a set is never larger than its list; the value types order as "number" < "text" < "yesno", so `<=` "number" is only "number", and `<=` "text" is only reached by "text" and "yesno" (the "number" case is handled before); the schema version is a small whole number and so one object. |
| EQ-59 | v1.7.8 | `diary_reader.py` (`read_master`, `read_day`, `search_notes`, `_snippet`) | `state != OK` → `<` / `is not`; `start > 0` → `!= 0`; `end < len(text)` → `!=`; `len(hits) >= limit` → `==` / `is` | `_load_json` returns only "ok", "missing" or "damaged" (a newer version is told after it), and the first two sort before "ok"; the state words are the module's literals and so one object each; `start` is never negative; `end` never passes the length of the text; the hits never pass the limit, and the limit of 200 is a small number. |
| EQ-60 | v1.7.8 | `diary_writer.py` (`_cleanup`, `_replace`, `_remove`, `_master_for_write`, `set_flags`, `restore_history`, `recover_master`, `restore_day`, `restore_master`) | `unlink(missing_ok=True)` → `False`; `attempt == REPLACE_ATTEMPTS - 1` → `^ 1` / `>=` / `is`; the state words `== rd.OK` / `== rd.MISSING` / `== rd.UNSUPPORTED` / `== rd.DAMAGED` → `is` / `>=` / `<=`; `!= rd.OK` → `is not` / `<`; `field[flag_name] != flag` → `is not`; `day["entries"] == existing["entries"]` is covered | A missing file is an `OSError` and is caught either way; `5 - 1` is `5 ^ 1` and `attempt` never passes 4; the four state words are the literals of the reader and so one object each, "unsupported" is the highest of them and "damaged" the lowest, and the check of a day (`!= OK`) is reached with "unsupported" only through a list that holds a day of a newer version (tested, and that case is what `<` would miss); two booleans are two singletons. |
| EQ-61 | v1.7.8 | `diary_backup.py` (`_write_atomic`, `backup_day`, `backup_master`, `backup_all`, `_is_valid_day`, `_is_valid_master`, `_backup_dates`, `check`) | `range(5)` → `range(6)`; `attempt == 4` → `>=`; the state words with `is` / `is not` / `<=` / `>=`; `check_day(...) == []` and `check_master(...) == []` → `<= []`; `failed == 0` / `errors == 0` → `<= 0`; the numbers in the log line of `backup_all` (`+` → other operators); `entry.suffix == ".zip"` → `<=` / `>=` / `is not` | The sixth try never happens (the fifth raises, and the number of tries is tested); a non-empty list is never `<= []`; a count is never negative; the numbers in the log text are not part of the result (the result carries the sum and is tested with both counts above zero); a stray file that is handed to the ZIP reader is told as unreadable and gives no name, the same as when it is skipped; the state words are one object each and sort as in EQ-60. |
| EQ-62 | v1.7.8.1 | `diary_map.py` (`list_fields`, `get_day`, `get_cache_feed`, `get_presence`), `mcp_diary.py` (`_resolve_field`, `diary_pointer`, `search_diary_notes`), `dash_diary.py` (`format_day`, `presence_rows`, `build_payload`) | `state != rd.OK` → `is not`; `state == rd.OK`, `state == rd.UNSUPPORTED`, `master_state == rd.OK` → `is`; `kind == "resolved"`, `kind == "ambiguous"` → `is`; `reason == "query_too_short"` / `"query_too_long"` → `is`; `day.get("state") != "ok"` and the same for the presence answer → `is not` | The state words are constants of `diary_reader` or identifier-like literals: one object each in the interpreter (interned), so `is` gives the same answer as `==`, the same as in EQ-60 and EQ-52. |
| EQ-63 | v1.7.8.1 | `diary_map.py` (`get_presence`), `mcp_diary.py` (`_resolve_field`, `diary_pointer`) | `state == rd.UNSUPPORTED` → `>=`; `state != rd.OK` → `<`; `kind == "ambiguous"` → `<=` (twice); `kind == "resolved"` → `>=` (in `diary_pointer`) | The words that can reach the line sort on the same side. "unsupported" is the last of the states of a day; after its branch only "damaged", "invalid_date", "missing" and "ok" reach the next line, and all but "ok" sort before "ok". Of the three kinds only "ambiguous" and "unknown" reach the second test, and "ambiguous" sorts first. In `diary_pointer` the kind "unknown" would take the first branch and fail on its list; the failure is caught and the answer is `None`, as before. |
| EQ-64 | v1.7.8.1 | `mcp_diary.py` (`_match_diary_field`, `_resolve_field`, `diary_pointer`) | `hits[0]` → `hits[-1]`; `len(hits) > 1` → `> 0` / `>= 1`; `rest[0]` → `rest[-1]` (the names of an ambiguous answer, `did_you_mean`, the test for near names, the pointer text) | A list with exactly one element: first and last are the same. After `len(hits) == 1` has returned, `len(hits)` can only be 0 or more than 1, so `> 0` and `> 1` agree. |
| EQ-65 | v1.7.8.1 | `mcp_diary.py` (`_resolve_field`, `query_diary`) | the second value of the tuple in the five error returns of `_resolve_field`: `False` → `True`; `substituted = False` → `True` at the start of `query_diary` | `query_diary` reads the second value only after it has seen that there is no error, and `substituted` only when a field was given (then it is set from the answer of `_resolve_field`). |
| EQ-66 | v1.7.8.1 | `dash_intraday.py` (`build_intraday`), `diary_model.py` (`note_snippet`), `mcp_diary.py` (`search_diary_notes`) | `len(day[key]) > 0` → `!= 0`; `start > 0` → `!= 0`; `end < len(text)` → `!= len(text)`; `len(hits) >= limit` → `== limit` / `is` | A length is never negative. `start` is `max(0, …)` and `end` is `min(len(text), …)`, so neither can pass its border (the same snippet as in EQ-59). The hits grow by one, so the count meets the limit exactly; numbers up to 256 are one object each and the largest limit is 200. |
| EQ-67 | v1.7.8.2 | `atomic_io.py` (`remove_quietly`) | `unlink(missing_ok=True)` → `False` | The call sits in a `try` that swallows every `OSError`, and a missing file raises `FileNotFoundError`, an `OSError`: the result is the same. |
| EQ-68 | v1.7.8.2 | `atomic_io.py` (`sync_file`) | `fsync == FSYNC_OFF` → `<=` / `is`; `fsync == FSYNC_STRICT` → `>=` / `is` | The three mode names are short strings of the module (`is` finds the same object) and `"off" < "soft" < "strict"`; the second comparison is only reached with `"soft"` or `"strict"`, `"soft"` is smaller than `"strict"`. |
| EQ-69 | v1.7.8.2 | `atomic_io.py` (`replace_with_retry`), `diary_writer.py` (`_remove`) | `attempt == attempts - 1` → `>=` / `is`; `attempt == REPLACE_ATTEMPTS - 1` → `^ 1` / `>=` / `is` | The counter never gets larger than the last try; small whole numbers are the same object; with five attempts `5 ^ 1` is 4, the same as `5 - 1` (a coincidence of the value 5). |
| EQ-70 | v1.7.8.2 | `atomic_io.py` (`write_tmp`) | `_check_options(fsync, 1)` → `(fsync, 2)` | The second value only has to be a valid number of attempts; `write_tmp` checks the mode. |
| EQ-71 | v1.7.8.2 | `garmin_writer.py` (`restore_day_files`), `garmin_container.py` (the write of the mirror) | `mkdir=False` → `True` in the call of the helper | The folder is made earlier in the same call (or exists for the mirror), so a second `mkdir` changes nothing; it would show only if the folder vanished between the two steps. For `write_day` the same change is caught (a test removes the folder in between). |
| EQ-72 | v1.7.8.2 | `quality/_io.py` (`_save_quality_log`) | the `except Exception` around the sort of the days → another exception type | Days that cannot be sorted raise again in `_compute_checksum`, which comes right after and is outside that `try`: the swallowed error cannot be told apart. |
| EQ-73 | v1.7.8.2 | `chat_session_store.py` (`save_session`) | `data.get("datasource") == "json"` → `is` | The test and the callers pass the same constant string `"json"`; the other direction (`<=`, a missing key) is caught by the new check. |
| EQ-74 | v1.7.9.0 | `quality/_maint.py` (`empty_answer_count`) | `value > 0` → `>= 0` / `> -1` | A stored 0 returns 0 either way (the `else` returns 0 too); the two mutants differ only for a value that is already 0. |
| EQ-75 | v1.7.9.0 | `garmin_collector.py` (`_clear_empty_answer`) | `status == "critical"` → `<=` | The validator returns only `ok`, `warning` and `critical`; `ok` and `warning` sort after `critical`, so `<=` and `==` agree for every status the validator can return. |
| EQ-76 | v1.7.9.0 | `garmin_collector.py` (`_clear_empty_answer`) | `status == "critical"` → `is` | Both sides are the same interned string literal (the validator returns the literal `"critical"`), so `is` and `==` agree. |
| EQ-77 | v1.7.9.0 | `garmin_collector.py` (`_count_empty_answer`) | `count == cfg.EMPTY_ANSWER_LIMIT` → `is` | Small whole numbers are the same object in CPython (the count is 1 or 2); a test cannot make them differ. |
| EQ-78 | v1.7.9.0 | `garmin_collector.py` (`main`, "bulk upgrade candidates") | `e.get("recheck", False)` → default `True` | `_load_quality_log` gives every entry a `recheck` key on load, so the default is never read (like EQ-03). |
| EQ-79 | v1.7.9.1 | `app/garmin_app_controller.py` (`_gave_up`) | `value > 0` → `!= 0` | The test is only a guard before `value >= EMPTY_ANSWER_LIMIT` (2): for a value of 0 or below that comparison is False, and the `else` returns False too (like EQ-74). |
| EQ-80 | v1.7.9.1 | `app/garmin_app_controller.py` (`_gave_up`) | `value > 0` → `>= 0` | Same reason as EQ-79: a 0 gives False either way. |
| EQ-81 | v1.7.9.1 | `app/garmin_app_controller.py` (`_gave_up`) | `value > 0` → `> -1` | Same reason as EQ-79: 0 and the whole numbers below it give False either way. |
| EQ-82 | v1.7.9.1 | `app/panel_timer.py` (`_timer_loop`) | `mode != "bulk"` → `mode > "bulk"` | Every other mode name (`repair`, `quality`, `fill`, `source_backfill`, `steps_backfill`, `bulk_field_backfill`) sorts after `"bulk"` as text, and `"bulk"` itself is not greater than `"bulk"`, so `>` and `!=` agree for every mode the loop can have. |
| EQ-83 | v1.7.9.1 | `app/panel_timer.py` (`_timer_loop`) | `mode != "bulk"` → `is not` | The mode is one of the literal strings of the module (interned), so `is not` and `!=` agree. |
| EQ-84 | v1.7.9.1 | `app/panel_timer.py` (`_timer_loop`) | `(idx + 1) % len(_mode_cycle)` → `(idx + 1) - len(_mode_cycle)` | For `idx + 1` from 1 to `len` the subtraction gives a negative index that Python reads from the end: the same element as the modulo gives (`-len + k` and `k` name the same position, and `idx + 1 == len` gives 0 and the first element). |
| EQ-85 | v1.7.9.1 | `app/panel_archive.py` (`_source_status_text`) | `src_stats.get("given_up", 0)` → default `-1` | The default is read only when the key is missing, and `-1 > 0` is False like `0 > 0`: the text is the same. |
| EQ-86 | v1.7.9.1 | `app/panel_archive.py` (`_source_status_text`) | `given_up > 0` → `!= 0` | `given_up` is a count of days and never negative, so `!= 0` and `> 0` agree. |
| EQ-87 | v1.7.9.10 | all modules | any change inside a parameter or return annotation (for example `dict \| None`) | Python 3.14 does not evaluate annotations (PEP 649), so the changed expression never runs. |
| EQ-88 | v1.7.9.10 | `garmin_force_refetch.py` (`restore_personal`) | `kind == "raw"` → `<=` / `>=` / `is`; `words.get("source") == "failed"` → `<=` / `is` | The source file is handled before the raw file, and every word the source can carry orders the same way against "failed". |
| EQ-89 | v1.7.9.10 | `garmin_repair_predictions.py` (`find_candidates`) | the stop condition of the planning loop (`not plan["set"] and not plan["remove"]`); `for d in plan["remove"]` → `for d in []` | Another pass over a stable plan changes nothing, and a conflict is never resolved by a removal alone. Argued from the code, not proven. |
| EQ-90 | v1.7.9.10 | `garmin_container.py` (`_classify_file`) | `len(parts) > 2` → `>= 2` / `> 1` | With two parts none of the inner tests matches, so the answer is None either way. |
| EQ-91 | v1.7.9.10 | `garmin_import_mirror.py` (`_import_personal_from_bytes`) | `which == "raw"` → `<=` / `is` | The only kinds are "raw" and "source". |
| EQ-92 | v1.7.9.10 | `app/outputs/force_refetch_personal.py` (`run_personal_force_refetch`) | `dlg.exec() != Accepted` → `<` | `exec()` returns only 0 or 1. |
| EQ-93 | v1.7.9.10 | `compiler/exe_modules.py` (`top_names`) | `entry[-1] == "z"` → `>=` / `is` | No type code of the archive sorts after "z". |
| EQ-94 | v1.7.9.10 | `garmin_writer.py` (`_merge_personal`) | `key == "date" or key in _WHOLE_KEY_ONLY` → `and` / `is` | "date" is not in `_WHOLE_KEY_ONLY`, so with `and` / `is` nothing is skipped any more. The date is no dict, so the field merge below does nothing with it, and the keys of `_WHOLE_KEY_ONLY` are also in `_FIRST_WINS` and therefore never among the winners of the loop. It stops being equivalent if such a key is taken out of `_FIRST_WINS`. |
| EQ-95 | v1.7.9.10 | `garmin_personal_force.py` (`_restore`) | `restored is True` → `==` / `>=` | `restored` is always a bool. |
| EQ-96 | v1.7.9.10 | `garmin_personal_finish.py` (`apply_personal`) | `day not in entry_dates and day not in raw_days` → `or` | The additional day is skipped again inside the loop. |
| EQ-97 | v1.7.9.12 | `app/outputs/sync.py` (`_done`) | `app._sync_stopped is not True` → `!= True` / `< True` | `_sync_stopped` is always a bool. |
| EQ-98 | v1.7.9.12 | `app/outputs/sync.py` (`_run_personal_sync`) | `succeeded.append(True)` → `append(False)` | Only whether the list is empty counts. |
| EQ-99 | v1.7.9.12 | `app/outputs/sync.py` (`run_live_fetch`), `app/panel_home.py` (`_on_update_live`) | `route == "B"` → `>=` / `is`; `route == "A"` → `<=` / `is` | `route()` returns only "A", "B" or None, None is handled before, and the literals are interned. |
| EQ-100 | v1.7.9.12 | `dashboards/live_tracking_html_dash.py` (`_fetch_today`) | `day_values[0]` → `[-1]` | One day is asked for, so the list has one element. |
| EQ-101 | v1.7.9.12 | `layouts/dash_layout.py` (`any_value`) | `v != ""` → `is not ""` | CPython keeps one empty string. |
| EQ-102 | v1.7.9.12 | `layouts/dash_plotter_html_mobile.py` (`render`) | `len(hidden) < len(all_fields)` → `!=` / `is not` | `hidden` is a part of `all_fields`, so it is never longer. |
| EQ-103 | v1.7.9.12 | `layouts/dash_plotter_excel.py` (`_write_sleep_sheet`) | the upper bound of the width list `COL_HRV7D + 1` → `\| 1` / `^ 1` / `+ 2` / `<< 1` | `\| 1` and `^ 1` give the same number; a longer list only sets the default width on columns beyond the sheet. |
| EQ-104 | v1.7.9.12 | `layouts/render/explorer.py` (`render`) | `sel_idx = -1` → `~1` / `-2` | Any negative index selects no option. |
| EQ-105 | v1.7.9.12 | `layouts/render/live.py` (`_metric_card`), `layouts/render/sleep.py` (table head) | `key == "steps"` → `is`; `label == "HRV"` → `is` | Both sides are interned string literals. |

EQ-40, EQ-60 and EQ-61 name the functions `_cleanup`, `_replace`, `_write_atomic` and the constant `REPLACE_ATTEMPTS` of the bulk writer, the diary writer and the diary backup, which moved into `atomic_io.py` in v1.7.8.2: those mutants no longer exist in these modules, the cases that carried over are EQ-67 to EQ-70.

Equivalent mutants found in v1.7.6.12 are added below, with the run and the module.

## Known findings that stay as they are

Property tests (v1.7.6.11) and this round found behaviours that look wrong at first sight. The maintainer decided on 2026-11-09 to **pin them and leave them as they are**: F-21, F-22, F-25, F-27 and F-28 are kept by a test that
states today's behaviour (so they are not lost, and a change shows up as a red test), F-29 only by this list and the register; each was judged as not reaching operation. If a later round, a property test or a review meets one of them again,
it is **not a new finding**: do not open it a second time; check it against this list and change it only after a new decision. The register with the full text is `AUDIT_FINDINGS_v1_7_6.md` (maintainer's folder, not in the repository).

| ID | Where | Behaviour | Kept by | Why it stays |
|---|---|---|---|---|
| F-21 | `garmin_bulk_normalizer.plan_days` | An empty string as a day with no window raises `ValueError`. | `test_prop_bulk_normalizer.py` | The only caller passes no days. If the function is ever called with days, widen the pre-check to `not first_date`. |
| F-22 | `garmin_bulk_normalizer.plan_days` (rule 2) | A gap without proof takes the offset both sides agree on, even if it differed in between (a one-day trip, daylight saving over a gap of months). | `test_prop_bulk_normalizer.py` | Decision E6 (any number of missing days); the days carry `offset_source = "neighbours"`. A day with proof on both boundaries stays exact. |
| F-25 | `garmin_normalizer._normalize_import` | `normalize(raw, source="bulk")` adds `heart_rates` to the dict it was given. | `test_prop_rules.py` | The only caller (`garmin_writer._resolve`) passes a copy. A new caller that hands over a stored dict must copy first. |
| F-27 | `garmin_backup_common.consolidate_months` | The whole month folder is removed after zipping the files of the pattern; a foreign file in it is gone without a log line. | `test_prop_backup.py` | The folder belongs to the program (leftovers such as `*.tmp` are meant to go). |
| F-28 | `garmin_bulk_export_scanner._walk_nested` | An inner ZIP of the export is copied to a temporary file without a size limit. | `test_fuzz_parsers.py` | The export is the user's own download. A limit is set only after the real sizes of inner ZIPs are measured (read only). |
| F-29 | `_valid_date` in nine near-identical copies | On Python 3.11 and later seven copies accept the ISO week form (`2025-W35-3`), two refuse it. | none (found by this round) | Day keys are made by the program. If it is ever touched: one shared strict helper, not nine single changes. |

## Using the list

When a run reports a survivor, look here first by module and mutation. A survivor that is
not listed is either a new gap (add a test) or a new equivalent (add it here with the
reason). Line numbers change with the code, so entries are matched by module, function and
mutation text, not by line.
