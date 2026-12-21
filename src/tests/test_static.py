#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Wewoc (github.com/wewoc)

"""
test_static.py — Garmin Local Archive — Static Analysis Suite

Run from the project folder:
    python tests/test_static.py

Covers static code analysis tools — independent of runtime behaviour.
Complements the functional test suites (test_local, test_dashboard, etc.).

Tools covered:
  1. ruff   — linting + style (0 errors required)
  2. bandit — security linting (HIGH severity, 0 errors required)

Prepared for extension:
  3. (reserved) mypy — type checking

No network, no GUI, no API calls.
"""

import ast
import subprocess
import sys
from pathlib import Path

# ── Path setup ─────────────────────────────────────────────────────────────────
_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(Path(__file__).parent))

from support import check, section, summary  # noqa: E402

# ══════════════════════════════════════════════════════════════════════════════
#  1. ruff — linting + style
# ══════════════════════════════════════════════════════════════════════════════
section("1. ruff — linting + style")

# Check ruff is available
_ruff_available = False
try:
    result = subprocess.run(
        ["ruff", "--version"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(_ROOT)
    )
    _ruff_available = result.returncode == 0
    _ruff_version   = result.stdout.strip() if _ruff_available else "not found"
except FileNotFoundError:
    _ruff_version = "not found"

check(f"ruff is installed ({_ruff_version})", _ruff_available)

if _ruff_available:
    result = subprocess.run(
        ["ruff", "check", "."],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(_ROOT)
    )
    _ruff_clean = result.returncode == 0

    if not _ruff_clean:
        # Print ruff output so failures are visible
        print()
        for line in result.stdout.splitlines():
            print(f"    {line}")
        print()

    check("ruff check . → 0 errors", _ruff_clean)
else:
    print("  –  ruff check skipped (ruff not installed)")

# ══════════════════════════════════════════════════════════════════════════════
#  2. bandit — security linting (HIGH severity only)
# ══════════════════════════════════════════════════════════════════════════════
section("2. bandit — security linting")

_bandit_available = False
try:
    result = subprocess.run(
        ["bandit", "--version"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(_ROOT)
    )
    _bandit_available = result.returncode == 0
    _bandit_version   = result.stdout.splitlines()[0].strip() if _bandit_available else "not found"
except FileNotFoundError:
    _bandit_version = "not found"

check(f"bandit is installed ({_bandit_version})", _bandit_available)

if _bandit_available:
    result = subprocess.run(
        [
            "bandit", "-r", ".",
            "--severity-level", "high",
            "--confidence-level", "high",
            "--exclude", ".venv,dist,build",
            "-q",
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(_ROOT)
    )
    _bandit_clean = result.returncode == 0

    if not _bandit_clean:
        print()
        for line in result.stdout.splitlines():
            print(f"    {line}")
        print()

    check("bandit HIGH severity → 0 issues", _bandit_clean)
else:
    print("  –  bandit check skipped (bandit not installed)")

# ══════════════════════════════════════════════════════════════════════════════
#  3. build_manifest — SHARED_SCRIPTS Vollständigkeit (bidirektional)
# ══════════════════════════════════════════════════════════════════════════════
section("3. build_manifest — SHARED_SCRIPTS Vollständigkeit")

sys.path.insert(0, str(_ROOT / "compiler"))
import build_manifest  # noqa: E402

# Bewusst nicht im Build — offline/manuelle Werkzeuge, kein Laufzeitpfad.
# Siehe NOTES_v1657_fortsetzung.md, Netz 0 (Session v1.6.5.7).
_EXCLUDED_FROM_BUILD = {
    "export/backfill_source_backup.py",
    "export/backfill_source_intraday.py",
    "export/regenerate_summaries.py",
    "garmin_app_screenshot.py",
}

# ── 3a. Jeder gelistete Pfad existiert ─────────────────────────────────────────
_missing = [p for p in build_manifest.SHARED_SCRIPTS if not (_ROOT / p).is_file()]
check("SHARED_SCRIPTS: alle gelisteten Dateien existieren", not _missing)
if _missing:
    print("  Fehlende Dateien:")
    for p in _missing:
        print(f"    - {p}")

# ── 3b. Jede .py-Datei in den vollständig erfassten Ordnern ist gelistet ──────
_FULLY_COVERED_DIRS = [
    "app", "garmin", "garmin/quality", "context", "maps",
    "dashboards", "layouts", "layouts/render",
    "exports", "exports/export_adapters",
]
_listed   = set(build_manifest.SHARED_SCRIPTS)
_unlisted = []
for _d in _FULLY_COVERED_DIRS:
    for _f in sorted((_ROOT / _d).glob("*.py")):
        _rel = f"{_d}/{_f.name}"
        if _rel not in _listed and _rel not in _EXCLUDED_FROM_BUILD:
            _unlisted.append(_rel)

check("SHARED_SCRIPTS: keine .py-Datei in den erfassten Ordnern fehlt", not _unlisted)
if _unlisted:
    print("  Nicht gelistete Dateien:")
    for p in _unlisted:
        print(f"    - {p}")

# ── 3c. Root-Verzeichnis — .py-Dateien außer den drei Entry-Points ────────────
_ROOT_ENTRY_POINTS = {"garmin_app.py", "garmin_app_standalone.py", "daily_update.py"}
_root_unlisted = []
for _f in sorted(_ROOT.glob("*.py")):
    if _f.name in _ROOT_ENTRY_POINTS:
        continue
    if _f.name not in _listed and _f.name not in _EXCLUDED_FROM_BUILD:
        _root_unlisted.append(_f.name)

check("SHARED_SCRIPTS: Root — keine .py-Datei (außer Entry-Points) fehlt", not _root_unlisted)
if _root_unlisted:
    print("  Nicht gelistete Root-Dateien:")
    for p in _root_unlisted:
        print(f"    - {p}")

# ══════════════════════════════════════════════════════════════════════════════
#  4. Regression-Wächter — stille except-Handler in den Netz-3-Kandidatenmodulen
# ══════════════════════════════════════════════════════════════════════════════
section("4. Regression-Wächter — stille except-Handler")

def _count_silent_handlers(path: Path) -> int:
    """
    AST-basiert (kein Regex — mehrzeilige except-Blöcke sind sonst unsichtbar,
    siehe Falle F-1 im DEPS-Scan-Pattern-Katalog). Zählt ExceptHandler-Knoten,
    deren Body ausschließlich aus einem einzelnen `pass`-Statement besteht —
    unabhängig vom Exception-Typ (bare except, except Exception, except OSError, ...).
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                count += 1
    return count

# Netz-3-Kandidatenmodule (v1.6.5.7) — nach dem Aufräumen dort ist ein Anstieg
# der stillen Handler-Anzahl ein Regressionssignal, keine exakte Null erwartet
# (einige stille Handler sind bewusst best-effort, siehe NOTES_v1657_fortsetzung.md).
# Baseline noch nicht gesetzt (None) — dieser Lauf ist rein informativ, die
# tatsächlichen Werte werden in einem Folge-Anchor eingetragen.
_SILENT_HANDLER_BASELINE = {
    "garmin/garmin_import_mirror.py": 5,
    "garmin/garmin_backup.py":        0,
    "garmin/garmin_security.py":      0,
    "garmin/garmin_writer.py":        2,  # v1.7.8.2 (Block 8 (a), Schritt 7): 3 -> 2. Verbleibend:
                                          # ImportError beim Backup-Auslöser und das
                                          # best-effort .tmp-Aufräumen in write_day();
                                          # _write_summary_file() schreibt über atomic_io
                                          # (das räumt selbst auf), dort entfiel der Handler
}

for _rel, _baseline in _SILENT_HANDLER_BASELINE.items():
    _count = _count_silent_handlers(_ROOT / _rel)
    if _baseline is None:
        check(f"{_rel}: stille except-Handler = {_count} (Baseline noch nicht gesetzt)", True)
    else:
        check(f"{_rel}: stille except-Handler ({_count}) <= Baseline ({_baseline})",
              _count <= _baseline)

# ══════════════════════════════════════════════════════════════════════════════
#  5. Verbotene Importmuster
# ══════════════════════════════════════════════════════════════════════════════
section("5. Verbotene Importmuster")

# ── 5a. Leaf-Node-Invariante — garmin_utils.py / garmin_validator.py ──────────
# Diese beiden Module dürfen keine anderen Projekt-Module importieren (nur
# stdlib/Drittanbieter). Prüfung generisch gegen build_manifest.SHARED_SCRIPTS —
# kein hartcodiertes Stdlib-Allowlist nötig.
_PROJECT_MODULE_NAMES = {
    Path(p).stem for p in build_manifest.SHARED_SCRIPTS
    if Path(p).stem != "__init__"
}
_LEAF_NODES = ["garmin/garmin_utils.py", "garmin/garmin_validator.py", "log_utils.py",
               "date_utils.py", "garmin/atomic_io.py", "garmin/garmin_bulk_fit_reader.py", "garmin/garmin_bulk_export_scanner.py",
               "garmin/garmin_bulk_normalizer.py",
               # v1.7.8.2 (Block 8 (a), Schritt 11): Leaf laut Regelwerk, importieren nur den Schreibhelfer atomic_io
               # (siehe _LEAF_NODE_FILE_EXCEPTIONS)
               "garmin/garmin_export_scan.py", "garmin/garmin_api_capability.py", "clients/chat_session_store.py",
               # v1.7.9.4 (P3a): das Wertmaß und die Regel „mehr Inhalt gewinnt“, nur Standardbibliothek
               "garmin/garmin_density.py"]

# garmin_validator.py's own docstring documents this exception explicitly:
# "No imports from other project modules except garmin_config (leaf-node
# constraint)." — needed to load DATAFORMAT_FILE at module import.
# garmin_utils.py does not import garmin_config at all — listing it here
# does not weaken the check for that file.
_LEAF_NODE_ALLOWED_EXCEPTIONS = {"garmin_config"}

# v1.7.8.2 (Block 8 (a)): atomic_io ist der eine gemeinsame Schreibhelfer und selbst ein Leaf (nur Standardbibliothek,
# siehe oben). Diese drei Leaf-Module importieren ihn, um nicht eine eigene Kopie von "Temp-Datei + os.replace" zu
# tragen (Beschluss des Maintainers, 2026-11-26). Die Ausnahme gilt bewusst NUR für diese Dateien, nicht global:
# garmin_utils.py, garmin_validator.py und die übrigen Leaf-Module dürfen ihn weiter nicht importieren.
_LEAF_NODE_FILE_EXCEPTIONS = {
    "garmin/garmin_export_scan.py": {"atomic_io"},
    "garmin/garmin_api_capability.py": {"atomic_io"},
    "clients/chat_session_store.py": {"atomic_io"},
}

def _project_imports(path: Path, extra_allowed=frozenset()) -> list[str]:
    """Returns import module names (top-level names only) that match a
    known project module — i.e. violations of the leaf-node invariant.
    Excludes documented exceptions (see _LEAF_NODE_ALLOWED_EXCEPTIONS and,
    per file, extra_allowed = _LEAF_NODE_FILE_EXCEPTIONS[file])."""
    allowed = _LEAF_NODE_ALLOWED_EXCEPTIONS | set(extra_allowed)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in _PROJECT_MODULE_NAMES and top not in allowed:
                    found.append(top)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                top = node.module.split(".")[0]
                if top in _PROJECT_MODULE_NAMES and top not in allowed:
                    found.append(top)
    return found

for _leaf in _LEAF_NODES:
    _violations = _project_imports(_ROOT / _leaf, _LEAF_NODE_FILE_EXCEPTIONS.get(_leaf, ()))
    check(f"{_leaf}: keine Projekt-Modul-Importe (Leaf-Node)", not _violations)
    if _violations:
        print(f"  Gefundene Projekt-Importe in {_leaf}:")
        for v in _violations:
            print(f"    - {v}")

# Die Ausnahme für atomic_io ist nötig und gilt nur für die drei Dateien (Schritt 11):
check("atomic_io-Ausnahme: ohne sie würde garmin_export_scan.py den Import melden",
      _project_imports(_ROOT / "garmin/garmin_export_scan.py") == ["atomic_io"])
check("atomic_io-Ausnahme: die Ausnahmeliste nennt genau diese drei Dateien, und alle stehen in _LEAF_NODES",
      set(_LEAF_NODE_FILE_EXCEPTIONS) == {"garmin/garmin_export_scan.py", "garmin/garmin_api_capability.py", "clients/chat_session_store.py"}
      and set(_LEAF_NODE_FILE_EXCEPTIONS) <= set(_LEAF_NODES))
check("atomic_io-Ausnahme: für eine andere Leaf-Datei (garmin_utils.py) gilt sie nicht (ein atomic_io-Import würde dort gemeldet)",
      "garmin/garmin_utils.py" not in _LEAF_NODE_FILE_EXCEPTIONS and "atomic_io" not in _LEAF_NODE_ALLOWED_EXCEPTIONS)

# ── 5b. garmin_security.py — garmin_config muss lazy importiert werden ────────
_security_path = _ROOT / "garmin/garmin_security.py"
_sec_tree = ast.parse(_security_path.read_text(encoding="utf-8"))
_module_level_cfg_import = any(
    (isinstance(node, ast.Import) and any(a.name == "garmin_config" for a in node.names))
    or (isinstance(node, ast.ImportFrom) and node.module == "garmin_config")
    for node in _sec_tree.body  # nur Modulebene, nicht in Funktionskörper hinein
)
check("garmin_security.py: garmin_config nicht auf Modulebene importiert",
      not _module_level_cfg_import)

# ── 5c. garmin_personal_key.py — garmin_config, garmin_redact und keyring nur lazy (v1.7.9.2, P1a) ──────────
# Ein Import von garmin_config auf Modulebene friert BASE_DIR/cfg beim Import ein (siehe daily_update.py); garmin_redact
# zieht garmin_config mit sich; keyring wird wie in garmin_security erst in der Funktion geladen.
_pkey_path = _ROOT / "garmin/garmin_personal_key.py"
_pkey_tree = ast.parse(_pkey_path.read_text(encoding="utf-8"))
_PKEY_LAZY_ONLY = ("garmin_config", "garmin_redact", "keyring")
_pkey_top_level = [
    node for node in _pkey_tree.body
    if (isinstance(node, ast.Import) and any(a.name.split(".")[0] in _PKEY_LAZY_ONLY for a in node.names))
    or (isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in _PKEY_LAZY_ONLY)
]
check("garmin_personal_key.py: garmin_config, garmin_redact und keyring nicht auf Modulebene importiert",
      not _pkey_top_level)
_pkey_lazy = {
    a.name.split(".")[0]
    for fn in ast.walk(_pkey_tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
    for node in ast.walk(fn) if isinstance(node, ast.Import)
    for a in node.names
}
check("garmin_personal_key.py: alle drei werden in Funktionen importiert (der Wächter greift nicht ins Leere)",
      set(_PKEY_LAZY_ONLY) <= _pkey_lazy)

# ── 5d. garmin_personal_api.py — garmin_config, garmin_redact, requests (und keyring) nur lazy (v1.7.9.2, P1b) ──────
# Gleiches Muster wie 5c: kein Import von garmin_config/garmin_redact/requests auf Modulebene (friert cfg beim Import ein,
# zieht garmin_config mit sich, lädt requests in jeden Prozess, der das Modul nur importiert). Modulebene: Standardbibliothek
# und garmin_personal_key; das Modul braucht garmin_config selbst nicht.
_papi_path = _ROOT / "garmin/garmin_personal_api.py"
_papi_tree = ast.parse(_papi_path.read_text(encoding="utf-8"))
_PAPI_LAZY_ONLY = ("garmin_config", "garmin_redact", "requests", "keyring")
_papi_top_names = [
    n.split(".")[0]
    for node in _papi_tree.body
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
check("garmin_personal_api.py: garmin_config, garmin_redact, requests und keyring nicht auf Modulebene importiert",
      not (set(_PAPI_LAZY_ONLY) & set(_papi_top_names)))
_papi_lazy = {
    a.name.split(".")[0]
    for fn in ast.walk(_papi_tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
    for node in ast.walk(fn) if isinstance(node, ast.Import)
    for a in node.names
}
check("garmin_personal_api.py: garmin_redact und requests werden in Funktionen importiert (der Wächter greift nicht ins Leere)",
      {"garmin_redact", "requests"} <= _papi_lazy)
check("garmin_personal_api.py: Modulebene nur Standardbibliothek und garmin_personal_key",
      set(_papi_top_names) <= set(sys.stdlib_module_names) | {"garmin_personal_key"} and "garmin_personal_key" in _papi_top_names)

# ── 5e. garmin_personal_adapter.py — Modulebene nur Standardbibliothek (v1.7.9.2, P1c) ──────────────────────────
# Reine Funktionen ohne Datei und ohne Netz: kein Import eines Projektmoduls (auch nicht garmin_personal_key), weder auf
# Modulebene noch in Funktionen; garmin_config, garmin_redact, requests und keyring kommen gar nicht vor.
_pada_path = _ROOT / "garmin/garmin_personal_adapter.py"
_pada_tree = ast.parse(_pada_path.read_text(encoding="utf-8"))
_PADA_FORBIDDEN = ("garmin_config", "garmin_redact", "requests", "keyring", "garmin_personal_key", "garmin_personal_api")
_pada_top_names = [
    n.split(".")[0]
    for node in _pada_tree.body
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
_pada_all_names = [
    n.split(".")[0]
    for node in ast.walk(_pada_tree)
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
check("garmin_personal_adapter.py: Modulebene nur Standardbibliothek",
      bool(_pada_top_names) and set(_pada_top_names) <= set(sys.stdlib_module_names))
check("garmin_personal_adapter.py: garmin_config, garmin_redact, requests, keyring und die beiden anderen Personal-Module nirgends importiert",
      not (set(_PADA_FORBIDDEN) & set(_pada_all_names)))
_pada_funcs = {n.name for n in _pada_tree.body if isinstance(n, ast.FunctionDef)}
check("garmin_personal_adapter.py: build_raw und device_ids existieren (der Wächter greift nicht ins Leere)",
      {"build_raw", "device_ids"} <= _pada_funcs)

# ── 5f. garmin_personal_writer.py — Modulebene nur Standardbibliothek, atomic_io und garmin_density (v1.7.9.3, P2a; P3a) ──
# Alleinschreiber des Personal-Speichers: garmin_config nur lazy (friert cfg beim Import ein); weder Schlüssel- noch
# Netz- noch Redaktionsmodul, kein anderes Personal-Modul (der Aufrufer baut die Rohform), und nicht die Schreiber,
# das Quality-Log oder der Normalizer der anderen Speicher (ein Zustand, ein Schreiber).
_pwri_path = _ROOT / "garmin/garmin_personal_writer.py"
_pwri_tree = ast.parse(_pwri_path.read_text(encoding="utf-8"))
_PWRI_FORBIDDEN = ("garmin_redact", "requests", "keyring", "garmin_security", "garmin_personal_key", "garmin_personal_api",
                   "garmin_personal_adapter", "garmin_writer", "garmin_bulk_writer", "garmin_source_writer", "garmin_quality",
                   "garmin_normalizer")
_pwri_top_names = [
    n.split(".")[0]
    for node in _pwri_tree.body
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
_pwri_all_names = [
    n.split(".")[0]
    for node in ast.walk(_pwri_tree)
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
_pwri_lazy = {
    a.name.split(".")[0]
    for fn in ast.walk(_pwri_tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
    for node in ast.walk(fn) if isinstance(node, ast.Import)
    for a in node.names
}
check("garmin_personal_writer.py: Modulebene nur Standardbibliothek, atomic_io und garmin_density (beide Blattmodule, beide genutzt)",
      bool(_pwri_top_names) and set(_pwri_top_names) <= set(sys.stdlib_module_names) | {"atomic_io", "garmin_density"}
      and {"atomic_io", "garmin_density"} <= set(_pwri_top_names))
_pwri_value_count = [n for n in _pwri_tree.body if isinstance(n, ast.FunctionDef) and n.name == "_value_count"]
check("garmin_personal_writer.py: _value_count ruft nur garmin_density.value_count auf, keine zweite Kopie der Zählung (P3a)",
      len(_pwri_value_count) == 1
      and not [c for c in ast.walk(_pwri_value_count[0]) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "_value_count"]
      and any(isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "value_count"
              and isinstance(c.func.value, ast.Name) and c.func.value.id == "density" for c in ast.walk(_pwri_value_count[0])))
check("garmin_personal_writer.py: garmin_config nicht auf Modulebene, aber in Funktionen importiert (der Wächter greift nicht ins Leere)",
      "garmin_config" not in _pwri_top_names and "garmin_config" in _pwri_lazy)
check("garmin_personal_writer.py: kein Schlüssel-, Netz-, Redaktions-, anderes Personal- oder anderes Speicher-Modul importiert",
      not (set(_PWRI_FORBIDDEN) & set(_pwri_all_names)))
_pwri_funcs = {n.name for n in _pwri_tree.body if isinstance(n, ast.FunctionDef)}
check("garmin_personal_writer.py: write_day, load_day, load_source, list_days und list_source_days existieren (der Wächter greift nicht ins Leere)",
      {"write_day", "load_day", "load_source", "list_days", "list_source_days"} <= _pwri_funcs)
check("garmin_personal_writer.py: die Zähler-Funktionen load_empty_answers, record_empty_answer und reset_empty_answer existieren (P2c-1)",
      {"load_empty_answers", "record_empty_answer", "reset_empty_answer"} <= _pwri_funcs)

# ── 5g. garmin_personal_run.py — reine Tageswahl, Modulebene nur Standardbibliothek und garmin_quality (v1.7.9.3, P2c-1) ──
# select_days liest, schreibt und holt nichts: kein Schlüssel-, Netz-, Redaktions-, Schreiber- oder Zugangsmodul, kein
# anderes Personal-Modul. garmin_quality zieht garmin_config auf Modulebene nach (über das Quality-Log); eine eigene
# Konfiguration liest das Modul nicht, Fenster, Limit und Budget kommen als Argumente. Der Lauf selbst (P2c-2b-2) liegt in einem
# eigenen Modul (garmin_personal_orchestrator.py, Wächter 5i); diese Liste blieb deshalb unverändert.
_prun_path = _ROOT / "garmin/garmin_personal_run.py"
_prun_tree = ast.parse(_prun_path.read_text(encoding="utf-8"))
_PRUN_FORBIDDEN = ("garmin_redact", "requests", "keyring", "garmin_security", "garmin_personal_key", "garmin_personal_api",
                   "garmin_personal_adapter", "garmin_personal_writer", "garmin_writer", "garmin_bulk_writer",
                   "garmin_source_writer", "garmin_normalizer", "garmin_config", "atomic_io")
_prun_top_names = [
    n.split(".")[0]
    for node in _prun_tree.body
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
_prun_all_names = [
    n.split(".")[0]
    for node in ast.walk(_prun_tree)
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
check("garmin_personal_run.py: Modulebene nur Standardbibliothek und garmin_quality",
      bool(_prun_top_names) and set(_prun_top_names) <= set(sys.stdlib_module_names) | {"garmin_quality"} and "garmin_quality" in _prun_top_names)
check("garmin_personal_run.py: kein Schlüssel-, Netz-, Redaktions-, Schreiber-, Zugangs-, Konfigurations- oder anderes Personal-Modul importiert",
      not (set(_PRUN_FORBIDDEN) & set(_prun_all_names)))
check("garmin_personal_run.py: select_days existiert (der Wächter greift nicht ins Leere)",
      "select_days" in {n.name for n in _prun_tree.body if isinstance(n, ast.FunctionDef)})

# ── 5h. garmin_personal_day.py — ein Tag des Personal-Laufs, Modulebene nur Standardbibliothek und Projektmodule (v1.7.9.3, P2c-2a) ──
# Build B hat kein garminconnect: das Modul darf weder Collector noch garmin_api noch einen Netz-, Schlüssel- oder
# Redaktionsbaustein selbst importieren (der Zugang bringt seine Importe mit) und schreibt nie selbst: nur über den
# Speicher (Alleinschreiber), kein atomic_io, kein open/replace/mkdir/unlink, kein sys.exit (Ausstieg und Exit-Code
# gehören dem Lauf, P2c-2b). Der Wächter prüft die direkten Importe, nicht die ganze Importkette.
_pday_path = _ROOT / "garmin/garmin_personal_day.py"
_pday_tree = ast.parse(_pday_path.read_text(encoding="utf-8"))
_PDAY_ALLOWED = {"garmin_config", "garmin_normalizer", "garmin_personal_adapter", "garmin_personal_api",
                 "garmin_personal_writer", "garmin_quality"}
_PDAY_FORBIDDEN = ("garmin_collector", "garmin_api", "garminconnect", "requests", "keyring", "garmin_security", "garmin_redact",
                   "garmin_personal_key", "garmin_writer", "garmin_bulk_writer", "garmin_source_writer", "garmin_validator",
                   "atomic_io")
_PDAY_FORBIDDEN_CALLS = {"exit", "open", "replace", "rename", "mkdir", "makedirs", "unlink", "remove", "rmtree",
                         "write_text", "write_bytes", "write", "dump"}
_pday_top_names = [
    n.split(".")[0]
    for node in _pday_tree.body
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
_pday_all_names = [
    n.split(".")[0]
    for node in ast.walk(_pday_tree)
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
_pday_calls = {
    (c.func.attr if isinstance(c.func, ast.Attribute) else c.func.id if isinstance(c.func, ast.Name) else "")
    for c in ast.walk(_pday_tree) if isinstance(c, ast.Call)
}
check("garmin_personal_day.py: Modulebene nur Standardbibliothek und die erlaubten Projektmodule (alle sechs genutzt)",
      bool(_pday_top_names) and set(_pday_top_names) <= set(sys.stdlib_module_names) | _PDAY_ALLOWED and _PDAY_ALLOWED <= set(_pday_top_names))
check("garmin_personal_day.py: kein Collector-, garmin_api-, garminconnect-, Netz-, Schlüssel-, Redaktions-, anderes Schreiber- oder atomic_io-Modul importiert",
      not (set(_PDAY_FORBIDDEN) & set(_pday_all_names)))
check("garmin_personal_day.py: kein Schreib- und kein Exit-Aufruf (schreiben nur über den Speicher, kein sys.exit)",
      not (_PDAY_FORBIDDEN_CALLS & _pday_calls))
check("garmin_personal_day.py: fetch_answers und process_day existieren (der Wächter greift nicht ins Leere)",
      {"fetch_answers", "process_day"} <= {n.name for n in _pday_tree.body if isinstance(n, ast.FunctionDef)})

# ── 5i. garmin_personal_orchestrator.py — der Lauf von Build B, Modulebene nur Standardbibliothek und Projektmodule (v1.7.9.3, P2c-2b-2) ──
# Dünner Orchestrator über gemeinsamen Blattmodulen, keine Verzweigung im Collector. Kein Collector-, garmin_api-,
# garminconnect-, Netz-, Schlüssel- oder Redaktionsmodul, kein anderer Schreiber, kein Normalisierer oder Adapter (die
# gehören dem Tagesmodul), kein atomic_io; er schreibt nie selbst (das Qualitätslog nur über quality._save_quality_log, der
# Speicher nur über den Alleinschreiber; Zusammenfassung, Einträge und Marken nur über garmin_personal_finish, P3c-2c), kein print
# und kein sys.exit (Prozessstart, Session-Log und Exit gehören P6.5).
# Der Wächter prüft die direkten Importe und Aufrufnamen (der Orchestrator darf also weder str.replace noch list.remove
# benutzen), nicht die ganze Importkette.
_porch_path = _ROOT / "garmin/garmin_personal_orchestrator.py"
_porch_tree = ast.parse(_porch_path.read_text(encoding="utf-8"))
_PORCH_ALLOWED = {"garmin_bulk_writer", "garmin_config", "garmin_personal_api", "garmin_personal_day", "garmin_personal_finish",
                  "garmin_personal_run", "garmin_personal_writer", "garmin_quality", "garmin_sync"}
_PORCH_FORBIDDEN = ("garmin_collector", "garmin_api", "garminconnect", "requests", "keyring", "garmin_security", "garmin_redact",
                    "garmin_personal_key", "garmin_writer", "garmin_source_writer", "garmin_validator", "garmin_normalizer",
                    "garmin_personal_adapter", "atomic_io")
_PORCH_FORBIDDEN_CALLS = {"exit", "print", "open", "replace", "rename", "mkdir", "makedirs", "unlink", "remove", "rmtree",
                          "write_text", "write_bytes", "write", "dump"}
_porch_top_names = [
    n.split(".")[0]
    for node in _porch_tree.body
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
_porch_all_names = [
    n.split(".")[0]
    for node in ast.walk(_porch_tree)
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
_porch_calls = {
    (c.func.attr if isinstance(c.func, ast.Attribute) else c.func.id if isinstance(c.func, ast.Name) else "")
    for c in ast.walk(_porch_tree) if isinstance(c, ast.Call)
}
check("garmin_personal_orchestrator.py: Modulebene nur Standardbibliothek und die erlaubten Projektmodule (alle neun genutzt)",
      bool(_porch_top_names) and set(_porch_top_names) <= set(sys.stdlib_module_names) | _PORCH_ALLOWED and _PORCH_ALLOWED <= set(_porch_top_names))
check("garmin_personal_orchestrator.py: kein Collector-, garmin_api-, garminconnect-, Netz-, Schlüssel-, Redaktions-, anderes Schreiber-, Normalisierer-, Adapter- oder atomic_io-Modul importiert",
      not (set(_PORCH_FORBIDDEN) & set(_porch_all_names)))
check("garmin_personal_orchestrator.py: kein Schreib-, kein Exit- und kein print-Aufruf (schreiben nur über Speicher und Qualitätslog-Modul)",
      not (_PORCH_FORBIDDEN_CALLS & _porch_calls))
check("garmin_personal_orchestrator.py: run_personal existiert (der Wächter greift nicht ins Leere)",
      "run_personal" in {n.name for n in _porch_tree.body if isinstance(n, ast.FunctionDef)})

# ── 5j. garmin_writer.py — Personal-Quelle (v1.7.9.4, P3b): garmin_personal_writer und garmin_quality nur lazy ──
# Der Schreiber liest das Personal-Silo (nur load_day und die Schema-Konstante) und nimmt aus der Qualitätsbewertung nur die
# reine Funktion assess_quality_fields; beide Importe stehen in Funktionen, damit ein Tag ohne Personal-Tag nichts davon lädt
# (P3.5, byteidentisch). garmin_density ist ein Blattmodul und steht auf Modulebene.
_gw_path = _ROOT / "garmin/garmin_writer.py"
_gw_tree = ast.parse(_gw_path.read_text(encoding="utf-8"))
_gw_top_names = [
    n.split(".")[0]
    for node in _gw_tree.body
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
_gw_lazy = {
    a.name.split(".")[0]
    for fn in ast.walk(_gw_tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
    for node in ast.walk(fn) if isinstance(node, ast.Import)
    for a in node.names
}


def _gw_attrs(alias):
    """The attribute names read from a module imported as `alias` (alias.name)."""
    return {n.attr for n in ast.walk(_gw_tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == alias}


check("garmin_writer.py: garmin_density (Blattmodul) auf Modulebene, garmin_personal_writer und garmin_quality nicht",
      "garmin_density" in _gw_top_names and not ({"garmin_personal_writer", "garmin_quality"} & set(_gw_top_names)))
check("garmin_writer.py: garmin_personal_writer und garmin_quality in Funktionen importiert (der Wächter greift nicht ins Leere)",
      {"garmin_personal_writer", "garmin_quality"} <= _gw_lazy)
check("garmin_writer.py: aus garmin_quality nur die reine Funktion assess_quality_fields, kein Zugriff auf das Quality-Log",
      _gw_attrs("quality") == {"assess_quality_fields"})
check("garmin_writer.py: das Personal-Silo wird nur gelesen (load_day, PERSONAL_SCHEMA_VERSION), nie geschrieben",
      _gw_attrs("pw") == {"load_day", "PERSONAL_SCHEMA_VERSION"})
check("garmin_writer.py: _usable_personal, _merge_personal, _summarize_day und _stages existieren (der Wächter greift nicht ins Leere)",
      {"_usable_personal", "_merge_personal", "_summarize_day", "_stages"} <= {n.name for n in _gw_tree.body if isinstance(n, ast.FunctionDef)})

# ── 5k. garmin_personal_finish.py — der Abschluss nach dem Personal-Lauf (v1.7.9.4, P3c-2b) ──
# Muster ist garmin_collector._apply_aggregates, aber in einem eigenen Modul: der Orchestrator darf garmin_writer und
# garmin_normalizer nicht importieren (5i). Das Modul schreibt nie selbst: die Zusammenfassung nur über garmin_writer
# (rebuild_summary), Einträge und Marken nur über die öffentlichen Funktionen von garmin_quality, das Personal-Silo nur lesend
# (load_day); es nimmt QUALITY_LOCK nicht (das hält der Aufrufer) und speichert das Quality-Log nicht. Kein Collector, keine API,
# kein Schlüssel-, Netz- oder Redaktionsmodul, kein anderes Personal-Modul, kein atomic_io. Geprüft werden die direkten Importe,
# die Aufrufnamen und die Namen, die das Modul aus den Fremdmodulen liest (nicht die ganze Importkette). Die Fremdmodule
# kommen nur unter ihren festen Aliasen (cfg, normalizer, pw, quality, writer) und nie per from-Import ins Modul, sonst
# liefe ein Zugriff am Attribut-Wächter vorbei.
_pfin_path = _ROOT / "garmin/garmin_personal_finish.py"
_pfin_tree = ast.parse(_pfin_path.read_text(encoding="utf-8"))
_PFIN_ALLOWED = {"garmin_config", "garmin_normalizer", "garmin_personal_writer", "garmin_quality", "garmin_writer"}
_PFIN_FORBIDDEN = ("garmin_collector", "garmin_api", "garminconnect", "requests", "keyring", "garmin_security", "garmin_redact",
                   "garmin_personal_key", "garmin_personal_api", "garmin_personal_adapter", "garmin_personal_day",
                   "garmin_personal_run", "garmin_personal_orchestrator", "garmin_bulk_writer", "garmin_source_writer",
                   "garmin_validator", "atomic_io")
_PFIN_FORBIDDEN_CALLS = {"exit", "print", "open", "replace", "rename", "mkdir", "makedirs", "unlink", "remove", "rmtree",
                         "write_text", "write_bytes", "write", "dump", "_save_quality_log"}
_pfin_top_names = [
    n.split(".")[0]
    for node in _pfin_tree.body
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
_pfin_all_names = [
    n.split(".")[0]
    for node in ast.walk(_pfin_tree)
    for n in ([a.name for a in node.names] if isinstance(node, ast.Import)
              else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
]
_pfin_calls = {
    (c.func.attr if isinstance(c.func, ast.Attribute) else c.func.id if isinstance(c.func, ast.Name) else "")
    for c in ast.walk(_pfin_tree) if isinstance(c, ast.Call)
}


def _pfin_attrs(alias):
    """The attribute names read from a module imported as `alias` (alias.name)."""
    return {n.attr for n in ast.walk(_pfin_tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == alias}


check("garmin_personal_finish.py: Modulebene nur Standardbibliothek und die erlaubten Projektmodule (alle fünf genutzt)",
      bool(_pfin_top_names) and set(_pfin_top_names) <= set(sys.stdlib_module_names) | _PFIN_ALLOWED and _PFIN_ALLOWED <= set(_pfin_top_names))
check("garmin_personal_finish.py: kein Collector-, garmin_api-, garminconnect-, Netz-, Schlüssel-, Redaktions-, anderes Personal-, anderes Schreiber- oder atomic_io-Modul importiert",
      not (set(_PFIN_FORBIDDEN) & set(_pfin_all_names)))
check("garmin_personal_finish.py: kein Schreib-, Exit-, print- und kein Speicheraufruf des Quality-Logs (schreiben nur über die Eigentümer)",
      not (_PFIN_FORBIDDEN_CALLS & _pfin_calls))
check("garmin_personal_finish.py: aus garmin_writer nur rebuild_summary (die Zusammenfassung gehört dem Schreiber)",
      _pfin_attrs("writer") == {"rebuild_summary"})
check("garmin_personal_finish.py: aus garmin_quality nur assess_quality, assess_quality_fields, record_personal_entries und record_personal_days, kein Lock, kein Laden, kein Speichern",
      _pfin_attrs("quality") == {"assess_quality", "assess_quality_fields", "record_personal_entries", "record_personal_days"})
check("garmin_personal_finish.py: das Personal-Silo wird nur gelesen (load_day, PERSONAL_SCHEMA_VERSION), nie geschrieben",
      _pfin_attrs("pw") == {"load_day", "PERSONAL_SCHEMA_VERSION"})
check("garmin_personal_finish.py: Projektmodule nur als 'import X as Alias' mit den festen Aliasen, nie per from-Import (kein Zugriff am Attribut-Wächter vorbei)",
      not [n for n in ast.walk(_pfin_tree) if isinstance(n, ast.ImportFrom) and (n.level or (n.module or "").split(".")[0] not in sys.stdlib_module_names)]
      and {(a.name, a.asname) for n in ast.walk(_pfin_tree) if isinstance(n, ast.Import) for a in n.names
           if a.name.split(".")[0] not in sys.stdlib_module_names}
      == {("garmin_config", "cfg"), ("garmin_normalizer", "normalizer"), ("garmin_personal_writer", "pw"),
          ("garmin_quality", "quality"), ("garmin_writer", "writer")})
check("garmin_personal_finish.py: aus dem Normalisierer nur normalize, aus der Konfiguration nur die vier Verzeichnis- und Präfixnamen",
      _pfin_attrs("normalizer") == {"normalize"} and _pfin_attrs("cfg") == {"RAW_DIR", "SUMMARY_DIR", "RAW_FILE_PREFIX", "SUMMARY_FILE_PREFIX"})
check("garmin_personal_finish.py: day_files, log_is_usable und apply_personal existieren (der Wächter greift nicht ins Leere)",
      {"day_files", "log_is_usable", "apply_personal"} <= {n.name for n in _pfin_tree.body if isinstance(n, ast.FunctionDef)})

# ══════════════════════════════════════════════════════════════════════════════
#  6. Regression-Wächter — spec_from_file_location-Fundstellen
# ══════════════════════════════════════════════════════════════════════════════
section("6. Regression-Wächter — spec_from_file_location")

def _count_spec_from_file_location(path: Path) -> int:
    """
    AST-basiert. Zählt Call-Knoten, deren Funktionsname (Attribut oder
    direkter Name) 'spec_from_file_location' ist — unabhängig vom
    Import-Alias (importlib.util.spec_from_file_location,
    _ilu.spec_from_file_location, ...).
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else (
                func.id if isinstance(func, ast.Name) else None
            )
            if name == "spec_from_file_location":
                count += 1
    return count

# Baseline aus DEPS-Scan v1657_40 (2026-07-30): ursprünglich 10 Fundstellen.
# Angehoben auf 11 (v1.7.4 Export Layer, 2026-10-01): zwei neue, legitime
# Lade-Stellen dazugekommen — app/popups/export_data.py lädt
# exports/export_runner.py, exports/export_runner.py selbst lädt die
# *_adapter.py-Dateien, exakt dasselbe Muster wie dashboard_create.py/
# dash_runner.py für die Dashboard-Layer. Zielordner (exports/,
# exports/export_adapters/) wurde entsprechend in _FULLY_COVERED_DIRS
# (Sektion 3b) ergänzt — dort stand vorher fälschlich "export" (Singular,
# nicht existentes Verzeichnis), jetzt korrigiert. Alle Fundstellen laden
# über einen zur Laufzeit berechneten Pfad — kein String-Literal, daher
# hier kein Ziel-gegen-Manifest-Abgleich möglich (das leistet Sektion 3b
# bereits für die betroffenen Ordner). Ein weiterer Anstieg dieser Zahl ist
# kein Fehler an sich, nur ein Hinweis: eine neue dynamische Lade-Stelle ist
# aufgetaucht — prüfen, ob ihr Zielordner in _FULLY_COVERED_DIRS steht.
#
# Angehoben auf 12 (v1.7.4 Export Layer, Baustein 17, 2026-10-01): GUI
# "Daily Sync"-Button rief export_auto_run nie auf (nur der headless
# daily_update.py-Pfad) — neue app/outputs/export_auto.py lädt
# exports/export_runner.py exakt wie app/popups/export_data.py, selber
# bereits abgedeckter Zielordner (exports/), kein neuer Eintrag in
# _FULLY_COVERED_DIRS nötig.
_SPEC_FROM_FILE_LOCATION_BASELINE = 12

_spec_total = sum(
    _count_spec_from_file_location(_ROOT / p)
    for p in build_manifest.SHARED_SCRIPTS
    if (_ROOT / p).suffix == ".py"
)
check(
    f"spec_from_file_location: {_spec_total} Fundstelle(n) in SHARED_SCRIPTS "
    f"<= Baseline ({_SPEC_FROM_FILE_LOCATION_BASELINE})",
    _spec_total <= _SPEC_FROM_FILE_LOCATION_BASELINE,
)
if _spec_total > _SPEC_FROM_FILE_LOCATION_BASELINE:
    print("  Neue Fundstelle(n) — prüfen, ob Zielordner in "
          "_FULLY_COVERED_DIRS (Sektion 3b) enthalten ist.")

# ══════════════════════════════════════════════════════════════════════════════
#  7. Regression-Wächter — atomares Schreiben nur über atomic_io (Block 8 (a), Schritt 9)
# ══════════════════════════════════════════════════════════════════════════════
section("7. Regression-Wächter — atomares Schreiben nur über atomic_io")

# Seit v1.7.8.2 gibt es genau einen atomaren Schreibhelfer (garmin/atomic_io.py: Temp-Datei, fsync, os.replace mit
# Wiederholung bei gesperrter Datei). Dieser Wächter meldet jede neue eigene Kopie des Musters im Produktivcode:
# os.replace / os.rename / os.fsync (auch über einen Alias oder "from os import ..."), das Tauschen einer Datei mit
# einem einstelligen .replace(x) / .rename(x) (Path) und einen eigenen "except PermissionError" (Wiederholung bei
# Sperre). Nicht gemeldet werden shutil.move (verschiebt Ordner), einfache Schreibzugriffe ohne Tausch (write_text,
# write_bytes auf die Zieldatei selbst) und Treffer in tests/, docs/, support-tools/ und compiler/.
#
# Grenze: eine Kopie, die ihre Aufrufe versteckt (eigene Hüllfunktion um os.replace in einem anderen Modul,
# getattr, subprocess) wird nicht erkannt. Der Wächter fängt das Muster, nicht jede mögliche Umgehung.
_ATOMIC_HELPER = "garmin/atomic_io.py"
_ATOMIC_SKIP_TOP = {"tests", "docs", "support-tools", "compiler"}

# Begründete Ausnahmen: Datei -> {Art: genaue Anzahl}. Eine Ausnahme, die nicht mehr zutrifft (Anzahl ungleich),
# lässt den Test rot werden: weniger = veralteter Eintrag, mehr = neue Kopie in derselben Datei.
_ATOMIC_EXCEPTIONS = {
    # ZIP-Dateien: die neue ZIP wird vor dem Tausch geprüft (Lesen, CRC); der Tausch ist ein einzelner os.replace ohne
    # Wiederholung und ohne fsync, die alte ZIP bleibt bis dahin. Kein Text-/JSON-Schreiben, das atomic_io leistet.
    "garmin/garmin_backup_bulk.py": {"os.replace": 1},
    "garmin/garmin_backup_common.py": {"os.replace": 1},
    "garmin/garmin_migration_snapshot.py": {"os.replace": 1},
    # fsync nach dem Schreiben des eigenen Absturzprotokolls, kein Tausch einer Datei.
    "crash_handler.py": {"os.fsync": 1},
    # Wiederholung beim LÖSCHEN einer gesperrten Datei (diary_writer._remove), kein Schreiben und kein Tausch.
    "diary/diary_writer.py": {"except PermissionError": 1},
}


def _find_atomic_copies(source: str) -> list:
    """
    AST-basiert. Liefert [(Zeile, Art)] der Stellen, die wie eine eigene Kopie des atomaren Schreibens aussehen:
    'os.replace' / 'os.rename' / 'os.fsync' (auch über 'import os as x' und 'from os import replace as y'),
    '.replace(one argument)' / '.rename(one argument)' (Datei tauschen; str.replace hat zwei Argumente,
    datetime.replace nur Schlüsselwörter) und 'except PermissionError'.
    """
    tree = ast.parse(source)
    os_names = {"os"}
    from_os = {}                                   # lokaler Name -> "os.<name>"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "os":
                    os_names.add(alias.asname or "os")
        elif isinstance(node, ast.ImportFrom) and node.module == "os":
            for alias in node.names:
                if alias.name in ("replace", "rename", "fsync"):
                    from_os[alias.asname or alias.name] = f"os.{alias.name}"
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute):
                recv = func.value.id if isinstance(func.value, ast.Name) else None
                if recv in os_names and func.attr in ("replace", "rename", "fsync"):
                    found.append((node.lineno, f"os.{func.attr}"))
                elif func.attr in ("replace", "rename") and len(node.args) == 1 and not node.keywords:
                    found.append((node.lineno, f".{func.attr}(one argument)"))
            elif isinstance(func, ast.Name) and func.id in from_os:
                found.append((node.lineno, from_os[func.id]))
        elif isinstance(node, ast.ExceptHandler) and node.type is not None:
            types = node.type.elts if isinstance(node.type, ast.Tuple) else [node.type]
            if any(isinstance(t, ast.Name) and t.id == "PermissionError" for t in types):
                found.append((node.lineno, "except PermissionError"))
    return sorted(found)


def _compare_atomic(found: dict, exceptions: dict):
    """found: {Datei: {Art: Anzahl}}. Liefert (unerwartet, veraltet): Funde außerhalb der Ausnahmen bzw. Ausnahmen, deren Anzahl nicht (mehr) stimmt."""
    unexpected, stale = [], []
    for rel, kinds in sorted(found.items()):
        allowed = exceptions.get(rel, {})
        for kind, n in sorted(kinds.items()):
            if allowed.get(kind, 0) != n and kind not in allowed:
                unexpected.append(f"{rel}: {kind} x{n}")
    for rel, allowed in sorted(exceptions.items()):
        for kind, n in sorted(allowed.items()):
            if found.get(rel, {}).get(kind, 0) != n:
                stale.append(f"{rel}: {kind} erwartet x{n}, gefunden x{found.get(rel, {}).get(kind, 0)}")
    return unexpected, stale


# -- 7a. der Wächter selbst: Beispielquellen -------------------------------------------------------------------------
def _kinds(src):
    return [k for _, k in _find_atomic_copies(src)]


check("7a os.replace wird gefunden", _kinds("import os\nos.replace(a, b)\n") == ["os.replace"])
check("7a os.rename und os.fsync werden gefunden", _kinds("import os\nos.rename(a, b)\nos.fsync(1)\n") == ["os.rename", "os.fsync"])
check("7a 'import os as x' (Alias) wird gefunden", _kinds("import os as _o\n_o.fsync(f.fileno())\n") == ["os.fsync"])
check("7a 'from os import replace as r' wird gefunden", _kinds("from os import replace as r\nr(a, b)\n") == ["os.replace"])
check("7a ein Pfad-Tausch tmp.replace(dst) und p.rename(q) wird gefunden",
      _kinds("tmp.replace(dst)\np.rename(q)\n") == [".replace(one argument)", ".rename(one argument)"])
check("7a 'except PermissionError' (auch im Tupel) wird gefunden",
      _kinds("try:\n    pass\nexcept PermissionError:\n    pass\ntry:\n    pass\nexcept (OSError, PermissionError):\n    pass\n")
      == ["except PermissionError", "except PermissionError"])
check("7a str.replace, datetime.replace(tzinfo=...), shutil.move, os.remove, os.path.join, einfaches write_text und except OSError werden nicht gemeldet",
      _kinds("import os, shutil\ns.replace('a', 'b')\nd.replace(tzinfo=None)\nshutil.move(a, b)\nos.remove(x)\n"
             "os.path.join(a, b)\np.write_text('x')\ntry:\n    pass\nexcept OSError:\n    pass\n") == [])
_f1, _s1 = _compare_atomic({"a.py": {"os.replace": 1}}, {})
check("7a eine Kopie ohne Ausnahme ist unerwartet", _f1 == ["a.py: os.replace x1"] and _s1 == [])
_f2, _s2 = _compare_atomic({"a.py": {"os.replace": 1}}, {"a.py": {"os.replace": 1}})
check("7a eine begründete Ausnahme mit passender Anzahl ist weder unerwartet noch veraltet", _f2 == [] and _s2 == [])
_f3, _s3 = _compare_atomic({"a.py": {"os.replace": 2}}, {"a.py": {"os.replace": 1}})
check("7a eine zweite Kopie in einer Ausnahme-Datei lässt den Test rot werden (Anzahl 2 statt 1)", _s3 == ["a.py: os.replace erwartet x1, gefunden x2"])
_f4, _s4 = _compare_atomic({}, {"a.py": {"os.replace": 1}})
check("7a ein veralteter Ausnahme-Eintrag (nichts mehr gefunden) wird gemeldet", _s4 == ["a.py: os.replace erwartet x1, gefunden x0"])
_f5, _s5 = _compare_atomic({"a.py": {"os.replace": 1, "os.fsync": 1}}, {"a.py": {"os.replace": 1}})
check("7a eine andere Art in einer Ausnahme-Datei (os.fsync neben erlaubtem os.replace) ist unerwartet", _f5 == ["a.py: os.fsync x1"])

# -- 7b. der Produktivcode ---------------------------------------------------------------------------------------------
_atomic_found = {}
for _p in sorted(_ROOT.rglob("*.py")):
    _rel_parts = _p.relative_to(_ROOT).parts
    if (_rel_parts[0] in _ATOMIC_SKIP_TOP or any(part == "__pycache__" or part.startswith(".") for part in _rel_parts)
            or "/".join(_rel_parts) == _ATOMIC_HELPER):
        continue
    _hits = _find_atomic_copies(_p.read_text(encoding="utf-8"))
    if _hits:
        _counts = {}
        for _line, _kind in _hits:
            _counts[_kind] = _counts.get(_kind, 0) + 1
        _atomic_found["/".join(_rel_parts)] = _counts

_atomic_unexpected, _atomic_stale = _compare_atomic(_atomic_found, _ATOMIC_EXCEPTIONS)
check("7b keine eigene Kopie des atomaren Schreibens im Produktivcode außerhalb von atomic_io.py und der begründeten Ausnahmen",
      _atomic_unexpected == [])
if _atomic_unexpected:
    print("  Neue Stelle(n) — über garmin/atomic_io.py schreiben oder mit Begründung in _ATOMIC_EXCEPTIONS eintragen:")
    for _entry in _atomic_unexpected:
        print(f"    {_entry}")
check("7b jeder Eintrag von _ATOMIC_EXCEPTIONS trifft noch zu (genaue Anzahl)", _atomic_stale == [])
if _atomic_stale:
    for _entry in _atomic_stale:
        print(f"    veraltet: {_entry}")
check("7b der Helfer garmin/atomic_io.py existiert und hat die Schreibwege selbst (os.replace, os.fsync)",
      {"os.replace", "os.fsync"} <= set(_kinds((_ROOT / _ATOMIC_HELPER).read_text(encoding="utf-8"))))

# ══════════════════════════════════════════════════════════════════════════════
#  8. (reserved) mypy — type checking
# ══════════════════════════════════════════════════════════════════════════════
# section("8. mypy — type checking")
# Uncomment and implement when mypy is added to the toolchain.

# ── Summary ────────────────────────────────────────────────────────────────────
summary()
