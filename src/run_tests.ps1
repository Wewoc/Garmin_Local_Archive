# run_tests.ps1 - Garmin Local Archive
# Output gleichzeitig auf Konsole und in Log-Datei (UTF-8 ohne BOM).
# Ohne Parameter laufen alle Suiten. -Variant B (v1.7.9.8, P7.3): nur die Suiten aus $BSuites, gedacht fuer die
# B-Kopie von compiler/build_b.py. -Python <python.exe>: alle Suiten mit diesem Interpreter (B-venv ohne garminconnect).
param(
    [ValidateSet("A", "B")][string]$Variant = "A",
    [string]$Python = ""
)

# Die Suiten, die fuer Variante B zaehlen. test_static wacht ueber die Liste.
$BSuites = @(
    "test_personal_key.py", "test_personal_api.py", "test_personal_adapter.py", "test_personal_writer.py",
    "test_personal_run.py", "test_personal_day.py", "test_personal_orchestrator.py", "test_personal_finish.py",
    "test_personal_force.py", "test_personal_lock.py", "test_personal_entry.py", "test_personal_force_run.py",
    "test_personal_sync.py", "test_session_log.py", "test_key_status.py", "test_key_mask.py",
    "test_key_mask_wiring.py", "test_force_refetch_personal.py", "test_backup_personal.py", "test_density.py",
    "test_updater.py", "test_health_summary.py"
)

$ErrorActionPreference = "Continue"
$LOGFILE = Join-Path $PSScriptRoot "test_all_log.txt"
$env:PYTHONIOENCODING = "utf-8"
if (-not $env:QT_QPA_PLATFORM) { $env:QT_QPA_PLATFORM = "offscreen" }
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$Utf8NoBom = [System.Text.UTF8Encoding]::new($false)

# Log-Datei neu anlegen (UTF-8 ohne BOM)
[System.IO.File]::WriteAllText($LOGFILE, "", $Utf8NoBom)

# Sammelt die Zusammenfassungs-Zeilen aller Suites fuer den Gesamtblock am Ende
$Script:SuiteSummaries = @()
# Suiten mit Exit-Code ungleich 0 oder nicht gestartet/erkannt — bestimmt den Exit-Code des Skripts
$Script:FailedSuites = @()

function Write-Log {
    param([string]$Line)
    $writer = [System.IO.StreamWriter]::new($LOGFILE, $true, $Utf8NoBom)
    $writer.WriteLine($Line)
    $writer.Close()
    Write-Host $Line
}

function Run-And-Tee {
    param([string]$Command, [string[]]$Arguments, [string]$SuiteLabel)
    if ($Variant -eq "B" -and $BSuites -notcontains $SuiteLabel) { return }
    if ($Python) {
        if ($Command -eq "pytest") { $Arguments = @("-m", "pytest") + $Arguments }
        $Command = $Python
    }
    $collectedLines = New-Object System.Collections.Generic.List[string]
    # Zuruecksetzen, damit ein nicht startbares Kommando nicht den Exit-Code der Vor-Suite erbt
    $global:LASTEXITCODE = $null
    & $Command @Arguments 2>&1 | ForEach-Object {
        $line = if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.ToString() } else { $_ }
        $collectedLines.Add($line)
        $writer = [System.IO.StreamWriter]::new($LOGFILE, $true, $Utf8NoBom)
        $writer.WriteLine($line)
        $writer.Close()
        Write-Host $line
    }

    $suiteExitCode = $global:LASTEXITCODE
    if ($null -eq $suiteExitCode) {
        $Script:FailedSuites += "$SuiteLabel (nicht gestartet)"
    } elseif ($suiteExitCode -ne 0) {
        $Script:FailedSuites += "$SuiteLabel (Exit $suiteExitCode)"
    }

    # eigenes Format: "  N checks -- N passed, N failed"
    $dashChar = [char]0x2014
    $ownFormatLine = $collectedLines | Where-Object { $_ -match ('^\s*\d+\s+checks?\s+' + $dashChar + '\s+\d+\s+passed,\s+\d+\s+failed') } | Select-Object -Last 1

    if ($ownFormatLine) {
        $m = [regex]::Match($ownFormatLine, ('(\d+)\s+checks?\s+' + $dashChar + '\s+(\d+)\s+passed,\s+(\d+)\s+failed'))
        $Script:SuiteSummaries += "  $SuiteLabel  $($m.Groups[1].Value) checks $dashChar $($m.Groups[2].Value) passed, $($m.Groups[3].Value) failed"
        return
    }

    # pytest-Format: "42 passed in 1.17s" (optional "X failed" davor)
    $pytestLine = $collectedLines | Where-Object { $_ -match '\d+\s+passed' -or $_ -match '\d+\s+failed' } | Select-Object -Last 1

    if ($pytestLine) {
        $passedMatch = [regex]::Match($pytestLine, '(\d+)\s+passed')
        $failedMatch = [regex]::Match($pytestLine, '(\d+)\s+failed')
        $passed = if ($passedMatch.Success) { [int]$passedMatch.Groups[1].Value } else { 0 }
        $failed = if ($failedMatch.Success) { [int]$failedMatch.Groups[1].Value } else { 0 }
        $total = $passed + $failed
        $Script:SuiteSummaries += "  $SuiteLabel  $total checks $dashChar $passed passed, $failed failed"
        return
    }

    $Script:SuiteSummaries += "  $SuiteLabel  Ergebnis nicht erkannt $dashChar siehe Log oben"
    if ($suiteExitCode -eq 0) {
        $Script:FailedSuites += "$SuiteLabel (Ergebnis nicht erkannt)"
    }
}

# Header
Write-Log "running tests"
Write-Log (Get-Date -Format "dd.MM.yyyy HH:mm:ss")
Write-Log ""

# Tests
Run-And-Tee "python" @("tests/test_local.py")          "test_local.py"
Run-And-Tee "python" @("tests/test_basics.py")          "test_basics.py"
Run-And-Tee "python" @("tests/test_atomic_io.py")        "test_atomic_io.py"           # v1.7.8.2 — the atomic-write helper (Block 8)
Run-And-Tee "python" @("tests/test_security.py")          "test_security.py"
Run-And-Tee "python" @("tests/test_redact.py")          "test_redact.py"
Run-And-Tee "python" @("tests/test_personal_key.py")          "test_personal_key.py"           # v1.7.9.2 — the Personal API key store (P1a)
Run-And-Tee "python" @("tests/test_personal_api.py")          "test_personal_api.py"           # v1.7.9.2 — the Personal API access module (P1b)
Run-And-Tee "python" @("tests/test_personal_adapter.py")          "test_personal_adapter.py"           # v1.7.9.2 — the Personal API adapter into the raw day (P1c)
Run-And-Tee "python" @("tests/test_density.py")                   "test_density.py"                    # v1.7.9.4 — the measure of content and the rule "more content wins" (P3a)
Run-And-Tee "python" @("tests/test_personal_writer.py")           "test_personal_writer.py"            # v1.7.9.3 — the Personal store (P2a, P2c-1)
Run-And-Tee "python" @("tests/test_personal_run.py")              "test_personal_run.py"               # v1.7.9.3 — the Personal run: which days to fetch (P2c-1)
Run-And-Tee "python" @("tests/test_personal_day.py")              "test_personal_day.py"               # v1.7.9.3 — the Personal run: one day (P2c-2a)
Run-And-Tee "python" @("tests/test_personal_orchestrator.py")     "test_personal_orchestrator.py"      # v1.7.9.3 — the Personal run: days, connect, loop, marks (P2c-2b-2)
Run-And-Tee "python" @("tests/test_personal_finish.py")           "test_personal_finish.py"            # v1.7.9.4 — after the Personal run: summary, entry and mark of the Personal days (P3c-2b)
Run-And-Tee "python" @("tests/test_personal_force.py")            "test_personal_force.py"             # v1.7.9.6 — the Personal Force-Refetch: preview, commit, finish (P5c-1, P5c-2b)
Run-And-Tee "python" @("tests/test_personal_lock.py")             "test_personal_lock.py"              # v1.7.9.7 — the lock against two runs that write the Personal store (P6c-1)
Run-And-Tee "python" @("tests/test_session_log.py")              "test_session_log.py"               # v1.7.9.7 — the session log file of one run (P6e-1)
Run-And-Tee "python" @("tests/test_personal_entry.py")            "test_personal_entry.py"            # v1.7.9.7 — the entry point of the Personal run (P6e-1)
Run-And-Tee "python" @("tests/test_personal_force_run.py")        "test_personal_force_run.py"        # v1.7.9.7 — the flow of the Personal Force-Refetch (P6f-1)
Run-And-Tee "python" @("tests/test_variant.py")                  "test_variant.py"                    # v1.7.9.7 — the variant constant, the selection script and the two requirements files (P6a)
Run-And-Tee "python" @("tests/test_key_status.py")               "test_key_status.py"                 # v1.7.9.7 — the state of the stored Personal API key for the key mask (P6d-1)
Run-And-Tee "python" @("tests/test_archive_env.py")              "test_archive_env.py"                # v1.7.9.7 — the shared pre-step: set GARMIN_OUTPUT_DIR, reload garmin_config (before the key mask)
Run-And-Tee "python" @("tests/test_api_capability.py")          "test_api_capability.py"
Run-And-Tee "python" @("tests/test_normalizer.py")          "test_normalizer.py"
Run-And-Tee "python" @("tests/test_validator.py")          "test_validator.py"
Run-And-Tee "python" @("tests/test_writer.py")          "test_writer.py"
Run-And-Tee "python" @("tests/test_quality.py")          "test_quality.py"
Run-And-Tee "python" @("tests/test_backup.py")          "test_backup.py"
Run-And-Tee "python" @("tests/test_backup_common.py")          "test_backup_common.py"
Run-And-Tee "python" @("tests/test_backup_bulk.py")          "test_backup_bulk.py"
Run-And-Tee "python" @("tests/test_backup_personal.py")          "test_backup_personal.py"
Run-And-Tee "python" @("tests/test_source_writer.py")          "test_source_writer.py"
Run-And-Tee "python" @("tests/test_container_mirror.py")          "test_container_mirror.py"
Run-And-Tee "python" @("tests/test_import_mirror.py")          "test_import_mirror.py"
Run-And-Tee "python" @("tests/test_collector.py")          "test_collector.py"
Run-And-Tee "python" @("tests/test_garmin_import.py")          "test_garmin_import.py"
Run-And-Tee "python" @("tests/test_bulk_fit_reader.py")          "test_bulk_fit_reader.py"
Run-And-Tee "python" @("tests/test_bulk_export_scanner.py")          "test_bulk_export_scanner.py"
Run-And-Tee "python" @("tests/test_bulk_normalizer.py")          "test_bulk_normalizer.py"
Run-And-Tee "python" @("tests/test_bulk_writer.py")          "test_bulk_writer.py"
Run-And-Tee "python" @("tests/test_bulk_import.py")          "test_bulk_import.py"
Run-And-Tee "python" @("tests/test_bulk_json_import.py")          "test_bulk_json_import.py"
Run-And-Tee "python" @("tests/test_bulk_rebuild.py")          "test_bulk_rebuild.py"
Run-And-Tee "python" @("tests/test_prop_bulk_store.py")       "test_prop_bulk_store.py"       # v1.7.6.11 — property tests (hypothesis)
Run-And-Tee "python" @("tests/test_prop_bulk_normalizer.py")  "test_prop_bulk_normalizer.py"  # v1.7.6.11
Run-And-Tee "python" @("tests/test_prop_rules.py")            "test_prop_rules.py"            # v1.7.6.11
Run-And-Tee "python" @("tests/test_prop_backup.py")           "test_prop_backup.py"           # v1.7.6.11
Run-And-Tee "python" @("tests/test_fuzz_parsers.py")          "test_fuzz_parsers.py"          # v1.7.6.11 — FIT reader, export scanner
Run-And-Tee "python" @("tests/test_prop_personal_rules.py")   "test_prop_personal_rules.py"   # v1.7.9.10 — adapter, density, day selection, masking
Run-And-Tee "python" @("tests/test_prop_personal_store.py")   "test_prop_personal_store.py"   # v1.7.9.10 — Personal store, import, finish
Run-And-Tee "python" @("tests/test_api.py")          "test_api.py"
Run-And-Tee "python" @("tests/test_live_fetch.py")          "test_live_fetch.py"
Run-And-Tee "python" @("tests/test_silo_check.py")          "test_silo_check.py"
Run-And-Tee "python" @("tests/test_silo_repair.py")          "test_silo_repair.py"
Run-And-Tee "python" @("tests/test_repair_resting_hr.py")    "test_repair_resting_hr.py"   # RESTING-HR-REPAIR v1.7.5.7 — removable
Run-And-Tee "python" @("tests/test_repair_devices.py")       "test_repair_devices.py"      # DEVICE-REPAIR v1.7.6.9 — removable
Run-And-Tee "python" @("tests/test_repair_predictions.py")   "test_repair_predictions.py"  # PREDICTION-REPAIR v1.7.6.10 — removable
Run-And-Tee "python" @("tests/test_catchup_predictions.py")  "test_catchup_predictions.py" # PREDICTION-CATCHUP v1.7.6.11.2 — removable
Run-And-Tee "python" @("tests/test_repair_body_battery.py")  "test_repair_body_battery.py" # BODY-BATTERY-REPAIR v1.7.9.7 — removable
Run-And-Tee "python" @("tests/test_export_scan.py")          "test_export_scan.py"         # EXPORT-SCAN v1.7.7 — removable
Run-And-Tee "python" @("tests/test_export_scan_fit.py")      "test_export_scan_fit.py"     # EXPORT-SCAN v1.7.7 — removable
Run-And-Tee "python" @("tests/test_export_scan_day.py")      "test_export_scan_day.py"     # EXPORT-SCAN v1.7.7 — removable
Run-And-Tee "python" @("tests/test_track_migration.py")      "test_track_migration.py"     # TRACK-MIGRATION v1.7.6.3
Run-And-Tee "python" @("tests/test_migration_snapshot.py")    "test_migration_snapshot.py"  # TRACK-MIGRATION v1.7.6.3
Run-And-Tee "python" @("tests/test_daily_update.py")          "test_daily_update.py"        # v1.7.6.4
Run-And-Tee "python" @("tests/test_force_refetch.py")          "test_force_refetch.py"
Run-And-Tee "python" @("tests/test_diary.py")                  "test_diary.py"               # DIARY v1.7.8 — removable
Run-And-Tee "python" @("tests/test_diary_map.py")              "test_diary_map.py"           # DIARY v1.7.8 — removable
Run-And-Tee "python" @("tests/test_dash_diary.py")             "test_dash_diary.py"          # DIARY v1.7.8.1 — removable
Run-And-Tee "python" @("tests/test_mcp_diary.py")              "test_mcp_diary.py"           # DIARY v1.7.8.1 — removable
Run-And-Tee "python" @("tests/test_local_context.py")  "test_local_context.py"
Run-And-Tee "python" @("tests/test_dashboard.py")       "test_dashboard.py"
Run-And-Tee "python" @("tests/test_broker.py")          "test_broker.py"
Run-And-Tee "python" @("tests/test_mcp.py")              "test_mcp.py"
Run-And-Tee "python" @("tests/test_mcp_stdio.py")            "test_mcp_stdio.py"           # MCP-stdio S2 — the start parameter --stdio
Run-And-Tee "python" @("tests/test_mcp_sync_lock.py")        "test_mcp_sync_lock.py"       # MCP-stdio S1 — the lock against cache syncs of two processes
Run-And-Tee "python" @("tests/test_export.py")          "test_export.py"
Run-And-Tee "python" @("tests/test_app_logic.py")       "test_app_logic.py"
Run-And-Tee "python" @("tests/test_updater.py")         "test_updater.py"
Run-And-Tee "pytest"  @("tests/test_qt_app.py", "-v")   "test_qt_app.py"
Run-And-Tee "pytest"  @("tests/test_home_isolated.py", "-v")   "test_home_isolated.py"
Run-And-Tee "pytest"  @("tests/test_key_mask.py", "-v")   "test_key_mask.py"
Run-And-Tee "pytest"  @("tests/test_key_mask_wiring.py", "-v")   "test_key_mask_wiring.py"
Run-And-Tee "pytest"  @("tests/test_personal_sync.py", "-v")   "test_personal_sync.py"
Run-And-Tee "pytest"  @("tests/test_force_refetch_personal.py", "-v")   "test_force_refetch_personal.py"
Run-And-Tee "pytest"  @("tests/test_gaps_archive.py", "-v")   "test_gaps_archive.py"   # v1.7.9.10 — gaps of the mutation round: archive data
Run-And-Tee "pytest"  @("tests/test_gaps_access.py", "-v")    "test_gaps_access.py"    # v1.7.9.10 — access, key, variant guard
Run-And-Tee "pytest"  @("tests/test_gaps_build.py", "-v")     "test_gaps_build.py"     # v1.7.9.10 — release files, content of the EXE
Run-And-Tee "pytest"  @("tests/test_diary_panel.py", "-v") "test_diary_panel.py"   # DIARY v1.7.8 — removable
Run-And-Tee "pytest"  @("tests/test_cloud_llm.py", "-v")            "test_cloud_llm.py"
Run-And-Tee "pytest"  @("tests/test_mcp_tool_chat.py", "-v")        "test_mcp_tool_chat.py"
Run-And-Tee "pytest"  @("tests/test_magnitude_client.py", "-v")      "test_magnitude_client.py"   # v1.7.9.13
Run-And-Tee "pytest"  @("tests/test_cloud_tool_chat.py", "-v")      "test_cloud_tool_chat.py"
Run-And-Tee "pytest"  @("tests/test_chat_session_store.py", "-v")   "test_chat_session_store.py"
Run-And-Tee "pytest"  @("tests/test_cloud_credential_store.py", "-v") "test_cloud_credential_store.py"
Run-And-Tee "pytest"  @("tests/test_mcp_process.py", "-v")           "test_mcp_process.py"
Run-And-Tee "pytest"  @("tests/test_health_summary.py", "-v")        "test_health_summary.py"
Run-And-Tee "python" @("tests/test_static.py")          "test_static.py"

# Ein Name in $BSuites ohne Run-And-Tee-Zeile (oder ein Lauf ohne Suite) darf nicht gruen sein
if ($Variant -eq "B" -and $Script:SuiteSummaries.Count -ne $BSuites.Count) {
    $Script:FailedSuites += "B-Liste: $($Script:SuiteSummaries.Count) von $($BSuites.Count) Suiten gelaufen"
}

# Gesamt-Zusammenfassung
$summaryLine = [string]::new([char]0x2550, 57)
Write-Log ""
Write-Log $summaryLine
Write-Log "  ZUSAMMENFASSUNG"
Write-Log $summaryLine
foreach ($line in $Script:SuiteSummaries) {
    Write-Log $line
}
Write-Log $summaryLine

# Fehlgeschlagene Suiten — bewusst NACH dem ZUSAMMENFASSUNG-Block, dessen Format unveraendert bleibt
if ($Script:FailedSuites.Count -gt 0) {
    Write-Log ""
    Write-Log ("  FEHLGESCHLAGEN: " + ($Script:FailedSuites -join ", "))
}

# Footer
Write-Log ""
Write-Log (Get-Date -Format "dd.MM.yyyy HH:mm:ss")
Write-Host "done."

# Exit-Code: 0 = alle Suiten sauber, 1 = mindestens eine Suite fehlgeschlagen
if ($Script:FailedSuites.Count -gt 0) { exit 1 }
exit 0
